"""Qt chrome, menus, display drawer, and layout setup for ScreenWindow."""

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6 import QtCore
from PySide6 import QtWidgets as W

from .channel_names import add_detector_choices, available_detectors, channel_label, select_detector
from .desktop_chrome import button, label, vdivider


def build_workbench_chrome(win, records, recipe):
    """Assemble the multi-sample workbench toolbar, display drawer, and gallery splitters."""
    win.setWindowTitle("Agentflow · Multi-sample screen review")
    win.setMinimumSize(980, 620)
    available = win.screen().availableGeometry()
    win.resize(min(1440, max(980, available.width() - 40)), min(900, max(620, available.height() - 60)))
    win.header_widget.hide()
    win.sample_section.hide()
    win.sidebar_widget.layout().insertWidget(win.sidebar_widget.layout().count() - 1, win.event_label)
    _build_experiment_bar(win, records, recipe)
    _build_plot_controls_and_drawer(win, recipe)
    _build_gallery_panel(win, recipe)
    _build_splitters_and_restore(win, recipe)


def _build_experiment_bar(win, records, recipe):
    top = W.QHBoxLayout()
    top.setSpacing(6)
    top.setContentsMargins(10, 6, 10, 6)
    top.addWidget(label("agentflow", "brand"))
    top.addWidget(vdivider())
    analysis_menu = W.QMenu(win)
    analysis_menu.addAction("Open analysis…", win.open_analysis)
    win.sibling_menu = analysis_menu.addMenu("Switch recipe in folder")
    win.sibling_menu.aboutToShow.connect(win._populate_sibling_recipes)
    analysis_menu.addAction("Import gates from recipe…", win.import_template_dialog)
    analysis_menu.addAction("Save and keep editing", lambda: win.save_changes(close=False))
    analysis_menu.addAction("Save and run all samples…", win.run_analysis)
    analysis_menu.addAction("Export active plot (PNG/SVG)…", lambda: win.export_plot_dialog(win.figure, "gate-plot.png"))
    analysis_menu.addAction(
        "Export overview plot (PNG/SVG)…",
        lambda: win.export_plot_dialog(win.gallery_figure, "overview-plot.png"),
    )
    analysis_menu.addSeparator()
    analysis_menu.addAction("Rename selected population…", win.rename_population)
    analysis_menu.addAction("Delete selected population…", win.delete_population)
    analysis_menu.addAction("Mark all populations reviewed", win.review_all)
    analysis_menu.addSeparator()
    analysis_menu.addAction("Detectors…", win.detectors_dialog)
    analysis_menu.addAction("Calculate compensation…", win.compensation_wizard)
    analysis_menu.addAction("Check compensation (N×N plots)…", win.compensation_matrix_dialog)
    analysis_menu.addAction("Detector transforms…", lambda: win.transform_dialog())
    analysis_menu.addAction("Pinned controls…", win.pin_dialog)
    analysis_menu.addAction("Reset selected sample exception", win.reset_exception)
    win.analysis_menu = analysis_menu
    win.gates.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
    win.gates.customContextMenuRequested.connect(win.population_menu)
    analysis_button = W.QPushButton("Analysis")
    analysis_button.setMenu(analysis_menu)
    top.addWidget(analysis_button)
    top.addWidget(label("SAMPLE", "eyebrow"))
    win.sample_choice = W.QComboBox()
    win.sample_choice.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    win.sample_choice.setMinimumContentsLength(12)
    for r in records:
        win.sample_choice.addItem(f"{r['sample_id']} · {r['group']}")
    win.sample_choice.currentIndexChanged.connect(win.switch_sample)
    top.addWidget(win.sample_choice, 1)
    win.find_sample_button = button("Find", win.jump_sample_dialog)
    win.find_sample_button.setToolTip("Search samples by ID, well, plate, condition, or group (Ctrl+K)")
    top.addWidget(win.find_sample_button)
    win.previous_sample = button("‹", lambda: win.step_sample(-1))
    win.previous_sample.setToolTip("Previous sample in the comparison group (shortcut: [ or ←)")
    win.previous_sample.setFixedWidth(28)
    win.next_sample = button("›", lambda: win.step_sample(1))
    win.next_sample.setToolTip("Next sample in the comparison group (shortcut: ] or →)")
    win.next_sample.setFixedWidth(28)
    top.addWidget(win.previous_sample)
    top.addWidget(win.next_sample)
    win.pin_button = button("Pin", win.toggle_pin_current)
    win.pin_button.setCheckable(True)
    win.pin_button.setToolTip(
        "Pin or unpin the current sample as a reference overlay across sample changes (shortcut: P)"
    )
    top.addWidget(win.pin_button)
    top.addWidget(vdivider())
    win.group_choice = W.QComboBox()
    win.group_choice.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    win.group_choice.setMinimumContentsLength(8)
    win.group_choice.setToolTip("Filter comparison group (does not change edit scope)")
    win.group_choice.addItem("All groups")
    win.group_choice.addItems(sorted({r["group"] for r in records}))
    win.group_choice.currentIndexChanged.connect(win.redraw)
    top.addWidget(win.group_choice)
    win.overlay = W.QCheckBox("Overlay")
    win.overlay.setToolTip("Overlay all samples in the selected group on the active plot")
    win.overlay.toggled.connect(win.redraw)
    top.addWidget(win.overlay)
    draw_menu = W.QMenu(win)
    draw_menu.addAction("Polygon", lambda: win.start_quick_draw("polygon"))
    draw_menu.addAction("Ellipse", lambda: win.start_quick_draw("ellipse"))
    draw_menu.addAction("Rectangle", lambda: win.start_quick_draw("rectangle"))
    draw_menu.addAction("Threshold ≥ (positive)", lambda: win.start_quick_draw("threshold_above"))
    draw_menu.addAction("Threshold ≤ (negative)", lambda: win.start_quick_draw("threshold_below"))
    draw_menu.addAction("Split − / + (linked pair)", lambda: win.start_quick_draw("split"))
    draw_menu.addSeparator()
    draw_menu.addAction("Quadrants (2×2)…", win.quadrant_dialog)
    draw_menu.addAction("Boolean NOT (invert gate)…", win.new_not_gate)
    draw_menu.addAction("Combined / advanced gate…", win.new_population)
    win.draw_menu = draw_menu
    win.draw_button = W.QPushButton("+ Draw")
    win.draw_button.setMenu(draw_menu)
    win.draw_button.setToolTip("Draw a new gate directly on the plot (shortcut: N)")
    top.addWidget(win.draw_button)
    if recipe.get("experiment", {}).get("is_example"):
        top.addWidget(label("DUMMY / EXAMPLE", "badge"))
    experiment_bar = W.QWidget(objectName="experiment_bar")
    experiment_bar.setLayout(top)
    win.root_layout.insertWidget(0, experiment_bar)
    win.scope = label(
        f"Shared recipe · edits apply to all {len(records)} samples in this sheet. Colors identify groups.",
        "muted",
    )
    win.scope.hide()
    win.root_layout.insertWidget(1, win.scope)


