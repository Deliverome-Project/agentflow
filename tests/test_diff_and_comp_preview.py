"""Tests for `agentflow diff` and live unstained overlay preview in CompensationWizard."""

import copy
import json
import os
import subprocess
import sys

import flowio
import numpy as np
import pytest

from agentflow.demo import make_demo
from agentflow.engine import load_recipe
from agentflow.recipe_diff import diff_recipes, format_recipe_diff
from agentflow.recipes import save_recipe


def test_recipe_diff_changes_count_deltas_and_cli(tmp_path):
    demo = make_demo(tmp_path / "demo")
    old_path = demo / "workflow/recipe.json"
    old_recipe = load_recipe(old_path)
    assert diff_recipes(old_recipe, old_recipe)["has_changes"] is False
    assert format_recipe_diff(diff_recipes(old_recipe, old_recipe)) == "No analytical or review differences."

    new_recipe = copy.deepcopy(old_recipe)
    # 1. Flip reviewed + tighten live threshold sharply into the live population
    for g in new_recipe["gates"]:
        if g["name"] == "live":
            g["reviewed"] = True
            lo, hi = g["bounds"]
            g["bounds"] = [lo, lo + 0.35 * (hi - lo)]
    # 2. Add a new range gate
    gfp_ch = new_recipe["channel_roles"]["gfp"]["detector"]
    new_recipe["gates"].append(
        {
            "name": "gfp_bright",
            "parent": "live",
            "kind": "range",
            "channels": [gfp_ch],
            "bounds": [0.7, None],
            "reviewed": False,
        }
    )
    # 3. Add a sample override
    new_recipe["sample_overrides"] = {"S1": {"live": {"reviewed": True}}}
    new_path = tmp_path / "gates_new.yaml"
    save_recipe(new_path, new_recipe)

    sample_fcs = demo / "sample-1.fcs"
    report = diff_recipes(old_recipe, new_recipe, sample_path=sample_fcs)
    assert report["has_changes"] is True
    assert report["gates"]["added"] == ["gfp_bright"]
    assert "live" in report["gates"]["changed"]
    assert any("reviewed: False → True" in note for note in report["gates"]["changed"]["live"])
    assert report["sample_overrides"]["added"] == ["S1"]
    assert report["sample_deltas"]["live"]["delta_count"] != 0

    rendered = format_recipe_diff(report)
    assert "Added gates: gfp_bright" in rendered
    assert "Sample count deltas:" in rendered

    # CLI JSON + text check
    proc_json = subprocess.run(
        [sys.executable, "-m", "agentflow.cli", "diff", str(old_path), str(new_path), "--sample", str(sample_fcs), "--json"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(proc_json.stdout)["gates"]["added"] == ["gfp_bright"]

    proc_text = subprocess.run(
        [sys.executable, "-m", "agentflow.cli", "diff", str(old_path), str(new_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "Gate 'live':" in proc_text.stdout


def test_compensation_wizard_live_unstained_overlay_preview(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6 import QtWidgets as W

    from agentflow.compensation_wizard import CompensationWizard

    app = W.QApplication.instance() or W.QApplication([])
    rng = np.random.default_rng(19)
    channels = ["FSC-A", "SSC-A", "FL5-A", "FL11-A"]
    n = 300
    unstained = np.column_stack(
        [rng.normal(100_000, 10_000, n), rng.normal(50_000, 5_000, n), rng.normal(200, 40, n), rng.normal(150, 30, n)]
    )
    stained = np.column_stack(
        [rng.normal(100_000, 10_000, n), rng.normal(50_000, 5_000, n), np.concatenate([rng.normal(200, 40, 100), rng.normal(35_000, 4_000, 200)]), rng.normal(3_000, 400, n)]
    )
    u_path = tmp_path / "unstained.fcs"
    s_path = tmp_path / "fl5.fcs"
    for p, arr in [(u_path, unstained), (s_path, stained)]:
        with p.open("wb") as handle:
            flowio.create_fcs(handle, arr.ravel().tolist(), channels)

    wizard = CompensationWizard(None, ["FL5-A", "FL11-A"])
    try:
        wizard.set_config(
            {
                "detectors": ["FL5-A"],
                "unstained_fcs": str(u_path),
                "estimator": "slope",
                "min_events": 30,
                "controls": [{"detector": "FL5-A", "fcs_path": str(s_path)}],
            }
        )
        wizard.preview()
        app.processEvents()
        assert wizard.ax is not None
        labels = [p.get_label() for p in wizard.ax.patches]
        assert "Unstained (peak-scaled)" in labels
        assert "Single-stain" in labels
        assert "Unstained: 300" in wizard.status.text()
        assert "Positive (> p99.5):" in wizard.status.text()
    finally:
        wizard.close()
        app.processEvents()
