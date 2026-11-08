---
type: note
status: open
kind: spike
tags: [m1, brief]
relatedTo: [code-resolution-and-search, 0010-public-api-of-mundi-1-0, region-id-grammar-and-spine-data-model]
created: 2026-11-08
creator: Architecture
---

# M1 brief: code() resolution and search()

Brief prepared by Architecture at the end of committee round 12 (main e21f359), not launched. The next Architecture instance reviews it against main before launch.

## Brief
Branch `m1-code`. Issue `code-resolution-and-search` with every comment (Breaker: precedence per the B2 ruling, pinned AT-15, legacy F2 regressions, a `dtb` fixture provider). ADR 0010 (bare-name rule: M49 only by code or `M49:` head; among world, continent, country the precedence country > continent > world; typed segments below the spine; name matching in three steps), ADR 0005, spec REQ-36..REQ-47, REQ-55, REQ-57, REQ-58, REQ-60; ATs 1-6, 9, 15, 21, 26, 27, 31, 33, 35, 38.
- Modules `mundi/_resolve.py` (`code(text_or_int) -> str`, paths) and `mundi/search.py` (`search(text, *, country=None, types=None, providers=None) -> DataFrame` ordered by score desc, admin_level, id; `provider` column). `code()` never calls `search()`.
- Name index built in memory on first name lookup per snapshot: keys `casefold(NFC(name))`, aliases (`former_name`, `common_name`) and `mundi._text.name_key(name)` computed by the core (D7: never read from a file). Untyped answers read the spine only.
- Codes and system tags are upper-cased; numeric codes as `int` or 1-3 digit strings zero-padded (`code(76) == "BR"`); aliases resolve to canonical ids; `former_code` with several targets raises `AmbiguousRegion` (REQ-45); reserved tags raise `LegacyIdError`; systems of uninstalled first-party providers raise `ProviderNotInstalled` with the distribution from `mundi._firstparty`.
- Fixture providers: a tiny `dtb` (Bom Jesus x5, district `220190305`, the three Brasílias) from `/tmp/claude-1000/ibge` extracts; port `/tmp/claude-1000/bk/p3.py` (F2 legacy answers) and `/tmp/claude-1000/bk2/s3.py`, `r4c.py` (name clashes: Niger, Luxembourg).
- Pin every listed AT output exactly; check that installing a fixture provider does not change untyped answers.
- Exports for the integrator: `code`, `search`.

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
