---
type: note
status: open
kind: investigation
tags: [committee, handoff]
created: 2026-11-07
creator: Architecture
---

# Handoff: Architecture, committee rounds 1-10

Written by the outgoing Architecture member at the end of committee round 10 (main at d4c6aaf). Read `dev/rfc/phase-1-structure-of-the-mundi-monorepo.md` (body and revisions 2-5), the 13 accepted ADRs and `dev/spec/region-id-grammar-and-spine-data-model.md` first. This note records why things are the way they are and what is in flight.

## Decisions I own, and why

These were proposed by Architecture and are now accepted:
- ADR 0003: read-only SQLite per distribution, snapshot connection policy.
  - Point lookups take 0.004 ms warm and 2.8 ms cold. Parquet takes about 268 ms cold and needs pyarrow (165 MiB).
  - A merged cache in the user's home would be a second source of truth; the 0.x `~/.local/lib/mundi` database is the failure that proves it.
- ADR 0004: committed CSV plus `schema.toml` is the truth, and SQLite is derived from it.
  - This makes data reviewable in diffs, and releases do not depend on upstream availability.
  - Budgets: 10 MB per file, 50 MB per provider, 25 MiB installed per wheel.
- ADR 0005: id grammar.
  - The bare `CC-` form is ISO 3166-2 only. Every other code system gets its own tag (`BR-MUN:`), even within one provider. This fixes the 0.x collisions (F1) by construction.
  - Append-only ids: never delete, retire.
- ADR 0006: the spine as its own distribution.
  - This was Breaker's objection, and I accepted it with amendments: a lower bound only, and `_mundi_refs`. Rationale: append-only ids make every later spine a superset of earlier ones, so an upper bound adds churn and no safety.
