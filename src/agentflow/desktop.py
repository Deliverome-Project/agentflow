"""Native desktop gate review with an embedded Matplotlib canvas.

Imported only by the optional edit command; batch use never requires Qt.
"""

import re

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.widgets import RectangleSelector, SpanSelector
from PySide6 import QtCore, QtGui
from PySide6 import QtWidgets as W

from .channel_names import add_detector_choices, channel_label
from .compensation import load_matrix
from .draft_editor import DraftEditor
from .editor_state import EditorState
from .gate_selectors import POLYGON_HELP as SELECTOR_POLYGON_HELP
from .gate_selectors import GatePolygonSelector
from .plots import draw_population
from .population_tree import PopulationTree
from .recovery_editor import RecoveryEditor
from .theme import ASSETS, BERRY, CORAL, desktop_style, setup_plots
from .threshold import ThresholdSelector
from .workflow import ROLES

POLYGON_HELP = SELECTOR_POLYGON_HELP.replace(
    "Ctrl+click adds a vertex", "Add point, then click (or Ctrl+click) adds a vertex"
)

TITLES = {
    "cells": "Cells",
    "singlets": "Singlets",
    "live": "Live / dead",
    "gfp": "GFP",
    "mscarlet": "mScarlet",
    "cy5": "Cy5",
}


def label(text="", style=None):
    result = W.QLabel(text)
    result.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    if style:
        result.setObjectName(style)
    return result


def button(text, callback, primary=False, style=None):
    result = W.QPushButton(text.replace("&", "&&"))
    result.clicked.connect(callback)
    if style:
        result.setObjectName(style)
    elif primary:
        result.setObjectName("primary")
    return result


def vdivider():
    line = W.QFrame(objectName="divider")
    line.setFrameShape(W.QFrame.Shape.VLine)
    return line


def set_badge_state(widget, state):
    if widget.property("state") != state:
        widget.setProperty("state", state)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


class ActivePageStack(W.QWidget):
    """Only the visible page participates in layout sizing."""

    def __init__(self):
        super().__init__()
        self.pages = []
        self.index = -1
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

    def addWidget(self, page):
        page.setParent(self)
        page.hide()
        self.pages.append(page)
        if self.index < 0:
            self.setCurrentIndex(0)

    def currentIndex(self):
        return self.index

    def setCurrentIndex(self, index):
        if self.index == index:
            return
        if self.index >= 0:
            old = self.pages[self.index]
            self.layout().removeWidget(old)
            old.hide()
        self.index = index
        self.layout().addWidget(self.pages[index])
        self.pages[index].show()
        self.updateGeometry()


