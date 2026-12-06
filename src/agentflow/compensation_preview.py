"""Matplotlib histogram preview with optional separate-unstained overlay for CompensationWizard."""

from __future__ import annotations

import numpy as np
from matplotlib.ticker import FixedLocator, FuncFormatter

from . import flowkit
from .engine import evaluate, load_recipe, make_transform, prepare
from .workflow import default_transform


def _cleaned_channel_events(sample, detector, cleanup_recipe=None, cleanup_gate=None):
    data = sample.get_channel_events(detector, source="raw")
    if cleanup_recipe:
        recipe = load_recipe(cleanup_recipe)
        if recipe["compensation"]["mode"] != "none":
            raise ValueError("Cleanup recipe must be uncompensated")
        data = data[evaluate(prepare(sample, recipe), recipe)[cleanup_gate]]
    return data


def draw_control_preview(
    ax,
    sample,
    detector,
    *,
    cleanup_recipe=None,
    cleanup_gate=None,
    unstained_path=None,
    low="",
    high="",
    positive_percentile=99.5,
):
    """Draw stained control histogram and optional translucent unstained overlay on `ax`.

    Returns a concise status summary string for the wizard footer.
    """
    data = _cleaned_channel_events(sample, detector, cleanup_recipe, cleanup_gate)
    spec = default_transform(sample, detector)
    transform = make_transform(spec)
    if transform is None:
        raise ValueError("Select an acquired fluorescence detector for compensation")

    scaled = transform.apply(data)
    neg_data = None
    neg_scaled = None
    if unstained_path:
        neg_sample = flowkit.Sample(str(unstained_path))
        if detector not in neg_sample.pnn_labels:
            raise ValueError(f"Unstained control missing detector: {detector}")
        neg_data = _cleaned_channel_events(neg_sample, detector, cleanup_recipe, cleanup_gate)
        neg_scaled = transform.apply(neg_data)

    all_scaled = np.concatenate([scaled, neg_scaled]) if neg_scaled is not None and len(neg_scaled) else scaled
    lo_s, hi_s = float(np.min(all_scaled)), float(np.max(all_scaled))
    if hi_s <= lo_s:
        lo_s, hi_s = lo_s - 0.5, hi_s + 0.5
    edges = np.linspace(lo_s, hi_s, 101)
    raw_edges = transform.inverse(edges)
    counts, _ = np.histogram(scaled, bins=edges)

    if neg_scaled is not None and len(neg_scaled):
        neg_counts, _ = np.histogram(neg_scaled, bins=edges)
        # Scale unstained peak to stained peak so dim controls remain readable beside large unstained wells.
        scale = (counts.max() / neg_counts.max()) if neg_counts.max() > 0 and counts.max() > 0 else 1.0
        ax.stairs(
            neg_counts * scale,
            raw_edges,
            color="#7a7478",
            fill=True,
            alpha=0.35,
            label="Unstained (peak-scaled)",
            zorder=1,
        )

    ax.stairs(counts, raw_edges, color="#6f0835", fill=True, alpha=0.62, label="Single-stain", zorder=2)
    ax.set_xscale("function", functions=(transform.apply, transform.inverse))

    ticks = np.r_[-(10.0 ** np.arange(7, -1, -1)), 0, 10.0 ** np.arange(0, 8)]
    ticks = ticks[(ticks >= raw_edges[0]) & (ticks <= raw_edges[-1])]
    chosen = []
    span = edges[-1] - edges[0]
    for tick in sorted(ticks, key=abs):
        position = transform.apply(np.array([tick]))[0]
        if all(abs(position - p) > span * 0.09 for _, p in chosen):
            chosen.append((tick, position))
    ax.xaxis.set_major_locator(FixedLocator(sorted(t for t, _ in chosen)))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}"))

    counts_text = []
    if neg_data is not None and len(neg_data):
        auto_cut = float(np.percentile(neg_data, positive_percentile))
        ax.axvline(
            auto_cut,
            color="#555054",
            linewidth=1.6,
            linestyle="--",
            label=f"Unstained p{positive_percentile:g}",
        )
        counts_text.append(f"Unstained: {len(neg_data):,}")
        if not high:
            pos_auto = int(np.count_nonzero(data > auto_cut))
            counts_text.append(f"Positive (> p{positive_percentile:g}): {pos_auto:,}")

    for value, color, title, below in [
        (low, "#3d6b60", "Negative", True),
        (high, "#e2655e", "Positive", False),
    ]:
        if value:
            num = float(value)
            ax.axvline(num, color=color, linewidth=2, label=title)
            count = int(np.count_nonzero(data <= num if below else data >= num))
            counts_text.append(f"{title}: {count:,}")

    ax.set(xlabel=f"{detector} · raw signal · logicle display", ylabel="Events per display bin")
    ax.legend(frameon=False, fontsize=8)
    suffix = "Click to override positive threshold." if neg_data is not None else "Click to adjust thresholds."
    prefix = " · ".join(counts_text) + " · " if counts_text else ""
    return f"{prefix}{len(data):,} stained events. {suffix}"
