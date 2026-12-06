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

from agentflow.samples import read_samples


def test_plate_preparation_yields_and_supersedes_stale_work(window, monkeypatch):
    import itertools

    from agentflow import workbench_gallery

    window.gallery_mode.setCurrentText("Sample MFI")
    window.summary_follow.setChecked(False)
    window.summary_population.setCurrentText("root")
    calls = []
    monkeypatch.setattr(window.session, "metrics", lambda *args: calls.append(args))
    ticks = itertools.count()
    monkeypatch.setattr(workbench_gallery.time, "perf_counter", lambda: next(ticks))
    window.request_gallery()
    window._gallery_timer.stop()
    window._prepare_gallery()
    assert len(calls) == 1
    assert window.gallery_pending
    assert "1/3" in window.gallery_range.text()
    window.summary_population.setCurrentText("live")
    window.request_gallery()
    window._gallery_timer.stop()
    window._prepare_gallery()
    assert len(calls) == 2
    assert calls[-1][2] == "live"
    assert calls[-1][0] == window.records[0]
    window.focus_plot.setChecked(True)
    window._gallery_timer.stop()
    window._prepare_gallery()
    assert not window.gallery_pending


def test_polygon_help_and_rename_in_multisample_view(window, monkeypatch):
    window.rebuild("cells")
    assert "Ctrl+click" in window.help.text()
    assert "Drag inside" in window.help.text()
    before = window.state.counts()
    window.summary_follow.setChecked(False)
    window.summary_population.setCurrentText("cells")
    monkeypatch.setattr(W.QInputDialog, "getText", lambda *a, **k: ("Intact cells", True))
    window.rename_population()
    assert window.active_name == "Intact cells"
    assert window.summary_population.currentText() == "Intact cells"
    assert window.state.counts()["Intact cells"] == before["cells"]
    assert window.state.gate("singlets")["parent"] == "Intact cells"
    window.travel(False)
    assert "cells" in window.names
    window.travel(True)
    assert "Intact cells" in window.names
    assert window.save_changes()
    saved = json.loads(window.state.path.read_text())
    assert saved["gates"][0]["name"] == "Intact cells"


def test_choose_gate_type_after_population_creation(window):
    def fill():
        dialog = W.QApplication.activeModalWidget()
        assert dialog.findChild(W.QComboBox, "gate_kind").currentText() == "Choose in plot"
        dialog.findChild(W.QLineEdit, "population_name").setText("choose_later")
        next(b for b in dialog.findChildren(W.QPushButton) if b.text() == "Add draft population").click()

    QtCore.QTimer.singleShot(0, fill)
    window.new_population()
    assert window.active_name == "choose_later"
    assert window.state.gate("choose_later") is None
    assert window.count.text() == "—"
    assert "choose_later" not in window.state.counts()
    window.gate_type.setCurrentText("polygon")
    window.gate_type.activated.emit(window.gate_type.currentIndex())
    assert window.state.draft("choose_later")["kind"] == "polygon"
    assert window.state.draft("choose_later")["parent"] == "live"
    window.redraw_gate_button.click()
    assert not window.selector._selection_completed
    # Switching while a polygon is unfinished retains the named population.
    window.gate_type.setCurrentText("rectangle")
    window.gate_type.activated.emit(window.gate_type.currentIndex())
    assert window.active_name == "choose_later"
    assert window.state.draft("choose_later")["kind"] == "rectangle"
    window.travel(False)
    assert window.state.draft("choose_later")["kind"] == "polygon"
    assert window.save_changes()
    assert json.loads(window.state.path.read_text())["draft_gates"][-1]["kind"] == "polygon"


def test_polygon_tools_return_preview_to_gating_axes(window):
    window.gates.setCurrentRow(window.names.index("cells"))
    window.gate_type.setCurrentText("polygon")
    window.change_gate_type()
    before = window.state.counts()
    window.x_scale.setCurrentText("Asinh")
    assert not window.selector.active
    window.add_point_button.click()
    assert window.x_scale.currentText() == "Recipe scale"
    assert window.selector.active and window.selector.insert_mode
    assert window.state.counts() == before
    window.edit_scope.setCurrentText("This sample only")
    assert not window.gate_type.isEnabled()


