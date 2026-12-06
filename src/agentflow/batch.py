"""Batch execution with atomic output publication and provenance."""

import hashlib
import io
import json
import platform
import shutil
import tempfile
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from . import flowkit
from .acquisition import instrument_provenance
from .engine import build_strategy, digest, evaluate, load_recipe, prepare, save_recipe, summarize, validate
from .event_export import EventWriter
from .provenance import save_snapshot, software_identity
from .qc_jobs import QcJobs
from .quality import sample_quality
from .reporting import write_report
from .samples import read_samples, sample_recipe
from .vendor_info import vendor_identity


class AnalysisCancelled(ValueError):
    """A cooperative stop; no partial output is published."""


def run_batch(
    samples,
    recipe_path,
    output,
    *,
    workers=1,
    progress=None,
    cancelled=None,
    include_plots=True,
    include_events=True,
):
    def check_cancelled():
        if cancelled is not None and cancelled():
            raise AnalysisCancelled("Analysis cancelled; no results published")

    check_cancelled()
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 8:
        raise ValueError("QC workers must be an integer from 1 to 8")
    implementation = software_identity()
    recipe_bytes = Path(recipe_path).read_bytes()
    recipe = load_recipe(recipe_path)
    validate(recipe)
    from .recipes import require_complete
    require_complete(recipe)
    manifest_bytes = Path(samples).read_bytes()
    manifest = pd.read_csv(io.BytesIO(manifest_bytes), dtype=str, keep_default_na=False)
    if not {"sample_id", "fcs_path"} <= set(manifest):
        raise ValueError("Sample CSV requires sample_id and fcs_path columns")
    if (
        manifest.empty
        or manifest.sample_id.duplicated().any()
        or (manifest.sample_id.str.strip() == "").any()
    ):
        raise ValueError("Sample IDs must be nonempty and unique; provide at least one sample")
    records = read_samples(samples)
    if progress is not None:
        progress(0, len(records))
    compensation_inputs = {
        r["compensation_path"]: digest(r["compensation_path"]) for r in records if r.get("compensation_path")
    }
    out = Path(output).resolve()
    if out.exists():
        raise ValueError("Output already exists; choose a new run directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".agentflow-", dir=out.parent))
    rows, provenance = [], []
    event_writer = None
    try:
        if include_events:
            event_writer = EventWriter(staging / "events.parquet", records, recipe)
        qc_ctx = QcJobs(min(workers, len(records))) if include_plots else None
        try:
            if qc_ctx is not None:
                qc_ctx.__enter__()
            for index, record in enumerate(records):
                check_cancelled()
                path = Path(record["fcs_path"])
                if not path.is_absolute():
                    path = Path(samples).resolve().parent / path
                before = digest(path)
                if record.get("input_sha256") and record["input_sha256"] != before:
                    raise ValueError(f"{path}: content differs from sample-sheet fingerprint")
                effective = sample_recipe(recipe, record)
                effective.setdefault("display", {})["color"] = record["color"]
                prepared = prepare(path, effective)
                masks = evaluate(prepared, effective)
                if digest(path) != before:
                    raise ValueError(f"{path}: input changed during analysis")
                if event_writer is not None:
                    event_writer.write(prepared, masks, record, before)
                stats = summarize(prepared, effective, masks)
                stats.insert(0, "sample_id", record["sample_id"])
                for key, value in record.items():
                    if key not in ("sample_id", "fcs_path"):
                        stats[f"metadata:{key}"] = value
                rows.append(stats)
                matrix = prepared.matrix
                provenance.append(
                    {
                        "sample_id": record["sample_id"],
                        "gatingml": f"gates-{index + 1:04d}.gatingml.xml",
                        "sha256": before,
                        "signal_space": "raw" if matrix is None else "compensated",
                        "compensation": None
                        if matrix is None
                        else {"detectors": matrix.detectors, "values": matrix.matrix.tolist()},
                        "metadata": record,
                        "instrument": instrument_provenance(prepared.sample),
                        "gate_overrides": recipe.get("sample_overrides", {}).get(record["sample_id"], {}),
                        "quality": sample_quality(prepared),
                    }
                )
                with (staging / f"gates-{index + 1:04d}.gatingml.xml").open("wb") as handle:
                    flowkit.export_gatingml(build_strategy(effective, prepared.matrix), handle)
                if qc_ctx is not None:
                    qc_ctx.submit(prepared, effective, masks, staging, index, record["sample_id"])
                if progress is not None:
                    progress(index + 1, len(records))
                check_cancelled()
        finally:
            if qc_ctx is not None:
                qc_ctx.__exit__(None, None, None)
        check_cancelled()
        if event_writer is not None:
            event_writer.close()
            event_writer = None
        if Path(recipe_path).read_bytes() != recipe_bytes or Path(samples).read_bytes() != manifest_bytes:
            raise ValueError("Recipe or sample sheet changed during analysis")
        if any(digest(p) != checksum for p, checksum in compensation_inputs.items()):
            raise ValueError("Assigned compensation matrix changed during analysis")
        save_recipe(staging / "recipe.json", recipe)
        (staging / "samples.csv").write_bytes(manifest_bytes)
        pd.concat(rows, ignore_index=True).to_csv(staging / "summary.csv", index=False)
        (staging / "run.json").write_text(
            json.dumps(
                {
                    "inputs": provenance,
                    "compensation_inputs_sha256": compensation_inputs,
                    "recipe_sha256": hashlib.sha256(recipe_bytes).hexdigest(),
                    "samples_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
                    "python": platform.python_version(),
                    "experiment": recipe.get("experiment", {}),
                    "pending_gates": recipe.get("pending_gates", []),
                    "flowkit": vendor_identity(),
                    "agentflow": implementation,
                    "versions": {
                        p: version(p)
                        for p in [
                            "agentflow-cytometry",
                            "flowio",
                            "flowutils",
                            "numpy",
                            "pandas",
                            "matplotlib",
                        ]
                    },
                    "signal_space": (
                        "per-sample; see inputs"
                        if compensation_inputs
                        else "raw"
                        if recipe["compensation"]["mode"] == "none"
                        else "compensated"
                    ),
                    "summary": "Median, mean, and gMFI signal before display transformations; counts use all events",
                    "plots_generated": include_plots,
                    "events_exported": include_events,
                },
                indent=2,
                allow_nan=False,
            )
            + "\n"
        )
        save_snapshot(
            staging / "reproducibility.yaml",
            recipe,
            agentflow=implementation,
            run=json.loads((staging / "run.json").read_text()),
        )
        pd.DataFrame(
            [
                {
                    "sample_id": p["sample_id"],
                    "group": p["metadata"]["group"],
                    "identity_compensation": p["quality"]["identity_compensation"],
                    "uncompensated": p["quality"]["uncompensated"],
                    "time_nonmonotonic": p["quality"]["time_nonmonotonic"],
                    "upper_range_events": json.dumps(p["quality"]["upper_range_events"]),
                }
                for p in provenance
            ]
        ).to_csv(staging / "quality.csv", index=False)
        write_report(staging, recipe, pd.concat(rows, ignore_index=True), provenance)
        if software_identity() != implementation:
            raise ValueError("Agentflow implementation changed during analysis")
        if out.exists():
            raise ValueError("Output appeared during analysis; choose a new run directory")
        check_cancelled()
        staging.rename(out)
    finally:
        if event_writer is not None:
            event_writer.close()
        if staging.exists():
            shutil.rmtree(staging)
    print(json.dumps({"status": "complete", "samples": len(manifest), "output": str(out)}))
    return pd.concat(rows, ignore_index=True)
