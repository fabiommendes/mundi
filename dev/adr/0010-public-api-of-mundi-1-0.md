---
type: adr
status: proposed
tags: [phase-1, committee]
created: 2026-11-07
creator: Architecture
---

# Public API of mundi 1.0

Source: RFC D5, revision 2 R9, revision 3 S6, revision 4 N10. Breaker findings F2, F18, F19, R9, R10.

## Context

The legacy `code()` resolves by substring match and row order: `code("Ira")` returns `AE`, and `code("Brazil/35")` returns a non-existent id (F2). Per-region attribute access is about 95 times slower than a batch read (F18). `hasattr` raises `ValueError` (F19). Names are not unique inside a country (5473 in Brazil), and accent folding merges distinct names (R9, R10).

## Options considered

For `code()` paths:

- (a) a documented type-preference order;
- (b) a mandatory code-system tag below the spine;
- (c) move paths to `search()`.

## Decision

- Public 1.0 surface:
  - `region`, `code`, `regions`, `countries`, `search`, `providers`, `provenance`, `verify`, `bind`, `close`;
  - `Region`, `RegionSet`, the `DataFrame.mundi` accessor;
  - `RegionSet.to_geodataframe()` and `df.mundi.geometry(...)` with `mundi[geo]`.
  The version becomes 1.0.0.
- Dropped: `mundi.db`, `mundi.pipeline`, `mundi.plugins.*`, `regions_dataframe`, `countries_dataframe`, `country_id`, the `.demography` accessor (it may come back as an optional helper of a provider), and the stub methods.
- Filter DSL operators form a closed set: `eq ne gt ge lt le in isnull`, with no chaining. `regions(valid_at=...)` reaches retired regions.
- `code()` accepts:
  - an id;
  - ISO alpha-2, alpha-3 and numeric codes, and M49;
  - a spine name;
  - an alias;
  - a path made of spine regions;
  - a path whose last segment is tagged with a code system (`"Brazil/MUN:Brasília"`). This is option (b).
  An untyped segment below the spine raises an error that hints at the systems where the name exists. With a type, a provider that is not installed raises an error naming it. Untyped answers come from the spine only, so they do not change when packages are installed. There is no type preference.
- Name matching runs in this order:
  1. exact match on `casefold(NFC(name))`, which is accent-sensitive;
  2. declared aliases;
  3. `name_key` (NFKD, marks stripped, plus a transliteration table), which only yields candidates.
  More than one candidate raises `AmbiguousRegion`, a `LookupError`. Fuzzy matching lives in `search()`, which returns ranked candidates.
- Reads go batch-first through one primitive, `select(cols, ids)`:
  - one statement per provider table, with ids bound through `json_each`;
  - non-`str` ids raise `TypeError`;
  - the result is reindexed to the input order, with duplicates kept and NA where there is no value.
  `RegionSet` and the accessor call it once per call. `Region.__getitem__` is a single indexed lookup. `RegionSet.prefetch(cols)` serves loops.
- An unknown attribute raises `AttributeError`. A missing value is `None` on a `Region` and `pd.NA` in frames.
- `RegionSet.aggregate(col, weights=...)` replaces the `pop-sum` and `pop-mean` modes.

## Consequences

- Breaks 0.x: ids, `code("Brazil/Brasília")` (it now raises), and the removed functions.
- Each of these rules gets a spec before M1 implementation. The spec carries Breaker's F2 cases as tests.
