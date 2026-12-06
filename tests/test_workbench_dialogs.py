import copy
import json
import os
from types import SimpleNamespace

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6 import QtCore
from PySide6 import QtWidgets as W
from workbench_helpers import find_gallery

from agentflow.samples import read_samples


def test_cancel_analysis_restores_editor_without_partial_results(window, tmp_path):
    from PySide6.QtTest import QTest

    assert window.save_changes(close=False)
    output = tmp_path / "cancelled"
    window.start_analysis(output)
    window.cancel_analysis()
    for _ in range(600):
        QTest.qWait(50)
        if window.centralWidget().isEnabled():
            break
    assert window.centralWidget().isEnabled()
    assert window.analysis_cancelled
    assert window.analysis_error is None
    assert not output.exists()
    assert not list(tmp_path.glob(".agentflow-*"))


def test_launcher_reopens_saved_analysis(window, demo):
    from agentflow.launcher import Launcher

    assert window.save_changes(close=False)
    launcher = Launcher()
    launcher.select(window.state.path, demo / "workflow/samples.csv")
    assert launcher.selection[0] == window.state.path
    assert len(launcher.selection[1]) == 3


def test_compensation_diagnostics_open_inside_app(window, demo):
    from agentflow.compensation_wizard import CompensationWizard

    wizard = CompensationWizard(window, [])
    wizard.spec = json.loads((demo / "compensation.json").read_text())
    # Matrix column order may differ from the order of control review images.
    wizard.spec["detectors"] = list(reversed(wizard.spec["detectors"]))
    # Existing demo diagnostics have the same files as exported review bundles.
    wizard.review_directory = demo
    source = demo / "control-diagnostics"
    # Choose a tiny local bundle without changing the source demo.
    import shutil
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        shutil.copytree(source, Path(folder) / "diagnostics")
        wizard.review_directory = Path(folder)
        seen = []

        def inspect():
            dialog = W.QApplication.activeModalWidget()
            choice = dialog.findChild(W.QComboBox)
            assert choice.count() == 4
            assert choice.itemText(0) == f"1. {wizard.spec['estimation']['controls'][0]['detector']}"
            choice.setCurrentIndex(1)
            picture = dialog.findChild(W.QScrollArea).widget()
            assert not picture.pixmap().isNull()
            seen.append(True)
            dialog.accept()

        QtCore.QTimer.singleShot(0, inspect)
        wizard.show_diagnostics()
        assert seen
    wizard.reject()


def test_failed_analysis_restores_editor(window, tmp_path, monkeypatch):
    from PySide6.QtTest import QTest

    assert window.save_changes(close=False)
    # Existing output is rejected by the same CLI safeguard.
    output = tmp_path / "existing"
    output.mkdir()
    window.start_analysis(output)
    for _ in range(600):
        QTest.qWait(50)
        if window.centralWidget().isEnabled():
            break
    assert window.centralWidget().isEnabled()
    assert "already exists" in window.analysis_error
    assert list(output.iterdir()) == []


def test_compensation_cleanup_selection_and_small_screen(window, demo, tmp_path, monkeypatch):
    from agentflow.compensation_wizard import CompensationWizard
    from agentflow.control_review import resolve_config

    window.records[0]["compensation_path"] = "assigned.json"
    wizard = CompensationWizard(window, ["BL1-A"])
    assert "2 of 3" in wizard.assignment_summary.text()
    assert "keeps assigned matrix" in wizard.assignments.itemText(0)
    wizard.set_config(resolve_config(json.loads((demo / "controls.json").read_text()), demo))
    cleanup = {
        "version": 1,
        "compensation": {"mode": "none"},
        "transforms": {"FSC-A": {"kind": "linear"}},
        "gates": [
            {"name": "cells", "kind": "range", "parent": "root", "channels": ["FSC-A"], "bounds": [0, None]},
            {
                "name": "singlets",
                "kind": "range",
                "parent": "cells",
                "channels": ["FSC-A"],
                "bounds": [1, None],
            },
        ],
    }
    path = tmp_path / "cleanup.json"
    path.write_text(json.dumps(cleanup))
    monkeypatch.setattr(W.QFileDialog, "getOpenFileName", lambda *a: (str(path), ""))
    wizard.spec = {"draft": True}
    wizard.choose_cleanup()
    assert wizard.spec is None
    assert wizard.configuration()["cleanup_gate"] == "singlets"
    wizard.cleanup_gate.setCurrentText("cells")
    assert wizard.configuration()["cleanup_gate"] == "cells"
    wizard.clear_cleanup()
    assert "cleanup_recipe" not in wizard.configuration()
    wizard.add_row("NEW-A")
    wizard.table.selectRow(wizard.table.rowCount() - 1)
    assert wizard.ax is None  # Never edit a previous control's stale histogram.
    assert "Choose" in wizard.status.text()
    wizard.resize(980, 620)
    wizard.show()
    W.QApplication.processEvents()
    point = wizard.apply_button.mapTo(wizard, QtCore.QPoint(0, 0))
    assert point.y() + wizard.apply_button.height() <= wizard.height()
    assert point.x() + wizard.apply_button.width() <= wizard.width()
    wizard.grab().save("/private/tmp/agentflow-compensation-setup.png")
    wizard.reject()
    window.records[0].pop("compensation_path")


