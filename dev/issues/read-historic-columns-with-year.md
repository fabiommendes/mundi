---
type: issue
status: in_progress
tags: [m2, api]
relatedTo: [reading-historic-id-year-columns, regionset-aggregate-without-year-sums-partial-coverage-silently, 0010-public-api-of-mundi-1-0]
kind: task
priority: high
milestone: M2
created: 2026-12-15
creator: Coordinator
---

# Read historic columns with year=

Implement RFC `reading-historic-id-year-columns`, items 1-18 (accepted, revision 4). It blocks the `wpp` provider.

## Acceptance criteria
- `mundi.select(cols, ids, *, bind=None, year=None)` is public. `Region.get`, `RegionSet.to_dataframe`, `RegionSet.aggregate` and `df.mundi.select` take `year=` as the RFC states.
- The schema loader and the core import check enforce the keys of item 7, for both universes. `_mundi_columns` does not store the key, so the import check reads `PRAGMA table_info`.
- `aggregate` is missing when any member lacks a value, with and without `year=`, unless `skipna=True`. This closes issue `regionset-aggregate-without-year-sums-partial-coverage-silently`.
- `_Catalog.refs` is keyed by name only today; the universe must be part of the key, with a test that reads the same name with and without `year=` in both orders.
- Tests cover a provider with the same column name in both universes, short names across two providers, the `(id, year)` accessor cases and the empty inputs, on pandas 2.2 and 3.
- The README documents `year=` and the new `aggregate` rule, and says that a world total comes from `XX`.
- `select` over 5,570 ids x 50 years is measured and reported. The target is 0.5 s; a simple prototype took 0.8-1.2 s. It is not a unit test.