def test_unfinished_double_click_polygon_and_escape_restore(window):
    from matplotlib.backend_bases import MouseEvent

    window.state.add_draft("drawing", "live", ["BL1-A", "YL2-A"], "polygon")
    window.rebuild("drawing")
    window.canvas.draw()
    xl, yl = window.ax.get_xlim(), window.ax.get_ylim()
    vertices = [[xl[0] + a * (xl[1] - xl[0]), yl[0] + b * (yl[1] - yl[0])]
                for a, b in [(0.2, 0.2), (0.8, 0.2), (0.5, 0.8)]]
    for i, point in enumerate(vertices):
        x, y = window.ax.transData.transform(point)
        for event_name in ("motion_notify_event", "button_press_event", "button_release_event"):
            event = MouseEvent(event_name, window.canvas, x, y, button=1, dblclick=i == 2)
            window.canvas.callbacks.process(event_name, event)
    assert window.state.draft("drawing") is None
    np.testing.assert_allclose(window.state.gate("drawing")["vertices"], vertices)
    before = window.state.counts()
    window.redraw_gate()
    assert not window.selector._selection_completed
    from PySide6.QtTest import QTest
    QTest.keyClick(window.canvas, QtCore.Qt.Key_Escape)
    assert window.selector._selection_completed
    assert window.state.counts() == before
    assert not window.state.gate("drawing")["reviewed"]


def test_axis_picker_changes_view_only_and_zoom_survives_sample_change(window, monkeypatch):
    before = window.state.counts()
    monkeypatch.setattr(W.QInputDialog, "getItem", lambda *a, **k: ("BL1-A", True))
    window.axis_picked(SimpleNamespace(artist=window.ax.xaxis.label))
    assert window.display_channels(window.state.gate("live"))[0] == "BL1-A"
    assert window.state.counts() == before
    assert not window.selector.active
    assert not window.edit_button.isEnabled()
    window.ax.set_xlim(1, 2)
    window.ax.set_ylim(3, 4)
    window.sample_choice.setCurrentIndex(1)
    np.testing.assert_allclose(window.ax.get_xlim(), [1, 2])
    np.testing.assert_allclose(window.ax.get_ylim(), [3, 4])
    window.gating_axes()
    assert window.selector.active
    assert window.state.gate("live")["channels"] != ["BL1-A"]
    assert window.breadcrumbs.textFormat() == QtCore.Qt.RichText
    assert "href=" in window.breadcrumbs.text()
    window.breadcrumbs.linkActivated.emit(str(window.names.index("cells")))
    assert window.active_name == "cells"


def test_linked_quadrant_dialog_and_comparison_are_native_and_read_only(window):
    from agentflow.workspace_dialogs import ComparisonDialog, QuadrantDialog

    dialog = QuadrantDialog(window)
    dialog.name.setText("reporters")
    dialog.x.setCurrentText("BL1-A")
    dialog.y.setCurrentText("YL2-A")
    dialog.x_cut.setValue(.5)
    dialog.y_cut.setValue(.5)
    next(b for b in dialog.findChildren(W.QPushButton) if b.text() == "Create four populations").click()
    assert window.active_name == "reporters ++"
    masks = window.state.masks()
    names = [g["name"] for g in window.state.recipe["gates"] if g.get("quadrant_group") == "reporters"]
    np.testing.assert_array_equal(sum(masks[n].astype(int) for n in names), masks["live"].astype(int))
    from agentflow.engine import make_transform
    expected = make_transform(window.state.recipe["transforms"]["BL1-A"]).apply(np.array([.5]))[0]
    assert window.state.gate("reporters ++")["bounds"][0] == pytest.approx(expected)
    edit = QuadrantDialog(window)
    before_bounds = copy.deepcopy(window.state.gate("reporters ++")["bounds"])
    next(b for b in edit.findChildren(W.QPushButton) if b.text() == "Apply linked thresholds").click()
    assert window.state.gate("reporters ++")["bounds"] == before_bounds
    before = copy.deepcopy(window.state.recipe)
    for backgate in (False, True):
        comparison = ComparisonDialog(window, backgate=backgate)
        axes = comparison.canvas.figure.axes
        assert len(axes) == (1 if backgate else 2)
        if not backgate:
            axes[0].set_xlim(0, 1)
            assert axes[1].get_xlim() == (0, 1)
            comparison.pin()
            assert comparison.choice.currentData() in window.pinned
        assert window.state.recipe == before
        comparison.close()


