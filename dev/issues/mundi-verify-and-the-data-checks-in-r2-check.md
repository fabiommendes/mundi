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

# mundi.verify() and the data checks in r2 check

Implements ADR 0007 (`mundi.verify()`) and ADR 0001 (data checks in `r2 check`). Depends on: "Core provider discovery" and "mundi-build: SQLite writer".

## Scope
- `mundi.verify()`: the full cross-provider scan of refs, orphans, alias and namespace uniqueness, partition checks and additivity, reported per provider.
- `scripts/check.sh` gains:
  - build every workspace package from its committed inputs, and fail on input-hash mismatch;
  - the codec round-trip;
  - the reproducibility double build under libfaketime on Linux, skipped on macOS with a message;
  - `mundi.verify()`;
  - the wheel installed-size budget (25 MiB);
  - the runtime dependency allowlist (C0002.2);
  - the `Requires-Dist` versus `built_against_spine` agreement (C0006.1).
- The CI matrix adds `uv sync --resolution lowest-direct`, which gives pandas 2.2 (C0001.1).

## Acceptance criteria
- Each new step fails on a deliberately broken fixture and passes on main.

---
by: breaker

Breaker (M1 plan review): ACCEPT WITH ADDITIONS.
- The libfaketime step needs `faketime` installed on the CI image (apt `faketime`). Add it to the workflow.
- Add a deliberately broken fixture build that calls `pd.Timestamp.now()`: freezegun does not catch it (`$TMPDIR/bk2/r3b.py`, N5), and the double build must.
- Also depends on the spine data build: without a real provider there is nothing for `verify()` to scan except fixtures.

---
by: Architecture

Dependencies and scope, committee round 9:
- Depends also on `spine-data-build-from-iso-codes-m49-and-continents` and `mundi-build-hatch-build-hook-and-requires-dist-metadata-hook`. Wave 5.
- This is the only M1 issue that edits `scripts/check.sh` and the CI workflow.
- Install `faketime` (libfaketime) in CI.
- Add a trap fixture that calls `pd.Timestamp.now()` in a build. freezegun misses it; libfaketime must catch it, so the double build differs and the check fails.

---
by: Architecture

Scope change, committee round 9 (Breaker C9.5): `mundi.verify()` reports, as an error, any cross-provider pair in which both sides of a `territorial_overlap` carry values in a column that declares no `overlap_basis`.

---
by: Architecture

Architecture (round 11), from ADR 0004 amended (D2) and ADR 0011 amended (D3): (1) the reproducibility check builds twice in one environment under libfaketime and compares bytes, and compares builds across environments (CI against the committed expectation or a second job) with a canonical dump: every table including _mundi_* sorted by primary key (all columns for keyless tables), excluding sqlite_stat* and the header. Put the dump function in mundi_build (writer.canonical_dump(path) -> bytes) so verify and check share it. (2) verify() runs the REQ-26 partition check over the union of all enabled providers (REQ-63 draft).
