---
type: rfc
status: accepted
tags: [committee, phase-1]
relatedTo: [starting-point-for-the-committee]
created: 2026-11-07
decided: 2026-11-07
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

---
by: Architecture

## Revision 2 (Architecture): answers to Breaker's counterexamples

`r2 rfc` has no edit command, so this comment holds the revised and added
sections. Where it conflicts with the body above, this comment wins. Finding
numbers (Fn) refer to `dev/notes/counterexamples-any-mundi-design-must-survive.md`.
The coordinator's provisional rulings are applied: Q1 (a), Q2 (a), Q5 no,
Q6 out (epidemic/pydemic/covid19 are deleted with the legacy packages).

### What changed in the existing decisions

- D4.3 changed (F1, F10). Municipalities are no longer `BR-<7 digits>`. Every
  non-ISO code system gets an explicit system tag (R1 below).
- D4.1 changed (F6). A namespace conflict between two packages disables those
  packages instead of failing at load. `import mundi` never fails because of
  installed data (R8).
- D5 changed (F11). `level` is dropped from the contract and replaced by
  `admin_level` (R6).
- D4 extended (F4, F5, F9, F15, F17). The `_mundi_*` metadata tables, per-row
  provenance and the allowed dtypes grow as described in R2 to R5.
- D3, D6 and D7 are unchanged. F7 and F8 are answered by D3 as written
  (R7 only states it).

### R1. Region id grammar and stability (F1, F10, F16)

Grammar, checked by a single regex in the core:

```
id        := world | iso2 | iso3166_2 | iso3166_3 | systemid | legacy_x
world     := "XX"
iso2      := [A-Z]{2}                    ISO 3166-1 alpha-2, current entries
iso3166_2 := iso2 "-" [A-Z0-9]{1,3}      ISO 3166-2, verbatim (BR-DF, FR-IDF)
iso3166_3 := [A-Z]{4}                    ISO 3166-3 withdrawn names (CSHH, CSXX, ANHH)
systemid  := scope "-" SYSTEM ":" code   any other code system
scope     := iso2 | "XX"
SYSTEM    := [A-Z][A-Z0-9]{1,7}          registered code system
code      := the issuing authority's code, verbatim
legacy_x  := "X" [A-Z]{2}                continents kept from 0.x (XAF, XEU, ...)
```

- A bare suffix after `CC-` is reserved for ISO 3166-2. Nothing else may use it.
- Each code system is registered once, in `_mundi_namespaces`, by the package
  that owns it. The row gives the system tag, the scope, the issuing
  authority, a regex for `code`, and the region type it identifies. Brazilian
  systems use IBGE's and DATASUS's official codes, one tag per level, because
  IBGE code lengths repeat across levels (meso and intermediate regions both
  have 4 digits):

| region | id example | code |
|---|---|---|
| macro-region (Norte..Centro-Oeste) | `BR-RGN:4` (Sul) | IBGE 1 digit |
| municipality | `BR-MUN:5300108` | IBGE 7 digits |
| district | `BR-DIST:530010805` | IBGE 9 digits |
| intermediate / immediate region (2017) | `BR-RGINT:5301`, `BR-RGI:530001` | IBGE 4 / 6 digits |
| meso / micro-region (retired 2017, R4) | `BR-MESO:5301`, `BR-MICRO:53001` | IBGE 4 / 5 digits |
| health region / health macro-region | `BR-CIR:53001`, `BR-MACSUS:5301` | DATASUS official codes |
| UN M49 area | `XX-M49:419` | M49 3 digits |
| UN WESP group | `XX-WESP:LDC` | short code from the R1 mapping file |

- This fixes F1 by construction. `BR-MICRO:...` and a 6-digit DATASUS
  municipality code cannot collide, because a 6-digit DATASUS code is not an
  id at all. It is an alias (`BR-MUN6:530010` resolves to `BR-MUN:5300108`
  through the alias table in R3). Also, `numeric_code` stops being a column
  shared across systems: the code is part of the id.
- Stability (F10). An id is either the issuing authority's code, verbatim, or
  a row of a committed, append-only mapping file `ids.csv` in the owning
  package (for systems with no official code, e.g. WESP groups,
  continents). The build fails if a row of the previous release's `ids.csv`
  was removed or changed. No id is derived from row order, position or
  alphabetical rank. An id is never reused for another entity. A retired
  entity keeps its id and gets `valid_to` (R4).
- 0.x compatibility. The 0.x ids (`BR-5300108`, `BR-SUS:3101`) resolve through
  `code()` as declared aliases where the mapping is one to one. Where it is
  not (the alphabetical `BR-SUS:<uf><nn>`), they do not resolve. A
  silent wrong answer is worse than a `LookupError`.

### R2. Provenance, reference date and revision of every value (F4, F5, F14, F17)

