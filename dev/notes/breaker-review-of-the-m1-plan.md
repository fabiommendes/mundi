---
type: note
status: open
kind: investigation
tags: [committee, m1]
created: 2026-11-07
creator: breaker
---

# Breaker review of the M1 plan

Review of the 11 M1 issues under committee rule 3, by the Breaker member, 2026-11-07. Per-issue corrections are posted as comments on 9 of the issues; this note gives the summary, the fixture map and the execution plan.

## Verdict per issue

| Issue | Verdict | Main points |
|---|---|---|
| `mundi-build-schema-toml-loader-and-the-csv-codec` | accept with additions | Pin `\N` → `\\N` bytes, CRLF, float edge values, empty-string error, unit scaling. |
| `mundi-build-sqlite-writer-metadata-tables-and-validators` | accept with corrections | Split into writer+meta and validators. Vary the clock in the byte-identity test. Kill-mid-build test. F1/F3/F9 fixtures. |
| `mundi-build-downloaded-sources-cache` | accept with additions | Reject `www.ibge.gov.br`. Synthetic encoding/separator fixtures. |
| `spine-data-build-from-iso-codes-m49-and-continents` | accept with corrections | Blocked on spec round 9. Move the hatch hooks to `mundi-build`. No WESP codes in the spine. Add S1/S2/S4/S5/S6. |
| `spine-release-diff-never-delete-retire-aliases-and-edge-changes` | accept with corrections | Generic diff engine with pluggable identity (member set for DATASUS, S3). `edge_changes` gains `effective` and `relation` (S8). Committed pycountry 24.6.1 baseline. |
| `core-provider-discovery-snapshot-connection-policy-and-providers` | accept with corrections | Depend on the writer, not the spine. Fork, `snapshot_id` and thread tests from `r4d.py` and `s1.py`. |
| `core-reads-select-dtype-casts-column-names-dsl-region-and-regionset` | accept with corrections | Split into select+Region/RegionSet and registry+DSL. ATTACH >10 error (R5, otherwise uncovered). 50k-id `select`. `TypeError` for int ids. pandas 3 NA. |
| `code-resolution-and-search` | accept with corrections | Precedence contradicts the B2 ruling (M49 by code only). Pin AT-15. Legacy F2 regressions. A `dtb` fixture provider. |
| `dataframe-mundi-accessor` | accept | Scope and criteria fine. Small. |
| `mundi-verify-and-the-data-checks-in-r2-check` | accept with additions | `faketime` on CI. A `pd.Timestamp.now()` trap fixture. Depends on the spine build too. |
| `readme-rewrite-against-the-1-0-api` | accept | Fine as written. Runs last. |

## Gaps no issue covers

- A `mundi-build` issue for the generic hatch build hook and the `Requires-Dist` metadata hook (C0006.1). The spine issue holds them today, but M2 needs them again.
- The spec's must-close open points from round 7 (O1, O7, O8, O13, O14, O15, O17, O20, O21) block the spine build, `core-reads` (`valid_at` needs O7) and `code-resolution` (O1, O17, O20). Architecture's round 9 revision should close them before those issues start.
- The ATTACH-limit error (R5): now asked of `core-reads`.

## Fixture map: scratch scripts to tests