def _build_plot_controls_and_drawer(win, recipe):
    win.edit_scope = W.QComboBox()
    win.edit_scope.addItems(["All samples", "This sample only"])
    win.edit_scope.setToolTip("Choose whether gate edits apply to all samples or only the selected sample")
    win.edit_scope.currentIndexChanged.connect(win.change_scope)
    win.focus_plot = W.QCheckBox("Focus plot")
    win.focus_plot.setToolTip("Hide the overview panel to enlarge the editable plot (shortcut: F)")
    win.focus_plot.toggled.connect(win.toggle_focus)
    win.parent_button = button("↑ Parent", win.select_parent)
    win.parent_button.setToolTip("Select the upstream population")
    win.heading_layout.addWidget(win.parent_button)
    win.heading_layout.addWidget(win.focus_plot)
    display_panel = W.QFrame(objectName="display_drawer")
    display_layout = W.QVBoxLayout(display_panel)
    display_layout.setContentsMargins(8, 6, 8, 6)
    display_layout.setSpacing(6)
    display_panel.hide()
    win.display_panel = display_panel
    win.display_toggle = W.QPushButton("Display")
    win.display_toggle.setCheckable(True)
    win.display_toggle.setToolTip("Plot style, point size, opacity, display scales, and transforms")
    win.display_toggle.toggled.connect(display_panel.setVisible)
    win.card_tools_layout.insertWidget(win.card_tools_layout.count() - 2, win.display_toggle)
    win.export_plot_button = button(
        "Export…", lambda: win.export_plot_dialog(win.figure, f"{win.active_name}-plot.png")
    )
    win.export_plot_button.setToolTip("Save the active plot as PNG, SVG, or PDF (300 DPI)")
    win.card_tools_layout.insertWidget(win.card_tools_layout.count() - 2, win.export_plot_button)
    win.polygon_button = button("Polygon…", lambda: win.new_population("polygon"))
    win.polygon_button.setToolTip("Create a new polygon subpopulation")
    win.drawing_tools_layout.insertWidget(win.drawing_tools_layout.count() - 1, win.polygon_button)
    win.drawing_tools_layout.addWidget(label("Scope", "muted"))
    win.drawing_tools_layout.addWidget(win.edit_scope)
    win.next_draft_button = button("Next draft →", win.next_draft)
    win.next_draft_button.setToolTip("Jump to the next unreviewed or unfinished population")
    win.stats_layout.insertWidget(win.stats_layout.count() - 1, win.next_draft_button)
    win.anchor_bounds_button = button("Anchor to control…", win.anchor_threshold_dialog)
    win.anchor_bounds_button.setToolTip("Set this threshold from a control sample percentile (e.g. WT 99.5%)")
    win.bounds_widget.layout().addWidget(win.anchor_bounds_button)
    settings = W.QHBoxLayout()
    settings.setSpacing(6)
    win.plot_type = W.QComboBox()
    win.plot_type.addItems(["Density dots", "Scatter", "Density", "Contour", "Histogram"])
    win.plot_type.setToolTip(
        "Histogram applies to one-dimensional threshold gates; two-dimensional gates retain both axes."
    )
    win.plot_type.currentIndexChanged.connect(win.redraw)
    settings.addWidget(win.plot_type)
    win.histogram_label = label("Histogram")
    settings.addWidget(win.histogram_label)
    win.histogram_label.hide()
    win.point_size_label = label("Size", "muted")
    settings.addWidget(win.point_size_label)
    win.point_size = W.QSpinBox()
    win.point_size.setRange(1, 35)
    win.point_size.setValue(8)
    win.point_size.valueChanged.connect(win.redraw)
    settings.addWidget(win.point_size)
    settings.addWidget(label("Opacity", "muted"))
    win.opacity = W.QSpinBox()
    win.opacity.setRange(10, 100)
    win.opacity.setValue(65)
    win.opacity.setSuffix("%")
    win.opacity.valueChanged.connect(win.redraw)
    settings.addWidget(win.opacity)
    win.normalization = W.QComboBox()
    win.normalization.addItems(["Event counts", "Unit area", "% of peak"])
    win.normalization.currentIndexChanged.connect(win.redraw)
    settings.addWidget(win.normalization)
    win.range_y = W.QComboBox()
    win.range_y.setObjectName("range_y_channel")
    add_detector_choices(
        win.range_y,
        win.state.prepared.sample,
        available_detectors(win.state.prepared.sample, win.state.recipe),
    )
    select_detector(win.range_y, recipe.get("display", {}).get("range_y_channel", "SSC-A"))
    win.range_y.currentIndexChanged.connect(win.change_range_y)
    win.range_y_label = label("Threshold Y", "muted")
    settings.addWidget(win.range_y_label)
    settings.addWidget(win.range_y)
    settings.addStretch()
    display_layout.addLayout(settings)
    axes = W.QHBoxLayout()
    axes.setSpacing(6)
    axes.addWidget(label("Axes", "muted"))
    win.x_scale, win.y_scale = W.QComboBox(), W.QComboBox()
    for title, combo in [("X", win.x_scale), ("Y", win.y_scale)]:
        axes.addWidget(label(title, "muted"))
        combo.addItems(["Recipe scale", "Linear", "Asinh", "Logicle"])
        combo.setMinimumContentsLength(10)
        combo.setSizeAdjustPolicy(W.QComboBox.AdjustToContents)
        combo.currentIndexChanged.connect(win.redraw)
        axes.addWidget(combo)
    axes.addWidget(button("Reset axes", win.gating_axes))
    axes.addWidget(button("Ranges…", win.axis_ranges_dialog))
    transform_button = button("Transform…", lambda: win.transform_dialog())
    transform_button.setToolTip("Edit a detector's recipe transform (logicle T/W/M/A, arcsinh, linear)")
    axes.addWidget(transform_button)
    win.fit_axes = W.QCheckBox("Fit to events")
    win.fit_axes.setToolTip(
        "Unchecked (FlowJo-style): each detector keeps a fixed axis from its instrument range and "
        "transform, so plots do not move between samples. Checked: zoom scatter to the central 99% "
        "of the shown events. Off-screen events still count; gates are unchanged."
    )
    win.fit_axes.toggled.connect(win.redraw)
    axes.addWidget(win.fit_axes)
    axes.addStretch()
    display_layout.addLayout(axes)
    win.plot_card_layout.insertWidget(2, display_panel)


