---
type: issue
status: completed
tags: [m1]
relatedTo: [0011-hierarchies-admin-levels-and-build-time-fill-policies, mundi-build-build-time-validators]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# mundi-build: build-time fill policies (sum_children)

Gap found by Architecture (round 11): ADR 0011 puts fill policies in `mundi-build` at build time, but no M1 issue implements them. The validators issue only checks them. Module `packages/mundi-build/mundi_build/fill.py`.

Depends on: `mundi-build-build-time-validators` (relation kinds, `level_coverage`). Wave 4, before the spine data build needs it.

## Scope
- `sum_children(<relation>)`, where the relation is a declared partition (the schema parses it as `TableSchema.fill_relation`).
- A parent is filled only when every child valid at the reference date R has a value from the same `(_source, _ref)`; existing values are never overwritten; a filled row gets a new provenance record with `method = derived:sum_children`.
- Over a level, the children are the covered set of `level_coverage` (C9.2).
- Over `default`, `withdrawn_country` regions are skipped unless the column declares `territory_basis = as_reported` (C9.6).
- The runtime never fills.

## Acceptance criteria
- A hand-written expected-output test per policy (ADR 0011).
- AT-42: a fixture with values for `CSHH`, `CZ` and `SK` at 1990-01-01 and `fill_policy = sum_children(default)` fills `XX` without `CSHH`; with `territory_basis = as_reported` it includes `CSHH`.
- A parent with one child missing a value, or with children from two `(_source, _ref)` pairs, is not filled.

---
by: Architecture

Architecture, committee round 13 (launch of `m1-fill`). Decisions that refine the round 12 brief `dev/notes/m1-brief-fill-engine-sum-children.md`; where they differ, this comment wins.
- Signature: `apply_fills(loaded, *, region, relation, relation_kinds) -> LoadedTables`, pure, never mutates its input. `region` and `relation` are the spine frames (plus the package's own regions and edges for a package build); `relation_kinds` maps relation to `partition`/`overlay`. No `reference_date` argument: R is the reference date of the children's provenance record, per row group. No `level_coverage` argument: the schema grammar has only `sum_children(<relation>)`, so there is no "fill over a level" form in 1.0; the ADR 0011 sentence about `sum_children` over a level has no case until a schema form for it exists.
- Grouping: per table, per value of the non-id primary-key columns (`year` for historic tables), per `(source_id, ref)` of the children's provenance. The method is not part of the group key, so fills chain bottom-up (municipalities to states to country) in one call, deepest parents first, until a fixpoint.
- A parent is filled only when every child of it in the relation that is valid at R has a non-NA value in that group; existing parent values are never overwritten; NA children block the fill.
- New provenance records copy `source_id` and `ref` and set `method = derived:sum_children`; their integer ids continue after the largest existing `_prov`, numbered in a deterministic order (table, group key, parent id).
- `default` and `withdrawn_country`: skipped unless the table declares `territory_basis = as_reported` (AT-42).
- Territorial overlaps over `default`: with `overlap_basis = claimant` the ISO 3166-1 or user-assigned side (`territorial_overlap.child`: XK, EH, SJ) is skipped when filling its `default` parent, because the claimant already includes it; with `listed` nothing is skipped. Without `overlap_basis` the validator has already failed the build when both sides carry values.
- Int64 sums stay Int64; Float64 sums go through `codec.to_float64`.
- Pipeline in `hatch._build`: validate, `apply_fills`, validate again on the filled tables (a filled parent can create a new overlap pair or additivity finding), then `writer.build`. `_spine_context` may expose more spine frames in `known_tables` if the fill needs them.
- Filled rows exist only in `data.sqlite`, never in the committed CSVs.
- Files: `packages/mundi-build/mundi_build/fill.py`, `hatch.py` (pipeline only), tests under `packages/mundi-build/tests/`. Nothing else.

---
by: Architecture

Architecture, round 13: `m1-fill` (76e29b9, c89269a) ACCEPTED. check.sh 926 passed, 1 skipped; pandas 2.2.3 925 passed, 1 skipped (re-run by Architecture in a clean worktree).
Deviations accepted, they refine my launch comment:
- One derived provenance record per distinct `(source_id, ref)`, shared across filled rows and tables, numbered by first use over (table, remaining key, source, ref). Better than one per row (ADR 0007 normalizes provenance).
- One row has one `_prov`: a parent row with any non-NA value is left alone, NA cells included; an all-NA parent row is replaced by the filled row.
- A group whose `ref` is not a date (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`) is never filled. Follow-up for the validator, not this branch: refuse a non-date `ref` in a table that declares `sum_children`, so the skip cannot be silent.
- The second validate runs only when the fill added rows.
Open, for the spec owner: ADR 0011 says a column declares `fill_policy`, the schema (merged since wave 1) declares it per table. Per table stays for 1.0; the ADR text needs a clarification, not a change of behaviour.
Close on merge.
