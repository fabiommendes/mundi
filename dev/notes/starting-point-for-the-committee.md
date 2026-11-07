---
type: note
status: open
kind: research
tags: [committee, context]
created: 2026-11-07
creator: claude
---

# Starting point for the committee

# Starting point for the committee

Written by the coordinating session on 2026-11-07 after reading every repository
in `~/git/review/mundi/` (the review checkout). It is the only context the
committee gets besides the code itself.

## What was imported

- Root: the `mundi` core, last commit June 2021 (branch `development`), history
  preserved; the CIA Factbook HTML dump, `docs/_build` and notebooks were
  filtered out of history (the review clone had a 66 MB `.git`).
- `packages/mundi-ztmp-2020`: the previous version of mundi (May 2020),
  dataframe-only API (`df.mundi.extend(...)`, `df.mundi.select(...)`).
  Subtree, history preserved.
- `packages/mundi-demography`, `packages/mundi-healthcare`,
  `packages/mundi-contact-matrix`: 2020 plugins written against the old API.
  Subtrees, history preserved. Demography and healthcare were later absorbed
  into the core.
- `packages/mundi-ibge`, `mundi-wb`, `mundi-epidemic`, `mundi-factbook`,
  `pycountry_un`: siblings that had no git history; copied without their raw
  `data/` and `book/` folders. `mundi-wb` and `mundi-epidemic` contain the same
  code. `mundi-contact-matrix` is a byte-for-byte copy of `pycountry_un` with a
  0-byte `Table_S1.xls`: nothing there.

## The idea worth keeping (core)

- Every region has a string id: `XX` (world), `XSA`... (continents), `BR`
  (country, ISO alpha-2), `BR-DF` (ISO subdivision), `BR-5300108` (IBGE
  municipality), `BR-SUS:5301` (alternative hierarchies). Table `region` holds
  name, type/subtype, codes, `parent_id`, `country_id`, `level`. Table
  `region_m2m` holds parallel hierarchies (`default`, `continent`,
  `sus_region`), so Russia can be in Europe and Asia.
- Three access layers over a local SQLite (`~/.local/lib/mundi/db.sqlite3`):
  `mundi.region("BR")` / `mundi.code("Brazil/Distrito Federal")` resolve names,
  ISO2/ISO3, numeric codes and paths to the canonical id; `Region` is an
  immutable singleton whose attributes are fetched lazily (`br.population`,
  `br.age_pyramid`). `mundi.regions(type="state", country="BR",
  population__gt=...)` is a Django-like query DSL returning a `RegionSet`
  (`aggregate`, `max`, `min`, `to_dataframe`). The pandas accessor
  `df.mundi[["region", "population"]]` and `df.mundi[..., cols]` enrich any
  dataframe indexed by region id with columns from the core or from plugins.
- Storage split: scalar columns in SQL (queryable), multi-column blobs such as
  age pyramids in HDF5, and computed columns composing others. A global
  registry of columns per "universe" (`REGION` keyed by id, `HISTORIC` by
  id+year, `ARBITRARY`).
- Data pipeline: `mundi-data/data/<REGION>/<plugin>/prepare.py` scripts (run via
  `exec`) produce per-region chunks; `Collector` concatenates, deduplicates
  preferring more specific chunks and applies fill policies (sum children...);
  `Importer` writes SQL or HDF5. Plugins (`db.Plugin`) declare tables and are
  discovered through the `mundi_plugins` entry point.

## Verified state of the core (ran it)

- HEAD does not run: `Data.cli()` calls `data.save()` with no argument but
  `Data.save(self, data, validate=True)` requires it (`mundi/pipeline/data.py`).
  The pipeline fails at the first `prepare`, so the whole test suite depends on
  a database that cannot be built.
- `filling_policies.agg_children` is defined twice; the second (with debug
  prints) shadows the real one, so `SUM_CHILDREN` is a no-op.
- Dead or broken code: `config.mundi_dataframe` uses undefined names;
  `mundi_cdn_url` ends in `...`; `HealthcarePlugin` declares no `tables` and
  raises at init; `plugins/pydemic.py` and `tests/_test_composite_region.py`
  import a `pydemic` package that is not here; `docs/index.rst` is a copy of
  the sidekick docs.
- Dependencies are stale: `sidekick` (the author's own library) breaks on
  Python >= 3.10 (`singledispatch` on `typing.Mapping`); needs `sqlalchemy<2`
  (`query.values()`, `.get()`), `pandas<2` (`.any(1)`, pickled `StringDtype`
  bug worked around in `utils.fix_string_columns_bug`), `pkg_resources`. The
  environment that imports is Python 3.8, pandas 1.5, sqlalchemy 1.4.
- Chunks and `build/databases` are `.pkl.gz`: fragile across pandas versions
  and unsafe to distribute.
- Country source is `pycountry`, which the README itself calls outdated.

## Decisions the human already took

- Monorepo here; `mundi` core at the root, each sibling in its own subtree.
- Python floor may rise (3.11+ or higher if the committee finds it relevant).
- Independent PyPI packages: `mundi` (core) and one `mundi-data-*` per source,
  shipping only processed data. Raw sources are downloaded locally and never
  enter the main package nor git.
- `pycountry_un` becomes `mundi-data-un` (UN WESP 2020 lists: development
  status, sub-region, income group; today hardcoded ISO3 sets wrapped in
  `pycountry.db.Database`). Drop the pycountry wrapper.
- `mundi-contact-matrix` is discarded.
- CIA Factbook enters as a data source but is designed from scratch.
- Goals: put mundi in a usable state with the data-loader plugins working in
  every case; add at least one new data source; add geopandas support with
  some free geographic sources bundled.
- Repository follows the r2 scheme (glossary, `dev/*`), language level 3.

## Committee rules (from the human)

- Two permanent members (personas `architecture` and `breaker`), coordinated
  by the main session. The committee decides the hard questions at a high
  level and delegates exploration, specs and implementation to disposable
  subagents.
- Responsibilities may be assigned to a member; a member who needs help with a
  decision asks the committee's opinion.
- Members review every implementation plan; any member may object and open a
  vote to settle a topic without consensus.
- Final decisions become ADRs (`r2 adr new`); designs are RFCs; contracts are
  specs; work items are issues.