| Script | Becomes |
|---|---|
| `$TMPDIR/bk2/s2.py`, `$TMPDIR/bk2/r4a.py` | `packages/mundi-build/tests/test_codec.py`: `NA`, `076`, `Int64` above 2^53, `\N`, CRLF, NFD, float edges |
| `$TMPDIR/bk/p5.py` | writer test: a killed build keeps the previous file |
| `$TMPDIR/bk2/s1.py` | writer inode test (S2 negative control, S3 consistency); discovery thread test (S4); `core-reads` ATTACH >10 error (S1) |
| `$TMPDIR/bk/p1.py` | `core-reads`: F19 `hasattr`, `RegionSet` hash, F6 duplicate column as a use-time ambiguity; writer: F9 `uint32` banned |
| `$TMPDIR/bk/p3.py` (with the legacy build in `/tmp/claude-1000/breaker`) | `code-resolution`: pinned 1.0 answers for every F2 input; writer validator: the F1 orphan shape (`BR-110001`) |
| `$TMPDIR/bk/p4.py` | `core-reads`: 5570-region loop under 0.5 s (legacy per-id path took 6.7 s) |
| `$TMPDIR/bk2/r3b.py` | `core-reads`: 50k-id `json_each` timing and the int-id `TypeError`; `verify`: the `pd.Timestamp.now()` trap that freezegun misses |
| `$TMPDIR/bk2/r4d.py` | discovery: a lock held at fork is free in the child; `snapshot_id` mismatch after an upgrade |
| `$TMPDIR/bk2/s3.py` | `code-resolution`: `name_key` cases (`Paraná`/`Paranã` exact first, `Łódź` via the transliteration table) |
| `$TMPDIR/bk2/s7.py` | spine build: G1 accept/reject lists, multi-depth ISO types (FR, AZ, IQ, RS), depth-1 and no-subdivision counts for the leaf exemption, dual candidates |
| `$TMPDIR/bk2/r3a.py` | diff: generator of the committed pycountry 24.6.1 baseline (121 renames) |
| `$TMPDIR/bk2/r4c.py` | `code-resolution`: untyped name clashes (Niger, Luxembourg, ...) and Bom Jesus |
| `$TMPDIR/ibge/*.json` (localidades dump) | `code-resolution`: the tiny `dtb` fixture provider (Bom Jesus ×5, district `220190305`, Campo Grande `350950235`/`355030816`, the three Brasílias); M3 later |
| `$TMPDIR/sus/*` (DATASUS 2015/2023/jun26) | diff: a synthetic `23011` member-set reuse fixture (M1 engine, real data in M3) |
| `$TMPDIR/bk2/r4b.py`, `$TMPDIR/ne/*` | M4, not M1 |

Raw upstream files never enter git. The fixtures derived from IBGE and DATASUS are small synthetic or extracted tables of codes and names.

## Execution order and parallel groups

Each line is a wave. Issues in one wave can run in parallel worktrees: they touch different modules.

0. **Gate:** spec revision accepted (round 9), closing the must-close open points.
1. **Wave 1:** `codec` (in `mundi_build/codec.py`, `schema.py`) ‖ `sources cache` (in `mundi_build/sources.py`).
2. **Wave 2:** `writer + metadata` (split part a, `mundi_build/writer.py`).
3. **Wave 3:**
   - `validators` (split part b, `mundi_build/validate.py`);
   - the new `hatch hooks` issue (`mundi_build/hatch.py`);
   - `core discovery and snapshot` (`mundi/_providers.py`, fixture providers built with the writer).
4. **Wave 4:**
   - `spine data build` (`packages/mundi-spine/`), which needs the gate, the validators and the hooks;
   - `core-reads` part a (`mundi/_select.py`, `mundi/region.py`).
5. **Wave 5:**
   - `core-reads` part b (`mundi/_names.py`, `mundi/_dsl.py`);
   - `spine diff` (`mundi_build/diff.py`, spine baseline);
   - `verify + r2 check` (`mundi/verify.py`, `scripts/check.sh`, CI workflow).
6. **Wave 6:** `code-resolution and search` (`mundi/_resolve.py`, `mundi/search.py`) ‖ `accessor` (`mundi/accessor.py`).
7. **Wave 7:** `README`.

Shared-file hazards and their rule:
- `mundi/__init__.py` exports, `packages/mundi-build/pyproject.toml` and `uv.lock`: only the integrator (coordinator) merges changes to them. Each worktree lists the exports it adds in its PR text instead of editing `__init__.py`. A dependency change is its own small merge before the dependent work.
- `scripts/check.sh` and the CI workflow: only the verify issue edits them in M1.
- The test fixture provider builder (`tests/fixtures/providers.py`) is created by the discovery issue. Later issues only add fixtures to it, never refactor it, during M1.
