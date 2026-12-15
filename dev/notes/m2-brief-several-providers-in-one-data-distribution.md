---
type: note
status: open
kind: spike
tags: [m2, brief]
relatedTo: [build-several-providers-in-one-data-distribution]
created: 2026-11-08
creator: Architecture
---

# M2 brief: several providers in one data distribution

Brief by Architecture, committee round 13 (main c2ff74c). Issue `build-several-providers-in-one-data-distribution`. ADRs 0003 (one snapshot per file), 0006 (`Requires-Dist` floor from the metadata hook), 0007 (discovery: entry point group `mundi.data`, value = the import package that contains `data.sqlite`), 0008 (`mundi-data-un` ships `wpp` and `wesp`). No ADR changes: one file and one entry point per provider is what ADR 0007 already says; only the build config grows.

## Brief
Branch `m2-multi-provider`.
1. Config. `[tool.mundi]` keeps the distribution-wide keys (`spine_version`, `spine_root`, `built_against`, `dependencies`). Providers are listed as `[[tool.mundi.providers]]` entries, each with `provider`, `import_package` (dotted allowed, e.g. `mundi_data_un.wesp`; every part an identifier), `schema_dir`, `data_dir`, `sources`. The single-provider form (`provider`, `import_package`, ... directly in `[tool.mundi]`) stays valid and is what the spine uses; mixing both forms in one file is an error. `read_config` returns one `PackageConfig` per provider (or a distribution object holding them; your choice, one public shape, documented).
2. Build. The hatch build hook builds one `data.sqlite` per provider into `<import_package path>/data.sqlite`; `build_package` gains a way to build one named provider or all. Each file is validated, filled and built exactly as today (one pipeline, no duplicated logic). Two providers of one distribution must not share an import package, a namespace or a column of the same name in the same universe (existing validators cover the last two once both are known; add a config-level check for the first).
3. Metadata. One `Requires-Dist: mundi-spine>=<spine_version>` (distribution-wide), as today. `check_metadata(wheel)` checks every provider file inside the wheel.
4. Discovery. One `mundi.data` entry point per provider, declared by the package in `[project.entry-points."mundi.data"]`; `read_config` fails when a provider has no matching entry point or the entry point value differs from its `import_package`. The core needs no change (verify it with a test: two providers from one distribution both appear in `mundi.providers()`).
5. `mundi-data-un` moves `wesp` to the list form with `import_package = "mundi_data_un.wesp"` (its built file moves to `mundi_data_un/wesp/data.sqlite`; its committed tables can stay where they are through `schema_dir`/`data_dir`). Wheel excludes and `[tool.uv] cache-keys` updated. These pyproject edits are one isolated commit for the integrator. No `wpp` data in this branch.
6. `scripts/data_checks.py`: build, stale-editable and double-build iterate over providers. Do not edit `scripts/release_check.py` unless `check_metadata`'s signature must change (it should not); branch `m2-fix-release-check` owns that file now.

Tests: a fixture distribution with two providers (two files, two entry points, both in `mundi.providers()`, one floor in the wheel METADATA); mixing forms fails; duplicate import package fails; entry point mismatch fails; the spine's single form unchanged; `mundi-data-un` wesp file identical in canonical dump before and after the move.

## Common preamble (as of main c2ff74c)

- Repo /home/chips/git/data, uv workspace, Python 3.12. Work only in your worktree; create the branch named above from current main. If the rtk hook blocks git, use /usr/bin/git. Small English commits ending with a blank line and "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>". Never touch main, never push, merge or tag, never upload anything to PyPI.
- Read AGENTS.md, your issue with every comment (Breaker comments are acceptance criteria; Architecture comments are decisions), the ADRs named above as amended through round 13, and the spec `dev/spec/region-id-grammar-and-spine-data-model.md`.
- APIs: the list in the "Common preamble" of `dev/notes/m1-brief-code-resolution-and-search.md`, plus what M1 wave 5/6 added: `mundi_build.fill.apply_fills` (run by `hatch._build` between two validations), `mundi_build.diff` (`diff`, `ByCode`, `ByMembers`, `DiffResult`), `mundi_build.writer.canonical_dump`, `scripts/data_checks.py` (the data steps of check.sh), and the public core `mundi.code`, `mundi.search`, `mundi.verify`, `mundi.VerifyReport`, `df.mundi`.
- Shared-files rule: never edit `mundi/__init__.py`, any `pyproject.toml`, `uv.lock`, `scripts/check.sh`, `.github/`, `.gitattributes`, `dev/` or `GLOSSARY.md` unless this brief grants an isolated commit for the integrator. List exports and shared changes in the report.
- `sh scripts/check.sh` must pass. Extra round on pandas 2.2.3: `PYTHONPATH=.:packages/mundi-build:packages/mundi-spine uv run --isolated --no-project -p 3.12 --with pandas==2.2.3 --with pytest --with hatchling pytest tests packages/mundi-build/tests packages/mundi-spine/tests -q -p no:cacheprovider --import-mode=importlib` (add `packages/mundi-data-un` to PYTHONPATH and its tests to the list when your branch touches it). Never `--with ./packages/...` (stale wheel).
- Temp files in $TMPDIR or tmp_path, never /tmp. Raw sources (PDFs, downloads) never enter git; they live in the ADR 0012 cache.
- Final report in Portuguese, bullets: branch, commits, check.sh count, pandas 2.2.3 count, public API or data produced, deviations, integrator items, open questions.
