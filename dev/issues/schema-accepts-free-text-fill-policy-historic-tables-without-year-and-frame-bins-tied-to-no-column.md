---
type: issue
status: backlog
tags: [breaker, m1, wave1]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
---

# schema accepts free-text fill_policy, historic tables without year, and frame bins tied to no column

`load_schema` and `TableSchema` accept three things the ADRs restrict:

```python
TableSchema(name="x", primary_key=("id",), columns=(ColumnSpec("id", "string"),),
            fill_policy="bogus")                       # accepted; ADR 0011 allows none | sum_children(<partition relation>)
TableSchema(name="x", primary_key=("id",), columns=(ColumnSpec("id", "string"),),
            universe="historic")                       # accepted without a year column in the key
TableSchema(name="x", primary_key=("id",),
            columns=(ColumnSpec("id", "string"), ColumnSpec("pop", "Int64")),
            kind="frame", bins=FrameBins((0, 5, 10), True))   # accepted: bins tied to no column
```

Expected:
- `fill_policy` matches `none` or `sum_children(<identifier>)`;
- `universe = "historic"` requires an `Int64` column `year` in the primary key;
- a frame declares which columns are its bin columns, one per bin (or a naming rule), checked against `edges` and `open_last`. Otherwise C0004.1 ("joining frames with different edges is an error") has nothing reliable to compare.
