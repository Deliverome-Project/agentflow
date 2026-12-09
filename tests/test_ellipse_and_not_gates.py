"""Tests for elliptical gates (FlowKit EllipsoidGate) and Boolean NOT gates."""

import io
import math
from types import SimpleNamespace

import numpy as np
import pytest

from agentflow import flowkit
from agentflow.editor_state import EditorState
from agentflow.ellipse import ellipse_boundary_points, ellipse_bounds, ellipse_covariance, ellipse_from_bounds
from agentflow.engine import analyze_sample, build_strategy, evaluate, prepare
from agentflow.overrides import effective_recipe
from agentflow.plots import new_figure, save_qc
from agentflow.recipe_diff import diff_recipes, format_recipe_diff
from agentflow.recipes import load_recipe, save_recipe, validate
from agentflow.transform_edit import retransform
from agentflow.workflow import mark_unreviewed


def _synthetic_sample(n=1200):
    rng = np.random.default_rng(7)
    events = np.column_stack(
        [
            rng.uniform(0, 200_000, n),
            rng.uniform(0, 150_000, n),
            rng.uniform(-50, 20_000, n),
            rng.uniform(-50, 20_000, n),
        ]
    )
    return flowkit.Sample(events, channel_labels=["FSC-A", "SSC-A", "BL1-A", "YL2-A"], sample_id="s1")


def _base_recipe():
    return {
        "version": 2,
        "compensation": {"mode": "none"},
        "transforms": {
            "FSC-A": {"kind": "linear"},
            "SSC-A": {"kind": "linear"},
            "BL1-A": {"kind": "asinh", "cofactor": 150},
            "YL2-A": {"kind": "asinh", "cofactor": 150},
        },
        "gates": [
            {
                "name": "cells",
                "parent": "root",
                "kind": "ellipse",
                "channels": ["FSC-A", "SSC-A"],
                "center": [100_000.0, 75_000.0],
                "radii": [55_000.0, 35_000.0],
                "angle": 25.0,
                "reviewed": True,
            },
            {
                "name": "dead",
                "parent": "cells",
                "kind": "ellipse",
                "channels": ["BL1-A", "YL2-A"],
                "center": [4.0, 4.0],
                "radii": [1.5, 1.0],
                "angle": -30.0,
                "reviewed": True,
            },
            {
                "name": "live",
                "parent": "cells",
                "kind": "boolean",
                "operation": "not",
                "references": ["dead"],
                "channels": ["BL1-A", "YL2-A"],
                "reviewed": True,
            },
        ],
    }


def test_ellipse_and_boolean_not_exact_flowkit_membership_and_gatingml(tmp_path):
    sample = _synthetic_sample()
    recipe = _base_recipe()
    prepared = prepare(sample, recipe)
    masks = evaluate(prepared, recipe)

    # Exact analytical rotated ellipse membership for "cells"
    cx, cy = 100_000.0, 75_000.0
    rx, ry = 55_000.0, 35_000.0
    theta = math.radians(25.0)
    c, s = math.cos(theta), math.sin(theta)
    dx = prepared.transformed["FSC-A"].to_numpy() - cx
    dy = prepared.transformed["SSC-A"].to_numpy() - cy
    u = c * dx + s * dy
    v = -s * dx + c * dy
    expected_cells = (u / rx) ** 2 + (v / ry) ** 2 <= 1.0
    assert np.array_equal(masks["cells"], expected_cells)
    assert 0 < masks["cells"].sum() < sample.event_count

    # Exact rotated ellipse membership for "dead" inside "cells"
    cx2, cy2, rx2, ry2 = 4.0, 4.0, 1.5, 1.0
    t2 = math.radians(-30.0)
    c2, s2 = math.cos(t2), math.sin(t2)
    dx2 = prepared.transformed["BL1-A"].to_numpy() - cx2
    dy2 = prepared.transformed["YL2-A"].to_numpy() - cy2
    expected_dead = masks["cells"] & (((c2 * dx2 + s2 * dy2) / rx2) ** 2 + ((-s2 * dx2 + c2 * dy2) / ry2) ** 2 <= 1.0)
    assert np.array_equal(masks["dead"], expected_dead)

    # Exact Boolean NOT: live == cells & ~dead (Sony NOT gate semantics)
    assert np.array_equal(masks["live"], masks["cells"] & ~masks["dead"])
    assert masks["dead"].sum() + masks["live"].sum() == masks["cells"].sum()
    assert not (masks["live"] & ~masks["cells"]).any()

    # GatingML 2.0 export includes native EllipsoidGate and BooleanGate NOT
    strategy = build_strategy(recipe, prepared.matrix)
    buf = io.BytesIO()
    flowkit.export_gatingml(strategy, buf)
    xml = buf.getvalue().decode("utf-8")
    assert "EllipsoidGate" in xml
    assert "BooleanGate" in xml
    assert "<gating:not>" in xml

    # JSON & YAML round-trip + analyze_sample
    for suffix in (".json", ".yaml"):
        path = tmp_path / f"recipe{suffix}"
        save_recipe(path, recipe)
        reloaded = load_recipe(path)
        assert reloaded == recipe
    summary = analyze_sample(sample, recipe)
    counts = dict(zip(summary["gate"], summary["count"], strict=True))
    assert counts["dead"] + counts["live"] == counts["cells"]


