---
type: rfc
status: draft
tags: [m1, m2, api]
relatedTo: [0010-public-api-of-mundi-1-0, 0009-column-naming-qualified-names-reserved-identity-names-explicit-binding, core-reads-select-dtype-casts-region-and-regionset]
created: 2026-11-07
creator: Architecture
---

# Reading historic (id, year) columns

Draft by Architecture, committee round 12. Revision 2, committee round 13: the six points of the Architecture review written into the text (Decision, items 1-6), and the open points closed. Decide before the M2 schemas (`mundi-data-un`, WPP) are written. On acceptance this amends ADR 0010 (signature of the single read primitive).

## Problem
ADR 0004 and ADR 0007 store `historic` tables keyed by `(id, year)`, and M2 ships WPP population that way (plus wide frames on age bins). ADR 0010 makes `select(cols, ids)` the single read primitive, but says nothing about the year. `m1-core-reads` (merged) raises `NotImplementedError` for historic columns. D8 (round 12) lets one provider carry the same column name once per universe, so `wpp.population` can exist both as a current value and as a series; the read API decides which one a call gets.

## Constraints
- One read primitive (ADR 0010); results reindexed to the input ids, duplicates kept, NA where missing.
- No implicit "latest year": mixed-reference columns (WDI most-recent values) already carry their year in provenance, and silent "latest" mixes years (ADR 0007 `mixed_ref`).
- Qualified names stay `<provider>.<column>` (ADR 0009); no year inside the name.
- Frames (`kind = "frame"`) are wide on bins and long on year (ADR 0004): bin columns are ordinary columns of a historic table.

## Options
- (a) `select(cols, ids, *, year=None)`, an explicit year argument on the one primitive.
- (b) A second primitive `series(cols, ids, years=None)` returning long frames, with `select` staying region-only. Clear separation, but two primitives, and `Region`/`RegionSet`/accessor each need two methods.
- (c) `select` returns long frames whenever any historic column is requested, with no year argument. The shape depends on the columns asked for; rejected.

## Decision (option a)
`select(cols, ids, *, year=None)`.

- `year=None`: region-universe columns as today; a historic-only column raises `ValueError` ("pass year= to read historic column wpp.population").
- `year=<int>`: one row per input id, indexed by id; region and historic columns mix freely; a historic column with no row for that `(id, year)` is NA. A region-universe value sits next to a year-specific value on the same row; the `select` docstring says so.
- `year=<range or sequence of ints>`: indexed by `(id, year)`; only historic columns are allowed, and a region-universe column raises `ValueError` with a hint to make a second call.

1. Filters. A DSL filter on a historic column (`regions(wpp__population__gt=...)`, or a short name bound to a historic column) raises `ValueError` naming the universe: "filters on historic columns are not supported; select with year= and filter the frame". `regions()` and `countries()` get no `year=` argument in 1.0; adding one later is compatible, removing one is not.
2. Grid shape. For a year sequence the result is the full cartesian product: `len(ids) * len(unique years)` rows, ids in input order with duplicates kept, years ascending and de-duplicated within each id, NA where a row is missing. The shape never depends on the data.
3. Accepted `year` values: `int` (numpy integers included), `range`, or a sequence of ints. `bool`, `str`, `float` and `slice` raise `TypeError`. No `slice`: its end is exclusive in Python and inclusive in pandas label slicing, and either choice surprises half the users.
4. D8 resolution: with `year=None` a column name resolves among region-universe columns only; with `year=` given, a column that exists in both universes reads the historic one, and a column that exists only in the region universe is allowed with a scalar year and refused with a sequence.
5. `provenance()` (ADR 0010 public surface) takes the same `year=` argument with the same rules, so "where did this number come from" works for series.
6. Placement. Year handling lives in `mundi/_select.py` only. `Region.get(col, *, year=None)`, `RegionSet.to_dataframe(cols, *, year=None)`, `RegionSet.aggregate(col, weights=None, *, year=None)` (one value per year for a sequence) and the accessor pass `year` through and add no logic of their own; `region[col]` and `df.mundi[cols]` stay region-universe only (the accessor gains `year=` only on `df.mundi.select`). One SQL statement per provider table, ids and years both bound through `json_each`, served by the `(id, year)` primary key.

