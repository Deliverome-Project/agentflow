# Multi-sample screening workflow

Agentflow keeps one shared gate recipe for the samples opened together. Color
classes are experimental groups; changing the color filter does not change which
samples receive the recipe. Use a separate recipe/sample sheet for incompatible
panels or a distinct gating strategy. Per-sample gate exceptions are not yet a
workspace feature. Explicit per-sample compensation matrices are supported.

## Inputs

```csv
sample_id,fcs_path,group,color,plate,well,biological_replicate,control_role,compensation_path
vehicle-1,data/vehicle.fcs,Vehicle,#3d6b60,P1,A01,1,negative,matrices/day1.csv
positive-1,data/positive.fcs,Positive,#922038,P1,A02,1,positive,matrices/day1.csv
treatment-1,data/treatment.fcs,Treatment,#5848a8,P1,A03,1,sample,matrices/day1.csv
```

`sample_id` and `fcs_path` are required. `group` falls back to `condition`, then
“All samples.” `color` is optional; assignments are deterministic and conflicts
within a group fail. File paths resolve relative to the sample sheet. All other
metadata is retained. `compensation_path`, when supplied, overrides the recipe's
matrix for that sample; otherwise the recipe's none/FCS/imported mode applies.
Resolved matrices, their source hashes, and per-sample signal spaces are recorded.

```bash
agentflow edit --samples samples.csv --recipe recipe.json
agentflow run samples.csv --recipe recipe.json --out runs/01 --cache .agentflow-cache
agentflow screen runs/01 --gate gfp --metric percent_parent --out screens/01
```

## Review in the desktop workbench

- Choose a sample, group filter and optional overlay. Sample selection keeps the
  same population selected; edits apply to the entire sample sheet.
- The **All populations** gallery shows the hierarchy simultaneously, with detector
  names and counts. Click a plot to edit that population. Gates sharing the same
  parent and detector pair also appear together on the main plot; click a boundary
  to select it. **New subpopulation…** defaults to **Choose in plot**: name the
  population and choose its parent/detectors first. It has **no count or boundary**
  until drawn. You can save unfinished populations, but must draw or delete them
  before analysis or GatingML export. This upgrades the recipe to version 2,
  which older builds reject explicitly. Use **Gate type**
  above the plot to choose rectangle, polygon or range afterward, including while
  drawing an unfinished polygon. The name, children and references stay intact.
  An explicit range, polygon or AND/OR combination is also available in the dialog.
  **Polygon…** provides a direct shortcut:
  choose a name, parent and two detectors, then click vertices in the plot and
  double-click or click the first vertex to finish. The completed vertices are
  saved exactly in the recipe/YAML. Escape cancels the current drawing; it restores
  an existing gate's completed boundary or leaves a new population uncounted.
  **Add point**, then a plot click, inserts a vertex on the nearest edge (including
  the closing edge); Ctrl+click remains a shortcut. Drag points to reshape, or
  right-click a point to remove it. **Redraw** starts a replacement polygon;
  counts keep the previous completed boundary until the new polygon closes.
  **Undo** restores geometry and gate types, including sample exceptions.
  Polygon editing uses gating coordinates; equivalent linear axes remain editable.
  Add point/Redraw return display previews to the recipe's gating axes.
- Gate type is shared across samples: switch to **All samples** to change it.
  Existing per-sample boundaries are converted individually, and affected gates,
  descendants and Boolean dependents require review. Polygon → rectangle uses
  its bounding box; → range retains only the X interval. Range → 2D asks for a
  second detector, initializing Y and open X endpoints from the current parent's
  10th–90th percentiles. These are draft choices, not biological thresholds.
  Conversion can change membership, including events on polygon/rectangle edges;
  inspect counts before review. FlowKit still computes all-event membership.
  Boolean and ratio populations keep their dedicated editors.
