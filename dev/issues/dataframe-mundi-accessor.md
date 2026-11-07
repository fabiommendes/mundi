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

# DataFrame.mundi accessor

Implements ADR 0010 (accessor). Depends on: "Core reads".

## Scope
`DataFrame.mundi[cols]` and `df.mundi[..., cols]` enrich a frame indexed by region id:
- one `select` per provider, joined in pandas;
- a repeated index is preserved;
- qualified names and `bind`.

## Acceptance criteria
- Tests with a repeated index, missing ids, columns from two providers, an ambiguous short name, and an uninstalled provider.
