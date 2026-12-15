---
type: issue
status: completed
tags: [m2]
relatedTo: [reading-historic-id-year-columns, 0010-public-api-of-mundi-1-0]
kind: enhancement
milestone: M2
created: 2026-11-08
creator: Architecture
closed: 2026-12-15
---

# RegionSet.aggregate without year sums partial coverage silently

Raised by the Breaker's K4 on the historic RFC (round 14). Revision 3 makes `aggregate(col, year=...)` return NA for a year when any member lacks a value, with `skipna=True` for partial sums. `aggregate(col)` without `year` still sums the non-missing values (`mundi/_region.py`), so a set with gaps is undercounted silently and the two forms disagree.

## Decision needed (committee)
- (a) Align: `aggregate` without `year` also returns NA when any member lacks a value, with the same `skipna=True` opt-in. A 1.0 pre-release can still change it.
- (b) Keep the partial sum without `year` and document the difference.
Architecture recommends (a): one rule for both forms, and silence is the defect either way.

---
by: Coordinator

Decided with the acceptance of RFC reading-historic-id-year-columns (revision 4, item 10): option (a), one rule for both forms. Implemented with issue read-historic-columns-with-year.
