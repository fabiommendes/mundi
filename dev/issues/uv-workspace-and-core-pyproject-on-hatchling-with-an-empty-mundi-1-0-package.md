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

# uv workspace and core pyproject on hatchling with an empty mundi 1.0 package

Implements ADR 0001 (uv workspace, hatchling) and ADR 0002 (Python >=3.12, runtime dependencies).

Depends on: the issue "Move the 0.x core to legacy/".

## Scope

- Root `pyproject.toml`, rewritten. It is both the `mundi` distribution and the uv workspace root.
  - Build backend: hatchling.
  - `requires-python = ">=3.12"`.
  - `dependencies = ["pandas>=2.2", "mundi-spine"]`, with `mundi-spine` resolved from the workspace (`[tool.uv.sources] mundi-spine = { workspace = true }`).
  - Optional extra `geo = ["geopandas>=1.0", "shapely>=2"]`.
  - Dev dependency group: ruff, pyright, pytest.
  - `[tool.uv.workspace] members = ["packages/mundi-spine", "packages/mundi-build", "packages/mundi-data-un"]`, listed explicitly with no glob, so no legacy directory is a member.
- `mundi/__init__.py`: an empty 1.0 package with `__version__ = "1.0.0a0"` and a docstring. No 0.x code.
- `mundi/py.typed`.
- `tests/test_import.py`: `import mundi` works and `mundi.__version__ == "1.0.0a0"`.
- Commit `uv.lock`.

## Acceptance criteria

- `uv sync --all-packages --locked` succeeds on Python 3.12.
- `uv build --package mundi` produces a wheel that contains only `mundi/`.
- `uv run pytest tests` passes.
