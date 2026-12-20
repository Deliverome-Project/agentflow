"""Qt chrome and reusable UI widgets for GateWindow."""

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6 import QtCore, QtGui
from PySide6 import QtWidgets as W

from .population_tree import PopulationTree
from .theme import ASSETS, desktop_style, setup_plots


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


def build_gate_window_chrome(win, prepared, recipe):
    """Assemble the base GateWindow chrome, sidebar, canvas card, and footer."""
    setup_plots()
    for font in ASSETS.glob("*.ttf"):
        QtGui.QFontDatabase.addApplicationFont(str(font))
    win.setWindowTitle("Agentflow · Gate review")
    win.resize(1260, 840)
    win.setMinimumSize(980, 620)
    win.setStyleSheet(desktop_style())
    root = W.QWidget(objectName="root")
    win.setCentralWidget(root)
    layout = W.QVBoxLayout(root)
    layout.setContentsMargins(12, 10, 12, 10)
    layout.setSpacing(8)
    win.root_layout = layout
    win.header_widget = W.QWidget()
    header = W.QHBoxLayout(win.header_widget)
    header.setContentsMargins(2, 0, 2, 0)
    header.addWidget(label("agentflow", "brand"))
    header.addSpacing(12)
    header.addWidget(label("EXPERIMENT WORKSPACE", "eyebrow"))
    header.addStretch()
    win.example_badge = None
    if recipe.get("experiment", {}).get("is_example"):
        win.example_badge = label("DUMMY / EXAMPLE", "badge")
        header.addWidget(win.example_badge)
    layout.addWidget(win.header_widget)
    body = W.QHBoxLayout()
    body.setSpacing(10)
    win.body_layout = body
    layout.addLayout(body, 1)
    _build_sidebar(win, body, prepared)
    _build_main_panel(win, body)
    _build_footer(win, layout)
    _install_base_shortcuts(win)


def _build_sidebar(win, body, prepared):
    sidebar = W.QVBoxLayout()
    sidebar.setSpacing(6)
    side = W.QWidget(objectName="sidebar")
    side.setFixedWidth(218)
    side.setLayout(sidebar)
    win.sidebar_widget = side
    sidebar.setContentsMargins(10, 10, 10, 10)
    pop_head = W.QHBoxLayout()
    pop_head.setContentsMargins(2, 0, 0, 0)
    pop_head.addWidget(label("POPULATIONS", "eyebrow"))
    pop_head.addStretch()
    win.review_all_button = button("Review all", win.review_all, style="subtle")
    win.review_all_button.setToolTip("Mark all gates in the current scope as reviewed (undoable)")
    pop_head.addWidget(win.review_all_button)
    sidebar.addLayout(pop_head)
    win.progress = label("", "muted")
    win.progress.setContentsMargins(2, 0, 0, 0)
    sidebar.addWidget(win.progress)
    win.gates = PopulationTree()
    win.gates.currentRowChanged.connect(win.change_row)
    sidebar.addWidget(win.gates, 1)
    win.sample_section = W.QWidget()
    sample_box = W.QVBoxLayout(win.sample_section)
    sample_box.setContentsMargins(2, 4, 2, 2)
    sample_box.setSpacing(2)
    sample_box.addWidget(label("SAMPLE", "eyebrow"))
    sample_name = label(str(prepared.sample.id), "muted")
    win.sample_label = sample_name
    sample_name.setWordWrap(True)
    sample_box.addWidget(sample_name)
    win.event_label = label(f"{prepared.sample.event_count:,} acquired events", "muted")
    sample_box.addWidget(win.event_label)
    sidebar.addWidget(win.sample_section)
    win.compensation_label = label("", "muted")
    win.compensation_label.setWordWrap(True)
    win.compensation_label.hide()
    comp_menu = W.QMenu(win)
    comp_menu.addAction("View / import matrix…", win.matrix_dialog)
    comp_menu.addAction("Import matrix from recipe…", win.import_matrix_from_recipe)
    if hasattr(win, "compensation_wizard"):
        comp_menu.addAction("Calculate from controls…", win.compensation_wizard)
    if hasattr(win, "compensation_matrix_dialog"):
        comp_menu.addAction("Check compensation (N×N)…", win.compensation_matrix_dialog)
    win.comp_menu = comp_menu
    win.comp_button = W.QPushButton("Compensation")
    win.comp_button.setMenu(comp_menu)
    win.comp_button.setToolTip("Inspect, import, calculate, or check compensation")
    sidebar.addWidget(win.comp_button)
    body.addWidget(side)


