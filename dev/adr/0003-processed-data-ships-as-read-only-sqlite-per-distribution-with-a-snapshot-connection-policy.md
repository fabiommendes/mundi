---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Processed data ships as read-only SQLite per distribution, with a snapshot connection policy

Source: RFC D3, revision 3 S2 (findings R2, R3, R4, R5, R14), the Breaker note F7/F8.

Amended in committee round 5 (Breaker B1, B2, B3).

Amended in committee round 7 (Breaker C0003.1, C0007.1).

## Context

The legacy runtime writes `~/.local/lib/mundi/db.sqlite3` and `db.h5`, shared by every environment and carrying no schema version. An old file breaks a newer core (F7). Imports are not atomic (F8).

Benchmark on a 25k-row region table:

| | SQLite (indexed) | Parquet | CSV.gz |
|---|---|---|---|
| point lookup by id, warm | 0.004 ms | 2.5 ms | 13 ms |
| first call in a fresh process (import + open + query) | 2.8 ms | 268 ms | 263 ms |
| loading the whole table | 52 ms | 3 ms | 11 ms |

ATTACH costs 0.03 ms, but the limit is 10 attached files and is compiled in. Rewriting a file in place under an `immutable=1` reader gives stale answers, then "malformed" (R2). An upgrade during a session mixes versions (R3). Python's sqlite3 connections are bound to the thread that opened them by default (R4).

## Options considered

- (a) One read-only SQLite file per distribution, in the wheel.
- (b) Parquet per table.
- (c) CSV.gz per table.
- (d) A merged cache database built in the user's home at first import.
- For connections: open per call; a cached connection with a version check; a copy into a cache keyed by file hash; thread-local connections.

## Decision

- Use (a). Each provider group ships one `data.sqlite` in rollback-journal mode, with `ANALYZE` run at build time.
- The core opens each file as `file:<path>?mode=ro&immutable=1` and never writes at runtime. The new core never opens `~/.local/lib/mundi`.
- Writers (`mundi-build`, the hatch hook, editable installs) write `<name>.sqlite.tmp` and publish it with `os.replace`. A published path is never opened for writing.
- Snapshot: on first use, the core opens and validates every enabled provider file once. It keeps the connections and the cached metadata for the life of the process. Open descriptors pin the old inodes, so after an upgrade the process keeps reading one consistent old set. `mundi.providers()` reports a `stale` flag, computed on request from `(st_ino, st_mtime_ns)`.
- Threads: one connection per provider, shared, with `check_same_thread=False` and a lock around execute/fetch.
- Processes: the snapshot guarantee holds per process only. The `os.register_at_fork(after_in_child=...)` handler replaces every lock and drops every connection, so a child never inherits a lock held at fork time. Each child or spawned worker takes its own snapshot from the files on disk when it starts. `mundi.snapshot_id()` (a hash of provider, `data_version` and inode) lets a parent check that its workers match. Upgrading data during a multi-process job is unsupported (B1).
- Supported platforms (B2):
  - Linux and macOS on a local filesystem (ext4, xfs, btrfs, APFS, overlayfs) get the full guarantee: snapshots, plus rebuilds and upgrades under open readers.
  - Windows: reading is supported. Rebuilding (including the hook in an editable install) or upgrading while any process holds mundi is unsupported, so stop the readers first. The writer turns an `os.replace` failure into that advice.
  - NFS, SMB and other network filesystems: reading works. The snapshot guarantee does not hold, and upgrading under readers can raise ESTALE.
- Editable installs: the core compares `_mundi_meta.inputs` with the committed inputs at snapshot time (size first, sha256 only when sizes match) and warns when `data.sqlite` is stale (B3). The check runs only when the committed inputs exist next to the package (an editable or workspace install). For a wheel install it is skipped silently, because wheels do not contain the CSV inputs (C0003.1, C0007.1).
- Enrichment runs one query per provider and joins in pandas. Only filters that JOIN across more than 10 providers can reach the ATTACH limit, and they get an explicit error.
- Zip installs are refused per provider with a clear reason. `mundi.close()` releases the snapshot.

## Consequences

- No runtime cache exists, so no cache invalidation exists either (F7, F8).
- SQLite loses pandas dtypes. The schema stored in each file is the contract, and the core casts on read.
- New installs are seen only after a restart.
- The guarantee is narrower than "atomic everywhere": it is per process, and only on local POSIX filesystems.
- Whole-table loads are slower than Parquet (52 ms against 3 ms). That is accepted, because they are not the hot path.
- Long-format tables would be 2 to 4 times larger than wide ones (R12). Frames are therefore stored wide; see the ADR on the source of truth.
