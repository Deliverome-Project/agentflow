"""Plate- and well-aware FCS folder scanner and sample sheet builder."""

import os
import re
from pathlib import Path

import pandas as pd

from .samples import read_samples

_WELL_RE = re.compile(r"(?:^|[^A-Za-z0-9])([A-Pa-p])0?([1-9]|1[0-9]|2[0-4])(?=$|[^0-9])")
_PLATE_PREFIX_RE = re.compile(r"^(?:plate[_\-\s]*)?(\d{1,3})[_\-\s]+", re.IGNORECASE)


def normalize_well(well: str) -> str:
    """Normalize a well string like 'A1' or 'a01' to canonical 'A01' (or '' if invalid)."""
    text = str(well).strip()
    match = re.fullmatch(r"([A-Pa-p])0?([1-9]|1[0-9]|2[0-4])", text)
    if not match:
        return ""
    return f"{match.group(1).upper()}{int(match.group(2)):02d}"


def parse_plate_well(path: Path, root: Path | None = None) -> tuple[str, str]:
    """Infer (plate, well) from an FCS path and optional root directory.

    Examples:
    - ``01-Well-A1.fcs`` -> ``("Plate01", "A01")``
    - ``Plate2/B12_sample.fcs`` -> ``("Plate2", "B12")``
    - ``sample_C3.fcs`` -> ``("", "C03")``
    """
    path = Path(path)
    stem = path.stem
    well = ""
    matches = list(_WELL_RE.finditer(stem))
    if matches:
        last = matches[-1]
        well = f"{last.group(1).upper()}{int(last.group(2)):02d}"

    plate = ""
    if root is not None:
        try:
            rel_parts = path.resolve().relative_to(Path(root).resolve()).parts[:-1]
            if rel_parts:
                plate = "/".join(rel_parts)
        except ValueError:
            pass
    if not plate:
        prefix = _PLATE_PREFIX_RE.match(stem)
        if prefix:
            plate = f"Plate{int(prefix.group(1)):02d}"
    return plate, well


def _well_sort_key(well: str) -> tuple[int, int]:
    norm = normalize_well(well)
    if not norm:
        return (99, 99)
    return (ord(norm[0]) - ord("A"), int(norm[1:]))


def _load_plate_map(path: Path) -> pd.DataFrame:
    path = Path(path)
    sep = "\t" if path.suffix.lower() == ".tsv" else ","
    df = pd.read_csv(path, sep=sep, dtype=str, keep_default_na=False)
    if "well" not in df.columns:
        raise ValueError("Plate map CSV/TSV must include a 'well' column")
    df = df.copy()
    df["well"] = df["well"].map(normalize_well)
    if (df["well"] == "").any():
        raise ValueError("Plate map contains invalid well names (expected A01–P24)")
    return df


def build_sample_sheet(
    fcs_dir,
    out_csv,
    *,
    plate_map=None,
    recursive=True,
) -> pd.DataFrame:
    """Scan an FCS folder, infer plate/well metadata, optionally merge a plate map, and save CSV."""
    root = Path(fcs_dir).resolve()
    if not root.is_dir():
        raise ValueError(f"FCS directory not found: {root}")
    pattern = root.rglob("*") if recursive else root.iterdir()
    files = sorted(p for p in pattern if p.is_file() and p.suffix.lower() == ".fcs")
    if not files:
        raise ValueError(f"No .fcs files found under {root}")

    out_path = Path(out_csv).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    seen_ids: set[str] = set()
    for path in files:
        plate, well = parse_plate_well(path, root=root)
        rel = os.path.relpath(path, out_path.parent)
        base_id = f"{plate}_{well}" if (plate and well) else path.stem
        base_id = re.sub(r"[^A-Za-z0-9._-]+", "_", base_id).strip("_") or path.stem
        sample_id = base_id
        suffix = 2
        while sample_id in seen_ids:
            sample_id = f"{base_id}_{suffix}"
            suffix += 1
        seen_ids.add(sample_id)
        rows.append(
            {
                "sample_id": sample_id,
                "fcs_path": Path(rel).as_posix(),
                "plate": plate,
                "well": well,
                "group": plate or "Samples",
                "_sort_plate": plate,
                "_sort_well": _well_sort_key(well),
                "_sort_stem": path.stem,
            }
        )

    rows.sort(key=lambda r: (r["_sort_plate"], r["_sort_well"], r["_sort_stem"]))
    df = pd.DataFrame(rows).drop(columns=["_sort_plate", "_sort_well", "_sort_stem"])

    if plate_map is not None:
        pmap = _load_plate_map(Path(plate_map))
        join_cols = ["plate", "well"] if "plate" in pmap.columns else ["well"]
        if pmap.duplicated(subset=join_cols).any():
            raise ValueError(f"Plate map has duplicate entries for {join_cols}")
        extra_cols = [c for c in pmap.columns if c not in join_cols]
        # Preserve default group when plate map doesn't supply one
        if "group" in extra_cols:
            df = df.drop(columns=["group"])
        df = df.merge(pmap, on=join_cols, how="left")
        for col in extra_cols:
            df[col] = df[col].fillna("")
        if "group" not in df.columns:
            df["group"] = df["condition"] if "condition" in df.columns else (df["plate"].replace("", "Samples"))
        else:
            fallback = df["condition"] if "condition" in df.columns else df["plate"].replace("", "Samples")
            df["group"] = df["group"].where(df["group"].str.strip() != "", fallback)
            df["group"] = df["group"].where(df["group"].str.strip() != "", "Samples")

    # Drop empty plate/well columns only if zero files had them
    if (df["plate"] == "").all():
        df = df.drop(columns=["plate"])
    if (df["well"] == "").all():
        df = df.drop(columns=["well"])

    df.to_csv(out_path, index=False)
    # Verify round-trip readability with Agentflow's strict reader
    read_samples(out_path)
    return df
