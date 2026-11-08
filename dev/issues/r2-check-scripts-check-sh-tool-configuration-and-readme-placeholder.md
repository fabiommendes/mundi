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

# r2 check: scripts/check.sh, tool configuration and README placeholder

Implements ADR 0001 (`r2 check` contents, offline) and ADR 0013 M0.

Depends on: the issues for the core pyproject, `mundi-spine`, `mundi-build` and `mundi-data-un`.

## Scope

- `scripts/check.sh` (POSIX sh, `set -eu`). It is the single definition of the check and runs:
  1. `uv sync --all-packages --locked`
  2. `uv run ruff check`
  3. `uv run ruff format --check`
  4. `uv run pyright`
  5. `uv run pytest`, collecting `tests/` and `packages/*/tests/` of the workspace members only
  6. README doctests: `uv run python -m doctest -v README.md`, or pytest `--doctest-glob=README.md`
- The data checks in ADR 0001 (package builds, codec round-trip, double build, `mundi.verify`, wheel size budget) do not exist in M0. Leave them as a commented placeholder list in `check.sh` that points at ADR 0001.
- `r2.toml`: `[commands.check]` with `run = "sh scripts/check.sh"` and help "Tests, lint, types: the one command that says a change is done." Keep the existing content.
- ruff, pyright and pytest configuration in the root `pyproject.toml`:
  - target Python 3.12;
  - exclude `legacy/` and the legacy `packages/*` directories (everything that is not a workspace member);
  - pyright in basic mode, including only `mundi`, `tests` and the three member packages.
- README: replace the 0.x README with a short 1.0 placeholder.
  - Say the library is being rewritten and that phase 1 is in progress.
  - Link `dev/adr/`.
  - Include one doctest: `>>> import mundi` and `>>> mundi.__version__` giving `'1.0.0a0'`.
  - The full README is M1 work.

## Acceptance criteria

- `r2 check` exits 0 in a clean checkout.
- It needs no network beyond what `uv sync` resolves from the lock and cache.
- Breaking any one step (a lint error, a failing test, a broken README example) makes it exit non-zero.
