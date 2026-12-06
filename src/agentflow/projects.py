"""Create a conventional recipe/sample-sheet folder without modifying FCS inputs."""

import shutil
import tempfile
from pathlib import Path

import pandas as pd

from .engine import load_recipe, prepare, save_recipe
from .sheet_builder import parse_plate_well
from .templates import import_gate_template
from .workflow import scaffold


def create_project(files, output, compensation, example=False, template_recipe=None):
    files = [Path(path).resolve() for path in files]
    if not files or len({p.stem for p in files}) != len(files):
        raise ValueError("Choose FCS files with unique sample names")
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("Choose a new analysis folder name")
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".agentflow-import-", dir=output.parent))
    try:
        recipe = scaffold(files[0], staging / "project", example=example, compensation=compensation)
        if template_recipe is not None:
            source = load_recipe(template_recipe)
            prepared_first = prepare(files[0], recipe)
            recipe, _ = import_gate_template(
                recipe, source, prepared_first.sample, include_compensation=False
            )
            save_recipe(staging / "project/recipe.json", recipe)
        for path in files:
            prepare(path, recipe)
        rows = []
        any_plate, any_well = False, False
        for p in files:
            plate, well = parse_plate_well(p)
            any_plate = any_plate or bool(plate)
            any_well = any_well or bool(well)
            rows.append({"sample_id": p.stem, "fcs_path": str(p), "group": "Samples", "plate": plate, "well": well})
        df = pd.DataFrame(rows)
        if not any_plate:
            df = df.drop(columns=["plate"])
        if not any_well:
            df = df.drop(columns=["well"])
        df.to_csv(staging / "project/samples.csv", index=False)
        (staging / "project").rename(output)
    finally:
        shutil.rmtree(staging)
    return output