def _build_gallery_panel(win, recipe):
    gallery_panel = W.QWidget(objectName="gallery")
    win.gallery_panel = gallery_panel
    gallery_panel.setMinimumWidth(240)
    gallery_layout = W.QVBoxLayout(gallery_panel)
    gallery_layout.setContentsMargins(10, 10, 10, 8)
    gallery_layout.setSpacing(6)
    gallery_top = W.QHBoxLayout()
    gallery_top.setSpacing(6)
    gallery_top.addWidget(label("OVERVIEW", "eyebrow"))
    win.gallery_mode = W.QComboBox()
    win.gallery_mode.addItems(
        ["All populations", "Compare samples", "Plate map", "Ancestry", "Sample MFI", "Offset histograms"]
    )
    win.gallery_mode.currentIndexChanged.connect(win.request_gallery)
    win.gallery_mode.setCurrentIndex(0)
    gallery_top.addWidget(win.gallery_mode, 1)
    win.export_overview_button = button(
        "Export…", lambda: win.export_plot_dialog(win.gallery_figure, "overview-plot.png")
    )
    win.export_overview_button.setToolTip("Save the overview figure as PNG, SVG, or PDF (300 DPI)")
    gallery_top.addWidget(win.export_overview_button)
    gallery_layout.addLayout(gallery_top)
    win.summary_settings = W.QCheckBox("Summary settings")
    win.summary_settings.toggled.connect(win.request_gallery)
    gallery_layout.addWidget(win.summary_settings)
    win.summary_controls = W.QWidget()
    summary_layout = W.QFormLayout(win.summary_controls)
    summary_layout.setContentsMargins(0, 0, 0, 0)
    win.summary_population = W.QComboBox()
    names = ["root"] + [g["name"] for g in recipe["gates"]]
    win.summary_population.addItems(names)
    win.summary_population.setCurrentText("live" if "live" in names else "root")
    win.summary_follow = W.QCheckBox("Follow selected population")
    win.summary_follow.setChecked(True)
    win.summary_follow.toggled.connect(win.request_gallery)
    summary_layout.addRow(win.summary_follow)
    win.summary_detector = W.QComboBox()
    sample = win.state.prepared.sample
    detectors = [sample.pnn_labels[i] for i in sample.fluoro_indices]
    detectors.sort(key=lambda c: (not c.endswith("-A"), c))
    for c in detectors:
        win.summary_detector.addItem(channel_label(sample, c), c)
    preferred = recipe.get("channel_roles", {}).get("gfp", {}).get("detector")
    if not preferred and "FL5-A" in detectors:
        preferred = "FL5-A"
    if preferred in detectors:
        win.summary_detector.setCurrentIndex(detectors.index(preferred))
    win.summary_statistic = W.QComboBox()
    win.summary_statistic.addItems(
        ["MFI (arithmetic mean)", "Median fluorescence", "gMFI (geometric mean)"]
    )
    for title, control in [
        ("Population", win.summary_population),
        ("Detector", win.summary_detector),
        ("Statistic", win.summary_statistic),
    ]:
        summary_layout.addRow(title, control)
        control.currentIndexChanged.connect(win.request_gallery)
    summary_layout.addRow(button("Export summary CSV…", win.export_sample_summary))
    gallery_layout.addWidget(win.summary_controls)
    win.plate_metric = W.QComboBox()
    win.plate_metric.addItems(
        ["% of parent", "Event count", "Median signal (first detector)", "gMFI (first detector)"]
    )
    win.plate_metric.currentIndexChanged.connect(win.request_gallery)
    gallery_layout.addWidget(win.plate_metric)
    win.plate_metric.hide()
    paging = W.QHBoxLayout()
    paging.setSpacing(4)
    win.gallery_range = label("", "muted")
    win.gallery_range.setWordWrap(True)
    paging.addWidget(win.gallery_range, 1)
    prev_page = button("‹", lambda: win.gallery_page.setValue(win.gallery_page.value() - 1))
    prev_page.setFixedWidth(26)
    next_page = button("›", lambda: win.gallery_page.setValue(win.gallery_page.value() + 1))
    next_page.setFixedWidth(26)
    paging.addWidget(prev_page)
    win.gallery_page = W.QSpinBox()
    win.gallery_page.setMinimum(1)
    win.gallery_page.valueChanged.connect(win.request_gallery)
    win.gallery_page.hide()
    paging.addWidget(win.gallery_page)
    paging.addWidget(next_page)
    gallery_layout.addLayout(paging)
    win.gallery_mode.setToolTip(
        "Click a plot to select its population or sample. Use arrows for more plots."
    )
    win.gallery_figure = Figure(figsize=(5, 8), facecolor="white")
    win.gallery_canvas = FigureCanvasQTAgg(win.gallery_figure)
    win.gallery_canvas.installEventFilter(win)
    win.gallery_canvas.setMinimumHeight(120)
    win.gallery_canvas.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Ignored)
    gallery_layout.addWidget(win.gallery_canvas, 1)
    win.gallery_axes = {}
    win.gallery_canvas.mpl_connect("button_press_event", win.select_gallery)