class GateWindow(DraftEditor, RecoveryEditor, W.QMainWindow):
    def __init__(self, prepared, recipe, name, path):
        super().__init__()
        setup_plots()
        for font in ASSETS.glob("*.ttf"):
            QtGui.QFontDatabase.addApplicationFont(str(font))
        self.state = EditorState(prepared, recipe, path)
        self.selector = None
        self.discarding = False
        self.setWindowTitle("Agentflow · Gate review")
        self.resize(1260, 840)
        self.setMinimumSize(980, 620)
        self.setStyleSheet(desktop_style())
        root = W.QWidget(objectName="root")
        self.setCentralWidget(root)
        layout = W.QVBoxLayout(root)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        self.root_layout = layout
        self.header_widget = W.QWidget()
        header = W.QHBoxLayout(self.header_widget)
        header.setContentsMargins(2, 0, 2, 0)
        header.addWidget(label("agentflow", "brand"))
        header.addSpacing(12)
        header.addWidget(label("EXPERIMENT WORKSPACE", "eyebrow"))
        header.addStretch()
        self.example_badge = None
        if recipe.get("experiment", {}).get("is_example"):
            self.example_badge = label("DUMMY / EXAMPLE", "badge")
            header.addWidget(self.example_badge)
        layout.addWidget(self.header_widget)
        body = W.QHBoxLayout()
        body.setSpacing(10)
        self.body_layout = body
        layout.addLayout(body, 1)
        sidebar = W.QVBoxLayout()
        sidebar.setSpacing(6)
        side = W.QWidget(objectName="sidebar")
        side.setFixedWidth(218)
        side.setLayout(sidebar)
        self.sidebar_widget = side
        sidebar.setContentsMargins(10, 10, 10, 10)
        pop_head = W.QHBoxLayout()
        pop_head.setContentsMargins(2, 0, 0, 0)
        pop_head.addWidget(label("POPULATIONS", "eyebrow"))
        pop_head.addStretch()
        self.review_all_button = button("Review all", self.review_all, style="subtle")
        self.review_all_button.setToolTip("Mark all gates in the current scope as reviewed (undoable)")
        pop_head.addWidget(self.review_all_button)
        sidebar.addLayout(pop_head)
        self.progress = label("", "muted")
        self.progress.setContentsMargins(2, 0, 0, 0)
        sidebar.addWidget(self.progress)
        self.gates = PopulationTree()
        self.gates.currentRowChanged.connect(self.change_row)
        sidebar.addWidget(self.gates, 1)
        self.sample_section = W.QWidget()
        sample_box = W.QVBoxLayout(self.sample_section)
        sample_box.setContentsMargins(2, 4, 2, 2)
        sample_box.setSpacing(2)
        sample_box.addWidget(label("SAMPLE", "eyebrow"))
        sample_name = label(str(prepared.sample.id), "muted")
        self.sample_label = sample_name
        sample_name.setWordWrap(True)
        sample_box.addWidget(sample_name)
        self.event_label = label(f"{prepared.sample.event_count:,} acquired events", "muted")
        sample_box.addWidget(self.event_label)
        sidebar.addWidget(self.sample_section)
        self.compensation_label = label("", "muted")
        self.compensation_label.setWordWrap(True)
        self.compensation_label.hide()
        comp_menu = W.QMenu(self)
        comp_menu.addAction("View / import matrix…", self.matrix_dialog)
        if hasattr(self, "compensation_wizard"):
            comp_menu.addAction("Calculate from controls…", self.compensation_wizard)
        if hasattr(self, "compensation_matrix_dialog"):
            comp_menu.addAction("Check compensation (N×N)…", self.compensation_matrix_dialog)
        self.comp_menu = comp_menu
        self.comp_button = W.QPushButton("Compensation")
        self.comp_button.setMenu(comp_menu)
        self.comp_button.setToolTip("Inspect, import, calculate, or check compensation")
        sidebar.addWidget(self.comp_button)
        body.addWidget(side)
        main = W.QVBoxLayout()
        main.setSpacing(5)
        main.setContentsMargins(0, 0, 0, 0)
        self.main_layout = main
        main_widget = W.QWidget(objectName="analysis_panel")
        main_widget.setLayout(main)
        main_scroll = W.QScrollArea()
        main_scroll.setWidgetResizable(True)
        main_scroll.setFrameShape(W.QFrame.NoFrame)
        main_scroll.setWidget(main_widget)
        main_scroll.setMinimumWidth(360)
        self.plot_scroll = main_scroll
        main_host = W.QWidget()
        self.main_host_layout = W.QVBoxLayout(main_host)
        self.main_host_layout.setContentsMargins(0, 0, 0, 0)
        self.main_host_layout.setSpacing(4)
        self.main_host_layout.addWidget(main_scroll, 1)
        self.main_scroll = main_host
        main_host.setMinimumWidth(360)
        body.addWidget(main_host, 1)
        self.title = label("", "title")
        self.subtitle = label("", "muted")
        self.subtitle.setWordWrap(True)
        self.subtitle.setStyleSheet("font-size: 11px;")
        self.subtitle.setContentsMargins(2, 0, 2, 0)
        self.heading_layout = W.QHBoxLayout()
        self.heading_layout.setSpacing(8)
        self.heading_layout.setContentsMargins(2, 0, 2, 0)
        self.heading_layout.addWidget(self.title, 1)
        main.addLayout(self.heading_layout)
        main.addWidget(self.subtitle)
        self.stack = ActivePageStack()
        self.stack.setMinimumHeight(340)
        self.stack.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Ignored)
        main.addWidget(self.stack, 1)
        plot_card = W.QFrame(objectName="card")
        card_layout = W.QVBoxLayout(plot_card)
        card_layout.setContentsMargins(10, 8, 10, 6)
        card_layout.setSpacing(5)
        self.plot_card_layout = card_layout
        tools = W.QHBoxLayout()
        tools.setSpacing(5)
        self.card_tools_layout = tools
        self.edit_button = button("Edit gate", self.edit_mode)
        self.pan_button = button("Pan", self.pan_mode)
        self.zoom_button = button("Zoom", self.zoom_mode)
        for item in (self.edit_button, self.pan_button, self.zoom_button):
            item.setCheckable(True)
            tools.addWidget(item)
        tools.addWidget(button("Fit", self.fit_view))
        tools.addStretch()
        self.gate_help_button = button("?", lambda: W.QMessageBox.information(
            self, "Gate editing help", self.help.text()
        ))
        self.gate_help_button.setAccessibleName("Gate editing help")
        self.gate_help_button.setToolTip("Show drawing instructions")
        self.gate_help_button.setFixedWidth(28)
        tools.addWidget(self.gate_help_button)
        self.review_badge = label("", "badge")
        tools.addWidget(self.review_badge)
        card_layout.addLayout(tools)
        drawing_tools = W.QHBoxLayout()
        drawing_tools.setSpacing(5)
        self.drawing_tools_layout = drawing_tools
        drawing_tools.addWidget(label("Gate", "muted"))
        self.gate_type = W.QComboBox(objectName="active_gate_type")
        self.gate_type.addItems(["rectangle", "polygon", "range"])
        self.gate_type.setToolTip(
            "Change the selected population without deleting its children. "
            "Rectangle uses the bounding box; range keeps only X. Changes require review."
        )
        self.gate_type.activated.connect(self.change_gate_type)
        drawing_tools.addWidget(self.gate_type)
        self.add_point_button = button("Add point", self.add_polygon_point)
        self.add_point_button.setCheckable(True)
        self.add_point_button.setToolTip("Click the plot to insert a vertex on the nearest polygon edge")
        drawing_tools.addWidget(self.add_point_button)
        self.redraw_gate_button = button("Redraw", self.redraw_gate)
        self.redraw_gate_button.setToolTip("Draw a replacement; the saved boundary stays until you finish")
        drawing_tools.addWidget(self.redraw_gate_button)
        drawing_tools.addStretch()
        card_layout.addLayout(drawing_tools)
        self.figure = Figure(figsize=(8, 5), facecolor="white", layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.ax = self.figure.add_subplot(111)
        self.canvas.setMinimumHeight(240)
        self.canvas.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Ignored)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        self.toolbar.hide()
        card_layout.addWidget(self.canvas, 1)
        self.help = label("", "muted")
        self.help.setWordWrap(True)
        self.help.setStyleSheet("font-size: 11px;")
        card_layout.addWidget(self.help)
        self.stack.addWidget(plot_card)
        pending = W.QFrame(objectName="card")
        pending_layout = W.QVBoxLayout(pending)
        pending_layout.setContentsMargins(36, 32, 36, 32)
        pending_layout.addStretch()
        pending_layout.addWidget(label("Choose a detector to begin", "title"))
        self.pending_reason = label("", "muted")
        self.pending_reason.setWordWrap(True)
        pending_layout.addWidget(self.pending_reason)
        self.channel = W.QComboBox()
        pending_layout.addWidget(self.channel)
        self.confirm_mapping = W.QCheckBox("I confirm this detector measures the intended dye")
        pending_layout.addWidget(self.confirm_mapping)
        self.assign_button = button("Add draft gate", self.assign, True)
        self.assign_button.setEnabled(False)
        self.confirm_mapping.toggled.connect(
            lambda checked: self.assign_button.setEnabled(checked and self.channel.count() > 0)
        )
        pending_layout.addWidget(self.assign_button)
        pending_layout.addWidget(label("Unmapped populations are not included in analysis.", "muted"))
        pending_layout.addStretch()
        self.stack.addWidget(pending)
        self.bounds_widget = W.QWidget()
        bounds_layout = W.QHBoxLayout(self.bounds_widget)
        bounds_layout.setContentsMargins(0, 0, 0, 0)
        bounds_layout.setSpacing(6)
        bounds_layout.addWidget(label("Keep events", "muted"))
        self.range_mode = W.QComboBox()
        self.range_mode.addItems(["Above threshold", "Below threshold", "Between bounds"])
        self.range_mode.currentIndexChanged.connect(self.change_range_mode)
        bounds_layout.addWidget(self.range_mode)
        self.lower = W.QLineEdit()
        self.upper = W.QLineEdit()
        self.lower.setPlaceholderText("Lower bound")
        self.upper.setPlaceholderText("Upper bound")
        self.lower.returnPressed.connect(self.apply_bounds)
        self.upper.returnPressed.connect(self.apply_bounds)
        bounds_layout.addWidget(self.lower)
        bounds_layout.addWidget(self.upper)
        bounds_layout.addWidget(button("Apply", self.apply_bounds))
        main.addWidget(self.bounds_widget)
        stats = W.QHBoxLayout()
        stats.setSpacing(8)
        self.stats_layout = stats
        self.count = label("", "metric")
        self.percent = label("", "muted")
        metrics = W.QHBoxLayout()
        metrics.setSpacing(8)
        metrics.addWidget(self.count)
        metrics.addWidget(self.percent, 1)
        self.percent.setWordWrap(True)
        stats.addLayout(metrics, 1)
        self.unreviewed_pill = button("", self._jump_unreviewed, style="review_warn")
        self.unreviewed_pill.setToolTip("Jump to the next unreviewed population")
        self.unreviewed_pill.hide()
        stats.addWidget(self.unreviewed_pill)
        self.review_button = button("Mark reviewed →", self.review_next)
        self.review_button.setToolTip("Mark this population reviewed and move to the next (shortcut: R)")
        stats.addWidget(self.review_button)
        self.stats_panel = W.QWidget()
        self.stats_panel.setLayout(stats)
        stats.setContentsMargins(4, 2, 4, 2)
        self.main_host_layout.addWidget(self.stats_panel)
        self.note = label("", "muted")
        self.note.setWordWrap(True)
        self.note.hide()
        main.addWidget(self.note)
        footer = W.QHBoxLayout()
        footer.setSpacing(6)
        self.footer_layout = footer
        self.undo_button = button("Undo", lambda: self.travel(False))
        self.redo_button = button("Redo", lambda: self.travel(True))
        footer.addWidget(self.undo_button)
        footer.addWidget(self.redo_button)
        self.message = label("Changes stay local until you save.", "muted")
        self.message.setWordWrap(True)
        footer.addWidget(self.message, 1)
        footer.addWidget(button("Cancel", self.close))
        self.save_keep_button = button(
            "Save",
            lambda: self.save_changes(close=False) if hasattr(self, "save_changes") else self.save(),
        )
        self.save_keep_button.setToolTip("Save without closing (Ctrl+S / ⌘S)")
        footer.addWidget(self.save_keep_button)
        self.save_button = button("Save & close", self.save_interactive, True)
        footer.addWidget(self.save_button)
        layout.addLayout(footer)
        for key, callback in [
            (
                "Ctrl+S",
                lambda: self.save_changes(close=False) if hasattr(self, "save_changes") else self.save(),
            ),
            ("Ctrl+Z", lambda: self.travel(False)),
            ("Ctrl+Shift+Z", lambda: self.travel(True)),
        ]:
            action = QtGui.QAction(self)
            action.setShortcut(QtGui.QKeySequence(key))
            action.triggered.connect(callback)
            self.addAction(action)
        escape = QtGui.QAction(self)
        escape.setShortcut(QtGui.QKeySequence("Escape"))
        escape.triggered.connect(self.cancel_drawing)
        self.addAction(escape)
        self.rebuild(name)
        self.init_recovery_tools()

    def rebuild(self, name=None):
        actual = [g["name"] for g in self.state.recipe["gates"]]
        pending = [g["name"] for g in self.state.recipe.get("pending_gates", []) + self.state.recipe.get("draft_gates", [])]
        order = ["cells", "singlets", *ROLES]
        self.names = [n for n in order if n in actual + pending]
        self.names += [n for n in actual + pending if n not in self.names]
        self.gates.blockSignals(True)
        self.gates.populate(self.names, self.state.recipe["gates"] + self.state.recipe.get("draft_gates", []), TITLES)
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
        editable = bool(gate and gate["kind"] in {"rectangle", "polygon", "range"})
        is_split = bool(gate and gate.get("split_group"))
        self.gate_type.setEnabled(editable and not is_split)
        self.gate_type.setPlaceholderText(gate["kind"] if gate else "Not assigned")
        self.gate_type.setCurrentIndex(
            self.gate_type.findText(gate["kind"]) if editable else -1
        )
        self.add_point_button.setChecked(False)
        self.add_point_button.setEnabled(bool(gate and gate["kind"] == "polygon"))
        self.redraw_gate_button.setEnabled(editable and not is_split)
        mapping = self.state.recipe.get("channel_roles", {}).get(name)
        uncertain = mapping is not None and not mapping.get("confirmed", False)
        self.title.setText(
            self.population_title(name)
            + (" candidate" if uncertain else "")
        )
        self.bounds_widget.setVisible(bool(gate and gate["kind"] == "range"))
        self.review_button.setEnabled(gate is not None)
        if gate is None:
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
        for axis, channel in zip((self.ax.xaxis, self.ax.yaxis), gate["channels"]):
            axis.set_label_text(
                f"{channel_label(self.state.prepared.sample, channel)}  ·  "
                f"{self.state.recipe['transforms'][channel]['kind']}"
            )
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
            help_text = POLYGON_HELP
        elif kind == "rectangle":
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
            help_text = (
                "Drag a corner or edge to resize. Drag inside to move; drag outside to draw a new gate."
            )
        elif kind == "quadrant":
            from .plot_views import draw_boundary
            draw_boundary(self.ax, gate, recipe=self.state.recipe)
            help_text = "Linked quadrants. Use Quadrants… to adjust both thresholds for all four populations."
        elif kind == "ratio":
            from .plot_views import draw_boundary

            draw_boundary(self.ax, gate, recipe=self.state.recipe)
            help_text = "Ratio uses signal before display transforms. Use GFP / Cy5… to edit ratio bounds and denominator cutoff. Saving does not mark gates reviewed."
        elif kind == "boolean":
            help_text = (
                "Combined population: "
                + (" " + gate["operation"].upper() + " ").join(gate["references"])
                + ". Adjust its defining gates to change membership."
            )
        else:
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
            help_text = "Drag the shaded edge to set a threshold, or enter an exact value below. Units are transformed."
        self.help.setText(help_text)
        self.note.setText(
            gate.get("note", "Counts use every event; the saved recipe also drives batch analysis.")
        )
        self.edit_mode()
        self.refresh()
        self.finish_plot(gate)
        self.canvas.draw_idle()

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
            suffix = "Not drawn" if is_draft else "Not assigned" if gate is None else ("Reviewed" if reviewed else "Draft")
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
                choice, accepted = W.QInputDialog.getItem(self, "Choose Y detector", "Second detector", available, 0, False)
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
                    "y_channel": channel, "y_bounds": [float(lo[1]), float(hi[1])],
                    "x_bounds": [min(float(lo[0]), high - 0.001) if high is not None else float(lo[0]),
                                 max(float(hi[0]), low + 0.001) if low is not None else float(hi[0])],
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
            if self.selector.insert_mode else POLYGON_HELP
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
            if isinstance(self.selector, (RectangleSelector, SpanSelector)):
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


def run_editor(prepared, recipe, name, path):
    app = W.QApplication.instance() or W.QApplication([])
    app.setApplicationName("Agentflow")
    window = GateWindow(prepared, recipe, name, path)
    window.show()
    app.exec()
    return window.state.saved
