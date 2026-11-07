---
type: issue
status: backlog
tags: [m1]
relatedTo: [core-reads-select-dtype-casts-column-names-dsl-region-and-regionset, 0010-public-api-of-mundi-1-0]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
---

# Core reads: select, dtype casts, Region and RegionSet

Part (a) of the split of `core-reads-select-dtype-casts-column-names-dsl-region-and-regionset` (Breaker M1 plan review). Implements ADR 0002 (dtype casts) and ADR 0010 (batch reads, `Region`, `RegionSet`). Modules `mundi/_select.py` and `mundi/region.py`.

Depends on: `core-provider-discovery-snapshot-connection-policy-and-providers`. Wave 4.

## Scope
- `select(cols, ids)`:
  - one statement per provider table, ids bound through `json_each`;
  - non-`str` ids raise `TypeError`, because raw sqlite silently matches zero rows for them;
  - the result is reindexed to the input order, duplicates kept, NA where there is no value;
  - results are cast to schema dtypes, with `string` as `StringDtype("python", na_value=pd.NA)`.
- `Region`:
  - immutable and interned;
  - `__getitem__` is one indexed lookup;
  - an unknown attribute raises `AttributeError`, so `hasattr(region, "shape") is False` (F19);
  - a missing value is `None`.
- `RegionSet`: set semantics, a working `hash`, `to_dataframe`, `prefetch`, `max`, `min`, `aggregate(col, weights=)`.
- Additive aggregation over an overlay raises.
- `valid_at` uses half-open validity, and default reads see regions valid today.

## Acceptance criteria
- Dtype and NA tests on pandas 2.2 and 3.x: without the cast, pandas 3 `str` gives `nan`; with it, the result is `pd.NA`.
- A `select` of 50,000 ids takes under 0.2 s.
- 5570 lookups in a Python loop take under 0.5 s.
- `RegionSet` is hashable.

---
by: Architecture

Scope change, committee round 9 (Breaker C9.6, spec REQ-62): `region("BR").parent == region("XX")`.
