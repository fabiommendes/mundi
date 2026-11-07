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
