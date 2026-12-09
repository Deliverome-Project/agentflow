"""Native desktop gate review with an embedded Matplotlib canvas.

Imported only by the optional edit command; batch use never requires Qt.
"""

import re

import numpy as np
from matplotlib.widgets import RectangleSelector, SpanSelector
from PySide6 import QtWidgets as W

from .channel_names import add_detector_choices, channel_label
from .desktop_actions import POLYGON_HELP, GateWindowActionsMixin
from .desktop_chrome import (
    ActivePageStack,
    build_gate_window_chrome,
    button,
    label,
    set_badge_state,
    vdivider,
)
from .draft_editor import DraftEditor
from .editor_state import EditorState
from .ellipse import ellipse_bounds
from .ellipse_selector import ELLIPSE_HELP, GateEllipseSelector
from .gate_selectors import GatePolygonSelector
from .plots import draw_population
from .recovery_editor import RecoveryEditor
from .theme import BERRY, CORAL
from .threshold import ThresholdSelector
from .workflow import ROLES

__all__ = [
    "POLYGON_HELP",
    "TITLES",
    "ActivePageStack",
    "GateWindow",
    "button",
    "label",
    "run_editor",
    "set_badge_state",
    "vdivider",
]

TITLES = {
    "cells": "Cells",
    "singlets": "Singlets",
    "live": "Live / dead",
    "gfp": "GFP",
    "mscarlet": "mScarlet",
    "cy5": "Cy5",
}