@pytest.mark.parametrize(
    "bad_patch",
    [
        {"radii": [0.0, 10.0]},
        {"radii": [-5.0, 10.0]},
        {"radii": [10.0]},
        {"center": [1.0, float("nan")]},
        {"angle": float("inf")},
        {"angle": True},
        {"angle": None},
    ],
)
def test_ellipse_validation_rejects_invalid_geometry(bad_patch):
    recipe = _base_recipe()
    recipe["gates"][0].update(bad_patch)
    with pytest.raises((ValueError, TypeError)):
        validate(recipe)


def test_boolean_not_validation_rules():
    # Reject 0 references
    r0 = _base_recipe()
    r0["gates"][2]["references"] = []
    with pytest.raises(ValueError, match="exactly one"):
        validate(r0)

    # Reject 2 references for NOT
    r2 = _base_recipe()
    r2["gates"][2]["references"] = ["cells", "dead"]
    with pytest.raises(ValueError, match="exactly one"):
        validate(r2)

    # Reject referencing root or forward gate
    r_root = _base_recipe()
    r_root["gates"][2]["references"] = ["root"]
    with pytest.raises(ValueError, match="precede"):
        validate(r_root)

    # Reject unknown operation
    r_xor = _base_recipe()
    r_xor["gates"][2]["operation"] = "xor"
    with pytest.raises(ValueError, match="'and', 'or', or 'not'"):
        validate(r_xor)

    # AND/OR still require >= 2 distinct references
    r_and = _base_recipe()
    r_and["gates"][2]["operation"] = "and"
    r_and["gates"][2]["references"] = ["dead"]
    with pytest.raises(ValueError, match="at least two"):
        validate(r_and)


def test_ellipse_overrides_retransform_diff_and_qc_plot(tmp_path):
    sample = _synthetic_sample()
    recipe = _base_recipe()
    recipe["sample_overrides"] = {
        "s1": {
            "dead": {"center": [3.5, 3.5], "radii": [1.8, 1.2], "angle": 15.0, "reviewed": True},
        }
    }
    validate(recipe)
    eff = effective_recipe(recipe, "s1")
    assert eff["gates"][1]["angle"] == 15.0

    # Retransform BL1-A from asinh(150) to asinh(300) migrates both shared and override ellipses
    migrated, names = retransform(recipe, "BL1-A", {"kind": "asinh", "cofactor": 300})
    assert "dead" in names
    assert "live" not in names  # boolean has no geometry
    validate(migrated)
    assert migrated["gates"][1]["center"] != recipe["gates"][1]["center"]
    assert migrated["sample_overrides"]["s1"]["dead"]["center"] != recipe["sample_overrides"]["s1"]["dead"]["center"]

    # Diff detects ellipse geometry changes
    report = diff_recipes(recipe, migrated)
    assert report["has_changes"]
    assert any("ellipse:" in note for note in report["gates"]["changed"]["dead"])
    assert "ellipse:" in format_recipe_diff(report)

    # Headless QC rendering handles ellipse + boolean NOT
    prepared = prepare(sample, eff)
    masks = evaluate(prepared, eff)
    out_png = tmp_path / "qc.png"
    save_qc(prepared, eff, masks, out_png, "s1")
    assert out_png.exists() and out_png.stat().st_size > 1000


