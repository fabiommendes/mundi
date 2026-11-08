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

# CI workflow running the same check script

Implements ADR 0001 ("CI runs the same command on the floor and the newest Python").

Depends on: the issue "r2 check".

## Scope

- Delete `.github/workflows/pythonpackage.yml` (Python 3.6-3.8, flit, invoke).
- Add `.github/workflows/check.yml`:
  - on push and pull_request to `main`;
  - matrix Python `3.12` and `3.14`;
  - `astral-sh/setup-uv` with caching;
  - runs `sh scripts/check.sh`, the same script `r2 check` runs. CI does not need r2 installed.

## Acceptance criteria

- The workflow is valid YAML that references only `scripts/check.sh`.
- Running `act` is not required. Show the file in the report.