- The window opens within the available desktop area. Drag the divider between
  the editable plot and gallery, or select **Focus plot** for more plot width.
  Short windows use a compact plot; **Tools** beside Redraw opens drawing
  instructions, quadrants, comparisons, sample review and recovery actions.
  Supporting notes remain in the draft/review badge tooltip; remaining controls
  can be reached by scrolling the main panel.
  **Analysis** contains detector inspection, compensation calculation, pinned
  controls and resetting sample exceptions, alongside save/run/open actions.
- **Compare samples** shows the selected population across samples with common
  limits. The gallery is paginated at twelve samples/populations to bound canvas
  size. **Plate map** shows one plate per page; click a populated well to select
  its sample. Percent, count and median of the gate's first detector are available.
- **Detectors** lists every acquired PnN detector, its PnS marker annotation and any
  assigned dye role. Unknown mappings remain labelled as candidates.
- **Scatter** uses visible points with adjustable size and opacity. Scroll zooms
  around the pointer. The display uses a deterministic maximum of 20,000 points
  per sample; population counts always use all events.
- **Density** is a log-count hexbin plot using all parent events. In group overlays,
  density becomes colored contours so colors identify groups. Contours are levels
  at 10/30/60/85% of each smoothed density peak, not probability-content contours.
- One detector produces a histogram. Overlay bins are common across samples.
  Counts, unit area and percent-of-peak normalization are available. Each sample
  is normalized independently, avoiding event-count weighting of replicate curves.
- Axis tick labels and threshold entry use uncompensated/compensated **signal
  units**, not internal transformed coordinates. Recipes continue to store exact
  gating coordinates; rounded field text does not round an unchanged threshold.
- Linear, asinh and logicle display previews preserve gate counts. Ranges and
  rectangles can be adjusted in these monotonic display views. Polygons are
  editable on their recipe axes; alternative polygon views are inspection-only
  because transforming a polygon's vertices alone changes curved-edge semantics.
  **Use gating axes** restores editing. Preview asinh uses cofactor 150; preview
  logicle uses T=262144, W=0.5, M=4.5, A=0. Actual analysis transformations and their
  explicit parameters remain in the recipe. Histogram binning/normalization remains
  in recipe coordinates during an alternate-axis preview.
- Axes are fixed per detector, as in FlowJo, so a plot does not move when you
  flip between samples. The range comes from the detector and its transform,
  never from the events: linear scatter (FSC/SSC) spans 0 to the instrument
  range ($PnR); logicle fluorescence spans its full display range (about −111 to
  T = 262,144 by default). Recipe defaults already follow FlowJo: scatter linear,
  fluorescence logicle. **Axis ranges…** locks a detector's min/max (signal
  units) for every sample, or copies the current zoom. Scroll zoom carries across
  sample changes. **Fit axes to events** restores the old zoom-to-the-central-99%
  view. These are display settings: gates and counts are unchanged, and events
  outside the axes still count. Batch QC figures use the same axes.
- **Transform…** (beside Axis ranges, or **Analysis → Detector transforms…**)
  edits a detector's recipe transform, like FlowJo's Customize Axis: linear,
  biexponential (logicle T, W, M, A) or arcsinh (cofactor). W sets the width of
  the linear region around zero; raise it when compensated negatives pile up
  against the bottom of the axis. **Reset to FlowJo default** restores linear
  scatter or logicle T = $PnR, W = 0.5, M = 4.5, A = 0. The preview shows the
  selected population on the new axis with migrated gates and, per affected gate,
  the event count on the current sample before → after. Unlike a display preview,
  Apply changes the shared recipe for every sample and the batch run. Every gate
  on that detector, and every sample exception, is converted through raw signal
  (old inverse, then new forward), so it keeps the same signal boundaries. Range,
  rectangle and quadrant counts are unchanged because the transforms are
  monotonic. Polygon edges are subdivided so they follow the drawn edge to 1e-4
  of the polygon's extent; small count changes can remain and are shown before
  you apply. Affected gates, their descendants and Boolean dependents need review
  again. Undo restores the previous transform and gates. Transforms are shared:
  select **All samples** first. Ratio gates use raw signal and are not changed.
- Save stores plot preferences as well as gates; batch QC figures use these
  preferences. Close offers Save/Discard/Cancel for gate changes. Display-only
  preferences are saved when Save is selected.