def test_editor_state_ellipse_conversions_geometry_patch_and_not_invalidation(tmp_path):
    sample = _synthetic_sample()
    recipe = _base_recipe()
    path = tmp_path / "recipe.json"
    save_recipe(path, recipe)
    state = EditorState(prepare(sample, recipe), recipe, path)

    # Editing ellipse geometry via geometry_patch invalidates dependent NOT gate in 1 undo step
    state.geometry_patch("dead", {"center": [3.8, 3.9], "radii": [1.4, 1.1], "angle": 10.0})
    assert state.gate("dead")["angle"] == 10.0
    assert state.gate("dead")["reviewed"] is True
    assert state.gate("live")["reviewed"] is False
    state.travel(redo=False)
    assert state.gate("dead")["angle"] == -30.0
    assert state.gate("live")["reviewed"] is True

    # Convert ellipse -> polygon (16 vertices) -> rectangle -> ellipse -> range -> ellipse
    state.change_gate_type("dead", "polygon")
    assert state.gate("dead")["kind"] == "polygon"
    assert len(state.gate("dead")["vertices"]) == 16
    assert "center" not in state.gate("dead")

    state.change_gate_type("dead", "rectangle")
    assert state.gate("dead")["kind"] == "rectangle"

    state.change_gate_type("dead", "ellipse")
    assert state.gate("dead")["kind"] == "ellipse"
    assert state.gate("dead")["angle"] == 0.0

    # Rename referenced gate updates NOT gate reference; deletion cascades to NOT gate
    state.rename_population("dead", "dead_cells")
    assert state.gate("live")["references"] == ["dead_cells"]
    assert set(state.deletion_set("dead_cells")) == {"dead_cells", "live"}

    # Draft ellipse lifecycle
    state.add_draft("gfp_ell", "live", ["BL1-A", "YL2-A"], kind="ellipse")
    assert state.draft("gfp_ell")["kind"] == "ellipse"
    state.complete_draft("gfp_ell", ellipse_from_bounds([1.0, 5.0, 1.0, 5.0]))
    assert state.gate("gfp_ell")["kind"] == "ellipse"
    assert state.gate("gfp_ell")["center"] == [3.0, 3.0]


def test_ellipse_math_helpers():
    cov = ellipse_covariance([4.0, 2.0], 0.0)
    assert np.allclose(cov, [[16.0, 0.0], [0.0, 4.0]])
    bounds = ellipse_bounds([10.0, 20.0], [4.0, 2.0], 90.0)
    assert np.allclose(bounds, [8.0, 12.0, 16.0, 24.0])
    pts = ellipse_boundary_points([0.0, 0.0], [5.0, 3.0], 0.0, n=32)
    assert pts.shape == (33, 2)
    assert np.allclose(pts[0], pts[-1])
    assert mark_unreviewed(_base_recipe(), "dead") == {"dead", "live"}


