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

# Spine release diff: never delete, retire, aliases and edge changes

Implements ADR 0005 (never delete, retire) and ADR 0006 (`_mundi_edge_changes`), and the spec's diff requirements. Depends on: "Spine data build".

## Scope
The spine build compares against the previous release's committed tables:
- a removed code is kept with `valid_to`;
- a reused code fails the build until it is disambiguated with `~YYYY`;
- a rename becomes a `former_name` alias;
- a parent change is written to `edge_changes`;
- `ids.csv` and `aliases` are append-only.

The first release is the baseline. Seed `former_name` aliases from the 121 renames between pycountry 24.6.1 and 26.2.16 (spec O21).

## Acceptance criteria
- Fixture-based tests for each rule: spec AT-11 to AT-14 and AT-16.
- The pycountry 24.6.1 to 26.2.16 diff produces the expected aliases, for example `Tjumenskaja` resolving to `RU-TYU`.