Sample preparation uses a bounded in-memory cache. Optional `--cache` reuses a
complete identical headless run, keyed by input/recipe/matrix contents, implementation,
font assets and dependency versions. Cached artifacts are verified before reuse;
new runs still use new output directories. Changed recipes invalidate the run cache.
This is whole-run reuse, not a promise of partial per-gate disk recomputation.

## Plate summaries and hit review

`screen` produces `wells.csv`, `plates.csv`, `replicates.csv`, plate PNGs when well
positions are provided, and `screen.json` recording parameters and input hash.
Each plate is normalized as:

```
100 * (sample value - negative-control median)
    / (positive-control median - negative-control median)
```

Missing or indistinguishable controls yield missing normalized values. Z-prime
uses control means and sample standard deviations and is omitted with fewer than
two eligible wells per control class. There is no default hit cutoff; optional
`--hit-threshold` selects sample wells at/above an explicitly chosen percent-control
threshold. All results remain draft.

`--min-events` defaults to 100 as a configurable software QC threshold, not a
universal assay rule. For median signal endpoints it checks the gated population;
for count/percentage endpoints it checks parent event count, so a negative control
with zero positive events is not incorrectly rejected. This endpoint QC does not
replace reviewing compensation, acquisition and detector-range diagnostics in
`quality.csv`. Replicate summaries describe eligible wells within plate/group and
biological replicate when provided. They do not treat individual cells as independent
replicates, perform significance tests, or merge biological replicates silently.

Use separate `screen` calls for reporter expression, percent positive and viability.
Control definitions, meaningful effect sizes, toxic-well exclusions, batch correction,
dose-response fitting and statistical hit criteria require assay-specific decisions.

## Dummy live/dead playground

```bash
agentflow demo --out local-examples/screen-playground
agentflow edit --samples local-examples/screen-playground/workflow/samples.csv \
  --recipe local-examples/screen-playground/workflow/recipe.json --gate live
```

This generates three samples and four single-stain controls. All are synthetic.
Dummy viability is assigned to BV1-A; GFP to BL1-A; mScarlet to YL2-A; Cy5 to RL1-A.
The known simulated signal distributions use a dummy 5000-unit threshold for
interaction practice. The downloaded Attune file is not modified or assigned a
fictional measured viability channel.

## Design references

