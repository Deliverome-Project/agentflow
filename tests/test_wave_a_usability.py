"""Tests for Wave A scientist usability upgrades: gMFI, control anchoring, Ctrl+K jump, and fast batch."""

import json
import os
import subprocess
import sys

import flowio
import numpy as np
import pandas as pd
import pytest

from agentflow.batch import run_batch
from agentflow.demo import make_demo
from agentflow.engine import analyze_sample, evaluate, geometric_mean, load_recipe, prepare
from agentflow.sample_summary import signal_summary
from agentflow.samples import SampleSession, read_samples
from agentflow.workflow import control_threshold, scaffold


def _write_fcs(path, data, channels):
    with path.open("wb") as handle:
        flowio.create_fcs(handle, np.asarray(data, dtype=float).ravel().tolist(), channels)


def test_geometric_mean_in_summarize_and_sample_summary(tmp_path):
    assert geometric_mean([10.0, 1000.0, -5.0, 0.0]) == pytest.approx(100.0)
    assert geometric_mean([-5.0, 0.0, np.nan]) is None

    demo = make_demo(tmp_path / "demo")
    recipe = load_recipe(demo / "workflow/recipe.json")
    records = read_samples(demo / "workflow/samples.csv")
    summary = analyze_sample(records[0]["fcs_path"], recipe)
    gfp_channel = recipe["channel_roles"]["gfp"]["detector"]
    assert f"gmean_signal:{gfp_channel}" in summary.columns
    live_row = summary[summary["gate"] == "live"].iloc[0]
    prepared = prepare(records[0]["fcs_path"], recipe)
    masks = evaluate(prepared, recipe)
    expected = geometric_mean(prepared.values.loc[masks["live"], gfp_channel].to_numpy())
    assert live_row[f"gmean_signal:{gfp_channel}"] == pytest.approx(expected)

    session = SampleSession(records)
    table = signal_summary(records, session, recipe, "live", gfp_channel, statistic="gmean")
    assert list(table["statistic"]) == ["gmean"] * len(records)
    assert table.iloc[0]["value"] == pytest.approx(expected)


def test_init_unstained_control_anchor_and_cli(tmp_path):
    rng = np.random.default_rng(11)
    channels = ["FSC-A", "FSC-H", "SSC-A", "FL5-A", "FL11-A"]
    n = 300
    fsc = rng.normal(120_000, 10_000, n)
    unstained = np.column_stack(
        [fsc, fsc * 0.98, rng.normal(50_000, 5_000, n), rng.normal(200, 40, n), rng.normal(150, 30, n)]
    )
    stained = np.column_stack(
        [fsc, fsc * 0.98, rng.normal(50_000, 5_000, n), rng.normal(50_000, 5_000, n), rng.normal(40_000, 4_000, n)]
    )
    u_path = tmp_path / "unstained.fcs"
    s_path = tmp_path / "stained.fcs"
    _write_fcs(u_path, unstained, channels)
    _write_fcs(s_path, stained, channels)

    out = tmp_path / "anchored_workflow"
    recipe = scaffold(
        s_path,
        out,
        compensation="none",
        markers={"SPY": "FL5-A", "ALFA": "FL11-A"},
        unstained_sample=u_path,
        anchor_percentile=99.0,
    )
    spy_gate = next(g for g in recipe["gates"] if g["name"] == "SPY")
    assert spy_gate["reviewed"] is False
    assert "unstained.fcs" in spy_gate["note"] and "p99" in spy_gate["note"]
    # Verify anchored threshold matches control_threshold on unstained singlets
    prepared = prepare(u_path, recipe)
    masks = evaluate(prepared, recipe)
    expected_cut = control_threshold(prepared, masks, "singlets", "FL5-A", 99.0)
    assert spy_gate["bounds"][0] == pytest.approx(expected_cut)
    # Almost all stained events should be SPY+
    stained_masks = evaluate(prepare(s_path, recipe), recipe)
    assert stained_masks["SPY"].sum() > 0.95 * stained_masks["singlets"].sum()


def test_fast_batch_no_plots_and_no_events(tmp_path):
    demo = make_demo(tmp_path / "demo")
    out = tmp_path / "fast-run"
    result = run_batch(
        demo / "workflow/samples.csv",
        demo / "workflow/recipe.json",
        out,
        workers=1,
        include_plots=False,
        include_events=False,
    )
    assert not result.empty
    assert (out / "summary.csv").is_file()
    assert (out / "quality.csv").is_file()
    assert (out / "report.html").is_file()
    assert not (out / "events.parquet").exists()
    assert not list(out.glob("gates-*.png"))
    prov = json.loads((out / "run.json").read_text())
    assert prov["plots_generated"] is False
    assert prov["events_exported"] is False
    summary = pd.read_csv(out / "summary.csv")
    assert any(c.startswith("gmean_signal:") for c in summary.columns)

    # CLI flags smoke test
    cli_out = tmp_path / "fast-cli"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "agentflow.cli",
            "run",
            str(demo / "workflow/samples.csv"),
            "--recipe",
            str(demo / "workflow/recipe.json"),
            "--out",
            str(cli_out),
            "--workers",
            "1",
            "--no-plots",
            "--no-events",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert (cli_out / "summary.csv").is_file()
    assert not (cli_out / "events.parquet").exists()


def test_workbench_gmfi_sample_jump_and_anchor_control(window, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6 import QtWidgets as W

    from agentflow.workbench_quick_dialogs import AnchorControlDialog, SampleJumpDialog

    # 1. Sample MFI supports gMFI (geometric mean) and Plate map supports gMFI
    window.gallery_mode.setCurrentText("Sample MFI")
    window.summary_statistic.setCurrentText("gMFI (geometric mean)")
    table = window.sample_summary_table()
    assert list(table["statistic"]) == ["gmean"] * len(window.records)
    window.update_gallery()
    assert window.plate_metric.findText("gMFI (first detector)") >= 0

    # 2. SampleJumpDialog filters across metadata and jumps cleanly
    jump = SampleJumpDialog(window)
    target_id = window.records[-1]["sample_id"]
    jump.search.setText(target_id)
    assert jump.list_widget.count() == 1
    jump._accept_current()
    assert jump.selected_index == len(window.records) - 1
    window.sample_choice.setCurrentIndex(jump.selected_index)
    assert window.record["sample_id"] == target_id

    # 3. AnchorControlDialog computes quantile preview and updates range gate note
    window.gates.setCurrentRow(window.names.index("gfp"))
    anchor = AnchorControlDialog(window, "live", window.state.gate("gfp")["channels"][0])
    assert anchor.apply_btn.isEnabled()
    anchor._commit()
    assert anchor.result_threshold is not None
    monkeypatch.setattr(AnchorControlDialog, "exec", lambda self: (self._commit(), W.QDialog.Accepted)[1])
    window.anchor_threshold_dialog()
    updated = window.state.gate("gfp")
    assert "Anchored to" in updated.get("note", "")
    assert updated["bounds"][0] == pytest.approx(anchor.result_threshold)