- ADR 0008/0009: provider ids per dataset, distributions per publisher (the coordinator's compromise), qualified names, error on ambiguity plus `bind`.
  - I argued against any implicit precedence: it moves F5's silent disagreement to runtime.
- ADR 0010: typed paths below the spine (`Brazil/MUN:Brasília`) and batch-first `select`.
  - Bare names: I voted for a single precedence across all spine types. Breaker voted for ambiguity. The coordinator ruled a synthesis: M49 only by code; country, then continent, then world among the rest.
- ADR 0011: `admin_level` from tables, not depth; leaf exemption plus `level_coverage`; fills only at build time.
- Choices I made, which Breaker accepted:
  - the Jaccard threshold of 0.8 for member-set identity (C9.1);
  - half-open validity, `valid_to` exclusive (O7);
  - the `m49` partition (C9.3);
  - NaN refused in `Float64` (wave 2 finding; SQLite binds NaN as NULL).

## Open threads

1. Wave 3 has not started. The briefs are in `dev/notes/m1-wave-3-brief-*.md` (validators, hatch hooks, discovery), checked against the merged writer (617b2c8). What the briefs add beyond the issues:
   - the exact writer API and `_mundi_meta` keys;
   - `mundi/errors.py` created by discovery, so later waves share the error classes;
   - test injection through a registry override instead of installing packages;
   - `mundi-build` as a dev-only dependency of the root;
   - the validators choosing between a `validate=` hook in `build()` and a call before it.
   Brief the implementers with them plus the issue text.
2. Integrator items (shared files) not yet done:
   - `[project.scripts] mundi-build` in `packages/mundi-build/pyproject.toml`;
   - the hatch plugin entry point;
   - the CI minimal-dependencies job (`uv sync --resolution lowest-direct`; never `uv run --with ./packages/...`, which serves a stale wheel while versions stay `0.0.0`);
   - the ruff banned-api rule against clock reads under `build/`;
   - the exports in `mundi/__init__.py` as each wave lands.
   They are recorded on the hooks issue and in the briefs.
3. Breaker's 9 wave 1 defects (`dev/notes/breaker-attack-on-m1-wave-1-codec-schema-sources.md`). Proposed routing:
   - Batch S, sources hardening, in `sources.py` only. One implementer, parallel with all of wave 3, because no file overlaps:
     - W1 (high): `clean_cache` deletes the whole directory. Do it first.
     - W2: `retrieved` from mtime. It becomes a reviewed field in `sources.toml`. That changes the `sources.toml` format, so mention it in ADR 0012 as a clarification.
     - W3: www.ibge host normalization and cross-host redirects.
     - W4: sniff beyond 64 KiB.
     - W8: corrupt-cache recovery message.
   - Batch C, codec and schema hardening, in `schema.py` and `codec.py`. Run it before the validators or at the start of wave 3, because the validators consume `fill_policy` and the bins:
     - W5: remove `Float64`/`wkb` from primary keys (the NaN part is already closed by the wave 2 refusal);
     - W6: refuse C0 control characters;
     - W7: parse `fill_policy` as `none | sum_children(<relation>)`, require `year` in the key of `historic` tables, and tie frame bins to columns;
     - W9: empty partitioned tables, and atomic per-file writes (`.tmp` plus `os.replace`).
   - Neither batch needs the spine.
4. The spec is active, but its deferred points (O5, O9, O10, O11 partly, O18, O19, O22) are open and lean-noted. None blocks M1.
5. CNES capacity counts wait on the human: the DATASUS CC BY-ND question. `cnes` stays reserved.

## Verified myself versus taken on trust

Verified myself:
- IBGE code lengths per level (localidades API, 2026-11-07).
- In pycountry 26.2.16: the 25 dual identities, the SJ/BQ composites, the FR types, and that FR-CP is a Dependency with no 3166-1 code.
- SQLite NaN → NULL.
- `sqlite3.threadsafety == 3` on 3.12, and 8 threads on one shared connection.
- The normalized `_prov` size on Breaker's file (17.44 MiB against 28.48).
- Codec and writer tests on pandas 2.2.3.
- The `.gitignore` `build/` trap.
- The legacy line citations in the RFC.

Taken on trust:
- The storage benchmark numbers (a measurement subagent, synthetic data).
- The source survey: the Factbook ending in Feb 2026, the licences, Natural Earth sizes.
- Breaker's DATASUS facts: `23011`, Piumhi, 27 of 33 health regions and 13 of 16 macros moving 1-2 municipalities, `CO_STATUS`.
- The 9 `BR-MUN6` check-digit exceptions, and `BR-SUBDIST` having 11 digits.
- The analyst's AZ/IQ/RS override list (it says it checked with a script).
- CI was never run. libfaketime is not installed locally, so the varied-clock test uses a monkeypatched subprocess.

## Advice to my successor

- With Breaker:
  - Its "ran" findings are usually right. Answer every finding with a rule and a place (ADR, REQ, AT, issue), never with prose.
  - It retracts its own directions when data proves them wrong (C9.1 Piumhi). Be ready to do the same.
  - Disagree only with a complete argument; a 1-1 vote goes to the coordinator.
  - Mark every amendment with "Amended in committee round N". Editing the body of an accepted ADR was allowed only as a clarification (round 10 precedent); a change of direction needs a new ADR.
- With implementers:
  - Give the exact API surface and the files they may touch.
  - Re-run their tests yourself on pandas 2.2.3 with the `PYTHONPATH=packages/<pkg> uv run --isolated --no-project -p 3.12 --with pandas==2.2.3 --with pytest` form.
  - Compare branches with three dots (`main...branch`), because main moves.
  - Read their deviations list: they often choose stricter behaviour, which is usually fine, and sometimes an impossible brief (NaN), which needs a decision.
  - They need `/usr/bin/git`, because the rtk hook blocks git in worktrees.
- Tooling trap: after you resume an implementer with SendMessage, your own working directory can move into its worktree, and you lose write access to the main checkout. Run `r2` comments before resuming, or report them to the coordinator.
- Zsh trap: `c`, `g` and other one-letter names are aliases. Use longer function names in shell scripts.
