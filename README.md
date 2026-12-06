# Agentflow

Agentflow is a Python toolkit for reproducible flow cytometry analysis, with a
command-line interface and an optional desktop gate editor. It is designed for
scientists running repeated experiments and screens, especially panels with a
few fluorescence channels and straightforward gating.

Define samples and conditions in a CSV sample sheet, review gates visually, and
save the analysis as YAML or JSON. The same configuration can be rerun from the
command line or Python, including by coding agents. A bundled, modified copy of
[FlowKit](https://github.com/whitews/FlowKit) provides the analysis engine.

> **Scientific validation note:** Generated draft gates are starting points for
> human review. Synthetic regression tests and representative instrument checks do
> not replace validating compensation, controls, and gating on your own instrument
> and assay. Pin a release tag or commit SHA for reproducible analyses.

## How to cite

Please cite **FlowKit (White et al., 2021)** when publishing papers, preprints,
or reports using Agentflow results, alongside Agentflow's version or commit.
FlowKit provides the underlying analysis engine:
[doi:10.3389/fimmu.2021.768541](https://doi.org/10.3389/fimmu.2021.768541).
To cite Agentflow itself, use the Zenodo concept DOI, which always resolves to
the latest archived version:
[doi:10.5281/zenodo.23718421](https://doi.org/10.5281/zenodo.23718421).
Each release also mints its own version DOI on Zenodo (for example, v0.10.0 is
[10.5281/zenodo.23718422](https://doi.org/10.5281/zenodo.23718422)).
See [scientific credits and methods wording](CREDITS.md) and
[CITATION.cff](CITATION.cff) for the full author list and reference.

## AI assistance disclosure

AI coding assistants have been used to help write this package's code and
documentation. This is a disclosure about this package's development, not a
claim about how the upstream software was written. A complete historical
inventory of AI tools, model versions, and per-file contributions is not
maintained. The human maintainer remains responsible for release decisions
and scientific claims; AI assistance does not establish correctness or imply
that every contribution has received independent human review.

Validation uses synthetic fixtures and regression tests around the bundled
FlowKit 1.3.2 engine. These checks do not establish validation for every instrument,
control, or assay; see [current validation limits](docs/compensation-audit.md).

## What you can do

- Review and draw hierarchical polygon, rectangle, threshold, linked **− / +** split,
  quadrant, Boolean, and reporter-ratio gates directly on the live plot in an optional
  Qt/Matplotlib desktop workbench.
- Reuse gate templates across experiments (**Import gates from recipe…** /
  `agentflow import-template`), anchor thresholds to unstained/control percentiles
  (**Anchor to control…** / `agentflow init --unstained`), and apply shared gates with
  explicit sample-specific exceptions.
- Build plate- and well-aware sample sheets automatically from FCS folders
  (`agentflow sheet`), fuzzy-jump across hundreds of wells (`Ctrl+K`), and compare
  samples with density dots, scatter, contour, stacked mode-normalized **Offset histograms**,
  **Plate maps**, and **MFI / gMFI / Median** summaries with 1-click 300-DPI PNG/SVG/PDF export.
- Apply embedded or imported spillover matrices (including reusing a matrix from a prior
  recipe), or estimate spillover from single-stain controls with optional separate
  unstained wells, cleanup gates, and size-matched slope estimation for dim controls.
- Run headless batches (`agentflow run`, with `--no-plots` / `--no-events` for fast
  iteration), diff recipes (`agentflow diff`), inspect the JSON Schema (`agentflow schema`),
  export per-event Parquet and `summary.csv` (including `gmean_signal`), and exchange
  gates via Gating-ML.
- Preserve gate settings, input SHA-256 fingerprints, reported instrument metadata,
  and software provenance for review and reruns.

## Installation

Agentflow requires **Python 3.14+** and [uv](https://docs.astral.sh/uv/). The
distribution name is `agentflow-cytometry`; the Python import and CLI executable
are `agentflow` (unrelated to other packages named AgentFlow).

### Install into an existing Python project (recommended for reproducible analyses)

Pin a release tag or reviewed commit SHA and keep your `uv.lock`:

```sh
# Headless CLI & Python API (no Qt required)
uv add 'agentflow-cytometry @ git+https://github.com/Deliverome-Project/agentflow.git@v1.0.0'

# With the optional desktop gate editor (PySide6)
uv add 'agentflow-cytometry[gui] @ git+https://github.com/Deliverome-Project/agentflow.git@v1.0.0'
```

### Run from a source checkout

```sh
git clone https://github.com/Deliverome-Project/agentflow.git
cd agentflow
uv sync                 # headless CLI and Python library
uv sync --extra gui     # adds the desktop gate editor (PySide6)
uv run agentflow gui
```

### Platform notes

- **macOS:** Works out of the box with `uv sync --extra gui`.
- **Ubuntu / minimal Linux (desktop GUI only):** Install `libegl1`, `libopengl0`, and `libxkbcommon0`. Headless batch runs never require Qt or a display server.

## Try a synthetic experiment

The bundled demo generates three samples and four single-stain controls. All
files and suggested gates are labelled **DUMMY / EXAMPLE — NOT VALIDATED**; no
experimental data is needed.

```sh
uv run agentflow demo --out local-examples/synthetic
uv run agentflow run local-examples/synthetic/workflow/samples.csv \
  --recipe local-examples/synthetic/workflow/recipe.json \
  --out local-examples/synthetic/run-01
```

Open `local-examples/synthetic/run-01/report.html` to inspect the results. Plot images are embedded, so the HTML can be viewed on its own. Keep the complete
run folder to open linked tables, gates and provenance.

With the desktop extra installed, edit the same experiment:

```sh
uv run agentflow edit --samples local-examples/synthetic/workflow/samples.csv \
  --recipe local-examples/synthetic/workflow/recipe.json --gate live
```

The example hierarchy is scatter → singlets → live cells, with GFP, mScarlet and
Cy5 populations as parallel children of live cells. The viability stain and
reporter assignments are synthetic examples, not recommended detector mappings.
Save your edits, then rerun into a new output directory such as `run-02`.

## Analyze your own experiment

Start with `uv run agentflow inspect sample.fcs` to examine acquired detector
names, marker labels and embedded compensation. Use the desktop import workflow
or the [CLI walkthrough](docs/dummy-example.md) to create a draft recipe, then
review detector assignments, controls and gate boundaries for your experiment.

A sample sheet requires unique `sample_id` and `fcs_path` columns. Paths may be
relative to the sheet. Add `condition` and `group` for meaningful plot labels and
colors; plate maps require explicit `plate` and `well` columns. Other annotations,
such as dose and replicate, are retained as metadata. See the
[sample-sheet and screen workflow guide](docs/screen-workflow.md).

```sh
uv run agentflow sheet raw_fcs/ --out samples.csv --plate-map plate_map.csv
uv run agentflow init raw_fcs/01-Well-A1.fcs --out workflow --marker live=FL1-A --marker ALFA=FL11-A --unstained raw_fcs/01-Well-F5.fcs
uv run agentflow validate gates.yaml
uv run agentflow diff old_gates.yaml gates.yaml --sample raw_fcs/01-Well-A1.fcs
uv run agentflow run samples.csv --recipe gates.yaml --out runs/experiment-01
```

Pass `--no-plots` and/or `--no-events` to `agentflow run` for fast iterative
`summary.csv` and `quality.csv` regeneration on large multi-plate screens.
Run `uv run agentflow schema` to emit the JSON Schema (Draft 2020-12) for
gating recipes.

Batch QC rendering uses four processes by default; add `--workers 1` to reduce
memory use. Plate summaries cache exact all-event statistics separately from
event arrays, and the editor yields between samples while preparing a comparison.
See [performance measurements and reproducible benchmarks](docs/performance.md).

Source FCS files are not modified. Counts use all events, regardless of plot
subsampling or zoom. Event analysis/export proceeds one sample at a time, with
bounded parallel QC rendering;
missing channels and failed samples produce errors rather than silent omissions.
Completed runs use new output directories.

### Gates and display

New fluorescence assignments default to **logicle**, with the upper range taken
from the detector metadata. Scatter defaults to linear. Existing recipes retain
their explicit transforms; changing a display preview does not change gate
membership. **Transform…** edits a detector's recipe transform (for example
logicle W when negatives pile up at zero) and migrates its gates through raw
signal so they keep their boundaries; see the screen workflow guide. Histogram
gates default to bounded intervals.

The population gallery supports navigation between gates, **Compare samples**
uses a fixed 2×2 grid, and **Offset histograms** stacks mode-normalized (`% of peak`)
traces with optional pinned reference overlays and 1-click 300-DPI PNG/SVG/PDF
export. Fluorescence summaries show up to 30 samples per page, follow the selected
population, and support arithmetic mean (**MFI**), positive-event geometric mean
(**gMFI**, matching CytExpert/FlowJo), and **Median** — all computed before display
transforms, after compensation when applied. Replicate averaging and error bars
are not inferred automatically.

Editing a gate marks that gate reviewed; affected descendants need separate
review. **Review all** marks all populations in the current scope reviewed
(undoable), and saving with unreviewed gates offers a review confirmation prompt.
See [saved analyses and review state](docs/saved-analysis.md) for details.

### Editing gate shapes and names

Plots default to density-colored dots: blue is sparse and red is dense.
Threshold and linked **− / +** split gates open against a second detector (usually
SSC-A); open the **Display** drawer and choose **Histogram** for a one-dimensional
view, or click the Y-axis label to change the second detector without locking gate
edits. Counts always use every event. Axes and selectors show FCS stain names
alongside the original detector IDs, with configurable per-instrument channel
aliases (a CytoFLEX table is built in) as a fallback. See [channel names and MA900 metadata](docs/channel-labels.md)
and [96-well performance measurements](docs/performance.md).

In **Edit gate** mode, drag inside a rectangle or completed polygon to move the
whole gate; drag its handles to reshape it. For polygons, **Ctrl+click** inserts a
vertex on the nearest edge and right-clicking a vertex removes it. Use **+ Draw ▾**
(or press **N**) to draw a new polygon, rectangle, threshold, or linked **− / +**
split directly on the current parent plot without leaving the main canvas, or
choose **Analysis → Import gates from recipe…** (CLI: `agentflow import-template`)
to reuse gates from a prior experiment. Pan/Zoom mode and alternate-axis previews
do not edit gates; switch back to Edit gate and the gating axes first.

Select a population and press **F2** (or right-click it in the population tree /
choose **Analysis → Rename population…**) to rename it. Names are shared across
samples: choose **All samples** before renaming. Children, Boolean references and
sample-specific adjustments follow the new name; membership and review status are
preserved. Undo/Redo includes renames. **Save** writes the new name to the recipe;
previously exported results are unchanged until rerun.

### Compensation

Choose an embedded FCS matrix, import a labelled CSV/TSV/JSON spillover matrix
(or copy a validated matrix directly from a prior recipe), or calculate one from
single-stain controls — supporting both single-file negative/positive thresholds
and separate unstained control wells with optional cleanup gates and either
`median` or FSC/SSC size-matched `slope` estimation (for dim cell controls).
The control viewer overlays the cleanup-gated unstained distribution and `p99.5`
cutoff in logicle display with raw-signal thresholds; display transforms do not
change control selection or matrix estimates. Both CLI and desktop workflows are available:

```sh
uv run agentflow compensation import matrix.csv --out compensation.json
uv run agentflow compensation estimate controls.json --out estimated.json
```

The estimator uses differences in positive/negative medians (or FSC/SSC
size-matched linear slope for dim controls); it is not a spectral unmixing
workflow. Inspect control quality and before/after plots before applying
a matrix. An identity matrix applies no correction and does not establish that
compensation is adequate. Changing compensation invalidates gate review flags.
See [control configuration and matrix conventions](docs/compensation.md) and
[current validation limits](docs/compensation-audit.md).

## Outputs and reproducibility

| Output | Contents |
|---|---|
| `report.html` and figures | Gate-review plots, result tables and acquisition QC |
| `summary.csv` | Population counts, percentages, signal statistics and sample metadata |
| `events.parquet` | Individual events, metadata and population membership |
| `gates-*.gatingml.xml` | Per-sample gates, transforms and resolved compensation |
| `reproducibility.yaml` | Replayable recipe with software and input provenance |
| `run.json`, `recipe.json`, `samples.csv` | Execution record and configuration snapshots |

Keep the original FCS inputs, sample sheet, recipe and pinned environment.
Snapshots identify inputs but do not bundle them or recreate the environment.
Reported instrument fields are recorded as metadata, not independently verified
calibration; missing values remain unknown. Inspect raw acquisition keywords for
personal or sample identifiers before sharing outputs.

Desktop saves also write a `*.reproducibility.yaml` snapshot. Git installations
record their installation commit; checkouts record commit and dirty status.
Retain uncommitted source changes if you run from a dirty checkout. Wheels without
Git metadata record a version and source fingerprint instead of inventing a commit.

## Python and agent workflows

```python
from agentflow import analyze_sample, load_recipe
from agentflow.batch import run_batch

recipe = load_recipe("gates.yaml")
statistics = analyze_sample("sample.fcs", recipe)
run_batch("samples.csv", "gates.yaml", "runs/new-run")
```

Agents can inspect inputs, prepare sample sheets, validate recipes and run batches
through the same Python and CLI interfaces used by people. The desktop editor is
optional; it provides human review of the saved configuration. Gating-ML exports
mathematical gate definitions, while the recipe retains application settings and
review annotations. See the [recipe reference](docs/recipes.md) and
[architecture](docs/architecture.md).

## Development

Bug reports and reproducible examples are welcome. Use synthetic or appropriately
shareable data, and include your version (`agentflow --version`), command and
error output. See [CHANGELOG.md](CHANGELOG.md) for release history; current plans
are in the [roadmap](docs/roadmap.md) and
[workspace design](docs/design/workspace-workflows.md); proposed features there
are not necessarily implemented.

```sh
python3 scripts/check_file_sizes.py
uv run ruff check .
uv run pytest -q
uv build
```

## Author and licensing

Agentflow is created and maintained by **Becca Carlson**, its sole listed project
author. This designation applies to Agentflow, not its bundled dependencies.
FlowKit retains Scott White's copyright and its accompanying BSD 3-Clause license.
Fonts and standard XML schemas retain their own terms and copyright holders.
No upstream endorsement is implied. See [third-party notices](THIRD_PARTY_NOTICES.md).

Original Agentflow code and documentation are licensed under the
[MIT License](LICENSE), copyright 2026 Becca Carlson. This grant excludes
bundled third-party code, schemas and fonts, which retain their own licenses
and notices. See [release review](docs/release-review.md) for licensing
provenance resolution and packaging invariants.

Dependency quarantine, credential scanning, release-content guards, and desktop
CI are documented in [Security checks](docs/security-checks.md).
