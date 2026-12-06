"""Analysis, batch-run, compensation, detector, and recipe-switching dialogs for ScreenWindow."""

import copy
from pathlib import Path

from PySide6 import QtCore, QtGui
from PySide6 import QtWidgets as W

from .channel_names import channel_annotation, instrument_name
from .desktop_chrome import button, label


class WorkbenchDialogsMixin:
    """Dialogs and workflows launched from the workbench menus and toolbar."""

    def open_analysis(self):
        from .engine import load_recipe
        from .launcher import Launcher

        dialog = Launcher()
        if dialog.exec() == W.QDialog.Accepted:
            path, records = dialog.selection
            window = type(self)(records, load_recipe(path), None, path)
            self.open_windows = getattr(self, "open_windows", []) + [window]
            window.show()

    def _sibling_recipes(self):
        folder = self.state.path.parent
        if not folder.is_dir():
            return []
        current = self.state.path.resolve()
        found = []
        for path in sorted(folder.iterdir()):
            if not path.is_file() or path.resolve() == current:
                continue
            name = path.name.lower()
            if path.suffix.lower() not in {".yaml", ".yml", ".json"}:
                continue
            if name.endswith((".reproducibility.yaml", ".recovery.json")):
                continue
            if not any(tok in name for tok in ("gate", "recipe")):
                continue
            found.append(path)
        return found

    def _populate_sibling_recipes(self):
        self.sibling_menu.clear()
        siblings = self._sibling_recipes()
        if not siblings:
            empty = self.sibling_menu.addAction("No other recipes in this folder")
            empty.setEnabled(False)
            return
        for path in siblings:
            self.sibling_menu.addAction(path.name, lambda p=path: self.switch_sibling_recipe(p))

    def switch_sibling_recipe(self, recipe_path):
        from .engine import load_recipe
        from .samples import read_samples

        recipe_path = Path(recipe_path)
        folder = recipe_path.parent
        stem = recipe_path.stem
        suffix = stem.removeprefix("gates").removeprefix("recipe").lstrip("_-")
        candidates = [folder / f"samples_{suffix}.csv"] if suffix else []
        candidates.append(folder / "samples.csv")
        sheet = next((c for c in candidates if c.is_file()), None)
        try:
            records = read_samples(sheet) if sheet else copy.deepcopy(self.records)
            loaded = load_recipe(recipe_path)
            window = type(self)(records, loaded, None, recipe_path)
            self.open_windows = getattr(self, "open_windows", []) + [window]
            window.show()
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.message.setText(f"Cannot open {recipe_path.name}: {error}")

    def import_template_dialog(self, source_path=None):
        from .workspace_dialogs import ImportTemplateDialog

        if self.state.sample_scope:
            self.message.setText("Switch Scope to All samples before importing a gate template.")
            return
        if source_path is None:
            source_path, _ = W.QFileDialog.getOpenFileName(
                self,
                "Choose recipe to import gates from",
                str(self.state.path.parent),
                "Recipes (*.yaml *.yml *.json)",
            )
        if not source_path:
            return
        try:
            ImportTemplateDialog(self, Path(source_path)).exec()
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.message.setText(f"Cannot read template recipe: {error}")

    def run_analysis(self):
        from .recipes import require_complete

        try:
            require_complete(self.state.recipe)
        except ValueError as error:
            self.message.setText(str(error))
            return
        parent = W.QFileDialog.getExistingDirectory(
            self, "Choose results location · a new run folder will be created"
        )
        if not parent or not self.save_changes(close=False):
            return
        index = 1
        while (Path(parent) / f"run-{index:03d}").exists():
            index += 1
        self.start_analysis(Path(parent) / f"run-{index:03d}")

    def start_analysis(self, output):
        from .desktop_jobs import AnalysisJob

        self.analysis_job = AnalysisJob(copy.deepcopy(self.records), self.state.path, output, self)
        self.analysis_progress = W.QProgressDialog(
            "Preparing analysis…", "Cancel run", 0, len(self.records) + 1, self
        )
        self.analysis_progress.setAutoClose(False)
        self.analysis_progress.setAutoReset(False)
        self.analysis_progress.canceled.connect(self.cancel_analysis)
        self.analysis_progress.setWindowModality(QtCore.Qt.WindowModal)
        self.analysis_progress.setWindowTitle("Running saved analysis")
        self.centralWidget().setEnabled(False)
        self.analysis_error = None
        self.analysis_report = None
        self.analysis_cancelled = False
        self.analysis_cancelling = False
        self.analysis_job.progress.connect(self.analysis_update)
        self.analysis_job.cancelled.connect(lambda: setattr(self, "analysis_cancelled", True))
        self.analysis_job.completed.connect(lambda path: setattr(self, "analysis_report", path))
        self.analysis_job.failed.connect(lambda message: setattr(self, "analysis_error", message))
        self.analysis_job.finished.connect(self.finish_analysis)
        self.analysis_progress.show()
        self.analysis_job.start()

    def analysis_update(self, done, total):
        self.analysis_progress.setValue(done)
        if not self.analysis_cancelling:
            self.analysis_progress.setLabelText(
                f"Processed {done} of {total} samples."
                + (" Finishing plots and report…" if done == total else "")
            )

    def cancel_analysis(self):
        if not self.analysis_job.isRunning():
            return
        self.analysis_cancelling = True
        self.analysis_job.cancel()
        self.analysis_progress.setLabelText("Cancelling after the current sample and pending plots…")
        self.analysis_progress.setCancelButton(None)
        self.analysis_progress.show()

    def finish_analysis(self):
        self.analysis_progress.close()
        self.centralWidget().setEnabled(True)
        if self.analysis_cancelled:
            self.message.setText("Analysis cancelled. No results were published.")
        elif self.analysis_error:
            self.message.setText(f"Analysis failed: {self.analysis_error}")
        else:
            self.message.setText(f"Analysis complete: {self.analysis_report}")
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.analysis_report))

    def pin_dialog(self):
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Keep reference samples visible")
        layout = W.QVBoxLayout(dialog)
        layout.addWidget(label("Pinned samples stay overlaid across sample and group changes."))
        choices = W.QListWidget()
        for record in self.records:
            item = W.QListWidgetItem(f"{record['sample_id']} · {record['group']}", choices)
            item.setData(QtCore.Qt.UserRole, record["sample_id"])
            item.setCheckState(
                QtCore.Qt.Checked if record["sample_id"] in self.pinned else QtCore.Qt.Unchecked
            )
        layout.addWidget(choices)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == W.QDialog.Accepted:
            self.pinned = {
                choices.item(i).data(QtCore.Qt.UserRole)
                for i in range(choices.count())
                if choices.item(i).checkState() == QtCore.Qt.Checked
            }
            candidate = copy.deepcopy(self.state.recipe)
            candidate.setdefault("display", {})["pinned_samples"] = sorted(self.pinned)
            self.state.apply(candidate)
            self._sync_pin_button()
            self.redraw()

    def axis_ranges_dialog(self):
        from .workspace_dialogs import AxisRangesDialog

        gate = self.state.gate(self.active_name)
        channels = self.display_channels(gate) if gate else list(self.state.recipe["transforms"])
        AxisRangesDialog(self, channels).exec()

    def transform_dialog(self, channel=None):
        from .transform_dialog import TransformDialog

        if self.state.sample_scope:
            self.message.setText("Transforms are shared. Select All samples to change a transform.")
            return None
        self.flush_bounds()
        self.transform_view = TransformDialog(self, channel)
        self.transform_view.preview()
        self.transform_view.open()
        return self.transform_view

    def detectors_dialog(self):
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Acquired detectors and assigned roles")
        dialog.resize(720, 450)
        layout = W.QVBoxLayout(dialog)
        layout.addWidget(label(self.record["sample_id"] + " · Acquired detector names", "title"))
        sample = self.state.prepared.sample
        layout.addWidget(label("Instrument (FCS $CYT): " + instrument_name(sample)))
        table = W.QTableWidget(len(sample.pnn_labels), 4)
        table.setHorizontalHeaderLabels(
            ["Detector (PnN)", "Channel / stain name", "Name source", "Assigned role"]
        )
        roles = self.state.recipe.get("channel_roles", {})
        for i, detector in enumerate(sample.pnn_labels):
            assigned = ", ".join(
                role + (" (unconfirmed)" if not spec.get("confirmed") else "")
                for role, spec in roles.items()
                if spec["detector"] == detector
            )
            annotation = channel_annotation(sample, detector)
            for j, value in enumerate([detector, annotation["name"], annotation["source"], assigned]):
                table.setItem(i, j, W.QTableWidgetItem(str(value)))
        table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch)
        layout.addWidget(table)
        layout.addWidget(button("Done", dialog.accept))
        dialog.exec()

    def compensation_wizard(self):
        from .compensation_wizard import CompensationWizard

        sample = self.state.prepared.sample
        detectors = [sample.pnn_labels[i] for i in sample.fluoro_indices]
        wizard = CompensationWizard(self, detectors)
        if wizard.exec() == W.QDialog.Accepted and wizard.spec is not None:
            try:
                self.apply_draft_matrix(wizard.spec)
            except (ValueError, OSError, KeyError) as error:
                self.message.setText(f"Matrix not applied: {error}")

    def apply_draft_matrix(self, spec):
        """Shared apply step for calculated and edited matrices: one undoable change that resets reviews.

        Sample-sheet compensation_path assignments still take precedence per sample.
        """
        self.flush_bounds()
        self.state.compensate(spec)
        self.show_gate(self.active_name)
        self.message.setText("Matrix applied. Review gates in the new compensated space; save to keep it.")

    def matrix_dialog(self):
        super().matrix_dialog(allow_import=not bool(self.record.get("compensation_path")))

    def compensation_matrix_dialog(self):
        from .compensation_matrix_dialog import CompensationMatrixDialog

        self.flush_bounds()
        self.matrix_view = CompensationMatrixDialog(self)
        self.matrix_view.show()

    def scatter_dialog(self):
        from .scatter_viewer import ScatterDialog

        self.flush_bounds()
        ScatterDialog(self).exec()

    def jump_sample_dialog(self):
        from .workbench_quick_dialogs import SampleJumpDialog

        dialog = SampleJumpDialog(self)
        if dialog.exec() == W.QDialog.Accepted and dialog.selected_index is not None:
            self.sample_choice.setCurrentIndex(dialog.selected_index)

    def anchor_threshold_dialog(self):
        from .workbench_quick_dialogs import AnchorControlDialog

        gate = self.state.gate(self.active_name)
        if not gate or gate["kind"] != "range":
            self.message.setText("Select a 1D threshold or linked split gate to anchor to a control.")
            return
        dialog = AnchorControlDialog(self, gate["parent"], gate["channels"][0])
        if dialog.exec() != W.QDialog.Accepted or dialog.result_threshold is None:
            return
        low, high = gate["bounds"]
        if high is None:
            bounds = [dialog.result_threshold, None]
        elif low is None:
            bounds = [None, dialog.result_threshold]
        else:
            bounds = [dialog.result_threshold, high]
        note = (
            f"Anchored to {dialog.result_record['sample_id']} "
            f"p{dialog.result_percentile:g} on {gate['parent']}."
        )

        def apply_anchor():
            self.state.geometry(self.active_name, "bounds", bounds)
            if not self.state.sample_scope:
                group = gate.get("split_group")
                for g in self.state.recipe["gates"]:
                    if g["name"] == self.active_name or (group and g.get("split_group") == group):
                        g["note"] = note

        self.perform(apply_anchor)
        self.message.setText(note)

    def export_plot_dialog(self, figure=None, default_name="agentflow-plot.png", path=None):
        """Save the active or overview Matplotlib figure as PNG, SVG, or PDF."""
        target_fig = figure if figure is not None else self.figure
        if path is None:
            path, _ = W.QFileDialog.getSaveFileName(
                self,
                "Export plot figure",
                str(self.state.path.parent / default_name),
                "PNG image (*.png);;SVG vector (*.svg);;PDF document (*.pdf)",
            )
        if not path:
            return False
        try:
            target_fig.savefig(path, dpi=300, bbox_inches="tight", facecolor="white")
            self.message.setText(f"Saved plot: {path}")
            return True
        except (OSError, ValueError, TypeError) as error:
            self.message.setText(f"Plot export failed: {error}")
            return False
