"""Reuse gate hierarchies from an existing recipe as unreviewed drafts.

Headless and Qt-free so both the desktop UI and CLI/Python scripts share the
exact same validation and channel-compatibility checks. Imported gates always
start with ``reviewed: False``; never manufacture human approval.
"""

import copy

from .recipes import validate


def import_gate_template(target_recipe, source_recipe, sample, *, include_compensation=False):
    """Import compatible gates and transforms from ``source_recipe`` into ``target_recipe``.

    Returns ``(candidate_recipe, report)`` where ``report`` summarizes imported
    gates, explicitly skipped gates (with reasons), added transforms, and
    whether compensation was imported.
    """
    validate(source_recipe)
    acquired = set(sample.pnn_labels)
    source_gates = source_recipe.get("gates", [])

    # First pass: check individual channel/parent/reference eligibility.
    kept_names = set()
    skipped_reasons = {}
    for gate in source_gates:
        name = gate["name"]
        missing = [c for c in gate["channels"] if c not in acquired]
        if missing:
            skipped_reasons[name] = f"missing detector(s): {', '.join(missing)}"
            continue
        parent = gate["parent"]
        if parent != "root" and parent not in kept_names:
            skipped_reasons[name] = f"parent '{parent}' skipped"
            continue
        if gate["kind"] == "boolean":
            missing_refs = [r for r in gate.get("references", []) if r not in kept_names]
            if missing_refs:
                skipped_reasons[name] = f"referenced gate(s) skipped: {', '.join(missing_refs)}"
                continue
        kept_names.add(name)

    # Second pass: preserve linked quadrant_group / split_group integrity.
    changed = True
    while changed:
        changed = False
        for group_key in ("quadrant_group", "split_group"):
            groups = {}
            for gate in source_gates:
                if gate.get(group_key):
                    groups.setdefault(gate[group_key], []).append(gate["name"])
            for group_name, members in groups.items():
                if any(m in skipped_reasons for m in members):
                    for m in members:
                        if m in kept_names:
                            kept_names.remove(m)
                            skipped_reasons[m] = f"linked group '{group_name}' incomplete"
                            changed = True
        for gate in source_gates:
            name = gate["name"]
            if name not in kept_names:
                continue
            parent = gate["parent"]
            if parent != "root" and parent not in kept_names:
                kept_names.remove(name)
                skipped_reasons[name] = f"parent '{parent}' skipped"
                changed = True
            elif gate["kind"] == "boolean" and any(r not in kept_names for r in gate.get("references", [])):
                kept_names.remove(name)
                skipped_reasons[name] = "referenced gate skipped"
                changed = True

    imported_gates = []
    for gate in source_gates:
        if gate["name"] in kept_names:
            cloned = copy.deepcopy(gate)
            cloned["reviewed"] = False
            imported_gates.append(cloned)

    if not imported_gates:
        raise ValueError("No gates from the source recipe match this sample's acquired detectors.")

    candidate = copy.deepcopy(target_recipe)
    candidate.pop("sample_overrides", None)
    candidate.pop("draft_gates", None)
    candidate.pop("pending_gates", None)
    candidate.pop("channel_roles", None)

    needed_channels = []
    for gate in imported_gates:
        for ch in gate["channels"]:
            if ch not in needed_channels:
                needed_channels.append(ch)

    transforms = {
        ch: copy.deepcopy(spec)
        for ch, spec in candidate.get("transforms", {}).items()
        if ch in acquired
    }
    transforms_added = []
    for ch in needed_channels:
        if ch not in transforms:
            transforms_added.append(ch)
        transforms[ch] = copy.deepcopy(source_recipe["transforms"][ch])
    candidate["transforms"] = transforms
    candidate["gates"] = imported_gates

    if any(g["kind"] == "quadrant" or g.get("split_group") for g in imported_gates):
        candidate["version"] = 2
    else:
        candidate["version"] = candidate.get("version", 1)

    comp_imported = False
    if include_compensation:
        comp = copy.deepcopy(source_recipe["compensation"])
        if comp.get("mode") == "matrix":
            missing_comp = [d for d in comp.get("detectors", []) if d not in acquired]
            if missing_comp:
                raise ValueError(
                    f"Source compensation matrix references missing detector(s): {', '.join(missing_comp)}"
                )
        candidate["compensation"] = comp
        comp_imported = True

    validate(candidate)
    report = {
        "imported": [g["name"] for g in imported_gates],
        "skipped": [(g["name"], skipped_reasons[g["name"]]) for g in source_gates if g["name"] in skipped_reasons],
        "transforms_added": transforms_added,
        "compensation_imported": comp_imported,
    }
    return candidate, report
