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

# mundi-spine package skeleton

Implements ADR 0006 (the spine as its own distribution) and ADR 0013 M0, skeleton only.

Depends on: the issue "uv workspace and core pyproject".

## Scope

- `packages/mundi-spine/`:
  - `pyproject.toml`: hatchling, distribution `mundi-spine`, version `2026.11.0a0` (CalVer), `requires-python = ">=3.12"`, no runtime dependencies.
  - `mundi_spine/__init__.py`: a docstring naming provider id `mundi`.
  - `tests/test_import.py`.
- Do not declare the `mundi.data` entry point and do not ship `data.sqlite` yet. Both come in M1 with the spine spec.

## Acceptance criteria

- `uv build --package mundi-spine` produces a wheel.
- The test passes.
