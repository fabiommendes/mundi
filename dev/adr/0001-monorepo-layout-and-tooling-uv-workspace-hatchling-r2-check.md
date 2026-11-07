---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Monorepo layout and tooling: uv workspace, hatchling, r2 check

Source: RFC `dev/rfc/phase-1-structure-of-the-mundi-monorepo.md`, D1, and revision 3 S7.

Amended in committee round 5 (Breaker B3, B5, B13).

Amended in committee round 7 (Breaker C0001.1, C0001.2, C0001.3; download wording per Architecture).

## Context

The repository holds the `mundi` core at the root and will hold one `mundi-data-*` distribution per provider group under `packages/`, all published to PyPI on their own. The legacy siblings imported under `packages/` (subtrees and plain copies) target the 2020 API or no API at all, and none declares an entry point. A data wheel has to contain a generated file (`data.sqlite`) that is not tracked in git. `r2 check` is the single command that says a change is done, and AGENTS.md left its definition to this ADR.

## Options considered

- (a) A uv workspace: the root `pyproject.toml` is both the `mundi` package and the workspace root, there is one `uv.lock`, and each distribution has its own `pyproject.toml`.
- (b) Independent projects with separate lockfiles, driven by a task runner.
- Build backend: hatchling, uv_build, or flit (the legacy one).

## Decision

- Use (a), a uv workspace. Members are listed explicitly (`packages/mundi-spine`, `packages/mundi-build`, `packages/mundi-data-*`). Legacy directories stay outside the workspace as read-only reference. Each one is deleted in the change that ships its replacement. `mundi-contact-matrix`, `mundi-epidemic` and the `epidemic`/`pydemic`/covid19 code are deleted in M0. Git history keeps all of them.
- `mundi-data/` is dissolved: its source extracts stop being tracked at the tip, and the history stays as it is (coordinator ruling on Q1). Each `prepare.py` moves into the package that replaces it.
- Every distribution builds with hatchling. A build hook produces `data.sqlite` from the committed tables (see the ADR on the source of truth), and `artifacts` ships it in the wheel.
- `r2.toml` `[commands.check]` runs, in order:
  - `uv sync --all-packages --locked`
  - `ruff check`, including the banned-api rule from the ADR on the data package contract
  - `ruff format --check`
  - `pyright`
  - `pytest` over `tests/` and `packages/*/tests/`
  - the data checks: build every package from its committed tables, run the byte round-trip of the CSV codec, run the reproducibility double build, run `mundi.verify()` across the workspace, and enforce the wheel installed-size budget.
- `r2 check` rebuilds every package first and fails when a committed input differs from the hash recorded in `_mundi_meta.inputs` (B3). Doctests of the README run as part of it (B13).
- `.gitattributes` sets `packages/**/data/**/*.csv` and `*.toml` to `text eol=lf`, so `core.autocrlf` never rewrites committed data (B5).
- `r2 check` never downloads data. With a cold cache, `uv sync` downloads the locked packages and pyright downloads its node runtime; with a warm cache it runs offline.
- CI runs it on the floor Python and on the newest Python, and also with the lowest direct dependencies (`uv sync --resolution lowest-direct`, i.e. pandas 2.2) next to the newest (C0001.1).
- The reproducibility double build runs on Linux CI only. libfaketime is a CI prerequisite. On macOS development the step is skipped with a message that names libfaketime and SIP (C0001.2).
- Reproducibility means byte-identical output within one environment (same Python and SQLite versions), not across environments (C0001.3).

## Consequences

- Every distribution is tested against the same core revision. `uv build --package <name>` builds one wheel.
- Hatchling configuration is the same for all packages.
- `r2 check` gets slower as data grows. The budgets in the ADR on the source of truth cap that cost.
- Legacy code remains readable in the tree until it is replaced. It is not importable from the workspace.