def test_sample_browser_search_flags_preview_and_error_visibility(window, monkeypatch):
    from agentflow.sample_browser import SampleBrowser

    browser = SampleBrowser(window)
    browser.timer.stop()
    original = window.session.get
    def get(record, recipe):
        if record["sample_id"] == window.records[1]["sample_id"]:
            raise ValueError("Missing synthetic input")
        return original(record, recipe)
    monkeypatch.setattr(window.session, "get", get)
    while browser.cursor < len(window.records):
        browser.load_next()
        browser.timer.stop()
    assert browser.table.item(0, 3).data(QtCore.Qt.DecorationRole) is not None
    assert browser.table.item(1, 5).text() == "Error"
    assert "Missing synthetic input" in browser.table.item(1, 6).text()
    browser.search.setText("missing synthetic")
    assert browser.table.isRowHidden(0)
    assert not browser.table.isRowHidden(1)
    browser.search.clear()
    browser.low_count.setValue(1000000)
    assert "Low count" in browser.table.item(0, 6).text()
    browser.table.selectRow(2)
    browser.open_selected()
    assert window.record == window.records[2]
    browser.close()


def test_workspace_checkpoint_restore_and_recovery_preserve_saved_file(window, monkeypatch):
    before = window.state.path.read_bytes()
    monkeypatch.setattr(W.QInputDialog, "getText", lambda *a, **k: ("baseline", True))
    window.save_checkpoint()
    window.upper.setText("3500")
    window.autosave_pending_fields()
    assert window.state.recovery_path.exists()
    assert window.state.path.read_bytes() == before
    changed = copy.deepcopy(window.state.gate("live"))
    monkeypatch.setattr(W.QInputDialog, "getItem", lambda *a, **k: ("baseline", True))
    window.restore_checkpoint()
    assert window.state.gate("live")["bounds"] != changed["bounds"]
    window.travel(False)
    assert window.state.gate("live") == changed
    assert "Undo" in window.undo_button.text()


def test_unfinished_run_and_summary_export_stop_before_file_dialog(window, monkeypatch):
    window.state.add_draft("not drawn", "live", ["BL1-A", "YL2-A"])
    def unexpected(*args, **kwargs):
        pytest.fail("Unfinished analysis must stop before choosing an output path")
    monkeypatch.setattr(W.QFileDialog, "getExistingDirectory", unexpected)
    monkeypatch.setattr(W.QFileDialog, "getSaveFileName", unexpected)
    window.run_analysis()
    assert "not drawn" in window.message.text()
    window.export_sample_summary()
    assert "not drawn" in window.message.text()


def test_review_all_one_click_pin_and_keyboard_shortcuts(window):
    from PySide6.QtTest import QTest

    assert any(not g.get("reviewed") for g in window.state.recipe["gates"])
    assert window.review_all_button.isEnabled()
    assert not window.unreviewed_pill.isHidden()
    window.review_all_button.click()
    assert all(g.get("reviewed") for g in window.state.recipe["gates"])
    assert window.unreviewed_pill.isHidden()
    window.travel(False)
    assert any(not g.get("reviewed") for g in window.state.recipe["gates"])

    # 1-click Pin button pins and unpins current sample and persists to display.
    window.pin_button.click()
    assert window.record["sample_id"] in window.pinned
    assert window.pin_button.isChecked()
    assert window.state.recipe["display"]["pinned_samples"] == [window.record["sample_id"]]
    window.pin_button.click()
    assert window.record["sample_id"] not in window.pinned
    assert not window.pin_button.isChecked()

    # Keyboard shortcuts step samples, toggle pin/focus, and ignore typing in inputs.
    window.canvas.setFocus()
    QTest.keyClick(window, QtCore.Qt.Key.Key_BracketRight)
    assert window.record["sample_id"] == "DUMMY-2"
    QTest.keyClick(window, QtCore.Qt.Key.Key_BracketLeft)
    assert window.record["sample_id"] == "DUMMY-1"
    QTest.keyClick(window, QtCore.Qt.Key.Key_F)
    assert window.focus_plot.isChecked()
    QTest.keyClick(window, QtCore.Qt.Key.Key_F)
    assert not window.focus_plot.isChecked()
    window.upper.setFocus()
    QTest.keyClick(window, QtCore.Qt.Key.Key_BracketRight)
    assert window.record["sample_id"] == "DUMMY-1"


