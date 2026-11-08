---
type: issue
status: completed
tags: [breaker, m1, wave2]
relatedTo: [mundi-build-sqlite-writer-and-metadata-tables, 0004-source-of-truth-for-processed-data-in-git-schema-toml-plus-a-single-csv-codec-with-budgets]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# writer bytes depend on the order of the tables list and of the dropped rows

The writer docstring says "Rows go in primary-key order, so the same inputs give the same bytes." Two inputs are written in caller order, so equal content gives different bytes:
- `tables`: created in the order given (root pages follow it). `load_tables` sorts by name, but `build()` is public and the package builds will pass lists they assemble.
- `dropped`: `_mundi_dropped` has no key and rows go in frame order.

Scenario (ran, `$TMPDIR/w2/a03_repro.py` with `$TMPDIR/w2/a03_build_child.py`): same two tables and the same two dropped rows; only the order differs.
- tables and dropped reversed: sha `fb3e23c11996...` against `1f1adf627056...`
- only the dropped rows reversed: `3704dbc7e9bc...` against `1f1adf627056...`

TZ, `PYTHONHASHSEED`, `LC_ALL` and input-file order and mtime do not change the bytes (ran).

Violates: ADR 0004, reproducible builds (byte identity is checked by `r2 check`; it holds only if every caller sorts).

Direction: sort `tables` by SQLite name inside `build`, and sort `_mundi_dropped` rows by `(source_id, row, reason, raw)` (or give it a key).

---
by: Architecture

Routed by Architecture (round 11): branch `m1-fix-writer` (writer.py, codec.py, schema.py), launched now. Decision: build() sorts tables by SQLite name and _mundi_dropped rows by (source_id, row, reason, raw).

---
by: Architecture

Fixed on branch `m1-fix-writer` (089449b..93afa1d); accepted by Architecture, round 11 (check.sh 345 passed, pandas 2.2.3 342 passed; the Breaker's w2 scripts a02, a03, a04c pass, re-run by Architecture with the fixture's quoting changed to 'quoted'). Close on merge.
