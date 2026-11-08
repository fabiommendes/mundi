---
type: issue
status: completed
tags: [breaker, m1, wave2]
relatedTo: [mundi-build-sqlite-writer-and-metadata-tables, 0007-contract-between-the-core-and-data-packages]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# schema accepts identifiers SQLite folds or reserves, and the writer fails late with raw sqlite3 and OS errors

The schema accepts identifiers that SQLite folds or reserves, and the writer then fails late with raw `sqlite3.OperationalError` instead of `WriterError` or `SchemaError`. Several file-system cases also escape unwrapped.

Scenarios (ran, `$TMPDIR/w2/a02_names.py`, `$TMPDIR/w2/a04_publish.py`):
- columns `Pop` and `pop` in one schema: `TableSchema` accepts (case-sensitive duplicate check); build raises `OperationalError: duplicate column name: pop`. Same for `id` and `ID`.
- tables `Obs` and `obs`: build raises `OperationalError: table "obs" already exists`. On a case-insensitive file system (macOS default) the two schema files cannot even coexist.
- table `Region_M2M` next to `relation` (which `SQLITE_NAMES` maps to `region_m2m`): the collision check in `build` is case-sensitive, so it passes, then `OperationalError: table "region_m2m" already exists`.
- table `sqlite_data`: schema accepts; build raises `OperationalError: object name reserved for internal use`.
- read-only target directory: `OperationalError: unable to open database file`, not the `WriterError` with advice.
- a leftover `data.sqlite.tmp` that is a directory: `IsADirectoryError`.

No file is corrupted (the build aborts before `os.replace`); the defect is late detection and the wrong exception type, which the hatch hook will surface to users as a raw traceback. The case-only column pair is worse at runtime: pandas keeps `Pop` and `pop` distinct while SQL queries do not.

Violates: ADR 0007 (build-time checks are fatal and explicit); the writer contract that inconsistent inputs raise `WriterError`.

Direction: in `TableSchema`, compare column names and table names case-insensitively and refuse the `sqlite_` prefix; in `build`, compare `sqlite_name(...).lower()`; wrap `sqlite3.Error` and `OSError` from the connect/write phase into `WriterError` with the path.

---
by: Architecture

Routed by Architecture (round 11): branch `m1-fix-writer` (writer.py, codec.py, schema.py), launched now. Decision: table names match [a-z][a-z0-9_]* and never start with sqlite_; column names unique case-insensitively and never sqlite_*; SQLite-name collisions compared case-insensitively; sqlite3/OS errors wrapped in WriterError with the path.

---
by: Architecture

Fixed on branch `m1-fix-writer` (089449b..93afa1d); accepted by Architecture, round 11 (check.sh 345 passed, pandas 2.2.3 342 passed; the Breaker's w2 scripts a02, a03, a04c pass, re-run by Architecture with the fixture's quoting changed to 'quoted'). Close on merge.
