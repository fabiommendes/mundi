---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Hierarchies, admin levels and build-time fill policies

Source: revision 2 R5/R6, revision 4 N1, N2, N6, N7. Breaker findings F11, F12, F13.

Amended in committee round 7 (Breaker C0011.1, C0011.2; round 7 rule B3).

Amended in committee round 8 (Breaker S1, S2, S7; spec O15).

Amended in committee round 9 (Breaker C9.2, C9.3, C9.4, C9.6).

Amended in committee round 11 (D3: one code system per (scope, admin_level) across installed packages; `verify()` runs REQ-26 over all providers).

Amended in committee round 13 (clarification: `fill_policy` is declared per table in `schema.toml`, as the wave 1 schema does; a table has one fill policy and every value column follows it).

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
  `level` leaves the contract. The partition check for level k applies only to regions that have at least one `default` child with `admin_level >= k`. Leaves are exempt, but the exemption does not make a level cover the country: the build writes the derived `level_coverage(country, admin_level, leaf_id)` with the exempted leaves needed to cover it (BE-BRU at (BE, 2), IT-23, CZ-10, ES-CE, ES-ML, PH-00, ...), and additivity and `sum_children` over a level use the covered set (round 9, C9.2). With the exemption, countries with one ISO level (171 in pycountry 26.2.16), countries without subdivisions (49), and leaf subdivisions such as FR-CP pass (spec S1). `subtype` comes from a closed vocabulary file: ISO types in snake_case, where an unknown ISO type fails the build. `type` is one of world, continent, m49_area, country, withdrawn_country, subdivision, plus the package types (municipality, district, subdistrict, macro_region, meso_region, micro_region, intermediate_region, immediate_region, health_region, health_macro_region, country_group) (spec O15).
- A curated `admin_level_overrides(id, admin_level, expected_type, expected_parent, reason)` table is applied after `admin_levels`; the build fails when upstream's ISO type or parent for an overridden id differs from the expected ones, which forces a review on a spine refresh (round 9, C9.4). It covers ids whose ISO type sits at different depths, such as FR-20R (1), FR-75C (2) and FR-69M (2), and the same pattern in AZ, IQ and RS (spec S2).
- Non-ISO code systems get `admin_level` from their owning provider, declared per system in `_mundi_namespaces` (for example `dtb` declares `BR-MUN` as level 2), and the same partition check applies against the spine's levels (C0011.1).
- At most one installed data package declares a code system for a given (scope, admin_level) with admin_level 1 or 2. When two or more do, the import check disables every package involved, as for a namespace overlap; the spine is never disabled. Levels a package adds over spine ISO levels are already checked at that package's build (REQ-56). `mundi.verify()` also runs the REQ-26 partition check over the union of all enabled providers (committee D3, round 11; needs a spec REQ next to REQ-56 and a discovery check).
- France, in pycountry 26.2.16 types: Metropolitan region is 1, Metropolitan department is 2, and Dependency (FR-CP Clipperton) is 1, a leaf exempt from the level-2 check. FR-20R, FR-75C and FR-69M are set by overrides. European collectivity (FR-6AE) is NULL and linked by the `subdivision_overlay` relation. `partition_exempt` from round 7 is dropped in favour of the leaf exemption (round 8). The overseas types are dual identities (ADR 0005) and are not in France's `default` tree. So (FR, 1) and (FR, 2) partition metropolitan France.
- The build drops placeholder rows before the partition check, into `_mundi_dropped` with a reason. For DATASUS these are `uu0000` ("município ignorado"), the `uu000` regions, and `1190 REGIAO NAO DEFINIDA` (C0011.2).
- Every `region_m2m` relation is complete and is declared as either a `partition` or an `overlay`:
  - `default` is the administrative partition;
  - `continent` lists every membership and is an overlay;
  - `m49` is a partition, the M49 tree: each country under its most specific M49 area, areas up to `XX`; `code("001")` is `XX` (round 9, C9.3, spec REQ-61);
  - `sovereignty` (for ISO dual identities) is an overlay;
  - `municipality → CIR` and `municipality → MACSUS` are two separate partitions, and `susterr` also declares `CIR → UF` and `MACSUS → UF`. Every package region must be a child, in some partition, of a spine region or of a region reachable from the spine, and the package build checks this. Typed path segments resolve through any partition in which their system appears as a child (spec S7).
  - `territorial_overlap` (`kind = disputed | composite`) is an overlay (ADR 0005).
  Aggregating an additive column over an overlay raises an error.
- Fill policies run at build time only, in `mundi-build`. A column declares `fill_policy`, either `none` or `sum_children(relation)`, where the relation must be a partition.
  - A parent is filled only when every child valid at the reference date R has a value from the same `(_source, _ref)`.
  - A filled parent records `_method=derived:sum_children`.
  - Existing values are never overwritten.
  - Each policy has a hand-written expected-output test.
  - The runtime never fills.
  - Fills over `default` skip `withdrawn_country` regions unless the column declares `territory_basis = as_reported`, so Czechoslovakia is never summed with CZ and SK (round 9, C9.6).
- Temporal edges (the hierarchy as it was in a past year) are deferred to the hierarchy spec in M1. That spec keeps these rules, and the France case is one of its acceptance tests.

## Consequences

- `regions(admin_level=1, country=...)` means the same thing in every country.
- Mixed-year columns (WDI most-recent values) are not filled up the hierarchy.

---
by: Architecture

Architecture position on committee D3 (round 11): both, with (b) as the rule and (a) as the backstop. A doubly covered level silently doubles sums at runtime, so it must be refused where the user is: at import. Proposed wording, new bullet after the C0011.1 paragraph: 'At most one installed data package declares a code system for a given (scope, admin_level) with admin_level 1 or 2. When two or more do, the import check disables every package involved, as for a namespace overlap; the spine is never disabled. Levels a package adds over spine ISO levels are already checked at that package's build (REQ-56). mundi.verify() also runs the REQ-26 partition check over the union of all enabled providers.' Needs a spec REQ next to REQ-56 and a discovery check.

---
by: Coordinator

`city` joins the types of package regions (provider `wup`). It is exempt from the partition parent, as `country_group` is, and has exactly one overlay edge to its country. REQ-55 has the rule.
