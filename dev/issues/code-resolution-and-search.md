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

# code() resolution and search()

Implements ADR 0010 (`code()`, `search()`) and the spec's `code()` requirements and the round 7 rules. Depends on: "Core reads" and "Spine data build".

## Scope
- `code()` accepts:
  - an id;
  - ISO alpha-2, alpha-3 and numeric codes, and M49 codes, numeric as zero-padded strings or integers;
  - an alias, always resolving to the canonical id;
  - a single untyped name, with the precedence country, then continent, then M49 area, then world;
  - the path grammar: typed segments below the spine, untyped segments among ISO descendants at any depth.
- Name matching: exact NFC casefold, then aliases, then `name_key` with the transliteration table. Ambiguity raises `AmbiguousRegion`.
- Error hints name the systems that contain a name, and the distribution that provides a system.
- `search()`: deterministic order, a `provider` column, a `providers=` filter.

## Acceptance criteria
- Spec acceptance tests AT-1 to AT-10, AT-15 and AT-20 pass. The ones that need `dtb` data run against a test fixture provider until M3.
- Breaker's F2 cases each give the correct id or a `LookupError`.
- `code("Antarctica") == "AQ"`, `code("Africa") == "XAF"` and `code("M49:Africa") == "XX-M49:002"`.