def _build_splitters_and_restore(win, recipe):
    win.body_layout.removeWidget(win.sidebar_widget)
    win.body_layout.removeWidget(win.main_scroll)
    win.sidebar_widget.setMinimumWidth(190)
    win.sidebar_widget.setMaximumWidth(340)
    win.plot_splitter = W.QSplitter(QtCore.Qt.Horizontal)
    win.plot_splitter.setChildrenCollapsible(False)
    win.plot_splitter.addWidget(win.main_scroll)
    win.plot_splitter.addWidget(win.gallery_panel)
    win.plot_splitter.setStretchFactor(0, 3)
    win.plot_splitter.setStretchFactor(1, 2)
    win.body_splitter = W.QSplitter(QtCore.Qt.Horizontal)
    win.body_splitter.setChildrenCollapsible(False)
    win.body_splitter.addWidget(win.sidebar_widget)
    win.body_splitter.addWidget(win.plot_splitter)
    win.body_splitter.setStretchFactor(0, 0)
    win.body_splitter.setStretchFactor(1, 1)
    win.body_splitter.setSizes([220, 1180])
    win.body_layout.addWidget(win.body_splitter, 1)
    win.canvas.mpl_connect("scroll_event", win.scroll_zoom)
    win.canvas.mpl_connect("pick_event", win.pick_population)
    win.picked = {}
    display = recipe.get("display", {})
    for key, combo in [
        ("plot_type", win.plot_type),
        ("normalization", win.normalization),
        ("x_scale", win.x_scale),
        ("y_scale", win.y_scale),
    ]:
        if display.get(key) in [combo.itemText(i) for i in range(combo.count())]:
            combo.setCurrentText(display[key])
    win.point_size.setValue(display.get("point_size", 8))
    win.opacity.setValue(display.get("opacity", 65))
    win.summary_population.setCurrentText(
        display.get("summary_population", win.summary_population.currentText())
    )
    detector_index = win.summary_detector.findData(display.get("summary_detector"))
    if detector_index >= 0:
        win.summary_detector.setCurrentIndex(detector_index)
    win.summary_statistic.setCurrentText(display.get("summary_statistic", "MFI (arithmetic mean)"))
    win.summary_follow.setChecked(display.get("summary_follow", True))
    win.axis_ranges = {c: list(v) for c, v in display.get("axis_ranges", {}).items()}
    win.fit_axes.setChecked(display.get("fit_axes", False))
    win.ready = True
    win.gallery_mode.setCurrentText(display.get("gallery_mode", "All populations"))
    win.focus_plot.setChecked(display.get("focus_plot", False))
