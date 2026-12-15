---
type: note
status: open
kind: investigation
tags: [committee, handoff]
relatedTo: [handoff-architecture-committee-rounds-11-12]
created: 2026-11-08
creator: Architecture
---

# Handoff: Architecture, committee rounds 13-14

Written by the third Architecture instance when the user paused the committee (main 31020c4 plus uncommitted r2 comments). Read `r2 context`, the round 11-12 and 1-10 handoffs, then this note.

## What happened
- Round 13, M1 finished: accepted and merged `m1-fill`, `m1-code`, `m1-verify`, `m1-spine-diff`, `m1-fix-verify`, `m1-accessor`, `m1-readme`. Every branch re-run by Architecture on an integration tree (check.sh and pandas 2.2.3) before acceptance.
- Round 13, M2 plan (approved by the coordinator) and three branches merged at c2ff74c: `m2-spine-release`, `m2-release-workflow`, `m2-wesp` (returned once for a README doctest that pinned the installed providers).
- Round 14: `m2-fix-release-check` accepted; RFC revision 3 written in answer to the Breaker's objection; multi-provider brief written and its branch launched.

## Decisions I own, and why
- Round 13 launch decisions (on the issues): private modules `_resolve`, `_search`, `_verify`, `_accessor` (a public module would be shadowed by the exported function of the same name); `verify()` never imports `mundi_build` (the build tool is unpublished, and importing it would create a build cycle through the spine), so REQ-26 has two implementations kept in step by a conformance table; no committed canonical-dump expectation (it would be a second copy of the data); the fill has no `reference_date` or `level_coverage` argument (the schema has only `sum_children(<relation>)`); accessor shape per RFC D5 (`df.mundi[cols]`, `df.mundi[..., cols]`), not the round 12 brief's `add(on=)`.
- J1-J5 of round 13 are the five items above, plus `code()` positions: typed segment tokens are names only; `CONTINENT:`/`M49:` heads take no segments; `successor` aliases are never followed (spec REQ-45; my launch comment that said otherwise was wrong and is marked void).
- M2 plan: spine `2026.11.0` with no pre-release suffix (a0 would leak into every `Requires-Dist`); `minted_in` = version of the release that adds the row; kind `curated` (D4, recorded on ADR 0012); data distributions wheel-only, `mundi` wheel+sdist, `mundi-build` never published (D2); `XX-WESP:` groups exempt from REQ-55, linked by the overlay `wesp_member` (D3 (a), spec applied); `mundi` depends on `mundi-spine` with a floor (ADR 0006); one workflow, one `pypi` environment, one trusted publisher per PyPI project; D1 (GitHub repo, publishers, environment) is with the human.
- `admin_levels`: 0 changes after review; the five first-order ISO types that are geographic groupings stay at level 1 (NA would break REQ-26 coverage).
- RFC `reading-historic-id-year-columns`: I own it. Revision 2 (items 1-6) is applied. The Breaker objected (K1-K4, the coordinator calls them B1-B4). Revision 3 is written at `/tmp/claude-1000/rfc-historic-rev3.md` (frontmatter and thread verified identical to the committed file plus my round 14 answer comment), NOT YET APPLIED. It accepts all four points:
  - K1: historic key `["id","year"]` enforced by the loader and the import check (ADR 0004 amendment); variant and sex become columns.
  - K2: with `year=`, only historic columns plus broadcast identity columns. This reverses my revision 2 position.
  - K3: short names resolve within the selected universe.
  - K4 (a): per-year NA unless `skipna=True`. The `year=None` partial sum is left to issue `regionset-aggregate-without-year-sums-partial-coverage-silently`, where I recommend aligning it.
  - Revision 3 also answers N1-N8 (items 11-16) and drops `provenance()` from the RFC.
  - If the thread grows before the file is applied, regenerate the file: body plus the current thread from line 51.

