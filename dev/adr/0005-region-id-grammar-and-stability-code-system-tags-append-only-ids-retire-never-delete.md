---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Region id grammar and stability: code-system tags, append-only ids, retire never delete

Source: RFC D4.3, revision 2 R1/R4, revision 3 S3, revision 4 N1, N3, N4, N8, N9, N11. Breaker findings F1, F2, F10, F16, R6, R13.

Amended in committee round 5 (Breaker B8, B10; IBGE code lengths verified).

Amended in committee round 7 (Breaker C0005.1-C0005.7; round 7 rules B1 and B3).

Amended in committee round 8 (Breaker S4, S5, S6, S10, S11; rulings on B1 and B3; spec O7, O8, O21).

Amended in committee round 9 (Breaker C9.1, C9.5).

Amended in committee round 12 (D6: C9.1 identity threshold for small regions).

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
  - `<scope>-<SYSTEM>:<code>[~YYYY]` for every other code system. Examples: `BR-MUN:5300108`, `BR-DIST:530010805`, `BR-SUBDIST:...` (11 digits), `BR-RGINT:`, `BR-RGI:`, `BR-MESO:`, `BR-MICRO:`, `BR-CIR:` (DATASUS `CO_REGSAUD`, 5 digits), `BR-MACSUS:` (DATASUS `CO_MACSAUD`, 4 digits), `XX-M49:419`, `XX-WESP:LDC`.
- A namespace is a literal prefix plus a fixed shape (character class and length range). Two namespaces overlap only when their prefixes are equal. Each code system is its own namespace, even inside one provider.
- Codes are the issuing authority's codes, verbatim, when a source is cited. Otherwise they are minted in a committed `ids.csv` that only grows. Only the WESP group short codes and the continents are minted; `BR-CIR` and `BR-MACSUS` use the DATASUS Base Territorial codes (C0005.2). An id is never derived from row order. Only the UF is a reliable prefix of a Brazilian code: micro, immediate and municipality codes do not embed their regional parent, so `parent_id` always comes from the source (C0005.3).
- Never delete, retire. Every build compares each code system with the previous release:
  - A removed code stays as a region with `valid_to`.
  - A code that now names another entity fails the build until it is disambiguated with `~YYYY` and the old entity is retired (N3). For an areal unit outside ISO, the entity is its member set in the source's link table, with a threshold (round 9, C9.1): it is the same entity when the Jaccard index of the previous and new member sets is at least 0.8. Members that moved are recorded as `edge_changes` on the member relation (municipality → CIR, municipality → MACSUS), and a new name also writes a `former_name`. Below 0.8 it is a new entity (`~YYYY`, the old one retired). DATASUS `23011` (Ceará regrouped from 22 regions to 5) is the reuse test; macro `3101` losing Piumhi to `3116` is the transfer test, with both ids kept (C0005.6, C9.1). Between 2023 and jun/2026, 27 of 33 changed health regions and 13 of 16 macros moved only 1 or 2 municipalities.
  - For DATASUS, retirement is inferred from the link tables (a code no municipality points to), never from `CO_STATUS`, which still says `S`/ATIVO for retired codes (C0005.7).
  - A renamed region keeps its id, and the old name becomes a `former_name` alias (N8).
  - A changed `default` parent goes into `_mundi_edge_changes` (N9).
- `region` has `valid_from` and `valid_to`. Default queries see only regions valid today. Validity is half-open: a region is valid on date R when `valid_from <= R < valid_to` (spec O7). IBGE meso and micro-regions ship retired with `valid_to = 2023-01-01`: DTB 2019-2022 still carries them and DTB 2023 is the first without them, although the replacement was published in 2017 (C0005.1).
- One canonical id per entity. An ISO 3166-2 code for an entity that also has an ISO 3166-1 code becomes an `iso3166_2_dual` alias. The link to its sovereign country goes through the `sovereignty` overlay (N1). Every route to the entity resolves to the canonical id: `US-PR`, `US/PR` and `United States/Puerto Rico` all give `PR` (B8).
- Dual identities, the closed list (verified in pycountry 26.2.16; round 7 rule B3). An ISO 3166-1 entry whose whole territory is also one ISO 3166-2 subdivision of a sovereign:
  - US: AS (US-AS), GU (US-GU), MP (US-MP), PR (US-PR), UM (US-UM), VI (US-VI);
  - CN: HK (CN-HK), MO (CN-MO), TW (CN-TW);
  - NL: AW (NL-AW), CW (NL-CW), SX (NL-SX);
  - FI: AX (FI-01);
  - FR: GF (FR-973), GP (FR-971), MQ (FR-972), RE (FR-974), YT (FR-976), BL (FR-BL), MF (FR-MF), PM (FR-PM), WF (FR-WF), PF (FR-PF), NC (FR-NC), TF (FR-TF).
  The ISO 3166-1 entity is the canonical id and, like every country, a `default` child of `XX`, with its continents in the `continent` overlay; the ISO 3166-2 code is its `iso3166_2_dual` alias; the sovereign links to it through `sovereignty`. SJ (NO-21 plus NO-22) and BQ (NL-BQ1 to NL-BQ3) are `composite`, not duals (round 8, Breaker erratum): the subdivisions keep their ISO parent (NO, NL), SJ and BQ are countries (`default` children of `XX`), and the overlay `territorial_overlap` with `kind = composite` links SJ to NO-21 and NO-22 and BQ to NL-BQ1..3. Both kinds are rows of `dual_identities.csv` (`kind = dual | composite`). CP has no ISO 3166-1 assignment, so `FR-CP` (Clipperton, type Dependency) is an ordinary French subdivision. Adding to the list is a spine change reviewed against ISO 3166-1 remarks.