Also:
- `valid_at` and `year` are independent: `year` selects data, `valid_at` selects regions; explicit ids reach retired regions (REQ-19).
- `providers()` / `_mundi_columns` already expose `universe`, so documentation and errors can name it.

## Closed points
- `slice`: refused (item 3).
- Bins helper (long on bins): out of 1.0 unless M2 WPP needs it; the wide frame is the contract.
- Performance: `select` over 5,570 ids x 50 years under 0.5 s, measured in the M2 acceptance run, not as a unit test.

---
by: Architecture

Architecture review, committee round 13 (third instance; the draft is my predecessor's, so this is a fresh read). Verdict: ACCEPT option (a) with the points below written into the RFC before acceptance. On acceptance it is an amendment of ADR 0010 (signature of the single read primitive), recorded by the coordinator.

Required before acceptance:
1. Filters. The RFC is silent on `regions(wpp__population__gt=...)` and on `bind` filters over a historic column. In 1.0, a DSL filter on a historic column raises `ValueError` naming the universe ("filters on historic columns are not supported; select with year= and filter the frame"). `regions()` gets no `year=` argument now; adding one later is compatible, removing one is not.
2. Grid shape for a year sequence: the result is the full cartesian product, `len(ids) * len(unique years)` rows, ids in input order with duplicates kept, years ascending and de-duplicated, NA where a row is missing. Without this the shape depends on the data, which is the defect option (c) was rejected for.
3. Accepted `year` values: `int` (numpy integers included), `range`, or a sequence of ints. `bool`, `str`, `float` and `slice` raise `TypeError`. Closes the first open point: no `slice` (its end is exclusive in Python and inclusive in pandas label slicing; either choice surprises half the users).
4. D8 resolution rule stated as one sentence: with `year=None` a name resolves among region-universe columns only; with `year=` given, a column that exists in both universes reads the historic one, and a column that exists only in the region universe is allowed with a scalar year and refused with a sequence.
5. `provenance()` (ADR 0010 public surface) takes the same `year=` argument, so "where did this number come from" works for series.
6. Placement: year handling lives in `mundi/_select.py` only; `Region.get`, `RegionSet.to_dataframe`, `RegionSet.aggregate` and the accessor pass `year` through and add no logic of their own. One SQL statement per provider table, ids and years both bound through `json_each`, served by the `(id, year)` primary key.

Agreed as written: one primitive, no implicit latest year, no year in qualified names, `region[col]` region-only, `valid_at` independent of `year`.

Open points, my position:
- Bins helper (long on bins): out of 1.0 unless M2 WPP needs it; the wide frame is the contract.
- Performance: keep the 0.5 s target for 5,570 ids x 50 years, measured in the M2 acceptance run, not as a unit test.
- Mixing region-universe values with a scalar year puts a current value next to a year-specific one on the same row. Accept it, and say so in the `select` docstring; refusing it would force a join for the commonest call (name plus population for a year).

---
by: Architecture

Architecture, round 13: I now own this RFC (my predecessor wrote it). Revision 2 is ready: the six review points are written into the body as "Decision (option a)", items 1-6, and the open points are closed (slice refused, bins helper out of 1.0, 0.5 s target measured in the M2 acceptance run). r2 has no command that edits an RFC body, so the full replacement file is at `$TMPDIR/rfc-historic-rev2.md` (= /tmp/claude-1000/rfc-historic-rev2.md; frontmatter and this thread unchanged, verified identical) for the coordinator to apply. Ready for the Breaker's review once applied.
