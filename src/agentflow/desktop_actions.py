"""Interactive editing, review, compensation, and save actions for GateWindow."""

import numpy as np
from matplotlib.widgets import RectangleSelector, SpanSelector
from PySide6 import QtWidgets as W

from .channel_names import channel_label
from .compensation import load_matrix, load_matrix_from_recipe
from .desktop_chrome import button, label
from .ellipse_selector import GateEllipseSelector
from .gate_selectors import POLYGON_HELP as SELECTOR_POLYGON_HELP
from .gate_selectors import GatePolygonSelector

POLYGON_HELP = SELECTOR_POLYGON_HELP.replace(
    "Ctrl+click adds a vertex", "Add point, then click (or Ctrl+click) adds a vertex"
)


class GateWindowActionsMixin:
    """Gate editing, navigation, review, compensation, and persistence actions."""

    def change_gate_type(self, _index=None):
        if self.state.draft(self.active_name):
            kind = self.gate_type.currentText()
            channels = list(self.state.draft(self.active_name)["channels"])
            if len(channels) == 1 and kind != "range":
                available = [c for c in self.state.recipe["transforms"] if c not in channels]
                if not available:
                    self.show_gate(self.active_name)
                    self.message.setText("A two-dimensional tool needs a second detector with an explicit transform.")
                    return
                choice, accepted = W.QInputDialog.getItem(
                    self, "Choose Y detector", "Second detector", available, 0, False
                )
                if not accepted:
                    self.show_gate(self.active_name)
                    return
                channels.append(choice)
            self.perform(lambda: self.state.draft_type(self.active_name, kind, channels))
            return
        kind = self.gate_type.currentText()
        try:
            self.flush_bounds()
            before = self.state.counts().get(self.active_name)
            gate = self.state.gate(self.active_name)
            kwargs = {}
            if gate["kind"] == "range" and kind != "range":
                channels = [c for c in self.state.recipe["transforms"] if c != gate["channels"][0]]
                choices = [channel_label(self.state.prepared.sample, c) for c in channels]
                choice, accepted = W.QInputDialog.getItem(
                    self, "Choose Y detector", "Second detector", choices, 0, False
                )
                if not accepted:
                    return
                channel = channels[choices.index(choice)]
                values = self.state.prepared.transformed.loc[
                    self.state.masks()[gate["parent"]], [gate["channels"][0], channel]
                ].to_numpy()
                if not len(values):
                    raise ValueError("Parent contains no events; cannot initialize a two-dimensional gate.")
                lo, hi = np.quantile(values, [0.1, 0.9], axis=0)
                hi = np.maximum(hi, lo + 0.001)
                # Include existing finite X endpoints when replacing an open range.
                low, high = gate["bounds"]
                kwargs = {
                    "y_channel": channel,
                    "y_bounds": [float(lo[1]), float(hi[1])],
                    "x_bounds": [
                        min(float(lo[0]), high - 0.001) if high is not None else float(lo[0]),
                        max(float(hi[0]), low + 0.001) if low is not None else float(hi[0]),
                    ],
                }
            self.state.change_gate_type(self.active_name, kind, **kwargs)
            if hasattr(self, "gating_axes"):
                self.gating_axes()
            self.message.setText(
                f"Gate type changed · {before:,} → {self.state.counts()[self.active_name]:,} events. "
                "Review the boundary and children. Undo restores the previous type."
            )
        except (ValueError, TypeError, KeyError) as error:
            self.message.setText(str(error))
        finally:
            self.show_gate(self.active_name)

    def add_polygon_point(self):
        if not isinstance(self.selector, GatePolygonSelector):
            return
        self.edit_mode()
        self.selector.insert_mode = self.add_point_button.isChecked()
        self.help.setText(
            "Click where the new point belongs; it is inserted along the nearest edge."
            if self.selector.insert_mode
            else POLYGON_HELP
        )

    def redraw_gate(self):
        if self.selector is None:
            return
        self.edit_mode()
        self.add_point_button.setChecked(False)
        if isinstance(self.selector, GatePolygonSelector):
            self.selector.insert_mode = False
            self.selector.clear()
            instruction = "Click points, then the first point to finish."
        else:
            if isinstance(self.selector, (RectangleSelector, SpanSelector, GateEllipseSelector)):
                self.selector.clear()
            instruction = "Drag to draw a replacement gate."
        self.help.setText(instruction + " Counts keep the previous boundary until you finish.")

    def polygon(self, points):
        if self.state.draft(self.active_name):
            self.finish_drawing({"vertices": [[float(x), float(y)] for x, y in points]})
            return
        self.selector.insert_mode = False
        self.add_point_button.setChecked(False)
        self.help.setText(POLYGON_HELP)
        self.perform(
            lambda: self.state.geometry(
                self.active_name, "vertices", [[float(x), float(y)] for x, y in points]
            ),
            False,
        )

    def ellipse(self, spec):
        if self.state.draft(self.active_name):
            self.finish_drawing(spec)
            return
        self.perform(lambda: self.state.geometry_patch(self.active_name, spec), False)

    def rectangle(self, _press, _release):
        if self.state.draft(self.active_name):
            self.finish_drawing({"bounds": list(self.selector.extents)})
            return
        self.perform(
            lambda: self.state.geometry(self.active_name, "bounds", list(self.selector.extents)), False
        )

    def span(self, low, high):
        if self.state.draft(self.active_name):
            self.finish_drawing({"bounds": [float(low), float(high)]})
            return
        limits = self.ax.get_xlim(), self.ax.get_ylim()
        mode = self.range_mode.currentIndex()
        bounds = [None if mode == 1 else float(low), None if mode == 0 else float(high)]
        self.perform(lambda: self.state.geometry(self.active_name, "bounds", bounds))
        self.ax.set_xlim(limits[0])
        self.ax.set_ylim(limits[1])
        self.canvas.draw_idle()

    def update_bound_fields(self):
        mode = self.range_mode.currentIndex()
        self.lower.setVisible(mode != 1)
        self.upper.setVisible(mode != 0)

    def change_range_mode(self):
        self.update_bound_fields()
        # Keep the existing finite threshold when reversing the retained side.
        if not self.lower.text():
            self.lower.setText(self.upper.text())
        if not self.upper.text():
            self.upper.setText(self.lower.text())

    def apply_bounds(self):
        def apply():
            mode = self.range_mode.currentIndex()
            bounds = [
                None if mode == 1 else self.bound_value(self.lower, 0),
                None if mode == 0 else self.bound_value(self.upper, 1),
            ]
            self.state.geometry(self.active_name, "bounds", bounds)

        self.perform(apply)

    def assign(self):
        if self.confirm_mapping.isChecked():
            self.perform(lambda: self.state.assign(self.active_name, self.channel.currentData()))

    def rename_population(self):
        try:
            self.flush_bounds()
            gate = self.state.gate(self.active_name) or self.state.draft(self.active_name)
            if gate is None:
                raise ValueError("Select an assigned population to rename.")
            name, accepted = W.QInputDialog.getText(
                self, "Rename population", "New name (applies to all samples):", text=gate["name"]
            )
            if not accepted:
                return
            old = self.active_name
            self.state.rename_population(old, name)
            name = name.strip()
            if hasattr(self, "summary_population") and self.summary_population.currentText() == old:
                index = self.summary_population.currentIndex()
                self.summary_population.blockSignals(True)
                self.summary_population.setItemText(index, name)
                self.summary_population.blockSignals(False)
            self.rebuild(name)
            self.message.setText("Population renamed. Save to keep this change; Undo restores the old name.")
        except (ValueError, KeyError, TypeError) as error:
            self.message.setText(str(error))

    def travel(self, redo):
        try:
            self.state.travel(redo)
            self.rebuild(self.active_name)
        except (ValueError, OSError, KeyError) as error:
            self.message.setText(str(error))

    def review_next(self):
        def review():
            self.flush_bounds()
            self.state.review(self.active_name)
            index = self.names.index(self.active_name)
            if index + 1 < len(self.names):
                self.gates.setCurrentRow(index + 1)

        self.perform(review)

    def review_all(self):
        def mark_all():
            self.flush_bounds()
            self.state.review_all()

        self.perform(mark_all, redraw=False)
        self.message.setText("All populations in this scope marked reviewed · Undo is available.")

    def edit_mode(self):
        if self.toolbar.mode == "pan/zoom":
            self.toolbar.pan()
        elif self.toolbar.mode == "zoom rect":
            self.toolbar.zoom()
        if self.selector:
            self.selector.set_active(True)
        self.edit_button.setChecked(True)
        self.pan_button.setChecked(False)
        self.zoom_button.setChecked(False)

    def pan_mode(self):
        self.edit_mode()
        if self.selector:
            self.selector.set_active(False)
        self.toolbar.pan()
        self.edit_button.setChecked(False)
        self.pan_button.setChecked(True)

    def zoom_mode(self):
        self.edit_mode()
        if self.selector:
            self.selector.set_active(False)
        self.toolbar.zoom()
        self.edit_button.setChecked(False)
        self.zoom_button.setChecked(True)

    def fit_view(self):
        self.show_gate(self.active_name)

    def matrix_dialog(self, allow_import=True):
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Compensation")
        dialog.resize(640, 420)
        layout = W.QVBoxLayout(dialog)
        layout.addWidget(label("Compensation matrix", "title"))
        layout.addWidget(label(self.compensation_label.text(), "muted"))
        matrix = self.state.prepared.matrix
        if matrix is not None:
            table = W.QTableWidget(len(matrix.detectors), len(matrix.detectors))
            table.setHorizontalHeaderLabels(matrix.detectors)
            table.setVerticalHeaderLabels(matrix.detectors)
            table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
            for i, row in enumerate(matrix.matrix):
                for j, value in enumerate(row):
                    table.setItem(i, j, W.QTableWidgetItem(f"{value:.5g}"))
            layout.addWidget(table)
        info = label(
            "Import a labelled CSV, TSV or JSON spillover matrix. Changing compensation resets gate review.",
            "muted",
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        def load():
            path, _ = W.QFileDialog.getOpenFileName(
                dialog, "Import compensation matrix", "", "Matrix files (*.csv *.tsv *.json)"
            )
            if path:
                try:
                    self.state.compensate(load_matrix(path))
                    self.show_gate(self.active_name)
                    self.message.setText("Matrix applied. Review gates in the new compensated space.")
                    dialog.accept()
                except (ValueError, OSError, KeyError, TypeError) as error:
                    info.setText(str(error))

        if allow_import:
            layout.addWidget(button("Import matrix…", load, True))
        else:
            info.setText(
                "Assigned by compensation_path in the sample sheet. Change that assignment to use another matrix."
            )
        layout.addWidget(button("Done", dialog.accept))
        dialog.exec()

    def import_matrix_from_recipe(self, path=None):
        """Copy an explicit compensation matrix directly from a prior YAML/JSON recipe."""
        if path is None:
            path, _ = W.QFileDialog.getOpenFileName(
                self, "Import compensation matrix from recipe", "", "Recipes (*.yaml *.yml *.json)"
            )
        if not path:
            return
        try:
            spec = load_matrix_from_recipe(path)
            self.flush_bounds()
            self.state.compensate(spec)
            self.show_gate(self.active_name)
            self.message.setText(
                f"Applied compensation matrix from {path}. Review gates in the new compensated space."
            )
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.message.setText(str(error))

    def _jump_unreviewed(self):
        if hasattr(self, "next_draft"):
            self.next_draft()
            return
        for i, name in enumerate(self.names):
            gate = self.state.gate(name)
            if gate is None or not gate.get("reviewed"):
                self.gates.setCurrentRow(i)
                return

    def save_interactive(self):
        """Prompt before closing if any gates remain unreviewed (Draft)."""
        unreviewed = [g["name"] for g in self.state.active_recipe["gates"] if not g.get("reviewed")]
        if unreviewed and not self.state.recipe.get("draft_gates"):
            box = W.QMessageBox(self)
            box.setWindowTitle("Unreviewed populations")
            box.setText(f"{len(unreviewed)} population(s) are still marked Draft (unreviewed).")
            box.setInformativeText(
                "Unreviewed: " + ", ".join(unreviewed) + "\n\nMark them reviewed now, or save as Draft?"
            )
            review_save = box.addButton("Mark all reviewed && save", W.QMessageBox.ButtonRole.AcceptRole)
            save_draft = box.addButton("Save as draft", W.QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(W.QMessageBox.StandardButton.Cancel)
            box.setDefaultButton(review_save)
            box.exec()
            clicked = box.clickedButton()
            if clicked is review_save:
                self.review_all()
            elif clicked is not save_draft:
                return
        self.save()

    def save(self):
        # Commit a typed threshold even if focus has not left the input field.
        gate = self.state.gate(self.active_name)
        try:
            if gate and gate["kind"] == "range":
                mode = self.range_mode.currentIndex()
                bounds = [
                    None if mode == 1 else self.bound_value(self.lower, 0),
                    None if mode == 0 else self.bound_value(self.upper, 1),
                ]
                self.state.geometry(self.active_name, "bounds", bounds)
            self.state.save()
            self.close()
        except (ValueError, OSError, TypeError) as error:
            self.message.setText(f"Not saved: {error}")

    def closeEvent(self, event):
        pending_invalid = False
        if not self.discarding:
            try:
                self.flush_bounds()
            except (ValueError, TypeError):
                pending_invalid = True
        if (self.state.dirty or pending_invalid) and not self.discarding:
            answer = W.QMessageBox.question(
                self,
                "Unsaved gate edits",
                "Save your gate changes before closing?",
                W.QMessageBox.StandardButton.Save
                | W.QMessageBox.StandardButton.Discard
                | W.QMessageBox.StandardButton.Cancel,
                W.QMessageBox.StandardButton.Cancel,
            )
            if answer == W.QMessageBox.StandardButton.Save:
                event.ignore()
                self.save()
                return
            if answer != W.QMessageBox.StandardButton.Discard:
                event.ignore()
                return
            if not self.state.recovery_pending:
                self.state.recovery_path.unlink(missing_ok=True)
        event.accept()
