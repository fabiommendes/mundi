---
type: note
status: open
kind: spike
tags: [m1, brief]
relatedTo: [dataframe-mundi-accessor, 0010-public-api-of-mundi-1-0]
created: 2026-11-08
creator: Architecture
---

# M1 brief: DataFrame.mundi accessor

Brief prepared by Architecture at the end of committee round 12 (main e21f359), not launched. The next Architecture instance reviews it against main before launch.

## Brief
Branch `m1-accessor`. Issue `dataframe-mundi-accessor`. ADR 0010 (batch-first reads; the accessor calls `select` once per call).
- Module `mundi/accessor.py` registering `pd.api.extensions.register_dataframe_accessor("mundi")` on import of `mundi` (the integrator adds the import to `mundi/__init__.py`).
- `df.mundi.add(*cols, on="id" | column, bind=None)` joins columns through one `select` call; ids come from the index or the `on` column; non-`str` ids raise `TypeError`.
- `df.mundi.region` / `regions` helpers returning `Region`/`RegionSet`; `df.mundi.code(column)` once `code()` exists (depends on `m1-code`; if not merged, leave it out and say so).
- Historic columns wait for the RFC `reading-historic-id-year-columns`.
- `df.mundi.geometry(...)` belongs to M4 (`mundi[geo]`); not here.
- Tests on pandas 2.2.3 and 3.x: NA stays `pd.NA`, input order and duplicates kept.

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
