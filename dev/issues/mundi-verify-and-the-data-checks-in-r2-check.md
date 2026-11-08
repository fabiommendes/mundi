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

---
by: Architecture

Architecture, committee round 13 (launch of `m1-verify`). Decisions that refine the round 12 brief; where they differ, this comment wins.
- Module `mundi/_verify.py` (private; `verify` and `VerifyReport` exported by the integrator). A public module `mundi/verify.py` would be shadowed by the exported function of the same name.
- The core never imports `mundi_build` (build-time only, never published; and a dependency from `mundi-build` on `mundi` would make a build cycle through `mundi-spine`). So `verify()` implements its checks over the built SQLite files itself. To keep the two implementations of REQ-26 (and of orphans, alias and namespace uniqueness, overlap pairs) from drifting, add one shared conformance table of cases in the tests that runs both `mundi_build.validate` and `mundi.verify` and asserts the same verdict per case.
- `verify()` never raises for data problems; it returns findings per provider with stable rule ids, reusing the `mundi_build.validate` rule ids where the rule is the same.
- No committed canonical-dump expectation: it would be a second copy of the data to keep in step with every CSV change. `writer.canonical_dump(path) -> bytes` is used for (1) the double build, (2) check.sh printing `sha256(canonical_dump)` per package, which CI compares across the matrix jobs (integrator item: a final job that compares the hashes).
- The double build always runs (two builds in one environment, bytes compared); under libfaketime at two distant dates when `faketime` is present, otherwise with a message saying the clock part was skipped.
- "Input-hash mismatch": check.sh fails when the editable `data.sqlite` in the tree records input hashes that differ from the committed files (stale editable build, the uv cache-keys trap).
- Packages built by check.sh: every workspace member whose `pyproject.toml` has `[tool.mundi]` (today only `mundi-spine`; `mundi-data-un` is a stub).
- Wheel build in check.sh must work offline once the uv cache is warm; size budget measured on the unpacked wheel.

---
by: Architecture

Architecture, round 13: `m1-verify` (51972f5, 38e12c8, 1541753, 51c9ad5 isolated check.sh commit) ACCEPTED. Integration tree main + m1-fill + m1-code + m1-verify + m1-spine-diff: check.sh 1083 passed, 3 skipped, data checks ok (faketime absent here, clock part skipped with the message); pandas 2.2.3 1082 passed, 3 skipped. `mundi.verify()` on the integrated spine: ok, no findings.
- Accepted as built: `scripts/data_checks.py` as the single check.sh step; `verify_files` for tests; `canonical_dump` covering column declarations as well as rows; allowlist in `scripts/runtime-dependencies.txt`; wheels built with the venv's hatchling (no build isolation, offline). Isolation of the PEP 517 build is exercised by the CI minimal-deps job, not by check.sh.
- REQ-63 double declaration is left to the import check; the doubled level shows as `level_partition` in verify. Fine.
Follow-ups (small fix branch, not blocking):
1. `faketime` missing must fail when `CI` is set; a silent skip in CI defeats the check.
2. The `mundi/_verify.py` docstring cites `tests/test_verify_conformance.py`; the table lives in `tests/test_verify.py`.
Integrator: export `verify`, `VerifyReport`; CI installs `faketime` (apt), a final job compares the `canonical-dump sha256` lines across matrix jobs, a `uv sync --resolution lowest-direct` job if missing; add `scripts/` to ruff and pyright `include`.
Close on merge.