def _build_main_panel(win, body):
    main = W.QVBoxLayout()
    main.setSpacing(5)
    main.setContentsMargins(0, 0, 0, 0)
    win.main_layout = main
    main_widget = W.QWidget(objectName="analysis_panel")
    main_widget.setLayout(main)
    main_scroll = W.QScrollArea()
    main_scroll.setWidgetResizable(True)
    main_scroll.setFrameShape(W.QFrame.NoFrame)
    main_scroll.setWidget(main_widget)
    main_scroll.setMinimumWidth(360)
    win.plot_scroll = main_scroll
    main_host = W.QWidget()
    win.main_host_layout = W.QVBoxLayout(main_host)
    win.main_host_layout.setContentsMargins(0, 0, 0, 0)
    win.main_host_layout.setSpacing(4)
    win.main_host_layout.addWidget(main_scroll, 1)
    win.main_scroll = main_host
    main_host.setMinimumWidth(360)
    body.addWidget(main_host, 1)
    win.title = label("", "title")
    win.subtitle = label("", "muted")
    win.subtitle.setWordWrap(True)
    win.subtitle.setStyleSheet("font-size: 11px;")
    win.subtitle.setContentsMargins(2, 0, 2, 0)
    win.heading_layout = W.QHBoxLayout()
    win.heading_layout.setSpacing(8)
    win.heading_layout.setContentsMargins(2, 0, 2, 0)
    win.heading_layout.addWidget(win.title, 1)
    main.addLayout(win.heading_layout)
    main.addWidget(win.subtitle)
    win.stack = ActivePageStack()
    win.stack.setMinimumHeight(340)
    win.stack.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Ignored)
    main.addWidget(win.stack, 1)
    _build_plot_card(win)
    _build_pending_card(win)
    _build_bounds_and_stats(win, main)


def _build_plot_card(win):
    plot_card = W.QFrame(objectName="card")
    card_layout = W.QVBoxLayout(plot_card)
    card_layout.setContentsMargins(10, 8, 10, 6)
    card_layout.setSpacing(5)
    win.plot_card_layout = card_layout
    tools = W.QHBoxLayout()
    tools.setSpacing(5)
    win.card_tools_layout = tools
    win.edit_button = button("Edit gate", win.edit_mode)
    win.pan_button = button("Pan", win.pan_mode)
    win.zoom_button = button("Zoom", win.zoom_mode)
    for item in (win.edit_button, win.pan_button, win.zoom_button):
        item.setCheckable(True)
        tools.addWidget(item)
    tools.addWidget(button("Fit", win.fit_view))
    tools.addStretch()
    win.gate_help_button = button(
        "?", lambda: W.QMessageBox.information(win, "Gate editing help", win.help.text())
    )
    win.gate_help_button.setAccessibleName("Gate editing help")
    win.gate_help_button.setToolTip("Show drawing instructions")
    win.gate_help_button.setFixedWidth(28)
    tools.addWidget(win.gate_help_button)
    win.review_badge = label("", "badge")
    tools.addWidget(win.review_badge)
    card_layout.addLayout(tools)
    drawing_tools = W.QHBoxLayout()
    drawing_tools.setSpacing(5)
    win.drawing_tools_layout = drawing_tools
    drawing_tools.addWidget(label("Gate", "muted"))
    win.gate_type = W.QComboBox(objectName="active_gate_type")
    win.gate_type.addItems(["rectangle", "polygon", "ellipse", "range"])
    win.gate_type.setToolTip(
        "Change the selected population without deleting its children. "
        "Rectangle uses the bounding box; range keeps only X. Changes require review."
    )
    win.gate_type.activated.connect(win.change_gate_type)
    drawing_tools.addWidget(win.gate_type)
    win.add_point_button = button("Add point", win.add_polygon_point)
    win.add_point_button.setCheckable(True)
    win.add_point_button.setToolTip("Click the plot to insert a vertex on the nearest polygon edge")
    drawing_tools.addWidget(win.add_point_button)
    win.redraw_gate_button = button("Redraw", win.redraw_gate)
    win.redraw_gate_button.setToolTip("Draw a replacement; the saved boundary stays until you finish")
    drawing_tools.addWidget(win.redraw_gate_button)
    drawing_tools.addStretch()
    card_layout.addLayout(drawing_tools)
    win.figure = Figure(figsize=(8, 5), facecolor="white", layout="constrained")
    win.canvas = FigureCanvasQTAgg(win.figure)
    win.ax = win.figure.add_subplot(111)
    win.canvas.setMinimumHeight(240)
    win.canvas.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Ignored)
    win.toolbar = NavigationToolbar2QT(win.canvas, win)
    win.toolbar.hide()
    card_layout.addWidget(win.canvas, 1)
    win.help = label("", "muted")
    win.help.setWordWrap(True)
    win.help.setStyleSheet("font-size: 11px;")
    card_layout.addWidget(win.help)
    win.stack.addWidget(plot_card)


