"""Labelled spillover matrices and explicit single-stain control estimation.

Estimates spillover from user-selected positive and negative population medians.
Matrix orientation: measured = true @ spillover. No intensity transforms here.
"""

import csv
import json
from pathlib import Path

import numpy as np

from ._vendor import flowkit as fk
from .acquisition import acquisition_settings, check_acquisition, upper_limits
from .compensation_estimators import estimate_separate_control_row, load_matrix_from_recipe

__all__ = [
    "control_diagnostics",
    "estimate_controls",
    "load_matrix",
    "load_matrix_from_recipe",
    "matrix_diagnostic",
    "resolve_compensation",
    "save_matrix",
    "validate_compensation",
]


def validate_compensation(spec):
    if spec["mode"] not in ("none", "fcs", "matrix"):
        raise ValueError("Compensation mode must be none, fcs, or matrix")
    if spec["mode"] != "matrix":
        return
    detectors = spec["detectors"]
    matrix = np.asarray(spec["values"], dtype=float)
    if (
        not detectors
        or any(not isinstance(d, str) or not d for d in detectors)
        or len(set(detectors)) != len(detectors)
        or matrix.shape != (len(detectors), len(detectors))
        or not np.isfinite(matrix).all()
    ):
        raise ValueError("Matrix must be finite, square, and match unique detector names")
    if np.linalg.matrix_rank(matrix) != len(detectors):
        raise ValueError("Compensation matrix is singular")
    if np.linalg.cond(matrix) > 1e8:
        raise ValueError("Compensation matrix is ill-conditioned")
    if not np.allclose(np.diag(matrix), 1, atol=1e-8):
        raise ValueError("Spillover diagonal must be 1; supply fractions, not percentages or an inverse")
    if "fluorochromes" in spec and (
        len(spec["fluorochromes"]) != len(detectors)
        or any(not isinstance(x, str) or not x for x in spec["fluorochromes"])
    ):
        raise ValueError("Provide one nonempty fluorochrome label per detector")


def resolve_compensation(sample, spec):
    validate_compensation(spec)
    sample.apply_compensation(None)
    if spec["mode"] == "none":
        return None
    if spec["mode"] == "fcs":
        metadata = {k.lower(): v for k, v in sample.get_metadata().items()}
        spill = metadata.get("spillover") or metadata.get("spill")
        if not spill:
            raise ValueError("FCS has no spillover matrix; choose compensation explicitly")
        # Parse labels and values before applying, so singular matrices get a clear error.
        from flowutils.compensate import get_spill

        values, detectors = get_spill(spill)
        spec = {"mode": "matrix", "detectors": detectors, "values": values.tolist()}
        validate_compensation(spec)
    matrix = fk.Matrix(
        np.asarray(spec["values"], dtype=float),
        spec["detectors"],
        fluorochromes=spec.get("fluorochromes", spec["detectors"]),
    )
    if spec.get("acquisition"):
        check_acquisition(spec["acquisition"], acquisition_settings(sample, spec["detectors"]))
    sample.apply_compensation(matrix)
    return matrix


