---
type: issue
status: completed
tags: [m0, data]
relatedTo: [0001-monorepo-layout-and-tooling-uv-workspace-hatchling-r2-check]
kind: task
milestone: M0
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# Stop tracking raw data and pickles in the legacy packages at the tip

Found in review of the M0 branch. AGENTS.md and the human's rule 6 forbid raw data sources in git. Issue "Stop tracking the mundi-data source extracts" covered only `mundi-data/`. The legacy siblings under `packages/` still track about 18 MB of source extracts and pickled builds. Pickles are also unsafe to load and fragile across pandas versions (starting-point note).

Depends on: the issue "Move the 0.x core to legacy/".

## Scope

- `git rm` every tracked data file in the legacy siblings: `*.csv`, `*.csv.gz`, `*.pkl`, `*.pkl.gz`, `*.sqlite`, `*.xls`, and the JSON under `data/` or `databases/`. This covers `packages/mundi-demography`, `mundi-healthcare`, `mundi-ibge`, `mundi-wb` and `mundi-ztmp-2020`. Their code stays.
- Do not touch the workspace members (`mundi-spine`, `mundi-build`, `mundi-data-un`).
- Add one line to each affected package's README saying that its data files live in git history before this commit.
- History is not rewritten.

## Acceptance criteria

- `git ls-files packages | grep -E '\.(csv|gz|pkl|sqlite|xls)$'` lists nothing outside the workspace members.
- `r2 check` passes.
