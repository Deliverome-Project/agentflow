"""Discoverable workspace actions, navigation and recovery UI."""

import copy
import html

from PySide6 import QtCore
from PySide6 import QtWidgets as W

from .channel_names import available_detectors, channel_label
from .desktop import set_badge_state


class WorkspaceTools:
    def init_workspace_tools(self):
        self.view_channels = copy.deepcopy(self.state.recipe.get("display", {}).get("view_channels", {}))
        self.breadcrumbs = self.subtitle
        self.breadcrumbs.setTextFormat(QtCore.Qt.RichText)
        self.breadcrumbs.setTextInteractionFlags(
            QtCore.Qt.LinksAccessibleByMouse | QtCore.Qt.LinksAccessibleByKeyboard
        )
        self.breadcrumbs.setOpenExternalLinks(False)
        self.breadcrumbs.linkActivated.connect(lambda index: self.gates.setCurrentRow(int(index)))
        self.gates.itemDoubleClicked.connect(lambda *_: self.explore_population())
        self.sample_choice.setEditable(True)
        self.sample_choice.setInsertPolicy(W.QComboBox.NoInsert)
        self.sample_choice.completer().setFilterMode(QtCore.Qt.MatchContains)
        self.sample_choice.completer().setCompletionMode(W.QCompleter.PopupCompletion)
        for i, record in enumerate(self.records):
            text = " · ".join(
                dict.fromkeys(
                    str(record[k])
                    for k in ("sample_id", "condition", "group", "plate", "well")
                    if record.get(k)
                )
            )
            self.sample_choice.setItemText(i, text)
        menu = W.QMenu(self)
        menu.addAction("Explore scatterplot…", self.scatter_dialog)
        menu.addAction("Ratio gate…", self.ratio_dialog)
        menu.addAction("Quadrants…", self.quadrant_dialog)
        menu.addSeparator()
        menu.addAction("Compare with control…", self.compare_control)
        menu.addAction("Highlight population on parent…", self.backgate)
        menu.addAction("Browse and review samples…", self.sample_browser)
        menu.addAction("Return to gating axes", self.gating_axes)
        menu.addSeparator()
        menu.addAction("Save checkpoint…", self.save_checkpoint)
        menu.addAction("Restore checkpoint…", self.restore_checkpoint)
        menu.addAction("Recover unsaved changes…", self.recover_changes)
        menu.addAction("Discard recovery copy…", self.discard_recovery)
        menu.addSeparator()
        menu.addAction(
            "Drawing instructions", lambda: W.QMessageBox.information(self, "Drawing", self.help.text())
        )
        # Replace the compact help button with one small, labeled tools menu.
        self.gate_help_button.clicked.disconnect()
        self.gate_help_button.setText("Tools")
        self.gate_help_button.setFixedWidth(74)
        self.gate_help_button.setMenu(menu)
        self.gate_help_button.setAccessibleName("Population tools")
        self.analysis_menu.addMenu(menu).setText("Population tools")
        self.scope_badge = self.review_badge
        self.canvas.mpl_connect("pick_event", self.axis_picked)
        self.canvas.mpl_connect("button_press_event", self.drill_plot)
        self.show_gate(self.active_name)
        if self.state.recovery_pending:
            self.message.setText(
                "Unsaved work is available. Tools → Recover unsaved changes, or discard the recovery copy."
            )

    def update_breadcrumbs(self):
        gate = self.state.gate(self.active_name) or self.state.draft(self.active_name)
        if not gate:
            return
        lineage = [gate]
        while lineage[-1]["parent"] != "root":
            lineage.append(self.state.gate(lineage[-1]["parent"]))
        ordered = list(reversed(lineage))
        links = []
        for i, g in enumerate(ordered):
            text = html.escape(self.population_title(g["name"]))
            is_last = i == len(ordered) - 1
            style = (
                "color:#922038; font-weight:600; text-decoration:none;"
                if is_last
                else "color:#6f5d5a; text-decoration:none;"
            )
            if g["name"] in self.names:
                links.append(f'<a href="{self.names.index(g["name"])}" style="{style}">{text}</a>')
            else:
                links.append(f'<span style="{style}">{text}</span>')
        sep = '<span style="color:#b8aaab;"> › </span>'
        self.breadcrumbs.setText(f'<span style="color:#6f5d5a;">All events</span>{sep}' + sep.join(links))
        self.update_scope_badge()
        self.ax.xaxis.label.set_picker(8)
        self.ax.yaxis.label.set_picker(8)
        gate = self.state.gate(self.active_name)
        if gate:
            self.ax.xaxis.label.set_text(self.ax.xaxis.label.get_text() + " ›")
            if len(self.display_channels(gate)) == 2:
                self.ax.yaxis.label.set_text(self.ax.yaxis.label.get_text() + " ›")

    def update_scope_badge(self):
        gate = self.state.gate(self.active_name)
        exceptions = self.state.recipe.get("sample_overrides", {}).get(self.record["sample_id"], {})
        is_exception = bool(gate and gate["name"] in exceptions)
        if self.state.draft(self.active_name):
            status, badge_state = "Not drawn", "draft"
        elif gate and gate.get("reviewed"):
            status, badge_state = "✓ Reviewed", "exception" if is_exception else "reviewed"
        else:
            status, badge_state = "Draft", "exception" if is_exception else "draft"
        scope = "this sample" if self.state.sample_scope else f"{len(self.records)} samples"
        self.scope_badge.setText(f"{status} · {scope}")
        set_badge_state(self.scope_badge, badge_state)

    def axis_picked(self, event):
        if event.artist not in (self.ax.xaxis.label, self.ax.yaxis.label):
            return
        gate = self.state.gate(self.active_name)
        if gate is None:
            self.message.setText("Finish drawing before exploring different axes.")
            return
        channels = list(self.display_channels(gate))
        index = 0 if event.artist is self.ax.xaxis.label else 1
        if index >= len(channels):
            return
        detectors = available_detectors(self.state.prepared.sample, self.state.recipe)
        labels = [channel_label(self.state.prepared.sample, c) for c in detectors]
        choice, ok = W.QInputDialog.getItem(
            self,
            "Display detector",
            "Explore on detector (gate stays unchanged)",
            labels,
            detectors.index(channels[index]),
            False,
        )
        if not ok:
            return
        selected = detectors[labels.index(choice)]
        if index == 1 and gate["kind"] == "range" and gate["name"] not in self.view_channels:
            if selected == gate["channels"][0]:
                self.message.setText("Choose a Y display detector distinct from the gate detector.")
                return
            if selected not in self.state.recipe["transforms"]:
                self.state.ensure_transforms([selected])
            if self.range_y.findData(selected) < 0:
                self.range_y.addItem(channel_label(self.state.prepared.sample, selected), selected)
            self.range_y.setCurrentIndex(self.range_y.findData(selected))
            return
        channels[index] = selected
        if len(set(channels)) != len(channels):
            self.message.setText("Choose distinct display detectors.")
            return
        if selected not in self.state.recipe["transforms"]:
            self.state.ensure_transforms([selected])
        self.view_channels[self.active_name] = channels
        self.redraw()

    def drill_plot(self, event):
        if event.dblclick and event.inaxes == self.ax and self.state.gate(self.active_name):
            # Polygon double-click belongs to the drawing tool while replacing a gate.
            from .gate_selectors import GatePolygonSelector

            if isinstance(self.selector, GatePolygonSelector) and not self.selector._selection_completed:
                return
            QtCore.QTimer.singleShot(0, self.explore_population)

    def explore_population(self):
        if self.state.gate(self.active_name):
            self.scatter_dialog()

    def quadrant_dialog(self):
        from .workspace_dialogs import QuadrantDialog

        self.flush_bounds()
        QuadrantDialog(self).exec()

    def compare_control(self):
        from .workspace_dialogs import ComparisonDialog

        if self.state.gate(self.active_name):
            self.flush_bounds()
            ComparisonDialog(self).exec()

    def backgate(self):
        from .workspace_dialogs import ComparisonDialog

        if self.state.gate(self.active_name):
            self.flush_bounds()
            ComparisonDialog(self, backgate=True).exec()

    def sample_browser(self):
        from .sample_browser import SampleBrowser

        self.flush_bounds()
        SampleBrowser(self).exec()
