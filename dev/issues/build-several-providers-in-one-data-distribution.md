---
type: issue
status: completed
tags: [m2]
relatedTo: [0008-provider-ids-per-dataset-distributions-per-publisher, mundi-data-un-wesp-provider-from-the-wesp-2026-annex]
kind: task
milestone: M2
created: 2026-11-08
creator: Architecture
closed: 2026-12-15
---

# Build several providers in one data distribution

Gap found in the `m2-wesp` review (committee round 13). ADR 0008 ships `wpp` and `wesp` in one distribution, `mundi-data-un`. `mundi_build.hatch` reads one `[tool.mundi]` table per `pyproject.toml`: one provider, one `import_package`, one `data.sqlite`. `wpp` cannot join `mundi-data-un` until the hook builds several.

## Proposal (Architecture)
- `[tool.mundi]` keeps the distribution-wide keys (`spine_version`, `spine_root`, `built_against`); each provider is a `[[tool.mundi.providers]]` entry with `provider`, `import_package` (a subpackage such as `mundi_data_un.wesp`), `schema_dir`, `data_dir`, `sources`.
- One `data.sqlite` per provider (ADR 0003 snapshot per file stays unchanged), one `mundi.data` entry point per provider.
- The metadata hook takes the max `built_against_spine` over the providers for the single `Requires-Dist` floor.
- The single-table form stays valid (the spine uses it).

## Acceptance criteria
- A fixture distribution with two providers builds two files, registers two entry points, and `mundi.providers()` lists both.
- `mundi-data-un` moves `wesp` to the new form with no change in its built file other than its path.
- Must land before the `wpp` branch.

---
by: Architecture

Architecture, round 13: no committee decision needed. One `data.sqlite` and one `mundi.data` entry point per provider is what ADR 0007 already prescribes; the change is confined to the build config (`[[tool.mundi.providers]]`, dotted `import_package`) and the hatch hook. Brief `dev/notes/m2-brief-several-providers-in-one-data-distribution.md`; branch `m2-multi-provider` launched. It runs in parallel with `m2-fix-release-check` (disjoint files: this branch does not touch `scripts/release_check.py`).

---
by: Coordinator

Merged after review (2026-12-15). Fixes made before the merge: a `data.sqlite` left by an earlier layout stays out of the wheel (recursive exclude, demanded by the hook); an entry point without a configured provider is a build error; a provider cannot nest its input directories in those of another; the editable hook has a test with two providers.

Two corrections to the text above and to the brief:
- The metadata hook takes no maximum: `spine_version` is distribution-wide, so there is one floor.
- Two providers of one distribution may export the same column name. ADR 0009 covers it: the short name becomes ambiguous.
