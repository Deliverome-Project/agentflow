"""Separate-unstained and size-matched slope compensation estimators plus recipe matrix loader."""

from pathlib import Path

import numpy as np

from .acquisition import acquisition_settings, check_acquisition, upper_limits


def load_matrix_from_recipe(path):
    """Extract and validate an explicit spillover matrix from a saved YAML/JSON recipe."""
    from .compensation import validate_compensation
    from .recipes import load_recipe

    recipe = load_recipe(Path(path))
    spec = recipe.get("compensation", {})
    if spec.get("mode") != "matrix":
        raise ValueError(
            f"Recipe {Path(path).name} uses compensation mode '{spec.get('mode', 'none')}', not an explicit matrix"
        )
    validate_compensation(spec)
    return spec


def _cleanup_mask(sample, cleanup, cleanup_gate):
    if cleanup is None:
        return np.ones(sample.event_count, dtype=bool)
    from .engine import evaluate, prepare

    if cleanup["compensation"]["mode"] != "none":
        raise ValueError("Control cleanup recipe must be uncompensated")
    return evaluate(prepare(sample, cleanup), cleanup)[cleanup_gate]


def _size_bin_ids(fsc, ssc, fsc_edges, ssc_edges):
    f_idx = np.digitize(np.log10(np.clip(fsc, 1.0, None)), fsc_edges)
    s_idx = np.digitize(np.log10(np.clip(ssc, 1.0, None)), ssc_edges)
    return f_idx * 100 + s_idx


def _size_matched_excess(pos_sample, neg_sample, detectors, pos_mask, neg_mask):
    for label in ("FSC-A", "SSC-A"):
        if label not in pos_sample.pnn_labels or label not in neg_sample.pnn_labels:
            raise ValueError(f"Size-matched slope estimator requires {label} in both stained and unstained controls")
    pos_idx = [pos_sample.pnn_labels.index(d) for d in detectors]
    neg_idx = [neg_sample.pnn_labels.index(d) for d in detectors]
    pos_raw = pos_sample.get_events(source="raw")[pos_mask]
    neg_raw = neg_sample.get_events(source="raw")[neg_mask]
    pos_panel = pos_raw[:, pos_idx]
    neg_panel = neg_raw[:, neg_idx]
    if not np.isfinite(pos_panel).all() or not np.isfinite(neg_panel).all():
        raise ValueError("Controls contain nonfinite events")

    p_fsc = pos_raw[:, pos_sample.pnn_labels.index("FSC-A")]
    p_ssc = pos_raw[:, pos_sample.pnn_labels.index("SSC-A")]
    n_fsc = neg_raw[:, neg_sample.pnn_labels.index("FSC-A")]
    n_ssc = neg_raw[:, neg_sample.pnn_labels.index("SSC-A")]
    f_lo, f_hi = np.quantile(np.log10(np.clip(n_fsc, 1.0, None)), [0.01, 0.99])
    s_lo, s_hi = np.quantile(np.log10(np.clip(n_ssc, 1.0, None)), [0.01, 0.99])
    if f_hi <= f_lo or s_hi <= s_lo:
        # Fallback when scatter has zero variance (e.g. uniform synthetic fixtures)
        baseline = np.median(neg_panel, axis=0)
        return pos_panel - baseline, neg_panel - baseline, pos_panel, 0

    f_edges = np.linspace(f_lo, f_hi, 9)[1:-1]
    s_edges = np.linspace(s_lo, s_hi, 9)[1:-1]
    n_bins = _size_bin_ids(n_fsc, n_ssc, f_edges, s_edges)
    usable = [b for b in np.unique(n_bins) if int((n_bins == b).sum()) >= 20]
    if not usable:
        baseline = np.median(neg_panel, axis=0)
        return pos_panel - baseline, neg_panel - baseline, pos_panel, 0

    lookup = {b: np.median(neg_panel[n_bins == b], axis=0) for b in usable}
    n_keep = np.isin(n_bins, usable)
    neg_excess = neg_panel[n_keep] - np.array([lookup[b] for b in n_bins[n_keep]])

    p_bins = _size_bin_ids(p_fsc, p_ssc, f_edges, s_edges)
    p_keep = np.isin(p_bins, usable)
    pos_excess = pos_panel[p_keep] - np.array([lookup[b] for b in p_bins[p_keep]])
    return pos_excess, neg_excess, pos_panel[p_keep], len(usable)