def _build_pending_card(win):
    pending = W.QFrame(objectName="card")
    pending_layout = W.QVBoxLayout(pending)
    pending_layout.setContentsMargins(36, 32, 36, 32)
    pending_layout.addStretch()
    pending_layout.addWidget(label("Choose a detector to begin", "title"))
    win.pending_reason = label("", "muted")
    win.pending_reason.setWordWrap(True)
    pending_layout.addWidget(win.pending_reason)
    win.channel = W.QComboBox()
    pending_layout.addWidget(win.channel)
    win.confirm_mapping = W.QCheckBox("I confirm this detector measures the intended dye")
    pending_layout.addWidget(win.confirm_mapping)
    win.assign_button = button("Add draft gate", win.assign, True)
    win.assign_button.setEnabled(False)
    win.confirm_mapping.toggled.connect(
        lambda checked: win.assign_button.setEnabled(checked and win.channel.count() > 0)
    )
    pending_layout.addWidget(win.assign_button)
    pending_layout.addWidget(label("Unmapped populations are not included in analysis.", "muted"))
    pending_layout.addStretch()
    win.stack.addWidget(pending)


def _build_bounds_and_stats(win, main):
    win.bounds_widget = W.QWidget()
    bounds_layout = W.QHBoxLayout(win.bounds_widget)
    bounds_layout.setContentsMargins(0, 0, 0, 0)
    bounds_layout.setSpacing(6)
    bounds_layout.addWidget(label("Keep events", "muted"))
    win.range_mode = W.QComboBox()
    win.range_mode.addItems(["Above threshold", "Below threshold", "Between bounds"])
    win.range_mode.currentIndexChanged.connect(win.change_range_mode)
    bounds_layout.addWidget(win.range_mode)
    win.lower = W.QLineEdit()
    win.upper = W.QLineEdit()
    win.lower.setPlaceholderText("Lower bound")
    win.upper.setPlaceholderText("Upper bound")
    win.lower.returnPressed.connect(win.apply_bounds)
    win.upper.returnPressed.connect(win.apply_bounds)
    bounds_layout.addWidget(win.lower)
    bounds_layout.addWidget(win.upper)
    bounds_layout.addWidget(button("Apply", win.apply_bounds))
    main.addWidget(win.bounds_widget)
    stats = W.QHBoxLayout()
    stats.setSpacing(8)
    win.stats_layout = stats
    win.count = label("", "metric")
    win.percent = label("", "muted")
    metrics = W.QHBoxLayout()
    metrics.setSpacing(8)
    metrics.addWidget(win.count)
    metrics.addWidget(win.percent, 1)
    win.percent.setWordWrap(True)
    stats.addLayout(metrics, 1)
    win.unreviewed_pill = button("", win._jump_unreviewed, style="review_warn")
    win.unreviewed_pill.setToolTip("Jump to the next unreviewed population")
    win.unreviewed_pill.hide()
    stats.addWidget(win.unreviewed_pill)
    win.review_button = button("Mark reviewed →", win.review_next)
    win.review_button.setToolTip("Mark this population reviewed and move to the next (shortcut: R)")
    stats.addWidget(win.review_button)
    win.stats_panel = W.QWidget()
    win.stats_panel.setLayout(stats)
    stats.setContentsMargins(4, 2, 4, 2)
    win.main_host_layout.addWidget(win.stats_panel)
    win.note = label("", "muted")
    win.note.setWordWrap(True)
    win.note.hide()
    main.addWidget(win.note)


def _build_footer(win, layout):
    footer = W.QHBoxLayout()
    footer.setSpacing(6)
    win.footer_layout = footer
    win.undo_button = button("Undo", lambda: win.travel(False))
    win.redo_button = button("Redo", lambda: win.travel(True))
    footer.addWidget(win.undo_button)
    footer.addWidget(win.redo_button)
    win.message = label("Changes stay local until you save.", "muted")
    win.message.setWordWrap(True)
    footer.addWidget(win.message, 1)
    footer.addWidget(button("Cancel", win.close))
    win.save_keep_button = button(
        "Save",
        lambda: win.save_changes(close=False) if hasattr(win, "save_changes") else win.save(),
    )
    win.save_keep_button.setToolTip("Save without closing (Ctrl+S / ⌘S)")
    footer.addWidget(win.save_keep_button)
    win.save_button = button("Save & close", win.save_interactive, True)
    footer.addWidget(win.save_button)
    layout.addLayout(footer)


def _install_base_shortcuts(win):
    for key, callback in [
        (
            "Ctrl+S",
            lambda: win.save_changes(close=False) if hasattr(win, "save_changes") else win.save(),
        ),
        ("Ctrl+Z", lambda: win.travel(False)),
        ("Ctrl+Shift+Z", lambda: win.travel(True)),
    ]:
        action = QtGui.QAction(win)
        action.setShortcut(QtGui.QKeySequence(key))
        action.triggered.connect(callback)
        win.addAction(action)
    escape = QtGui.QAction(win)
    escape.setShortcut(QtGui.QKeySequence("Escape"))
    escape.triggered.connect(win.cancel_drawing)
    win.addAction(escape)
