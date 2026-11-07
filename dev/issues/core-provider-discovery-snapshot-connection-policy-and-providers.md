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