def test_gate_ellipse_selector_interactions():
    from agentflow.ellipse_selector import GateEllipseSelector

    fig = new_figure(6, 5)
    ax = fig.add_subplot(111)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    fig.canvas.draw()

    received = []
    sel = GateEllipseSelector(ax, received.append, interactive=True)

    def _ev(x, y, button=1):
        px, py = ax.transData.transform((x, y))
        return SimpleNamespace(inaxes=ax, xdata=x, ydata=y, x=float(px), y=float(py), button=button)

    # 1. Drag to create an ellipse from (20, 30) to (60, 50) -> center (40, 40), radii (20, 10), angle 0
    sel._on_press(_ev(20, 30))
    sel._on_move(_ev(60, 50))
    sel._on_release(_ev(60, 50))
    assert len(received) == 1
    assert np.allclose(received[-1]["center"], [40.0, 40.0])
    assert np.allclose(received[-1]["radii"], [20.0, 10.0])
    assert received[-1]["angle"] == 0.0

    # 2. Drag interior to move by (+10, +5)
    sel._on_press(_ev(40, 40))
    sel._on_move(_ev(50, 45))
    sel._on_release(_ev(50, 45))
    assert np.allclose(received[-1]["center"], [50.0, 45.0])

    # 3. Drag +rx handle at (70, 45) to (80, 45) -> rx becomes 30
    sel._on_press(_ev(70, 45))
    sel._on_move(_ev(80, 45))
    sel._on_release(_ev(80, 45))
    assert np.allclose(received[-1]["radii"], [30.0, 10.0])

    # 4. Drag rotation handle to point straight up -> angle ~ 90 deg
    rot = sel._rotation_point()
    sel._on_press(_ev(float(rot[0]), float(rot[1])))
    sel._on_move(_ev(50.0, 90.0))
    sel._on_release(_ev(50.0, 90.0))
    assert math.isclose(received[-1]["angle"], 90.0, abs_tol=1e-3)


def test_workbench_ellipse_and_not_gate_gui(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6 import QtCore
    from PySide6 import QtWidgets as W

    from agentflow.workbench import ScreenWindow

    app = W.QApplication.instance() or W.QApplication([])
    sample_path = tmp_path / "s1.fcs"
    sample = _synthetic_sample(300)
    sample.export(sample_path.name, source="raw", directory=str(tmp_path))

    recipe = _base_recipe()
    recipe_path = tmp_path / "recipe.json"
    save_recipe(recipe_path, recipe)
    records = [{"sample_id": "s1", "fcs_path": str(sample_path), "group": "ctrl", "color": "#922038"}]

    win = ScreenWindow(records, recipe, "cells", recipe_path)
    try:
        # Active ellipse gate renders with GateEllipseSelector and editable gate_type combo
        from agentflow.ellipse_selector import GateEllipseSelector

        assert isinstance(win.selector, GateEllipseSelector)
        assert win.gate_type.currentText() == "ellipse"
        assert win.gate_type.isEnabled()

        # Selecting NOT gate displays "NOT dead" in help text
        win.show_gate("live")
        assert "NOT dead" in win.help.text()

        # Quick-draw ellipse commits a new ellipse gate
        win.start_quick_draw("ellipse", parent_name="live")
        win.qd_name.setText("sub_ell")
        win._qd_commit_ellipse({"center": [2.0, 2.0], "radii": [0.8, 0.5], "angle": 0.0})
        assert win.state.gate("sub_ell")["kind"] == "ellipse"

        # new_not_gate opens pre-filled NOT dialog and creates inverted sibling on accept
        win.show_gate("sub_ell")

        errors = []

        def _accept_not_dialog():
            dlg = app.activeModalWidget()
            try:
                assert isinstance(dlg, W.QDialog)
                op_box = dlg.findChild(W.QComboBox, "boolean_operation")
                right_box = dlg.findChild(W.QComboBox, "right_population")
                assert op_box.currentText() == "not"
                assert not right_box.isVisible()
                for btn in dlg.findChildren(W.QPushButton):
                    if btn.text() == "Add draft population":
                        btn.click()
                        return
                raise AssertionError("Submit button not found")
            except Exception as exc:
                errors.append(exc)
                if isinstance(dlg, W.QDialog):
                    dlg.reject()

        QtCore.QTimer.singleShot(50, _accept_not_dialog)
        win.new_not_gate()
        assert not errors, errors[0]
        created = win.state.gate("not_sub_ell")
        assert created is not None
        assert created["kind"] == "boolean"
        assert created["operation"] == "not"
        assert created["references"] == ["sub_ell"]
        assert created["parent"] == "live"
    finally:
        win.discarding = True
        win.close()
        app.processEvents()