def test_lazy_detector_choices_include_unconfigured_acquired_channels(window, monkeypatch):
    # Remove an acquired fluorescence detector from transforms; it should still be selectable.
    candidate = copy.deepcopy(window.state.recipe)
    candidate["gates"] = [g for g in candidate["gates"] if "RL1-A" not in g["channels"]]
    candidate["transforms"].pop("RL1-A", None)
    window.state.apply(candidate, reprepare=True)
    window.rebuild("live")
    assert "RL1-A" not in window.state.recipe["transforms"]
    monkeypatch.setattr(W.QInputDialog, "getItem", lambda *a, **k: ("RL1-A", True))
    window.axis_picked(SimpleNamespace(artist=window.ax.xaxis.label))
    assert "RL1-A" in window.state.recipe["transforms"]
    assert window.display_channels(window.state.gate("live"))[0] == "RL1-A"


def test_launcher_detects_gates_yaml_and_tracks_recent(window, demo, tmp_path, monkeypatch):
    import pandas as pd

    from agentflow.launcher import Launcher
    from agentflow.recipes import save_recipe

    folder = tmp_path / "gates-project"
    folder.mkdir()
    save_recipe(folder / "gates.yaml", window.state.recipe)
    pd.DataFrame(read_samples(demo / "workflow/samples.csv")).to_csv(folder / "samples.csv", index=False)
    recent_file = tmp_path / "recent.json"
    monkeypatch.setattr(W.QFileDialog, "getExistingDirectory", lambda *a: str(folder))
    launcher = Launcher(recent_path=recent_file)
    launcher.open_folder()
    assert launcher.selection[0].name == "gates.yaml"
    launcher.close()

    reopened = Launcher(recent_path=recent_file)
    assert reopened.recent_list.count() == 1
    assert "gates.yaml" in reopened.recent_list.item(0).text()
    reopened._open_recent_item(reopened.recent_list.item(0))
    assert reopened.selection[0] == (folder / "gates.yaml").resolve()
    reopened.close()


def test_quick_draw_split_threshold_polygon_and_escape(window):
    from matplotlib.backend_bases import MouseEvent
    from PySide6.QtTest import QTest

    # 1. Quick-draw a linked −/+ split directly on live (FL/BL1-A × FSC-A) with 1 click!
    window.gates.setCurrentRow(window.names.index("live"))
    window.start_quick_draw("split")
    assert not window.quick_draw_bar.isHidden()
    assert window.qd_parent.currentText() == "live"
    window.qd_name.setText("reporter")
    window.qd_x.setCurrentIndex(window.qd_x.findData("BL1-A"))
    window.qd_y.setCurrentIndex(window.qd_y.findData("FSC-A"))
    window.canvas.draw()
    xlim, ylim = window.ax.get_xlim(), window.ax.get_ylim()
    cut = xlim[0] + 0.5 * (xlim[1] - xlim[0])
    x_px, y_px = window.ax.transData.transform((cut, sum(ylim) / 2))
    for ev in ("button_press_event", "button_release_event"):
        MouseEvent(ev, window.canvas, x_px, y_px, button=1)._process()
    assert window.quick_draw_bar.isHidden()
    assert window.active_name == "reporter+"
    assert window.state.gate("reporter-")["split_group"] == "reporter"
    assert window.state.gate("reporter+")["split_group"] == "reporter"
    assert window.range_y.currentData() == "FSC-A"
    masks = window.state.masks()
    assert not (masks["reporter-"] & masks["reporter+"]).any()
    np.testing.assert_array_equal(masks["reporter-"] | masks["reporter+"], masks["live"])

    # Undo removes both halves in a single step.
    window.travel(False)
    assert window.state.gate("reporter-") is None and window.state.gate("reporter+") is None

    # 2. Switching samples during quick-draw stays in quick-draw mode; Escape cancels cleanly.
    window.start_quick_draw("threshold_above")
    window.step_sample(1)
    assert window.record["sample_id"] == "DUMMY-2"
    assert window._quick_draw_active
    QTest.keyClick(window.canvas, QtCore.Qt.Key.Key_Escape)
    assert not window._quick_draw_active
    assert window.quick_draw_bar.isHidden()


