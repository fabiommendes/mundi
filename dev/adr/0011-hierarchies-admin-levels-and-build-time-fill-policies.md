---
type: adr
status: proposed
tags: [phase-1, committee]
created: 2026-11-07
creator: Architecture
---

# Hierarchies, admin levels and build-time fill policies

Source: revision 2 R5/R6, revision 4 N1, N2, N6, N7. Breaker findings F11, F12, F13.

Amended in committee round 7 (Breaker C0011.1, C0011.2; round 7 rule B3).

## Context

`level` is depth, and depth differs across countries: BR states are level 4 and US states level 3 (F11). France has a European collectivity between regions and departments (N2). The legacy `continent` relation stores only exceptions (F12). Fill policies are no-ops, or they sum children across different years and territories (F13, N6, N7).

## Options considered

- Keep depth as the level, or assign levels per country and type.
- Fill at runtime, or at build time.

## Decision

- `admin_level` comes from the spine table `admin_levels(country, subdivision_type)`:
  - 0 for a country;
  - 1 for first-order ISO subdivisions;
  - 2 for the next administrative order;
  - NULL for regions that are not administrative.
  `level` leaves the contract. The build checks that each `(country, admin_level)` set partitions the country, unless the set is declared `partial`. `subtype` comes from a closed vocabulary.
- Non-ISO code systems get `admin_level` from their owning provider, declared per system in `_mundi_namespaces` (for example `dtb` declares `BR-MUN` as level 2), and the same partition check applies against the spine's levels (C0011.1).
- `admin_levels` rows may be `partition_exempt`. Regions of an exempt `(country, subdivision_type)` keep their `default` parent and get `admin_level` NULL, and the partition check skips them (round 7 rule B3). France, in pycountry 26.2.16 types: Metropolitan region and Metropolitan collectivity with special status (FR-20R) are 1; Metropolitan department is 2; European collectivity (FR-6AE) is NULL and linked by an overlay; Dependency (FR-CP Clipperton) is NULL and `partition_exempt`. The overseas types are dual identities (ADR 0005) and are not in France's `default` tree. So (FR, 1) and (FR, 2) partition metropolitan France.
- The build drops placeholder rows before the partition check, into `_mundi_dropped` with a reason. For DATASUS these are `uu0000` ("município ignorado"), the `uu000` regions, and `1190 REGIAO NAO DEFINIDA` (C0011.2).
- Every `region_m2m` relation is complete and is declared as either a `partition` or an `overlay`:
  - `default` is the administrative partition;
  - `continent` lists every membership and is an overlay;
  - `sovereignty` (for ISO dual identities) is an overlay;
  - `municipality → CIR` and `municipality → MACSUS` are two separate partitions.
  Aggregating an additive column over an overlay raises an error.
- Fill policies run at build time only, in `mundi-build`. A column declares `fill_policy`, either `none` or `sum_children(relation)`, where the relation must be a partition.
  - A parent is filled only when every child valid at the reference date R has a value from the same `(_source, _ref)`.
  - A filled parent records `_method=derived:sum_children`.
  - Existing values are never overwritten.
  - Each policy has a hand-written expected-output test.
  - The runtime never fills.
- Temporal edges (the hierarchy as it was in a past year) are deferred to the hierarchy spec in M1. That spec keeps these rules, and the France case is one of its acceptance tests.

## Consequences

- `regions(admin_level=1, country=...)` means the same thing in every country.
- Mixed-year columns (WDI most-recent values) are not filled up the hierarchy.
