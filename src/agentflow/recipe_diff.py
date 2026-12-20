"""Structured and PR-readable diff between two Agentflow gating recipes."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .engine import evaluate, prepare


def _diff_compensation(old_comp: dict, new_comp: dict) -> dict | None:
    if old_comp == new_comp:
        return None
    change: dict = {
        "old_mode": old_comp.get("mode"),
        "new_mode": new_comp.get("mode"),
    }
    if old_comp.get("mode") == "matrix" and new_comp.get("mode") == "matrix":
        if old_comp.get("detectors") == new_comp.get("detectors"):
            delta = np.abs(
                np.asarray(new_comp["values"], dtype=float) - np.asarray(old_comp["values"], dtype=float)
            )
            change["max_abs_delta"] = float(delta.max()) if delta.size else 0.0
        else:
            change["detectors_changed"] = True
    return change


def _diff_transforms(old_tr: dict, new_tr: dict) -> dict:
    added = sorted(set(new_tr) - set(old_tr))
    removed = sorted(set(old_tr) - set(new_tr))
    changed = {}
    for ch in sorted(set(old_tr) & set(new_tr)):
        if old_tr[ch] != new_tr[ch]:
            changed[ch] = {"old": old_tr[ch], "new": new_tr[ch]}
    return {"added": added, "removed": removed, "changed": changed}


def _gate_geometry_summary(old_g: dict, new_g: dict) -> list[str]:
    notes: list[str] = []
    if old_g.get("parent") != new_g.get("parent"):
        notes.append(f"parent: {old_g.get('parent')} → {new_g.get('parent')}")
    if old_g.get("kind") != new_g.get("kind"):
        notes.append(f"kind: {old_g.get('kind')} → {new_g.get('kind')}")
    if old_g.get("channels") != new_g.get("channels"):
        notes.append(f"channels: {old_g.get('channels')} → {new_g.get('channels')}")
    if old_g.get("bounds") != new_g.get("bounds"):
        notes.append(f"bounds: {old_g.get('bounds')} → {new_g.get('bounds')}")
    if old_g.get("vertices") != new_g.get("vertices"):
        old_v = old_g.get("vertices") or []
        new_v = new_g.get("vertices") or []
        if len(old_v) == len(new_v) and old_v:
            shift = float(np.max(np.abs(np.asarray(new_v, float) - np.asarray(old_v, float))))
            notes.append(f"vertices moved (max Δ={shift:.4g})")
        else:
            notes.append(f"vertices: {len(old_v)} → {len(new_v)} pts")
    if (
        old_g.get("center") != new_g.get("center")
        or old_g.get("radii") != new_g.get("radii")
        or old_g.get("angle") != new_g.get("angle")
    ):
        notes.append(
            f"ellipse: center={new_g.get('center')}, radii={new_g.get('radii')}, angle={new_g.get('angle')}"
        )
    if old_g.get("operation") != new_g.get("operation") or old_g.get("references") != new_g.get("references"):
        notes.append("boolean definition changed")
    if old_g.get("denominator_min") != new_g.get("denominator_min"):
        notes.append(f"denominator_min: {old_g.get('denominator_min')} → {new_g.get('denominator_min')}")
    if bool(old_g.get("reviewed")) != bool(new_g.get("reviewed")):
        notes.append(f"reviewed: {bool(old_g.get('reviewed'))} → {bool(new_g.get('reviewed'))}")
    if old_g.get("split_group") != new_g.get("split_group"):
        notes.append(f"split_group: {old_g.get('split_group')} → {new_g.get('split_group')}")
    return notes


def _diff_overrides(old_ov: dict, new_ov: dict) -> dict:
    added = sorted(set(new_ov) - set(old_ov))
    removed = sorted(set(old_ov) - set(new_ov))
    changed = sorted(sid for sid in (set(old_ov) & set(new_ov)) if old_ov[sid] != new_ov[sid])
    return {"added": added, "removed": removed, "changed": changed}


def _sample_count_deltas(old_recipe: dict, new_recipe: dict, sample_path: Path) -> dict[str, dict]:
    p_old = prepare(sample_path, old_recipe)
    m_old = evaluate(p_old, old_recipe, allow_unfinished=True)
    p_new = prepare(sample_path, new_recipe)
    m_new = evaluate(p_new, new_recipe, allow_unfinished=True)
    old_parents = {g["name"]: g["parent"] for g in old_recipe["gates"]}
    new_parents = {g["name"]: g["parent"] for g in new_recipe["gates"]}
    all_names = list(dict.fromkeys([*old_parents, *new_parents]))
    deltas: dict[str, dict] = {}
    for name in all_names:
        c_old = int(m_old[name].sum()) if name in m_old else None
        c_new = int(m_new[name].sum()) if name in m_new else None
        p_old_n = int(m_old[old_parents[name]].sum()) if name in old_parents else None
        p_new_n = int(m_new[new_parents[name]].sum()) if name in new_parents else None
        pct_old = (100.0 * c_old / p_old_n) if (c_old is not None and p_old_n) else None
        pct_new = (100.0 * c_new / p_new_n) if (c_new is not None and p_new_n) else None
        deltas[name] = {
            "count_before": c_old,
            "count_after": c_new,
            "delta_count": None if (c_old is None or c_new is None) else c_new - c_old,
            "pct_parent_before": None if pct_old is None else round(pct_old, 2),
            "pct_parent_after": None if pct_new is None else round(pct_new, 2),
        }
    return deltas


def diff_recipes(old_recipe: dict, new_recipe: dict, *, sample_path: str | Path | None = None) -> dict:
    """Compute a structured summary of analytical and review changes between two recipes."""
    old_gates = {g["name"]: g for g in old_recipe.get("gates", [])}
    new_gates = {g["name"]: g for g in new_recipe.get("gates", [])}
    added_gates = [name for name in new_gates if name not in old_gates]
    removed_gates = [name for name in old_gates if name not in new_gates]
    changed_gates = {}
    for name in new_gates:
        if name in old_gates:
            notes = _gate_geometry_summary(old_gates[name], new_gates[name])
            if notes:
                changed_gates[name] = notes

    comp_diff = _diff_compensation(old_recipe.get("compensation", {}), new_recipe.get("compensation", {}))
    tr_diff = _diff_transforms(old_recipe.get("transforms", {}), new_recipe.get("transforms", {}))
    ov_diff = _diff_overrides(old_recipe.get("sample_overrides", {}), new_recipe.get("sample_overrides", {}))
    has_changes = bool(
        comp_diff
        or tr_diff["added"]
        or tr_diff["removed"]
        or tr_diff["changed"]
        or added_gates
        or removed_gates
        or changed_gates
        or ov_diff["added"]
        or ov_diff["removed"]
        or ov_diff["changed"]
    )
    report: dict = {
        "has_changes": has_changes,
        "compensation": comp_diff,
        "transforms": tr_diff,
        "gates": {"added": added_gates, "removed": removed_gates, "changed": changed_gates},
        "sample_overrides": ov_diff,
    }
    if sample_path is not None:
        report["sample_deltas"] = _sample_count_deltas(old_recipe, new_recipe, Path(sample_path))
    return report


def format_recipe_diff(report: dict) -> str:
    """Render a compact, PR-friendly summary of a recipe diff report."""
    if not report["has_changes"]:
        return "No analytical or review differences."
    lines: list[str] = []
    comp = report["compensation"]
    if comp:
        detail = f"{comp['old_mode']} → {comp['new_mode']}"
        if "max_abs_delta" in comp:
            detail += f" (max |Δ| = {comp['max_abs_delta']:.4g})"
        elif comp.get("detectors_changed"):
            detail += " (detectors changed)"
        lines.append(f"Compensation: {detail}")
    tr = report["transforms"]
    if tr["added"] or tr["removed"] or tr["changed"]:
        parts = []
        if tr["added"]:
            parts.append("+" + ", ".join(tr["added"]))
        if tr["removed"]:
            parts.append("-" + ", ".join(tr["removed"]))
        if tr["changed"]:
            parts.append("modified: " + ", ".join(sorted(tr["changed"])))
        lines.append("Transforms: " + "; ".join(parts))
    gates = report["gates"]
    if gates["added"]:
        lines.append("Added gates: " + ", ".join(gates["added"]))
    if gates["removed"]:
        lines.append("Removed gates: " + ", ".join(gates["removed"]))
    for name, notes in gates["changed"].items():
        lines.append(f"Gate '{name}': " + "; ".join(notes))
    ov = report["sample_overrides"]
    if ov["added"] or ov["removed"] or ov["changed"]:
        lines.append(
            f"Sample overrides: +{len(ov['added'])} / -{len(ov['removed'])} / ~{len(ov['changed'])}"
        )
    deltas = report.get("sample_deltas")
    if deltas:
        lines.append("")
        lines.append("Sample count deltas:")
        for name, d in deltas.items():
            if d["count_before"] != d["count_after"]:
                lines.append(
                    f"  {name}: {d['count_before']} ({d['pct_parent_before']}%) → "
                    f"{d['count_after']} ({d['pct_parent_after']}%) [Δ={d['delta_count']}]"
                )
    return "\n".join(lines)