def load_matrix(path):
    """Read matrix JSON or labelled square CSV/TSV (first column = source detector)."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        spec = json.loads(path.read_text())
    else:
        with path.open(newline="") as handle:
            rows = list(csv.reader(handle, delimiter="\t" if path.suffix.lower() == ".tsv" else ","))
        if len(rows) < 2 or len(rows[0]) < 2:
            raise ValueError("Matrix table requires column and row detector labels")
        columns = [v.strip() for v in rows[0][1:]]
        row_labels = [row[0].strip() for row in rows[1:] if row]
        if row_labels != columns or len(rows) - 1 != len(columns):
            raise ValueError("Matrix row labels must equal column labels in the same order")
        spec = {
            "mode": "matrix",
            "detectors": columns,
            "values": [[float(v) for v in row[1:]] for row in rows[1:]],
        }
    if spec.get("mode") != "matrix":
        raise ValueError("Expected an explicit matrix object")
    validate_compensation(spec)
    return spec


def save_matrix(spec, path):
    validate_compensation(spec)
    path = Path(path)
    serialized = json.dumps(spec, indent=2, allow_nan=False) + "\n"
    with path.open("x") as handle:
        handle.write(serialized)


def estimate_controls(config_path):
    """Estimate rows from positive/negative populations in each single-stain FCS.

    The user supplies raw-signal thresholds, not automatically inferred gates.
    Both populations must be the same particle type/background. At least 50
    events in each are required by default. Optional cleanup uses an uncompensated
    recipe and a named gate. Results require inspection of the diagnostic report.
    """
    from .engine import evaluate, prepare
    from .recipes import digest, load_recipe

    path = Path(config_path).resolve()
    config_fingerprint = digest(path)
    config = json.loads(path.read_text())
    cleanup = None
    cleanup_fingerprint = None
    if config.get("cleanup_recipe"):
        cleanup_path = path.parent / config["cleanup_recipe"]
        cleanup_fingerprint = digest(cleanup_path)
        cleanup = load_recipe(cleanup_path)
        if cleanup["compensation"]["mode"] != "none":
            raise ValueError("Control cleanup recipe must be uncompensated")
    detectors = config["detectors"]
    if not detectors or len(set(detectors)) != len(detectors):
        raise ValueError("Control detectors must be nonempty and unique")
    controls = config["controls"]
    if len(controls) != len(detectors) or {c["detector"] for c in controls} != set(detectors):
        raise ValueError("Provide exactly one single-stain control per detector")
    minimum = config.get("min_events", 50)
    if not isinstance(minimum, int) or minimum < 2:
        raise ValueError("min_events must be an integer of at least 2")
    estimator = config.get("estimator", "median")
    if estimator not in ("median", "slope"):
        raise ValueError("Compensation estimator must be 'median' or 'slope'")
    positive_percentile = float(config.get("positive_percentile", 99.5))
    clamp_nonnegative = bool(config.get("clamp_nonnegative", False))
    shared_unstained = config.get("unstained_fcs")
    matrix = np.eye(len(detectors))
    evidence = []
    acquisition = None
    neg_cache = {}
    for control in controls:
        source = control["detector"]
        fcs = path.parent / control["fcs_path"]
        fingerprint = digest(fcs)
        sample = fk.Sample(str(fcs))
        missing = set(detectors) - set(sample.pnn_labels)
        if missing:
            raise ValueError(f"Control missing detectors: {sorted(missing)}")
        fluorescence = {sample.pnn_labels[i] for i in sample.fluoro_indices}
        if not set(detectors) <= fluorescence:
            raise ValueError("Compensation controls must name fluorescence detectors, not scatter or time")
        settings = acquisition_settings(sample, detectors)
        if acquisition is None:
            acquisition = settings
        else:
            check_acquisition(acquisition, settings)
        neg_rel = control.get("negative_fcs") or shared_unstained
        j = detectors.index(source)
        if neg_rel is not None:
            neg_path = (path.parent / neg_rel).resolve()
            if neg_path not in neg_cache:
                neg_cache[neg_path] = (digest(neg_path), fk.Sample(str(neg_path)))
            neg_sha, neg_sample = neg_cache[neg_path]
            row, row_evidence = estimate_separate_control_row(
                control=control,
                sample=sample,
                neg_sample=neg_sample,
                detectors=detectors,
                cleanup=cleanup,
                cleanup_gate=config.get("cleanup_gate"),
                minimum=minimum,
                estimator=estimator,
                positive_percentile=positive_percentile,
                clamp_nonnegative=clamp_nonnegative,
                neg_label=neg_rel,
                neg_sha256=neg_sha,
            )
            if digest(neg_path) != neg_sha:
                raise ValueError("Unstained control file changed during estimation")
            if digest(fcs) != fingerprint:
                raise ValueError("Control file changed during estimation")
            matrix[j] = row
            row_evidence["sha256"] = fingerprint
            evidence.append(row_evidence)
            continue
        if estimator == "slope":
            raise ValueError("Size-matched slope estimator requires unstained_fcs or per-control negative_fcs")
        indices = [sample.pnn_labels.index(d) for d in detectors]
        data = sample.get_events(source="raw")[:, indices]
        if not np.isfinite(data).all():
            raise ValueError("Controls contain nonfinite events")
        if config.get("cleanup_recipe"):
            recipe = cleanup
            if recipe["compensation"]["mode"] != "none":
                raise ValueError("Control cleanup recipe must be uncompensated")
            masks = evaluate(prepare(sample, recipe), recipe)
            data = data[masks[config["cleanup_gate"]]]
        low, high = control["negative_max"], control["positive_min"]
        if not np.isfinite([low, high]).all() or low >= high:
            raise ValueError("Control thresholds must be finite and negative_max < positive_min")
        neg, pos = data[:, j] <= low, data[:, j] >= high
        if min(int(neg.sum()), int(pos.sum())) < minimum:
            raise ValueError(f"{source}: too few positive or negative control events")
        med_neg, med_pos = np.median(data[neg], axis=0), np.median(data[pos], axis=0)
        delta = med_pos - med_neg
        if delta[j] <= 0:
            raise ValueError(f"{source}: positive signal must exceed negative signal")
        # Saturated bright controls cannot determine spillover reliably.
        saturated = np.any(data[neg | pos] >= upper_limits(sample)[indices], axis=0)
        if saturated.any():
            affected = [d for d, clipped in zip(detectors, saturated, strict=False) if clipped]
            raise ValueError(f"{source}: control populations include saturated events in {affected}")
        matrix[j] = delta / delta[j]
        if digest(fcs) != fingerprint:
            raise ValueError("Control file changed during estimation")
        evidence.append(
            {
                "detector": source,
                "fcs_path": control["fcs_path"],
                "sha256": fingerprint,
                "negative_max": low,
                "positive_min": high,
                "positive_count": int(pos.sum()),
                "negative_count": int(neg.sum()),
                "negative_medians": med_neg.tolist(),
                "positive_medians": med_pos.tolist(),
            }
        )
    if digest(path) != config_fingerprint:
        raise ValueError("Control configuration changed during estimation")
    if cleanup_fingerprint is not None and digest(cleanup_path) != cleanup_fingerprint:
        raise ValueError("Cleanup recipe changed during estimation")
    method_label = (
        "size-matched quantile-binned slope (separate unstained)"
        if estimator == "slope"
        else ("positive-minus-unstained medians" if any("negative_fcs_path" in e for e in evidence) else "positive-minus-negative medians")
    )
    spec = {
        "mode": "matrix",
        "detectors": detectors,
        "values": matrix.tolist(),
        "acquisition": acquisition,
        "estimation": {
            "method": method_label,
            "estimator": estimator,
            "unstained_fcs": shared_unstained,
            "controls": evidence,
            "config_sha256": config_fingerprint,
            "cleanup_recipe_sha256": cleanup_fingerprint,
            "cleanup_recipe": cleanup,
            "cleanup_gate": config.get("cleanup_gate") if cleanup is not None else None,
            "reviewed": False,
        },
    }
    validate_compensation(spec)
    return spec


def matrix_diagnostic(spec, path):
    """Plot labelled spillover coefficients for review."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(9, 6))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    values = np.asarray(spec["values"])
    view = ax.imshow(values, cmap="Blues")
    labels = spec["detectors"]
    ax.set_xticks(range(len(labels)), labels, rotation=30, ha="right")
    ax.set_yticks(range(len(labels)), labels)
    ax.set(
        xlabel="Receiving detector",
        ylabel="Source detector",
        title="Spillover coefficients (fractions) — review controls",
    )
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, f"{values[i, j]:.4f}", ha="center", va="center", color="red")
    fig.colorbar(view, ax=ax)
    fig.tight_layout()
    fig.savefig(path, dpi=150)