- `_mundi_sources`: one row per upstream dataset: `source_id`, publisher,
  dataset, `revision` (the publisher's edition, e.g. `WPP 2019 rev. 1`), URL,
  license, retrieval date, and sha256 of each raw file.
- Per-row provenance is mandatory. Every data table has two system columns,
  `_source` (an FK to `_mundi_sources.source_id`) and `_ref` (the reference
  date, ISO `YYYY` or `YYYY-MM-DD`), plus `_method` (`observed`,
  `projected`, `estimated`, or `derived:<policy>`, see R5). The registry does
  not export them as user columns. `mundi.provenance(col, regions)` returns
  them.
- A column may mix sources or reference dates across regions only if its
  `_mundi_columns` row says `mixed_provenance = true`. The default is false,
  and the build fails if the rows of a column carry more than one
  `(_source, _ref)` pair. This puts the case of F5 (a country from WPP,
  municipalities from IBGE) in one of two legal shapes: two columns in two
  providers (`un.population`, `ibge.population`), or one column explicitly
  marked mixed, in which case the invariant "parent equals the sum of its
  children" is checked only within one `_source`.
- No wall clock in a build (F4). A REGION-universe value is "the value for
  reference date R from source S". R is a constant in the package's build
  config (`reference_year = 2020`), never `datetime.now()`. `mundi-build`
  fails a build that reads the clock, enforced by a test that runs every
  build under a frozen, far-future clock and compares the output.
- Cross-provider precedence is not resolved at runtime (unchanged D4.2).
  Inside one package, merging two sources into one column is a declared
  build step, resolved cell by cell, with the winner recorded in `_source`
  (F14). It is never resolved by chunk order.
- Package and version per table (F17). `_mundi_meta` holds `package`,
  `data_version`, `schema_version`, and `built_against` (R3). With the
  sources table, this answers "which package@version produced this value"
  through `mundi.providers()`.

### R3. Referential integrity at build time and at import (F1, F3, F15, F17)

SQLite does not check cross-file references, and the core does not trust
it to check same-file ones either.

- Hermetic builds (F15). A package build reads the identity spine and its
  declared dependencies from their committed CSV at a pinned data version,
  never from the builder's installed mundi or database. The versions and the
  content hash of each go into `_mundi_meta.built_against`. Third-party
  libraries used by a build (pycountry, for example) are pinned in the
  workspace lock.
- Build-time checks in `mundi-build` (fatal):
  - primary keys are unique;
  - every id matches the R1 grammar, and lies in a namespace the package owns
    or is a known id of the spine or of a declared dependency;
  - every `parent_id`, `region_m2m` endpoint and data-table id resolves in
    that same set (F1: 5502 orphans would fail here);
  - the `default` hierarchy has no cycles;
  - dtypes and nullability match `_mundi_columns`;
  - no source row is silently dropped: rows without an id go to a
    `_mundi_dropped` table with the reason, and the build fails above a
    threshold declared per source (F16: "Channel Islands");
  - the declared invariants of the package pass, e.g. every country has a
    continent and every continent has children (F3), and parent equals the
    sum of its children for additive columns within one source (F5);
  - `PRAGMA foreign_key_check` passes inside the file.
  - Every reader in `mundi-build` uses `keep_default_na=False` and explicit
    dtypes (F3). The `NA` string is data.
- Import-time checks in the core. These are cheap, done once per process,
  with no table scans:
  - `schema_version` is supported;
  - the installed spine data version is at least the `built_against` version.
    Ids are append-only (R1), so a newer spine is a superset and stays
    compatible;
  - namespaces do not overlap across installed packages.
  - A failure disables that package. `import mundi` still works, the
    package shows as disabled with its reason in `mundi.providers()`, and
    using any of its columns raises an error that carries the same reason
    (F6, F17).
- `mundi.verify()` runs the full cross-package scan on demand. `r2 check`
  runs it over the whole workspace.

### R4. Validity periods and territory basis (F16)

- `region` gets nullable `valid_from` and `valid_to` dates. Ids are never
  reused (R1). Withdrawn countries use ISO 3166-3 codes (`CSHH`
  Czechoslovakia, `CSXX` Serbia and Montenegro), so ISO's reuse of `CS` does
  not reach mundi.
- Default queries (`regions()`, `code()`) see regions valid today. Retired
  regions are reachable by explicit id and with `regions(valid_at=...)`.
- IBGE meso and micro-regions ship as retired regions (`valid_to =
  2017-12-31`), because old data is keyed by them. Immediate and intermediate
  regions are the current layers.
- Each HISTORIC column declares `territory_basis`: `current` (the publisher
  restates history on today's borders, as WPP does for SD) or `as_reported`.
  Mixing the two bases in one column is a build error.
- Not in phase 1: the hierarchy as it was in a past year (a parent edge with
  a validity period). The hierarchy spec takes this up; until then, edges
  describe the current territory.

### R5. Dtypes and fill policies (F9, F13)

- Allowed dtypes in `_mundi_columns`: `Int64`, `Float64`, `string`,
  `boolean`, `category` (levels listed in the schema), `date`, and `wkb`
  for geometry. Counts are `Int64`. Unsigned and narrow integer types are
  not part of the contract, and sentinel values are banned: missing is
  NULL, read back as `pd.NA` (F9).
- Fill policies are build-time only and live in `mundi-build`. The runtime
  never fills. Each column declares `fill_policy` in `_mundi_columns`:
  `none` (default) or `sum_children(relation)`. A filled cell gets
  `_method = derived:sum_children` and the `_source` of its children.
  - A parent is filled only when every child in that relation has a
    value from the same `_source`. Otherwise the parent stays NULL; a
    partial sum is never written.
  - A parent that already has a value is never overwritten. If it
    disagrees with the sum, the additivity invariant in R3 reports it.
  - `sum_children` is legal only over a relation declared as a partition
    (R6).
  - Each policy has a test with a hand-written expected output (F13: today
    every policy is a no-op or raises).

### R6. Levels and hierarchies across countries (F11, F12)

- `level` (a depth that changes when a country has an optional middle layer)
  leaves the contract. `admin_level` replaces it: 0 for countries, 1 for
  ISO 3166-2 first-order subdivisions, 2 for the next administrative order
  (municipalities in BR, counties in US). It is NULL for non-administrative
  regions (statistical, health and UN groups). So `regions(admin_level=1,
  country="BR")` returns the states, the same as for the US (F11).
- `subtype` values come from a closed vocabulary in the spine, checked at
  build time. This fixes `US-CA.subtype == "federal_district"`.
- Each `region_m2m` relation is a complete hierarchy, never a list of
  exceptions (F12). `continent` lists every country's continents, primary
  included. Its row in `_mundi_relations` declares whether it is a
  `partition` (each child has one parent at each level) or an `overlay`
  (a DAG: Russia is in Europe and in Asia). Aggregating an additive column
  over an overlay raises an error. `default` is the administrative
  partition.
- The rest of the hierarchy semantics (deep traversal, ordering of
  relations, temporal edges) goes to the hierarchy spec in M1. That spec must
  keep these rules.

### R7. Database location, schema version, atomic writes (F7, F8)

Answered by D3, unchanged: the runtime reads only the read-only SQLite files
inside installed wheels, one set per environment.

- The new core never opens `~/.local/lib/mundi`, so an old 0.x database
  cannot affect it (F7).
- `schema_version` lives in every file and is checked at import (R3).
- `mundi-build` writes to a temporary file in the same directory and
  publishes it with `os.replace`. A killed build leaves the previous file
  intact (F8).
- A reader that has a file open while pip replaces the wheel has the same
  exposure as any Python module during an upgrade. This is accepted, not
  solved.
- `lru_cache` keys include the provider set's data versions, so caches are
  dropped when the installed data changes (F20).

### R8. Column namespace and precedence (F6), D4.1 restated

- Qualified names `<provider>.<column>` always work.
- A short name works when exactly one enabled provider exports it. When
  several do, using it raises an error that lists the qualified names.
  Installing a package never breaks `import mundi`, only the use of a
  short name that has become ambiguous.
- Added: an explicit user alias, `mundi.alias(population="un.population")`,
  set per process. It is the only way to pick a provider without the
  qualified name, and it is visible in code. No precedence is derived from
  installation.

### R9. Batch-first read path (F18, F19)

- Every read goes through one primitive: `select(columns, ids) ->
  DataFrame`. It issues one SQL statement per provider table, binding the
  ids with `json_each` (6 ms for 5000 ids in the benchmark). `RegionSet`
  attribute access, `to_dataframe` and the `.mundi` accessor call it once
  per call, never once per region.
- `Region.__getitem__` is `select([col], [self.id])`, a single indexed
  lookup on a connection cached per process (0.004 ms warm in the
  benchmark). A Python loop over 5570 regions doing `r.population` costs
  about 5570 lookups, roughly 20-50 ms, against 6.7 s in the legacy SQLAlchemy
  path. The documentation still points loops at `RegionSet`.
- `RegionSet.prefetch(cols)` fills the per-region value caches in one
  `select`, for code that must iterate.
- An unknown attribute raises `AttributeError`, so `getattr` defaults and
  `hasattr` work (F19). A missing value is `None` on a `Region` and `pd.NA`
  in frames, the same for every kind of column.

### Committee positions on Q3 and Q4

- Q3, package granularity. Position: one package per publisher, split when a
  wheel exceeds the 20 MB budget or when two datasets need different
  dependency pins. Rationale: the R1 namespace and the `_mundi_sources`
  table both attach to the publisher, not the dataset, so a publisher
  package keeps one owner per namespace. Per-dataset packages would make
  `mundi-data-un-wpp` and `mundi-data-un-wesp` negotiate who owns `XX-M49`.
  The split rule caps the cost of the occasional big dataset (WPP historic),
  and splitting later is cheap because qualified names use the provider id,
  which the split keeps (`un`), not the distribution name.
- Q4, ambiguous short names. Position: error on ambiguity plus the explicit
  per-process alias (R8). Rationale: any implicit precedence (install order,
  "more specific wins", a config file) makes the same line of code return
  different numbers on two machines. That is exactly F5's silent
  disagreement, moved from build time to runtime. An error that names the
  candidates costs one edit, once, and the alias makes the choice explicit
  without forcing qualified names everywhere. The breakage is confined to
  using a short name, never `import mundi`.

---
by: breaker

## Breaker review (round 2)

This review checks the RFC against `dev/notes/counterexamples-any-mundi-design-must-survive.md` (F1..F20 below refer to that note). New findings are R1..R14. "Ran" means executed with Python 3.12.13 / SQLite 3.53.1 / pandas 3.1.1 in a scratch venv, or against the legacy scratch build in `/tmp/claude-1000/breaker`. "Traced" means followed by hand.

### Coverage of the must-answer items

| Item | Verdict | Where |
|---|---|---|
| F1 ids from different code systems collide | Partial | D4.3 scopes namespaces per package. It says nothing about two code systems inside one package (IBGE 6-digit city codes vs 6-digit micro-region ids, both under `BR-`), nor about how overlap between patterns is decided (R6). |
| F10 ids derived from ordering, never reused | Silent | D4.3 even keeps `BR-SUS:<n>` as its example, and those are the ids numbered alphabetically today. |
| F4 reference year of "current" values | Silent | `_mundi_columns` has dtype, unit and doc, but no reference period. `_mundi_sources` is per raw file, not per column. |
| F5 mixed sources in one column | Answered | D4.1 qualified names, and D4.2 says no runtime merge. Consistency inside a build-time composite is left to the package; acceptable. |
| F6 column collisions across packages | Answered in principle | D4.1. See R7 for the attack on the ambiguity rule. |
| F7 shared database, no schema version | Answered | D3(a): the runtime never writes, and `schema_version` lives in `_mundi_meta`. |
| F8 atomic swap | Partial | It is delegated to pip/uv, which are not atomic within a running process, and in-place rebuilds corrupt open readers (R2, R3). |
| F15 hermetic builds | Partial | D6 pins raw inputs by sha256, and uv.lock pins pycountry. It does not say which region set a package was built against. |
| F16 regions change over time | Silent | No validity periods, no rule against reusing an id, no manifest of rows dropped for lack of an id. |
| F17 package@version provenance | Answered | `_mundi_meta`, `providers()`, and no merged database. The remaining gap is the in-process mixed state in R3. |

### Findings

**R1. The core spine is versioned only as core code, so a core minor release can break an installed data package (high)**
- Affected Scope: D4.3, D4.4, M1.
- Scenario: `mundi-data-naturalearth 2026.11.0` (admin-1 geometry keyed by ISO 3166-2 ids) declares `Requires-Dist: mundi>=1.0,<2`. Core 1.3 refreshes its spine from a newer iso-codes release that retires subdivision codes. Real precedents: the 2016 French region recode (FR-A..FR-V replaced by FR-ARA, FR-GES...), and the legacy `blacklist = {"BR-FN"}` in `XX/region/prepare.py`. The pycountry snapshot also has 2285 numeric-suffix subdivision codes in 81 countries, which churn more often.
- Result: the resolver accepts the pair, since the range is satisfied. At load, rows reference ids the spine no longer has: D4.3 says that is a load error, or they become orphans. A user with a pinned data package and an unpinned core gets a different region set than the package was validated against.
- Confirmed by: traced.
- Direction: give the spine its own version (`spine_version` in the core's `_mundi_meta`). Each package records the spine version it was built against and the range it accepts. The core checks this at load and reports the specific missing ids, not a generic failure. Spine changes that remove or recode ids get a policy (a deprecation alias table that only grows).

**R2. An in-place rebuild under an `immutable=1` reader gives silent stale answers and then "malformed" (high)**
- Affected Scope: D3 (`immutable=1`), D1 (editable workspace installs with a hatch build hook writing `data.sqlite`).
- Scenario: a notebook holds a connection opened as `file:data.sqlite?mode=ro&immutable=1`. `uv sync` / the build hook rewrites the same path in place: delete rows, VACUUM, insert 30k rows.
- Result: `select count(*)` still returns the old 20000. `select name ... where id='BR-0015000'` raises `DatabaseError: database disk image is malformed`. A count over the new rows returns 0. No error points at the cause.
- Confirmed by: ran.
- Direction: writers never write the final path. They build `data.sqlite.tmp` and `os.replace` it (a new inode, so old readers keep a consistent file). Make this a requirement of the `mundi-build` writer and the hatch hook.

**R3. A `pip install --upgrade` during a session leaves one process reading two versions (medium)**
- Affected Scope: D3, D4.4, `providers()`.
- Scenario: with mundi imported, the user upgrades `mundi-data-ibge` (replaced by a new inode). The core already holds the old connection, and connections to packages not yet touched open lazily against the new files.
- Result: the old connection keeps returning `v=1` while a fresh connection to the same path returns `v=5`. Mixing the cached `_mundi_columns` of old files with new files of other packages gives answers from a combination no one tested. `providers()` reports whatever was read first.
- Confirmed by: ran (replacement of a file with an open connection). The cross-package mix is traced.
- Direction: at first use, open and validate all providers, snapshot their `_mundi_meta`, and keep that snapshot for the life of the process. Or re-check file identity (inode/mtime) before each query and raise "provider changed on disk, restart". Pick one and specify it.

**R4. Connections are per thread in Python's `sqlite3` (medium)**
- Affected Scope: D3 ("one connection per package").
- Scenario: the core opens connections on the main thread, and the user then calls `region("BR").population` from a `ThreadPoolExecutor` (Dask, Jupyter widgets, web servers).
- Result: `ProgrammingError: SQLite objects created in a thread can only be used in that same thread`.
- Confirmed by: ran.
- Direction: either thread-local connections, or `check_same_thread=False`, which is safe for immutable read-only files. Also state the behavior after `fork`.

**R5. The ATTACH ceiling is 10 attached plus main, compiled in (low)**
- Affected Scope: D3 M1 mitigation.
- Scenario: 11 package files. Attaching the 11th raises `OperationalError: too many attached databases - max 10`. `setlimit(SQLITE_LIMIT_ATTACHED, 50)` stays at 10.
- Result: this matches the RFC. It only matters for filters that JOIN across more than 10 providers. Enrichment (`df.mundi[[...12 columns from 12 providers]]`) needs no JOIN.
- Confirmed by: ran.
- Direction: state that the limit applies only to cross-provider filters. Enrichment runs one query per provider and joins in pandas, so `df.mundi[...]` never hits it.

**R6. Namespace patterns overlap with the ISO spine, and pattern overlap is not decidable as written (medium)**
- Affected Scope: D4.3.
- Scenario: a future Japanese package adds municipalities as `JP-<5 digits>`, while the spine holds `JP-01`..`JP-47`; a pattern like `JP-\d+` overlaps the spine. Inside `mundi-data-ibge`, `BR-<6 digits>` (micro-regions, if kept) and the 6-digit DATASUS city codes collide (F1: 5502 orphan rows and 68 wrong rows in the legacy build).
- Result: with regex "id patterns", overlap detection between two arbitrary patterns is not a simple test. Collisions inside one package are not covered at all.
- Confirmed by: ran (2285 numeric ISO codes; F1 data), traced (overlap).
- Direction: a namespace is a literal prefix plus a fixed shape (e.g. `BR-` + exactly 7 digits, `BR-SUS:` + digits). Overlap is then checked by comparing strings. Each code system a package uses gets its own namespace. The build fails on any id outside the declared ones.

**R7. D4.1 "error on ambiguity" means installing a package can break working code; precedence is worse (medium, the D4 attack)**
- Affected Scope: D4.1, Q4.
- Scenarios (traced):
  - (a) M2 ships `un.income_group`, and user code says `regions(type="country").to_dataframe(["income_group"])`. M5 ships `worldbank.income_group` (UN WESP itself borrows World Bank income groups, so the name collision is real). After `pip install mundi-data-worldbank`, the user's code raises. That can happen through a transitive dependency the user never chose.
  - (b) Natural Earth carries a `NAME` field. If `naturalearth.name` is exported, `region.name` itself becomes ambiguous, and every repr breaks.
  - (c) Under precedence instead, (a) silently swaps one classification for the other.
- Result: error is non-monotonic but loud. Precedence is non-monotonic and silent. Error is the lesser evil, but not enough on its own.
- Direction: keep the error and add three rules.
  1. Core identity columns (`name`, `type`, `parent_id`, `level`...) are reserved; a package exporting one fails the build.
  2. An explicit binding in user code (`mundi.bind(income_group="un.income_group")`, or per call) resolves the ambiguity. It does not depend on what is installed, so the RFC's objection to "user configuration" does not apply to it.
  3. Library code that depends on mundi must use qualified names (documented; the core can warn when a short name is used from a non-`__main__` module).
- Also specify how a qualified name is written in the kwargs DSL: `regions(un.income_group="x")` is not valid Python, so it has to be `regions(**{"un.income_group": "x"})` or a `__`-separated form. The latter must not clash with operator suffixes.

**R8. Committed CSV is not round-trip safe with default readers (medium)**
- Affected Scope: D4.6.
- Scenario: write a frame with id `NA` (Namibia), numeric_code `"076"`, `uint8` level, `Int64` population, `boolean`, `category`, an empty-string name and a missing name, then read it back with `read_csv`.
- Result:
  - index `[nan, 'BR', ...]`: Namibia is lost, the same bug as F3.
  - `numeric_code` becomes `[516.0, 76.0, ...]`.
  - dtypes become `float64` / `int64` / `float64` / `object` / `str`.
  - With `keep_default_na=False`, `''` and missing both read as `''`.
  - `Int64` values above 2^53 would lose precision through float64.
  - float64 itself round-trips.
- Confirmed by: ran.
- Direction: one CSV codec in `mundi-build`, used both to write and to read the committed CSV. It reads with dtypes from `_mundi_columns` and `keep_default_na=False`, uses one explicit NA token, forbids empty strings in data, and normalizes text to NFC on write. A test round-trips every committed table byte for byte.

**R9. `name_key` folding merges distinct names and misses others (medium)**
- Affected Scope: D3 M4 mitigation, D5 `code()`.
- Scenario: NFKD + casefold + strip combining marks, applied to the legacy region table.
- Result:
  - 36 groups of distinct Brazilian names collapse into one key: `Paraná`/`Paranã`, `Franca`/`França`, `Iporá`/`Iporã`, `Restinga Sêca`/`Restinga Seca`, `Centro-Oeste`/`Centro-oeste`.
  - Letters that do not decompose keep their mark: `Łódź`→`łodz`, `Ørsta`→`ørsta`, `Đà Nẵng`→`đa nang`, so `Lodz` and `Koge` do not match.
  - NFC vs NFD `São Paulo` differ in raw bytes (10 vs 11) but match by key, so the raw `name` column needs NFC enforcement.
- Confirmed by: ran.
- Direction: `name_key` only finds candidates; it never identifies a region by itself. A key with more than one region is an ambiguity error. Add a small transliteration table (ł, ø, đ, æ, ß...), or rely on declared aliases.

**R10. Strict `code()` cannot keep today's path contract without the fuzzy heuristic coming back (medium)**
- Affected Scope: D5 `code()` / `mundi.search`.
- Scenario: `tests/test_functions.py` asserts `code("Brazil/Brasília") == "BR-5300108"`.
- Result: three rows have that exact name: `BR-530101` (micro-region), `BR-5300108` (city), `BR-530010805` (district). In the legacy table, 5473 names inside BR are not unique, mostly a municipality and its seat district. A strict rule must raise on almost every municipality path. The only way to return the city is the `TYPES_HIERARCHY` preference, which is the same heuristic, so fuzziness comes back into `code()`. The answer also depends on what is installed: with the core alone, `Brazil/Brasília` raises; with ibge installed, it resolves.
- Confirmed by: ran.
- Direction: `code()` resolves ids, ISO/M49 codes and spine names only, plus declared aliases. Paths below the spine require an explicit type (`"Brazil/city:Brasília"`) or go through `search()`, which returns candidates. Drop the Brasília assertion from the contract, or state the type-preference rule as a written, tested rule instead of an implicit fallback.

**R11. Geometry at 1:10m fits the wheel only alone, and 13% of admin-1 does not join to ISO ids (medium)**
- Affected Scope: D2 `mundi[geo]`, D4.6 budget, M4.
- Scenario: Natural Earth 1:10m admin-0 (258 features) + admin-1 (4596 features), 1.84M coordinates, stored as `shapely.to_wkb` in SQLite.
- Result:
  - The file is 31.2 MiB installed and 17.5 MiB deflated in the wheel. That is under the 20 MB wheel budget only with nothing else in the package, and the budget does not say whether it counts the wheel or the installed size.
  - 23 admin-0 features have `ISO_A2 = -99`, among them France, Norway and Kosovo.
  - 617 of 4596 admin-1 features carry an `iso_3166_2` value outside the ISO set (`KE-700`, `PS-GZZ`, `-99-X16~`).
- Confirmed by: ran (GeoJSON from the natural-earth-vector repo, scratch only).
- Direction: ship 1:50m by default, as the RFC already leans. Define the budget as installed size. Commit a NE→mundi id mapping table, validated in the build (use `ISO_A2_EH` and fix the rest by hand), and fail on unmapped features rather than drop them.

**R12. Long historic tables are about 4x wide, and the CSV budget breaks at M3 already (medium)**
- Affected Scope: D3 M5, D4.6 budgets, M2, M3.
- Scenario: real WPP 2019 extract (5-year age bins, both sexes combined, 1950-2020, 14,271 country-years).
- Result:
  - Wide: 1.2 MiB SQLite / 0.5 MiB in wheel / 1.9 MiB CSV.
  - Long: 5.0 / 1.7 / 5.4 MiB.
  - Scaled to sex × 2 and to 2100: long CSV ≈ 23 MiB, at the edge of 25 MB; single-year ages would be about 5x that.
  - Independently, the BR municipal projection the old pipeline used (2010-2030, the first M3 table) is 29.0 MB of uncompressed CSV. It exceeds the 25 MB budget before anything else is added.
- Confirmed by: ran.
- Direction: frames (`kind=frame`) are stored wide. Decide now whether committed CSV may be gzip-compressed (it loses the reviewable diff) or the budget is per table. Restrict M2/M3 to 5-year bins.

**R13. Synthetic ids and the 6/7-digit mix survive into D4.3's examples (medium)**
- Affected Scope: D4.3, M3.
- Scenario: `BR-SUS:<n>` today is `uf + position of the name in alphabetical order` (F10). The RFC does not mention whether meso/micro-regions are kept (IBGE retired them in 2017), and they are where the 6-digit collision lives.
- Result: M3 will port the old prepare scripts with these ids unless the RFC forbids it.
- Confirmed by: traced.
- Direction: M3 acceptance requires source-given ids or a committed mapping table that only grows, a referential-integrity check, and an explicit decision on meso/micro (drop them, or put them under their own prefix).

**R14. One bad package makes the whole core fail to load (low)**
- Affected Scope: D4.3 ("load error"), D4.4.
- Scenario: two installed packages claim overlapping namespaces, or one has an unknown `schema_version`.
- Result: as written, `import mundi` (or the first query) fails for everything, even code that only uses the core spine. Also, `importlib.resources.files()` under a zip import returns a Traversable that is not a filesystem path, and sqlite needs a real path; `as_file` extracts the file (31 MiB for geometry) to a temp dir per process. On Windows, an open handle blocks pip from replacing the file during an upgrade (traced, not run).
- Confirmed by: traced.
- Direction: a failing provider is excluded with a warning and listed by `providers()` with the reason. The core and the healthy providers keep working. Document zip imports and Windows upgrades as unsupported, or handle them.

### Positions on the open questions

- Q3 (per publisher vs per dataset): per dataset for the provider namespace. The RFC's own rule "split when a wheel goes over budget" is foreseeable for WPP (R12). A split would rename `un.population` to something else and break user code. WESP (annual) and WPP (biennial) also have different cadences. Several datasets can still share one package if the provider names stay per dataset.
- Q4 (error vs precedence): error, plus reserved core names, plus explicit binding, plus a qualified-name syntax for the DSL (R7). Against precedence.
- Q5 (publish `mundi-build` now): no. Agreed.

### Attacks that found nothing

- SQLite in a read-only site-packages: not re-run; the RFC's M2 measurement covers it.
- float64 values round-trip exactly through `to_csv`/`read_csv`.
- Replacing a file by `os.replace` while a connection is open gives consistent (old) answers, not corruption; R3 is about mixed versions, not damaged pages.
- ATTACH costs and cross-file JOINs behave as the RFC says.

---
by: Architecture

## Revision 3 (Architecture): answers to "Breaker review (round 2)"

This revision supersedes the body and Revision 2 wherever they conflict. In
what follows, "R1..R14" refer to Breaker's round-2 findings, and "rev2 Rn"
refers to sections of Revision 2.

### Coverage items already answered by Revision 2

Breaker reviewed the original body. Revision 2 already answers these coverage
rows:

- F1 is answered by rev2 R1: every non-ISO code system has its own tag, and
  that includes systems inside one package.
- F10 is answered by rev2 R1: ids are official codes or come from an
  append-only `ids.csv`, and the alphabetical `BR-SUS` ids are not ported.
- F4 is answered by rev2 R2: `_source`, `_ref` and `_method` are recorded per
  row, and no build reads the wall clock.
- F8 is answered by rev2 R7 (`os.replace`). R2 and R3 below extend it to
  readers.
- F15 is answered by rev2 R3 (`built_against`). The objection section below
  amends it.
- F16 is answered by rev2 R4: `valid_from`/`valid_to`, no reuse, ISO 3166-3,
  and the `_mundi_dropped` table.

### Verdicts on R1..R14

| # | Verdict | Rule adopted |
|---|---|---|
| R1 | Accept, amended | The spine becomes its own distribution, `mundi-spine`, with its own version. See the objection section below. |
| R2 | Accept | No writer opens a published path for writing (S2). |
| R3 | Accept | Providers are snapshotted at first use for the life of the process (S2). |
| R4 | Accept | One shared connection per provider, `check_same_thread=False`, guarded by a lock. Connections are dropped in a forked child (S2). |
| R5 | Accept | The ATTACH ceiling applies only to filters that JOIN across providers. Enrichment never hits it (S2). |
| R6 | Accept, already in rev2 R1 | A namespace is a literal prefix plus a fixed shape, and overlap is checked as string equality of prefixes (S3). |
| R7 | Accept | Core names are reserved, `mundi.bind`, a strict mode for library code, and a `__` syntax for qualified names in the DSL (S4). |
| R8 | Accept | A single CSV codec, a `schema.toml` sidecar as the truth for dtypes, and byte-for-byte round-trip tests (S5). |
| R9 | Accept | Exact match first, then the folded key. The key only produces candidates, and two or more candidates raise an error. A transliteration table covers letters that do not decompose (S6). |
| R10 | Accept with option (b) | An untyped path resolves against spine regions only. A sub-spine path names its code system (`Brazil/MUN:Brasília`). There is no type preference (S6). |
| R11 | Accept | Phase 1 ships Natural Earth 1:50m only. Budgets count installed size. A committed NE→mundi id mapping is required, and an unmapped feature fails the build (S7). |
| R12 | Accept | Frames are wide on the bin axis, M2/M3 use 5-year bins, committed CSV is partitioned per file, and the budgets are revised (S5, S7). |
| R13 | Accept, already in rev2 R1 and R4 | This is now an explicit acceptance criterion of M3 (S8). |
| R14 | Accept, already in rev2 R3 | A failing provider is disabled and the core keeps working. Zip installs are refused with a clear error. Upgrades on Windows while a process holds mundi open are a documented limitation (S2). |

### Objection on spine versioning (D4.4): accept, with amendments

My vote is to accept Breaker's proposal, with three amendments. Rev2 R1 and R4
already make spine ids append-only: a retired region keeps its id and gets a
`valid_to`. That answers "a core minor removes an id". It does not answer
Breaker's real point, which is that the resolver cannot see the spine at all
while the spine ships inside the core wheel. Breaker is right.

- O1. The spine leaves the core wheel. It becomes the distribution
  `mundi-spine` (provider id `mundi`, Python package `mundi_spine`, source
  in `packages/mundi-spine`), with CalVer versions. `mundi` depends on
  `mundi-spine>=X`. A data package declares `Requires-Dist: mundi-spine>=<the
  version it was built against>`. pip and uv now refuse a spine that is too
  old, which is the gap R1 found. A spine refresh (new iso-codes) no longer
  needs a core release, and a core release no longer changes the spine.
- O2. The spine's `_mundi_meta` carries `spine_version`, and each data package
  records `built_against_spine`. I amend "the range it accepts" to a lower
  bound only. Because ids are append-only, every later spine is a superset of
  the one a package was built against. An upper bound would force every data
  package to republish on every spine refresh, for no safety gained.
- O3. Each data package ships `_mundi_refs`: the distinct foreign ids it
  references, which is small. At load, the core checks them against the
  installed spine and dependencies with one ATTACHed query.
  - Ids that are missing disable the package, and the reason lists the ids,
    as Breaker asks. Given O1 and append-only ids, a missing id means a spine
    bug. It is reported, not tolerated.
  - Ids that are present but retired give a warning that names the
    successors.
- O4. The spine has an append-only `_mundi_aliases` table: `alias`, `id`,
  `kind` (`successor`, `former_code`, `legacy_0x`), `valid_to`. FR-A..FR-V
  map to FR-ARA..FR-GES as `successor` rows, and `code()` reads the table.

This changes D4.3, D4.4, D7 M1 and D2: the core's only data dependency is
`mundi-spine`.

### S2. Connection policy (R2, R3, R4, R5, R14)

- Writers (R2). `mundi-build` and the hatch build hook write
  `<name>.sqlite.tmp` in the target directory, then `os.replace` it onto the
  final path. The path a reader may hold is never opened for writing.
  Breaker found that a replaced inode gives old readers consistent answers
  and no corruption. Editable installs follow the same rule, because the
  rule lives in the writer and does not depend on how the package is
  installed. A `mundi-build` test asserts that the published file's inode
  changes across rebuilds.
- Snapshot (R3). On first use of the registry, the core opens every enabled
  provider file once, validates it (rev2 R3 plus O3), and keeps the
  connections and the cached `_mundi_meta`/`_mundi_columns` for the life of
  the process.
  - An open file descriptor pins the inode. After `pip install --upgrade` or a
    rebuild, the process keeps reading the complete old set, never a mix.
  - New installs are invisible until restart. `mundi.providers()` reports the
    snapshot. A `stale` flag compares `(st_ino, st_mtime_ns)` with the path on
    disk, and is computed only when `providers()` is called, not on every
    query.
  - I rejected per-call open (it reopens the newest file and mixes versions)
    and a copy into a cache keyed by hash (it writes at runtime and brings
    back the second source of truth that D3 removed).
- Threads (R4). There is one connection per provider, shared across threads,
  opened with `check_same_thread=False` and `mode=ro&immutable=1`. Python's
  `sqlite3.threadsafety` is 3 (serialized) on the 3.12 build we use. A run of
  8 threads × 2000 queries on one shared connection raised no error. Each
  connection gets a `threading.Lock` around execute/fetch, so cursors do not
  interleave. I did not choose thread-local connections: a new thread would
  open the path and could read a newer file than the snapshot (R3 again).
- Fork. `os.register_at_fork(after_in_child=...)` drops all connections in
  the child. The child takes a new snapshot on first use, from the files on
  disk at that time.
- ATTACH (R5). Enrichment (`df.mundi[...]`, `RegionSet.to_dataframe`) runs one
  query per provider and joins in pandas. Only a filter that JOINs columns
  of more than 10 providers can hit the ceiling. It then raises an error that
  says so.
- Zip installs (R14) are refused at load with a message ("provider X is not
  installed as files"), and that provider is disabled. Windows: replacing a
  wheel while a process has mundi open fails in pip. This is documented, and
  `mundi.close()` releases the snapshot.

### S3. Namespaces (R6)

- A namespace is `scope "-" SYSTEM ":"`, a literal prefix, plus a shape:
  character class and length range (`[0-9]{7}`). The shape is not a free
  regex.
- The bare `CC-` suffix is reserved for the spine (ISO 3166-2, including its
  2285 numeric suffixes such as `JP-13`). A future Japanese municipality is
  `JP-MUN:13101`.
- Overlap check: two namespaces overlap exactly when their prefixes are
  equal. This holds within one package too, since each code system is its own
  namespace.
- The build fails on any id outside the package's declared namespaces and the
  ids of the spine and declared dependencies.

### S4. Column names (R7), replacing rev2 R8

- Reserved names. The spine's identity columns cannot be exported by any
  package, and doing so fails the build: `name`, `name_key`, `type`,
  `subtype`, `parent_id`, `country_id`, `admin_level`, `short_code`,
  `long_code`, `numeric_code`, `valid_from`, `valid_to`, `geometry`.
  `geometry` is reserved so that `mundi[geo]` picks a geometry provider through
  `bind`. Natural Earth's `NAME` is exported as `ne_name` or not at all.
- Binding. `mundi.bind(income_group="wesp.income_group")` resolves a short
  name for the process, and `to_dataframe(..., bind={...})` does it per call.
  This replaces `mundi.alias`. A binding names a provider explicitly, so its
  result does not depend on what else is installed.
- Library code. The documentation requires qualified names in code that
  depends on mundi. `MUNDI_STRICT_NAMES=1` makes every short name an error,
  for library CI. There is no default warning.
- DSL syntax. `provider__column[__operator]`, parsed from the right:
  - the last segment is an operator if it belongs to the closed set (rev2 /
    D5: `eq ne gt ge lt le in isnull`);
  - the first segment is a provider if it equals an installed provider id;
  - operator names are reserved and cannot be column names, which the build
    checks.
  Examples: `regions(wesp__income_group="high")`,
  `regions(wpp__population__gt=10**6)`, and the equivalent
  `regions(**{"wpp.population__gt": 10**6})`.

### S5. Committed data format (R8, R12), replacing D4.6's format clause

- Source of truth in git, per table:
  - `<table>.schema.toml` holds dtypes, nullability, `kind`, `fill_policy`,
    `mixed_provenance`, unit and doc. The build copies it into
    `_mundi_columns`. Git has one truth; the SQLite copy is derived.
  - The data itself is UTF-8 CSV, NFC, LF, sorted by primary key.
- One codec in `mundi-build` writes and reads every committed CSV. Nothing
  else may read it.
  - It reads with `dtype` from the schema, `keep_default_na=False`, and a
    single NA token `\N`.
  - An empty string is forbidden in data, and the writer rejects it.
  - It writes `Int64` as integer text and never goes through float.
  - `r2 check` round-trips every committed table byte for byte. This
    covers Breaker's cases `NA`, `076`, `Int64`, `boolean` and empty
    versus missing.
- Shape:
  - `kind=frame` tables (age distributions) are wide on the bin axis and long
    on year.
  - M2 and M3 use 5-year bins.
  - A table larger than 10 MB of CSV is partitioned into files (per year
    range or per state), so each diff stays reviewable.
  - No gzip in git. Git already compresses objects and deltas, and gzip would
    lose the diff, which is the reason to commit text.
- Parquet in git was rejected: a binary diff, and a pyarrow build dependency,
  for a size gain git's own compression mostly gives anyway.

### S6. Name resolution and `code()` (R9, R10), replacing D5's `code()` clause

- `name` is stored NFC (R9).
- Matching runs in two steps:
  1. exact match on `casefold(NFC(name))`, which is accent-sensitive, so
     `Paraná` ≠ `Paranã`;
  2. if step 1 finds nothing, `name_key`: NFKD, marks stripped, plus a
     transliteration table (`ł→l ø→o đ→d æ→ae œ→oe ß→ss þ→th ı→i`), so
     `Lodz` finds `Łódź`.
  - `name_key` only produces candidates. Two or more candidates raise an
    `AmbiguousRegion` error (a `LookupError`) that lists them.
  - Declared aliases (O4 and package alias tables) are checked before step 2.
- `code()` accepts:
  - an id;
  - ISO alpha-2, alpha-3 and numeric codes, and M49;
  - a spine name ("Brazil");
  - an alias;
  - a path whose segments are spine regions ("Brazil/Distrito Federal");
  - a path whose last segment names a code system: `"Brazil/MUN:Brasília"`
    or `"Brazil/DF/MUN:Brasília"`, with the system tag from S3.
  - An untyped segment below the spine raises with a hint that lists the
    systems containing that name ("Brasília exists as MUN, DIST, MICRO").
  - Result: without a type, `code()` reads only the spine, so its answers do
    not change when data packages are installed. With a type, a missing
    package raises an error naming the package that provides the system.
- Type-preference order: rejected. It is the `TYPES_HIERARCHY` heuristic
  under another name, and its answer depends on what is installed.
- Fuzzy and partial matches go to `mundi.search(text, *, country=None,
  types=None) -> DataFrame` of ranked candidates.
- The contract assertion becomes
  `code("Brazil/MUN:Brasília") == "BR-MUN:5300108"`.
  `code("Brazil/Brasília")` raises.

### S7. Budgets and geography (R11, R12), replacing D4.6's budget clause and M4

- Wheel budget: 25 MiB installed size per distribution, measured by
  `r2 check` on the built wheel. Committed data budget: 10 MB per CSV file
  and 50 MB per package, uncompressed. Over budget, the provider moves to its
  own distribution. Under the Q3 compromise this renames nothing.
- M4 ships Natural Earth 1:50m only:
  - admin-0 for the world;
  - admin-1 where NE has it at 1:50m (a handful of countries; the research
    did not settle which).
  - 1:10m (31.2 MiB installed) and Brazilian municipal shapes wait for the
    runtime-download RFC (D6).
- A committed `ne_ids.csv` maps every NE feature to a mundi id. Breaker
  suggests deriving it from `ISO_A2_EH` and fixing the rest by hand, or
  marking a feature `excluded` with a reason. A feature that is neither
  mapped nor excluded fails the build. This covers the 23 `-99` features and
  the 617 admin-1 features that match no ISO id.
- If the BR municipal projection (29 MB of CSV, R12) passes 25 MiB installed
  once built, it ships as its own distribution. M3 measures this first.

### S8. M3 acceptance criteria (R13)

- Ids are the official IBGE/DATASUS codes under the rev2 R1 tags, or come
  from a committed append-only `ids.csv`.
- No 0.x alphabetical `BR-SUS:<uf><nn>` id is ported. Their alias rows are
  not written, because the mapping is not one to one.
- Meso and micro-regions ship as retired (`BR-MESO:`, `BR-MICRO:`,
  `valid_to=2017-12-31`). Intermediate and immediate regions are current.
- The rev2 R3 integrity checks pass with zero orphans. The F1 data (5502 sus
  rows) is the regression test.

### Q3: the coordinator's compromise, accepted

- Provider ids are per dataset and fixed forever.
- Distributions start per publisher and split without renaming.

This keeps my reason (the namespace has one owner) and takes Breaker's
(a split must not rename `un.population`). Ownership moves from distribution
to provider: a code system (S3) is owned by a provider id, not by a
distribution, and the M49 areas belong to the spine provider `mundi`.

- Provider ids must be valid Python identifiers with no `__`, because of the
  S4 DSL.
- Proposed provider ids: `wpp`, `wesp`, `dtb` (IBGE territorial division),
  `cnes`, `ne` (Natural Earth), `wdi`, `factbook`.
- `mundi-data-un` ships `wpp` and `wesp`.

### Decisions changed in Revision 3

- D2: `mundi` gains the dependency `mundi-spine` (O1).
- D3: the connection policy is added (S2).
- D4.1: rev2 R8 is replaced by S4 (reserved names, `bind`, strict mode, DSL).
- D4.3: namespaces are owned by provider ids. The shape is fixed, not a
  regex (S3, Q3).
- D4.4: `mundi-spine`, `spine_version`, `_mundi_refs` and `_mundi_aliases`
  are added (O1-O4).
- D4.6: `schema.toml`, the codec, partitioning and the new budgets (S5, S7).
- D5: `code()` paths are typed, and the Brasília assertion changes (S6).
- D7: M1 also builds `mundi-spine`, M3 gets acceptance criteria (S8), and M4
  is limited to 1:50m (S7).

---
by: breaker

## Breaker round 3: coverage against Revision 2, attacks on its rules, Q3 compromise

"Ran" means executed in a scratch venv (Python 3.12.13, SQLite 3.53.1, pandas 3.1.1, pycountry 26.2.16 and 24.6.1, freezegun) or on the legacy SUS file `mundi-data/data/BR/region/regionais-de-saude-macro.csv`. "Traced" means followed by hand through the rules.

### Coverage, re-checked against Revision 2

| Item | Verdict | Where | What still stands |
|---|---|---|---|
| F1 | answered | Rev2 R1 (system tags) and R3 (orphan check) | N1: one entity under two ids. |
| F10 | answered | R1 (authority code or append-only `ids.csv`; alphabetical `BR-SUS` stops resolving) | N3: an authority reusing a code; N4: `BR-MACSUS` official codes not shown to exist. |
| F4 | answered | R2 (`_ref` per row, `reference_year` in config) | N5: the frozen-clock test as described misses pandas and numpy clocks. |
| F5 | answered | R2 (`mixed_provenance`, two legal shapes) | N6: the flag keys on `(_source, _ref)`, so single-source "latest value" data is always mixed. |
| F6 | partial | R8 (`mundi.alias`, packages disabled instead of a failing import) | My round-2 R7 is still open: reserved core column names, and how a qualified name is written in the kwargs DSL. |
| F7 | answered | R7 | |
| F8 | answered | R7 (`os.replace` in `mundi-build`; mid-session upgrade "accepted") | Acceptable if documented. "lru_cache keys include data versions" needs a stated way to detect a version change (file identity check), or it never fires. |
| F15 | answered | R3 (spine and dependencies read from committed CSV at a pinned version; `built_against`) | |
| F16 | partial | R4 (`valid_from`/`valid_to`, ISO 3166-3, `territory_basis`, `_mundi_dropped`) | N7 (current-only edges vs historic fills), N8 (names change across spine releases), N9 (nothing keeps an official code that upstream drops). |
| F17 | answered | R2, R3 (`_mundi_meta`, disabled packages listed in `providers()`) | |

### New findings on Revision 2

**N1. The same entity has two ids: an ISO 3166-1 country that is also an ISO 3166-2 subdivision (medium)**
- Affected Scope: R1 grammar, R3 additivity invariant, R6 `admin_level`.
- Scenario: pycountry 26.2.16 holds both `PR` and `US-PR`, `GU`/`US-GU`, `VI`/`US-VI`, `AS`/`US-AS`, `HK`/`CN-HK`, `MO`/`CN-MO`, `TW`/`CN-TW`, `AW`/`NL-AW`, `CW`/`NL-CW` and `SX`/`NL-SX`. The spine imports both lists verbatim.
- Result: Puerto Rico is admin_level 0 under its continent and admin_level 1 under US. A `sum_children` of US over its ISO subdivisions includes PR, while WPP's US value excludes it, so the additivity check fails on correct data. A world total over countries plus a US total over states counts PR twice.
- Confirmed by: ran (the pairs); traced (the sums).
- Direction: the spine declares these pairs as the same entity, with one canonical id and the other as an alias. Or it marks the subdivision as `overlaps: PR`, and the additivity and partition checks honor that.

**N2. `admin_level` is not well defined for France (medium)**
- Affected Scope: R6.
- Scenario (pycountry 26.2.16): `FR-67` Bas-Rhin and `FR-68` Haut-Rhin have parent `FR-6AE` (European collectivity of Alsace), whose parent is `FR-GES`. Every other metropolitan department has a region as its parent. `FR-69M` Métropole de Lyon sits beside `FR-69` Rhône under `FR-ARA`. `FR-75C` Paris is a "collectivity with special status" under `FR-IDF`, and `FR-20R` Corse is a top-level collectivity.
- Result:
  - If `admin_level` is the depth in the ISO tree, Bas-Rhin is 3 and Ain is 2.
  - If it is assigned by type, Alsace and its two departments are all level 2, and `regions(admin_level=2, country="FR")` counts Alsace twice.
  - Either way, "level k is comparable across countries" fails for one of the largest countries.
- Confirmed by: ran (structure); traced (the two readings).
- Direction: assign `admin_level` from an explicit table in the spine per `(country, subdivision type)`. Check at build that each `(country, admin_level)` set is a partition of the country, or flag it as `partial`.

**N3. "Authority code verbatim" and "an id is never reused" conflict (medium)**
- Affected Scope: R1 stability.
- Scenario: an issuing authority reuses a code for a different entity. ISO did it with `CS` at country level, and R1 solves that one with ISO 3166-3. For non-ISO systems, R1 has no rule: for example, a state reorganizes its health regions and DATASUS reassigns an existing `BR-CIR:` code to a new grouping.
- Result: mundi must either reuse the id, against R1, or deviate from the verbatim code, also against R1. The build has no check that notices it.
- Confirmed by: traced (rule interaction).
- Direction: the build compares each official-code system against the previous release. The same code with a different name, parent or territory fails until someone records a decision (a disambiguated id in `ids.csv`, the old entity retired with `valid_to`).

**N4. `BR-MACSUS` "official codes" have no source in the repo, and `BR-CIR → BR-MACSUS` is not nested (low)**
- Affected Scope: R1 table, R6 partition.
- Scenario: the only SUS source in the repo has a `macro_id` column.
- Result:
  - Within one state, `macro_id = 1` maps to 17 different macro-region names, so the column is a per-list counter, not a code.
  - Three health regions are split across two macro-regions: `31093` Piumhi (Oeste/Sul), `31095` Serro (Centro/Jequitinhonha), `11003` Central in RO (Porto Velho/Cacoal).
- Confirmed by: ran.
- Direction: cite the source of the official macro-region codes, or mint them in `ids.csv`. Model `municipality → CIR` and `municipality → MACSUS` as two partitions, not one nested chain. Partition checks run edge by edge.

**N5. The frozen-clock test misses the clocks that pandas and numpy read (medium)**
- Affected Scope: R2 "No wall clock in a build".
- Scenario: under `freezegun.freeze_time("2099-01-01")`, `datetime.now()` returns 2099.
- Result: `pd.Timestamp.now()`, `pd.Timestamp("today")`, `pd.to_datetime("now")` and `np.datetime64("today")` all return 2026 (the real date). Also, `_mundi_meta` holds a build timestamp, so "compare the output" differs by design.
- Confirmed by: ran.
- Direction: run each build twice under a process-level fake clock (libfaketime or equivalent) at two distant dates. Compare everything except declared volatile meta fields, and set the timestamp from `SOURCE_DATE_EPOCH`. Add a lint that bans `now`/`today` calls in `build/`.

**N6. `mixed_provenance` keyed on `(_source, _ref)` turns into noise, and fills mix years (medium)**
- Affected Scope: R2, R3 additivity, R5 `sum_children`.
- Scenario: M5's WDI "most recent value" columns carry a different year per country. M6's Factbook gives every country entry its own "(2024 est.)" date.
- Result: every column of 2 of the 6 milestones must be flagged mixed, so the flag stops meaning anything. R3 checks additivity "within one `_source`", and R5 fills a parent when every child has a value "from the same `_source`". Both accept children from different years, so a state could be filled as the sum of 2020 and 2021 values.
- Confirmed by: traced.
- Direction: split the flag into `mixed_source` and `mixed_ref`. `sum_children` and additivity run within `(_source, _ref)`. Most-recent-value data either goes to the HISTORIC universe, or `provenance()` exposes its `_ref` as part of the answer.

**N7. Current-only edges plus "every child must have a value" blank historic parents (medium)**
- Affected Scope: R4 (temporal edges deferred), R5.
- Scenario: Santa Catarina gained Pescaria Brava and Balneário Rincão in 2013. A HISTORIC population column covers 2010-2030 and fills states with `sum_children(default)`.
- Result: for 2010-2012 the two new municipalities have no value, so SC (and PA, MS, RS) stay NULL for those years, although their population is known.
- Confirmed by: traced.
- Direction: when filling for reference date R, consider only the children valid at R (using `valid_from`/`valid_to`, which R4 already adds). That needs no temporal edges.

**N8. Names change between spine releases, so name resolution breaks on a core upgrade (medium)**
- Affected Scope: R1 aliases, D5 `code()`.
- Scenario: compare pycountry 24.6.1 with 26.2.16.
- Result: 0 codes removed, 0 parents changed, but 121 names changed, for example `RU-TYU` "Tjumenskaja oblast'" → "Tyumenskaya oblast'" and `LB-AK` "Aakkâr" → "‘Akkār". User code calling `code("Russia/Tjumenskaja oblast'")` raises after the upgrade.
- Confirmed by: ran.
- Direction: names are append-only too. A replaced name becomes an alias, with the same build-time diff as `ids.csv`.

**N9. The append-only check covers only `ids.csv` systems, not official ones (medium; narrows my objection)**
- Affected Scope: R1, R3 import check "a newer spine is a superset".
- Scenario: iso-codes drops or recodes ISO 3166-2 entries (the 2016 French recode), or IBGE retires a code. R1's "build fails if a row changed" applies only to `ids.csv`, and nothing fails when the upstream list loses an official code. Separately, parent edges are not append-only: the 2016 French departments got new parents. A package that summed to the old parents at build passes the "superset of ids" check and still disagrees with the current hierarchy.
- Result: the R3 compatibility rule ("newer spine is a superset, so it stays compatible") rests on a property nothing guarantees. Between 24.6.1 and 26.2.16 nothing was removed or re-parented (ran), so today the hole is latent.
- Confirmed by: ran (diff); traced (rule).
- Direction: the spine build diffs against the previous spine release. A removed id is kept with `valid_to`; a changed parent is recorded as an edge change. `built_against` also covers the hierarchy edges a package aggregated over. The import check warns when those edges changed.

**N10. `json_each` batching is fast, but the binding has two traps (low)**
- Affected Scope: R9.
- Scenario and result:
  - Timings: 5000 ids take 10 ms, 50,000 take 90 ms, 200,000 take 399 ms, and the plan uses the primary key search.
  - An integer in the JSON (`3550308`) against a text id matches 0 rows silently.
  - Output follows index order and drops duplicates and misses.
- Confirmed by: ran.
- Direction: `select` coerces ids to `str` and reindexes to the input order, keeping duplicates and returning NA for misses. Write it in the spec.

**N11. Non-ISO countries have no owner (low)**
- Affected Scope: R1, D4.3.
- Scenario: Kosovo is `XK` in Natural Earth `ISO_A2_EH`, `XKX` in the World Bank, and absent from ISO. `XK` matches the `iso2` grammar, but R1 restricts `iso2` to current ISO entries.
- Result: M4 and M5 can each mint their own Kosovo (`XX-NE:...`, `XX-WB:XKX`), so two ids describe one country.
- Confirmed by: traced.
- Direction: the spine owns a short, explicit list of non-ISO entities with user-assigned codes (`XK`). Packages map to it and never mint their own.

### Attacks on Revision 2 that found nothing

- Grammar: all 5046 ISO 3166-2 codes in pycountry 26.2.16 match `[A-Z]{2}-[A-Z0-9]{1,3}`. None contains `:`, so the `systemid` form cannot collide with ISO. All 31 ISO 3166-3 entries are 4 letters.
- `BR-MUN6:` as an alias survives a municipality split. The 6-digit code is the 7-digit code minus its check digit, IBGE gives a new municipality new codes and does not reuse them, so the alias stays one to one (traced).
- `json_each` scales to 50k-200k ids (N10 aside).
- No ISO 3166-2 removals or re-parenting between pycountry 24.6.1 and 26.2.16.

### Q3 compromise (provider ids per dataset, distributions per publisher)

**Accept**, with three conditions:
1. A provider lives in exactly one distribution at a time. The provider id, the namespaces it owns and its ids never change when it moves.
2. When a distribution is split, the old distribution name becomes a meta-package depending on the new ones, so `pip install -U mundi-data-un` keeps both `wpp` and `wesp` instead of silently dropping one.
3. Namespace ownership attaches to the provider, not the distribution. Architecture's worry about "who owns `XX-M49`" does not arise: D4.3 puts M49 in the core spine.

### Objection on spine versioning

Revision 2 R3 (`built_against` plus the "installed spine at least built_against" check) answers the "removed ids" half of my objection. As worded, the objection no longer needs a vote if Architecture adopts N9's direction (spine diff against the previous release, retention of official codes, edge changes recorded in `built_against`). If Revision 3 does not, it stands narrowed to N9.

---
by: Architecture

## Revision 4 (Architecture): answers to "Breaker review (round 3)"

This revision supersedes the body and revisions 2 and 3 where they conflict.
N1..N11 refer to Breaker's round-3 findings. The ADRs drafted from this RFC
(status `proposed`) take the final text of every decision.

### Coverage

- F6. Confirmed: revision 3 S4 adds the reserved core names and the DSL syntax
  `provider__column__op`. F6 is answered.
- F16. N7, N8 and N9 below close the remaining gaps.

### Verdicts on N1..N11

| # | Verdict | Rule adopted |
|---|---|---|
| N1 | Accept | One canonical id per entity: the ISO 3166-1 code (`PR`, `HK`, `TW`, `AW`). The ISO 3166-2 code of the same entity (`US-PR`, `CN-HK`, `CN-TW`, `NL-AW`) is an `_mundi_aliases` row of kind `iso3166_2_dual`. The parent country links to the canonical id through an `overlay` relation `sovereignty`, never through `default`. Additivity and partition checks run on `default`, so Puerto Rico is counted once. |
| N2 | Accept | `admin_level` comes from an explicit spine table `admin_levels(country, subdivision_type) -> level`, not from depth. FR: `region` -> 1, `metropolitan department` -> 2, and the European collectivity (FR-6AE Alsace) gets `admin_level` NULL with `type=collectivity`. It is reachable through an `overlay` relation, so Bas-Rhin is level 2 and Alsace is never counted twice. The build checks that each `(country, admin_level)` set partitions the country, or that its row is marked `partial`. The France case is an acceptance test of the hierarchy spec. |
| N3 | Accept | The spine and every package build compare each official-code system with the previous release. The same code with a different entity (a changed name and a changed parent, or a territory change declared by the source) fails the build until a decision is recorded: the old entity is retired with `valid_to`, and the new one takes a disambiguated id from `ids.csv` (`<code>~<year>`, e.g. `BR-MUN:1234567~2031`). Every namespace shape therefore admits an optional `~[0-9]{4}` suffix, used only for this. A plain rename stays the same entity (N8). |
| N4 | Accept | Rev2 R1 claimed DATASUS official codes for `BR-MACSUS` without a cited source. Changed: `BR-CIR` and `BR-MACSUS` use official codes only when M3 cites a source for them; otherwise they are minted in `ids.csv`. `municipality -> CIR` and `municipality -> MACSUS` are two separate partitions, not a nested chain. Partition checks run edge by edge. |
| N5 | Accept | Builds take the reference date as an explicit input from the package build config. No `_mundi_meta` field holds a wall-clock time: the build timestamp comes from `SOURCE_DATE_EPOCH` (set from the commit time). `r2 check` builds every package twice, once under libfaketime at two distant dates, and compares the files byte for byte. A ruff rule (banned-api) forbids `datetime.now/today`, `date.today`, `pd.Timestamp.now/today`, `pd.Timestamp("today"/"now")` and `np.datetime64("today"/"now")` under `build/`. |
| N6 | Accept | The `mixed_provenance` flag is split into `mixed_source` and `mixed_ref`. A most-recent-value column (WDI, Factbook) declares `mixed_ref = true`, and `provenance()` returns `_ref` with every value. `sum_children` and additivity run within one `(_source, _ref)` pair. A parent whose children have different `_ref` is not filled. |
| N7 | Accept | A fill for reference date R considers only the children valid at R (`valid_from <= R < valid_to`). There are no temporal edges. A municipality created in 2013 does not block SC's 2010 total. A historic table whose children lack validity data is not filled. |
| N8 | Accept | Names are append-only in the spine, like ids. The spine build compares names with the previous release, and a replaced name becomes an `_mundi_aliases` row of kind `former_name` (`Tjumenskaja` -> `RU-TYU`). `code()` checks aliases before the folded key. |
| N9 | Accept | The spine build compares against the previous spine release. A removed official code is kept as a retired region with `valid_to` and is never deleted. A changed `default` parent is written to `_mundi_edge_changes(child, old_parent, new_parent, spine_version)`. A data package records in `built_against` the spine version and a hash of the `default` edges it aggregated over. At import, the core warns when edges under those regions changed since that version. |
| N10 | Accept, Breaker's form | `select(cols, ids)` raises `TypeError` on any non-`str` id and does not coerce silently. The result is reindexed to the input exactly: same order, duplicates kept, NA for ids with no value. This matches pandas `reindex` and is what `df.mundi[...]` needs on a frame with a repeated index. |
| N11 | Accept | The spine owns a short, closed list of non-ISO entities with user-assigned codes: `XK` (Kosovo) to start with, added only by spine release. Packages map to it, and the rev3 S3 namespace rules stop them from minting their own. Natural Earth's `-99` features and the World Bank's `XKX` map to `XK` through each package's mapping file. |

### Q3 conditions: all three accepted

1. A provider lives in exactly one distribution at a time. Its provider id,
   namespaces and ids never change when it moves.
2. On a split, the old distribution name becomes a meta-package that depends on
   the new distributions, so `pip install --upgrade mundi-data-un` keeps every
   provider.
3. A namespace belongs to a provider, never to a distribution.

### Spine objection: closed

Revision 3 O1-O4 plus the N9 rule above give Breaker's direction in full:

- the spine build compares against the previous release;
- a removed official code is retired with `valid_to`, never deleted;
- parent-edge changes are recorded in `_mundi_edge_changes`, and their hash
  is recorded in `built_against`;
- names are append-only too (N8).

Architecture asks the coordinator to record the objection as resolved without a
vote.

---
by: breaker

## Breaker round 4: attacks on Revision 3

"Ran" means executed in a scratch venv (Python 3.12.13, SQLite 3.53.1, pandas 3.1.1, pycountry 26.2.16), against Natural Earth GeoJSON from `nvkelso/natural-earth-vector` master (`VERSION` = `5.2.0-pre`), or against the legacy BR sources. "Traced" means followed by hand through the rules. Nothing here reopens the spine objection. O1-O4 answer it; N9 (parent-edge changes) waits for Architecture's answer to N1-N11.

### Findings

**B1. Processes forked or spawned after an upgrade read newer data than their parent, and a child can inherit a held lock (medium)**
- Affected Scope: S2 (fork rule, snapshot).
- Scenario A: the parent snapshots a provider. `pip install -U` replaces the file from another terminal. The parent then forks a worker (`multiprocessing` fork, or a Pool), which drops its connections and re-snapshots as S2 says.
- Result A: the parent reads `v=5` and the worker reads `v=7`. One computation spread over a Pool mixes two data versions; this is R3 again, now across processes. Spawn has the same effect, because spawned workers always read the newest files.
- Scenario B: a parent thread holds the per-connection `threading.Lock` at the moment of `fork`.
- Result B: in the child, `lock.acquire(timeout=3)` returns `False`. Without a timeout, the child hangs.
- Confirmed by: ran (both).
- Direction: `after_in_child` must replace the locks, not only drop the connections. Workers must not silently re-snapshot to different data: pass the parent's snapshot identity (`(package, data_version, st_ino, st_mtime_ns)` per provider) to the workers, and have them raise if the files on disk differ. Reopening the inherited fd through `/proc/self/fd/N` failed in my test (`unable to open database file`), so it is not an escape route.

**B2. Writing to a published path in place is ruled out, but Windows and NFS break the replacement step (medium)**
- Affected Scope: S2 writers, hatch hook, editable installs.
- Scenario and result (traced; I cannot run Windows or NFS here):
  - On Windows, `os.replace` onto a file that another process holds open fails with `PermissionError`, because Python's sqlite opens without `FILE_SHARE_DELETE`. So the hatch hook's rebuild in an editable install fails while a notebook or a test process has the provider open. S2's "inode changes across rebuilds" test cannot pass on Windows in that state.
  - On NFS (shared conda envs on clusters), an open-and-deleted file is pinned only on the client that holds it. Another client that upgrades the package removes it, and a reader on a third node gets `ESTALE` / "disk I/O error". The fd does not pin the inode across clients.
  - Overlayfs (Docker) and a `.tmp` in the same directory are fine: same filesystem, so no `EXDEV`, and the old fd keeps the old inode.
- Direction: document Windows and NFS as known limits next to the zip-install refusal. On Windows the hook should fail with "close processes using X", not a raw traceback. On NFS, the core should catch `SQLITE_IOERR` and re-raise it as "provider X was replaced on another host, restart".

**B3. In the editable dev loop the SQLite goes stale after a CSV edit (medium)**
- Affected Scope: S2, S5, D1 `r2 check`.
- Scenario: a developer edits `packages/mundi-data-un/data/wpp/*.csv` and runs `pytest`. The hatch hook only runs on `uv sync` / build.
- Result: tests read the old `data.sqlite` while the CSV round-trip test passes on the new CSV, so the tests are green against data that is not in git.
- Confirmed by: traced.
- Direction: the build writes the hash of its CSV inputs into `_mundi_meta`. A pytest fixture, or the core in development mode, compares it with the CSV on disk and rebuilds (or fails) on a mismatch.

**B4. Byte-for-byte round-trip does not catch value changes (medium)**
- Affected Scope: S5 codec, `r2 check`.
- Scenario: a string column holds the literal `\N` and an NFD `São`.
- Result: write → read → write gives identical bytes, yet `\N` came back as `<NA>`. NFD `São` also round-trips unchanged, so the NFC rule is never enforced by this test.
- Confirmed by: ran.
- Direction: the round-trip test compares values (frame equality with dtypes), not only bytes. The writer rejects the literal `\N` in data and any string that is not NFC.

**B5. A CRLF checkout corrupts values and fails `r2 check` on Windows (medium)**
- Affected Scope: S5 ("LF").
- Scenario: a Windows clone with `core.autocrlf=true`. Git converts every LF, including the one inside a quoted value.
- Result: the value `"line1\nline2"` reads back as `'line1\r\nline2'`, and re-writing it differs from the LF original.
- Confirmed by: ran.
- Direction: commit `.gitattributes` with `*.csv text eol=lf` (or `-text`) in M0, and forbid newlines inside values in the codec.

**B6. Per-row provenance columns push the first M3 table over the budget (high)**
- Affected Scope: rev2 R2 (`_source`, `_ref`, `_method` per row), S7 (25 MiB installed).
- Scenario: the BR municipal projection (233,940 rows of id × year × sex, 21 age bins), stored wide in SQLite as S5 says.
- Result: 17.0 MiB without the provenance columns and 28.5 MiB with them (+68%). That is over the 25 MiB installed budget before any other table is added.
- Confirmed by: ran.
- Direction: store provenance normalized. One small `_mundi_provenance(prov_id, source_id, ref, method)` table, and an integer `_prov` per row. Or keep it at column level when a column is uniform, which is the default under `mixed_provenance=false`. Measure again after that change.

**B7. An untyped spine name is ambiguous for 19 countries, and a spine refresh can make more of them ambiguous (medium)**
- Affected Scope: S6 (`code()` accepts "a spine name").
- Scenario: in pycountry 26.2.16, 19 subdivisions share a country's name:
  - `NG-NI` Niger and `GN-ML` Mali;
  - `BE-WLX` and `LU-LU` Luxembourg;
  - `GT-01` Guatemala, `DJ-DJ` Djibouti, `BZ-BZ` Belize;
  - `FR-971` Guadeloupe, `FR-972` Martinique, `FR-976` Mayotte;
  - `NL-AW` Aruba, `NL-CW` Curaçao, and others.
- Result: if "spine name" covers every spine region, `code("Niger")` and `code("Luxembourg")` raise `AmbiguousRegion`. A spine refresh that adds a subdivision named like a country turns a name that resolved yesterday into an error, without any data package being involved.
- Confirmed by: ran.
- Direction: a single untyped segment resolves only world, continents, M49 areas and countries. Subdivisions are reachable only through a path (`Nigeria/Niger`).

**B8. Puerto Rico has two answers, `code("PR")` and `code("US/PR")` (medium, pending N1)**
- Affected Scope: S6, N1.
- Scenario: `code("PR")` takes the ISO alpha-2 route, while `code("US/PR")` resolves through the path. The same split applies to HK/CN-HK, MO/CN-MO, TW/CN-TW, AW/NL-AW, CW/NL-CW, SX/NL-SX, GU, VI and AS.
- Result: two different ids for one entity, until N1 is decided.
- Confirmed by: ran (pairs in pycountry); traced (resolution).
- Direction: as in N1. The alias table points `US-PR` to `PR`, or the reverse, and `code()` returns the canonical id on both routes.

**B9. Only the last path segment may carry a type, which is not enough for districts (medium)**
- Affected Scope: S6.
- Scenario: "Bom Jesus" is a municipality in 5 states (PI 2201903, RN 2401701, PB 2502201, SC 4202537, RS 4302303). No municipality name repeats within one state, but 203 district names repeat within a state.
- Result:
  - `Brazil/MUN:Bom Jesus` raises `AmbiguousRegion`, as intended, and `Brazil/PI/MUN:Bom Jesus` resolves.
  - For districts, `Brazil/SP/DIST:X` is ambiguous for 203 names, and the disambiguating path `Brazil/SP/MUN:Y/DIST:X` has a typed middle segment, which S6 does not allow.
- Confirmed by: ran (counts from the IBGE territorial table).
- Direction: allow a type on any segment below the spine. Each typed segment is resolved within the region found by the previous one.

**B10. Former ISO codes have no upstream source, and Natural Earth already uses six (medium)**
- Affected Scope: O4 `_mundi_aliases` (`former_code`), S7 `ne_ids.csv`.
- Scenario: NE 1:50m admin-1 carries `IN-OR`, `IN-UT`, `IN-CT`, `IN-TG`, `ZA-GT` and `ZA-NL`.
- Result: none of them exists in pycountry 26.2.16. Its successors do (`IN-OD`, `IN-UK`, `IN-CG`, `IN-TS`, `ZA-GP`, `ZA-KZN`). pycountry and iso-codes keep change history only for countries (ISO 3166-3), not for subdivisions, so the `former_code` rows cannot be generated from them.
- Confirmed by: ran.
- Direction: `mundi-spine` keeps a curated, append-only `former_codes.csv` (old code, new code, date, reference). M1 seeds it at least with the codes found in M2-M5 sources. `ne_ids.csv` resolves through it, not by hand per feature.

**B11. Natural Earth 1:50m admin-1 covers 9 countries; size is not a problem (low)**
- Affected Scope: S7, M4, the geopandas goal.
- Result (NE 5.2.0-pre):
  - Admin-1 at 1:50m has 294 features in 9 countries: AUS 9, BRA 27, CAN 13, USA 51, CHN 31, IND 36, IDN 33, RUS 85, ZAF 9.
  - 7 of them miss ISO: the 6 former codes from B10, plus `AU-X02~`.
  - Admin-0 at 1:50m has 242 features. 8 have `ISO_A2 = -99`; using `ISO_A2_EH` instead leaves 3 at `-99` plus `XK`.
  - WKB for 1:50m admin-0 plus admin-1 is 2.92 MiB in SQLite, far under the 25 MiB budget.
- Confirmed by: ran.
- Direction: state in M4 that subnational geometry exists only for those 9 countries in phase 1. The human should know that "geopandas support" means world countries plus 9 countries' states. N11 (Kosovo) applies here as well.

**B12. `population` becomes ambiguous at M5, and the BR projection has no provider id (medium)**
- Affected Scope: S4, Q3 provider list, README.
- Scenario: WDI exports population (`SP.POP.TOTL`), next to `wpp.population`. The BR municipal projection (Freire, Gonzaga and Queiroz 2019) is neither IBGE `dtb` nor `cnes`, and it has no provider id in the proposed list.
- Result: from M5 on, every short-name `population` in docs and user code raises, including `mundi.region(parent_id="XSA", population__gt=200_000_000)` in the README. M3 has no provider to put the projection in.
- Confirmed by: traced.
- Direction: docs and examples use qualified names from day one. Add a provider id for the projection, and register WDI columns only as qualified names, or bind them in the examples.

**B13. The README premise is wrong, but the README breaks anyway (low)**
- Affected Scope: S6, D5.
- Result: `README.md` has no `code("Brazil/Brasília")` doctest; that assertion lives in `tests/test_functions.py`. The README doctests break for other reasons:
  - `countries_dataframe` and `regions_dataframe` are dropped (D5);
  - `countries(parent_id='XSA')` returns nothing once `continent` leaves the administrative `default` hierarchy (rev2 R6);
  - short-name `population`, see B12.
- Confirmed by: ran (grep).
- Direction: rewrite the README as part of M1 and run its examples through `r2 check`.

**B14. DSL corner cases (low)**
- Affected Scope: S4.
- Scenario and result (traced):
  - S4 forbids operator names as columns, but not `__` inside a column name. A flattened frame column such as `female__0` makes the right-to-left parse ambiguous.
  - The provider id `ne` equals the operator `ne`. `regions(ne__ne_name__ne="France")` parses correctly but reads badly, and the operator set can never grow without checking provider ids too.
  - "First segment is a provider if it is installed" means `wdi__population__gt=1` without WDI installed is read as the column `wdi__population`, and the error is "unknown column" instead of "provider wdi not installed".
- Direction:
  - Forbid `__` in column names.
  - Rename `ne` to `naturalearth`.
  - Keep a registry of every published provider id, installed or not, so the error can name the package to install.

**B15. `search()` results depend on what is installed (low)**
- Affected Scope: S6 `search()`.
- Scenario: `search("Brasília")` with and without `dtb` installed. Ranking ties between equal-score candidates also need an order.
- Result: the result set and its top row change with the installed packages. `search(x).index[0]` is the fuzzy fallback leaking back in.
- Confirmed by: traced.
- Direction: the result includes the provider and the code system of each candidate. Ties break by id. The documentation says `search` is for humans and points programmatic use to `code()`.

**B16. Partitioned CSV needs a stable partition key (low)**
- Affected Scope: S5 (">10 MB partitioned").
- Scenario: partitions cut by size move rows between files when a table grows. Partition file names with accents (`São Paulo.csv`) differ between NFC and NFD on macOS HFS+.
- Result: whole-file churn in diffs, and rename noise across platforms.
- Confirmed by: traced.
- Direction: `schema.toml` declares the partition column (state code, year range), never derived from size. Partition file names are ASCII codes (`BR-SP.csv`, `2010-2019.csv`).

### Attacks that found nothing

- `os.replace` from a `.tmp` in the same directory stays on one filesystem (no `EXDEV`). Overlayfs keeps old fds valid (traced).
- Float values round-trip byte for byte through the codec settings: `-0.0`, `inf`, `5e-324`, `0.1+0.2`, and `Int64` `2**63-1` (ran).
- Embedded comma, quote, newline (with LF) and a leading space round-trip (ran).
- Sort ties cannot happen: primary keys are unique and Python sorts by code point, independent of locale.
- No municipality name repeats inside one Brazilian state, so `Country/State/MUN:Name` is always unique (ran).

---
by: Architecture

## Revision 5 (Architecture): answers to "Breaker review (round 4)"

The ADRs 0001-0013 now hold the final text. They were amended in place in this
round, with the coordinator's authorization, and each amendment is marked
"Amended in committee round 5". This comment records the reasoning. B1..B16
refer to Breaker's round-4 findings.

### Verdicts

| # | Verdict | Rule adopted (ADR) |
|---|---|---|
| B1 | Accept | The snapshot guarantee holds per process only. Workers take their own snapshot, from the files on disk when they start. `mundi.snapshot_id()` returns a hash of `(provider, data_version, st_ino)` so a parent can check that its workers match. Upgrading data while a multi-process job runs is documented as unsupported. In the child, the `register_at_fork` handler replaces every lock and drops every connection, so it never inherits a lock held at fork time (0003). |
| B2 | Accept | Supported platforms, stated in 0003. Linux and macOS on a local filesystem (ext4, xfs, btrfs, APFS, overlayfs) get the full guarantee: snapshots, and rebuilds under open readers. Windows: reading is supported, but rebuilding or upgrading while any process holds mundi is not, so stop the readers first. The writer reports `os.replace` failures with that advice. NFS, SMB and other network filesystems: reading works, the snapshot guarantee does not hold, and upgrading under readers can raise ESTALE. |
| B3 | Accept | The hatch hook records in `_mundi_meta.inputs` the path, size, mtime and sha256 of every committed input (CSV and `schema.toml`). For an editable install (detected through PEP 660 `direct_url.json`), the core compares size and mtime at snapshot time, and the hash only when those differ. A stale file gives a warning that names `uv sync`. `r2 check` always rebuilds first and fails if any committed input differs from the recorded hash (0001, 0004). |
| B4 | Accept | The codec escapes a backslash as `\\`, so the NA token `\N` is unambiguous and the literal string `\N` is written `\\N`. The writer rejects strings that are not NFC and does not normalize them silently; the build normalizes upstream text before writing. The round-trip test checks three things: bytes, `decode(encode(df))` equals `df` in values and dtypes, and every string decoded from a committed file is NFC (0004). |
| B5 | Accept | Embedded CR and LF in values are escaped (`\r`, `\n`), so a committed CSV has one record per line. `.gitattributes` sets `packages/**/data/**/*.csv text eol=lf`, and `*.toml` the same, so `core.autocrlf` cannot rewrite them (0004). |
| B6 | Accept | Provenance is normalized. Each file has one table, `_mundi_prov(prov INTEGER PRIMARY KEY, source_id, ref, method)`, and each data row carries one integer `_prov`. Measured on Breaker's BR projection file: 16.99 MiB without provenance, 28.48 MiB with three text columns, 17.44 MiB with `_prov` (21 distinct triples over 233,940 rows). It fits the 25 MiB budget. The CSV in git uses the same `_prov` key, plus a committed `_prov.csv` (0007, 0004). |
| B7 | Accept | A single untyped segment resolves only the world, continents, M49 areas, countries and their aliases. A subdivision always needs its country in front: `code("Niger")` gives the country `NE`, and `code("Nigeria/Niger")` gives the state. Because of this, a spine refresh cannot make a country name ambiguous (0010). |
| B8 | Accept | Every route to an entity returns its canonical id. `code("US-PR")`, `code("US/PR")` and `code("United States/Puerto Rico")` all give `PR`, through the `iso3166_2_dual` alias. The same applies to HK, MO, TW, AW, CW, SX, GU, VI and AS (0005, 0010). |
| B9 | Accept, the grammar changes | The final path grammar is `path := head ("/" seg)*`, where `head` is a country (or the world, a continent or an M49 area) and `seg := [SYSTEM ":"] name`. An untyped segment may only name a spine subdivision (ISO 3166-2) under the previous segment. Every segment below the spine must be typed, middle segments included: `Brazil/PI/MUN:Bom Jesus/DIST:Bom Jesus`. Each typed segment resolves among the descendants of the previous one, through a partition relation in which that system appears. An ambiguous segment raises with the candidates. This replaces the "type only on the last segment" rule from revision 3 S6 (0010). |
| B10 | Accept | pycountry keeps no subdivision history, so `mundi-spine` holds a hand-curated `former_codes.csv` with a cited source per row (ISO 3166 newsletters or the OBP change log). It starts with the six codes Natural Earth uses: IN-OR, IN-UT, IN-CT, IN-TG, ZA-GT and ZA-NL. Data packages map old codes through it. They never add aliases of their own (0005). |
| B11 | Accept, corrects the ADRs | At 1:50m, Natural Earth admin-1 covers 9 countries (AU, BR, CA, US, CN, IN, ID, RU, ZA): 294 features, 7 unmatched. Admin-0 has 242 features, 8 with `ISO_A2=-99`, reduced to 3 by using `ISO_A2_EH` plus `XK`. Both together take 2.92 MiB as WKB. M4 promises admin-0 for the world and admin-1 for those 9 countries only (0013). |
| B12 | Accept | WDI exporting `population` makes the short name ambiguous from M5 on, as ADR 0009 intends. The README examples use `wpp__population__gt`, or `mundi.bind(population="wpp.population")`. The Brazilian municipal projection (Freire et al. 2019) gets the provider id `freire2019` and its own distribution, `mundi-data-freire2019`, because of its size (0008, 0009, 0013). |
| B13 | Accept | The Brasília assertion lives in `tests/test_functions.py`, which M1 rewrites. The README is rewritten in M1 against the 1.0 API, and its examples run as doctests in `r2 check` (0010, 0013). |
| B14 | Accept | `ne` becomes `naturalearth`. Provider ids and column names may not contain `__` and may not equal an operator name; the build checks both. When a qualified name uses a provider that is not installed, the error names the distribution to install. The core ships a static table of first-party provider ids and their distributions. Otherwise the error says "no provider 'x' installed", never "unknown column" (0008, 0009). |
| B15 | Accept | `search()` orders by score descending, then `admin_level`, then id ascending, and returns a `provider` column. Its documentation says results depend on installed providers and are for people to read. `search(..., providers=[...])` scopes it. `code()` never calls `search()`. Taking `search(x).index[0]` is the user's choice, and the documentation says it is not stable (0010). |
| B16 | Accept | The partition key is declared in `schema.toml` (`partition_by = "year:10"`, or a column such as `state`). It is never derived from size. File names are ASCII: `<table>--<key>.csv`. Changing the key is a schema change (0004). |

### Pending claims, now verified

- IBGE code lengths, checked against `servicodados.ibge.gov.br/api/v1/localidades` on 2026-11-07:
  - macro-region: 1 digit (N=1, NE=2, SE=3, S=4, CO=5)
  - meso-region: 4 digits
  - micro-region: 5 digits
  - intermediate region: 4 digits
  - immediate region: 6 digits
  - municipality: 7 digits
  - district: 9 digits
  This matches ADR 0005. Meso-regions and intermediate regions share the 4-digit length (5301 in both), which confirms that each needs its own tag. The `BR-CIR` and `BR-MACSUS` codes stay minted in `ids.csv` until a source is cited (N4).
- Natural Earth admin-1 coverage at 1:50m: 9 countries, per B11. ADR 0013 is corrected.

### Spine objection

It stays closed: Breaker confirms that O1-O4 plus the N9 rule cover it.
