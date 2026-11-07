---
type: note
status: open
kind: spike
tags: [m1, brief]
created: 2026-11-07
creator: Architecture
---

# M1 wave 3 brief: hatch build hook and Requires-Dist metadata hook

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

HATCH HOOKS (branch m1-hatch-hooks; issue mundi-build-hatch-build-hook-and-requires-dist-metadata-hook; ADRs 0001, 0003, 0006 C0006.1, 0007):
- Module mundi_build/hatch.py.
- A hatchling build hook (plugin registered through the `hatch` entry point group, or `[tool.hatch.build.hooks.custom]` with a path; prefer the plugin so packages only write config) that:
  - reads `[tool.mundi]` config from the package pyproject: data dir, schema dir, provider, data_version, sources file, namespaces and relations file;
  - calls writer.load_tables and writer.build with SOURCE_DATE_EPOCH from the env, falling back to the last git commit time passed by the hook config, never the clock;
  - adds data.sqlite to the wheel as an artifact;
  - always rebuilds, and fails when a committed input differs from the recorded inputs hash.
- A metadata hook that sets `Requires-Dist: mundi-spine>=<built_against_spine>` (C0006.1).
- `check_metadata(wheel_or_dist)`, a helper that verify will call from check.sh.
- Fixture package under packages/mundi-build/tests/fixtures/pkg_minimal/. Test with `uv build --package`, or hatchling's build API in a subprocess.
- Tests:
  - the wheel contains data.sqlite;
  - Requires-Dist matches built_against_spine;
  - two wheel builds give byte-identical data.sqlite;
  - an editable install rebuild uses .tmp + os.replace (the inode changes).
- Integrator items for the report (do not apply): `[project.scripts] mundi-build`, the hatch plugin entry point in packages/mundi-build/pyproject.toml, and the CI lowest-direct job.
