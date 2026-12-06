"""Overview gallery, sample comparison, plate maps, and MFI summaries for ScreenWindow."""

import copy
import re
import time

import numpy as np
from PySide6 import QtWidgets as W

from .desktop import TITLES
from .plot_views import apply_axes, draw_boundary, draw_events, scatter_limits, set_limits
from .samples import sample_recipe


class WorkbenchGalleryMixin:
    """Right-hand overview panel rendering and click selection."""

    def request_gallery(self, *_):
        if self.ready and not self.focus_plot.isChecked():
            # A new selection/edit supersedes unfinished work. Only render after
            # the requested recipe has exact summaries for every selected well.
            self._gallery_work = None
            if not self.gallery_pending:
                self.gallery_pending = True
                self._gallery_timer.start(0)

    def _prepare_gallery(self):
        if self.state.draft(self.active_name):
            self.update_gallery()
            return
        if not self.gallery_pending:
            return
        if not self.isVisible() or self.focus_plot.isChecked():
            self.gallery_pending = False
            self._gallery_work = None
            return
        if self._gallery_work is None:
            mode = self.gallery_mode.currentText()
            gate = self.state.gate(self.active_name)
            records = self.selected_records()
            if mode == "Sample MFI":
                names = {"root", *(g["name"] for g in self.state.recipe["gates"])}
                population = (
                    self.active_name
                    if self.summary_follow.isChecked()
                    else self.summary_population.currentText()
                )
                population = population if population in names else "root"
                detector = self.summary_detector.currentData()
            elif mode == "Plate map" and gate:
                plates = sorted({r.get("plate", "Unassigned") for r in records})
                if not plates:
                    self.update_gallery()
                    return
                plate = plates[min(self.gallery_page.value(), len(plates)) - 1]
                records = [r for r in records if r.get("plate", "Unassigned") == plate]
                population = gate["name"]
                detector = gate["channels"][0] if self.plate_metric.currentIndex() in (2, 3) else None
            elif self.gallery_mode.currentIndex() == 1 and gate:
                population = gate["name"] if gate["kind"] == "boolean" else gate["parent"]
                detector = tuple(self.display_channels(gate))
                if not self.fit_axes.isChecked():
                    start = (self.gallery_page.value() - 1) * 4
                    records = records[start : start + 4]
            else:
                self.update_gallery()
                return
            self._gallery_work = (
                iter(records),
                len(records),
                copy.deepcopy(self.state.recipe),
                population,
                detector,
            )
            self._gallery_done = 0
            # Do not leave an old recipe's plot looking current while recalculating.
            self.gallery_figure.clear()
            self.gallery_axes.clear()
            self.gallery_canvas.draw_idle()
        records, total, recipe, population, detector = self._gallery_work
        start = time.perf_counter()
        try:
            while True:
                record = next(records, None)
                if record is None:
                    self._gallery_work = None
                    self.update_gallery()
                    return
                if isinstance(detector, tuple):
                    self.session.plot_limits(
                        record, recipe, population, list(detector), self.fit_axes.isChecked()
                    )
                else:
                    self.session.metrics(record, recipe, population, detector)
                self._gallery_done += 1
                if time.perf_counter() - start >= 0.03:
                    self.gallery_range.setText(f"Preparing comparison: {self._gallery_done}/{total} samples")
                    self._gallery_timer.start(0)
                    return
        except (ValueError, OSError, KeyError, TypeError) as error:
            self._gallery_work = None
            self.gallery_pending = False
            self.gallery_range.setText("Comparison unavailable")
            self.message.setText(f"Comparison unavailable: {error}")

    def update_gallery(self, *_):
        try:
            self._update_gallery()
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.gallery_figure.clear()
            self.gallery_axes.clear()
            ax = self.gallery_figure.add_subplot(111)
            ax.set_axis_off()
            ax.text(0.05, 0.5, str(error), transform=ax.transAxes, wrap=True)
            self.message.setText(f"Comparison unavailable: {error}")
            self.gallery_canvas.draw_idle()

    def _update_gallery(self):
        if self.state.draft(self.active_name):
            self.gallery_pending = False
            self.summary_controls.hide()
            self.summary_settings.hide()
            self.plate_metric.hide()
            self._gallery_work = None
            self.gallery_figure.clear()
            self.gallery_axes.clear()
            ax = self.gallery_figure.add_subplot(111)
            ax.set_axis_off()
            ax.text(
                0.5,
                0.5,
                "Draw a gate to compare\nthis population",
                ha="center",
                va="center",
                transform=ax.transAxes,
            )
            self.gallery_range.setText("Not drawn · no population count")
            self.gallery_canvas.draw_idle()
            return
        self.gallery_pending = False
        if not self.ready:
            return
        self.gallery_figure.clear()
        self.gallery_axes.clear()
        summary = self.gallery_mode.currentText() == "Sample MFI"
        self.summary_settings.setVisible(summary)
        self.summary_controls.setVisible(summary and self.summary_settings.isChecked())
        self.plate_metric.setVisible(self.gallery_mode.currentIndex() == 2)
        if summary:
            self.draw_sample_summary()
            return
        if self.gallery_mode.currentText() == "Offset histograms":
            from .offset_histograms import draw_offset_histograms

            draw_offset_histograms(self)
            return
        if self.gallery_mode.currentIndex() == 2:
            self.draw_plates()
            return
        compare = self.gallery_mode.currentIndex() == 1
        items = self.selected_records() if compare else self.state.active_recipe["gates"]
        if self.gallery_mode.currentText() == "Ancestry":
            items = self.ancestry()
        columns = 1 if self.gallery_canvas.width() < 330 else 2
        available_rows = max(2, self.gallery_canvas.height() // 145)
        capacity = min(12, columns * available_rows)
        if compare:
            columns, capacity = 2, 4
        self.gallery_page.setMaximum(max(1, (len(items) + capacity - 1) // capacity))
        start = (self.gallery_page.value() - 1) * capacity
        all_items = items
        items = items[start : start + capacity]
        n = len(items)
        rows = 2 if compare else max(1, (n + columns - 1) // columns)
        self.gallery_range.setText(f"{start + 1 if n else 0}–{start + n} of {len(all_items)} plots")
        shared_limits = None
        active = self.state.gate(self.active_name)
        if compare and active and self.fit_axes.isChecked():
            limits = []
            for r in all_items:
                extent = self.session.plot_limits(
                    r,
                    self.state.recipe,
                    active["name"] if active["kind"] == "boolean" else active["parent"],
                    self.display_channels(active),
                    self.fit_axes.isChecked(),
                )
                if extent is not None:
                    limits.append(extent)
            if limits:
                shared_limits = (
                    np.min([v[0] for v in limits], axis=0),
                    np.max([v[1] for v in limits], axis=0),
                )
        for i, item in enumerate(items):
            gate, record = (active, item) if compare else (item, self.record)
            if gate is None:
                continue
            gate = next(
                g for g in sample_recipe(self.state.recipe, record)["gates"] if g["name"] == gate["name"]
            )
            ax = self.gallery_figure.add_subplot(rows, columns, i + 1)
            self.gallery_axes[ax] = ("sample", record["sample_id"]) if compare else ("gate", gate["name"])
            try:
                prepared, masks = self.session.get(record, self.state.recipe)
                channels = self.display_channels(gate)
                data = prepared.transformed.loc[
                    masks[gate["name"] if gate["kind"] == "boolean" else gate["parent"]], channels
                ].to_numpy()
                fixed = self.fixed_axes(channels, gate)
                individual_limits = fixed if fixed is not None else scatter_limits(data, channels)
                density_limits = shared_limits if shared_limits is not None else individual_limits
                bins = (
                    np.linspace(fixed[0][0], fixed[1][0], 101)
                    if fixed is not None and len(channels) == 1
                    else None
                )
                draw_events(
                    ax, data, channels, "density dots", record["color"], bins=bins, limits=density_limits
                )
                draw_boundary(ax, gate, recipe=self.state.recipe)
                count = int(masks[gate["name"]].sum())
                total = int(masks[gate["parent"]].sum())
                title = (
                    f"{record.get('condition') or record.get('label') or record['group']}\n{record['sample_id']}"
                    if compare
                    else self.population_title(gate["name"], prepared.sample)
                )
                ax.set_title(
                    f"{title}\n{count:,} / {total:,}",
                    fontsize=min(7, self.gallery_canvas.width() / 65) if compare else 8,
                    color="#922038" if gate["name"] == self.active_name else "#141414",
                )
                if individual_limits is not None and not shared_limits:
                    set_limits(ax, individual_limits, len(channels))
                if shared_limits:
                    for dim, setter in enumerate([ax.set_xlim, ax.set_ylim][: len(channels)]):
                        lo, hi = shared_limits[0][dim], shared_limits[1][dim]
                        margin = max((hi - lo) * 0.05, 0.01)
                        setter(lo - margin, hi + margin)
                apply_axes(ax, channels, self.state.recipe, ["recipe", "recipe"], sample=prepared.sample)
                ax.tick_params(labelsize=6, pad=2)
                ax.xaxis.label.set_size(7)
                ax.yaxis.label.set_size(7)
            except (ValueError, OSError, KeyError) as error:
                ax.text(0.05, 0.5, str(error), transform=ax.transAxes, wrap=True, fontsize=8)
        if compare:
            # Fixed cell geometry across pages, including the partly filled final page.
            narrow = self.gallery_canvas.width() < 320
            self.gallery_figure.subplots_adjust(
                left=0.22 if narrow else 0.16,
                right=0.97,
                bottom=0.14,
                top=0.86,
                wspace=0.58 if narrow else 0.44,
                hspace=0.78 if narrow else 0.65,
            )
        else:
            self.gallery_figure.tight_layout(pad=0.8, h_pad=1.2, w_pad=0.8)
        self.gallery_canvas.draw_idle()

    def sample_summary_table(self):
        from .sample_summary import signal_summary

        stats = ["mean", "median", "gmean"]
        index = self.summary_statistic.currentIndex()
        return signal_summary(
            self.selected_records(),
            self.session,
            self.state.recipe,
            self.summary_population.currentText(),
            self.summary_detector.currentData(),
            stats[index] if 0 <= index < len(stats) else "mean",
        )

    def export_sample_summary(self):
        from .recipes import require_complete

        try:
            require_complete(self.state.recipe)
        except ValueError as error:
            self.message.setText(str(error))
            return
        path, _ = W.QFileDialog.getSaveFileName(
            self, "Export sample summary", "sample-summary.csv", "CSV (*.csv)"
        )
        if path:
            try:
                self.sample_summary_table().to_csv(path, index=False)
                self.message.setText(f"Sample summary saved: {path}")
            except (ValueError, OSError, KeyError) as error:
                self.message.setText(str(error))

    def draw_sample_summary(self):
        names = ["root"] + [g["name"] for g in self.state.recipe["gates"]]
        current = self.summary_population.currentText()
        if names != [self.summary_population.itemText(i) for i in range(self.summary_population.count())]:
            self.summary_population.blockSignals(True)
            self.summary_population.clear()
            self.summary_population.addItems(names)
            self.summary_population.setCurrentText(current if current in names else "root")
            self.summary_population.blockSignals(False)
        self.summary_population.setEnabled(not self.summary_follow.isChecked())
        if self.summary_follow.isChecked() and self.active_name in names:
            self.summary_population.blockSignals(True)
            self.summary_population.setCurrentText(self.active_name)
            self.summary_population.blockSignals(False)
        table = self.sample_summary_table()
        # Stable group ordering retains acquisition/sample order within each group.
        order = list(dict.fromkeys(table["group"]))
        table = table.assign(_group=table["group"].map({g: i for i, g in enumerate(order)})).sort_values(
            "_group", kind="stable"
        )
        capacity = 30
        self.gallery_page.setMaximum(max(1, (len(table) + capacity - 1) // capacity))
        start = (self.gallery_page.value() - 1) * capacity
        shown = table.iloc[start : start + capacity]
        ax = self.gallery_figure.add_subplot(111)
        y = np.arange(len(shown))
        ax.barh(y, shown.value, color=shown.color)
        labels = [
            str(r.get("condition") or r.get("label") or r["sample_id"]) for r in shown.to_dict("records")
        ]
        # One line per sample keeps up to 30 bars visible without pagination.
        label_size = max(5.5, min(8, (self.gallery_canvas.height() - 80) / max(len(shown), 1) * 0.55))
        ax.set_yticks(y, labels, fontsize=label_size)
        ax.invert_yaxis()
        ax.set_xlabel(
            self.summary_statistic.currentText() + "\n" + str(self.summary_detector.currentData()), fontsize=9
        )
        ax.set_title(self.summary_population.currentText(), fontsize=10)
        for i, row in enumerate(shown.itertuples()):
            if not np.isfinite(row.value):
                ax.text(0, i, "No events", va="center", fontsize=8)
        ax.grid(axis="y", visible=False)
        self.gallery_axes[ax] = ("bars", shown.sample_id.tolist())
        self.gallery_range.setText(
            f"{start + 1}–{start + len(shown)} of {len(table)} · "
            f"{'follows selection' if self.summary_follow.isChecked() else 'fixed population'}"
        )
        self.gallery_range.setToolTip(
            "Values follow the population named above. Editing a child does not change its parent population's MFI."
        )
        self.gallery_figure.tight_layout(pad=1)
        self.gallery_canvas.draw_idle()

    def draw_plates(self):
        gate = self.state.gate(self.active_name)
        records = self.selected_records()
        plates = sorted({r.get("plate", "Unassigned") for r in records})
        self.gallery_page.setMaximum(max(1, len(plates)))
        if gate is None or not plates:
            return
        plate = plates[self.gallery_page.value() - 1]
        ax = self.gallery_figure.add_subplot(111)
        entries, positions = [], {}
        for r in records:
            if r.get("plate", "Unassigned") != plate:
                continue
            match = re.fullmatch(r"([A-Pa-p])(0?[1-9]|1[0-9]|2[0-4])", r.get("well", ""))
            if not match:
                ax.text(
                    0.5,
                    0.5,
                    "No well assignment for this sample. Add plate and well columns (A01–P24) to the "
                    "sample sheet, or choose Sample MFI to compare labeled conditions.",
                    transform=ax.transAxes,
                    ha="center",
                    wrap=True,
                )
                self.gallery_canvas.draw_idle()
                return
            location = (ord(match[1].upper()) - ord("A"), int(match[2]) - 1)
            if location in positions:
                ax.text(
                    0.5,
                    0.5,
                    "Duplicate well positions in the selected plate.",
                    transform=ax.transAxes,
                    ha="center",
                )
                self.gallery_canvas.draw_idle()
                return
            metric = self.plate_metric.currentIndex()
            metrics = self.session.metrics(
                r, self.state.recipe, gate["name"], gate["channels"][0] if metric in (2, 3) else None
            )
            count, parent = metrics["event_count"], metrics["parent_count"]
            value = count if metric == 1 else (100 * count / parent if parent else np.nan)
            if metric == 2:
                value = metrics["median"]
            elif metric == 3:
                value = metrics["gmean"]
            entries.append((location, value))
            positions[location] = r["sample_id"]
        large = any(row > 7 or col > 11 for row, col in positions)
        values = np.full((16, 24) if large else (8, 12), np.nan)
        for location, value in entries:
            values[location] = value
        image = ax.imshow(
            np.ma.masked_invalid(values),
            cmap="magma",
            vmin=0 if self.plate_metric.currentIndex() == 0 else None,
            vmax=100 if self.plate_metric.currentIndex() == 0 else None,
        )
        ax.set_xticks(range(values.shape[1]), range(1, values.shape[1] + 1), fontsize=8)
        ax.set_yticks(range(values.shape[0]), [chr(65 + i) for i in range(values.shape[0])], fontsize=8)
        ax.set_title(plate + "\n" + TITLES.get(gate["name"], gate["name"]), fontsize=12)
        self.gallery_figure.colorbar(
            image, ax=ax, orientation="horizontal", pad=0.12, label=self.plate_metric.currentText()
        )
        self.gallery_axes[ax] = ("plate", positions)
        self.gallery_range.setText(f"Plate {self.gallery_page.value()} of {len(plates)}")
        self.gallery_figure.tight_layout()
        self.gallery_canvas.draw_idle()

    def select_gallery(self, event):
        selected = self.gallery_axes.get(event.inaxes)
        if selected:
            kind, value = selected
            if kind == "offset_bars":
                sample_ids, step = value
                if event.ydata is None or not sample_ids:
                    return
                idx = len(sample_ids) - 1 - int(round((event.ydata - 0.25) / step))
                if not 0 <= idx < len(sample_ids):
                    return
                value = sample_ids[idx]
                kind = "sample"
            if kind == "bars":
                if event.ydata is None or not 0 <= round(event.ydata) < len(value):
                    return
                value = value[round(event.ydata)]
                kind = "sample"
            if kind == "plate":
                if event.xdata is None or event.ydata is None:
                    return
                value = value.get((round(event.ydata), round(event.xdata)))
                if value is None:
                    return
                kind = "sample"
            if kind == "gate":
                self.gates.setCurrentRow(self.names.index(value))
            else:
                self.sample_choice.setCurrentIndex(
                    next(i for i, r in enumerate(self.records) if r["sample_id"] == value)
                )

    def pick_population(self, event):
        if event.artist in self.picked:
            self.gates.setCurrentRow(self.names.index(self.picked[event.artist]))
