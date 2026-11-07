---
type: issue
status: backlog
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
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
