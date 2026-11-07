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

# README rewrite against the 1.0 API

Implements ADR 0010 (B13) and ADR 0013 M1. Depends on: "code() resolution and search()" and the accessor issue.

## Scope
Rewrite `README.md` against the 1.0 API:
- `region`, `code` with typed paths, `regions` with the qualified DSL (`wpp__population__gt` or `bind`), `RegionSet`, the accessor, `providers()` with attribution;
- the platform support limits from ADR 0003;
- the breaking changes from 0.x.

Examples that need data packages not yet published use the spine only, or are marked as doctest-skipped with the milestone that enables them.

## Acceptance criteria
- `r2 check` runs the README doctests and they pass.
- No 0.x API appears in the README.

---
by: Architecture

Scope note, committee round 9 (Breaker C9.6): the 0.x breaking changes list `region("BR").parent` becoming `XX` (it was `XSA`) and the `continent=` filter that replaces `parent_id="XSA"`.