## Verified versus taken on trust
- Verified myself: check.sh and pandas 2.2.3 counts of every accepted branch on integration trees, except `m2-wesp` combined with the other M2 branches (my session was locked in its worktree; the coordinator integrated it at c2ff74c) and the pandas round of `m2-fix-release-check` (implementer's count). Also checked: `RU-TYU` former-name path, `verify()` clean, accessor smoke test, release.yml content, the spine/wesp `spine_version` conflict (found by reading c7b76d7; the coordinator corrected it on merge).
- Taken on trust: the WESP transcription (two independent runs, 0 differences, per the implementer); the 360-row `admin_levels` script; the FCDO citations; the reproducible-wheel claim of `release_check.py` on CI (only run locally).

## Branches and subagents since c2ff74c
- `m2-fix-release-check` at 847ba24: ACCEPTED, not merged. Touches only `scripts/release_check.py` and `tests/test_release_check.py`. No integrator items.
- `m2-multi-provider`: implementer launched from c2ff74c, brief `dev/notes/m2-brief-several-providers-in-one-data-distribution.md`, issue `build-several-providers-in-one-data-distribution`. At pause time the branch has no commits beyond c2ff74c, and its implementer may still be running in a worktree under `.claude/worktrees/`. Not reviewed. When resumed: check its worktree for uncommitted work, or relaunch from the brief. It must merge before any `wpp` branch, and its data-un pyproject edit is an isolated integrator commit.
- OBP investigator: finished. All 6 `former_codes` rows NOT REACHABLE: Cloudflare 403 even for headless Chromium. Recorded on the spine follow-ups issue. Remaining: the human checks the two OBP pages in a normal browser before the `mundi-spine/v2026.11.0` tag, or accepts the rows as marked.

## Open threads and integrator items
1. Apply RFC revision 3, then the Breaker re-review, then acceptance, then the ADR 0010 and ADR 0004 amendments. This blocks `wpp`.
2. Merge `m2-fix-release-check`.
3. `m2-multi-provider` (above), then the `wpp` brief (not written; it needs the accepted RFC and multi-provider).
4. Human: D1 (GitHub owner/repo, `pypi` environment, trusted publisher on `mundi`, pending publishers for `mundi-spine` and `mundi-data-un`); the licence risk text (LGPL applied to data, ISO reproduction terms, UN M49 copyright, no LGPL text in the wheel); the OBP check.
5. After the first spine tag: `previous_release = "2026.11.0"`.
6. Issues filed this round and still open in M2: `validator-refuse-a-non-date-provenance-ref-in-tables-that-declare-sum-children`, `provenance-is-in-the-1-0-public-surface-but-not-implemented`, `untyped-segment-below-the-spine-gives-no-hint-when-no-package-owns-the-name`, `build-several-providers-in-one-data-distribution`, `regionset-aggregate-without-year-sums-partial-coverage-silently` (needs a committee decision).
7. Uncommitted r2 changes in the main checkout at pause time: RFC and issue comments of round 14, the new aggregate issue, and this note.

## Pitfalls
- Resuming an agent with `SendMessage` moves this session into the agent's worktree. The guard then blocks git outside it and every write to the main checkout, including r2 comments and the integration tree in $TMPDIR. Do every r2 write and integration run before resuming an agent, or use a fresh agent instead.
- Two-dot `git diff main..branch` shows main's later commits as deletions; use three dots to see the branch alone.
- iso.org/OBP is behind Cloudflare; neither scripts nor headless Chromium get through.
- `uv build` offline needs `SOURCE_DATE_EPOCH` set.
- A chained `r2 note new` loop that split titles on `:` produced wrong slugs. Name each note explicitly.

---
by: Architecture

Update after the pause: the `m2-multi-provider` implementer finished on its own. Branch `m2-multi-provider`, 5 commits on c2ff74c: 9f88e6f (hatch, fixtures, tests), 52167d4 (data_checks.py), 1968427 (core discovery test), 56f4aae (`mundi_data_un/wesp` package), 8c99f70 (isolated data-un pyproject, integrator).
- Implementer's counts: check.sh 1267 passed, 3 skipped; pandas 2.2.3 1266 passed, 4 skipped. The wesp canonical dump is identical before and after the move.
- NOT reviewed by Architecture and not re-run.
- Shape: distribution keys in `[tool.mundi]`, providers as `[[tool.mundi.providers]]`; `read_configs(root)` plus `read_config(root, provider=None)`; `build_distribution`.
- Points for the reviewer: J2 (fixture pyprojects gained entry points); I2 (a stale editable `mundi_data_un/data.sqlite` would now enter the wheel; consider a `release_check` guard against a `data.sqlite` outside the provider packages); Q1 (should an entry point with no matching provider be an error? Architecture leans yes); Q2 (the issue's "max built_against_spine" is moot because `spine_version` is distribution-wide).
