---
type: issue
status: backlog
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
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
