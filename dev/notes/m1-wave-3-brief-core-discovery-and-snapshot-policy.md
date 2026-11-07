---
type: note
status: open
kind: spike
tags: [m1, brief]
created: 2026-11-07
creator: Architecture
---

# M1 wave 3 brief: core discovery and snapshot policy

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

CORE DISCOVERY AND SNAPSHOT (branch m1-discovery; issue core-provider-discovery-snapshot-connection-policy-and-providers; ADRs 0003, 0006, 0007, 0008; spec REQ-44, REQ-46):
- Modules mundi/_providers.py and mundi/errors.py (the error classes of REQ-60, so later waves share them). Fixture builder tests/fixtures/providers.py, which builds tiny provider files with mundi_build.writer.build into tmp_path. mundi-build is a dev-only dependency of the root: list it for the integrator, and never add it to mundi's runtime deps.
- Discovery:
  - entry point group `mundi.data`; the value is an import package holding data.sqlite (importlib.resources). Tests inject providers through a registry override (env var MUNDI_PROVIDERS_PATH, or a function), not by installing packages.
- Snapshot:
  - on first use, open every provider once with `file:..?mode=ro&immutable=1` and check_same_thread=False;
  - one shared connection plus a threading.Lock per provider;
  - os.register_at_fork(after_in_child=...) replaces the locks and drops the connections;
  - snapshot_id() is a hash of (provider, data_version, st_ino);
  - close().
- Import checks, cheap, once per process, reading the exact _mundi_meta keys listed in the common preamble:
  - schema_version in the supported set {1};
  - built_against_spine <= the installed spine_version (CalVer compare);
  - _mundi_refs resolve in the spine and declared dependencies (one ATTACHed query);
  - namespace prefixes and alias strings do not overlap;
  - zip installs are refused.
  A failure disables that provider only. `import mundi` never fails.
- providers() returns provider, distribution, data_version, schema_version, built_against_spine, license, attribution and license_status (from _mundi_sources), the stale flag (st_ino, st_mtime_ns, computed on call), and disabled_reason.
- The editable staleness warning compares `inputs` (size, then sha256) only when the committed inputs exist next to the package.
- Tests:
  - two providers;
  - unknown schema_version (disabled, core works);
  - overlapping namespaces (both disabled);
  - a file replaced under the snapshot (old answers stay consistent; stale flag True);
  - a ThreadPoolExecutor of 8 threads;
  - fork with a lock held (the child acquires within the timeout; port /tmp/claude-1000/bk2/r4d.py);
  - snapshot_id changes after an upgrade (s1.py).
- Exports needed in mundi/__init__.py (providers, snapshot_id, close, errors) go to the integrator as a list.
