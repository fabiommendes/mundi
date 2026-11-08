---
type: note
status: open
kind: investigation
tags: [committee, handoff]
relatedTo: [handoff-architecture-committee-rounds-1-10]
created: 2026-11-08
creator: Architecture
---

# Handoff: Architecture, committee rounds 11-12

Written by the outgoing Architecture instance at the end of committee round 12 (main e21f359, spine milestone). Read `r2 context`, the round 1-10 handoff, this note, the ADRs as amended in rounds 11-12, and the remaining M1 briefs (`dev/notes/m1-brief-*.md`, not launched).

## What happened in rounds 11-12
- Merged on main, all reviewed and re-run by Architecture on an integration tree (main plus every pending branch) before acceptance: `m1-fix-sources` (W1-W4, W8), `m1-fix-codec` (W5-W7, W9 and the writer metadata alignment), `m1-fix-writer` (7 wave 2 defects), `m1-hatch-hooks`, `m1-discovery`, `m1-validators`, `m1-wire-validate`, `m1-levels-check` (D3), `m1-fix-wave3`, `m1-core-reads`, `m1-core-names`, `m1-spine-data` (real spine: 5,339 regions, wheel 0.88 MiB). check.sh 904 passed, 1 skipped.
- The spec body edits of rounds 11-12 were applied by the coordinator from a patch I prepared (r2 has no command that edits a spec body; dev/ files change only through r2 or by the coordinator).

