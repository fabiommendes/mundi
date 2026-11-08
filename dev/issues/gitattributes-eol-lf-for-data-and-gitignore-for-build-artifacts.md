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

# gitattributes eol=lf for data and gitignore for build artifacts

Implements ADR 0004 (B5: `eol=lf`) and ADR 0001 (standing order: `.gitignore` covers build artifacts and downloaded sources).

Independent of the other M0 issues.

## Scope

- `.gitattributes`:
  ```
  packages/**/data/**/*.csv text eol=lf
  packages/**/data/**/*.toml text eol=lf
  *.schema.toml text eol=lf
  ```
- `.gitignore` additions:
  - built data: `packages/*/**/data.sqlite`, `*.sqlite.tmp`;
  - a repo-local sources cache, if someone sets `MUNDI_CACHE_DIR` inside the repo: `.cache/`;
  - `dist/`, `.venv/`, `.pytest_cache/`, `.ruff_cache/`.
  Keep the existing sandbox placeholder entries.

## Acceptance criteria

- `git check-attr eol packages/mundi-data-un/data/x.csv` reports `lf`.
- A `data.sqlite` created under `packages/mundi-spine/mundi_spine/` is ignored.
