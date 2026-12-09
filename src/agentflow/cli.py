"""CLI for headless screens and optional human gate review."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from . import __version__
from .batch import AnalysisCancelled, run_batch
from .compensation import control_diagnostics, estimate_controls, load_matrix, matrix_diagnostic, save_matrix
from .engine import build_strategy, evaluate, flowkit, load_recipe, prepare, validate
from .workflow import default_transform, inspect_sample, scaffold


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("-V", "--version", action="version", version=f"agentflow {__version__}")
    commands = result.add_subparsers(dest="command", required=True)
    commands.add_parser("gui", help="Open or import an analysis through the desktop launcher")
    summary = commands.add_parser(
        "sample-summary", help="Export per-sample fluorescence using sample-sheet labels/groups"
    )
    summary.add_argument("samples")
    summary.add_argument("--recipe", required=True)
    summary.add_argument("--population", default="root")
    summary.add_argument("--detector", required=True)
    summary.add_argument("--statistic", choices=["mean", "gmean", "median"], default="mean")
    summary.add_argument("--out", required=True)
    inspect = commands.add_parser("inspect", help="Show acquired detectors, marker names and compensation")
    inspect.add_argument("sample")
    init = commands.add_parser("init", help="Create a draft workflow and sample sheet")
    init.add_argument("sample")
    init.add_argument("--out", required=True)
    init.add_argument("--example", action="store_true", help="Mark every output DUMMY / EXAMPLE")
    init.add_argument("--compensation", choices=["none", "fcs"], default="fcs")
    init.add_argument("--matrix", help="Explicit matrix JSON/CSV/TSV overrides embedded compensation")
    for role in ("live", "gfp", "mscarlet", "cy5"):
        init.add_argument("--" + role, help="Acquired detector to assign explicitly")
    init.add_argument(
        "--marker",
        action="append",
        default=[],
        metavar="NAME=DETECTOR",
        help="Custom marker-to-detector assignment (repeatable, e.g. --marker ALFA=FL11-A --marker SPY=FL5-A)",
    )
    init.add_argument(
        "--unstained",
        help="Optional unstained/WT control FCS used to anchor draft fluorescence thresholds",
    )
    init.add_argument(
        "--anchor-percentile",
        type=float,
        default=99.5,
        help="Percentile on --unstained control used for draft marker cutoffs (default: 99.5)",
    )
    sheet = commands.add_parser(
        "sample-sheet", help="Draft a sample sheet from FCS files and optional agent annotations"
    )
    sheet.add_argument("folder")
    sheet.add_argument("--annotations", help="YAML/JSON sample annotations, optionally sourced from Notion")
    sheet.add_argument("--out", required=True)
    plate_sheet = commands.add_parser(
        "sheet", help="Build a plate- and well-aware samples.csv directly from an FCS folder"
    )
    plate_sheet.add_argument("folder", help="Directory containing .fcs files")
    plate_sheet.add_argument("--out", required=True, help="Output samples.csv path")
    plate_sheet.add_argument("--plate-map", help="Optional CSV/TSV with 'well' (and optional 'plate', 'condition', 'group') columns")
    plate_sheet.add_argument("--no-recursive", action="store_true", help="Only scan top-level directory")
    edit = commands.add_parser("edit", help="Open the full gate workflow or a named gate")
    edit.add_argument("sample", nargs="?", help="One FCS file; use --samples for a screen")
    edit.add_argument("--samples", help="Sample sheet CSV with group/color and optional compensation_path")
    edit.add_argument("--recipe", required=True)
    edit.add_argument("--gate")
    edit.add_argument("--x")
    edit.add_argument("--y")
    edit.add_argument("--parent", default="root")
    edit.add_argument("--kind", choices=["polygon", "ellipse", "rectangle", "range"], default="polygon")
    edit.add_argument("--compensation", choices=["none", "fcs"])
    run = commands.add_parser("run", help="Analyze every sample and write a report without opening a GUI")
    run.add_argument("samples")
    run.add_argument("--recipe", required=True)
    run.add_argument("--out", required=True)
    run.add_argument(
        "--workers", type=int, choices=range(1, 9), default=4, help="QC rendering processes (1–8; default 4)"
    )
    run.add_argument("--cache", help="Reuse verified identical runs from a local cache directory")
    run.add_argument("--no-plots", action="store_true", help="Skip per-sample QC plot rendering for faster iteration")
    run.add_argument("--no-events", action="store_true", help="Skip events.parquet export when only summary.csv is needed")
    run.add_argument("--progress", action="store_true", help="Emit per-sample JSON progress")
    run.add_argument("--cancel-file", help=argparse.SUPPRESS)
    screen = commands.add_parser(
        "screen", help="Summarize an analyzed screen by plate, controls and replicate"
    )
    screen.add_argument("run")
    screen.add_argument("--out", required=True)
    screen.add_argument("--gate", required=True)
    screen.add_argument("--metric", default="percent_parent")
    screen.add_argument("--min-events", type=int, default=100)
    screen.add_argument("--hit-threshold", type=float)
    check = commands.add_parser("validate", help="Validate a saved recipe")
    check.add_argument("recipe")
    tmpl = commands.add_parser(
        "import-template",
        help="Copy compatible gates from an existing recipe into a new unreviewed draft recipe",
    )
    tmpl.add_argument("source", help="Existing recipe (YAML or JSON) to copy gates from")
    tmpl.add_argument("--sample", required=True, help="Representative FCS file whose detectors are checked")
    tmpl.add_argument("--out", required=True, help="Destination recipe path (YAML or JSON); must not exist")
    tmpl.add_argument(
        "--compensation",
        choices=["none", "fcs", "copy"],
        default="none",
        help="Compensation mode for the new recipe (default: none; 'copy' keeps source compensation)",
    )
    export = commands.add_parser("export-gml", help="Export gates, transforms and resolved compensation")
    export.add_argument("sample")
    export.add_argument("--recipe", required=True)
    export.add_argument("--out", required=True)
    export_scope = export.add_mutually_exclusive_group()
    export_scope.add_argument("--sample-id", help="Resolve this sample ID’s gate exceptions")
    export_scope.add_argument("--shared-template", action="store_true", help="Explicitly export shared gates")
    comp = commands.add_parser("compensation", help="Import or estimate a labelled spillover matrix")
    sub = comp.add_subparsers(dest="operation", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("matrix")
    imp.add_argument("--out", required=True)
    est = sub.add_parser("estimate")
    est.add_argument("controls")
    est.add_argument("--out", required=True)
    demo = commands.add_parser("demo", help="Generate a fully synthetic multi-channel screen and controls")
    demo.add_argument("--out", required=True)
    commands.add_parser("schema", help="Print the JSON Schema for Agentflow gating recipes")
    diff_cmd = commands.add_parser("diff", help="Summarize analytical and review differences between two recipes")
    diff_cmd.add_argument("old_recipe", help="Baseline recipe (YAML or JSON)")
    diff_cmd.add_argument("new_recipe", help="Updated recipe (YAML or JSON)")
    diff_cmd.add_argument("--sample", help="Optional FCS file to compute per-gate event count deltas")
    diff_cmd.add_argument("--json", action="store_true", dest="as_json", help="Emit machine-readable JSON")
    return result


def open_editor(args):
    if bool(args.sample) == bool(args.samples):
        raise ValueError("Provide either one FCS sample or --samples samples.csv")
    from .samples import read_samples

    records = (
        read_samples(args.samples)
        if args.samples
        else [
            {
                "sample_id": Path(args.sample).name,
                "fcs_path": str(Path(args.sample).resolve()),
                "group": "Sample",
                "color": "#922038",
            }
        ]
    )
    sample_path = records[0]["fcs_path"]
    path = Path(args.recipe)
    if path.exists():
        recipe = load_recipe(path)
        if args.compensation and args.compensation != recipe["compensation"]["mode"]:
            raise ValueError("Existing recipe controls compensation; use the matrix loader in the editor")
    else:
        if not args.compensation or not args.gate:
            raise ValueError("Use init first, or provide --gate and --compensation for a new recipe")
        recipe = {"version": 1, "compensation": {"mode": args.compensation}, "transforms": {}, "gates": []}
    found = next((g for g in recipe["gates"] if g["name"] == args.gate), None)
    pending = {p["name"] for p in recipe.get("pending_gates", [])}
    if args.gate and not found and args.gate not in pending:
        if not args.x or (args.kind != "range" and not args.y):
            raise ValueError("New gates need --x and, for 2D gates, --y")
        channels = [args.x] if args.kind == "range" else [args.x, args.y]
        for channel in channels:
            recipe["transforms"].setdefault(
                channel, default_transform(flowkit().Sample(str(sample_path)), channel)
            )
        prepared = prepare(sample_path, recipe)
        masks = evaluate(prepared, recipe)
        if args.parent not in masks or not masks[args.parent].any():
            raise ValueError("Parent must exist and contain events")
        low, high = np.quantile(prepared.transformed.loc[masks[args.parent], channels], [0.05, 0.95], axis=0)
        gate = {
            "name": args.gate,
            "parent": args.parent,
            "kind": args.kind,
            "channels": channels,
            "reviewed": False,
        }
        if args.kind == "polygon":
            gate["vertices"] = [low.tolist(), [high[0], low[1]], high.tolist(), [low[0], high[1]]]
        elif args.kind == "ellipse":
            from .ellipse import ellipse_from_bounds

            gate.update(ellipse_from_bounds([low[0], high[0], low[1], high[1]]))
        elif args.kind == "rectangle":
            gate["bounds"] = [low[0], high[0], low[1], high[1]]
        else:
            gate["bounds"] = [float(low[0]), float(high[0])]
        recipe["gates"].append(gate)
    validate(recipe)
    from .workbench import run_workbench

    saved = run_workbench(records, recipe, args.gate, path)
    print(json.dumps({"status": "saved" if saved else "cancelled", "recipe": str(path)}))
    return 0 if saved else 2


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "gui":
            from .launcher import run_launcher

            return run_launcher()
        elif args.command == "inspect":
            print(json.dumps(inspect_sample(args.sample), indent=2))
        elif args.command == "sample-sheet":
            from .sample_sheet import draft_sample_sheet

            rows = draft_sample_sheet(args.folder, args.out, args.annotations)
            print(json.dumps({"status": "draft", "samples": len(rows), "output": args.out}))
        elif args.command == "init":
            markers = {}
            for spec in args.marker:
                if "=" not in spec:
                    raise ValueError(f"Expected NAME=DETECTOR for --marker, got: {spec}")
                m_name, m_det = (part.strip() for part in spec.split("=", 1))
                if not m_name or not m_det:
                    raise ValueError(f"Expected NAME=DETECTOR for --marker, got: {spec}")
                markers[m_name] = m_det
            scaffold(
                args.sample,
                args.out,
                {r: getattr(args, r) for r in ("live", "gfp", "mscarlet", "cy5")},
                args.example,
                args.compensation,
                args.matrix,
                markers=markers or None,
                unstained_sample=args.unstained,
                anchor_percentile=args.anchor_percentile,
            )
            print(
                json.dumps({"status": "created", "output": args.out, "review": "draft gates require review"})
            )
        elif args.command == "run":
            if args.cache:
                from .cache import run_cached

                if args.progress or args.cancel_file or args.no_plots or args.no_events:
                    raise ValueError(
                        "Progress, cancellation, --no-plots, and --no-events require a fresh run, without --cache"
                    )
                run_cached(args.samples, args.recipe, args.out, args.cache, workers=args.workers)
            else:

                def progress(done, total):
                    print(json.dumps({"status": "progress", "processed": done, "total": total}), flush=True)

                run_batch(
                    args.samples,
                    args.recipe,
                    args.out,
                    workers=args.workers,
                    progress=progress if args.progress else None,
                    cancelled=Path(args.cancel_file).exists if args.cancel_file else None,
                    include_plots=not args.no_plots,
                    include_events=not args.no_events,
                )
        elif args.command == "sample-summary":
            from .sample_summary import signal_summary
            from .samples import SampleSession, read_samples

            records = read_samples(args.samples)
            signal_summary(
                records,
                SampleSession(records),
                load_recipe(args.recipe),
                args.population,
                args.detector,
                args.statistic,
            ).to_csv(args.out, index=False)
        elif args.command == "screen":
            from .screening import screen_report

            screen_report(args.run, args.out, args.gate, args.metric, args.min_events, args.hit_threshold)
            print(json.dumps({"status": "complete", "output": args.out}))
        elif args.command == "validate":
            load_recipe(args.recipe)
            print(json.dumps({"status": "valid"}))
        elif args.command == "import-template":
            from .recipes import save_recipe
            from .templates import import_gate_template

            dest = Path(args.out)
            if dest.exists():
                raise ValueError(f"Output recipe already exists: {dest}")
            source = load_recipe(args.source)
            sample = flowkit().Sample(str(args.sample))
            base = {
                "version": 1,
                "compensation": {"mode": "none" if args.compensation == "copy" else args.compensation},
                "transforms": {},
                "gates": [],
            }
            candidate, report = import_gate_template(
                base, source, sample, include_compensation=args.compensation == "copy"
            )
            save_recipe(dest, candidate)
            print(json.dumps({"status": "created", "output": str(dest), **report}))
        elif args.command == "edit":
            return open_editor(args)
        elif args.command == "export-gml":
            from .overrides import effective_recipe

            recipe = load_recipe(args.recipe)
            if recipe.get("sample_overrides") and not (args.sample_id or args.shared_template):
                raise ValueError("Recipe has sample exceptions; choose --sample-id or --shared-template")
            recipe = effective_recipe(recipe, args.sample_id)
            prepared = prepare(args.sample, recipe)
            with Path(args.out).open("xb") as handle:
                flowkit().export_gatingml(build_strategy(recipe, prepared.matrix), handle)
            print(json.dumps({"status": "exported", "output": args.out}))
        elif args.command == "compensation":
            spec = (
                load_matrix(args.matrix) if args.operation == "import" else estimate_controls(args.controls)
            )
            save_matrix(spec, args.out)
            if args.operation == "estimate":
                control_diagnostics(args.controls, spec, Path(args.out).with_suffix(".controls"))
            diagnostic = Path(args.out).with_suffix(".png")
            if not diagnostic.exists():
                matrix_diagnostic(spec, diagnostic)
            print(
                json.dumps(
                    {
                        "status": "saved",
                        "output": args.out,
                        "review": "inspect controls and matrix before use",
                    }
                )
            )
        elif args.command == "demo":
            from .demo import make_demo

            make_demo(args.out)
            print(json.dumps({"status": "created", "output": args.out, "is_example": True}))
        elif args.command == "schema":
            from .schema import recipe_json_schema

            print(json.dumps(recipe_json_schema(), indent=2))
        elif args.command == "diff":
            from .recipe_diff import diff_recipes, format_recipe_diff

            report = diff_recipes(
                load_recipe(args.old_recipe),
                load_recipe(args.new_recipe),
                sample_path=args.sample,
            )
            print(json.dumps(report, indent=2) if args.as_json else format_recipe_diff(report))
        elif args.command == "sheet":
            from .sheet_builder import build_sample_sheet

            df = build_sample_sheet(
                args.folder,
                args.out,
                plate_map=args.plate_map,
                recursive=not args.no_recursive,
            )
            print(json.dumps({"status": "created", "output": args.out, "samples": len(df)}))
    except AnalysisCancelled as error:
        print(json.dumps({"status": "cancelled", "message": str(error)}), file=sys.stderr)
        return 2
    except (
        ValueError,
        KeyError,
        OSError,
        ImportError,
        TypeError,
        IndexError,
        np.linalg.LinAlgError,
    ) as error:
        print(json.dumps({"status": "error", "message": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
