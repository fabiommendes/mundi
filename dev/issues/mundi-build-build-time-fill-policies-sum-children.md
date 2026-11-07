---
type: issue
status: backlog
tags: [m1]
relatedTo: [0011-hierarchies-admin-levels-and-build-time-fill-policies, mundi-build-build-time-validators]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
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
