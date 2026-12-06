# Changelog

All notable changes to Agentflow are documented in this file.

## [1.0.0] - 2026-12-06

First stable public release of `agentflow-cytometry`.

### Added
- **Desktop gate workbench & UX overhaul:** warm visual theme, unified top bar and **Display** drawer, resizable population sidebar, 1-click **Pin** reference comparison, **Review all** + clickable unreviewed-gate indicator with save confirmation, keyboard shortcuts (`←`/`→`, `[`/`]`, `Ctrl+↑`/`↓`, `R`, `P`, `F`, `N`, `F2`, `Ctrl+K`), launcher recent analyses and starting template support, and sibling recipe switching.
- **Direct-on-plot gate authoring & reuse:** inline **+ Draw ▾** workflow for polygons, rectangles, thresholds, and linked **− / +** split pairs (`split_group`); editable Y-axis switching on 1D range gates; **Import gates from recipe…** / `agentflow import-template`; and custom `agentflow init --marker NAME=DETECTOR` assignments.
- **Native `gMFI` (geometric mean fluorescence intensity):** `gmean_signal:<detector>` in `summary.csv` and `SampleSession.metrics()`, `agentflow sample-summary --statistic gmean`, and desktop **Sample MFI** & **Plate map** views (matching CytExpert/FlowJo positive-event geometric mean).
- **Control-anchored thresholds:** `agentflow init --unstained <fcs> --anchor-percentile 99.5` and **Anchor to control…** in the desktop editor.
- **Compensation workflows for dim cell controls & reuse:** separate unstained control files, optional cleanup gates, FSC/SSC size-matched `slope` spillover estimator alongside `median`, **Comp → Import matrix from recipe…**, and live cleanup-gated unstained overlay + `p99.5` line in the Compensation Wizard.
- **Offset histograms & figure export:** stacked mode-normalized (`% of peak`) **Offset histograms** with pinned reference overlay, active gate cutoff display, and 1-click 300-DPI PNG/SVG/PDF export.
- **Multi-plate & screen scale tooling:** plate- and well-aware `agentflow sheet <fcs_dir> --out samples.csv [--plate-map map.csv]`, `Ctrl+K` fuzzy sample jump dialog, and `--no-plots` / `--no-events` flags on `agentflow run`.
- **Recipe inspection & CLI ergonomics:** `agentflow diff <old> <new> [--sample <fcs>] [--json]`, `agentflow schema` (Draft 2020-12 JSON Schema), `agentflow --version`, and `agentflow.__version__`.

### Changed & Fixed
- **Licensing provenance resolution:** replaced upstream FlowKit `_models/transforms/_wsp_transforms.py` lookup-table code referencing `cytolib` / legacy TreeStar Java code with a clean-room implementation backed by BSD-3-Clause `flowutils.transforms.logicle_inverse` (Parks, Roederer & Moore, 2006).
- **Modular architecture & CI guards:** decomposed desktop/workbench modules, added `scripts/check_file_sizes.py`, expanded Linux and macOS desktop CI to run the full test suite, enabled deterministic `[tool.hatch.build.targets.sdist]` `only-include`, eliminated duplicate PR/push CI runs, and added installed-wheel CLI smoke checks.
- **Pandas 3 / 4 compatibility:** resolved `Pandas4Warning` in vendored FlowKit `Sample` metadata handling.

## [0.10.0] - 2026-10-28

- First public GitHub & Zenodo-archived release (`doi:10.5281/zenodo.23718422`).
- Reproducible FlowKit-backed gating engine, CLI, sample sheets, Gating-ML export, compensation estimation, desktop editor, and supply-chain quarantine checks.

## [0.7.1] / [0.7.0] - 2026-09

- Early internal evaluation tags predating the public MIT release.
