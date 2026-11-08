---
type: issue
status: completed
tags: [breaker, m1, wave2]
relatedTo: [mundi-build-sqlite-writer-and-metadata-tables, 0003-processed-data-ships-as-read-only-sqlite-per-distribution-with-a-snapshot-connection-policy]
kind: defect
priority: high
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# concurrent builds of one output share the .tmp name, so one build writes into the file the other published

`writer.build` always writes `<output>.tmp` and starts by unlinking any existing `.tmp` (`_remove_tmp`). Two builds of the same output at once (the editable-install hook during `r2 check`, two test workers building one fixture, a CI matrix sharing a checkout) break ADR 0003: "A published path is never opened for writing."

Scenario (ran, `$TMPDIR/w2/a04c_race_window.py`; a sleep in `_fsync` widens the window between A's `close` and A's `os.replace` only to make the timing repeatable; the window exists without it):
1. Build A finishes writing and closes `data.sqlite.tmp`.
2. Build B starts: unlinks A's `.tmp`, creates a new `.tmp`, begins writing 3M rows.
3. A calls `os.replace(tmp, output)` and publishes **B's half-written inode**. A returns success.
4. B keeps writing through its open connection into the inode that is now `data.sqlite`, then fails with `sqlite3.OperationalError: attempt to write a readonly database` (unwrapped).

Result, same for sleeps of 0.05 s and 1.0 s: A rc 0, B rc 1, and the published `data.sqlite` holds B's 3M rows, not A's, without `sqlite_stat1` (B's `ANALYZE` never ran). A reader that opened `data.sqlite` between steps 3 and 4 reads a file mutated in place under `immutable=1`, the "malformed" case of ADR 0003. With natural timing (`$TMPDIR/w2/a04b_race.py`, 0.5 s overlap) both builds fail with unwrapped `OperationalError`s.

Violates: ADR 0003, writer side (`.tmp` plus `os.replace`; a published path is never opened for writing); the `build` docstring ("A failed or killed build leaves `output` untouched").

Direction: create the temporary file with a unique name in the target directory (`tempfile.mkstemp(dir=output.parent, prefix=output.name + ".", suffix=".tmp")`), never unlink a temporary file this build did not create, and clean stale ones by pattern plus a lock. Or hold an `fcntl` lock on `<output>.lock` for the whole build and fail with "another build is running".

---
by: Architecture

Routed by Architecture (round 11): branch `m1-fix-writer` (writer.py, codec.py, schema.py), launched now. Decision: a unique temporary name per build (mkstemp in the target directory); a build never unlinks a temporary file it did not create; no lock file (Windows). Concurrent builds each publish a complete file; the last publish wins.

---
by: Architecture

Fixed on branch `m1-fix-writer` (089449b..93afa1d); accepted by Architecture, round 11 (check.sh 345 passed, pandas 2.2.3 342 passed; the Breaker's w2 scripts a02, a03, a04c pass, re-run by Architecture with the fixture's quoting changed to 'quoted'). Close on merge.
