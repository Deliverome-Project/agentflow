"""Tests for Wave B usability upgrades: separate-unstained/slope comp, offset histograms, export, sheet builder."""

import json
import os
import subprocess
import sys
from types import SimpleNamespace

import flowio
import numpy as np
import pandas as pd
import pytest

from agentflow.compensation import estimate_controls, load_matrix_from_recipe
from agentflow.projects import create_project
from agentflow.recipes import save_recipe
from agentflow.sheet_builder import build_sample_sheet, normalize_well, parse_plate_well


def _write_fcs(path, data, channels):
    with path.open("wb") as handle:
        flowio.create_fcs(handle, np.asarray(data, dtype=float).ravel().tolist(), channels)


def test_separate_unstained_median_and_size_matched_slope_compensation(tmp_path):
    rng = np.random.default_rng(42)
    channels = ["FSC-A", "SSC-A", "FL5-A", "FL11-A"]
    n = 800
    # True spillover: FL5 -> FL11 is 0.15; FL11 -> FL5 is 0.08
    true_spill = np.array([[1.0, 0.15], [0.08, 1.0]])

    def make_cells(fl5_true, fl11_true):
        fsc = rng.lognormal(mean=11.5, sigma=0.35, size=n)
        ssc = rng.lognormal(mean=10.8, sigma=0.35, size=n)
        # Size-correlated autofluorescence in both fluorescence channels
        auto_fl5 = 0.002 * fsc + rng.normal(200, 30, n)
        auto_fl11 = 0.003 * fsc + rng.normal(150, 25, n)
        true_sig = np.column_stack([fl5_true, fl11_true])
        measured = true_sig @ true_spill + np.column_stack([auto_fl5, auto_fl11])
        return np.column_stack([fsc, ssc, measured])

    unstained_path = tmp_path / "unstained.fcs"
    fl5_path = tmp_path / "fl5_single.fcs"
    fl11_path = tmp_path / "fl11_single.fcs"
    _write_fcs(unstained_path, make_cells(np.zeros(n), np.zeros(n)), channels)
    fl5_bright = np.concatenate([np.zeros(n // 2), rng.uniform(5_000, 40_000, n // 2)])
    fl11_bright = np.concatenate([np.zeros(n // 2), rng.uniform(5_000, 40_000, n // 2)])
    _write_fcs(fl5_path, make_cells(fl5_bright, np.zeros(n)), channels)
    _write_fcs(fl11_path, make_cells(np.zeros(n), fl11_bright), channels)

    for estimator in ("median", "slope"):
        cfg_path = tmp_path / f"controls_{estimator}.json"
        cfg_path.write_text(
            json.dumps(
                {
                    "detectors": ["FL5-A", "FL11-A"],
                    "unstained_fcs": "unstained.fcs",
                    "estimator": estimator,
                    "min_events": 40,
                    "controls": [
                        {"detector": "FL5-A", "fcs_path": "fl5_single.fcs"},
                        {"detector": "FL11-A", "fcs_path": "fl11_single.fcs"},
                    ],
                }
            )
        )
        spec = estimate_controls(cfg_path)
        est = np.asarray(spec["values"])
        assert spec["estimation"]["estimator"] == estimator
        assert spec["estimation"]["unstained_fcs"] == "unstained.fcs"
        np.testing.assert_allclose(np.diag(est), [1.0, 1.0])
        np.testing.assert_allclose(est[0, 1], 0.15, atol=0.03)
        np.testing.assert_allclose(est[1, 0], 0.08, atol=0.03)

    # Save recipe with this matrix and reload via load_matrix_from_recipe
    recipe_path = tmp_path / "prior_gates.yaml"
    save_recipe(
        recipe_path,
        {
            "version": 1,
            "compensation": spec,
            "transforms": {"FL5-A": {"kind": "linear"}, "FL11-A": {"kind": "linear"}},
            "gates": [],
        },
    )
    loaded = load_matrix_from_recipe(recipe_path)
    assert loaded["mode"] == "matrix"
    assert loaded["detectors"] == ["FL5-A", "FL11-A"]


def test_plate_well_parser_sheet_builder_and_project_import(tmp_path):
    assert normalize_well("a1") == "A01"
    assert normalize_well("P24") == "P24"
    assert normalize_well("Z99") == ""
    assert parse_plate_well(tmp_path / "01-Well-B3.fcs", root=tmp_path) == ("Plate01", "B03")
    assert parse_plate_well(tmp_path / "Plate2" / "sample_C12.fcs", root=tmp_path) == ("Plate2", "C12")

    fcs_root = tmp_path / "raw_fcs"
    (fcs_root / "Plate1").mkdir(parents=True)
    channels = ["FSC-A", "FSC-H", "SSC-A", "FL5-A"]
    rng = np.random.default_rng(3)
    data = np.column_stack(
        [rng.normal(100_000, 10_000, 120), rng.normal(98_000, 9_000, 120), rng.normal(50_000, 5_000, 120), rng.normal(500, 100, 120)]
    )
    for name in ("Well_B2.fcs", "Well_A1.fcs", "Well_A10.fcs"):
        _write_fcs(fcs_root / "Plate1" / name, data, channels)

    plate_map = tmp_path / "map.csv"
    plate_map.write_text("well,condition,group\nA1,WT,Control\nA10,Drug1,Treated\nB2,Drug2,Treated\n")
    out_csv = tmp_path / "samples.csv"
    df = build_sample_sheet(fcs_root, out_csv, plate_map=plate_map)
    assert list(df["well"]) == ["A01", "A10", "B02"]
    assert list(df["plate"]) == ["Plate1", "Plate1", "Plate1"]
    assert list(df["condition"]) == ["WT", "Drug1", "Drug2"]
    assert list(df["group"]) == ["Control", "Treated", "Treated"]

    # CLI subcommand smoke test
    cli_csv = tmp_path / "cli_samples.csv"
    proc = subprocess.run(
        [sys.executable, "-m", "agentflow.cli", "sheet", str(fcs_root), "--out", str(cli_csv), "--plate-map", str(plate_map)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(proc.stdout)["samples"] == 3

    # create_project infers plate/well when present
    proj = create_project(
        [fcs_root / "Plate1" / "Well_A1.fcs", fcs_root / "Plate1" / "Well_B2.fcs"],
        tmp_path / "imported_proj",
        compensation="none",
    )
    proj_sheet = pd.read_csv(proj / "samples.csv")
    assert set(proj_sheet["well"]) == {"A01", "B02"}


def test_workbench_offset_histograms_plot_export_and_recipe_matrix(window, tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")

    # 1. Offset histograms render cleanly, support pinned reference, and click-select samples
    window.toggle_pin_current()
    window.gallery_mode.setCurrentText("Offset histograms")
    window.update_gallery()
    assert len(window.gallery_axes) == 1
    ax, (kind, payload) = next(iter(window.gallery_axes.items()))
    assert kind == "offset_bars"
    sample_ids, step = payload
    assert len(sample_ids) == len(window.records)
    # Click on the bottom row (last sample)
    window.select_gallery(SimpleNamespace(inaxes=ax, ydata=0.25, xdata=0.5))
    assert window.record["sample_id"] == sample_ids[-1]

    # 2. 1-click export plot writes PNG and SVG cleanly
    png_out = tmp_path / "active.png"
    svg_out = tmp_path / "overview.svg"
    assert window.export_plot_dialog(window.figure, path=str(png_out))
    assert window.export_plot_dialog(window.gallery_figure, path=str(svg_out))
    assert png_out.stat().st_size > 1000
    assert svg_out.stat().st_size > 500

    # 3. Import compensation matrix directly from a prior recipe
    prior = tmp_path / "prior.yaml"
    detectors = [window.state.prepared.sample.pnn_labels[i] for i in window.state.prepared.sample.fluoro_indices[:2]]
    save_recipe(
        prior,
        {
            "version": 1,
            "compensation": {"mode": "matrix", "detectors": detectors, "values": [[1.0, 0.05], [0.02, 1.0]]},
            "transforms": {d: {"kind": "linear"} for d in detectors},
            "gates": [],
        },
    )
    window.import_matrix_from_recipe(str(prior))
    assert window.state.recipe["compensation"]["mode"] == "matrix"
    assert window.state.recipe["compensation"]["detectors"] == detectors
