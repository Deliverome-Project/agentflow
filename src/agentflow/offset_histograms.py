"""FlowJo-style stacked offset mode-normalized histograms for multi-sample comparison."""

import numpy as np

from .channel_names import channel_label
from .plot_views import apply_axes


def draw_offset_histograms(window):
    """Render mode-normalized (% of peak) stacked histograms in the Overview panel."""
    gate = window.state.gate(window.active_name)
    records = window.selected_records()
    if gate is None or not records:
        ax = window.gallery_figure.add_subplot(111)
        ax.set_axis_off()
        ax.text(0.5, 0.5, "Select a population to compare histograms", ha="center", va="center", transform=ax.transAxes)
        window.gallery_range.setText("0 plots")
        window.gallery_canvas.draw_idle()
        return

    channel = gate["channels"][0]
    population = gate["name"] if gate["kind"] == "boolean" else gate["parent"]
    capacity = 12
    window.gallery_page.setMaximum(max(1, (len(records) + capacity - 1) // capacity))
    start = (window.gallery_page.value() - 1) * capacity
    shown = records[start : start + capacity]

    fixed = window.fixed_axes([channel], gate)
    series = []
    for record in shown:
        prepared, masks = window.session.get(record, window.state.recipe)
        vals = prepared.transformed.loc[masks[population], channel].to_numpy()
        vals = vals[np.isfinite(vals)]
        series.append((record, vals))

    # Optional translucent reference trace from the first pinned sample
    ref_vals = None
    ref_id = next(iter(sorted(window.pinned)), None)
    if ref_id:
        ref_record = next((r for r in window.records if r["sample_id"] == ref_id), None)
        if ref_record is not None:
            ref_prep, ref_masks = window.session.get(ref_record, window.state.recipe)
            rv = ref_prep.transformed.loc[ref_masks[population], channel].to_numpy()
            ref_vals = rv[np.isfinite(rv)]

    if fixed is not None:
        lo, hi = float(fixed[0][0]), float(fixed[1][0])
    else:
        nonempty = [vals for _, vals in series if len(vals)]
        if ref_vals is not None and len(ref_vals):
            nonempty.append(ref_vals)
        if nonempty:
            lo = float(min(v.min() for v in nonempty))
            hi = float(max(v.max() for v in nonempty))
            if hi <= lo:
                lo, hi = lo - 1.0, hi + 1.0
        else:
            lo, hi = 0.0, 1.0

    edges = np.linspace(lo, hi, 81)
    centers = 0.5 * (edges[:-1] + edges[1:])
    ref_norm = None
    if ref_vals is not None and len(ref_vals):
        rcounts, _ = np.histogram(ref_vals, bins=edges)
        if rcounts.max() > 0:
            ref_norm = rcounts / float(rcounts.max())

    ax = window.gallery_figure.add_subplot(111)
    step = 0.92
    n = len(series)
    sample_ids = []
    yticks = []
    ylabels = []
    for idx, (record, vals) in enumerate(series):
        baseline = (n - 1 - idx) * step
        yticks.append(baseline + 0.25)
        lbl = str(record.get("condition") or record.get("label") or record["sample_id"])
        if len(lbl) > 22:
            lbl = lbl[:21] + "…"
        ylabels.append(lbl)
        sample_ids.append(record["sample_id"])
        if ref_norm is not None and record["sample_id"] != ref_id:
            ax.fill_between(centers, baseline, baseline + ref_norm * 0.85, color="#8a8488", alpha=0.22, lw=0)
        if len(vals):
            counts, _ = np.histogram(vals, bins=edges)
            norm = counts / float(counts.max()) if counts.max() > 0 else np.zeros_like(counts, dtype=float)
            is_current = record["sample_id"] == window.record["sample_id"]
            ax.fill_between(
                centers,
                baseline,
                baseline + norm * 0.85,
                color=record["color"],
                alpha=0.45 if is_current else 0.28,
                lw=0,
            )
            ax.plot(
                centers,
                baseline + norm * 0.85,
                color=record["color"],
                lw=1.8 if is_current else 1.1,
            )
        ax.axhline(baseline, color="#e6dfe3", lw=0.6, zorder=0)

    # Overlay active gate's X threshold(s) vertically across all stacked traces
    if gate["kind"] == "range":
        for bound in gate["bounds"]:
            if bound is not None:
                ax.axvline(bound, color="#922038", lw=1.2, ls="--", alpha=0.85)
    elif gate["kind"] == "rectangle":
        ax.axvline(gate["bounds"][0], color="#922038", lw=1.0, ls="--", alpha=0.75)
        ax.axvline(gate["bounds"][1], color="#922038", lw=1.0, ls="--", alpha=0.75)

    ax.set_xlim(lo, hi)
    ax.set_ylim(-0.08, max(n * step + 0.15, 1.0))
    ax.set_yticks(yticks, ylabels, fontsize=7.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    apply_axes(ax, [channel], window.state.recipe, ["recipe", "recipe"], sample=window.state.prepared.sample)
    ax.set_xlabel(channel_label(window.state.prepared.sample, channel), fontsize=8)
    title = f"{window.population_title(gate['name'])} (mode-normalized % of peak)"
    if ref_id:
        title += f"\nGrey ref: {ref_id}"
    ax.set_title(title, fontsize=8.5, color="#141414")
    ax.tick_params(axis="x", labelsize=6.5)

    # Map row index from ydata in select_gallery via ("offset_bars", (sample_ids, step))
    window.gallery_axes[ax] = ("offset_bars", (sample_ids, step))
    window.gallery_range.setText(f"{start + 1}–{start + n} of {len(records)} samples · mode-normalized")
    window.gallery_figure.tight_layout(pad=0.8)
    window.gallery_canvas.draw_idle()
