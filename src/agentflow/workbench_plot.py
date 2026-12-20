"""Active plot rendering, axis display, sample switching, and zoom for ScreenWindow."""

import numpy as np

from .channel_names import channel_label, instrument_name, select_detector
from .engine import make_transform
from .plot_views import (
    apply_axes,
    display_spec,
    draw_boundary,
    draw_events,
    fixed_limits,
    plot_channels,
    scatter_limits,
    set_limits,
)


class WorkbenchPlotMixin:
    """Multi-sample active plot rendering, sample switching, and axis interactions."""

    def plot_records(self):
        selected = self.selected_records() if self.overlay.isChecked() else [self.record]
        ids = {r["sample_id"] for r in selected} | self.pinned | {self.record["sample_id"]}
        return [r for r in self.records if r["sample_id"] in ids]

    def selected_records(self):
        group = self.group_choice.currentText()
        return [r for r in self.records if group == "All groups" or r["group"] == group]

    def change_range_y(self, *_):
        if not self.ready:
            return
        channel = self.range_y.currentData()
        if channel and channel not in self.state.recipe["transforms"]:
            try:
                self.state.ensure_transforms([channel])
            except (ValueError, OSError, KeyError, TypeError) as error:
                self.message.setText(str(error))
                return
        self.redraw()

    def show_gate(self, name):
        if getattr(self, "_quick_draw_active", False):
            self._quick_draw_active = False
            self.quick_draw_bar.hide()
        if self.ready:
            self.state.sample_id = self.record["sample_id"]
            prepared, _ = self.session.get(self.record, self.state.recipe)
            self.state.prepared = prepared
            self.sample_label.setText(self.record["sample_id"] + "\n" + self.record["group"])
            self.event_label.setText(f"{prepared.sample.event_count:,} events")
            self.event_label.setToolTip(
                f"{self.record['sample_id']} · {self.record['group']}\n{instrument_name(prepared.sample)}"
            )
            self._sync_pin_button()
            for combo in (self.range_y, self.summary_detector):
                for i in range(combo.count()):
                    channel = combo.itemData(i)
                    if channel in prepared.sample.pnn_labels:
                        combo.setItemText(i, channel_label(prepared.sample, channel))
            records = self.selected_records()
            index = records.index(self.record) if self.record in records else -1
            self.previous_sample.setEnabled(bool(records) and index != 0)
            self.next_sample.setEnabled(bool(records) and index != len(records) - 1)
            gate = self.state.gate(name) or self.state.draft(name)
            self.parent_button.setEnabled(bool(gate and gate["parent"] != "root"))
        super().show_gate(name)
        if hasattr(self, "breadcrumbs"):
            self.update_breadcrumbs()
        gate = self.state.gate(name)
        if self.ready and gate and gate["kind"] == "range":
            transform = make_transform(self.state.recipe["transforms"][gate["channels"][0]])
            for field, value in zip([self.lower, self.upper], gate["bounds"], strict=False):
                raw = (
                    None
                    if value is None
                    else value
                    if transform is None
                    else transform.inverse(np.array([value]))[0]
                )
                field.setText("" if raw is None else f"{raw:.8g}")
            self.help.setText(
                self.help.text().replace(
                    "Units are transformed.", "Threshold fields use signal units, matching the tick labels."
                )
            )

    def bound_value(self, field, index):
        if not self.ready:
            return super().bound_value(field, index)
        gate = self.state.gate(self.active_name)
        transform = make_transform(self.state.recipe["transforms"][gate["channels"][0]])
        for original in (gate["bounds"][index], gate["bounds"][1 - index]):
            if original is not None:
                raw = original if transform is None else transform.inverse(np.array([original]))[0]
                if field.text() == f"{raw:.8g}":
                    return original
        value = float(field.text())
        return value if transform is None else float(transform.apply(np.array([value]))[0])

    def change_row(self, row):
        try:
            super().change_row(row)
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.message.setText(f"Population unavailable: {error}")

    def redraw(self, *_):
        if self.ready:
            try:
                self.flush_bounds()
                self.show_gate(self.active_name)
            except (ValueError, OSError, KeyError, TypeError) as error:
                self.message.setText(str(error))

    def switch_sample(self, index):
        if not self.ready:
            return
        previous = self.records.index(self.record)
        try:
            self.flush_bounds()
            record = self.records[index]
            self.session.get(record, self.state.recipe)
            limits = self.ax.get_xlim(), self.ax.get_ylim()
            self.record = record
            if getattr(self, "_quick_draw_active", False):
                self._sync_pin_button()
                self._qd_refresh()
                return
            self.show_gate(self.active_name)
            self.ax.set_xlim(limits[0])
            self.ax.set_ylim(limits[1])
            self.canvas.draw_idle()
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.sample_choice.blockSignals(True)
            self.sample_choice.setCurrentIndex(previous)
            self.sample_choice.blockSignals(False)
            self.message.setText(f"Sample not loaded: {error}")

    def display_channels(self, gate):
        if gate["name"] in getattr(self, "view_channels", {}):
            return self.view_channels[gate["name"]]
        return plot_channels(
            gate,
            self.state.recipe,
            {"plot_type": self.plot_type.currentText(), "range_y_channel": self.range_y.currentData()},
        )

    def draw_active(self, gate, parent):
        if not self.ready:
            return super().draw_active(gate, parent)
        channels = self.display_channels(gate)
        records = self.plot_records()
        datasets = []
        for r in records:
            prepared, masks = self.session.get(r, self.state.recipe)
            datasets.append(
                (
                    r,
                    prepared.transformed.loc[
                        masks[gate["name"] if gate["kind"] == "boolean" else gate["parent"]], channels
                    ].to_numpy(),
                )
            )
        fixed = self.fixed_axes(channels, gate)
        bins = None
        if len(channels) == 1 and fixed is not None:
            bins = np.linspace(fixed[0][0], fixed[1][0], 101)
        elif len(channels) == 1:
            arrays = [d[:, 0] for _, d in datasets if len(d)]
            if arrays:
                lo, hi = min(d.min() for d in arrays), max(d.max() for d in arrays)
                bins = np.linspace(lo if lo != hi else lo - 1, hi if lo != hi else hi + 1, 101)
        kind = self.plot_type.currentText().lower()
        if len(channels) == 2 and kind == "histogram":
            kind = "density dots"
        # Group identity cannot be encoded by a pooled density color ramp.
        if len(records) > 1 and kind in {"density", "density dots"}:
            kind = "contour"
        seen_groups = set()
        for r, data in datasets:
            group_label = r["group"] if r["group"] not in seen_groups else "_nolegend_"
            seen_groups.add(r["group"])
            draw_events(
                self.ax,
                data,
                channels,
                kind,
                r["color"],
                (f"Pinned · {r['sample_id']}" if r["sample_id"] in self.pinned else group_label)
                if len(records) > 1
                else None,
                self.point_size.value(),
                self.opacity.value() / 100,
                ["count", "area", "peak"][self.normalization.currentIndex()],
                bins,
                limits=fixed if fixed is not None else scatter_limits(data, channels),
            )
        if len(records) > 1:
            self.ax.legend(fontsize=8, loc="upper right", frameon=False)
        # Set before selectors read the limits; set_xlim also stops later autoscaling.
        set_limits(self.ax, fixed, len(channels))

    def fixed_axes(self, channels, gate=None):
        """Parameter-derived limits shared by every sample, or None when fitting to events."""
        if self.fit_axes.isChecked():
            return None
        return fixed_limits(
            self.state.recipe, channels, self.state.prepared.sample, gate, getattr(self, "axis_ranges", {})
        )

    def finish_plot(self, gate):
        if not self.ready:
            return
        channels = self.display_channels(gate)
        if gate["name"] in getattr(self, "view_channels", {}):
            if self.selector:
                self.selector.set_active(False)
                self.selector.set_visible(False)
            apply_axes(
                self.ax, channels, self.state.recipe, ["recipe", "recipe"], sample=self.state.prepared.sample
            )
            self.help.setText(
                "Exploring different detectors; gate and counts are unchanged. Use gating axes to edit."
            )
            self.edit_button.setEnabled(False)
            self.add_point_button.setEnabled(False)
            self.redraw_gate_button.setEnabled(False)
            self.bounds_widget.setEnabled(False)
            self.request_gallery()
            return
        modes = [
            ["recipe", "linear", "asinh", "logicle"][c.currentIndex()] for c in [self.x_scale, self.y_scale]
        ]
        self.plot_type.setVisible(True)
        self.range_y.setVisible(gate["kind"] == "range" and len(channels) == 2)
        self.range_y_label.setVisible(gate["kind"] == "range" and len(channels) == 2)
        if len(channels) == 2 and gate["kind"] == "range":
            self.range_y.blockSignals(True)
            select_detector(self.range_y, channels[1])
            self.range_y.blockSignals(False)
        self.histogram_label.setVisible(len(channels) == 1)
        self.normalization.setEnabled(len(channels) == 1)
        show_points = len(channels) == 2 and self.plot_type.currentText() in {"Scatter", "Density dots"}
        self.point_size.setVisible(show_points)
        self.point_size_label.setVisible(show_points)
        if (
            self.fit_axes.isChecked()
            and len(channels) == 2
            and all(c.startswith(("FSC-", "SSC-")) for c in channels)
        ):
            arrays = []
            for record in self.plot_records():
                prepared, masks = self.session.get(record, self.state.recipe)
                arrays.append(prepared.transformed.loc[masks[gate["parent"]], channels].to_numpy())
            limits = scatter_limits(np.concatenate(arrays) if arrays else [], channels)
            if limits is not None:
                self.ax.set_xlim(limits[0][0], limits[1][0])
                self.ax.set_ylim(limits[0][1], limits[1][1])
        apply_axes(self.ax, channels, self.state.recipe, modes, sample=self.state.prepared.sample)
        self.picked = {}
        for other in self.state.active_recipe["gates"]:
            if (
                other["name"] != gate["name"]
                and other.get("channels") == gate["channels"]
                and other["parent"] == gate["parent"]
            ):
                for artist in draw_boundary(self.ax, other, "#5848a8", 1.6, True, recipe=self.state.recipe):
                    self.picked[artist] = other["name"]
        preview = self.polygon_preview(gate)
        if preview:
            if self.selector:
                self.selector.set_active(False)
                self.selector.set_visible(False)
            draw_boundary(self.ax, gate, recipe=self.state.recipe)
            self.help.setText(
                "Display preview · counts and gates are unchanged. Use gating axes to edit. "
                "Asinh cofactor 150; logicle T=262144, W=.5, M=4.5, A=0."
            )
        else:
            self.help.setText(
                self.help.text()
                + " Scroll to zoom. Dots display up to 20,000 events; counts use all events. "
                "Blue → red means sparse → dense; overlays use group colors."
            )
        self.help.setToolTip(self.help.text())
        self.review_badge.setToolTip(self.note.text())
        self.edit_button.setEnabled(not preview)
        self.bounds_widget.setEnabled(not preview)
        self.y_scale.setEnabled(len(self.display_channels(gate)) == 2)
        exceptions = self.state.recipe.get("sample_overrides", {}).get(self.record["sample_id"], {})
        scope = self.record["sample_id"] if self.state.sample_scope else f"all {len(self.records)} samples"
        geometry_exception = any(
            k in exceptions.get(gate["name"], {}) for k in ("bounds", "vertices", "center", "radii", "angle")
        )
        if geometry_exception and not self.state.sample_scope:
            if self.selector:
                self.selector.set_active(False)
            self.edit_button.setEnabled(False)
            self.bounds_widget.setEnabled(False)
            self.add_point_button.setEnabled(False)
            self.redraw_gate_button.setEnabled(False)
            self.help.setText(
                "This sample has different gate geometry. Choose This sample only to edit, or reset its exception."
            )
        self.gate_type.setEnabled(
            not self.state.sample_scope
            and not gate.get("split_group")
            and gate["kind"] in {"rectangle", "polygon", "ellipse", "range"}
        )
        self.review_button.setEnabled(self.state.sample_scope or gate["name"] not in exceptions)
        badge = " · Sample-specific geometry/review" if gate["name"] in exceptions else ""
        self.scope.setText(
            f"Editing {scope}{badge}. Counts: {self.record['sample_id']}. Pinned references: {len(self.pinned)}."
        )
        if hasattr(self, "scope_badge"):
            self.update_scope_badge()
        self.request_gallery()

    def after_refresh(self):
        if self.ready:
            self.request_gallery()
        if hasattr(self, "scope_badge"):
            self.update_scope_badge()

    def gating_axes(self):
        getattr(self, "view_channels", {}).pop(self.active_name, None)
        for combo in [self.x_scale, self.y_scale]:
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self.redraw()

    def scroll_zoom(self, event):
        if event.inaxes != self.ax or event.xdata is None or event.ydata is None:
            return
        factor = 0.8 if event.button == "up" else 1.25
        # Zoom in display coordinates, then invert to canonical coordinates.
        for axis, limits, center, setter in [
            (self.ax.xaxis, self.ax.get_xlim(), event.xdata, self.ax.set_xlim),
            (self.ax.yaxis, self.ax.get_ylim(), event.ydata, self.ax.set_ylim),
        ]:
            transform = axis.get_transform()
            lo, hi = transform.transform(np.array(limits))
            mid = transform.transform(np.array([center]))[0]
            bounds = transform.inverted().transform(mid + (np.array([lo, hi]) - mid) * factor)
            setter(*bounds)
        self.canvas.draw_idle()

    def polygon_preview(self, gate):
        if not gate or gate["kind"] not in {"polygon", "ellipse"}:
            return False
        for channel, combo in zip(gate["channels"], [self.x_scale, self.y_scale], strict=False):
            mode = ["recipe", "linear", "asinh", "logicle"][combo.currentIndex()]
            if mode != "recipe" and display_spec(mode) != self.state.recipe["transforms"][channel]:
                return True
        return False

    def add_polygon_point(self):
        if self.polygon_preview(self.state.gate(self.active_name)):
            self.gating_axes()
            self.add_point_button.setChecked(True)
        super().add_polygon_point()

    def redraw_gate(self):
        if self.polygon_preview(self.state.gate(self.active_name)):
            self.gating_axes()
        super().redraw_gate()

    def edit_mode(self):
        super().edit_mode()
        if self.ready and self.selector and (
            self.polygon_preview(self.state.gate(self.active_name))
            or self.active_name in getattr(self, "view_channels", {})
        ):
            self.selector.set_active(False)