def control_diagnostics(config_path, spec, output):
    """Show raw and compensated secondary signals for every single-stain control."""
    from .plots import new_figure
    from .recipes import digest

    out = Path(output)
    out.mkdir(parents=True, exist_ok=False)
    base = Path(config_path).resolve().parent
    detectors = spec["detectors"]
    if len(detectors) < 2:
        return
    for index, control in enumerate(spec["estimation"]["controls"], 1):
        path = base / control["fcs_path"]
        if digest(path) != control["sha256"]:
            raise ValueError("Control changed since matrix estimation")
        sample = fk.Sample(str(path))
        columns = [sample.pnn_labels.index(d) for d in detectors]
        raw = sample.get_events(source="raw")[:, columns]
        cleanup = spec["estimation"].get("cleanup_recipe")
        if spec["estimation"].get("cleanup_recipe_sha256") and cleanup is None:
            raise ValueError("Re-estimate this legacy matrix to review its exact cleanup population")
        if cleanup is not None:
            from .engine import evaluate, prepare

            mask = evaluate(prepare(sample, cleanup), cleanup)[spec["estimation"]["cleanup_gate"]]
        else:
            mask = np.ones(len(raw), dtype=bool)
        resolve_compensation(sample, spec)
        compensated = sample.get_events(source="comp")[mask][:, columns]
        raw = raw[mask]
        source = detectors.index(control["detector"])
        others = [i for i in range(len(detectors)) if i != source]
        fig = new_figure(4 * len(others), 7)
        fig.suptitle(f"{control['detector']} single-stain — {len(raw):,} cleanup events; review thresholds")
        step = max(1, (len(raw) + 4999) // 5000)
        for k, target in enumerate(others):
            for row, data in enumerate([raw, compensated]):
                ax = fig.add_subplot(2, len(others), row * len(others) + k + 1)
                # Plot all events up to 5000, then a fixed-stride visual sample;
                # estimation itself always uses every eligible event.
                ax.scatter(raw[::step, source], data[::step, target], s=2, alpha=0.2)
                ax.axvline(control["negative_max"], color="grey", ls="--")
                ax.axvline(control["positive_min"], color="red", ls="--")
                ax.set(
                    xlabel=f"{control['detector']} raw",
                    ylabel=detectors[target],
                    title="Raw" if row == 0 else "Compensated",
                )
        fig.tight_layout()
        fig.savefig(out / f"control-{index:02d}.png", dpi=130)
