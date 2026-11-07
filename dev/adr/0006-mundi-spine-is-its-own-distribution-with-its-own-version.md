---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# mundi-spine is its own distribution with its own version

Source: revision 3 O1-O4, revision 4 N9 (Breaker objection on D4.4, closed).

Amended in committee round 7 (Breaker C0006.1, C0006.2, C0006.3).

Amended in committee round 8 (spec S6, S8).

Amended in committee round 9 (Breaker C9.2, C9.3).

## Context

As long as the identity spine shipped inside the core wheel, a core release could change the spine without the resolver noticing. A data package built against one spine could then load against another (R1). Official codes can disappear upstream (N9).

## Options considered

- Keep the spine in the core wheel and version it with the code.
- Make the spine its own distribution, with its own version and with compatibility declared by the data packages.

## Decision

- The spine is the distribution `mundi-spine`: provider id `mundi`, package `mundi_spine`, source in `packages/mundi-spine`, versioned with CalVer.
  - It holds the world, continents, M49 areas, ISO 3166-1/2/3, the closed list of user-assigned codes, the `default` hierarchy, the `m49` partition (round 9, C9.3), `admin_levels`, `admin_level_overrides`, the derived `level_coverage` (C9.2), `territorial_overlap`, `_mundi_aliases` and `_mundi_edge_changes`. `_mundi_edge_changes` records `child`, `relation`, `old_parent`, `new_parent`, `effective`, `date_precision` and `spine_version`, keyed by `(child, relation, effective)`, so a hierarchy can be rebuilt at a date (spec S8).
  - `mundi` depends on `mundi-spine>=X`.
- Its `_mundi_meta` carries `spine_version`. Each data package records `built_against_spine` together with a hash of the `default` edges it aggregated over. It declares `Requires-Dist: mundi-spine>=<that version>`, as a lower bound only.
  - Ids are append-only (see the ADR on the id grammar), so every later spine contains the one a package was built against. An upper bound would force a republish on every spine refresh and add no safety.
- Each data package ships `_mundi_refs`, the distinct foreign ids it references. At load:
  - Missing ids disable the package, and the reason lists them.
  - Retired ids give a warning that names their successors.
  - Changed edges under aggregated regions give a warning.
- `_mundi_aliases` only grows. Its kinds are `successor`, `former_code`, `former_name`, `iso3166_2_dual`, `common_name`, `legacy_0x` and `alternate_code` (C0006.3; `common_name` added in round 8, spec S6). Ownership follows the target id (ADR 0005, rule B1).
- A hatchling metadata hook generates `Requires-Dist: mundi-spine>=<built_against_spine>` from the built file, and `r2 check` asserts that the two agree (C0006.1).
- A spine release that raises its `schema_version` declares `Requires-Dist: mundi>=<first core that reads it>`. The core never drops support for a spine `schema_version` within a major (C0006.2).
- A spine refresh (for example a new iso-codes release) needs no core release, and a core release does not change the spine.

## Consequences

- pip and uv refuse a spine that is too old for an installed data package.
- One more distribution to release.
- The spine build carries the never-delete check and the edge-change check.