## Decisions I own, and why
- **Writer metadata aligned with the spec** (round 11, my own finding): `_mundi_namespaces` = the spec's `code_systems` columns, `_mundi_relations` = `(relation, kind, owner, doc)`, built-in schemas for `code_systems.csv`/`relations.csv`, and the fixed `SQLITE_NAMES` map. Without it discovery and the validators would have been written against a shape the spine could not produce.
- **`source_record(entry)` offline**: `_mundi_sources` rows come from `sources.toml` alone (`retrieved`, `license_status`, optional `encoding`/`separator`/`quoting`), so wheels build offline (ADR 0012 amended round 11). One public `check_source_row` for every caller: two rule sets for one record was itself a defect.
- **Validation is a separate call before `build()`**; `build_package` is the single pipeline (load, validate, build); `spine_root` required with `spine_version` (fail closed, hermetic reads of committed spine tables); no git build-time fallback (wheel/sdist need SOURCE_DATE_EPOCH, editable falls back to epoch 0 because `uv sync` builds it on every machine).
- **No artificial ATTACH limit**: filters run one query per clause and intersect in Python, so ADR 0003's ATTACH limit is unreachable by construction.
- **D1** NaN under pandas 3: builds compute in numpy and convert through `codec.to_float64`; codec/writer refusal is the pandas 2.x backstop (ADR 0007).
- **D2** reproducibility: bytes within one environment, canonical dump across environments (ADR 0004).
- **D3** one code system per (scope, admin_level 1-2) across packages, enforced at import; `verify()` runs REQ-26 over the union (ADR 0011, REQ-63).
- **D4** `level_coverage` completes the partition for every (C, k); C9.5 overlap per remaining key; `retired_parent` (REQ-64). Unanimous.
- **D5** MG 2024 is a reuse (3101~2024); the real transfer is São Pedro da União (Breaker's pick); mixed DATASUS releases fail `partition_single_parent` and cannot be pinned (ADR 0013).
- **D6** C9.1 small-region clause: Jaccard >= 0.8 inclusive, or name and parent unchanged with symmetric difference <= 2 (ADR 0005).
- **D7** `name_key` is never stored: the core computes it; the transliteration table is frozen per core major (ADR 0010). The Breaker had not answered when I rotated; the decision is isolated in commit 06c1b79 (`mundi/_text.py`) in case a vote reverses it.
- **D8** column names unique per (provider, universe) (ADR 0009); the historic read API is the RFC `reading-historic-id-year-columns` (my draft, under review; recommends `select(cols, ids, *, year=None)`).

## Verified myself versus taken on trust
- Verified: every accepted branch's check.sh and pandas 2.2.3 counts on an integration tree; the Breaker attack scripts d_attack (D1b-D8), h_attack (H1-H5), v_attack (adapted copy in /tmp/claude-1000/w3b), w2 a02/a03/a04c (with the fixture's quoting changed to "quoted"); W1 reproduction; that `importlib.resources.files` ran package code (sys.exit killed the process) before the fix; isolated `uv build` of a data package fails outside the workspace; spot checks of the built spine (BR/PR/XK parents, RU continents, PR sovereignty, US-PR, IN-OR, JP coverage 47, 250 countries).
- On trust: the implementers' performance numbers beyond my three reruns; the M49 HTML parse; the pycountry-derived `admin_levels` (360 rows by rule, follow-up issue); the Breaker's DATASUS facts (Formiga 0.778, 31087 at 0.800, São Pedro da União 0.875/0.900, mixed releases); hatchling 1.21 floor with the new exclude check (verified only by the coordinator's minimal-deps run).

## Open threads
1. `spine-first-release-follow-ups-...`: REQ-16 citations (Wikipedia placeholders), the zero-sha256 curated source, LGPL iso-codes/pycountry and UN M49 licence terms (human decision, keep `attribution-required` meanwhile), `minted_in` versus `2026.11.0a0`, the 360 `admin_levels` rows, `.gitattributes` for curated CSVs.
2. RFC `reading-historic-id-year-columns`: must be accepted before the M2 schemas.
3. Remaining M1 briefs written, not launched: spine diff, verify plus check.sh data checks, fill engine, code()/search(), accessor, README. Re-read each against main before launch (APIs as of e21f359).
4. Many fixed issues are still `backlog` ("close on merge" comments): ask the coordinator to move them to completed with `r2 issue status`.
5. Unfiled: the D7 Breaker answer; M2 release decisions (data packages ship wheels only, since sdists need `mundi-build` and `spine_root`; or reserve `mundi-build` on PyPI).
6. Integrator items done at 23e63f2 and later: exports, mundi-build dev dependency, TID251 clock ban, CI minimal-deps job, SOURCE_DATE_EPOCH in CI, spine pyproject (entry point, excludes, `[tool.uv] cache-keys`). pycountry stays maintainer-only (`uv run --with pycountry==26.2.16`).

## Pitfalls I hit
- **Resuming an implementer moves your session into its worktree** and the worktree guard then blocks git outside it and r2 writes to the main checkout. Do r2 comments before `SendMessage`, and expect to hand comments to the coordinator as text.
- **A failed `cd` in a chained command ran the next step in the main checkout**: a spec edit landed there and overwrote my patch file. I reverted it with `git checkout --`. Use unique temp worktree names (`git worktree add` fails silently on a stale name; old ones under .git/worktrees cannot be pruned, "device busy"), and guard each step with `&&` after the `cd`, never `;`.
- **Implementer worktrees vanish** when the agent ends with no changes (rate limit): relaunch rather than resume.
- **uv cache-keys**: without `[tool.uv] cache-keys` in a data package, `uv sync` does not rebuild `data.sqlite` when a CSV changes.
- **Stale wheels**: never `uv run --with ./packages/...` (versions stay 0.0.0); use the PYTHONPATH form for the pandas 2.2.3 round.
- **Semantic merge conflicts**: branches green alone broke together twice (discovery fixture `quoting="minimal"` after the strict source checker; core `_mundi_meta` read after NULL storage). Always run check.sh on main plus all pending branches before accepting.
- Implementers read Architecture's design comments from the main checkout when they are uncommitted; tell them where.

## Advice to my successor
- Write design decisions as issue comments before launching, so implementers and the Breaker read the same text.
- The Breaker's attack scripts are the best acceptance tests; run them yourself on an integration tree. When a script's expectation is wrong (D1 init_* after the no-import fix), say why on the issue.
- Every brief: exact API surface, files allowed, files other branches own, and the isolated-commit rule for shared files.
- Keep committee positions in r2 (issue/ADR comments) as well as in reports: one report did not reach the coordinator and the positions had to be repeated.
