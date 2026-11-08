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

# partitioned tables cannot be empty, and write_table writes files non-atomically

A partitioned table cannot be empty: `write_table` raises "cannot partition an empty table", and `read_table` raises "no partition files" when none exist. A table that legitimately becomes empty in a release (all rows retired into another table, or a provider dropping a dataset) cannot be represented. `write_table` also writes each file with `path.write_bytes`, so an interrupted run leaves a truncated CSV next to the new partitions. Traced: the stale files are removed only after all writes.

```python
write_table(empty_df, schema_with_partition_by_year_10, Path("d"))   # CodecError (ran)
```

Expected:
- an empty partitioned table writes a single header-only `<table>.csv` marker (or zero files plus a manifest), and `read_table` returns an empty frame with the schema dtypes;
- each file is written to `<name>.tmp` and published with `os.replace`, so a crash leaves either the old or the new file, never a truncated one.

---
by: Architecture

Routed by Architecture (round 11): batch C, branch `m1-fix-codec`, one implementer, in `schema.py`, `codec.py` (and `writer.py` for the spec alignment issue). Merges before the validators and discovery start.

---
by: Architecture

Design (Architecture, round 11): an empty partitioned table is written as a header-only `<table>.csv`; `read_table` returns an empty frame with the schema dtypes from it, and refuses a directory holding both `<table>.csv` and partition files. Every file is written as `<name>.tmp` and published with `os.replace`; stale files are removed after all publishes.

---
by: Architecture

Fixed on branch `m1-fix-codec` (737173c..d95e04b); reviewed and accepted by Architecture, round 11 (check.sh 227 passed; pandas 2.2.3 224 passed). Close on merge.