class GateWindow(GateWindowActionsMixin, DraftEditor, RecoveryEditor, W.QMainWindow):
    def __init__(self, prepared, recipe, name, path):
        super().__init__()
        self.state = EditorState(prepared, recipe, path)
        self.selector = None
        self.discarding = False
        build_gate_window_chrome(self, prepared, recipe)
        self.rebuild(name)
        self.init_recovery_tools()

    def rebuild(self, name=None):
        actual = [g["name"] for g in self.state.recipe["gates"]]
        pending = [
            g["name"]
            for g in self.state.recipe.get("pending_gates", []) + self.state.recipe.get("draft_gates", [])
        ]
        order = ["cells", "singlets", *ROLES]
        self.names = [n for n in order if n in actual + pending]
        self.names += [n for n in actual + pending if n not in self.names]
        self.gates.blockSignals(True)
        self.gates.populate(
            self.names, self.state.recipe["gates"] + self.state.recipe.get("draft_gates", []), TITLES
        )
        row = self.names.index(name) if name in self.names else 0
        self.gates.setCurrentRow(row)
        self.gates.blockSignals(False)
        self.show_gate(self.names[row])

    def change_row(self, row):
        if row >= 0:
            try:
                self.flush_bounds()
            except (ValueError, TypeError) as error:
                self.message.setText(f"Fix the threshold before changing gates: {error}")
                self.gates.blockSignals(True)
                self.gates.setCurrentRow(self.names.index(self.active_name))
                self.gates.blockSignals(False)
                return
            self.show_gate(self.names[row])

    def bound_value(self, field, index):
        # Short display text must not round an untouched saved coordinate.
        bounds = self.state.gate(self.active_name)["bounds"]
        for original in (bounds[index], bounds[1 - index]):
            if original is not None and field.text() == f"{original:.8g}":
                return original
        return float(field.text())

    def flush_bounds(self):
        if not hasattr(self, "active_name"):
            return
        gate = self.state.gate(self.active_name)
        if gate and gate["kind"] == "range":
            mode = self.range_mode.currentIndex()
            bounds = [
                None if mode == 1 else self.bound_value(self.lower, 0),
                None if mode == 0 else self.bound_value(self.upper, 1),
            ]
            self.state.geometry(self.active_name, "bounds", bounds)

    def population_title(self, name, sample=None):
        gate = self.state.gate(name)
        if gate and gate.get("label"):
            return gate["label"]
        sample = sample if sample is not None else self.state.prepared.sample
        if gate and name in gate.get("channels", []) and name in sample.pnn_labels:
            return channel_label(sample, name)
        return TITLES.get(name, name.replace("_", " "))

    def show_gate(self, name):
        self.active_name = name
        if self.selector:
            self.selector.disconnect_events()
        self.selector = None
        self.toolbar.mode and self.edit_mode()
        self.ax.clear()
        gate = self.state.gate(name)
        if self.state.draft(name):
            self.show_draft(name)
            return
        editable = bool(gate and gate["kind"] in {"rectangle", "polygon", "ellipse", "range"})
        is_split = bool(gate and gate.get("split_group"))
        self.gate_type.setEnabled(editable and not is_split)
        self.gate_type.setPlaceholderText(gate["kind"] if gate else "Not assigned")
        self.gate_type.setCurrentIndex(self.gate_type.findText(gate["kind"]) if editable else -1)
        self.add_point_button.setChecked(False)
        self.add_point_button.setEnabled(bool(gate and gate["kind"] == "polygon"))
        self.redraw_gate_button.setEnabled(editable and not is_split)
        mapping = self.state.recipe.get("channel_roles", {}).get(name)
        uncertain = mapping is not None and not mapping.get("confirmed", False)
        self.title.setText(self.population_title(name) + (" candidate" if uncertain else ""))
        self.bounds_widget.setVisible(bool(gate and gate["kind"] == "range"))
        self.review_button.setEnabled(gate is not None)
        if gate is None:
            self._show_pending_gate(name)
            return
        self.stack.setCurrentIndex(0)
        self.subtitle.setText(
            "Parent: "
            + TITLES.get(gate["parent"], gate["parent"]).replace("root", "All events")
            + "  ·  "
            + " × ".join(channel_label(self.state.prepared.sample, c) for c in gate["channels"])
        )
        if uncertain:
            self.subtitle.setText(self.subtitle.text() + "  ·  Dye mapping unconfirmed")
        parent = self.state.masks()[gate["parent"]]
        self.draw_active(gate, parent)
        for axis, channel in zip((self.ax.xaxis, self.ax.yaxis), gate["channels"], strict=False):
            axis.set_label_text(
                f"{channel_label(self.state.prepared.sample, channel)}  ·  "
                f"{self.state.recipe['transforms'][channel]['kind']}"
            )
        help_text = self._attach_selector(gate)
        self.help.setText(help_text)
        self.note.setText(
            gate.get("note", "Counts use every event; the saved recipe also drives batch analysis.")
        )
        self.edit_mode()
        self.refresh()
        self.finish_plot(gate)
        self.canvas.draw_idle()

    def _show_pending_gate(self, name):
        self.stack.setCurrentIndex(1)
        entry = next(p for p in self.state.recipe["pending_gates"] if p["name"] == name)
        self.pending_reason.setText(entry["reason"])
        self.subtitle.setText("Detector not assigned · Not analyzed")
        self.channel.clear()
        used = {
            re.sub(r"-[AHW]$", "", value["detector"])
            for value in self.state.recipe.get("channel_roles", {}).values()
        }
        available = [
            self.state.prepared.sample.pnn_labels[i]
            for i in self.state.prepared.sample.fluoro_indices
            if re.sub(r"-[AHW]$", "", self.state.prepared.sample.pnn_labels[i]) not in used
        ]
        add_detector_choices(self.channel, self.state.prepared.sample, available)
        self.confirm_mapping.setEnabled(bool(available))
        if not available:
            self.pending_reason.setText(
                entry["reason"] + " No unassigned fluorescence detector is available in this sample."
            )
        self.confirm_mapping.setChecked(False)
        self.assign_button.setEnabled(False)
        self.note.setText("Use the acquisition panel or controls to confirm dye assignments.")
        self.count.setText("—")
        self.percent.setText("No population count")
        self.refresh()

    def _attach_selector(self, gate):
        kind = gate["kind"]
        if kind == "polygon":
            self.ax.update_datalim(gate["vertices"])
            self.ax.autoscale_view()
            self.selector = GatePolygonSelector(
                self.ax,
                self.polygon,
                useblit=True,
                props={"color": CORAL, "linewidth": 2},
                handle_props={"markerfacecolor": "white", "markeredgecolor": BERRY, "markersize": 8},
                grab_range=15,
            )
            self.selector.verts = gate["vertices"]
            return POLYGON_HELP
        if kind == "ellipse":
            x0, x1, y0, y1 = ellipse_bounds(gate["center"], gate["radii"], gate["angle"])
            self.ax.update_datalim([[x0, y0], [x1, y1]])
            self.ax.autoscale_view()
            self.selector = GateEllipseSelector(
                self.ax,
                self.ellipse,
                interactive=True,
                edgecolor=BERRY,
                facecolor=CORAL,
                grab_range=15,
            )
            self.selector.set_ellipse(gate["center"], gate["radii"], gate["angle"])
            return ELLIPSE_HELP
        if kind == "rectangle":
            a, b, c, d = gate["bounds"]
            self.ax.update_datalim([[a, c], [b, d]])
            self.ax.autoscale_view()
            self.selector = RectangleSelector(
                self.ax,
                self.rectangle,
                interactive=True,
                useblit=True,
                drag_from_anywhere=True,
                button=[1],
                grab_range=15,
                handle_props={"markersize": 8},
                props={"facecolor": CORAL, "edgecolor": BERRY, "alpha": 0.2, "linewidth": 2},
            )
            self.selector.extents = gate["bounds"]
            return "Drag a corner or edge to resize. Drag inside to move; drag outside to draw a new gate."
        if kind == "quadrant":
            from .plot_views import draw_boundary

            draw_boundary(self.ax, gate, recipe=self.state.recipe)
            return "Linked quadrants. Use Quadrants… to adjust both thresholds for all four populations."
        if kind == "ratio":
            from .plot_views import draw_boundary

            draw_boundary(self.ax, gate, recipe=self.state.recipe)
            return (
                "Ratio uses signal before display transforms. Use GFP / Cy5… to edit ratio bounds "
                "and denominator cutoff. Saving does not mark gates reviewed."
            )
        if kind == "boolean":
            expr = (
                f"NOT {gate['references'][0]}"
                if gate["operation"] == "not"
                else (" " + gate["operation"].upper() + " ").join(gate["references"])
            )
            return f"Boolean population: {expr}. Adjust its defining gate(s) to change membership."
        low, high = gate["bounds"]
        for value in (low, high):
            if value is not None:
                self.ax.update_datalim([[value, 0]])
        self.ax.autoscale_view()
        self.range_mode.blockSignals(True)
        self.range_mode.setCurrentIndex(0 if high is None else 1 if low is None else 2)
        self.range_mode.setEnabled(not bool(gate.get("split_group")))
        self.range_mode.blockSignals(False)
        self.lower.setText("" if low is None else f"{low:.8g}")
        self.upper.setText("" if high is None else f"{high:.8g}")
        self.update_bound_fields()
        self.selector = SpanSelector(
            self.ax,
            self.span,
            "horizontal",
            interactive=True,
            useblit=True,
            drag_from_anywhere=True,
            props={"facecolor": CORAL, "alpha": 0.1},
            handle_props={"color": BERRY, "linewidth": 2},
        )
        xmin, xmax = self.ax.get_xlim()
        self.selector.extents = (xmin if low is None else low, xmax if high is None else high)
        if low is None or high is None:
            self.selector.set_visible(False)
            self.selector.disconnect_events()
            self.selector = ThresholdSelector(
                self.ax, high if low is None else low, low is None, self.span, BERRY
            )
        return "Drag the shaded edge to set a threshold, or enter an exact value below. Units are transformed."

    def draw_active(self, gate, parent):
        draw_population(
            self.ax, self.state.prepared, gate, parent, self.state.recipe.get("display"), self.state.recipe
        )

    def finish_plot(self, gate):
        pass

    def refresh(self):
        counts = self.state.counts()
        for i, name in enumerate(self.names):
            gate = self.state.gate(name)
            is_draft = bool(self.state.draft(name))
            reviewed = bool(gate and gate.get("reviewed"))
            glyph = "◌" if is_draft or gate is None else ("✓" if reviewed else "○")
            suffix = (
                "Not drawn"
                if is_draft
                else "Not assigned"
                if gate is None
                else ("Reviewed" if reviewed else "Draft")
            )
            exception = name in self.state.recipe.get("sample_overrides", {}).get(self.state.sample_id, {})
            ownership = "Exception" if exception else "Shared"
            if gate:
                parent_count = counts[gate["parent"]]
                pct = f"{100 * counts[name] / parent_count:.1f}%" if parent_count else "—"
                detail = f"{pct} · {counts[name]:,}"
                if exception:
                    detail += " · Exc"
                tooltip = (
                    f"{name} · {suffix} · {counts[name]:,} ({ownership})\n"
                    f"Parent: {gate['parent']} · {pct} of parent\n"
                    f"Detectors: {', '.join(gate['channels'])}"
                )
            else:
                detail = suffix
                tooltip = f"{name} · {suffix}"
            self.gates.set_population_text(i, f"{glyph} {self.population_title(name)}", detail, tooltip)
        self.gates.doItemsLayout()
        if self.gates.currentItem():
            self.gates.scrollToItem(self.gates.currentItem())
        gate = self.state.gate(self.active_name)
        if gate:
            count, parent = counts[gate["name"]], counts[gate["parent"]]
            self.count.setText(f"{count:,}")
            self.percent.setText(
                f"events  ·  {100 * count / parent:.2f}% of {parent:,} parent"
                if parent
                else "events  ·  parent is empty"
            )
            self.review_badge.setText("✓ Reviewed" if gate.get("reviewed") else "Draft gate")
            set_badge_state(self.review_badge, "reviewed" if gate.get("reviewed") else "draft")
        else:
            set_badge_state(self.review_badge, "draft")
        total_gates = len(self.state.recipe["gates"])
        reviewed_count = sum(bool(g.get("reviewed")) for g in self.state.active_recipe["gates"])
        remaining = total_gates - reviewed_count
        self.progress.setText(f"{reviewed_count} of {total_gates} reviewed")
        self.review_all_button.setEnabled(remaining > 0)
        if remaining > 0:
            self.unreviewed_pill.setText(f"{remaining} unreviewed")
            self.unreviewed_pill.show()
        else:
            self.unreviewed_pill.hide()
        spec = self.state.recipe["compensation"]
        mode = spec["mode"]
        matrix = self.state.prepared.matrix
        text = {"none": "Uncompensated", "fcs": "From sample", "matrix": "Imported matrix"}[mode]
        short = {"none": "Comp: None", "fcs": "Comp: FCS", "matrix": "Comp: Matrix"}[mode]
        if matrix is not None and np.allclose(matrix.matrix, np.eye(len(matrix.detectors))):
            text += "\nIdentity matrix · no correction"
            short += " (identity)"
        self.compensation_label.setText(text)
        self.comp_button.setText(short)
        self.comp_button.setToolTip(text + "\nClick to view, import, calculate, or check compensation.")
        self.undo_button.setToolTip("Undo " + (self.state.history_labels[-1] if self.state.history_labels else ""))
        self.undo_button.setText("Undo " + self.state.history_labels[-1] if self.state.history_labels else "Undo")
        self.redo_button.setToolTip("Redo " + (self.state.future_labels[-1] if self.state.future_labels else ""))
        self.undo_button.setEnabled(bool(self.state.history))
        self.redo_button.setEnabled(bool(self.state.future))
        self.save_button.setText("Save changes && close" if self.state.dirty else "Save && close")
        self.after_refresh()

    def after_refresh(self):
        pass

    def perform(self, action, redraw=True):
        try:
            before = self.state.counts().get(self.active_name)
            action()
            after = self.state.counts().get(self.active_name)
            if redraw:
                self.show_gate(self.active_name)
            else:
                self.refresh()
            text = "Unsaved changes · Undo is available." if self.state.dirty else "No unsaved changes."
            if before is not None and after is not None and before != after:
                text = f"{before:,} → {after:,} events ({after - before:+,}) · Undo is available."
            if self.state.recovery_error:
                text += " Recovery could not be saved: " + self.state.recovery_error
            self.message.setText(text)
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.message.setText(str(error))


def run_editor(prepared, recipe, name, path):
    app = W.QApplication.instance() or W.QApplication([])
    app.setApplicationName("Agentflow")
    window = GateWindow(prepared, recipe, name, path)
    window.show()
    app.exec()
    return window.state.saved
