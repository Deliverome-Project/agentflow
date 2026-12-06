"""Multi-sample desktop review, population gallery and group overlays."""

import copy

from PySide6 import QtCore, QtGui
from PySide6 import QtWidgets as W

from .desktop import GateWindow
from .quick_draw import QuickDraw
from .samples import SampleSession
from .workbench_chrome import build_workbench_chrome
from .workbench_dialogs import WorkbenchDialogsMixin
from .workbench_gallery import WorkbenchGalleryMixin
from .workbench_plot import WorkbenchPlotMixin
from .workbench_population_dialogs import WorkbenchPopulationDialogsMixin
from .workspace_tools import WorkspaceTools


class ScreenWindow(
    QuickDraw,
    WorkspaceTools,
    WorkbenchGalleryMixin,
    WorkbenchPlotMixin,
    WorkbenchDialogsMixin,
    WorkbenchPopulationDialogsMixin,
    GateWindow,
):
    def __init__(self, records, recipe, name, path):
        self.session = SampleSession(records)
        self.records = records
        self.record = records[0]
        self.pinned = set(recipe.get("display", {}).get("pinned_samples", []))
        self.ready = False
        self.gallery_pending = False
        prepared, _ = self.session.get(self.record, recipe)
        super().__init__(prepared, recipe, name, path)
        self._gallery_work = None
        self._gallery_timer = QtCore.QTimer(self)
        self._gallery_timer.setSingleShot(True)
        self._gallery_timer.timeout.connect(self._prepare_gallery)
        build_workbench_chrome(self, records, recipe)
        self._install_shortcuts()
        self.init_quick_draw()
        self.show_gate(self.active_name)
        self.init_workspace_tools()

    def _install_shortcuts(self):
        for key, callback in [
            ("Ctrl+Up", lambda: self.step_population(-1)),
            ("Ctrl+Down", lambda: self.step_population(1)),
            ("Ctrl+K", self.jump_sample_dialog),
        ]:
            action = QtGui.QAction(self)
            action.setShortcut(QtGui.QKeySequence(key))
            action.triggered.connect(callback)
            self.addAction(action)

    def _typing_in_input(self):
        focused = W.QApplication.focusWidget()
        return isinstance(focused, (W.QLineEdit, W.QAbstractSpinBox, W.QTextEdit, W.QPlainTextEdit))

    def keyPressEvent(self, event):
        if not self._typing_in_input() and not (
            event.modifiers()
            & (QtCore.Qt.KeyboardModifier.ControlModifier | QtCore.Qt.KeyboardModifier.MetaModifier)
        ):
            key = event.key()
            if key in (QtCore.Qt.Key.Key_Left, QtCore.Qt.Key.Key_BracketLeft):
                self.step_sample(-1)
                event.accept()
                return
            if key in (QtCore.Qt.Key.Key_Right, QtCore.Qt.Key.Key_BracketRight):
                self.step_sample(1)
                event.accept()
                return
            if key == QtCore.Qt.Key.Key_R and self.review_button.isEnabled():
                self.review_next()
                event.accept()
                return
            if key == QtCore.Qt.Key.Key_P:
                self.pin_button.click()
                event.accept()
                return
            if key == QtCore.Qt.Key.Key_F:
                self.focus_plot.toggle()
                event.accept()
                return
            if key == QtCore.Qt.Key.Key_N:
                self.start_quick_draw("polygon")
                event.accept()
                return
            if key == QtCore.Qt.Key.Key_F2:
                self.rename_population()
                event.accept()
                return
        super().keyPressEvent(event)

    def step_population(self, delta):
        if not self.names:
            return
        index = self.names.index(self.active_name) if self.active_name in self.names else 0
        target = index + delta
        if 0 <= target < len(self.names):
            self.gates.setCurrentRow(target)

    def toggle_pin_current(self):
        sample_id = self.record["sample_id"]
        if sample_id in self.pinned:
            self.pinned.remove(sample_id)
        else:
            self.pinned.add(sample_id)
        candidate = copy.deepcopy(self.state.recipe)
        candidate.setdefault("display", {})["pinned_samples"] = sorted(self.pinned)
        self.state.apply(candidate, label="pin reference" if sample_id in self.pinned else "unpin reference")
        self._sync_pin_button()
        self.redraw()

    def _sync_pin_button(self):
        pinned_here = self.record["sample_id"] in self.pinned
        self.pin_button.blockSignals(True)
        self.pin_button.setChecked(pinned_here)
        count = len(self.pinned)
        self.pin_button.setText(
            f"Pinned ({count})" if pinned_here else (f"Pin ({count})" if count else "Pin")
        )
        self.pin_button.blockSignals(False)

    def closeEvent(self, event):
        if getattr(self, "analysis_job", None) is not None and self.analysis_job.isRunning():
            event.ignore()
            return
        super().closeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "ready", False):
            compact = self.height() < 760
            self.stack.setMinimumHeight(180 if compact else 320)
            self.help.setVisible(not compact)
            self.canvas.setMinimumHeight(90 if compact else 180)
            self.main_layout.setSpacing(4 if compact else 5)
            self.note.setVisible(False)
            self.scope.setVisible(False)
            self.request_gallery()

    def eventFilter(self, watched, event):
        if watched is getattr(self, "gallery_canvas", None) and event.type() == QtCore.QEvent.Resize:
            self.request_gallery()
        return super().eventFilter(watched, event)

    def toggle_focus(self, checked):
        if not self.ready:
            return
        self.gallery_panel.setVisible(not checked)
        if not checked:
            self.request_gallery()
        self.canvas.draw_idle()

    def next_draft(self):
        start = self.names.index(self.active_name)
        candidates = self.names[start + 1 :] + self.names[: start + 1]
        for name in candidates:
            gate = self.state.gate(name)
            if gate is None or not gate.get("reviewed"):
                self.gates.setCurrentRow(self.names.index(name))
                return
        self.message.setText("All populations in this sample are reviewed.")

    def step_sample(self, step):
        records = self.selected_records()
        if not records:
            return
        index = records.index(self.record) if self.record in records else (-1 if step > 0 else len(records))
        target = index + step
        if 0 <= target < len(records):
            self.sample_choice.setCurrentIndex(self.records.index(records[target]))

    def select_parent(self):
        gate = self.state.gate(self.active_name) or self.state.draft(self.active_name)
        if gate and gate["parent"] in self.names:
            self.gates.setCurrentRow(self.names.index(gate["parent"]))

    def ancestry(self):
        gates = {g["name"]: g for g in self.state.active_recipe["gates"]}
        lineage = []
        name = self.active_name
        while name in gates:
            lineage.append(gates[name])
            name = gates[name]["parent"]
        return lineage[::-1]

    def change_scope(self, index):
        if not self.ready:
            return
        try:
            self.flush_bounds()
        except ValueError as error:
            self.edit_scope.blockSignals(True)
            self.edit_scope.setCurrentIndex(int(self.state.sample_scope))
            self.edit_scope.blockSignals(False)
            self.message.setText(str(error))
            return
        self.state.sample_scope = bool(index)
        self.show_gate(self.active_name)

    def reset_exception(self):
        try:
            self.flush_bounds()
            self.state.reset_override(self.active_name)
            self.show_gate(self.active_name)
        except (ValueError, OSError, TypeError) as error:
            self.message.setText(str(error))

    def save(self):
        self.save_changes(close=True)

    def save_changes(self, close=False):
        try:
            self.flush_bounds()
            candidate = copy.deepcopy(self.state.recipe)
            candidate["display"] = {
                "view_channels": getattr(self, "view_channels", {}),
                "pinned_samples": sorted(self.pinned),
                "focus_plot": self.focus_plot.isChecked(),
                "gallery_mode": self.gallery_mode.currentText(),
                "summary_population": self.summary_population.currentText(),
                "summary_follow": self.summary_follow.isChecked(),
                "summary_detector": self.summary_detector.currentData(),
                "summary_statistic": self.summary_statistic.currentText(),
                "fit_axes": self.fit_axes.isChecked(),
                "axis_ranges": getattr(self, "axis_ranges", {}),
                "plot_type": self.plot_type.currentText(),
                "range_y_channel": self.range_y.currentData(),
                "point_size": self.point_size.value(),
                "opacity": self.opacity.value(),
                "normalization": self.normalization.currentText(),
                "x_scale": self.x_scale.currentText(),
                "y_scale": self.y_scale.currentText(),
            }
            self.state.apply(candidate)
            self.state.save()
            self.message.setText("Saved. You can continue editing or run this analysis.")
            if close:
                self.close()
            return True
        except (ValueError, OSError, TypeError) as error:
            self.message.setText(f"Not saved: {error}")
            return False

    def travel(self, redo):
        try:
            self.state.travel(redo)
            self.pinned = set(self.state.recipe.get("display", {}).get("pinned_samples", []))
            self._sync_pin_button()
            self.rebuild(self.active_name)
        except (ValueError, OSError, KeyError) as error:
            self.message.setText(str(error))


def run_workbench(records, recipe, name, path):
    app = W.QApplication.instance() or W.QApplication([])
    app.setApplicationName("Agentflow")
    window = ScreenWindow(records, recipe, name, path)
    window.show()
    app.exec()
    return window.state.saved
