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

# Move the 0.x core to legacy/ and delete the discarded packages

Implements ADR 0001 (layout) and 0013 (M0). Reversible: a single move commit.

## Scope

- Move the 0.x core out of the way, so the root can host the new `mundi` package:
  - `git mv mundi tests docs tasks.py tox.ini .coveragerc CHANGELOG.rst` into `legacy/mundi-0x/`, and `git mv mundi-data legacy/mundi-0x/mundi-data`.
  - Keep the README at the root; issue "r2 check" replaces its content.
- Delete the code ADR 0001 discards in M0:
  - `packages/mundi-contact-matrix/`
  - `packages/mundi-epidemic/` (a byte copy of `mundi-wb`, whose dist name `mundi` clashes with the core)
  - `legacy/mundi-0x/mundi/plugins/epidemic/`
  - `legacy/mundi-0x/mundi/plugins/pydemic.py`
  - `legacy/mundi-0x/tests/_test_composite_region.py`
- The other `packages/*` legacy directories stay where they are, untouched and outside the workspace.

## Decision recorded here

The old code is not ported in M0. It moves to `legacy/mundi-0x/` instead of staying at the root, because the root `mundi/` must become the new 1.0 package. `legacy/` is read-only reference: it is excluded from the workspace, ruff, pyright and pytest. It is deleted piece by piece as M1-M3 replace it, and git history keeps it.

## Acceptance criteria

- `mundi/` at the root no longer contains 0.x code.
- `git log --follow legacy/mundi-0x/mundi/functions.py` shows the old history.
- The deleted paths are gone at the tip.