def test_ratio_dialog_scatter_and_snapshot(window, tmp_path):
    import yaml

    def accept_ratio():
        dialog = W.QApplication.activeModalWidget()
        for button in dialog.findChildren(W.QPushButton):
            if button.text() == "Show scatter and apply ratio":
                button.click()
                return
        dialog.reject()

    QtCore.QTimer.singleShot(20, accept_ratio)
    QtCore.QTimer.singleShot(
        2000,
        lambda: W.QApplication.activeModalWidget().reject() if W.QApplication.activeModalWidget() else None,
    )
    window.ratio_dialog()
    gate = window.state.gate("gfp_cy5_ratio")
    assert gate is not None
    assert gate["channels"] == ["BL1-A", "RL1-A"]
    assert window.plot_type.currentText() == "Scatter"
    assert window.selector is None
    assert len(window.ax.lines) >= 3
    window.state.save()
    snapshot = yaml.safe_load(window.state.path.with_suffix(".reproducibility.yaml").read_text())
    assert snapshot["inspected_sample"]["instrument"]["detectors"]["BL1-A"]["gain"] == 1
    assert "fcs_keywords" in snapshot["inspected_sample"]["instrument"]
    W.QApplication.processEvents()
    window.grab().save("/private/tmp/agentflow-ratio-scatter.png")


def test_launcher_opens_yaml_and_rejects_ambiguous_recipe(window, demo, tmp_path, monkeypatch):
    import pandas as pd

    from agentflow.launcher import Launcher
    from agentflow.recipes import save_recipe

    folder = tmp_path / "yaml-project"
    folder.mkdir()
    save_recipe(folder / "recipe.yaml", window.state.recipe)
    pd.DataFrame(read_samples(demo / "workflow/samples.csv")).to_csv(folder / "samples.csv", index=False)
    monkeypatch.setattr(W.QFileDialog, "getExistingDirectory", lambda *a: str(folder))
    launcher = Launcher()
    launcher.open_folder()
    assert launcher.selection[0].name == "recipe.yaml"
    save_recipe(folder / "recipe.json", window.state.recipe)
    other = Launcher()
    other.open_folder()
    assert other.selection is None
    assert "multiple recipes" in other.status.text()
    launcher.show()
    W.QApplication.processEvents()
    launcher.grab().save("/private/tmp/agentflow-polished-launcher.png")
    launcher.close()
    other.close()


