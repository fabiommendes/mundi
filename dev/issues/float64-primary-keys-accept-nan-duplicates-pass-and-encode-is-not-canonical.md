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

# Float64 primary keys accept NaN: duplicates pass and encode is not canonical

A `Float64` primary key accepts `nan` as a value (`nan_is_value` for Float64), but NaN never compares equal. Two NaN keys pass the duplicate check, and the sort order depends on the input order, so `encode` is not canonical.

```python
sf = TableSchema(name="f", primary_key=("k",),
                 columns=(ColumnSpec("k", "Float64", nullable=False), ColumnSpec("v", "Int64")))
d1 = pd.DataFrame({"k": pd.arrays.FloatingArray(np.array([nan, 1.0, nan]), np.zeros(3, bool)),
                   "v": pd.array([1, 2, 3], dtype="Int64")})
encode(d1, sf)                                                 # b'k,v\nnan,1\n1.0,2\nnan,3\n'  (duplicate key accepted)
encode(d1, sf) == encode(d1.iloc[[2, 1, 0]].reset_index(drop=True), sf)   # False
```

Expected: the schema loader refuses `Float64` (and `wkb`) primary-key columns, or the codec refuses NaN in a key.
