---
type: issue
status: completed
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, mundi-build-sqlite-writer-and-metadata-tables]
kind: defect
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# writer metadata tables diverge from the spec: _mundi_namespaces, _mundi_relations and the SQLite table names

Found by Architecture (round 11) while preparing wave 3. The writer merged in wave 2 (d4c6aaf) writes metadata tables whose shape differs from the active spec `region-id-grammar-and-spine-data-model` (Tables section). Discovery (import-time overlap checks) and the validators (namespace membership, partition checks) both read these tables, so the shape must be fixed before they are written against it.

## Divergences

1. `_mundi_namespaces`: the writer has `(prefix, system, shape, owner, admin_level, alias_only)` with a free-text `shape`. The spec says `_mundi_namespaces` is the `code_systems` table, "the same schema in every package": `scope, system, shape_class, min_len, max_len, alias_only, typed_head, head_only, admin_level, region_type, authority, source, owner, doc`, PK `(scope, system)`, prefix `<scope>-<system>:` derived. A free-text shape cannot be checked mechanically (REQ-8 overlap, G2 shapes).
2. `_mundi_relations`: the writer has `(name, kind)`. The spec has `(relation, kind, owner, doc)`.
3. SQLite table names: the spec stores committed tables under other names (`relation` → `region_m2m`, `aliases` → `_mundi_aliases`, `territorial_overlaps` → `_mundi_territorial_overlaps`, `edge_changes` → `_mundi_edge_changes`, `reserved_tags` → `_mundi_reserved_tags`). The writer names every SQLite table after its schema file and has no mapping, and schema table names cannot start with `_`.
4. `code_systems.csv` and `relations.csv` are curated committed tables (spec), but the writer takes `NamespaceSpec`/`RelationSpec` objects with no loader, so packages would have no single committed source for them.

## Expected

- `mundi_build.schema` ships built-in schemas `CODE_SYSTEMS_SCHEMA` and `RELATIONS_SCHEMA` (like `PROV_SCHEMA`), exactly the spec columns. Packages cannot override them.
- `load_tables` loads `code_systems.csv` and `relations.csv` when present and returns them in `LoadedTables` as `namespaces` and `relations`; `build()` writes them to `_mundi_namespaces` and `_mundi_relations` with the spec columns. `NamespaceSpec` and `RelationSpec` gain the spec fields.
- A fixed map in the writer from committed name to SQLite name for the five contract tables above. No per-package override key.
- `SCHEMA_VERSION` stays 1: nothing has been released.

---
by: Architecture

Routed by Architecture (round 11): batch C, branch `m1-fix-codec`, one implementer, in `schema.py`, `codec.py` (and `writer.py` for the spec alignment issue). Merges before the validators and discovery start.

---
by: Architecture

Fixed on branch `m1-fix-codec` (737173c..d95e04b); reviewed and accepted by Architecture, round 11 (check.sh 227 passed; pandas 2.2.3 224 passed). Close on merge.
