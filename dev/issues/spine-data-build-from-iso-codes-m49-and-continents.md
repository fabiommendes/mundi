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

# Spine data build from iso-codes, M49 and continents

Implements ADR 0005, 0006 and 0011 and the spec `dev/spec/region-id-grammar-and-spine-data-model.md` (with the round 7 Architecture comment). Depends on: the two mundi-build issues for the codec and the writer.

## Scope
Build `packages/mundi-spine` data, from pinned pycountry 26.2.16 (iso-codes), UN M49 and the project's continents table:
- committed tables (`schema.toml` plus CSV):
  - `region` with `valid_from`/`valid_to`;
  - `relation` with `default`, `continent` (complete, Russia in XEU and XAS), `sovereignty` and `subdivision_overlay`;
  - `aliases`;
  - `former_codes.csv` with cited sources (the six Natural Earth codes);
  - `dual_identities` (the 25-entry list);
  - `admin_levels` with `partition_exempt`;
  - `code_systems`;
  - `ids.csv` (continents, M49 areas if minted, WESP short codes reserved);
  - the user-assigned list (`XK`);
- `data.sqlite` built by the hatch hook;
- the `mundi.data` entry point (`mundi = "mundi_spine"`);
- a hatchling metadata hook for `Requires-Dist` (C0006.1), and `spine_version`.

## Acceptance criteria
- The spec's acceptance tests that concern spine data pass: grammar table, Puerto Rico and the other duals, Alsace levels, Clipperton exempt, IN-OR former code, Niger, `continent` completeness, numeric and alpha-3 routes.
- Every country has a continent.
- Every M49 area and continent has children.
- Wheel installed size is under 25 MiB.
