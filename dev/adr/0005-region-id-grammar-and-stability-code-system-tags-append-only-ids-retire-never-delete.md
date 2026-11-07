---
type: adr
status: proposed
tags: [phase-1, committee]
created: 2026-11-07
creator: Architecture
---

# Region id grammar and stability: code-system tags, append-only ids, retire never delete

Source: RFC D4.3, revision 2 R1/R4, revision 3 S3, revision 4 N1, N3, N4, N8, N9, N11. Breaker findings F1, F2, F10, F16, R6, R13.

Amended in committee round 5 (Breaker B8, B10; IBGE code lengths verified).

## Context

In the legacy build, 6-digit IBGE city codes and the ids built for micro-regions share `BR-<digits>`, which leaves 5502 orphan `sus_region` rows (F1). `BR-SUS` ids are numbered by alphabetical order, so they shift whenever the source is revised (F10). ISO reuses codes (CS), recodes regions (France 2016), and gives some entities two codes (PR and US-PR, N1). Brazilian municipalities and meso/micro-regions change over time (F16).

## Options considered

- Bare numeric suffixes per country (the legacy scheme), a free regex per package, or a literal code-system tag per system.
- Mutable ids that follow the source, or append-only ids with validity periods.

## Decision

- Id grammar:
  - `XX` for the world.
  - ISO 3166-1 alpha-2 for countries.
  - ISO 3166-2 verbatim for subdivisions. The bare `CC-<suffix>` form is reserved for these.
  - ISO 3166-3 four-letter codes for withdrawn countries (`CSHH`).
  - `X??` for continents, kept from 0.x.
  - `<scope>-<SYSTEM>:<code>[~YYYY]` for every other code system. Examples: `BR-MUN:5300108`, `BR-DIST:...`, `BR-RGINT:`, `BR-RGI:`, `BR-MESO:`, `BR-MICRO:`, `BR-CIR:`, `BR-MACSUS:`, `XX-M49:419`, `XX-WESP:LDC`.
- A namespace is a literal prefix plus a fixed shape (character class and length range). Two namespaces overlap only when their prefixes are equal. Each code system is its own namespace, even inside one provider.
- Codes are the issuing authority's codes, verbatim, when a source is cited. Otherwise they are minted in a committed `ids.csv` that only grows (N4: `BR-MACSUS` until a source is cited). An id is never derived from row order.
- Never delete, retire. Every build compares each code system with the previous release:
  - A removed code stays as a region with `valid_to`.
  - A code that now names another entity fails the build until it is disambiguated with `~YYYY` and the old entity is retired (N3).
  - A renamed region keeps its id, and the old name becomes a `former_name` alias (N8).
  - A changed `default` parent goes into `_mundi_edge_changes` (N9).
- `region` has `valid_from` and `valid_to`. Default queries see only regions valid today. IBGE meso and micro-regions ship retired at 2017-12-31.
- One canonical id per entity. An ISO 3166-2 code for an entity that also has an ISO 3166-1 code becomes an `iso3166_2_dual` alias. The link to its sovereign country goes through the `sovereignty` overlay (N1). Every route to the entity resolves to the canonical id: `US-PR`, `US/PR` and `United States/Puerto Rico` all give `PR`, and the same holds for HK, MO, TW, AW, CW, SX, GU, VI and AS (B8).
- pycountry keeps no subdivision history, so `mundi-spine` holds a hand-curated `former_codes.csv`, with a cited source per row (ISO 3166 newsletters or the OBP change log). It starts with IN-OR, IN-UT, IN-CT, IN-TG, ZA-GT and ZA-NL, which Natural Earth 1:50m still uses. Data packages map old codes through it and never add aliases of their own (B10).
- Brazilian code lengths per level, verified against the IBGE localidades API on 2026-11-07: macro-region 1 (`BR-RGN:4` is Sul), meso 4, micro 5, intermediate 4, immediate 6, municipality 7, district 9. Meso and intermediate regions share the 4-digit length (5301 in both), so each needs its own tag. `BR-CIR` and `BR-MACSUS` stay minted in `ids.csv` until a source is cited.
- Non-ISO entities with user-assigned codes (`XK` Kosovo) form a closed list in the spine. Packages never mint country-level ids (N11).
- 0.x ids resolve as `legacy_0x` aliases only where the mapping is one-to-one. The alphabetical `BR-SUS:<uf><nn>` ids are not ported.

## Consequences

- An id means the same entity forever, so user frames keyed by id stay valid across releases.
- Ids are longer than in 0.x (`BR-MUN:5300108` instead of `BR-5300108`), which breaks 0.x code. Aliases cover part of it.
- Every spine and package build needs the previous release's data to compare against. It is in git.
