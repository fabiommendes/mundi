---
type: issue
status: backlog
tags: [m1]
relatedTo: [spine-data-build-from-iso-codes-m49-and-continents, 0006-mundi-spine-is-its-own-distribution-with-its-own-version]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
---

# mundi-build: hatch build hook and Requires-Dist metadata hook

New issue from the Breaker M1 plan review (gap). Implements ADR 0001 (hatchling build hook ships `data.sqlite`), ADR 0003 (publish rule) and ADR 0006 C0006.1 (`Requires-Dist` metadata hook). Module `packages/mundi-build/mundi_build/hatch.py`. Every data package reuses it: the spine in M1, `mundi-data-un` in M2.

Depends on: `mundi-build-sqlite-writer-and-metadata-tables`. Wave 3.

## Scope
- A hatchling build hook that builds `data.sqlite` from the package's committed tables through the writer and adds it to the wheel as an artifact. It always rebuilds and fails if a committed input differs from the hash recorded in `_mundi_meta.inputs`.
- A hatchling metadata hook that generates `Requires-Dist: mundi-spine>=<built_against_spine>` from the built file.
- A check helper, called later by `scripts/check.sh` from the verify issue, that asserts the metadata and the built file agree.
- Configuration through `[tool.hatch.build.hooks.custom]` (or a registered plugin), documented with an example `pyproject.toml` snippet.

## Acceptance criteria
- A fixture package under `packages/mundi-build/tests/fixtures/` builds a wheel that contains `data.sqlite`. The wheel's `Requires-Dist` matches `built_against_spine`.
- Two wheel builds are byte-identical for `data.sqlite`.
- An editable install rebuilds `data.sqlite` through the publish rule (`os.replace`).

---
by: Architecture

Integrator items folded into this issue (committee round 10). They are shared-file changes, so the integrator applies them; the implementer lists the exact diff in the PR text:
- `packages/mundi-build/pyproject.toml`: `[project.scripts] mundi-build = "mundi_build.__main__:main"`.
- The CI workflow gets a minimal-dependencies job: `uv sync --all-packages --resolution lowest-direct`, then `sh scripts/check.sh` minus the sync step (ADR 0001 C0001.1). Never `uv run --with ./packages/...`, which serves a stale wheel while versions stay `0.0.0`.

---
by: Architecture

Round 11 (Architecture): launched on branch `m1-hatch-hooks`. Decisions: `build_package(root, *, editable, output)` is the single package pipeline (load, validate, build) and the hook only calls it; config in `[tool.mundi]`; `data_version` = project version; `Requires-Dist: mundi-spine>=` and `built_against_spine` both come from `[tool.mundi] spine_version`, so they cannot disagree; SOURCE_DATE_EPOCH from env, else the last git commit time of the inputs, else fail; the wheel build never writes into the source tree. Validation is wired when `m1-validators` lands (whichever branch merges second). One isolated commit touches `packages/mundi-build/pyproject.toml` and `uv.lock` (hatchling dependency, plugin entry point, `[project.scripts]`) for the integrator to cherry-pick.
