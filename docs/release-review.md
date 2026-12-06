# Public release review

License for original Agentflow code: [MIT](../LICENSE). Author and maintainer:
Becca Carlson. This designation excludes bundled third-party components.
The top-level license excludes bundled third-party components; preserve their
licenses and copyright notices unchanged.

## Current status

The repository is public. Package version `1.0.0` is prepared on `main`
(see [CHANGELOG.md](../CHANGELOG.md)). The previous public release, Agentflow
v0.10.0 (commit `19863da`), was released on GitHub on 2026-10-28 and archived on
Zenodo:

- Concept DOI (all versions): [10.5281/zenodo.23718421](https://doi.org/10.5281/zenodo.23718421)
- Version DOI (v0.10.0): [10.5281/zenodo.23718422](https://doi.org/10.5281/zenodo.23718422)

Zenodo archives are permanent. This document records packaging scope, resolved
provenance, and automated checks, not legal advice.

## Resolved release items

- **Legacy biexponential lookup-table provenance (Resolved 2026-12-06):**
  The upstream FlowKit `_models/transforms/_wsp_transforms.py` port referencing
  `cytolib` / legacy TreeStar Java code has been removed and replaced with a
  clean-room implementation backed by BSD-3-Clause `flowutils.transforms.logicle_inverse`
  (Parks, Roederer & Moore, 2006). Regression tests in `tests/test_vendor.py`
  verify monotonic round-trip behavior and assert that no cytolib/TreeStar code
  or attribution remains in `_wsp_transforms.py`.

## Ongoing maintenance & packaging invariants

- Keep the three bundled ISAC XSD schemas unchanged under their embedded terms
  (verified byte-for-byte by `tests/test_vendor.py`). Their distribution
  permission permits free-of-charge distribution and read-only usage, and
  reserves modification rights.
- Keep bundled fonts (`Manrope`, `Playfair Display`) under their SIL Open Font
  License 1.1 and copyright notices (verified by `scripts/check_release_contents.py`).
- Enforce deterministic sdist packaging via `[tool.hatch.build.targets.sdist]`
  `only-include`, release-content scans (`scripts/check_release_contents.py`),
  Gitleaks history/archive scans, 7-day PyPI dependency quarantine
  (`scripts/check_dependency_age.py`), and module size guards
  (`scripts/check_file_sizes.py`).
- Note on Git history: older commits in Git history prior to 2026-12-06 retain
  historical upstream FlowKit files and third-party product identifiers; current
  source trees, wheels, and sdists contain only the resolved code and neutral
  first-party presentation.


## MVP candidate checks (2026-09-12)

Candidate revision: `4dc985d` (development branch; no public release).

- All 106 tests passed locally; Python 3.11/3.12, package and desktop CI passed.
- Wheel built from the source distribution and installed in an isolated Python
  3.12 environment. Headless smoke checks covered XML resources, Gating-ML
  round trips, bundled notices/fonts, and absence of a Qt dependency.
- Installed-wheel synthetic demo and three-sample batch run completed.
- Built wheel contains no FCS, workspace, CSV, Parquet or environment files.
- Gitleaks 8.30.1 scanned 37 reachable commits with no findings. PR title/body
  scan also passed. This is automated secret detection, not a guarantee that
  all historical narrative or hosting logs are suitable for public disclosure.
- No GitHub releases or uploaded Actions artifacts existed at inspection.

A private GitHub evaluation release v0.7.0 was subsequently created. That
immutable release predates the original-code MIT license addition. Its files and
tag have not been replaced.

These checks are a historical record of the 2026-09-12 candidate, not of
later releases. As of 2026-12-06, the legacy biexponential provenance item is
resolved, full Linux and macOS desktop + headless suites pass in CI (250+ tests),
and representative CytoFLEX S multi-dye cell data were cross-checked for `gMFI`
and size-matched slope compensation parity.
