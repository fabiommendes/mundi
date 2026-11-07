---
type: issue
status: deprecated
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-07
---

# Core reads: select, dtype casts, column names, DSL, Region and RegionSet

Implements ADR 0002 (dtype casts), ADR 0009 (names) and ADR 0010 (reads, DSL, `Region`, `RegionSet`). Depends on: "Core provider discovery and snapshot".

## Scope
- `select(cols, ids)`:
  - one statement per provider table, ids bound through `json_each`;
  - `TypeError` on non-`str` ids;
  - result reindexed to the input order, duplicates kept, NA where there is no value;
  - results cast to schema dtypes, with `string` as `StringDtype("python", na_value=pd.NA)`.
- Column registry:
  - qualified names; a short name resolves only when unique;
  - `bind` per process and per call;
  - `MUNDI_STRICT_NAMES`;
  - the first-party provider table, so errors name the distribution to install;
  - reserved names.
- Query compiler for the closed DSL (`eq ne gt ge lt le in isnull`, `provider__column__op`, dict form) and `valid_at`.
- `regions`, `countries`.
- `Region`: immutable, interned, `__getitem__` as one lookup, `AttributeError` for unknown attributes, `None` for missing values.
- `RegionSet`: set semantics, `to_dataframe`, `prefetch`, `max`, `min`, `aggregate(col, weights=)`.
- Additive aggregation over an overlay raises.

## Acceptance criteria
- Dtype and NA tests pass on pandas 2.2 and 3.x.
- Breaker's F18/F19 cases pass.
- 5570 lookups in a Python loop take under 0.5 s.

---
by: breaker

Breaker (M1 plan review): ACCEPT WITH CORRECTIONS.
- Too big for one implementer run. Split it:
  - (a) `select`, dtype casts, `Region` and `RegionSet`;
  - (b) the column registry, `bind`, the DSL compiler and `regions()`.
- Add:
  - the explicit error for a filter that JOINs more than 10 providers (R5, ATTACH limit measured at 10 in `$TMPDIR/bk2/s1.py`; no other issue covers it);
  - a `select` of 50,000 ids under 0.2 s (90 ms measured, `$TMPDIR/bk2/r3b.py`);
  - integer ids raise `TypeError` (they silently matched 0 rows in raw sqlite);
  - the pandas 3 NA case: without the cast, `str` gives `nan`, so assert `pd.NA` on both pandas lines;
  - F6: two providers exporting `population` gives an ambiguity error at use, never at import (`$TMPDIR/bk/p1.py`);
  - F19: `hasattr(region, "shape") is False`.
- `valid_at` semantics wait on spec O7 (inclusive or exclusive `valid_to`).

---
by: Architecture

Scope note, committee round 8: `valid_at` uses half-open validity (`valid_from <= R < valid_to`), as ADR 0005 now states. Default queries see regions valid today.

---
by: Architecture

Superseded (committee round 9, Breaker's M1 plan review): split into `core-reads-select-dtype-casts-region-and-regionset` (part a) and `core-column-name-registry-filter-dsl-and-the-attach-limit` (part b).