This [flow screening protocol](https://pubmed.ncbi.nlm.nih.gov/33778785/)
discusses control-based gating and expression/viability plate summaries.
Agentflow does not claim numerical equivalence to other cytometry software.

## Pinned reference samples

Choose **Pinned controls…** to keep one or more named samples overlaid while
stepping through test samples or filtering groups. Pinning does not pool events,
change gates or assign experimental control roles. Pinned traces retain their
group colors and have sample-specific legend labels. The active sample always
remains visible. Pin selections are saved in `display.pinned_samples` and support
undo/redo. The plate and comparison galleries continue to follow the group filter.

## Sample-specific gate exceptions

**Edit gates for → All samples** changes the shared template. **This sample only**
stores geometry and review exceptions under the selected sample's exact
`sample_id`. Counts and gallery boundaries use the effective gates for each sample;
CLI runs apply the same exceptions. The hierarchy, channels and transforms remain
shared. Newly created populations and compensation changes are shared operations.

A sample exception stays in place when shared gates change. Changes to a parent,
Boolean dependency or compensation invalidate affected review flags, including
sample-specific reviews. A gate with different sample geometry is read-only in
All samples mode: switch to This sample only, or choose **Reset selected exception**.
Reset restores shared geometry and marks the affected sample populations for review.
Geometry and review changes are saved together, with undo/redo and protection
against overwriting a recipe changed by another process. Per-sample exceptions are
also recorded in `run.json` alongside each input.

```json
"sample_overrides": {
  "sample-001": {
    "live": {"bounds": [null, 4.0], "reviewed": false}
  }
}
```

Recipe coordinates remain transformed coordinates; GUI threshold fields use signal
units. Sample IDs are exact identifiers, not filenames. Reusing an ID for unrelated
data also reuses its exceptions: keep IDs stable and unique across a study.

## Interactive compensation calculation

Choose **Calculate compensation…**. Assign each detector's single-stain FCS file,
or load an existing control configuration. Select a row to view its histogram;
click to place the negative maximum or positive minimum, or type exact raw values.
The two populations must be nonoverlapping and sufficiently populated. The graph
uses an asinh display to retain negative/near-zero signals; thresholds stay in raw units.

**Calculate & export review…** creates a new folder containing the exact control
configuration, draft matrix with hashes/counts/medians, matrix image and before/after
control plots. Failed calculations publish no partial folder. Inspect the diagnostic
plots before choosing **Apply draft matrix**; applying invalidates gate reviews.
Sample-sheet `compensation_path` assignments still take precedence over the shared
matrix. The original sample files are never modified.

To practice, load the synthetic demo's `controls.json`. The example has four
single-stain files and known spillover. The estimator uses the same-file median
method described in [compensation controls](compensation.md), including its
limitations. A configured uncompensated cleanup recipe is supported and its eligible
events appear in the preview. Drawing cleanup gates inside this dialog and separate
unstained negative files are not implemented yet.

## Checking a compensation matrix (N×N plots)

Choose **Analysis → Check compensation (N×N plots)…**. As in FlowJo's matrix
editor, each compensated detector is plotted against every later one (labelled
`Comp-<detector>`). **Preview sample** flips through samples; ← / → or Page Up /
Page Down step without the mouse, and the axes stay fixed. **Population** limits
the events (default: all events). The detectors button chooses a subset.
**Overlay uncompensated** draws the same events before compensation on top, in
coral: residual spillover shows as a diagonal or tilted compensated population,
and the overlay shows how far the matrix moved each population.

Each sample is shown with its own assigned matrix (sample-sheet
`compensation_path` assignments included). A sample with no compensation shows
uncompensated detectors and disables the overlay; the view never infers a matrix.
Up to 5,000 events per sample are drawn.

### Editing spillover in the N×N view

Below the plots, the spillover table shows the shared recipe matrix in percent:
the row dye as measured in the column detector (BL1-A → YL2-A = 8.000 means 8% of
the BL1 dye's signal appears in YL2-A). The diagonal is fixed at 100%. As in
FlowJo's matrix editor:

- Type a value in a cell, or drag a population on a plot. On `Comp-Y` against
  `Comp-X`, dragging down raises X → Y (more X signal subtracted from Y);
  dragging left raises Y → X. A whole-axis drag changes the value by 10
  percentage points. Short drags are ignored.
- The plots redraw at once with the draft. FlowKit applies the draft matrix to
  the raw events, the same code that applies an assigned matrix; the figure says
  **DRAFT spillover · not applied** and edited cells are shaded, with the assigned
  value in their tooltip.
- **Undo edit** (or Ctrl/⌘+Z) steps back one edit; **Reset to assigned matrix**
  returns to the matrix in the recipe, and Undo can bring the edits back.
- Population membership in the draft still comes from the assigned matrix. Gates
  are re-evaluated only once you apply.

Editing needs an explicit matrix in the recipe (from **Calculate compensation…**
or an imported file). With `fcs` or `none` compensation, the table stays empty
and nothing is inferred.

Samples with their own sample-sheet `compensation_path` keep that file. Previewing
one shows its assigned matrix, never the draft, and the note under the table lists
those samples. To change their matrix, edit the file assigned in the sample sheet.

**Apply edited matrix…** is a separate step. It lists every changed value and the
samples that keep their own matrix, and then asks for a new JSON file (by default
`compensation-edited-<date>-<time>.json` next to the recipe). Agentflow refuses
to write over an existing file, so the assigned matrix and its file stay as they
were. The new file and the recipe record the edit under `edit`: the fingerprint
of the matrix it started from (`base_sha256`), each change (`source`, `target`,
`from`, `to` as fractions), the original estimate's control evidence
(`base_estimation`) and `reviewed: false`. The recipe copy also records the new
file's path and SHA-256. Applying goes through the same step as the wizard's
**Apply draft matrix**: the shared recipe matrix is replaced, every gate review
is reset, and Undo in the main window reverts it. Save the analysis to keep it.

Manual edits are a judgement on the plots, not an estimate. Prefer re-estimating
from single-stain controls when they are available, and say in the record why a
value was changed.

## Population hierarchy and guided review

The left sidebar is a collapsible tree reflecting actual parent/child gates.
Selecting a nested population expands its ancestors. Hover a row for detector names,
its denominator and percentage, and shared/exception review details. Renaming or
creating populations continues to use the saved recipe; the tree is a view of it.

Choose **Ancestry** in the gallery to show the selected population and its upstream
chain in order. Click a thumbnail to select that population, or **↑ Parent** to
move upstream. Boolean populations show their parent chain; their additional logical
references are not represented as extra ancestry branches.

The **‹ / ›** sample buttons follow the selected comparison group without wrapping
at its ends. They preserve pending valid threshold edits before switching; invalid
thresholds block navigation. **Next draft →** skips reviewed populations in the
current sample and cycles to the next draft or unassigned role. It does not mark
anything reviewed automatically. Use **Review & next** when approving a gate.

**Focus plot** hides the right-hand gallery to give the editable plot more room.
Turn it off to restore the gallery. The focus setting and gallery mode are saved
with other display preferences; neither changes population membership.

## Open, import, save and rerun in the desktop

Start with `agentflow gui`. **Open analysis folder** loads `recipe.json` and
`samples.csv`; **Choose recipe and sample sheet** supports files stored separately.
The launcher checks referenced FCS paths and reports errors before opening the
editor. This is a JSON recipe/sample-sheet workflow, not the proposed YAML
workspace implementation.

**Import FCS files** creates a new analysis folder without copying or changing the
source FCS files. Choose a new folder name and explicitly select embedded
compensation or uncompensated analysis. Duplicate sample stems and incompatible
inputs fail without publishing a partial analysis folder. Draft scatter and
singlet gates use the first sample; review them across the full sample set and
assign fluorescence detectors explicitly after opening. Import currently requires
FSC-A and SSC-A. Use the sample sheet for group colors, plate/well and control roles.

Inside the workbench, the **Analysis** menu opens another analysis, saves without
closing, or saves and runs all samples. **Save and run all samples** writes the
current recipe, asks for a results location, and creates a new `run-NNN` directory.
The existing CLI executes in a separate process; edits are disabled while it runs.
The generated HTML report opens when complete. Failures restore the editor and
show the error. Runs cannot currently be cancelled in the GUI. The exported
`samples.csv` captures the loaded sample metadata; changes to the original sheet
require reopening the analysis.

Later edits after saving become unsaved again and trigger the normal close prompt.
**Save & close** remains available. The analysis folder can be reopened through
the launcher, and the same recipe/sample sheet can be rerun through the CLI.

Plot appearance settings are collapsed by default, and the central panel scrolls
when needed so plots retain readable axes. Narrow galleries use one column.
**New population** defaults to a child of the selected population; choose Sibling
or Choose parent explicitly for another relationship. New populations are shared
recipe operations even when sample-only geometry editing is selected.

After calculating compensation, **Review before / after** opens the exported
control diagnostics inside the app. Select a detector to switch controls; scroll
for the full-resolution image. Applying the draft matrix is still a separate action.


## Navigation, recovery and review tools

- Click a detector axis label to choose a different **display** detector. This
  changes the view only: existing gate channels, geometry and counts stay fixed.
  Editing is disabled on alternate detector views; **Tools → Return to gating
  axes** restores the editable view. Double-click a population in the tree or
  its completed plot to explore that population. Click a breadcrumb to return to
  an ancestor. The sample selector searches names, groups, conditions, plates and
  wells; switching samples retains the current plot limits.
- The plot badge states both review status and edit scope, including in compact
  windows. Changes show before/after counts when membership changes. Undo names
  the action, including added/removed polygon points.
- Completed transactions and valid typed thresholds write a local
  `<recipe>.recovery.json` copy without overwriting the saved recipe. On reopening,
  the status message announces available recovery. **Tools → Recover unsaved
  changes** restores it; saving is blocked until an existing recovery copy is
  recovered or explicitly discarded. A changed saved-file fingerprint blocks
  recovery and saving. Invalid partial threshold text and in-progress polygon
  vertices are not recoverable; completed boundaries and named unfinished
  populations are. Autosave failures are shown explicitly.
- **Save checkpoint** writes a named recipe into `<recipe>.checkpoints/`; duplicate
  names are rejected. **Restore checkpoint** is undoable. Checkpoints include
  gates, transforms, compensation definitions and sample exceptions; they do not
  copy FCS data or make an experimental review claim. Recovery/checkpoint files
  are ignored by Git. Save the recipe explicitly before running analysis.

## Direct-on-plot drawing, linked − / + splits and templates

- **+ Draw** (top bar, shortcut `N`) opens an inline drawing bar directly above the
  canvas without a multi-field modal. Pick **Polygon**, **Rectangle**,
  **Threshold ≥ (positive)**, **Threshold ≤ (negative)** or **Split − / + (linked pair)**,
  choose any acquired X/Y detectors (transforms are added lazily with FlowJo defaults),
  flip samples if needed to check controls, and draw directly on the parent events.
  Press `Escape` to cancel.
- **Split − / +** creates two linked native FlowKit `range` gates (`<name>-` and
  `<name>+`, with `split_group: <name>`) sharing one finite threshold: `[None, x]`
  (`< x`) and `[x, None]` (`≥ x`). Because both compile to native FlowKit range
  dimensions, the pair forms a disjoint, exhaustive partition of the parent with no
  gap and no clipped bright tail. Dragging either gate's threshold line (or editing
  its signal-unit value) moves both halves together atomically; deleting one deletes
  the pair; `Transform…` migrates both halves together through raw signal.
- On a 1D `range` gate shown as a 2D scatter, clicking the Y axis label switches the
  display Y detector (for example `SSC-A` → `FSC-A`) while keeping the vertical
  threshold editable.
- **Shortcuts and 1-click actions:** `‹`/`›` (or `[`/`]`, `←`/`→`) step samples;
  `Ctrl+↑`/`Ctrl+↓` step populations; `R` marks reviewed and advances; `P` pins or
  unpins the active sample as a reference overlay; `F` toggles **Focus plot**;
  `F2` renames the selected population; **Review all** in the sidebar marks all gates
  in the active scope reviewed in one undoable step, and clicking **Save & close**
  while unreviewed gates remain prompts to either mark them reviewed or save as Draft.
- **All populations** is the default overview mode, avoiding full-plate FCS scans on
  open; **Compare samples** prepares only the visible 4-sample page when fixed axes
  are active. Both the population sidebar and overview panel are resizable.
- **Import gates from recipe…** (**Analysis** menu, **Import FCS files…** starting
  template option, or CLI `agentflow import-template <source> --sample <fcs> --out <draft.yaml>`)
  copies compatible gates and transforms from an existing recipe, explicitly lists any
  gates skipped for missing detectors, clears sample overrides, and resets every imported
  gate to `reviewed: false`.
- **Switch recipe in folder** (**Analysis** menu) lists sibling `gates*.yaml` / `recipe*.json`
  files in the same experiment folder for 1-click switching across cell-line recipes.
- **Custom panels in `agentflow init`:** pass repeatable `--marker NAME=DETECTOR`
  flags (for example `--marker live=FL1-A --marker ALFA=FL11-A --marker SPY=FL5-A`)
  instead of relying on the default GFP/mScarlet/Cy5 placeholders. Pass
  `--unstained <control.fcs>` (and optional `--anchor-percentile 99.5`) to seed draft
  fluorescence thresholds from an unstained/WT control well.
- **Plate- and well-aware sample sheets:** run
  `agentflow sheet <fcs_dir> --out samples.csv [--plate-map map.csv]` to infer `plate`
  and `well` (`A01`–`P24`) from filenames/subfolders, merge a plate-map CSV/TSV, and sort
  deterministically by plate and well. Launcher **Import FCS files…** also populates
  `plate` and `well` automatically when detected.
- **Control-anchored thresholds & fast navigation:** use **Anchor to control…** in the
  Quick Draw bar or threshold bounds bar to place a cutoff or linked `− / +` split at a
  chosen percentile (e.g. `99.5%`) of any control sample. Press **Ctrl+K** (or click
  **Find**) to fuzzy-search across `sample_id`, `well`, `plate`, `condition`, and `group`.
- **Geometric mean (`gMFI`), offset histograms & 1-click plot export:** `summary.csv`
  includes `gmean_signal:<detector>` alongside `mean_signal` and `median_signal`; desktop
  **Sample MFI**, **Plate map**, and `agentflow sample-summary --statistic gmean` all
  support `gMFI`. Choose **Overview → Offset histograms** for mode-normalized (`% of peak`)
  stacked comparison traces with pinned control overlays, and use **Export…** to save
  300-DPI PNG, SVG, or PDF figures directly.
- **Separate unstained compensation & size-matched slope:** `estimate_controls` and the
  Compensation wizard accept a separate `unstained_fcs` (or per-control `negative_fcs`)
  plus optional `estimator: "slope"` (FSC/SSC size-matched quantile-binned slope for dim
  cell controls) alongside `"median"`. **Comp → Import matrix from recipe…** reuses a
  validated matrix from a prior recipe.
- **Fast iterative batch runs:** pass `--no-plots` and/or `--no-events` to
  `agentflow run` when regenerating `summary.csv` and `quality.csv` across large screens.
- **Open analysis folder…** in the launcher auto-detects `gates.{yaml,yml,json}` as
  well as `recipe.{yaml,yml,json}` and remembers recently opened analyses.

## Linked quadrants and control comparison

**Tools → Quadrants…** creates four linked children of the selected population.
Choose two detectors and enter thresholds in **signal units** (matching the plot labels), based
on known controls. FlowKit transforms convert these values to stored recipe coordinates.
No biological cutoff or control role is inferred. Selecting
any quadrant and reopening the tool edits all four thresholds together; sample
scope produces four linked exceptions. Deleting one member deletes its group
and dependent populations with the existing confirmation/Undo workflow.

Quadrants compile into four native FlowKit RectangleGates with unbounded outer
edges. Each threshold belongs to its positive side (minimum inclusive, maximum
exclusive). Tests check a disjoint, exhaustive partition of all parent events,
including exact-threshold events. There is no separate GUI membership calculation.
Review status is invalidated after threshold changes; linked edits are atomic.

**Compare with control…** shows the selected sample and a user-chosen reference
side by side with linked pan/zoom and common limits. Pin the reference to retain
it across sample changes; save to retain the choice. Each sample uses its own
explicit compensation and gate exceptions. Density colors are independently
scaled per plot; compare positions and counts, not absolute colors.
**Highlight population on parent…** colors the selected population over its
parent's events using native membership masks. Both tools are read-only.

## Sample review queue

**Tools → Browse and review samples…** lists sample/condition/plate/well metadata,
small parent-event previews, selected-population counts, whole-recipe review
status and descriptive QC flags. Search matches metadata and flags. Choose
**Needs review or QC attention** or **Next needing attention**, then double-click
or open a row to edit that sample. Failed inputs remain visible with their error.

Flags cover low counts (default 100, adjustable for this review session), empty
parents, upper-range events, backward time, uncompensated data and identity
matrices. These are prompts for inspection, not automatic exclusions or assay
acceptance criteria. The queue does not claim to detect all acquisition defects.
Unfinished populations show no count. Previews sample up to 250 parent events
and scale independently; open a sample for labeled axes and precise inspection.
Loading proceeds one sample at a time and can pause between samples. An individual
FCS preparation/gating operation still runs to completion before pause takes effect.

Verification uses synthetic fixtures. Representative lab controls and comparisons
against an agreed reference analysis remain necessary before claiming scientific
parity with FlowJo.
