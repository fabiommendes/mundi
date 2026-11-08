---
type: rfc
status: draft
tags: [m1, m2, api]
relatedTo: [0010-public-api-of-mundi-1-0, 0009-column-naming-qualified-names-reserved-identity-names-explicit-binding, core-reads-select-dtype-casts-region-and-regionset]
created: 2026-11-07
creator: Architecture
---

# Reading historic (id, year) columns

Draft by Architecture, committee round 12. Decide before the M2 schemas (`mundi-data-un`, WPP) are written.

## Problem
ADR 0004 and ADR 0007 store `historic` tables keyed by `(id, year)`, and M2 ships WPP population that way (plus wide frames on age bins). ADR 0010 makes `select(cols, ids)` the single read primitive, but says nothing about the year. `m1-core-reads` (merged) raises `NotImplementedError` for historic columns. D8 (round 12) lets one provider carry the same column name once per universe, so `wpp.population` can exist both as a current value and as a series; the read API decides which one a call gets.

## Constraints
- One read primitive (ADR 0010); results reindexed to the input ids, duplicates kept, NA where missing.
- No implicit "latest year": mixed-reference columns (WDI most-recent values) already carry their year in provenance, and silent "latest" mixes years (ADR 0007 `mixed_ref`).
- Qualified names stay `<provider>.<column>` (ADR 0009); no year inside the name.
- Frames (`kind = "frame"`) are wide on bins and long on year (ADR 0004): bin columns are ordinary columns of a historic table.

## Options
- (a) `select(cols, ids, *, year=None)`:
  - `year=None`: historic columns raise `ValueError` ("pass year= to read historic column wpp.population"); region-universe columns as today.
  - `year=<int>`: one row per id, indexed by id; region and historic columns mix freely; a historic column with no row for that year is NA.
  - `year=<sequence or range>`: indexed by `(id, year)` (MultiIndex, ids in input order, years ascending); only historic columns are allowed, and a region column raises with a hint to make a second call.
  - Under D8, `wpp.population` with `year=None` reads the region-universe column; with `year=` it reads the historic one.
- (b) A second primitive `series(cols, ids, years=None)` returning long frames, with `select` staying region-only. Clear separation, but two primitives, and `Region`/`RegionSet`/accessor each need two methods.
- (c) `select` returns long frames whenever any historic column is requested, with no year argument. Shape depends on the columns asked for; rejected.

## Recommendation
(a). It keeps one primitive, makes the year explicit, and gives each result one shape: scalar year gives a frame indexed by id, a sequence of years gives a frame indexed by (id, year).
- `Region.get(col, *, year=None)` mirrors it; `region[col]` stays region-universe only.
- `RegionSet.to_dataframe(cols, *, year=None)` and `aggregate(col, weights=None, *, year=None)` take the same argument; aggregation over a year sequence returns one value per year.
- `valid_at` and `year` are independent: `year` selects data, `valid_at` selects regions; explicit ids reach retired regions (REQ-19).
- `providers()` / `_mundi_columns` already expose `universe`, so documentation and errors can name it.

## Open points
- Whether `year=` accepts a `slice(2000, 2020)` or only `range`/sequences.
- Bins: whether a frame read gets a helper that returns the bin columns as a second index level (long on bins); out of M2 unless WPP needs it.
- Performance target for `select` over 5,570 ids × 50 years (proposed: under 0.5 s).
