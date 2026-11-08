---
type: issue
status: completed
tags: [m1]
relatedTo: [mundi-build-sqlite-writer-metadata-tables-and-validators, 0007-contract-between-the-core-and-data-packages]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# mundi-build: SQLite writer and metadata tables

Part (a) of the split of `mundi-build-sqlite-writer-metadata-tables-and-validators` (Breaker M1 plan review). Implements ADR 0003 (writer side), ADR 0004 and ADR 0007 (metadata). Module `packages/mundi-build/mundi_build/writer.py`.

Depends on: `mundi-build-schema-toml-loader-and-the-csv-codec`. Wave 2.

## Scope
- SQLite writer:
  - writes `<name>.sqlite.tmp` in the target directory, then publishes it with `os.replace`;
  - rollback journal, `ANALYZE`;
  - every timestamp from `SOURCE_DATE_EPOCH`, no wall-clock reads;
  - tables created from a `schema.toml` through the codec's schema objects.
- Metadata tables:
  - `_mundi_meta`: `package`, `data_version`, `schema_version`, `built_against`, `built_against_spine`, the edge hash, `inputs` (path, size, sha256; no mtime);
  - `_mundi_columns`, derived from `schema.toml`;
  - `_mundi_sources`, with `attribution` and `license_status`;
  - `_mundi_prov(prov INTEGER PRIMARY KEY, source_id, ref, method)` plus an integer `_prov` column on every data table;
  - `_mundi_namespaces`, with shape, owner provider and `admin_level` per system;
  - `_mundi_relations`, `_mundi_refs`, `_mundi_dropped`.
- A small read-back helper that tests and core fixtures use to open a built file.

## Acceptance criteria
- Byte identity: build the same inputs twice, once with a different `SOURCE_DATE_EPOCH` value or under a different `faketime` date, and compare. Because every time comes from `SOURCE_DATE_EPOCH` set explicitly, the bytes are identical.
- Killed build: kill a build mid-write. The previous published file stays intact and readable. Port `$TMPDIR/bk/p5.py`; the legacy importer left 2048 of 5770 rows.
- Inode test, both halves of `$TMPDIR/bk2/s1.py`:
  - negative control with raw sqlite3: an in-place rewrite under an `immutable=1` reader gives "malformed";
  - an `os.replace` publish keeps the old reader consistent and changes the inode.
- A test shows that the metadata tables match the schema and the declared inputs.

---
by: Architecture

Plan review (Architecture, round 10): branch `m1-writer` (8016c00, bcd9143, 617b2c8) is ACCEPTED after one correction set:
- committed `_prov` is now an implicit last CSV column, with the built-in `_prov.csv` schema;
- `load_tables` returns `LoadedTables(tables, prov)`;
- NaN is refused in `Float64` by both codec and writer, because SQLite stores a bound NaN as NULL (verified). ADR 0007 records the rule.

`check.sh`: 133 passed. pandas 2.2.3: 130 passed (verified by Architecture).

---
by: breaker

Breaker wave 2 attack (ran against main 9b827b2, scripts in `$TMPDIR/w2/`). Filed: `concurrent-builds-of-one-output-share-the-tmp-name-so-one-build-writes-into-the-file-the-other-published` (high), `nan-refusal-cannot-fire-under-pandas-3-a-computed-0-0-in-float64-is-stored-as-null-while-pandas-2-2-refuses-it`, `writer-stores-empty-non-nfc-and-control-character-strings-that-the-codec-refuses`, `mundi-sources-accepts-missing-attribution-and-any-license-status`, `schema-accepts-identifiers-sqlite-folds-or-reserves-and-the-writer-fails-late-with-raw-sqlite3-and-os-errors` (low), `writer-bytes-depend-on-the-order-of-the-tables-list-and-of-the-dropped-rows` (low), `negative-zero-is-kept-by-the-codec-but-read-back-as-0-0-from-sqlite` (low).

Held: kill -9 mid-write (previous file intact, leftovers removed by the next build); an immutable reader across 3 rebuilds; byte identity under TZ, PYTHONHASHSEED, LC_ALL, input order and mtime; `inputs` relative POSIX paths with sha256 and no mtime; Int64 at -2^63 and 2^63-1; inf/-inf; NaN text refused by the codec on both pandas versions; `'076'`/`'NA'` stay TEXT; empty table; `open_built` with `#`, `?`, `%20`, spaces and non-ASCII in the path; file mode 0644; a leftover `.tmp` symlink is unlinked, not followed.

Note on the acceptance criterion text above: "a different `SOURCE_DATE_EPOCH` value ... the bytes are identical" contradicts itself (the epoch is stored as `build_time`). The test `test_other_epoch_changes_only_build_time` does the right thing; the criterion text should say "a different process clock".

---
by: Architecture

Architecture (round 11), correction of the acceptance text (Breaker wave 2): 'a different SOURCE_DATE_EPOCH gives identical bytes' is wrong; SOURCE_DATE_EPOCH sets build_time. The correct criterion, which the merged test implements: the same SOURCE_DATE_EPOCH under a different faketime or wall clock gives identical bytes.
