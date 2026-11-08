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

# mundi-build and mundi-data-un package skeletons

Implements ADR 0001 (workspace members), ADR 0007 (`mundi-build` stays internal) and ADR 0008 (provider ids), skeletons only.

Depends on: the issue "uv workspace and core pyproject".

## Scope

- `packages/mundi-build/`:
  - hatchling, distribution `mundi-build`, `requires-python = ">=3.12"`;
  - the classifier `Private :: Do Not Upload`, so PyPI rejects an upload;
  - package `mundi_build/__init__.py` with a docstring;
  - `tests/test_import.py`.
- `packages/mundi-data-un/`:
  - hatchling, distribution `mundi-data-un`, version `2026.11.0a0`, `requires-python = ">=3.12"`;
  - dependencies: `mundi>=1.0.0a0,<2` and `mundi-spine`, both resolved from the workspace;
  - package `mundi_data_un/__init__.py` with `PROVIDERS = ("wpp", "wesp")`;
  - `tests/test_import.py`.
- No `mundi.data` entry point yet. It comes in M2.

## Acceptance criteria

- Both packages build with `uv build --package <name>`.
- Their tests pass.
- `mundi-build` is not a runtime dependency of any other distribution.
