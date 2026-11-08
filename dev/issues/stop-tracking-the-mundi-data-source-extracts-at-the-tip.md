---
type: issue
status: completed
tags: [m0, tooling]
relatedTo: [0001-monorepo-layout-and-tooling-uv-workspace-hatchling-r2-check, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M0
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# Stop tracking the mundi-data source extracts at the tip

Implements coordinator ruling Q1 (a), recorded in ADR 0001: stop tracking the `mundi-data/` source extracts at the tip and keep the history.

Depends on: the issue "Move the 0.x core to legacy/".

## Scope

- `git rm` these source extracts:
  - `legacy/mundi-0x/mundi-data/data/BR/demography/age-distribution.csv.gz`
  - `BR/healthcare/cnes.csv`
  - `BR/region/divisao-do-territorio-distritos.csv`
  - `BR/region/regionais-de-saude-macro.csv`
  - `XX/demography/age-distribution.csv.gz`
  - `XX/region/world-bank-summary.csv`
- Keep the `prepare.py` scripts and the two hand-made tables authored by the project, `XX/region/continents.csv` and `countries-to-continents.csv`. They are not upstream extracts.
- Add a `README` line in `legacy/mundi-0x/mundi-data/` saying the extracts live in git history before this commit (give the commit id).

## Acceptance criteria

- `git ls-files | grep -E '\.(csv|csv\.gz)$'` lists only the two hand-made tables.
- History is not rewritten.
