"""Synthetic recipe compatibility corpus, JSON Schema, and repo-guard tests."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import flowio
import numpy as np

from agentflow.engine import analyze_sample, load_recipe
from agentflow.recipes import save_recipe, validate
from agentflow.schema import recipe_json_schema


def _synthetic_sample(path: Path) -> Path:
    rng = np.random.default_rng(7)
    n = 400
    data = np.column_stack(
        [
            rng.normal(120_000, 15_000, n),
            rng.normal(118_000, 14_000, n),
            rng.normal(60_000, 10_000, n),
            np.concatenate([rng.normal(200, 80, n // 2), rng.normal(40_000, 5_000, n // 2)]),
            np.concatenate([rng.normal(300, 90, n // 2), rng.normal(35_000, 4_000, n // 2)]),
            rng.normal(15_000, 3_000, n),
        ]
    )
    channels = ["FSC-A", "FSC-H", "SSC-A", "BV1-A", "FL5-A", "FL11-A"]
    with path.open("wb") as handle:
        flowio.create_fcs(handle, data.ravel().tolist(), channels)
    return path


def _comprehensive_v2_recipe() -> dict:
    return {
        "version": 2,
        "compensation": {"mode": "none"},
        "transforms": {
            "FSC-A": {"kind": "linear"},
            "FSC-H": {"kind": "linear"},
            "SSC-A": {"kind": "linear"},
            "BV1-A": {
                "kind": "logicle",
                "parameters": {"param_t": 262144, "param_w": 0.5, "param_m": 4.5, "param_a": 0.0},
            },
            "FL5-A": {"kind": "asinh", "cofactor": 150.0},
            "FL11-A": {
                "kind": "logicle",
                "parameters": {"param_t": 262144, "param_w": 0.5, "param_m": 4.5, "param_a": 0.0},
            },
        },
        "gates": [
            {
                "name": "cells",
                "parent": "root",
                "kind": "polygon",
                "channels": ["FSC-A", "SSC-A"],
                "vertices": [[50_000, 10_000], [200_000, 10_000], [200_000, 120_000], [50_000, 120_000]],
                "reviewed": True,
            },
            {
                "name": "singlets",
                "parent": "cells",
                "kind": "rectangle",
                "channels": ["FSC-A", "FSC-H"],
                "bounds": [60_000, 190_000, 60_000, 190_000],
                "reviewed": True,
            },
            {
                "name": "live",
                "parent": "singlets",
                "kind": "range",
                "channels": ["BV1-A"],
                "bounds": [None, 0.5],
                "reviewed": True,
            },
            {
                "name": "gfp_neg",
                "parent": "live",
                "kind": "range",
                "channels": ["FL5-A"],
                "bounds": [None, 4.0],
                "split_group": "gfp_split",
                "reviewed": True,
            },
            {
                "name": "gfp_pos",
                "parent": "live",
                "kind": "range",
                "channels": ["FL5-A"],
                "bounds": [4.0, None],
                "split_group": "gfp_split",
                "reviewed": True,
            },
            {
                "name": "cy5_high",
                "parent": "live",
                "kind": "range",
                "channels": ["FL11-A"],
                "bounds": [0.3, None],
                "reviewed": False,
            },
            {
                "name": "double_pos",
                "parent": "live",
                "kind": "boolean",
                "channels": ["FL5-A", "FL11-A"],
                "operation": "and",
                "references": ["gfp_pos", "cy5_high"],
                "reviewed": True,
            },
            {
                "name": "gfp_cy5_ratio",
                "parent": "live",
                "kind": "ratio",
                "channels": ["FL5-A", "FL11-A"],
                "bounds": [0.2, 10.0],
                "denominator_min": 100.0,
                "reviewed": True,
            },
        ],
        "sample_overrides": {
            f"S{i:02d}": {
                "gfp_neg": {"bounds": [None, 3.5 + i * 0.05], "reviewed": True},
                "gfp_pos": {"bounds": [3.5 + i * 0.05, None], "reviewed": True},
            }
            for i in range(1, 11)
        },
    }


def test_v1_and_v2_recipe_roundtrip_and_execution(tmp_path):
    fcs = _synthetic_sample(tmp_path / "sample.fcs")
    recipe = _comprehensive_v2_recipe()
    validate(recipe)

    for ext in (".yaml", ".json"):
        path = tmp_path / f"gates{ext}"
        save_recipe(path, recipe)
        loaded = load_recipe(path)
        assert [g["name"] for g in loaded["gates"]] == [g["name"] for g in recipe["gates"]]

    # Verify v1 compatibility (no sample_overrides / split_group)
    v1 = copy.deepcopy(recipe)
    v1["version"] = 1
    v1.pop("sample_overrides")
    v1["gates"] = [g for g in v1["gates"] if not g.get("split_group") and g["kind"] != "boolean"]
    validate(v1)

    # Verify snapshot_version=1 reproducibility wrapper unwrapping
    snap_path = tmp_path / "repro.yaml"
    save_recipe(snap_path, recipe)
    wrapped = {"snapshot_version": 1, "recipe": recipe}
    snap_path.write_text(json.dumps(wrapped))
    assert load_recipe(snap_path)["version"] == 2

    # Execute full comprehensive v2 recipe on synthetic FCS
    summary = analyze_sample(fcs, recipe)
    counts = dict(zip(summary["gate"], summary["count"], strict=True))
    assert counts["gfp_neg"] + counts["gfp_pos"] == counts["live"]
    assert counts["double_pos"] <= min(counts["gfp_pos"], counts["cy5_high"])


def test_recipe_json_schema_and_cli_command():
    schema = recipe_json_schema()
    assert schema["$schema"].startswith("https://json-schema.org/draft/2020-12")
    assert set(schema["required"]) == {"version", "compensation", "transforms", "gates"}
    gate_kinds = {variant["properties"]["kind"]["const"] for variant in schema["properties"]["gates"]["items"]["oneOf"]}
    assert gate_kinds == {"polygon", "ellipse", "rectangle", "range", "quadrant", "ratio", "boolean"}
    range_variant = next(
        v for v in schema["properties"]["gates"]["items"]["oneOf"] if v["properties"]["kind"]["const"] == "range"
    )
    assert "split_group" in range_variant["properties"]

    proc = subprocess.run(
        [sys.executable, "-m", "agentflow.cli", "schema"],
        capture_output=True,
        text=True,
        check=True,
    )
    parsed = json.loads(proc.stdout)
    assert parsed == schema


def test_file_size_guard_passes_repo_and_flags_oversized_file(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import check_file_sizes

    checked, violations = check_file_sizes.check_file_sizes(Path(__file__).resolve().parents[1])
    assert checked >= 30
    assert violations == []

    fake_src = tmp_path / "src" / "agentflow" / "too_big.py"
    fake_src.parent.mkdir(parents=True)
    fake_src.write_text("x = 1\n" * 505)
    _, caught = check_file_sizes.check_file_sizes(tmp_path, src_limit=500)
    assert len(caught) == 1
    assert "too_big.py" in caught[0]
