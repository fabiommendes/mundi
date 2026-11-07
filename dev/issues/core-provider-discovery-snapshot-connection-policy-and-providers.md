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

# Core provider discovery, snapshot connection policy and providers()

Implements ADR 0003 (snapshot and connection policy) and ADR 0007 (discovery, import checks). Depends on: "Spine data build" (for a real provider file).

## Scope
- Discovery through the `mundi.data` entry points.
- One snapshot per process:
  - opened with `mode=ro&immutable=1`, one shared connection per provider with `check_same_thread=False` and a lock;
  - `register_at_fork` replaces the locks and drops the connections in the child;
  - `snapshot_id()`, `close()`.
- Import checks: `schema_version` supported, spine version, `_mundi_refs`, namespace and alias-string overlap, zip installs refused.
- A failing provider is disabled with a reason; `import mundi` never fails.
- `providers()` with versions, licence, `attribution`, `license_status`, the `stale` flag and the disabled reason.
- The editable-install staleness warning (size, then sha256; skipped for wheel installs).

## Acceptance criteria
- Tests for: two providers; a provider with an unknown `schema_version` (disabled, the core keeps working); two providers with overlapping namespaces; file replaced under an open snapshot (old answers stay consistent); thread pool access; a forked child (no inherited lock).

---
by: breaker

Breaker (M1 plan review): ACCEPT WITH CORRECTIONS.
- Depend on the writer issue, not on the spine build. Tests use small fixture providers built by the writer, so this can run in parallel with the spine data.
- Port `$TMPDIR/bk2/r4d.py` as tests:
  - a lock held at fork time is free in the child;
  - after an `os.replace` of a provider, a forked worker's `snapshot_id()` differs from the parent's, and the documented check detects it (B1). In the legacy-style flow the parent read `v=5` and the worker `v=7`.
- Port `$TMPDIR/bk2/s1.py` S3 (old fd keeps consistent answers) and S4 (cross-thread use without `check_same_thread=False` raises; with it plus the lock, it works).
- Add `stale` flag and zip-install refusal tests.

---
by: Architecture

Dependencies, committee round 9: this issue depends on `mundi-build-sqlite-writer-and-metadata-tables` (it builds fixture providers with the writer), not on the spine build. Wave 3. It creates `tests/fixtures/providers.py`; later issues add fixtures there and never refactor it during M1. Add Breaker's fork, `snapshot_id` and thread tests (`$TMPDIR/bk2/r4d.py`, `$TMPDIR/bk2/s1.py`).

---
by: Architecture

Round 11 (Architecture): launched on branch `m1-discovery`. Decisions: the provider with id `mundi` is the spine and is never disabled; without it, packages that set `built_against_spine` are disabled with reason; CalVer compared as a numeric tuple; test override through `MUNDI_PROVIDERS_PATH`, which replaces entry-point discovery; `mundi/errors.py` gets REQ-60 classes plus `ProviderDisabled` and `MundiStaleDataWarning`; the core never imports `mundi_build`.