@pytest.mark.parametrize("size", [(980, 620), (1280, 720), (1440, 900)])
def test_counts_and_gallery_fit_without_scrolling(window, size):
    window.gallery_mode.setCurrentText("All populations")
    window.resize(*size)
    window.show_gate("live")
    W.QApplication.processEvents()
    window.update_gallery()
    W.QApplication.processEvents()
    from PySide6.QtTest import QTest

    QTest.qWait(150)
    assert (window.width(), window.height()) == size
    assert window.plot_scroll.verticalScrollBar().maximum() == 0, [
        (x.__class__.__name__, x.height(), x.minimumSizeHint().height())
        for x in (
            window.plot_scroll,
            window.title,
            window.subtitle,
            window.stack,
            window.canvas,
            window.bounds_widget,
        )
    ]
    for widget in (window.count, window.percent, window.review_button, window.gallery_canvas):
        top = widget.mapTo(window, QtCore.QPoint(0, 0))
        assert top.y() >= 0
        assert top.y() + widget.height() < window.height()
    assert window.gallery_canvas.height() <= window.gallery_panel.height()
    assert len(window.gallery_axes) >= 2
    window.gallery_canvas.draw()
    renderer = window.gallery_canvas.get_renderer()
    for ax in window.gallery_axes:
        extent = ax.get_tightbbox(renderer)
        assert extent.y0 >= -1
        assert extent.y1 <= window.gallery_canvas.height() + 1
    window.grab().save(f"/private/tmp/agentflow-layout-{size[0]}x{size[1]}.png")


def test_dummy_histograms_open_between_and_scatter_exploration_is_read_only(window):
    from agentflow.scatter_viewer import ScatterDialog

    assert window.range_mode.currentText() == "Between bounds"
    for gate in window.state.recipe["gates"]:
        if gate["kind"] == "range":
            assert all(value is not None for value in gate["bounds"])
    before = copy.deepcopy(window.state.recipe)
    dialog = ScatterDialog(window)
    dialog.population.setCurrentText("live")
    dialog.x.setCurrentText("BL1-A")
    dialog.y.setCurrentText("RL1-A")
    dialog.style.setCurrentText("Density")
    assert dialog.ax.get_xlabel() == "BL1-A · logicle"
    assert dialog.ax.get_ylabel() == "RL1-A · logicle"
    assert f"{window.state.counts()['live']:,}" in dialog.count.text()
    assert window.state.recipe == before

    def fill():
        active = W.QApplication.activeModalWidget()
        assert active.findChild(W.QComboBox, "parent_population").currentText() == "live"
        assert active.findChild(W.QComboBox, "x_detector").currentText() == "BL1-A"
        assert active.findChild(W.QComboBox, "y_detector").currentText() == "RL1-A"
        active.findChild(W.QLineEdit, "population_name").setText("reporter_subset")
        next(b for b in active.findChildren(W.QPushButton) if b.text() == "Add draft population").click()

    QtCore.QTimer.singleShot(0, fill)
    dialog.create_population()
    assert window.state.draft("reporter_subset")["parent"] == "live"
    assert window.state.draft("reporter_subset")["channels"] == ["BL1-A", "RL1-A"]
    dialog.close()


@pytest.mark.parametrize("size,minimum", [((980, 620), 2), ((1280, 720), 3), ((1440, 900), 3)])
def test_compact_sample_comparison_shows_multiple_plots(window, size, minimum):
    window.resize(*size)
    window.gallery_mode.setCurrentText("Compare samples")
    W.QApplication.processEvents()
    window.update_gallery()
    W.QApplication.processEvents()
    assert len(window.gallery_axes) >= minimum
    assert window.plot_scroll.verticalScrollBar().maximum() == 0
    window.gallery_canvas.draw()
    renderer = window.gallery_canvas.get_renderer()
    for ax in window.gallery_axes:
        extent = ax.get_tightbbox(renderer)
        assert extent.x0 >= -1
        assert extent.x1 <= window.gallery_canvas.width() + 1
        assert extent.y0 >= -1
        assert extent.y1 <= window.gallery_canvas.height() + 1
    window.grab().save(f"/private/tmp/agentflow-compare-{size[0]}x{size[1]}.png")


