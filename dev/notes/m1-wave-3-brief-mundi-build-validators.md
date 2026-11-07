---
type: note
status: open
kind: spike
tags: [m1, brief]
created: 2026-11-07
creator: Architecture
---

# M1 wave 3 brief: mundi-build validators

Brief prepared by Architecture in committee round 10 for an `implementer` subagent in a worktree. Not launched. The coordinator launches it after wave 2 is merged (done: d4c6aaf). Prepend the common preamble to the brief, then the routing note on the Breaker wave 1 defects (see the Architecture handoff note).

## Common preamble

COMMON PREAMBLE (every wave 3 brief):
- Repo /home/chips/git/data, uv workspace, Python 3.12. Work only in your worktree. Create the branch named below; if git is blocked by the rtk hook, use /usr/bin/git. Small English commits ending with "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>". Never touch main, never push or merge.
- Read AGENTS.md, your issue with every comment at its end (Breaker's comments are acceptance criteria; Architecture's scope notes too), and the ADRs named below. All ADRs are accepted.
- Build on main's mundi_build.schema, codec, sources and writer (wave 2). The writer API is:
  - SCHEMA_VERSION = 1
  - PackageMeta, ProvRecord, NamespaceSpec, RelationSpec, TableInput
  - build(...), load_tables(schema_dir, data_dir) -> LoadedTables(tables, prov), open_built(path), read_meta(path), WriterError
  - _mundi_meta keys: package, provider, data_version, schema_version, built_against (JSON), built_against_spine, edge_hash, inputs (JSON [{path,size,sha256}]), build_time (ISO UTC from SOURCE_DATE_EPOCH), writer
  - schema additions: TableSchema.storage_columns() (declared columns + _prov), PROV_COLUMN, PROV_TABLE, PROV_SCHEMA, overlap_basis, territory_basis
  - tables: _mundi_columns, _mundi_sources, _mundi_prov, _mundi_namespaces(prefix, system, shape, owner, admin_level, alias_only), _mundi_relations(name, kind), _mundi_refs(id), _mundi_dropped
  - data tables WITHOUT ROWID, with a _prov column
  - the committed CSVs carry _prov as their last column, and _prov.csv holds the provenance records
  - NaN is refused in Float64 (ADR 0007, round 10); inf is allowed
  [verified against m1-writer 617b2c8]
- Shared-files rule: never edit mundi/__init__.py, the root pyproject.toml, uv.lock, packages/mundi-build/pyproject.toml, scripts/check.sh, CI, dev/ or GLOSSARY.md. List any needed change (exports, deps, ruff rules) in the final report for the integrator.
- `sh scripts/check.sh` must pass. Run the touched packages' tests also on pandas 2.2.3 (PYTHONPATH form, not --with <path>).
- Temp files in $TMPDIR or tmp_path, never /tmp.
- Final report: branch, commits, check.sh summary and pytest count, pandas 2.2.3 summary, test list, public API, deviations.

## Brief

VALIDATORS (branch m1-validators; issue mundi-build-build-time-validators; ADRs 0005, 0007, 0011; spec REQ-26, REQ-29 to REQ-33, REQ-46, REQ-49, REQ-52, REQ-54 to REQ-56, REQ-61, REQ-62):
- Module mundi_build/validate.py.
- API:
  - validate(tables, *, meta, namespaces, relations, known_ids, spine=None) -> Report;
  - Report(errors, warnings);
  - ValidationError carries table, rows and rule.
  - Wire it into writer.build through an optional `validate=` hook, or have the package build call it before build(); pick one and justify it.
- Checks:
  - unique keys;
  - ids follow the grammar G1 and sit inside the provider's own namespaces or in known ids (spine, declared dependencies);
  - orphan parents, m2m endpoints and data ids;
  - no cycles in default;
  - dtypes and nullability; uint and narrow dtypes banned;
  - reserved names, `__` and operator names;
  - type=country outside the spine;
  - _mundi_dropped threshold per source;
  - partition check with the leaf exemption and level_coverage derivation (REQ-26, C9.2);
  - reachability from the spine (S7);
  - additivity within (_source, _ref), with XX summing admin_level 0 only. A territorial_overlap with both sides valued and no overlap_basis FAILS (C9.5). Fills over default skip withdrawn_country unless territory_basis = as_reported (C9.6). sum_children only over partitions, and only when every child valid at R has a value from the same (_source, _ref).
  - PRAGMA foreign_key_check.
- Fixtures:
  - F1 BR-110001 orphan;
  - F3 "NA" continent kept and a missing continent failing;
  - F9 uint32;
  - JP-like and AQ-like leaves passing;
  - BE-like level_coverage containing BRU;
  - XK/RS-KM double count failing;
  - CSHH excluded from the XX fill.
- The ruff banned-api rule for clock reads under build/ goes in the root config, so give it to the integrator as a diff.
