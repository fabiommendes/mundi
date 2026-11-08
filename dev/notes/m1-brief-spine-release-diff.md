---
type: note
status: open
kind: spike
tags: [m1, brief]
relatedTo: [spine-release-diff-never-delete-retire-aliases-and-edge-changes, region-id-grammar-and-spine-data-model]
created: 2026-11-08
creator: Architecture
---

# M1 brief: spine release diff

Brief prepared by Architecture at the end of committee round 12 (main e21f359), not launched. The next Architecture instance reviews it against main before launch.

## Brief
Branch `m1-spine-diff`. Issue `spine-release-diff-never-delete-retire-aliases-and-edge-changes`. ADRs 0005 (C9.1 as amended round 12 D6), 0006, 0013 (M3 criterion round 11 D5). Spec REQ-11, REQ-15, REQ-18..REQ-23, REQ-45, REQ-49..REQ-51, REQ-64; AT-11..AT-14, AT-16, AT-28, AT-29, AT-36.
- Module `packages/mundi-build/mundi_build/diff.py`: a generic engine every package build reuses (the spine now, `susterr` in M3). Identity is pluggable: by id for ISO and code systems with stable codes; by member set for areal units listed in link tables (REQ-49 with the D6 small-region clause: Jaccard >= 0.8 inclusive, or name and parent unchanged with a symmetric difference of at most 2 members).
- Outputs, never deletions: retired rows get `valid_to`; renames write `former_name` aliases; parent changes in `default` and in every diffed partition write `edge_changes` (child, relation, old_parent, new_parent, effective, date_precision, spine_version); reuse fails the build until `ids.csv` has a `~YYYY` row; `ids.csv` and `aliases` are append-only (a removed row fails).
- Dates from `changes.csv` (REQ-50, precision day) else the pinned upstream release date (precision release); a `changes.csv` row matching nothing fails.
- REQ-51: `previous_release` pinned in the spine build config; the first release diffs against a seed built from pycountry 24.6.1 (port `/tmp/claude-1000/bk2/r3a.py` and its `old.json`/`new.json` as the committed baseline generator): exactly 121 `former_name` rows (AT-36, e.g. `Tjumenskaja` → `RU-TYU`).
- Wire it into `packages/mundi-spine/build/prepare.py` (not into the hatch hook: the diff reads git history and upstream, so it is a maintainer step whose output is committed).
- Fixtures for AT-28 (`23011` reuse), AT-29 (São Pedro da União transfer, Formiga small-region swap, 31087 at 0.800, 3101~2024) built synthetically from the facts in `dev/notes/source-facts-for-the-spine-and-m2-m3-providers.md`; real DATASUS files stay out of git.
- Out of scope: the susterr package itself (M3).

## Common preamble (as of main e21f359)

- Repo /home/chips/git/data, uv workspace, Python 3.12. Work only in your worktree; create the branch named below from current main. If the rtk hook blocks git, use /usr/bin/git. Small English commits ending with a blank line and "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>". Never touch main, never push or merge.
- Read AGENTS.md, your issue with every comment (Breaker comments are acceptance criteria; Architecture comments are decisions), and the ADRs named below as amended through round 12. Spec: `dev/spec/region-id-grammar-and-spine-data-model.md` (REQ-1..REQ-64, AT-1..AT-44).
- APIs you build on:
  - `mundi_build.schema`: `TableSchema` (`fill_relation`, `storage_columns()`, `bins.columns`, `indexes`), `PROV_SCHEMA`, `CODE_SYSTEMS_SCHEMA`, `RELATIONS_SCHEMA`, `BUILTIN_SCHEMAS`.
  - `mundi_build.codec`: `encode`, `decode`, `read_table`, `write_table` (atomic, empty partitioned tables), `check_string`, `to_float64` (the only way build code turns computed floats into Float64; ADR 0007 round 11).
  - `mundi_build.sources`: `load_sources`, `fetch`, `sniff`, `source_record(entry)` (pure), `check_source_row`, `clean_cache`.
  - `mundi_build.writer`: `build(output, *, meta, tables, sources, prov, namespaces, relations, refs, dropped, inputs, input_root, source_date_epoch)`, `load_tables(schema_dir, data_dir) -> LoadedTables(tables, prov, namespaces, relations)`, `read_meta`, `open_built`, `SQLITE_NAMES` / `sqlite_name` (`relation`→`region_m2m`, `aliases`→`_mundi_aliases`, `territorial_overlaps`→`_mundi_territorial_overlaps`, `edge_changes`→`_mundi_edge_changes`, `reserved_tags`→`_mundi_reserved_tags`), `index_name`, `SCHEMA_VERSION = 1`. `_mundi_meta` NULL values are SQL NULL; `spine_version` is written for provider `mundi`.
  - `mundi_build.validate`: `validate(loaded, *, meta, known_ids, known_namespaces, known_relations, reserved_tags, dropped, dropped_thresholds, spine, known_tables) -> Report(errors, warnings, level_coverage)`, `Finding(rule, table, rows, message)`, `ValidationError`, stable rule ids.
  - `mundi_build.hatch`: `build_package(root, *, editable, output)`, `read_config`, `check_metadata(wheel, *, root=None)`, `edge_hash(relation)`; `[tool.mundi]` keys `provider`, `import_package`, `schema_dir`, `data_dir`, `sources`, `spine_version`, `spine_root`, `built_against`, `dependencies`. Wheels and sdists need SOURCE_DATE_EPOCH; editable builds fall back to epoch 0.
  - Core: `mundi._providers` (`query(provider, sql, params)`, `providers()`, `snapshot_id()`, `close()`, `NON_DATA_TABLES`, import checks incl. one code system per (scope, level 1-2)), `mundi._select` (`select`, `values`, `ColumnRef`, `IDENTITY_COLUMNS`, `pandas_dtype`), `mundi._region` (`Region`, `RegionSet`, `region`, `regions`, `countries`), `mundi._names` (`bind`, `resolve`, strict names), `mundi._dsl` (filters), `mundi._firstparty` (`FIRST_PARTY`, `distribution_of`, `owner_of_system`, `not_installed`), `mundi._text.name_key` (never stored; D7), `mundi.errors` (REQ-60 classes, `ProviderDisabled`, `ProviderNotInstalled(distribution)`, `UnknownColumn`, `AmbiguousColumn`, `StrictNameError`, `OverlayAggregationError`, `MundiStaleDataWarning`). Public exports in `mundi/__init__.py`.
  - Spine: `packages/mundi-spine` (provider `mundi`), generated tables in `data/` written by `build/prepare.py` (run with `uv run --with pycountry==26.2.16`), curated tables in `build/curated/`.
- Shared-files rule: never edit `mundi/__init__.py`, any `pyproject.toml`, `uv.lock`, `scripts/check.sh`, CI, `dev/` or `GLOSSARY.md` unless your brief grants an isolated commit for the integrator. List exports and shared changes in the report.
- `sh scripts/check.sh` must pass. Extra round on pandas 2.2.3: `PYTHONPATH=.:packages/mundi-build:packages/mundi-spine uv run --isolated --no-project -p 3.12 --with pandas==2.2.3 --with pytest --with hatchling pytest tests packages/mundi-build/tests packages/mundi-spine/tests -q -p no:cacheprovider --import-mode=importlib`. Never `--with ./packages/...` (stale wheel).
- Temp files in $TMPDIR or tmp_path, never /tmp. Raw sources never enter git.
- Final report in Portuguese, bullets: branch, commits, check.sh count, pandas 2.2.3 count, public API, deviations, integrator items, open questions.