def test_delete_population_cascade_cancel_undo_and_save(window, monkeypatch):
    from agentflow.engine import load_recipe

    candidate = copy.deepcopy(window.state.recipe)
    candidate["gates"].extend(
        [
            {
                "name": "gfp_child",
                "parent": "gfp",
                "kind": "range",
                "channels": ["BL1-A"],
                "bounds": [5, 7],
                "reviewed": False,
            },
            {
                "name": "double",
                "parent": "live",
                "kind": "boolean",
                "channels": ["BL1-A", "RL1-A"],
                "references": ["gfp", "cy5"],
                "operation": "and",
                "reviewed": False,
            },
        ]
    )
    candidate["sample_overrides"] = {"DUMMY-2": {"gfp": {"reviewed": True}, "cy5": {"reviewed": True}}}
    window.state.apply(candidate)
    window.rebuild("gfp")
    before = copy.deepcopy(window.state.recipe)
    monkeypatch.setattr(W.QMessageBox, "exec", lambda self: W.QMessageBox.Cancel)
    window.delete_population()
    assert window.state.recipe == before
    monkeypatch.setattr(W.QMessageBox, "exec", lambda self: W.QMessageBox.Yes)
    assert window.state.deletion_set("gfp") == ["gfp", "gfp_child", "double"]
    window.delete_population()
    assert window.active_name == "live"
    assert all(window.state.gate(n) is None for n in ["gfp", "gfp_child", "double"])
    assert window.state.recipe["sample_overrides"]["DUMMY-2"] == {"cy5": {"reviewed": True}}
    assert window.state.counts()["cy5"] > 0
    window.travel(False)
    assert window.state.recipe == before
    window.travel(True)
    assert window.state.gate("gfp") is None
    window.save_changes(close=False)
    assert all(g["name"] != "gfp" for g in load_recipe(window.state.path)["gates"])
    window.state.sample_scope = True
    with pytest.raises(ValueError, match="All samples"):
        window.state.delete_population("cy5")
    window.state.sample_scope = False
    with pytest.raises(ValueError, match="at least one"):
        window.state.delete_population("cells")


def test_sample_mfi_default_uses_metadata_and_untransformed_signal(window):
    assert window.gallery_mode.currentText() == "All populations"
    window.gallery_mode.setCurrentText("Sample MFI")
    window.summary_detector.setCurrentIndex(0)
    table = window.sample_summary_table()
    assert len(table) == len(window.records)
    first = table.iloc[0]
    prepared, masks = window.session.get(window.records[0], window.state.recipe)
    expected = prepared.values.loc[masks[first.population], first.detector].mean()
    assert first.value == pytest.approx(expected)
    assert first.event_count == int(masks[first.population].sum())
    window.summary_statistic.setCurrentIndex(1)
    assert window.sample_summary_table().iloc[0].value == pytest.approx(
        prepared.values.loc[masks[first.population], first.detector].median()
    )
    window.update_gallery()
    ax = next(iter(window.gallery_axes))
    sid = window.gallery_axes[ax][1][1]
    window.select_gallery(SimpleNamespace(inaxes=ax, ydata=1))
    assert window.record["sample_id"] == sid


def test_scatter_limits_resist_outliers_without_changing_data():
    from agentflow.plot_views import scatter_limits

    data = np.column_stack([np.arange(1000), np.arange(1000)]).astype(float)
    data[-1] = 1e8
    original = data.copy()
    central = scatter_limits(data, ["FSC-A", "SSC-A"])
    full = scatter_limits(data, ["FSC-A", "SSC-A"], full_range=True)
    assert central[1].max() < 2000
    assert full[1].min() > 1e8
    np.testing.assert_array_equal(data, original)
    assert scatter_limits(data, ["FL1-A", "SSC-A"]) is None


def test_summary_shows_30_samples_and_refreshes_after_gate_edit(window):
    # Distinct sample IDs may legitimately refer to reused synthetic data.
    window.gallery_mode.setCurrentText("Sample MFI")
    window.records = [
        dict(window.records[0], sample_id=f"S{i}", condition=f"Condition {i}") for i in range(30)
    ]
    window.record = window.records[0]
    window.show_gate("gfp")
    window.update_gallery()
    assert window.summary_population.currentText() == "gfp"
    ax = next(iter(window.gallery_axes))
    assert len(ax.patches) == 30
    assert window.gallery_page.maximum() == 1
    before = window.sample_summary_table()
    gate = window.state.gate("gfp")
    prepared, masks = window.session.get(window.records[0], window.state.recipe)
    values = prepared.transformed.loc[masks["gfp"], gate["channels"][0]]
    # Tightening the gate must invalidate cached memberships and change the actual bars.
    bounds = [float(values.quantile(0.8)), gate["bounds"][1]]
    window.perform(lambda: window.state.geometry("gfp", "bounds", bounds), redraw=False)
    W.QApplication.processEvents()
    window.update_gallery()
    after = window.sample_summary_table()
    assert (after.event_count < before.event_count).all()
    assert not np.allclose(after.value, before.value)
    ax = next(iter(window.gallery_axes))
    np.testing.assert_allclose([bar.get_width() for bar in ax.patches], after.value)
    window.summary_follow.setChecked(False)
    window.summary_population.setCurrentText("live")
    window.show_gate("cy5")
    window.update_gallery()
    assert window.summary_population.currentText() == "live"


