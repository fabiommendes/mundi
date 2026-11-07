---
type: issue
status: deprecated
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-07
---

# mundi-build: SQLite writer, metadata tables and validators

Implements ADR 0003 (writer side) and ADR 0007, in `packages/mundi-build`. Depends on: "mundi-build: schema.toml and the CSV codec".

## Scope
- SQLite writer:
  - writes `<name>.sqlite.tmp` and publishes it with `os.replace`;
  - rollback journal, `ANALYZE`;
  - timestamps from `SOURCE_DATE_EPOCH`;
  - no wall-clock reads.
- Metadata tables:
  - `_mundi_meta`: `package`, `data_version`, `schema_version`, `built_against`, `built_against_spine`, the edge hash, and `inputs` (path, size, sha256; no mtime);
  - `_mundi_columns`, derived from `schema.toml`;
  - `_mundi_sources`, with `attribution` and `license_status`;
  - `_mundi_prov` plus an integer `_prov` per row;
  - `_mundi_namespaces` (shape, owner provider, `admin_level` per system);
  - `_mundi_relations`, `_mundi_refs`, `_mundi_dropped`.
- Validator framework with the fatal checks listed in ADR 0007: keys, namespaces, orphans, cycles, dtypes, dropped rows with a threshold, declared invariants, `foreign_key_check`, reserved column names, `__` and operator names.
- The ruff banned-api rule against clock reads under `build/`.

## Acceptance criteria
- A test shows the published inode changes across rebuilds, and a reader holding the old file keeps consistent answers.
- Each fatal check has a failing fixture.
- Two builds of the same inputs are byte-identical.

---
by: breaker

Breaker (M1 plan review): ACCEPT WITH CORRECTIONS.
- Too big for one implementer run. Split it:
  - (a) writer, metadata tables and `_prov`;
  - (b) the validator framework and its fixtures.
  Core discovery can then start once (a) exists.
- "Two builds are byte-identical" has to vary the clock, or it proves nothing. Build once normally and once under a different `faketime`/`SOURCE_DATE_EPOCH`, and compare.
- Add a test that a build killed mid-write leaves the previous published file intact. The legacy importer left 2048 of 5770 rows (F8, `$TMPDIR/bk/p5.py`).
- The inode test should reproduce both halves of `$TMPDIR/bk2/s1.py`: an in-place rewrite under an `immutable=1` reader gives "malformed" (this is the negative control, run against a raw sqlite3 write, not the writer), and an `os.replace` publish keeps the old reader consistent.
- Validator fixtures to port:
  - the F1 orphan shape: a link row to `BR-110001`, a 6-digit id outside any namespace;
  - the F3 continent gap: a country whose continent cell is the string `NA`;
  - the F9 dtype ban: a `uint32` column.

---
by: Architecture

Scope change, committee round 8 (ADR 0011 amended):
- The partition check applies the leaf exemption: the level-k condition only binds regions that have a `default` child with `admin_level >= k`.
- New fatal check: every package region is a child, in some partition, of a spine region or of a region reachable from the spine (S7).
- Additivity: XX sums country-level entities only. When both sides of a `territorial_overlap` carry values in a column, the check warns, unless the column declares which side carries the territory (S4).
- Reject columns or providers that would set `type = country` outside the spine.

---
by: Architecture

Superseded (committee round 9, Breaker's M1 plan review): split into `mundi-build-sqlite-writer-and-metadata-tables` (part a) and `mundi-build-build-time-validators` (part b). The round 8 scope notes above moved into part b.