def test_range_y_axis_picker_switches_display_y_without_locking_edits(window, monkeypatch):
    window.gates.setCurrentRow(window.names.index("live"))
    assert window.display_channels(window.state.gate("live")) == ["BV1-A", "SSC-A"]
    monkeypatch.setattr(W.QInputDialog, "getItem", lambda *a, **k: ("FSC-A", True))
    window.axis_picked(SimpleNamespace(artist=window.ax.yaxis.label))
    assert window.range_y.currentData() == "FSC-A"
    assert window.display_channels(window.state.gate("live")) == ["BV1-A", "FSC-A"]
    assert window.selector.active
    assert window.edit_button.isEnabled()


def test_import_template_dialog_previews_and_applies_undoably(window, tmp_path):
    from agentflow.recipes import save_recipe
    from agentflow.workspace_dialogs import ImportTemplateDialog

    source = copy.deepcopy(window.state.recipe)
    source["gates"] = source["gates"][:3]
    for g in source["gates"]:
        g["reviewed"] = True
    src_path = tmp_path / "prior_gates.yaml"
    save_recipe(src_path, source)

    before_names = [g["name"] for g in window.state.recipe["gates"]]
    dialog = ImportTemplateDialog(window, src_path)
    assert dialog.table.rowCount() == 3
    assert dialog.apply_button.isEnabled()
    dialog.apply()
    assert [g["name"] for g in window.state.recipe["gates"]] == before_names[:3]
    assert all(not g["reviewed"] for g in window.state.recipe["gates"])
    window.travel(False)
    assert [g["name"] for g in window.state.recipe["gates"]] == before_names


def test_resizable_sidebar_unreviewed_save_prompt_and_sibling_switcher(window, tmp_path, monkeypatch):
    from agentflow.recipes import save_recipe

    assert window.body_splitter.count() == 2
    assert window.plot_splitter.count() == 2

    # Clicking the amber unreviewed pill jumps to an unreviewed gate.
    window.state.review("live")
    window.show_gate("live")
    window.unreviewed_pill.click()
    assert not window.state.gate(window.active_name).get("reviewed")

    # Save & close interactive prompt: Cancel aborts, Mark all reviewed & save approves all and saves.
    seen = []

    def fake_exec(box):
        seen.append(box.text())
        if len(seen) == 1:
            box.setClickedButton = None
            for btn in box.buttons():
                if btn.text() == "Cancel":
                    box._clicked = btn
        else:
            for btn in box.buttons():
                if "Mark all reviewed" in btn.text():
                    box._clicked = btn
        return 0

    monkeypatch.setattr(W.QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(W.QMessageBox, "clickedButton", lambda self: getattr(self, "_clicked", None))
    window.save_interactive()
    assert not window.state.saved
    window.save_interactive()
    assert window.state.saved
    assert all(g.get("reviewed") for g in window.state.recipe["gates"])

    # Sibling recipe switcher finds gates_*.yaml in the same folder and opens it cleanly.
    sibling = window.state.path.parent / "gates_k562.yaml"
    save_recipe(sibling, window.state.recipe)
    window._populate_sibling_recipes()
    assert [a.text() for a in window.sibling_menu.actions()] == ["gates_k562.yaml"]
    window.switch_sibling_recipe(sibling)
    assert window.open_windows and window.open_windows[-1].state.path == sibling
    window.open_windows[-1].discarding = True
    window.open_windows[-1].close()