def test_comparison_titles_include_condition_and_file(window):
    window.records[0]["condition"] = "Accutase 37C (5 min)"
    window.gallery_mode.setCurrentText("Compare samples")
    ax = find_gallery(window, ("sample", window.records[0]["sample_id"]))
    assert "Accutase 37C (5 min)" in ax.get_title()
    assert window.records[0]["sample_id"] in ax.get_title()


def test_density_grid_uses_visible_scatter_extent():
    from matplotlib.figure import Figure

    from agentflow.plot_views import draw_events, scatter_limits

    rng = np.random.default_rng(17)
    cloud = rng.normal(500000, 100000, (5000, 2))
    data = np.vstack([cloud, [1e8, 1e8]])
    original = data.copy()
    limits = scatter_limits(data, ["FSC-A", "SSC-A"])
    ax = Figure().subplots()
    draw_events(ax, data, ["FSC-A", "SSC-A"], limits=limits)
    occupied = ax.collections[0].get_offsets()
    assert len(occupied) > 500  # Fine cell-cloud detail, not a handful of giant full-range bins.
    assert occupied[:, 0].max() < 2e6
    np.testing.assert_array_equal(data, original)


@pytest.mark.parametrize("total", [5, 6, 7])
def test_comparison_last_page_keeps_fixed_two_by_two_cells(window, total):
    window.records = [
        dict(window.records[0], sample_id=f"S{i}", condition=f"Condition {i}") for i in range(total)
    ]
    window.gallery_mode.setCurrentText("Compare samples")
    window.update_gallery()
    first = [ax.get_position().bounds for ax in window.gallery_axes]
    assert len(first) == 4
    window.gallery_page.setValue(2)
    window.update_gallery()
    last = list(window.gallery_axes)
    assert len(last) == total - 4
    for i, ax in enumerate(last):
        np.testing.assert_allclose(ax.get_position().bounds, first[i])
        assert ax.get_subplotspec().get_gridspec().get_geometry() == (2, 2)


def test_compensation_logicle_preserves_raw_threshold_selection(window, demo, tmp_path):
    from agentflow import flowkit
    from agentflow.compensation_wizard import CompensationWizard
    from agentflow.control_review import resolve_config
    from agentflow.engine import make_transform
    from agentflow.workflow import default_transform

    wizard = CompensationWizard(window, ["BL1-A"])
    config = resolve_config(json.loads((demo / "controls.json").read_text()), demo)
    wizard.set_config(config)
    wizard.table.selectRow(0)
    wizard.preview()
    assert "logicle" in wizard.ax.get_xlabel()
    detector, path = [wizard.table.item(0, c).text() for c in range(2)]
    sample = flowkit.Sample(path)
    transform = make_transform(default_transform(sample, detector))
    values = np.array([-100.0, 0.0, 100.0, 10000.0])
    np.testing.assert_allclose(wizard.ax.xaxis.get_transform().transform(values), transform.apply(values))
    before = wizard.configuration()
    wizard.place_threshold(SimpleNamespace(button=1, inaxes=wizard.ax, xdata=250.0))
    after = wizard.configuration()
    assert after["controls"][0]["negative_max"] == 250.0
    assert after["controls"][0]["positive_min"] == before["controls"][0]["positive_min"]
    raw = sample.get_channel_events(detector, source="raw")
    assert f"Negative: {np.count_nonzero(raw <= 250):,}" in wizard.status.text()
    wizard.canvas.draw()
    wizard.figure.savefig(tmp_path / "compensation.png")
    wizard.reject()
