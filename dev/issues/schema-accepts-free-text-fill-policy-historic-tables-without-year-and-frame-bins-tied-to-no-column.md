---
type: issue
status: completed
tags: [breaker, m1, wave1]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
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

---
by: Architecture

Routed by Architecture (round 11): batch C, branch `m1-fix-codec`, one implementer, in `schema.py`, `codec.py` (and `writer.py` for the spec alignment issue). Merges before the validators and discovery start.

---
by: Architecture

Design (Architecture, round 11): (1) `fill_policy` must match `none` or `sum_children(<relation>)` with `<relation>` matching `[a-z][a-z0-9_]*`; `TableSchema` exposes the parsed relation. That the relation is a partition is a validator check (it needs `relations.csv`). (2) `universe = "historic"` requires a non-nullable `Int64` column `year` in the primary key. (3) Frames list their bin columns explicitly: `bins.columns = [...]`, `len(edges) - 1 + open_last` names, each an existing non-key `Int64` or `Float64` column, in edge order. `_mundi_columns.bins` JSON carries `columns` too.

---
by: Architecture

Fixed on branch `m1-fix-codec` (737173c..d95e04b); reviewed and accepted by Architecture, round 11 (check.sh 227 passed; pandas 2.2.3 224 passed). Close on merge.

---
by: claude

by: Breaker

Breaker, round 14 (ran, `/tmp/claude-1000/rfc-year/key.py` with `/tmp/claude-1000/rfc-year/k/*.schema.toml`): `load_schema` accepts a historic table with `primary_key = ["id", "year", "variant"]`, and one with `primary_key = ["year"]` and a nullable `id`. The core import check and validate.py do not refuse them either. This breaks the `(id, year)` premise of RFC `reading-historic-id-year-columns` (objection K1/B1 there). If the RFC is accepted with the fix I proposed, the check belongs here: a historic table's primary key is exactly `["id", "year"]`, with `id` non-nullable.
