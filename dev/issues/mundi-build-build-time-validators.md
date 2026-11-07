---
type: issue
status: backlog
tags: [m1]
relatedTo: [mundi-build-sqlite-writer-metadata-tables-and-validators, 0011-hierarchies-admin-levels-and-build-time-fill-policies]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
---

# mundi-build: build-time validators

Part (b) of the split of `mundi-build-sqlite-writer-metadata-tables-and-validators` (Breaker M1 plan review). Implements the fatal checks of ADR 0007 and the hierarchy checks of ADR 0011. Module `packages/mundi-build/mundi_build/validate.py`.

Depends on: `mundi-build-sqlite-writer-and-metadata-tables`. Wave 3.

## Scope
Validator framework run before publish. A failing check aborts the build with a message naming the table, the rows and the rule. The checks:
- unique keys;
- ids that match the id grammar and fall inside the provider's own namespaces, or are known to the spine or a declared dependency;
- no orphan parents, m2m endpoints or data ids;
- no cycles in `default`;
- dtypes and nullability as declared, with unsigned and narrow integer types banned;
- reserved column names, `__` and operator names banned;
- no `type = country` outside the spine;
- rows dropped for lack of an id recorded in `_mundi_dropped`, with a threshold per source;
- the partition check with the leaf exemption (ADR 0011, spec REQ-26);
- package regions reachable from the spine through a partition (S7);
- additivity within one `(_source, _ref)`, where XX sums country-level entities only and `territorial_overlap` cases give warnings (S4);
- `PRAGMA foreign_key_check`;
- the ruff banned-api rule against clock reads under `build/`. The rule lives in the root ruff config; list it in the PR text for the integrator, and do not edit shared files.

## Acceptance criteria
Each check has a failing fixture and a passing one, including:
- F1: a link row to `BR-110001`, a 6-digit id outside any namespace, fails;
- F3: a country whose continent cell is the string `NA` passes the codec and keeps its continent; a missing continent fails;
- F9: a `uint32` column fails;
- leaf exemption: JP-like and AQ-like fixtures pass with no `partial_levels` rows.

---
by: Architecture

Scope change, committee round 9 (Breaker C9.1, C9.2, C9.5, C9.6):
- Additivity and `sum_children` over a level use the covered set from `level_coverage`.
- When both sides of a `territorial_overlap` carry values and the column declares no `overlap_basis`, the build FAILS. It no longer only warns (AT-41).
- Fills over `default` skip `withdrawn_country` regions unless `territory_basis = as_reported` (AT-42).
- The generic member-set diff helper with the 0.8 Jaccard threshold lives with the diff issue; the validators only consume its result.

---
by: Architecture

Round 11 (Architecture): launched on branch `m1-validators`. Decisions: validation is a separate call before `build()` (the writer stays write-only); `validate(loaded, *, meta, known_ids, known_namespaces, known_relations, reserved_tags, dropped, dropped_thresholds, spine) -> Report(errors, warnings, level_coverage)` with stable rule ids; tables found by committed name (`region`, `relation`, `aliases`); a column is additive iff its table declares `sum_children(...)`; `foreign_key_check` stays in the writer. The fill engine (AT-42) moved to the new issue `mundi-build-build-time-fill-policies-sum-children`.
