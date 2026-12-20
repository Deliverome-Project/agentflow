"""Direct-on-plot gate creation without a multi-field modal dialog.

Shows the chosen parent population live on user-selected X/Y detectors so the
scientist can pick axes, click or drag the boundary directly on the data, and
create a polygon, rectangle, one-sided 2D threshold, or linked −/+ split in
2–3 clicks. All membership remains owned by native FlowKit via EditorState.
"""

import copy

from matplotlib.widgets import RectangleSelector
from PySide6 import QtWidgets as W

from .channel_names import add_detector_choices, available_detectors, channel_label, select_detector
from .desktop import button, label
from .ellipse_selector import GateEllipseSelector
from .engine import prepare
from .gate_selectors import GatePolygonSelector
from .plot_views import apply_axes, draw_events, fixed_limits, scatter_limits, set_limits
from .theme import BERRY, CORAL
from .threshold import ThresholdSelector
from .workflow import default_transform

QUICK_MODES = [
    ("Polygon", "polygon"),
    ("Ellipse", "ellipse"),
    ("Rectangle", "rectangle"),
    ("Threshold ≥ (positive)", "threshold_above"),
    ("Threshold ≤ (negative)", "threshold_below"),
    ("Split − / + (linked pair)", "split"),
]


class QuickDraw:
    """Mixin for ScreenWindow providing inline direct-on-plot gate creation."""

    def init_quick_draw(self):
        self._quick_draw_active = False
        bar = W.QFrame(objectName="display_drawer")
        bar.hide()
        outer = W.QVBoxLayout(bar)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(5)

        row1 = W.QHBoxLayout()
        row1.setSpacing(6)
        row1.addWidget(label("DRAW NEW", "eyebrow"))
        self.qd_mode = W.QComboBox(objectName="quick_draw_mode")
        for title, mode in QUICK_MODES:
            self.qd_mode.addItem(title, mode)
        self.qd_mode.currentIndexChanged.connect(self._qd_refresh)
        row1.addWidget(self.qd_mode)
        row1.addWidget(label("Parent", "muted"))
        self.qd_parent = W.QComboBox(objectName="quick_draw_parent")
        self.qd_parent.currentIndexChanged.connect(self._qd_refresh)
        row1.addWidget(self.qd_parent)
        row1.addWidget(label("Name", "muted"))
        self.qd_name = W.QLineEdit(objectName="quick_draw_name")
        self.qd_name.setPlaceholderText("Optional now (prompts after draw)")
        self.qd_name.setMinimumWidth(140)
        row1.addWidget(self.qd_name, 1)
        self.qd_anchor_button = button("Anchor to control…", self._qd_anchor_control)
        self.qd_anchor_button.setToolTip("Place this threshold or −/+ split at a control sample percentile")
        row1.addWidget(self.qd_anchor_button)
        row1.addWidget(button("Cancel", self.cancel_quick_draw))
        outer.addLayout(row1)

        row2 = W.QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(label("X", "muted"))
        self.qd_x = W.QComboBox(objectName="quick_draw_x")
        self.qd_x.currentIndexChanged.connect(self._qd_refresh)
        row2.addWidget(self.qd_x, 1)
        row2.addWidget(label("Y", "muted"))
        self.qd_y = W.QComboBox(objectName="quick_draw_y")
        self.qd_y.currentIndexChanged.connect(self._qd_refresh)
        row2.addWidget(self.qd_y, 1)
        self.qd_hint = label("", "muted")
        self.qd_hint.setStyleSheet("font-size: 11px;")
        row2.addWidget(self.qd_hint, 2)
        outer.addLayout(row2)

        self.quick_draw_bar = bar
        # Insert right above the Matplotlib canvas inside plot_card.
        canvas_index = self.plot_card_layout.indexOf(self.canvas)
        self.plot_card_layout.insertWidget(canvas_index, bar)

    def start_quick_draw(self, mode="polygon", parent_name=None):
        if self.state.sample_scope:
            self.message.setText("Population structure is shared. Switch Scope to All samples to draw a new gate.")
            return
        try:
            self.flush_bounds()
        except (ValueError, TypeError) as error:
            self.message.setText(f"Fix the threshold first: {error}")
            return

        active = self.state.gate(self.active_name)
        parent = parent_name or (active["name"] if active else "root")
        sample = self.state.prepared.sample
        detectors = available_detectors(sample, self.state.recipe)
        if len(detectors) < 2:
            self.message.setText("Quick draw requires at least two acquired detectors.")
            return

        x_default, y_default = self._qd_default_channels(parent, detectors, mode)

        for widget in (self.qd_mode, self.qd_parent, self.qd_x, self.qd_y):
            widget.blockSignals(True)
        self.qd_mode.setCurrentIndex(max(0, self.qd_mode.findData(mode)))
        self.qd_parent.clear()
        self.qd_parent.addItems(["root"] + [g["name"] for g in self.state.recipe["gates"]])
        self.qd_parent.setCurrentText(parent)
        for combo in (self.qd_x, self.qd_y):
            combo.clear()
            add_detector_choices(combo, sample, detectors)
        select_detector(self.qd_x, x_default)
        select_detector(self.qd_y, y_default)
        for widget in (self.qd_mode, self.qd_parent, self.qd_x, self.qd_y):
            widget.blockSignals(False)

        self.qd_name.clear()
        self._quick_draw_active = True
        self.bounds_widget.hide()
        self.quick_draw_bar.show()
        self._qd_refresh()

    def _qd_default_channels(self, parent, detectors, mode):
        sample = self.state.prepared.sample
        used_under_parent = {
            ch
            for g in self.state.recipe["gates"]
            if g["parent"] == parent
            for ch in g["channels"]
        }
        fluoro = [
            sample.pnn_labels[i]
            for i in getattr(sample, "fluoro_indices", [])
            if sample.pnn_labels[i] in detectors
        ]
        fluoro_area = [c for c in fluoro if c.endswith("-A")] + [c for c in fluoro if not c.endswith("-A")]
        y_scatter = "FSC-A" if "FSC-A" in detectors else ("SSC-A" if "SSC-A" in detectors else detectors[-1])

        if mode in {"threshold_above", "threshold_below", "split"}:
            x = next((c for c in fluoro_area if c not in used_under_parent), None) or (
                fluoro_area[0] if fluoro_area else detectors[0]
            )
            y = y_scatter if y_scatter != x else next(c for c in detectors if c != x)
            return x, y

        if parent.lower() == "cells" and "FSC-A" in detectors and "FSC-H" in detectors:
            return "FSC-A", "FSC-H"
        if parent == "root" and "FSC-A" in detectors and "SSC-A" in detectors:
            return "FSC-A", "SSC-A"
        x = next((c for c in fluoro_area if c not in used_under_parent), None) or detectors[0]
        y = y_scatter if y_scatter != x else next(c for c in detectors if c != x)
        return x, y

    def _qd_refresh(self, *_):
        if not self._quick_draw_active:
            return
        mode = self.qd_mode.currentData()
        parent = self.qd_parent.currentText()
        x_ch, y_ch = self.qd_x.currentData(), self.qd_y.currentData()
        if not x_ch or not y_ch:
            return
        if x_ch == y_ch:
            self.qd_hint.setText("Choose two distinct detectors.")
            return

        if mode == "split":
            self.qd_name.setPlaceholderText("Prefix (e.g. ALFA → ALFA− & ALFA+)")
            self.qd_hint.setText("Click or drag the plot to place the − / + split.")
        elif mode in {"threshold_above", "threshold_below"}:
            self.qd_name.setPlaceholderText("Name (e.g. live or CF488+)")
            self.qd_hint.setText("Click or drag the plot to place the vertical threshold.")
        elif mode == "polygon":
            self.qd_name.setPlaceholderText("Name (e.g. singlets or live)")
            self.qd_hint.setText("Click vertices; double-click or click first point to finish.")
        elif mode == "ellipse":
            self.qd_name.setPlaceholderText("Name (e.g. cells or singlets)")
            self.qd_hint.setText("Drag an ellipse directly on the plot; rotate/resize handles after drawing.")
        else:
            self.qd_name.setPlaceholderText("Name (e.g. mScarlet+)")
            self.qd_hint.setText("Drag a rectangle directly on the plot.")
        self.qd_anchor_button.setVisible(mode in {"split", "threshold_above", "threshold_below"})

        if self.selector:
            self.selector.disconnect_events()
        self.selector = None
        if self.toolbar.mode:
            self.edit_mode()

        recipe = self.state.recipe
        prepared, masks = self.session.get(self.record, recipe)
        channels = [x_ch, y_ch]
        if any(c not in recipe["transforms"] for c in channels):
            recipe = copy.deepcopy(recipe)
            for c in channels:
                recipe["transforms"].setdefault(c, default_transform(prepared.sample, c))
            prepared = prepare(prepared.sample, recipe)

        data = prepared.transformed.loc[masks[parent], channels].to_numpy()
        self.ax.clear()
        fixed = (
            None
            if self.fit_axes.isChecked()
            else fixed_limits(recipe, channels, prepared.sample, locked=getattr(self, "axis_ranges", {}))
        )
        limits = fixed if fixed is not None else scatter_limits(data, channels)
        draw_events(
            self.ax,
            data,
            channels,
            "density dots" if self.plot_type.currentText() == "Histogram" else self.plot_type.currentText().lower(),
            self.record["color"],
            point_size=self.point_size.value(),
            opacity=self.opacity.value() / 100,
            limits=limits,
        )
        set_limits(self.ax, fixed, 2)
        apply_axes(self.ax, channels, recipe, ["recipe", "recipe"], sample=prepared.sample)

        if mode == "polygon":
            self.selector = GatePolygonSelector(
                self.ax,
                self._qd_commit_polygon,
                useblit=True,
                props={"color": CORAL, "linewidth": 2},
                handle_props={"markerfacecolor": "white", "markeredgecolor": BERRY, "markersize": 8},
                grab_range=15,
            )
        elif mode == "ellipse":
            self.selector = GateEllipseSelector(
                self.ax,
                self._qd_commit_ellipse,
                interactive=False,
                edgecolor=BERRY,
                facecolor=CORAL,
            )
        elif mode == "rectangle":
            self.selector = RectangleSelector(
                self.ax,
                self._qd_commit_rectangle,
                useblit=True,
                button=[1],
                props={"facecolor": CORAL, "edgecolor": BERRY, "alpha": 0.2, "linewidth": 2},
            )
        else:
            x0, x1 = self.ax.get_xlim()
            mid = 0.5 * (x0 + x1)
            below = mode == "threshold_below"
            self.selector = ThresholdSelector(
                self.ax, mid, below, self._qd_commit_threshold, BERRY
            )
        self.canvas.draw_idle()

    def _qd_unique_suggestion(self, base):
        existing = {
            g["name"]
            for g in self.state.recipe["gates"]
            + self.state.recipe.get("draft_gates", [])
            + self.state.recipe.get("pending_gates", [])
        }
        if base not in existing and (
            self.qd_mode.currentData() != "split"
            or (f"{base}-" not in existing and f"{base}+" not in existing)
        ):
            return base
        index = 2
        while True:
            candidate = f"{base}_{index}"
            if candidate not in existing and (
                self.qd_mode.currentData() != "split"
                or (f"{candidate}-" not in existing and f"{candidate}+" not in existing)
            ):
                return candidate
            index += 1

    def _qd_resolve_name(self, mode, x_ch):
        typed = self.qd_name.text().strip()
        if typed:
            return typed
        base_ch = channel_label(self.state.prepared.sample, x_ch).split(" · ")[0]
        if mode == "split":
            suggestion = self._qd_unique_suggestion(base_ch)
            title, prompt = "Name − / + split", "Population prefix (creates <name>− and <name>+):"
        elif mode == "threshold_above":
            suggestion = self._qd_unique_suggestion(f"{base_ch}+")
            title, prompt = "Name new population", "Population name:"
        elif mode == "threshold_below":
            suggestion = self._qd_unique_suggestion(f"{base_ch}-")
            title, prompt = "Name new population", "Population name:"
        else:
            suggestion = self._qd_unique_suggestion(f"{base_ch}_gate")
            title, prompt = "Name new population", "Population name:"
        chosen, ok = W.QInputDialog.getText(self, title, prompt, text=suggestion)
        return chosen.strip() if ok and chosen.strip() else None

    def _qd_finish(self, selected_name, y_display_channel=None):
        self._quick_draw_active = False
        self.quick_draw_bar.hide()
        if y_display_channel:
            if self.range_y.findData(y_display_channel) < 0:
                self.range_y.addItem(
                    channel_label(self.state.prepared.sample, y_display_channel), y_display_channel
                )
            self.range_y.blockSignals(True)
            select_detector(self.range_y, y_display_channel)
            self.range_y.blockSignals(False)
        self.rebuild(selected_name)

    def _qd_commit_polygon(self, points):
        if not self._quick_draw_active:
            return
        parent = self.qd_parent.currentText()
        x_ch, y_ch = self.qd_x.currentData(), self.qd_y.currentData()
        name = self._qd_resolve_name("polygon", x_ch)
        if not name:
            self._qd_refresh()
            return
        try:
            self.state.add_gate(
                {
                    "name": name,
                    "parent": parent,
                    "kind": "polygon",
                    "channels": [x_ch, y_ch],
                    "vertices": [[float(x), float(y)] for x, y in points],
                    "reviewed": True,
                }
            )
            self._qd_finish(name)
            self.message.setText(f"Created {name} · Undo is available.")
        except (ValueError, KeyError, TypeError, OSError) as error:
            self.message.setText(str(error))
            self._qd_refresh()

    def _qd_commit_ellipse(self, spec):
        if not self._quick_draw_active:
            return
        parent = self.qd_parent.currentText()
        x_ch, y_ch = self.qd_x.currentData(), self.qd_y.currentData()
        name = self._qd_resolve_name("ellipse", x_ch)
        if not name:
            self._qd_refresh()
            return
        try:
            self.state.add_gate(
                {
                    "name": name,
                    "parent": parent,
                    "kind": "ellipse",
                    "channels": [x_ch, y_ch],
                    **spec,
                    "reviewed": True,
                }
            )
            self._qd_finish(name)
            self.message.setText(f"Created {name} · Drag axis handles to resize or outer knob to rotate.")
        except (ValueError, KeyError, TypeError, OSError) as error:
            self.message.setText(str(error))
            self._qd_refresh()

    def _qd_commit_rectangle(self, _press, _release):
        if not self._quick_draw_active:
            return
        parent = self.qd_parent.currentText()
        x_ch, y_ch = self.qd_x.currentData(), self.qd_y.currentData()
        bounds = [float(v) for v in self.selector.extents]
        name = self._qd_resolve_name("rectangle", x_ch)
        if not name:
            self._qd_refresh()
            return
        try:
            self.state.add_gate(
                {
                    "name": name,
                    "parent": parent,
                    "kind": "rectangle",
                    "channels": [x_ch, y_ch],
                    "bounds": bounds,
                    "reviewed": True,
                }
            )
            self._qd_finish(name)
            self.message.setText(f"Created {name} · Undo is available.")
        except (ValueError, KeyError, TypeError, OSError) as error:
            self.message.setText(str(error))
            self._qd_refresh()

    def _qd_anchor_control(self):
        from .workbench_quick_dialogs import AnchorControlDialog

        if not self._quick_draw_active:
            return
        mode = self.qd_mode.currentData()
        if mode not in {"split", "threshold_above", "threshold_below"}:
            return
        parent = self.qd_parent.currentText()
        x_ch = self.qd_x.currentData()
        if not x_ch:
            return
        dialog = AnchorControlDialog(self, parent, x_ch)
        if dialog.exec() != W.QDialog.Accepted or dialog.result_threshold is None:
            return
        note = (
            f"Anchored to {dialog.result_record['sample_id']} "
            f"p{dialog.result_percentile:g} on {parent}."
        )
        self._qd_commit_threshold(dialog.result_threshold, None, note=note)

    def _qd_commit_threshold(self, value, _high, note=None):
        if not self._quick_draw_active:
            return
        mode = self.qd_mode.currentData()
        parent = self.qd_parent.currentText()
        x_ch, y_ch = self.qd_x.currentData(), self.qd_y.currentData()
        cut = float(value)
        name = self._qd_resolve_name(mode, x_ch)
        if not name:
            self._qd_refresh()
            return
        try:
            if mode == "split":
                self.state.split_range(name, parent, x_ch, cut, reviewed=True, extra_channels=[y_ch])
                if note:
                    for g in self.state.recipe["gates"]:
                        if g.get("split_group") == name:
                            g["note"] = note
                self._qd_finish(f"{name}+", y_display_channel=y_ch)
                self.message.setText(note or f"Created linked split {name}− / {name}+ · Undo is available.")
            else:
                bounds = [None, cut] if mode == "threshold_below" else [cut, None]
                gate = {
                    "name": name,
                    "parent": parent,
                    "kind": "range",
                    "channels": [x_ch],
                    "bounds": bounds,
                    "reviewed": True,
                }
                if note:
                    gate["note"] = note
                self.state.add_gate(gate, extra_channels=[y_ch])
                self._qd_finish(name, y_display_channel=y_ch)
                self.message.setText(note or f"Created threshold {name} · Undo is available.")
        except (ValueError, KeyError, TypeError, OSError) as error:
            self.message.setText(str(error))
            self._qd_refresh()

    def cancel_quick_draw(self):
        if not self._quick_draw_active:
            return
        self._quick_draw_active = False
        self.quick_draw_bar.hide()
        self.show_gate(self.active_name)
        self.message.setText("Cancelled drawing.")

    def cancel_drawing(self):
        if getattr(self, "_quick_draw_active", False):
            self.cancel_quick_draw()
            return
        super().cancel_drawing()