def estimate_separate_control_row(
    *,
    control,
    sample,
    neg_sample,
    detectors,
    cleanup,
    cleanup_gate,
    minimum,
    estimator="median",
    positive_percentile=99.5,
    clamp_nonnegative=False,
    neg_label="",
    neg_sha256="",
):
    """Estimate one spillover row using a separate unstained/negative control sample."""
    if estimator not in ("median", "slope"):
        raise ValueError("Compensation estimator must be 'median' or 'slope'")
    missing_neg = set(detectors) - set(neg_sample.pnn_labels)
    if missing_neg:
        raise ValueError(f"Unstained control missing detectors: {sorted(missing_neg)}")
    check_acquisition(acquisition_settings(sample, detectors), acquisition_settings(neg_sample, detectors))

    pos_mask = _cleanup_mask(sample, cleanup, cleanup_gate)
    neg_mask = _cleanup_mask(neg_sample, cleanup, cleanup_gate)
    pos_idx = [sample.pnn_labels.index(d) for d in detectors]
    neg_idx = [neg_sample.pnn_labels.index(d) for d in detectors]
    pos_data = sample.get_events(source="raw")[pos_mask][:, pos_idx]
    neg_data = neg_sample.get_events(source="raw")[neg_mask][:, neg_idx]
    if not np.isfinite(pos_data).all() or not np.isfinite(neg_data).all():
        raise ValueError("Controls contain nonfinite events")
    if len(neg_data) < minimum:
        raise ValueError(f"{control['detector']}: too few unstained control events ({len(neg_data)} < {minimum})")

    source = control["detector"]
    j = detectors.index(source)
    pos_limits = upper_limits(sample)[pos_idx]
    neg_limits = upper_limits(neg_sample)[neg_idx]

    if estimator == "slope":
        pos_excess, neg_excess, pos_raw_kept, n_bins = _size_matched_excess(
            sample, neg_sample, detectors, pos_mask, neg_mask
        )
        if control.get("positive_min") is not None:
            pos_sel = pos_raw_kept[:, j] >= float(control["positive_min"])
            cut = float(control["positive_min"])
        else:
            cut = float(np.percentile(neg_excess[:, j], positive_percentile))
            pos_sel = pos_excess[:, j] > cut
        if int(pos_sel.sum()) < minimum:
            raise ValueError(f"{source}: too few positive control events ({int(pos_sel.sum())} < {minimum})")
        saturated = np.any(pos_raw_kept[pos_sel] >= pos_limits, axis=0)
        if saturated.any():
            affected = [d for d, clipped in zip(detectors, saturated, strict=True) if clipped]
            raise ValueError(f"{source}: control populations include saturated events in {affected}")
        selected = pos_excess[pos_sel]
        n_qbins = min(8, max(3, len(selected) // 10))
        edges = np.quantile(selected[:, j], np.linspace(0.0, 1.0, n_qbins + 1))
        bucket = np.digitize(selected[:, j], edges[1:-1])
        xs, valid_bins = [], []
        for b in range(n_qbins):
            if np.any(bucket == b):
                xs.append(float(np.median(selected[bucket == b, j])))
                valid_bins.append(b)
        xs_arr = np.asarray(xs, dtype=float)
        if len(xs_arr) < 2 or float(xs_arr.max() - xs_arr.min()) <= 0:
            raise ValueError(f"{source}: insufficient primary dynamic range for slope estimator")
        row = np.zeros(len(detectors), dtype=float)
        row[j] = 1.0
        for k in range(len(detectors)):
            if k != j:
                ys = np.array([float(np.median(selected[bucket == b, k])) for b in valid_bins])
                slope = float(np.polyfit(xs_arr, ys, 1)[0])
                row[k] = max(0.0, slope) if clamp_nonnegative else slope
        return row, {
            "detector": source,
            "fcs_path": control["fcs_path"],
            "negative_fcs_path": neg_label,
            "negative_sha256": neg_sha256,
            "negative_max": float(np.percentile(neg_data[:, j], positive_percentile)),
            "positive_min": cut,
            "positive_count": int(pos_sel.sum()),
            "negative_count": int(len(neg_excess)),
            "size_bins_used": n_bins,
            "negative_medians": np.median(neg_data, axis=0).tolist(),
            "positive_medians": np.median(pos_raw_kept[pos_sel], axis=0).tolist(),
        }

    # Separate-unstained median estimator
    if control.get("positive_min") is not None:
        high = float(control["positive_min"])
        pos_sel = pos_data[:, j] >= high
    elif control.get("positive_fraction") is not None:
        frac = float(control["positive_fraction"])
        if not 0 < frac <= 1:
            raise ValueError("positive_fraction must be in (0, 1]")
        high = float(np.percentile(pos_data[:, j], 100.0 * (1.0 - frac)))
        pos_sel = pos_data[:, j] >= high
    else:
        high = float(np.percentile(neg_data[:, j], positive_percentile))
        pos_sel = pos_data[:, j] > high

    if int(pos_sel.sum()) < minimum:
        raise ValueError(f"{source}: too few positive control events ({int(pos_sel.sum())} < {minimum})")
    sat_pos = np.any(pos_data[pos_sel] >= pos_limits, axis=0)
    sat_neg = np.any(neg_data >= neg_limits, axis=0)
    if (sat_pos | sat_neg).any():
        affected = [d for d, clipped in zip(detectors, sat_pos | sat_neg, strict=True) if clipped]
        raise ValueError(f"{source}: control populations include saturated events in {affected}")

    med_neg = np.median(neg_data, axis=0)
    med_pos = np.median(pos_data[pos_sel], axis=0)
    delta = med_pos - med_neg
    if delta[j] <= 0:
        raise ValueError(f"{source}: positive signal must exceed unstained signal")
    row = delta / delta[j]
    if clamp_nonnegative:
        row = np.where(np.arange(len(detectors)) == j, 1.0, np.maximum(0.0, row))
    return row, {
        "detector": source,
        "fcs_path": control["fcs_path"],
        "negative_fcs_path": neg_label,
        "negative_sha256": neg_sha256,
        "negative_max": float(np.percentile(neg_data[:, j], positive_percentile)),
        "positive_min": high,
        "positive_count": int(pos_sel.sum()),
        "negative_count": int(len(neg_data)),
        "negative_medians": med_neg.tolist(),
        "positive_medians": med_pos.tolist(),
    }
