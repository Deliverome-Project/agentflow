"""Validated recipes and native FlowKit execution; no GUI required."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .compensation import resolve_compensation
from .recipes import digest, load_recipe, save_recipe, validate

__all__ = [
    "analyze_sample",
    "build_strategy",
    "digest",
    "evaluate",
    "load_recipe",
    "prepare",
    "save_recipe",
    "validate",
]


def flowkit():
    from ._vendor import flowkit as fk

    return fk


def make_transform(spec):
    fk = flowkit()
    if spec["kind"] == "linear":
        return None
    if spec["kind"] == "asinh":
        # GatingML parametrization exactly equivalent to arcsinh(x / cofactor).
        return fk.transforms.AsinhTransform(
            param_t=spec["cofactor"] * np.sinh(1), param_m=1 / np.log(10), param_a=0
        )
    return fk.transforms.LogicleTransform(**spec["parameters"])


@dataclass
class PreparedSample:
    sample: object
    values: pd.DataFrame
    transformed: pd.DataFrame
    matrix: object


def prepare(path, recipe):
    validate(recipe)
    fk = flowkit()
    sample = path if isinstance(path, fk.Sample) else fk.Sample(str(path))
    channels = sample.pnn_labels
    required = set(recipe["transforms"])
    if not required <= set(channels):
        raise ValueError(f"Missing channels: {sorted(required - set(channels))}")
    if len(set(channels)) != len(channels):
        raise ValueError("Duplicate detector names")
    matrix = resolve_compensation(sample, recipe["compensation"])
    values = pd.DataFrame(sample.get_events(source="raw" if matrix is None else "comp"), columns=channels)
    transformed = values.copy()
    for channel, spec in recipe["transforms"].items():
        transform = make_transform(spec)
        if transform is not None:
            transformed[channel] = transform.apply(values[channel].to_numpy())
    if not np.isfinite(transformed[list(required)].to_numpy()).all():
        raise ValueError("Nonfinite values in selected channels")
    return PreparedSample(sample, values, transformed, matrix)


def build_strategy(recipe, matrix=None):
    """Compile the recipe into FlowKit's hierarchy, dimensions and transforms."""
    validate(recipe)
    from .recipes import require_complete
    require_complete(recipe)
    fk = flowkit()
    strategy = fk.GatingStrategy()
    if matrix is not None:
        strategy.add_comp_matrix("compensation", matrix)
    for channel, spec in recipe["transforms"].items():
        transform = make_transform(spec)
        if transform is not None:
            strategy.add_transform(channel, transform)
    paths = {"root": ("root",)}
    for gate in recipe["gates"]:
        dims = []
        for i, channel in enumerate(gate["channels"]):
            bounds = (
                gate["bounds"][i * 2 : i * 2 + 2] if gate["kind"] in ("rectangle", "range", "quadrant") else [None, None]
            )
            dims.append(
                fk.Dimension(
                    channel,
                    compensation_ref="compensation"
                    if matrix is not None and channel in matrix.detectors
                    else "uncompensated",
                    transformation_ref=channel
                    if channel in strategy.transformations and gate["kind"] != "ratio"
                    else None,
                    range_min=bounds[0],
                    range_max=bounds[1],
                )
            )
        if gate["kind"] == "ratio":
            from .ratio import compile_ratio

            operation = compile_ratio(strategy, gate, matrix)
        elif gate["kind"] == "boolean":
            operation = fk.gates.BooleanGate(
                gate["name"],
                gate["operation"],
                [{"ref": ref, "path": paths[ref][:-1], "complement": False} for ref in gate["references"]],
            )
        elif gate["kind"] == "ellipse":
            from .ellipse import ellipse_covariance

            operation = fk.gates.EllipsoidGate(
                gate["name"],
                dims,
                [float(v) for v in gate["center"]],
                ellipse_covariance(gate["radii"], gate["angle"]),
                1.0,
            )
        elif gate["kind"] == "polygon":
            operation = fk.gates.PolygonGate(gate["name"], dims, gate["vertices"])
        else:
            operation = fk.gates.RectangleGate(gate["name"], dims)
        path = paths[gate["parent"]]
        strategy.add_gate(operation, path)
        paths[gate["name"]] = (*path, gate["name"])
    return strategy


def evaluate(prepared, recipe, *, allow_unfinished=False):
    if allow_unfinished:
        validate(recipe)
        recipe = {k: v for k, v in recipe.items() if k != "draft_gates"}
    strategy = build_strategy(recipe, prepared.matrix)
    masks = {"root": np.ones(prepared.sample.event_count, dtype=bool)}
    if recipe["gates"]:
        result = strategy.gate_sample(prepared.sample, cache_events=False)
        masks.update({g["name"]: result.get_gate_membership(g["name"]) for g in recipe["gates"]})
    return masks


def analyze_sample(path, recipe):
    """Return gate statistics; signal medians precede display transformation.

    ``path`` accepts an FCS path or a FlowKit Sample. Passing a Sample updates its
    compensation to match the recipe. The input event data remains unchanged.
    """
    prepared = prepare(path, recipe)
    return summarize(prepared, recipe, evaluate(prepared, recipe))


def geometric_mean(values):
    """Geometric mean over strictly positive finite values (CytExpert / FlowJo convention)."""
    arr = np.asarray(values, dtype=float)
    positive = arr[np.isfinite(arr) & (arr > 0)]
    if not len(positive):
        return None
    return float(np.exp(np.log(positive).mean()))


def summarize(prepared, recipe, masks):
    from .recipes import require_complete
    require_complete(recipe)
    rows = []
    counts = {name: int(mask.sum()) for name, mask in masks.items()}
    for gate in [{"name": "root", "parent": "root"}, *recipe["gates"]]:
        mask = masks[gate["name"]]
        count, parent_count = counts[gate["name"]], counts[gate["parent"]]
        row = {
            "gate": gate["name"],
            "experiment_label": recipe.get("experiment", {}).get("label", "analysis"),
            "is_example": recipe.get("experiment", {}).get("is_example", False),
            "reviewed": gate.get("reviewed", False) if gate["name"] != "root" else True,
            "parent": gate["parent"],
            "count": count,
            "parent_count": parent_count,
            "percent_parent": 100 * count / parent_count if parent_count else None,
            "percent_total": 100 * count / len(mask) if len(mask) else None,
        }
        for channel in recipe["transforms"]:
            values = prepared.values.loc[mask, channel].to_numpy()
            finite = values[np.isfinite(values)]
            row[f"finite_signal_count:{channel}"] = len(finite)
            quantiles = np.quantile(finite, [0.05, 0.25, 0.75, 0.95]) if len(finite) else [None] * 4
            for name, function in {
                "median": np.median,
                "mean": np.mean,
                "min": np.min,
                "max": np.max,
            }.items():
                row[f"{name}_signal:{channel}"] = float(function(finite)) if len(finite) else None
            row[f"gmean_signal:{channel}"] = geometric_mean(finite)
            for name, value in zip(["p05", "p25", "p75", "p95"], quantiles, strict=False):
                row[f"{name}_signal:{channel}"] = None if value is None else float(value)
            row[f"sd_signal:{channel}"] = float(np.std(finite, ddof=1)) if len(finite) > 1 else None
        rows.append(row)
    return pd.DataFrame(rows)
