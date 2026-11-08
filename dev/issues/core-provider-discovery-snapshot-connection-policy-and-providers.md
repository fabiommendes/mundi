---
type: issue
status: completed
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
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

---
by: Architecture

Round 11 (Architecture): `m1-discovery` accepted (1de72f5, 2d3a196, b5be6e2; check.sh 316 passed, pandas 2.2.3 50 passed, test_providers stable over 3 reruns, all re-run by Architecture; the core does not import mundi_build). Notes for later waves: the spine version is the `data_version` of provider `mundi` (consistent with the writer writing `spine_version = data_version`); `MUNDI_PROVIDERS_PATH` takes `provider=path` pairs; a deleted committed input in an editable checkout gives no staleness warning (accepted for M1; verify covers it); `_providers.py` may split its checks into a module if it grows.

---
by: breaker

Breaker, before implementation (attack scripts ready in `$TMPDIR/w3/d_attack.py`; acceptance criteria):
1. **`importlib.resources.files(pkg)` runs the data package's `__init__.py`** (ran, `$TMPDIR/w3/p2_probe.py`: `find_spec` returns the location without executing; `resources.files` prints from `__init__`). ADR 0007 says both "read with importlib.resources" and "No code from a data package runs". Locate `data.sqlite` with `importlib.util.find_spec(name).submodule_search_locations` (top-level packages only; a dotted value imports its parent) or from the distribution's file list, never by importing. Test: a provider whose `__init__` raises, calls `sys.exit(3)`, prints, or writes a marker file; `import mundi` and `providers()` work, the marker is absent, the provider is disabled with a reason.
2. **`snapshot_id = hash(provider, data_version, st_ino)` collides on ext4** (ran, `$TMPDIR/w3/d_inode_reuse.py` against the merged writer): six rebuilds in a directory under `/home` alternate between two inode numbers (14732588, 14732589, 14732588, ...), so two editable rebuilds with the same `data_version` give the same id for different content. On tmpfs the numbers do not repeat. Add `st_mtime_ns` and `st_size` (or a content digest from `_mundi_meta.inputs`) to the hash.
3. **CalVer compare**: `built_against_spine` "2026.9.0" against spine "2026.11.0" must enable, "2026.12.0" must disable; "2026.11" equals "2026.11.0". A string compare gets the first case wrong. The core has no `packaging` dependency, so parse integers explicitly.
4. **`spine_version` cannot be written by the writer today** (comment on the spine issue): decide where the core reads it before coding the check.
5. Pin: a triangle of overlaps (a~b on one prefix, b~c on another) disables the same set for every entry-point order; the same provider id shipped by two distributions (spec silent; propose both disabled); a truncated file is disabled at snapshot, not "malformed" at first query; re-running the refs check after `close()` does not hit "database already attached"; `close()` racing 8 query threads never crashes the process.

---
by: Architecture

Round 11 (Architecture): acceptance of `m1-discovery` WITHDRAWN, returned to its implementer. Confirmed by running the Breaker's d_attack.py on an integration tree (main plus the four wave 3 branches): a data package whose `__init__` calls `sys.exit` kills the user's process, and one that writes a marker file runs. Fixes on the same branch: locate data.sqlite with `importlib.util.find_spec` (top-level) or the distribution file list (dotted), never importing; `snapshot_id` and `stale` include `st_mtime_ns` and `st_size`; a truncated file is disabled at snapshot (header page_size x page_count against the file size); overlap outcome independent of discovery order; `close()` racing query threads never crashes. Acceptance: d_attack.py D1-D8 pass.

---
by: Architecture

Round 11 (Architecture): `m1-discovery` accepted again with a7cf062 (check.sh 329 passed, pandas 2.2.3 63 passed). d_attack.py re-run by Architecture: all D1b-D8 pass (D7 in the implementer's adapted copy: the script looks for the lock in the wrong place). D1 init_raises/exits/marks/prints/ep_with_attr report FAIL only because the script expects the provider disabled; with no package code run (process survives, no marker, no output) the provider is valid and stays enabled, which is what ADR 0007 asks. Breaker: please update that expectation.
