---
type: rfc
status: draft
tags: [committee, phase-1]
relatedTo: [starting-point-for-the-committee]
created: 2026-11-07
creator: Architecture
---

# Phase 1: structure of the mundi monorepo

# Phase 1: structure of the mundi monorepo

Author: Architecture (committee). Status: draft for Breaker's objections. No
ADR is written until the committee votes; each decision below becomes one ADR.

## Context

Evidence base: `dev/notes/starting-point-for-the-committee.md`, a read of
`mundi/`, `tests/`, `mundi-data/data/*/*/prepare.py`, a sweep of `packages/*`,
a storage benchmark and a license/size survey of candidate sources (numbers
below; scripts kept in the measurement agent's `$TMPDIR/bench`, not in git).

Facts that drive the design:

- F1. The core cannot build its own database. `Data.cli()` calls `save()`
  without its required argument (`mundi/pipeline/data.py`), and the real
  `filling_policies.agg_children` is shadowed by a debug stub at
  `mundi/filling_policies.py:100`, so `SUM_CHILDREN` does nothing.
- F2. Plugin discovery is broken twice: `mundi/db/plugin.py:256` hard-imports
  the three built-in plugins, and `plugin.py:260` iterates the entry point
  group `mundi_plugin` while `pyproject.toml:34` declares `mundi_plugins`.
  No sibling package in `packages/` declares any entry point or targets the
  2021 plugin API; all target the 2020 API or none.
- F3. The runtime writes a database into `~/.local/lib/mundi/db.sqlite3` and
  `db.h5` (`mundi/config.py:49-64`, `mundi/db/core.py:366`). Built
  intermediates are pickles (22 sites, e.g. `pipeline/collector.py:230`).
- F4. Dependencies: `sidekick` (18 imports, breaks on Python >= 3.10),
  SQLAlchemy 1.x API (10 imports, `query.values()`, `.get()`), HDF5 via
  `pd.HDFStore` (2 I/O sites), `pkg_resources` (2 sites).
- F5. `mundi-data/` tracks 13 MB of source extracts in git, among them
  `BR/demography/age-distribution.csv.gz` (10.2 MB, a municipal population
  projection) and `BR/healthcare/cnes.csv` (CNES extract). AGENTS.md forbids
  raw sources in git.
- F6. Region rows come from more than one source: ISO countries and
  subdivisions (pycountry), IBGE municipalities and districts, SUS health
  regions. Data columns also overlap by source: `population` comes from UN WPP
  for countries and from a Brazilian projection for municipalities.
- F7. CIA World Factbook was discontinued on 2026-02-04 according to the
  source survey; only archives (1990-2025 editions) remain. pycountry is not
  stale: 26.2.16 (2026-02-17) tracks Debian iso-codes 4.20.

Measurements (Python 3.12.13, SQLite 3.53, pandas 3.1.1, pyarrow 26.0.1;
synthetic 25k-row region table, real Brazilian names):

| | SQLite (indexed) | Parquet zstd | CSV.gz |
|---|---|---|---|
| region table, size in wheel | 1.36 MiB | 0.55 MiB | 0.48 MiB |
| point lookup by id, warm | 0.004 ms | 2.5 ms | 13 ms |
| first call in a fresh process (import + open + query) | 2.8 ms | 268 ms | 263 ms |
| load full table into pandas | 52 ms | 3 ms | 11 ms |
| extra runtime dependency | none (stdlib) | pyarrow: 52 MiB wheel, 165 MiB installed | none |

- M1. ATTACH costs 0.03 ms and cross-file JOINs work; the limit of 10 attached
  databases per connection is compiled in and `setlimit` cannot raise it.
- M2. An indexed SQLite file opens read-only inside a non-writable
  site-packages with `mode=ro&immutable=1`; a WAL-mode file needs
  `immutable=1`.
- M3. SQLite loses pandas dtypes (nullable ints become float64, `uint8`
  becomes int64, category becomes str); Parquet round-trips them.
- M4. `COLLATE NOCASE` folds ASCII only: `'água branca'` misses `'Água Branca'`.
- M5. Long-format historic tables are 2-3x larger in SQLite than in Parquet;
  wide tables are comparable. The numbers are on random values and must be
  redone with real data in milestone M2.
- M6. Free geography: Natural Earth is public domain; admin-0 + admin-1 at
  1:10m is about 19 MB zipped, at 1:50m under 2 MB. GADM forbids
  redistribution; Overture divisions are ODbL (share-alike); geoBoundaries is
  per-layer licensed. PyPI limits are 100 MB per file and 10 GB per project.

## Decisions

### D1. Repository layout and build tooling

Options:
- (a) uv workspace: root `pyproject.toml` is both the `mundi` package and the
  workspace root; each `packages/mundi-data-*` has its own `pyproject.toml`;
  one `uv.lock`.
- (b) Independent projects with separate lockfiles, driven by a task runner.

Recommendation: (a). One lock keeps every package tested against the same core
revision, and `uv build --package <name>` builds each wheel on its own.

- Workspace members are listed explicitly, not globbed:
  `members = ["packages/mundi-data-*"]`. The legacy directories
  (`mundi-ztmp-2020`, `mundi-demography`, `mundi-healthcare`, `mundi-ibge`,
  `mundi-wb`, `mundi-epidemic`, `mundi-factbook`, `pycountry_un`,
  `mundi-contact-matrix`) stay where the human put them, outside the
  workspace, as read-only reference. Each one is deleted in the same change
  that ships its replacement; `mundi-contact-matrix` and `mundi-epidemic`
  (a byte copy of `mundi-wb` whose dist name `mundi` clashes with the core)
  are deleted in M0. Git history keeps them.
- `mundi-data/` (the old data tree) is dissolved the same way: each
  `prepare.py` moves into the package that replaces it.
- Build backend: hatchling for every package. Reason: the wheel of a data
  package contains a generated, git-ignored file (`data.sqlite`), and
  hatchling builds it with a build hook and ships it via `artifacts`. One
  backend for all packages, so one configuration to learn.
- `r2 check` is declared in `r2.toml` `[commands.check]` as:
  `uv sync --all-packages --locked && uv run ruff check && uv run ruff format --check && uv run pyright && uv run pytest`.
  `pytest` collects `tests/` and `packages/*/tests/`. It runs offline: it never
  downloads a source. It does build every data package's SQLite from its
  committed tables (see D4), which checks that the data matches its schema.
- CI runs the same command on the floor and the newest Python.

### D2. Python floor and dependencies

- Python floor: 3.12. Options were 3.11 (pandas 3 floor), 3.12, 3.13 (where
  SPEC 0 sits in Nov 2026). The library has no users to protect on old
  versions, and 3.12 gives PEP 695 generics and `itertools.batched` without
  cutting off still-common installs. 🟡 Committee call; 3.11 is defensible.
- Runtime dependencies of `mundi`: `pandas>=2.2` and nothing else. sqlite3 is
  stdlib.
- Drop `sidekick`: every use is a decorator (`lazy`, `once`, `deferred`,
  `import_later`) replaced by `functools.cached_property`/`cache` and plain
  imports.
- Drop SQLAlchemy: the read path becomes a small query compiler over stdlib
  `sqlite3` (the DSL in D5 has a closed operator set). The ORM gave us
  nothing a read-only store needs, and it costs 127 ms import and 21 MiB.
- Drop HDF5: multi-column values (age pyramids) become wide tables in the same
  SQLite file. One store, one format.
- Drop `pkg_resources` for `importlib.metadata.entry_points`, and `click` from
  the runtime (the build CLI lives in `mundi-build`, D4).
- Optional extra `mundi[geo]`: `geopandas>=1.0` and `shapely>=2`. Geometry is
  stored as WKB blobs in SQLite and decoded with `shapely.from_wkb`, so no
  GDAL, pyogrio or pyarrow is needed.

### D3. Storage and distribution format of processed data

Options:
- (a) One read-only SQLite file per data package, shipped in the wheel.
- (b) Parquet files per table, shipped in the wheel.
- (c) CSV.gz per table.
- (d) Packages ship any format; the core merges them into one cache database
  in the user's home at first import.

Recommendation: (a).

- The identity operations that define mundi (`region("BR")`, `code(...)`, a
  `regions(...)` filter) are point lookups and indexed filters. SQLite answers
  them in microseconds and in 3 ms from a cold process, without importing
  pyarrow. Parquet only wins on loading a whole table (3 ms against 52 ms),
  which is not the hot path.
- (b) adds a 165 MiB dependency to every install.
- (d) creates a second source of truth (the merged cache) that has to be
  invalidated on every `pip install`. That is the design F3 shows failing
  today. With (a) the runtime never writes.
- Costs of (a), with the mitigations that are part of the decision:
  - M3: SQLite does not keep pandas dtypes. Each file carries its own schema
    table (D4), and the core casts on read. The schema is the contract, not
    the SQLite affinity.
  - M4: accent-insensitive names. The region table stores a `name_key` column
    (casefolded, accents stripped, built at package build time) with an index.
    The core normalizes the query the same way.
  - M1: at most 10 attached files. The core opens one connection per package
    and ATTACHes only the packages a query touches. A single query over more
    than 9 packages raises an error. 🟡 A ceiling we accept knowingly.
  - M5: redo the size measurement with real WPP data in M2. If the historic
    tables exceed the wheel budget (D4), they move to their own package.
- Files are opened with `file:<path>?mode=ro&immutable=1`, in rollback-journal
  mode (not WAL), with `ANALYZE` run at build time so the planner picks the
  right index.

### D4. Contract between the core and a `mundi-data-*` package

A data package is data plus metadata. It runs no Python code inside the
user's process.

- Discovery: entry point group `mundi.data`, for example
  `un = "mundi_data_un"`. The value is the import package that holds
  `data.sqlite`; the core reads it with `importlib.resources.files(...)`.
  The core is itself registered as provider `core` through the same path.
- Self-describing file. Every `data.sqlite` contains:
  - `_mundi_meta`: `schema_version` (integer, the format of the contract),
    `package`, `data_version`, build timestamp, core version range.
  - `_mundi_columns`: one row per exported column: table, column, pandas
    dtype, kind (`scalar`, `frame`, `geometry`), universe (`region` keyed by
    `id`, `historic` keyed by `id, year`), unit, doc.
  - `_mundi_sources`: upstream URL, license, retrieval date and sha256 of each
    raw file the data came from.
  - `_mundi_namespaces`: id patterns of the regions this package owns (D4.3).
  There is no separate manifest file. The metadata lives in the same file as
  the data, so the two cannot drift.
- D4.1 Column names. Every column has the qualified name `<provider>.<column>`
  (`un.income_group`, `ibge.population`). A short name (`population`) resolves
  only when exactly one installed provider exports it. When two providers
  export it, the short name raises an error listing the qualified names.
  Options considered: a precedence order (merge by "more specific source
  wins", which is what the old Collector did) or user configuration. Both make
  a query's answer depend on which packages are installed, silently.
  🟡 This one is the decision most worth Breaker's attack: an error on
  ambiguity means installing a package can break code that used a short name.
- D4.2 Composite columns that span providers (`population` from UN for
  countries plus IBGE for municipalities) are not merged at runtime. If the
  project wants them, a data package builds them at build time, from declared
  dependencies, and owns the result.
- D4.3 Regions. The core owns the identity spine: `XX`, continents and M49
  regions, ISO 3166-1 countries, ISO 3166-2 subdivisions, and the default
  hierarchy between them. A data package may add regions (IBGE municipalities
  `BR-<7 digits>`, SUS regions `BR-SUS:<n>`) only inside the namespaces it
  declares. Two installed packages that claim overlapping namespaces cause a
  load error. A region's `parent_id` must resolve in the core or in a declared
  dependency. Extra hierarchies (`continent`, `sus_region`, UN groups) are
  rows of `region_m2m` with a `relation` value prefixed by the provider.
- D4.4 Versioning. Two numbers that change for different reasons:
  - The package version is CalVer of the data release (`2026.11.0`).
  - `schema_version` versions the file format. The core lists the schema
    versions it reads and refuses others with a message saying which package
    to upgrade.
  - Each data package declares `Requires-Dist: mundi>=X,<Y` so the resolver
    rejects incompatible pairs before runtime. The core depends on no data
    package.
- D4.5 Build side. The code that downloads raw sources and produces the
  tables lives in the package's source tree (`packages/mundi-data-un/build/`)
  and is excluded from the wheel. Shared helpers (download cache, fill
  policies such as sum-children, validation, SQLite writer) live in a
  workspace package `mundi-build`, unpublished in phase 1. The pipeline leaves
  the core (`mundi/pipeline`, `mundi/filling_policies.py`, `mundi/impute.py`).
- D4.6 What lives in git. Processed tables are committed as sorted CSV,
  UTF-8, LF, under `packages/<pkg>/data/`. They are the source of truth for a
  data release: a change in a population figure is a reviewable diff. The
  SQLite file is derived from them at wheel build time, deterministically. Raw
  sources are never committed. Budget: 25 MB of committed CSV per package and
  20 MB per wheel; over budget, split the package. 🟡 Committing processed
  data is a choice; the alternative (build in CI from downloads) makes every
  release depend on upstream availability.
- D4.7 Optional Python. A data package may ship Python helpers (an extra
  accessor, typed constants) imported only when the user imports them. The
  core never imports them.

### D5. Public API kept as the contract

Keep, specified anew in a spec (not ported line by line):

- `mundi.region(ref)` returns `Region`, an immutable, interned value keyed by
  id with lazy attribute access (`br.population`, `br["un.income_group"]`).
- `mundi.code(ref) -> str`: resolution of names, ISO2/ISO3, numeric codes and
  `Country/Subdivision` paths, with written rules. Today's rules contain bugs
  that must not survive as contract: `_subdivision_code` returns
  `f"{country}-{res.name}"` instead of an id (`mundi/functions.py:184`), and
  `raise LookupError(code)` passes the function object
  (`functions.py:214`). The fuzzy `ilike '%ref%'` fallback is dropped from
  `code()`; fuzzy search becomes a separate `mundi.search(text)`.
- `mundi.regions(**filters) -> RegionSet` and `mundi.countries(**filters)`.
  The filter DSL has a closed operator set: `eq` (default), `ne`, `gt`, `ge`,
  `lt`, `le`, `in`, `isnull`. No chained lookups.
- `RegionSet`: set semantics, column access, `to_dataframe(cols)`, `max`,
  `min`, `aggregate`. The `pop-sum`/`pop-mean` modes, hardcoded on
  `population`, become `aggregate(col, weights=col2)`.
- `DataFrame.mundi[...]` and `df.mundi[..., cols]` for enrichment of frames
  indexed by region id; `RegionSet.to_geodataframe()` and
  `df.mundi.geometry(...)` with `mundi[geo]`.
- `mundi.providers()`: installed data packages with versions, columns and
  licenses. This makes "where did this number come from" answerable.

Drop from the public surface: `mundi.db` (Plugin, Table, Universe,
TableInfo, Column registry), `mundi.pipeline`, `mundi.plugins.*` (epidemic,
pydemic, factbook stubs), the `.demography` accessor (to the demography
provider as an optional helper, D4.7), `regions_dataframe` and
`countries_dataframe` (use `regions(...).to_dataframe(...)`), `country_id`
(use `code()` plus `Region.type`), `Region.children_dataframe` and `parents`
(stubs raising NotImplementedError). The version becomes 1.0.0 because the
contract changes.

### D6. Downloaded-sources cache

Used only by `mundi-build` at data build time. The runtime of `mundi` never
downloads and never writes.

- Location: `$MUNDI_CACHE_DIR`, else `$XDG_CACHE_HOME/mundi/sources`, else
  `~/.cache/mundi/sources`, as `<provider>/<sha256-prefix>-<filename>`.
- Policy: each package lists its raw inputs in `build/sources.toml` (URL,
  expected sha256, license). A download is verified against the hash; a
  mismatch fails the build and asks for the hash to be updated deliberately,
  which records an upstream change in a diff. Nothing is evicted
  automatically. `mundi-build cache clean` removes it.
- Runtime downloads (for example 1:10m geometry or Brazilian municipal
  shapes too large for a wheel) are out of phase 1. They bring network,
  integrity and offline behavior into the runtime and deserve their own RFC.

### D7. Milestones

- M0. Tooling: uv workspace, hatchling, Python 3.12, ruff, pyright, pytest,
  `r2 check`, CI. Delete `mundi-contact-matrix` and `mundi-epidemic`.
  Glossary entries: region, region id, provider, data package, universe,
  namespace, identity spine.
- M1. Core 1.0 alpha: SQLite reader, registry from `_mundi_columns`, query
  compiler, `region`/`code`/`regions`/`RegionSet`/accessor per the spec.
  `mundi-build` with the writer and the source cache. Core spine built from
  pycountry/iso-codes at build time (build-only dependency) plus M49 regions.
  Old `tests/` rewritten against the spec.
- M2. `mundi-data-un`: WESP 2020 groups from `pycountry_un` as `region_m2m`
  relations and categorical columns (income group, development status), UN
  WPP population and age distribution for countries. Redo the M5 size
  measurement with real data here. First PyPI release: `mundi` + `mundi-data-un`.
- M3. `mundi-data-ibge`: municipalities, districts, SUS regions, population
  (from the old BR prepare scripts and the `mundi-ibge` API client); CNES
  healthcare capacity as its own package `mundi-data-cnes` (different
  publisher and cadence).
- M4. Geography: `mundi[geo]` and `mundi-data-naturalearth` (admin-0 and
  admin-1 at 1:50m bundled; 1:10m only if it fits the 20 MB budget).
- M5. New source: `mundi-data-worldbank` (WDI subset, CC BY 4.0).
- M6. Factbook, designed from scratch over the archived editions (see Q2).

## Open questions

- Q1 (human). The source extracts in `mundi-data/` (13 MB, F5) are in git
  history. Leave history as is and only stop tracking them at tip, or rewrite
  history to drop them?
- Q2 (human). The Factbook ended in Feb 2026 (F7). Keep it as a static
  historical source built from the archived editions, or drop it from the
  goals?
- Q3 (committee). Package granularity: one package per publisher (`un`
  holding WESP and WPP) or per dataset (`un-wesp`, `un-wpp`)? Proposed: per
  publisher, split only when a wheel goes over budget.
- Q4 (committee). Is the error on ambiguous short column names (D4.1)
  acceptable, or do we want a user-set provider precedence?
- Q5 (committee). Does `mundi-build` get published in phase 1 so third
  parties can write data packages, or stay internal until the contract
  settles? Proposed: internal.
- Q6 (human). Are the old `epidemic`/`pydemic`/covid19 plugins in or out of
  the goal "every data-loader plugin working"? Proposed: out.