- pycountry keeps no subdivision history, so `mundi-spine` holds a hand-curated `former_codes.csv`, with a cited source per row (ISO 3166 newsletters or the OBP change log). It starts with IN-OR, IN-UT, IN-CT, IN-TG, ZA-GT and ZA-NL, which Natural Earth 1:50m still uses. Data packages map old ISO codes through it (B10). Its key is `(old_code, new_id)`, so a split has several rows, and `code(old)` with several rows raises `AmbiguousRegion` listing the successors. `successor` aliases are informational in the same way: `code()` never follows them silently (spec S11, O11).
- Brazilian code lengths per level, verified against the IBGE localidades API on 2026-11-07: macro-region 1 (`BR-RGN:4` is Sul), meso 4, micro 5, intermediate 4, immediate 6, municipality 7, district 9. Subdistrict 11 (district + 2). Meso and intermediate regions share the 4-digit length (5301 in both), so each needs its own tag.
- Alias ownership (round 7 rule B1, C0005.5): an alias belongs to the provider that owns its target id.
  - The spine owns every alias whose target is a spine id: `former_code`, `former_name`, `successor`, `iso3166_2_dual`, `common_name`, `legacy_0x`. Only the spine may create `iso3166_2_dual`, `common_name` and ISO `former_code` aliases. The spine never references package ids.
  - A data package declares `alternate_code` aliases only in its own alias-only namespaces (`BR-MUN6:`), plus `legacy_0x`, `former_name` and `successor` rows pointing at its own ids. It never aliases a spine id (agreed text, round 8).
- `common_name` aliases (spec S6, O1) are seeded from pycountry `common_name` and `official_name` plus a curated `common_names.csv` with a source per row (Russia, Vietnam, Turkey, Iran, Bolivia, South Korea, DR Congo, ...). They follow the name uniqueness rule, and ambiguity raises at lookup.
- Disputed territories are never aliased (spec S4). XK and RS-KM, and EH and MA-11/MA-12, are separate regions, each under its own `default` parent, linked by `territorial_overlap` with `kind = disputed` from a curated `territorial_overlaps.csv`. Additivity over XX sums country-level entities only. A column with values on both sides of a `territorial_overlap` (disputed or composite) fails the build unless it declares `overlap_basis` (`claimant` or `listed`) in `schema.toml`, so a double count is never just a warning (round 9, C9.5). The spine follows the ISO listings and takes no political side.
- `region.type = country` comes only from ISO 3166-1 and the user-assigned list. An ISO subdivision type never maps to `country`: `(GB, Country)` gives `type = subdivision`, `subtype = constituent_country` (spec S5).
- Tombstoned system tags can never be registered, starting with `SUS`. `code("BR-SUS:3101")` raises `LegacyIdError`, a `LookupError` that says the id is a 0.x SUS id and cannot be ported (spec S10).
  - An alias string is unique across the spine and all enabled providers, and may not equal any id. A clash disables the providers involved, like a namespace overlap.
- `BR-MUN6:` (the DATASUS 6-digit municipality code) is an `alternate_code` alias owned by `dtb`, built from the official table (DATASUS `tb_municip` `CO_MUNICIP`/`CO_MUNICDV`, or truncation of known 7-digit codes), never by computing a check digit. The mod-10 rule fails for 9 of 5571 codes (2201919, 2201988, 2202251, 2611533, 3117836, 3152131, 4305871, 5203939, 5203962), which are a regression test (C0005.4).
- Non-ISO entities with user-assigned codes (`XK` Kosovo) form a closed list in the spine. Packages never mint country-level ids (N11).
- Effective dates of changes come from a curated `changes.csv` with a cited source when one is known. Otherwise the date is the release date of the pinned upstream, recorded with `date_precision = release`. The previous release is the committed tables at git tag `mundi-spine/v<version>`, pinned in the build config. The first release diffs against a seed built from pycountry 24.6.1, so its 121 renames become `former_name` aliases (spec O8, O21).
- 0.x ids resolve as `legacy_0x` aliases only where the mapping is one-to-one. The alphabetical `BR-SUS:<uf><nn>` ids are not ported.

- Member-set identity (C9.1, committee D6, round 12): a region keeps its identity when the Jaccard index of its member sets is at least 0.8 (inclusive, >= 0.8), or when its name (casefold NFC) and its parent are unchanged and the symmetric difference of its member sets has at most 2 municipalities. Otherwise it is a reuse, and the build fails until `ids.csv` has a `~YYYY` row. Regression cases: `BR-CIR:31030` (Formiga, 8 municipalities, one swap, name and parent unchanged) keeps its id; `BR-CIR:31087` at exactly 0.800 keeps its id.

## Consequences

- An id means the same entity forever, so user frames keyed by id stay valid across releases.
- Ids are longer than in 0.x (`BR-MUN:5300108` instead of `BR-5300108`), which breaks 0.x code. Aliases cover part of it.
- Every spine and package build needs the previous release's data to compare against. It is in git.
