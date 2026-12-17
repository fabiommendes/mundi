---
type: spec
status: active
tags: [phase-1, m1, spine, ids]
relatedTo: [0005-region-id-grammar-and-stability-code-system-tags-append-only-ids-retire-never-delete, 0006-mundi-spine-is-its-own-distribution-with-its-own-version, 0011-hierarchies-admin-levels-and-build-time-fill-policies, phase-1-structure-of-the-mundi-monorepo]
created: 2026-11-07
creator: claude
---

# Region id grammar and spine data model

Revised in committee round 8 (Breaker S1-S12; rulings on B1-B3; open points closed).

Revised in committee round 9 (Breaker C9.1-C9.6; O6 closed).

This contract fixes the grammar of region ids, the namespaces and code-system registry, the tables of the `mundi-spine` distribution (provider id `mundi`), the checks the spine build runs against the previous release, and the rules of `mundi.code()` that depend on the spine. Writers: the spine build in `mundi-build` and the maintainers who edit the curated spine tables. Readers: the core resolver (`mundi.code()`, `regions()`), every data package build (namespace, orphan, alias and reachability checks), and `mundi.verify()`.

Final text of the decisions: ADR 0005 (ids), 0006 (spine distribution), 0011 (hierarchies and admin levels), with 0004 (committed CSV), 0007 (package contract, dtypes, `_prov`), 0008 (provider table) and 0010 (`code()`). Breaker findings covered: F1, F10, F16, N1, N2, N3, N8, N9, B7, B8, B9, B10, and the round 7 review S1-S12 with the rulings on B1-B3. ISO facts below were checked against pycountry 26.2.16 (and 24.6.1 for the baseline); IBGE facts against `servicodados.ibge.gov.br/api/v1/localidades` on 2026-11-07; DATASUS facts come from Breaker's round 5 runs and were not re-run for this revision. Anything not checked is marked "unverified".

## Example

An excerpt of the committed spine tables (CSV codec of ADR 0004, NA token `\N`).

`region.csv`:

```
id,name,type,subtype,subdivision_type,country_id,admin_level,short_code,long_code,numeric_code,valid_from,valid_to,_prov
FR,France,country,\N,\N,FR,0,FR,FRA,250,\N,\N,1
FR-67,Bas-Rhin,subdivision,metropolitan_department,Metropolitan department,FR,2,67,\N,\N,\N,\N,1
FR-6AE,Alsace,subdivision,european_collectivity,European collectivity,FR,\N,6AE,\N,\N,\N,\N,1
FR-75C,Paris,subdivision,metropolitan_collectivity_with_special_status,Metropolitan collectivity with special status,FR,2,75C,\N,\N,\N,\N,1
FR-GES,Grand-Est,subdivision,metropolitan_region,Metropolitan region,FR,1,GES,\N,\N,\N,\N,1
PR,Puerto Rico,country,\N,\N,PR,0,PR,PRI,630,\N,\N,1
RS-KM,Kosovo-Metohija,subdivision,autonomous_province,Autonomous province,RS,1,KM,\N,\N,\N,\N,1
US,United States,country,\N,\N,US,0,US,USA,840,\N,\N,1
XEU,Europe,continent,\N,\N,\N,\N,\N,\N,\N,\N,\N,2
XK,Kosovo,country,\N,\N,XK,0,XK,\N,\N,\N,\N,2
XX,World,world,\N,\N,\N,\N,\N,\N,\N,\N,\N,2
```

`relation.csv` (SQLite `region_m2m`):

```
child,parent,relation,_prov
FR,XEU,continent,2
FR,XX,default,1
FR-67,FR-6AE,subdivision_overlay,1
FR-67,FR-GES,default,1
FR-6AE,FR-GES,subdivision_overlay,1
FR-75C,FR-IDF,default,1
FR-GES,FR,default,1
PR,US,sovereignty,1
PR,XX,default,1
RS-KM,RS,default,1
XK,RS-KM,territorial_overlap,2
XK,XEU,continent,2
XK,XX,default,2
```

`aliases.csv`:

```
alias,kind,id,valid_to,source,_prov
IN-OR,former_code,IN-OD,\N,<cited source filled in M1>,3
Russia,common_name,RU,\N,<cited source filled in M1>,3
US-PR,iso3166_2_dual,PR,\N,\N,1
Vietnam,common_name,VN,\N,pycountry 26.2.16 common_name,1
```

`ids.csv`:

```
id,system,key,name,reason,effective,minted_in
XAF,continent,\N,Africa,minted,\N,2026.11.0
XK,user_assigned,XK,Kosovo,user_assigned,\N,2026.11.0
XX,world,\N,World,minted,\N,2026.11.0
```

`territorial_overlaps.csv`:

```
child,other,kind,source,note
EH,MA-11,disputed,<cited source filled in M1>,MA-11 is EH-partial in ISO 3166-2
EH,MA-12,disputed,<cited source filled in M1>,\N
SJ,NO-21,composite,<cited source filled in M1>,\N
XK,RS-KM,disputed,<cited source filled in M1>,\N
```

## Rules

### Region ids

1. REQ-1. Every region id matches the production `region_id` of grammar G1 (below). The core checks it with one compiled regular expression derived from G1. A string that does not match is never an id: `code()` treats it as a code, alias, name or path, and a build that emits it as an id fails. Ids are upper case; `code()` upper-cases codes before matching (REQ-59), so `br` is not an id but `code("br")` returns `BR`. (ADR 0005)
2. REQ-2. The bare form `CC-<suffix>` (production `iso3166_2`) is reserved for ISO 3166-2 codes. A spine region in that form is an ISO 3166-2 code present in the pinned ISO source, or one that was present in an earlier spine release (retired, REQ-19). An entity has one canonical id at a time: when ISO recodes an entity, the old id is retired and a `successor` alias links it to the new id (REQ-45). No namespace, package id, or alias of kind `legacy_0x` or `alternate_code` uses that form. Aliases in that form are of kind `iso3166_2_dual`, `former_code` or `successor`. (ADR 0005, rev3 S3, S12)
3. REQ-3. An id in the `iso3166_1` form is a current ISO 3166-1 alpha-2 entry of the pinned source, or a member of the closed list of user-assigned codes (REQ-34). `XX` is the world and never a country. (ADR 0005, N11)
4. REQ-4. A withdrawn country has its ISO 3166-3 four-letter code as id (`CSHH`, `CSXX`) and is retired (REQ-19). A withdrawn ISO 3166-1 alpha-2 code that ISO reassigned (`CS`) is not an id. (ADR 0005, F16)
5. REQ-5. Continent ids keep the 0.x form `X` plus two letters and are minted in the spine `ids.csv`: `XAF` Africa, `XAN` Antarctica, `XAS` Asia, `XEU` Europe, `XNA` North America, `XOC` Oceania, `XSA` South America. The typed head `CONTINENT:` (REQ-58) does not change these ids. (ADR 0005; list from `mundi-data/data/XX/region/continents.csv`)
6. REQ-6. Every other code system uses the form `<scope>-<SYSTEM>:<code>[~YYYY]`. `<code>` is the issuing authority's code, verbatim, when the system's registry row cites a source; otherwise it is a row of the owning provider's `ids.csv` (REQ-35). No id is derived from row order, position or alphabetical rank. (ADR 0005, F10)

### Namespaces and code-system registry

7. REQ-7. A namespace is a literal prefix `<scope>-<SYSTEM>:` plus a fixed shape: one character class from the closed set `digits`, `upper`, `upper_digits`, and a length range `min_len..max_len` (grammar G2). The code part of every id in the namespace matches the shape, optionally followed by `~` and four digits. A free regular expression is not a shape. (ADR 0005, rev3 S3, N3)
8. REQ-8. Two namespaces overlap exactly when their prefixes are equal. Each code system is its own namespace, also inside one provider. A registry with two rows of the same prefix fails the spine build; two installed providers that declare the same prefix are disabled at import (ADR 0007). (ADR 0005, rev3 S3)
9. REQ-9. The table `code_systems` (SQLite `_mundi_namespaces`) holds one row per code system with its owner provider. The spine's table lists only spine systems: the namespace `XX-M49` and the head-only system `CONTINENT` (REQ-58). Each data package registers its own systems in its own `_mundi_namespaces`; the core learns the systems of providers that are not installed from its static first-party table (REQ-44). (ADR 0005, ADR 0007, ADR 0008)
10. REQ-10. A namespace may be alias-only (`alias_only = true`): its strings resolve through `aliases` and never appear as region ids. The 6-digit DATASUS municipality code is such a namespace (`BR-MUN6:`), owned by `dtb`. Its aliases have kind `alternate_code` and are built from the DATASUS municipality table, never by computing a check digit. (rev2 R1, F1, ADR 0005 C0005.4)
11. REQ-11. The suffix `~YYYY` appears only in an id that has a row of reason `disambiguation` in the owning `ids.csv` (REQ-20), and `YYYY` equals the year of that row's `effective` date. (ADR 0005, N3)
43. REQ-43. The curated `reserved_tags.csv` lists system tags that no provider may ever register. The first release holds `SUS`, the tag of the 0.x alphabetical `BR-SUS:<uf><nn>` ids. A spine `code_systems` row whose system is reserved fails the spine build; a package that declares one fails its build and is disabled at import. An id-shaped query or a typed segment with a reserved tag raises `LegacyIdError` (REQ-60): `code("BR-SUS:3101")` says it is a 0.x SUS id that is not portable. Tags are only added. (ADR 0005 F10, S10)
44. REQ-44. The core's static first-party table (ADR 0008) maps each first-party provider id to its distribution and to the code systems it registers. REQ-36 step 3 and REQ-39 read it to name the distribution to install when a system's provider is not installed. The rows of that table for this spec are the owners in the registered shapes table (G2). (O13)

### Canonical ids and aliases

12. REQ-12. Each entity has exactly one canonical id at a time (REQ-2). When an entity has both an ISO 3166-1 code and an ISO 3166-2 code, the ISO 3166-1 code is canonical, the ISO 3166-2 code is an alias of kind `iso3166_2_dual`, and no region row carries the ISO 3166-2 code. The pairs are the rows of kind `dual` in the curated `dual_identities.csv`, which holds exactly the 25 pairs of ADR 0005:
    - US: `AS`/`US-AS`, `GU`/`US-GU`, `MP`/`US-MP`, `PR`/`US-PR`, `UM`/`US-UM`, `VI`/`US-VI`;
    - CN: `HK`/`CN-HK`, `MO`/`CN-MO`, `TW`/`CN-TW`;
    - NL: `AW`/`NL-AW`, `CW`/`NL-CW`, `SX`/`NL-SX`;
    - FI: `AX`/`FI-01`;
    - FR: `GF`/`FR-973`, `GP`/`FR-971`, `MQ`/`FR-972`, `RE`/`FR-974`, `YT`/`FR-976`, `BL`/`FR-BL`, `MF`/`FR-MF`, `PM`/`FR-PM`, `WF`/`FR-WF`, `PF`/`FR-PF`, `NC`/`FR-NC`, `TF`/`FR-TF`.

    All 25 ISO 3166-2 codes are present in pycountry 26.2.16, with no ISO parent (verified). Adding a pair is a spine change reviewed against the ISO 3166-1 remarks. Partial overlaps are not duals (REQ-48). (ADR 0005, N1, B8, B3)
13. REQ-13. Alias kinds form the closed set below. A build that writes another kind fails.

    | kind | owner | `alias` holds | `id` holds | resolution by `code()` |
    | --- | --- | --- | --- | --- |
    | `successor` | owner of `id` | a retired region id | a region that took over its territory | never followed (REQ-45) |
    | `former_code` | spine | an ISO 3166-2 code that was never a spine id (from `former_codes.csv`) | a current region | resolves to `id`; several rows raise `AmbiguousRegion` (REQ-45) |
    | `former_name` | owner of `id` | a name the region had in an earlier release | the region | matched as a name, step 2 of REQ-40 |
    | `common_name` | spine | a common or official name of a country (REQ-47) | the country | matched as a name, step 2 of REQ-40 |
    | `iso3166_2_dual` | spine | the ISO 3166-2 code of a dual entity | the ISO 3166-1 canonical id | resolves to `id` |
    | `legacy_0x` | owner of `id` | a 0.x id | the 1.0 id | resolves to `id` |
    | `alternate_code` | data package | a string of the package's own alias-only namespace | an id of the package's own namespaces | resolves to `id` |

    (ADR 0006, ADR 0005 B1, rev3 O4, N8, S6)
14. REQ-14. Code aliases (kinds `former_code`, `iso3166_2_dual`, `legacy_0x`, `alternate_code`): a string appears under one kind and one owner across the spine and all enabled providers, and never equals a region id. Only `former_code` repeats a string, once per target of a split (REQ-45). A `successor` alias equals a retired region id by definition. Name aliases (`former_name`, `common_name`) may repeat across regions; ambiguity is resolved at lookup (REQ-40, REQ-57). A clash between providers disables the data packages involved, as a namespace overlap does (REQ-8); the spine is never disabled. (ADR 0005 B1)
15. REQ-15. `aliases` only grows. A row of the previous release that is missing or changed fails the build, except that `valid_to` may go from NA to a date. (ADR 0006)
16. REQ-16. `former_codes.csv` is curated by hand. Every row has a non-empty `source` citing an ISO 3166 newsletter or an OBP change-log entry. The first release holds at least `IN-OR`→`IN-OD`, `IN-UT`→`IN-UK`, `IN-CT`→`IN-CG`, `IN-TG`→`IN-TS`, `ZA-GT`→`ZA-GP`, `ZA-NL`→`ZA-KZN` (old codes absent and new codes present in pycountry 26.2.16, verified; citations unverified, to be filled in M1). `old_code` is never a region id; `new_id` is a region id. The key is `(old_code, new_id)`, so a split has one row per successor (REQ-45). The build turns each row into one `former_code` alias. Data packages map former codes through this table and ship no `former_code` aliases of their own. (ADR 0005, B10, S11)
17. REQ-17. A `legacy_0x` alias exists only where the 0.x id maps one-to-one to a 1.0 id. The alphabetical `BR-SUS:<uf><nn>` ids get no alias, and their tag is reserved (REQ-43). A 0.x id in the bare `CC-<suffix>` form that is not an ISO 3166-2 code (such as 0.x `BR-1`) gets no alias (REQ-2). (ADR 0005, F10)
45. REQ-45. When `former_codes` has several rows for one `old_code` (a split), `code(old_code)` raises `AmbiguousRegion` whose `candidates` are the `new_id` values. `successor` aliases are informational: `code()` never follows them, `code(<retired id>)` returns the retired id (REQ-36 step 1), and the import warning and `Region` list the successors (ADR 0006). (S11, O11 option a)
46. REQ-46. An alias belongs to the owner of its target id.
    - The spine owns the identity aliases of spine ids: `former_code`, `former_name`, `successor`, `iso3166_2_dual`, `common_name` and `legacy_0x`. The spine never references a package id, so its orphan check needs no deferral.
    - A data package declares by hand only `alternate_code` aliases in its own alias-only namespaces (`BR-MUN6:`) and `legacy_0x` aliases whose target is one of its own ids (`BR-5300108` → `BR-MUN:5300108`). Its build also writes the `former_name` and `successor` aliases that the diff of REQ-20 and REQ-49 produces for its own ids.
    - The package build checks that every alias target is one of its own ids; an alias whose target is a spine id fails it.

    (ADR 0005 B1, C0005.5)
47. REQ-47. The spine holds aliases of kind `common_name` for countries, from two sources:
    - pycountry's `common_name` and `official_name` of the pinned release, skipped when equal to the region's name;
    - the curated `common_names.csv`, with a non-empty `source` per row. It holds at least Russia (RU), Vietnam (VN), Turkey (TR), Syria (SY), Tanzania (TZ), Venezuela (VE), Iran (IR), Bolivia (BO), South Korea (KR), North Korea (KP), Laos (LA), Moldova (MD), Czech Republic (CZ), DR Congo and Democratic Republic of the Congo (CD), Micronesia (FM), Palestine (PS), Taiwan (TW).

    In pycountry 26.2.16, Russia, Turkey, DR Congo, Democratic Republic of the Congo, Micronesia and Palestine are neither `common_name` nor `official_name`; the other curated names are (verified). A name given by both sources yields one alias row, whose `source` is the curated one. Common names follow the name rules: a string may be the common name of several regions, and ambiguity raises at lookup (REQ-40). (S6, O1)
48. REQ-48. SJ and BQ are composite, not dual. `NO-21` and `NO-22` keep their ISO parent `NO`, `NL-BQ1`, `NL-BQ2` and `NL-BQ3` keep `NL`, and `SJ` and `BQ` are countries with `default` parent `XX`. `dual_identities.csv` holds one row of kind `composite` per subdivision (five rows), and `territorial_overlaps.csv` holds the matching `territorial_overlap` rows of kind `composite` (`SJ` to `NO-21` and `NO-22`; `BQ` to `NL-BQ1..3`). A composite row yields no alias and no `sovereignty` edge. The build fails when the two files disagree. (ADR 0005 B3, Breaker erratum)

### Validity

18. REQ-18. `region` has nullable `valid_from` and `valid_to` dates. NA `valid_from` means valid since before the data; NA `valid_to` means still valid. A region is valid at date R when `valid_from <= R < valid_to`, an NA bound being open: `valid_to` is exclusive. When both are set, `valid_from < valid_to`. IBGE meso and micro-regions have `valid_to = 2023-01-01` (DTB 2022 is the last release that carries them). (ADR 0005 C0005.1, F16, N7, O7)
19. REQ-19. Never delete. Every region id present in the previous spine release is present in the new one. Name resolution, untyped path resolution and default `regions()` see only regions valid at today's date (REQ-18); an explicit id (REQ-36 step 1) reaches a retired region. (ADR 0005, rev2 R4, N9)

### Build diff against the previous release

20. REQ-20. Each build compares the regions it extracts from upstream with the committed tables of the previous release, per id, and acts as follows. The spine build does it for spine systems; every package build does it for its own namespaces, with its own `ids.csv` and `changes.csv` (REQ-49).

    | case | condition | action |
    | --- | --- | --- |
    | removed | id in previous release, absent upstream | keep the row; set `valid_to` (REQ-50) |
    | added | id absent from previous release | new row; `valid_from` per REQ-50 |
    | renamed | same id, same entity, name differs | new name in `region.name`; old name becomes a `former_name` alias (REQ-21) |
    | reparented | same id, same entity, `default` parent differs | update the edge; write an `edge_changes` row (REQ-22) |
    | reused | same id, different entity | build fails, naming the id and both entities, until resolved (below) |
    | revived | id retired in previous release, present upstream again | build fails (O22) |

    Same entity or different entity:
    - ISO codes: different when the name and the ISO parent both differ, or when a `changes.csv` row of change `territory_change` declares it (REQ-50).
    - Non-ISO areal units whose source lists their members in a link table (DATASUS CIR and MACSUS): the entity is its member set (REQ-49), whatever the name and parent.
    - Other non-ISO units (municipalities, districts): as for ISO codes, with the owning package's `changes.csv`.

    Renamed and reparented may both apply to one region (only when the member set decides identity); the other cases exclude each other.

    A reuse is resolved by adding an `ids.csv` row of reason `disambiguation` with `key` = the authority code and an `effective` date. The new entity gets the id `<prefix><code>~<year of effective>` with `valid_from = effective`; the old entity keeps the verbatim id with `valid_to = effective`. Reuse of a bare ISO 3166-2 code has no resolution under G1, so the build fails (O9). (ADR 0005, N3, N8, N9, S3)
21. REQ-21. A rename writes one `former_name` alias row (`alias` = old name, `id` = the region, `valid_to` = the date of the change per REQ-50). Names are append-only like ids. (N8)
22. REQ-22. A changed parent in `default`, or in any partition the diff covers (the member relations of REQ-49 included), writes one `edge_changes` row `(child, relation, old_parent, new_parent, effective, date_precision, spine_version)` with `relation` = that relation and `effective` and `date_precision` per REQ-50. A region that gains its first `default` parent or loses its last one also writes a row, with NA on the missing side. The primary key is `(child, relation, effective)`. (ADR 0005, ADR 0006, N9, S8)
23. REQ-23. `ids.csv` only grows. A row of the previous release that is removed or changed in any column fails the build. (ADR 0005, F10)
24. REQ-24. The previous release is read from committed CSV at a pinned version, never from an installed database (ADR 0007, hermetic builds). How the build locates it, and what the first release diffs against: REQ-51.
49. REQ-49. For a non-ISO areal unit whose source lists its members in a link table, the entity is its member set in that table (ADR 0005 C0005.6). The build compares member sets with the previous release:
    - same entity when the Jaccard index of the previous and new member sets is at least 0.8, inclusive (`|prev ∩ new| / |prev ∪ new| >= 0.8`), or when its name (casefold NFC) and its parent are unchanged and the symmetric difference of the member sets has at most 2 municipalities (round 12, D6). The id stays; members that moved write `edge_changes` rows on the member relation (`municipality → CIR`, `municipality → MACSUS`) per REQ-22; a new name also writes a `former_name` alias (C9.1);
    - otherwise it is a reuse (REQ-20): the build fails until the new entity takes `~YYYY` and the old one is retired.

    DATASUS `BR-CIR:23011` ("11ª Região Sobral" in the 2015 and 2023 bases, "5ª RS Sobral - CE" in jun26, members changed when Ceará went from 22 health regions to 5) is a reuse. The 2024 reorganization of the MG Sul macro-region is a reuse: `BR-MACSUS:3101` keeps 50 of 154 municipalities (Jaccard 0.32) and becomes `BR-MACSUS:3101~2024`, with `3115` and `3116` new (round 11, D5). `BR-MUN:3163904` (São Pedro da União) moving from `BR-CIR:31002` to `BR-CIR:31092` between the DATASUS releases 2025-10 and 2026-02 (Jaccard 0.875 and 0.900) is a transfer: both ids stay and the municipality gets one `edge_changes` row. `BR-CIR:31030` (Formiga, 8 municipalities) swapping one municipality keeps its id by the small-region clause; `BR-CIR:31087` at exactly 0.800 keeps its id. Between 2023 and jun/2026, 27 of 33 changed health regions and 13 of 16 macros moved only 1 or 2 municipalities (Breaker C9.1, ran); the threshold keeps them as the same entities. DATASUS retirement is inferred from the link tables (a code no municipality points to), never from `CO_STATUS` (C0005.7). REQ-20, REQ-21 and REQ-23 apply to every package build for its own namespaces. (S3, O23)
50. REQ-50. The dates the diff writes (`valid_to` of a removed region, `valid_from` of an added one, `valid_to` of a `former_name` alias, `effective` of an edge change) come from the curated `changes.csv` when it has a row for that id and change, with a cited source; their precision is then `day`. Otherwise the date is the release date of the pinned upstream, with precision `release`. The build never fails for a missing date. `changes.csv` also declares territory changes of ISO codes (change `territory_change`, REQ-20). A row that matches no change detected by this build or recorded by an earlier release fails the build. (O8, O23)
51. REQ-51. The build config pins `previous_release`, and the build reads the committed tables at git tag `mundi-spine/v<version>`. The first release diffs against a seed built from pycountry 24.6.1, pinned in the build config, so the 121 subdivision names that changed between pycountry 24.6.1 and 26.2.16 become `former_name` aliases (verified: 121 subdivision renames, no country renames, no subdivision codes added or removed). (O21)

### Hierarchy, relations and admin levels

25. REQ-25. `admin_level` is 0 for a region of type country. For an ISO 3166-2 region it is the value of the `admin_levels` row keyed by `(country_id, subdivision_type)`, replaced by the `admin_level_overrides` row of its id when there is one (REQ-52). An ISO 3166-2 region whose pair has no `admin_levels` row fails the build. `admin_level` is NA for every other spine region (world, continents, M49 areas, and subdivisions mapped to NA). The column `level` does not exist. Package regions get `admin_level` from their code system (REQ-56). (ADR 0011, N2, F11, S2)
26. REQ-26. For each country C and level k in {1, 2}, the set L(C, k) of current regions with `country_id = C` and `admin_level = k` partitions C, unless `partial_levels` has a row `(C, k)`. L(C, k) partitions C when:
    - (a) no member is a `default` ancestor of another member;
    - (b) every current region R with `country_id = C`, `admin_level >= k` and no `default` child has exactly one member of L(C, k) among R and its `default` ancestors;
    - (c) every member M of L(C, k-1) (C itself for k = 1) that has at least one `default` child with `admin_level >= k` has at least one member of L(C, k) among its `default` descendants.

    Leaves are exempt from (c), so JP (prefectures only), AQ (no subdivisions) and `FR-CP` pass with no `partial_levels` row. The exemption does not make L(C, k) cover C. For every country C and k in {1, 2}, the build writes the derived table `level_coverage(country, admin_level, leaf_id)` listing every current region of C with `admin_level` < k (C itself included) that has no descendant in L(C, k), so that L(C, k) plus those leaves partitions C: `BE-BRU` for (BE, 2), `IT-23` for (IT, 2), `CZ-10`, `ES-CE`, `ES-ML`, `PH-00`, the 47 prefectures for (JP, 2), and (AQ, 1, AQ) and (AQ, 2, AQ) for a country without subdivisions (round 11, D4). `regions(admin_level=k, country=C, cover=True)` returns L(C, k) plus those leaves, a real partition; additivity checks and `sum_children` over a level use the covered set (C9.2). There is no `partition_exempt` marker. The spine build checks spine regions; levels a package adds (BR municipalities at level 2) are checked by that package's build (REQ-56). A failure fails the build and lists the uncovered or double-covered regions. (ADR 0011, N2, S1, O4)
27. REQ-27. `type` and `subtype` are `category` columns whose levels are declared in `region.schema.toml`, from the vocabulary of REQ-53. A value outside the levels fails the build. (ADR 0011, F11)
28. REQ-28. Every relation that appears in `relation` has exactly one row in `relations` declaring it `partition` or `overlay`. The spine declares at least `default` (partition), `continent` (overlay), `sovereignty` (overlay), `territorial_overlap` (overlay, REQ-54), `subdivision_overlay` (overlay for NA-level ISO subdivisions; name kept, O5) and `m49` (partition, REQ-61). (ADR 0011, F12)
29. REQ-29. `default` holds exactly the administrative partition:
    - `XX` is its only root;
    - every current or withdrawn country, including `XK`, `EH`, `SJ`, `BQ` and the canonical ids of dual entities, has `default` parent `XX`;
    - an ISO 3166-2 region with non-NA `admin_level` has as `default` parent its nearest ISO ancestor with non-NA `admin_level`, or its country (`FR-75C` → `FR-IDF`, `FR-2A` → `FR-20R`, `FR-CP` → `FR`, `RS-KM` → `RS`, `NO-21` → `NO`);
    - continents, M49 areas and NA-level ISO subdivisions have no `default` edge. An ISO parent link that skips an NA-level region is also written to `subdivision_overlay` (child to the NA-level region, and the NA-level region to its own nearest non-NA ancestor).

    (ADR 0011, N1, N2, S4)
30. REQ-30. In a `partition` relation each child has at most one parent. In `default` every region except `XX`, continents, M49 areas and NA-level ISO subdivisions has exactly one parent. No relation has a cycle. Every endpoint is a region id. (ADR 0007, ADR 0011)
31. REQ-31. `continent` is complete: every current country, `XK` and `EH` included, has one row per continent it belongs to, the primary one included. Russia has rows to `XEU` and `XAS`. A current country without a `continent` row fails the build. (ADR 0011, F12, F3)
32. REQ-32. `sovereignty` has exactly one row per `iso3166_2_dual` alias: child = the canonical id, parent = the country whose code prefixes the alias (`PR`→`US` for `US-PR`), and no other rows. Composites (REQ-48) have none. (ADR 0011, N1)
33. REQ-33. The relation kind in `relations` is what the core and `mundi-build` read to refuse aggregating an additive column over an overlay, to refuse `sum_children` over an overlay, and to compute additivity over `XX` (REQ-54). The core also refuses to sum a set in which a member is an ancestor of another through a partition relation. (ADR 0010, ADR 0011)
52. REQ-52. The curated `admin_level_overrides(id, admin_level, expected_type, expected_parent, reason)` is applied after `admin_levels`; its `admin_level` may be NA. An `id` that is not an ISO 3166-2 region of the spine fails the build, and so does a row whose `expected_type` (ISO subdivision type) or `expected_parent` (ISO parent) differs from upstream, which forces a review on a spine refresh (C9.4). The first release holds:
    - `FR-75C` Paris and `FR-69M` Métropole de Lyon → 2 (type Metropolitan collectivity with special status, parents `FR-IDF` and `FR-ARA`; the type row gives 1, which `FR-20R` Corse keeps);
    - the eight subdivisions of `AZ-NX` Naxçıvan, `AZ-BAB`, `AZ-CUL`, `AZ-KAN`, `AZ-NV`, `AZ-ORD`, `AZ-SAD`, `AZ-SAH`, `AZ-SAR` → 2 (types Rayon and Municipality, which are 1 elsewhere in AZ);
    - `IQ-AR`, `IQ-DA`, `IQ-SU` under `IQ-KR` → 2 (type Governorate, 1 elsewhere in IQ);
    - `RS-01` to `RS-07` under `RS-VO` and `RS-25` to `RS-29` under `RS-KM` → 2 (type District, 1 elsewhere in RS).

    Parents, types and depths verified in pycountry 26.2.16, and with these rows the REQ-26 check passes for FR, AZ, IQ and RS at both levels (checked with a script over pycountry). (S2)
53. REQ-53. `type` and `subtype` form a closed vocabulary.
    - `type` in the spine is one of `world`, `continent`, `m49_area`, `country`, `withdrawn_country`, `subdivision`. Data packages use `municipality`, `district`, `subdistrict`, `macro_region`, `meso_region`, `micro_region`, `intermediate_region`, `immediate_region`, `health_region`, `health_macro_region`, `country_group` (WESP). `constituent_country` is a subtype, never a type.
    - `type = country` comes only from ISO 3166-1 and the user-assigned list (REQ-34). Every ISO 3166-2 region has `type = subdivision`, whatever its ISO type: `GB-ENG`, `GB-SCT` and `GB-WLS` (ISO type Country, verified) have subtype `constituent_country` and `admin_level` 1. `NL-SX` also has ISO type Country, but it is a dual alias, not a region.
    - The subtype of an ISO subdivision comes from the committed vocabulary file `iso_subdivision_types.csv`, which maps each ISO type to a snake_case subtype (`Metropolitan department` → `metropolitan_department`, `Dependency` → `dependency`, `Country` → `constituent_country`). An ISO type missing from the file fails the build; pycountry 26.2.16 has 109 distinct types (verified). Other spine regions have NA `subtype`.

    (ADR 0011, S5, O15)
54. REQ-54. Disputed and composite territory is recorded with the overlay `territorial_overlap(child, other)`, never with an alias. Its kind, `disputed` or `composite`, is in the curated `territorial_overlaps.csv` (SQLite `_mundi_territorial_overlaps`). `child` is the ISO 3166-1 or user-assigned side and `other` the ISO 3166-2 side.
    - The first release holds the disputed rows `XK` with `RS-KM`, `EH` with `MA-11`, `EH` with `MA-12` (`EH`, `RS-KM`, `MA-11` and `MA-12` present in pycountry 26.2.16, verified; `XK` is user-assigned) and the composite rows of REQ-48.
    - Every side keeps its own `default` parent: `XK` and `EH` under `XX`, with `continent` rows; `RS-KM` under `RS`; `MA-11` and `MA-12` under `MA`.
    - Additivity over `XX` sums the regions of `admin_level` 0 only.
    - When both sides of a `territorial_overlap` (disputed or composite) carry values in a column (both sides have a non-NA value in the same column for the same value of the remaining primary-key columns, for example `year`, whatever their `_source` or `_ref`; every non-key Int64 or Float64 column is checked, whatever its `fill_policy`; round 11 D4), the build fails unless the column declares `overlap_basis` in `schema.toml` (copied to `_mundi_columns`): `claimant` (the country holding the ISO 3166-2 side, `RS` or `MA` or `NO`, includes the territory) or `listed` (the ISO 3166-1 or user-assigned side, `XK`, `EH`, `SJ`, carries it). The additivity check over `XX` then counts the territory once (C9.5).

    (S4)
55. REQ-55. Every package region is a child, in some partition relation, of a spine region or of a region reachable from the spine that way; the package build checks this. Regions of type `country_group` (WESP groups, `XX-WESP:`) are exempt: a group is a set of countries, not an area, so it has no partition parent; its members are linked to it through an overlay relation of the owning package (`wesp_member`, country to group), every member must be a current or retired spine region, and a group with no member fails the build (round 13). `susterr` declares partitions with edges `BR-CIR → UF` and `BR-MACSUS → UF`, next to `BR-MUN → BR-CIR` and `BR-MUN → BR-MACSUS` (ADR 0011); the relation names belong to the package spec. A typed segment resolves through any partition in which its system appears as a child (REQ-39), so `Brazil/CE/CIR:<name>` resolves. (S7)
56. REQ-56. The owning provider declares `admin_level` per code system in its `_mundi_namespaces` (column `admin_level`, NA for non-administrative systems). `dtb` declares `BR-MUN` = 2. Every region of the system gets that `admin_level`, and the package build runs the REQ-26 check for the levels it adds against the spine's levels. (ADR 0011 C0011.1, O14)

61. REQ-61. `m49` is a partition and the M49 tree: each country (current, `XK` included when M49 lists it) has as `m49` parent its most specific M49 area (intermediate region, else sub-region, else region); intermediate regions sit under sub-regions, sub-regions under regions, and regions under `XX`. M49 code `001` (World) is not minted: `code("001") == "XX"` through a spine `alternate_code` alias. A country that M49 places directly under World (`AQ`) has `m49` parent `XX`. Every M49 area has at least one `m49` child; the build fails otherwise. Cyprus is only under Western Asia (`XX-M49:145`). A current country that M49 does not list (`TW`, and `XK` while M49 does not list it) has no `m49` parent; the build does not invent one (round 12). (C9.3, closes O6)
62. REQ-62. Countries are `default` children of `XX`; continents are reached through the `continent` overlay. A `regions()` filter `parent_id=<continent id>` (or `<M49 area id>`) raises `ValueError` with the hint "continents are the `continent` overlay; use `continent=`" (respectively `m49=`), instead of returning an empty set. `region("BR").parent == region("XX")`. Fills over `default` (`sum_children`) skip `withdrawn_country` regions unless the column declares `territory_basis = as_reported`, so `CSHH` is never summed with `CZ` and `SK` into `XX`. The README lists the parent change among the 0.x breaking changes. (C9.6)
63. REQ-63. Across the installed data packages, at most one code system has a given (scope, admin_level) with admin_level 1 or 2. When two or more enabled packages declare such a system, the import check disables every package involved and `providers()` names the other packages in the reason, as for a namespace overlap (REQ-8); the spine is never disabled. `mundi.verify()` runs the REQ-26 check over the union of the regions of all enabled providers. (ADR 0011, round 11 D3)
64. REQ-64. A current region (`valid_to` null) whose parent in a partition relation is a retired region fails the build; the release that retires a parent gives its current children a current parent in the same release (REQ-20). (round 11 D4)

### User-assigned codes

34. REQ-34. Non-ISO entities with user-assigned codes form a closed list in the spine, held as `ids.csv` rows of reason `user_assigned`. The first release holds `XK` (Kosovo; absent from pycountry 26.2.16, verified). The list changes only by spine release. A data package build fails if it emits a region of type country, or any id in the `iso3166_1`, `iso3166_2` or `iso3166_3` form that the spine does not hold. (ADR 0005, N11)

### Minting: ids.csv

35. REQ-35. Each provider that mints ids keeps a committed `ids.csv` (format in Tables). A minted id is assigned once, by appending a row, and the id is never derived from the position of the row. In the spine it holds `XX`, the continents, the user-assigned list, and every `~YYYY` disambiguation of a spine namespace. `(system, key)` is unique among rows of reason `minted`. (ADR 0005, F10, N4)

### `code()` resolution

36. REQ-36. A query without `/` is resolved in this order. The first step that matches returns or raises. Steps 1 to 5 compare the query upper-cased (REQ-59).
    0. a query whose text before the first `:` is a system tag is a typed head (REQ-58);
    1. a region id, exact (retired ids included);
    2. an alias of kind `former_code`, `iso3166_2_dual`, `legacy_0x` or `alternate_code` (REQ-45 when there are several targets);
    3. any other string in the `system_id` form of G1: `LegacyIdError` when its tag is reserved (REQ-43); `ProviderNotInstalled` when its system belongs to a first-party provider that is not installed (REQ-44); otherwise `UnknownRegion`, whose message says whether the system is registered;
    4. an ISO 3166-1 alpha-3 code (`long_code`);
    5. a numeric code given as a string of 1 to 3 digits, zero-padded to 3, or as an `int`: the ISO 3166-1 numeric code of a country first (`010` is `AQ`), otherwise an M49 area code;
    6. a name, per REQ-37, REQ-40 and REQ-57.

    No match raises `UnknownRegion`. (ADR 0010, C0010.4)
37. REQ-37. A single untyped name resolves only among the world, the continents and the countries (canonical ids, user-assigned included), and the `former_name` and `common_name` aliases of those. It never resolves to an M49 area (REQ-57) or to a subdivision, so a spine refresh that adds a subdivision named like a country does not change the answer. (ADR 0010, B7, B2)
38. REQ-38. A query with `/` is a path (grammar G3). The head resolves as REQ-36 restricted to the world, continents, M49 areas (by code or typed head only) and countries. An untyped segment S after segment P resolves among the current regions that (a) have an ISO 3166-2 code, as id or as `iso3166_2_dual` alias, and (b) are descendants of P through `default`, `subdivision_overlay` or `sovereignty` edges, at any depth. S is first matched, upper-cased, against the ISO 3166-2 suffix (the part after `CC-`); if no suffix matches, S is matched as a name (REQ-40). When nothing matches:
    - if a region valid today and named S exists among the descendants of P, in a code system of an installed provider, `code()` raises `UntypedSegmentError`; its `systems` attribute and its message list those systems, sorted. Retired regions do not count, so a system whose only match is retired (`MICRO` for Brasília) is not listed;
    - otherwise it raises `UnknownRegion`.

    (ADR 0010 C0010.1, B8, B9, S12, O16)
39. REQ-39. A typed segment `SYSTEM:name` after segment P resolves among the current regions of namespace `<scope>-SYSTEM:` (scope = the country of the path, else `XX`) that are descendants of P through `default` edges and edges of the partitions in which regions of that namespace appear as children (REQ-55). Typed segments may appear at any depth, middle segments included. A reserved tag raises `LegacyIdError` (REQ-43); a system of a first-party provider that is not installed raises `ProviderNotInstalled` naming the distribution (REQ-44); an unregistered system raises `UnknownRegion` saying so; several matches raise `AmbiguousRegion`. Whether the token may be a code is O18. (ADR 0010, B9, S7)
40. REQ-40. A name matches in three steps, and the first step that yields any candidate decides. Before the steps, both sides lose the white space around them (NBSP included) and the quotes U+2018, U+2019 and U+02BC become `'` (ADR 0010, 2026-12-15); `code()` also removes white space around codes, ids and path segments. (1) equality of `casefold(NFC(x))` with the region name, accent-sensitive; (2) equality with a `former_name` or `common_name` alias; (3) equality of `name_key(x)` with `name_key(name)`, both computed by the installed core (NFKD, combining marks removed, then the transliteration table `ł→l ø→o đ→d æ→ae œ→oe ß→ss þ→th ı→i`). `name_key` is never stored in a data file; the transliteration table is part of the core's contract and changes only in a core major (round 12, D7). For a single untyped name, REQ-57 then applies to the candidates of the deciding step. One candidate returns its id. More than one raises `AmbiguousRegion` (REQ-60), whose `candidates` attribute lists the candidate ids in ascending order. (ADR 0010, rev3 S6, F2)
41. REQ-41. `code()` always returns a canonical id: every route to a dual entity gives its ISO 3166-1 code. Untyped answers depend only on the installed spine, never on installed data packages. Name and untyped-path answers never return a retired region. (ADR 0010, B7, B8)
42. REQ-42. `code()` never calls `search()`, never matches a substring or prefix of a name, and has no type preference other than the spine precedence of REQ-57. (ADR 0010, F2, B15)
57. REQ-57. M49 areas resolve only by code: `"002"`, `"XX-M49:002"`, or the typed head `"M49:Africa"` (REQ-58), never by a bare name. When the candidates of a single untyped name (a query without `/`, or a path head) have more than one of the types country, continent and world, the type first in the order country, continent, world wins. Two candidates of the same type raise `AmbiguousRegion`. The rule covers only this collision class and reads only the spine. (ADR 0010, B2, O2)
58. REQ-58. A head `CONTINENT:<name>` resolves among the continents and a head `M49:<name>` among the M49 areas, by name (REQ-40). `CONTINENT` and `M49` are the only systems allowed in a head. Both are spine rows of `code_systems` with `typed_head = true`. `CONTINENT` also has `head_only = true`: it is not an id prefix, and continent ids stay `X??` (REQ-5). `M49` is also the system of the namespace `XX-M49:`. A head with any other system raises `UnknownRegion`, whose message says the path needs a country first. (B2)
59. REQ-59. Codes are case-insensitive. ISO codes, M49 codes, system tags and ids are upper-cased before matching: in steps 1 to 5 of REQ-36, in the tag of a typed head or segment, and in the ISO 3166-2 suffix of an untyped segment (REQ-38). So `code("br") == "BR"` and `code("br-mun:5300108") == "BR-MUN:5300108"`. Names keep the casefold rules of REQ-40. A head or segment is typed when its text before the first `:`, upper-cased, is `CONTINENT` or matches G1 `system`; so `Foo: Bar` is typed (system `FOO`) and a name of that shape is reached only by id (no ISO 3166 name in pycountry 26.2.16 contains `:`, verified). (O17)
60. REQ-60. `mundi.errors` defines `RegionLookupError`, a subclass of `LookupError`, and its subclasses:
    - `UnknownRegion`: nothing matches;
    - `AmbiguousRegion`: several matches; attribute `candidates` (ids, ascending);
    - `UntypedSegmentError`: an untyped segment names a region below the spine; attribute `systems` (sorted);
    - `ProviderNotInstalled`: the system's provider is not installed; attribute `distribution`;
    - `LegacyIdError`: a 0.x id that is not portable (REQ-43).

    Every lookup failure of `code()` raises one of these. (ADR 0010, O20)

### Grammar

G1, region id (ISO 14977 EBNF; `upper` = `A`..`Z`, `digit` = `0`..`9`). G1 describes ids in their canonical upper case; `code()` upper-cases a query before matching it (REQ-59).

```ebnf
region_id    = world | iso3166_1 | iso3166_2 | iso3166_3 | continent | system_id ;
world        = "XX" ;
iso3166_1    = upper , upper ;                      (* current ISO 3166-1 alpha-2, or a user-assigned code of REQ-34; never "XX" *)
iso3166_2    = iso3166_1 , "-" , alnum , [ alnum ] , [ alnum ] ;   (* verbatim ISO 3166-2; no "~" *)
iso3166_3    = upper , upper , upper , upper ;      (* ISO 3166-3 withdrawn country *)
continent    = "X" , upper , upper ;                (* minted, REQ-5 *)
system_id    = scope , "-" , system , ":" , code , [ disambig ] ;
scope        = iso3166_1 | world ;
system       = upper , ( upper | digit ) , [ upper | digit ] , [ upper | digit ] , [ upper | digit ] ,
               [ upper | digit ] , [ upper | digit ] , [ upper | digit ] ;   (* 2 to 8 characters *)
code         = code_char , { code_char } ;          (* constrained by the namespace shape, G2 *)
code_char    = upper | digit ;
disambig     = "~" , digit , digit , digit , digit ;
alnum        = upper | digit ;
reserved_tag = "SUS" ;                              (* reserved_tags.csv, REQ-43: matches system, never registered *)
```

The equivalent regular expression, used by REQ-1:

```
^(?:XX|[A-Z]{2}|[A-Z]{2}-[A-Z0-9]{1,3}|[A-Z]{4}|X[A-Z]{2}|(?:[A-Z]{2})-[A-Z][A-Z0-9]{1,7}:[A-Z0-9]+(?:~[0-9]{4})?)$
```

The productions overlap only in shape (`XX` and `XK` match `iso3166_1`; `XAF` matches `continent`); membership in the spine decides which entity an id is. A string such as `BR-SUS:3101` matches `system_id`, and REQ-43 makes it a `LegacyIdError`, never a lookup in a registered namespace.

G2, namespace:

```ebnf
namespace    = prefix , shape ;
prefix       = scope , "-" , system , ":" ;
shape        = char_class , "{" , min_len , "," , max_len , "}" ;
char_class   = "digits" | "upper" | "upper_digits" ;   (* [0-9], [A-Z], [A-Z0-9] *)
min_len      = positive_integer ;
max_len      = positive_integer ;                       (* min_len <= max_len *)
member_code  = char_class_char * (min_len .. max_len) , [ disambig ] ;
```

Registered shapes (Brazilian lengths verified against IBGE, see Data facts, except where marked). Brazilian providers: `dtb`, `ibgepop`, `censo2022`, `susterr`; `cnes` is reserved for later; `freire2019` is gone.

| prefix | shape | owner | note |
| --- | --- | --- | --- |
| `XX-M49:` | digits{3,3} | `mundi` | M49 areas that are not countries; `M49` is also a typed head (REQ-58) |
| (`CONTINENT`) | none | `mundi` | typed head only, not an id prefix (REQ-58) |
| `BR-RGN:` | digits{1,1} | `dtb` | macro-region: N=1, NE=2, SE=3, S=4, CO=5 |
| `BR-MESO:` | digits{4,4} | `dtb` | `valid_to = 2023-01-01`, exclusive (REQ-18) |
| `BR-MICRO:` | digits{5,5} | `dtb` | `valid_to = 2023-01-01`, exclusive (REQ-18) |
| `BR-RGINT:` | digits{4,4} | `dtb` | same length as MESO, own tag |
| `BR-RGI:` | digits{6,6} | `dtb` | |
| `BR-MUN:` | digits{7,7} | `dtb` | `admin_level` 2 (REQ-56) |
| `BR-MUN6:` | digits{6,6} | `dtb` | alias-only, kind `alternate_code` (REQ-10) |
| `BR-DIST:` | digits{9,9} | `dtb` | |
| `BR-SUBDIST:` | digits{11,11} | `dtb` | district + 2 digits (ADR 0005 C0005.3; length not re-verified here) |
| `BR-CIR:` | digits{5,5} | `susterr` | official DATASUS `CO_REGSAUD` |
| `BR-MACSUS:` | digits{4,4} | `susterr` | official DATASUS `CO_MACSAUD` |
| `XX-WESP:` | upper{2,8} (unverified) | `wesp` | |

G3, `code()` path:

```ebnf
path         = head , { "/" , segment } ;
head         = typed_head | token ;            (* untyped: id, ISO alpha-2/alpha-3/numeric, M49 code, alias, or name of world, continent, country *)
typed_head   = head_system , ":" , token ;     (* REQ-58 *)
head_system  = "CONTINENT" | "M49" ;           (* matched case-insensitively *)
segment      = typed | untyped ;
typed        = system , ":" , token ;          (* system as in G1, matched case-insensitively (REQ-59) *)
untyped      = token ;                         (* ISO 3166-2 suffix or name; may not start with system ":" *)
token        = token_char , { token_char } ;
token_char   = ? any Unicode character except "/" ? ;
```

A head or segment is typed when its text before the first `:`, upper-cased, is a `head_system` (heads) or matches `system`; otherwise it is untyped. `CONTINENT` has 9 characters and is not a G1 `system`; it exists only as a head tag. Names that contain `/`, surrounding whitespace and empty segments are O19.

### Tables

Storage per ADR 0004: each committed table is `<table>.schema.toml` plus a UTF-8, NFC, LF, primary-key-sorted CSV under `packages/mundi-spine/data/`. Three classes:

- curated: edited by hand, reviewed in diffs: `ids.csv`, `former_codes.csv`, `dual_identities.csv`, `common_names.csv`, `territorial_overlaps.csv`, `changes.csv`, `reserved_tags.csv`, `admin_levels.csv`, `admin_level_overrides.csv`, `partial_levels.csv`, `iso_subdivision_types.csv`, `relations.csv`, `code_systems.csv`;
- generated and committed: written by the spine build from pinned upstream plus the curated tables, committed so the next release can diff against them (`region.parent_id`, the `default` parent, included, checked by the build; `name_key` is computed by the core and never stored, round 12 D7): `region.csv`, `relation.csv`, `aliases.csv`, `edge_changes.csv`, `_prov.csv`;
- derived: only in the built `data.sqlite`: `_mundi_meta` (with `spine_version`), `_mundi_columns`, `_mundi_sources`.

All dtypes are from the ADR 0007 set. "PK" is the primary key; "FK" means the value is a `region.id` (current or retired).

`region` (generated; SQLite `region`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `id` | string | no | PK; G1 |
| `name` | string | no | NFC |
| `type` | category | no | levels of REQ-53 |
| `subtype` | category | yes | levels of REQ-53 (`iso_subdivision_types.csv` for ISO subdivisions) |
| `subdivision_type` | string | yes | ISO 3166-2 type verbatim from the pinned source; not null iff `id` is in the `iso3166_2` form |
| `country_id` | string | yes | FK to a region of type country; equals `id` for a country; null for `XX`, continents, M49 areas |
| `admin_level` | Int64 | yes | REQ-25; 0, 1, 2 or null |
| `short_code` | string | yes | ISO 3166-2 suffix for `iso3166_2` ids; the code part for `system_id`; the id for countries |
| `long_code` | string | yes | ISO 3166-1 alpha-3, countries only; unique when not null |
| `numeric_code` | string | yes | `[0-9]{3}`: ISO 3166-1 numeric for countries, M49 code for M49 areas; unique when not null |
| `valid_from` | date | yes | REQ-18 |
| `valid_to` | date | yes | REQ-18, exclusive; `valid_from < valid_to` |
| `_prov` | Int64 | no | FK `_prov.prov` (ADR 0007) |
| `parent_id` | string | yes | generated: the `default` parent; the build checks it |

`relation` (generated; SQLite `region_m2m`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `child` | string | no | FK |
| `parent` | string | no | FK; `parent != child` |
| `relation` | string | no | FK `relations.relation` |
| `_prov` | Int64 | no | FK `_prov.prov` |

PK `(child, parent, relation)`. REQ-29 to REQ-32 apply. Each `territorial_overlaps` row is also written here as `(child, other, territorial_overlap)`.

`relations` (curated; SQLite `_mundi_relations`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `relation` | string | no | PK; `[a-z][a-z0-9_]*` |
| `kind` | category | no | levels `partition`, `overlay` |
| `owner` | string | no | provider id |
| `doc` | string | no | |

`aliases` (generated; SQLite `_mundi_aliases`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `alias` | string | no | NFC; REQ-14 |
| `kind` | category | no | levels of REQ-13 |
| `id` | string | no | FK |
| `valid_to` | date | yes | date the alias stopped being the official code or name |
| `source` | string | yes | not null when `kind` is `former_code` (copied from `former_codes.source`) or `common_name` (curated row, or the pycountry field it came from) |
| `_prov` | Int64 | no | FK `_prov.prov` |

PK `(alias, kind, id)`. Append-only (REQ-15).

`former_codes` (curated; not shipped as its own SQLite table, materialized as `former_code` aliases):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `old_code` | string | no | `iso3166_2` form; not a region id |
| `new_id` | string | no | FK; current region |
| `changed_on` | date | yes | date of the change, when the source gives it |
| `source` | string | no | citation: newsletter number or OBP change-log entry, with URL; non-empty |
| `note` | string | yes | |

PK `(old_code, new_id)`; several rows per `old_code` record a split (REQ-45). Append-only.

`dual_identities` (curated; `dual` rows materialized as `iso3166_2_dual` aliases and `sovereignty` edges):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `iso3166_2` | string | no | PK; present in the pinned ISO 3166-2 source |
| `iso3166_1` | string | no | present in the pinned ISO 3166-1 source; unique among `dual` rows |
| `kind` | category | no | levels `dual` (25 rows, REQ-12), `composite` (5 rows, REQ-48) |
| `note` | string | yes | |

Constraint: the country prefix of `iso3166_2` differs from `iso3166_1`. Append-only.

`common_names` (curated; materialized as `common_name` aliases):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `name` | string | no | NFC |
| `id` | string | no | FK; a region of type country |
| `source` | string | no | citation; non-empty |
| `note` | string | yes | |

PK `(name, id)`. Append-only. REQ-47.

`territorial_overlaps` (curated; SQLite `_mundi_territorial_overlaps`, and rows of relation `territorial_overlap`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `child` | string | no | FK; the ISO 3166-1 or user-assigned side |
| `other` | string | no | FK; the ISO 3166-2 side |
| `kind` | category | no | levels `disputed`, `composite` |
| `source` | string | no | citation; non-empty |
| `note` | string | yes | |

PK `(child, other)`. REQ-54.

`changes` (curated; read by the build, not shipped):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `id` | string | no | the region id concerned (current or retired) |
| `change` | category | no | levels `added`, `removed`, `renamed`, `reparented`, `territory_change` |
| `effective` | date | no | the date the change took effect |
| `source` | string | no | citation; non-empty |
| `note` | string | yes | |

PK `(id, change, effective)`. Append-only. REQ-50.

`reserved_tags` (curated; shipped as `_mundi_reserved_tags` so the core can raise `LegacyIdError`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `tag` | string | no | PK; G1 `system` |
| `reason` | string | no | non-empty; the text of the `LegacyIdError` message |

Append-only. First row: `SUS`. REQ-43.

`admin_levels` (curated; SQLite `admin_levels`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `country` | string | no | `iso3166_1` form; FK |
| `subdivision_type` | string | no | ISO type verbatim (`Metropolitan department`) |
| `admin_level` | Int64 | yes | 1, 2 or null |

PK `(country, subdivision_type)`. Every pair present among current ISO 3166-2 regions has a row (REQ-25). `type` and `subtype` no longer live here (REQ-53). Rows required by the acceptance tests:
- FR: `Metropolitan region` → 1, `Metropolitan collectivity with special status` → 1, `Metropolitan department` → 2, `European collectivity` → null, `Dependency` → 1;
- GB: `Country` → 1, `Province` → 1, and the seven other GB types (`Unitary authority`, `Metropolitan district`, `Council area`, `London borough`, `Two-tier county`, `District`, `City corporation`) → 2;
- AZ: `Rayon`, `Municipality`, `Autonomous republic` → 1; IQ: `Governorate`, `Region` → 1; RS: `District`, `Autonomous province`, `City` → 1 (with the overrides of REQ-52);
- JP: `Prefecture` → 1.

`admin_level_overrides` (curated; applied after `admin_levels`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `id` | string | no | PK; FK to an `iso3166_2` region |
| `admin_level` | Int64 | yes | 1, 2 or null |
| `expected_type` | string | no | the ISO subdivision type upstream must still have (REQ-52, C9.4) |
| `expected_parent` | string | yes | the ISO parent upstream must still have; null for a top-level subdivision |
| `reason` | string | no | non-empty |

REQ-52 lists the first-release rows (25: 2 FR, 8 AZ, 3 IQ, 12 RS).

`partial_levels` (curated):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `country` | string | no | FK |
| `admin_level` | Int64 | no | 1 or 2 |
| `reason` | string | no | non-empty |

PK `(country, admin_level)`.

`iso_subdivision_types` (curated vocabulary file; read by the build):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `iso_type` | string | no | PK; ISO 3166-2 type verbatim |
| `subtype` | string | no | `[a-z][a-z0-9_]*`; a level of `region.subtype` |

Covers every ISO type present among region rows (REQ-53).

`edge_changes` (generated; SQLite `_mundi_edge_changes`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `child` | string | no | FK |
| `relation` | string | no | FK `relations.relation`; a partition (`default` in the spine) |
| `old_parent` | string | yes | FK |
| `new_parent` | string | yes | FK |
| `effective` | date | no | REQ-50 |
| `date_precision` | category | no | levels `day`, `release` (REQ-50) |
| `spine_version` | string | no | CalVer of the release that recorded the change |

PK `(child, relation, effective)`. At least one parent is not null, and `old_parent != new_parent`. Append-only.

`code_systems` (curated; SQLite `_mundi_namespaces`; the same schema in every package):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `scope` | string | no | `iso3166_1` form or `XX` |
| `system` | string | no | G1 `system`, except the head-only `CONTINENT`; not in `reserved_tags` |
| `shape_class` | category | yes | levels `digits`, `upper`, `upper_digits`; null iff `head_only` |
| `min_len` | Int64 | yes | >= 1; null iff `head_only` |
| `max_len` | Int64 | yes | >= `min_len`; null iff `head_only` |
| `alias_only` | boolean | no | REQ-10 |
| `typed_head` | boolean | no | true only for the spine rows `M49` and `CONTINENT` (REQ-58) |
| `head_only` | boolean | no | true only for `CONTINENT`: no id carries this prefix |
| `admin_level` | Int64 | yes | REQ-56; null for spine rows |
| `region_type` | category | yes | levels as `region.type`; null iff `alias_only` |
| `authority` | string | no | issuing authority (`IBGE`, `DATASUS`, `UN Statistics Division`) |
| `source` | string | yes | citation of the official code list; null means codes are minted in `ids.csv` |
| `owner` | string | no | provider id |
| `doc` | string | no | |

PK `(scope, system)`; the prefix `<scope>-<system>:` is unique by construction. The spine table has exactly two rows: `(XX, M49)` and `(XX, CONTINENT)`.

`ids.csv` (curated, append-only, one per minting provider; read by the build, not shipped as a table):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `id` | string | no | PK; G1 |
| `system` | string | no | `world`, `continent`, `user_assigned`, or a namespace prefix without the colon (`BR-CIR`) |
| `key` | string | yes | the upstream key matched to this id (a WESP short code, the authority code for `disambiguation`) |
| `name` | string | no | NFC; the entity's name when minted, for review |
| `reason` | category | no | levels `minted`, `disambiguation`, `user_assigned` |
| `effective` | date | yes | not null iff `reason = disambiguation` |
| `minted_in` | string | no | version of the release that added the row |

Constraints: `(system, key)` unique among `minted` rows; a `disambiguation` row has `id = system + ":" + key + "~" + year(effective)`.

### Data facts

- IBGE code lengths (verified 2026-11-07): macro-region 1, meso 4, micro 5, intermediate 4, immediate 6, municipality 7, district 9. Subdistrict 11 comes from ADR 0005 (C0005.3), not re-verified here. Brasília: municipality 5300108, district 530010805, micro-region 53001 "Brasília", immediate region 530001 "Distrito Federal", intermediate region 5301. Exactly three IBGE regions are named "Brasília" (micro, municipality, district; Breaker round 7 run against the IBGE API).
- The 6-digit DATASUS code is the 7-digit IBGE code without its check digit. 63 of the 6-digit municipality codes equal an immediate-region code (for example 110001: municipality 1100015 Alta Floresta D'Oeste, and immediate region 110001 Porto Velho), verified. `BR-MUN6:` aliases come from the DATASUS table, because the mod-10 check digit fails for 9 of 5571 codes: 2201919, 2201988, 2202251, 2611533, 3117836, 3152131, 4305871, 5203939, 5203962 (ADR 0005 C0005.4; not re-run here).
- "Bom Jesus" municipalities (verified): PI 2201903, RN 2401701, PB 2502201, SC 4202537, RS 4302303. District 220190305 "Bom Jesus" in 2201903.
- "Campo Grande" districts in SP (verified): 350950235 in Campinas (3509502), 355030816 in São Paulo (3550308).
- DATASUS (Breaker round 5 runs, not re-run): `CO_REGSAUD` 23011 was "11ª Região Sobral" in the 2015 and 2023 bases and is "5ª RS Sobral - CE" in jun26, with a different member set (Ceará went from 22 health regions to 5); macro `3101` (MG) kept its number while Piumhi moved to `3116`. `CO_STATUS` stays `S`/ATIVO for retired codes.
- pycountry 26.2.16 (verified): 5046 ISO 3166-2 codes, all matching `[A-Z]{2}-[A-Z0-9]{1,3}`; 31 ISO 3166-3 entries; 109 distinct subdivision types; no subdivision or country name contains `:`.
  - France: `FR-67` and `FR-68` (`Metropolitan department`) have parent `FR-6AE` (`European collectivity`), whose parent is `FR-GES` (`Metropolitan region`). `FR-20R` Corse, `FR-75C` Paris and `FR-69M` Métropole de Lyon have type `Metropolitan collectivity with special status`, with parents none, `FR-IDF` and `FR-ARA`. `FR-2A` and `FR-2B` have parent `FR-20R`. `FR-CP` is `Dependency` with no parent. There is no `FR-75`; `FR-69` Rhône exists beside `FR-69M`. Outside the duals, FR has 95 metropolitan departments, 12 metropolitan regions, 3 collectivities with special status, 1 European collectivity, 1 dependency.
  - `GB-ENG`, `GB-SCT`, `GB-WLS` and `NL-SX` have type `Country`.
  - AZ: 59 `Rayon` and 10 `Municipality` at depth 1, 7 `Rayon` and 1 `Municipality` (`AZ-NV`) under `AZ-NX` (`Autonomous republic`). IQ: 15 `Governorate` at depth 1, 3 under `IQ-KR` (`Region`). RS: 17 `District` at depth 1, `RS-01`..`RS-07` under `RS-VO` and `RS-25`..`RS-29` under `RS-KM` (both `Autonomous province`); `RS-00` Beograd is `City`.
  - `RS-KM` "Kosovo-Metohija", `MA-11` "Laâyoune-Sakia El Hamra (EH-partial)" and `MA-12` "Dakhla-Oued Ed-Dahab (EH)" exist, at depth 1. `NO-21`, `NO-22` (`Arctic region`) and `NL-BQ1..3` (`Special municipality`) have no ISO parent.
  - `NG-NI` "Niger" (State); `US-GA` "Georgia"; `BE-WLX` "Luxembourg" under `BE-WAL`; `RU-TYU` "Tyumenskaya oblast'"; country names "United States", "Russian Federation", "Nigeria", "Belgium", "Viet Nam", "Türkiye", "Czechia"; `XK` absent.
  - Between pycountry 24.6.1 and 26.2.16: 121 subdivision names changed (for example `CY-05` "Baf" → "Pafos"), no country name changed, and no subdivision code was added or removed.

## Reading

- The core reads the spine only from the installed `mundi-spine` `data.sqlite`. It never reads the CSV.
- Builds read committed CSV through the ADR 0004 codec with the schema dtypes; `NA` (Namibia) is data.
- A reader ignores columns it does not know in `region` (a later spine may add columns, see Compatibility).
- `valid_to` is exclusive (REQ-18).
- The precision of a region's `valid_from` and `valid_to` and of an alias's `valid_to` is `day` when `changes.csv` has the matching row and `release` otherwise (REQ-50); only `edge_changes` stores it as a column.

## Writing

- The spine build writes the generated tables sorted by primary key, NFC, LF, through the codec. It never edits curated tables.
- Maintainers change these curated tables only by appending rows: `ids`, `former_codes`, `dual_identities`, `common_names`, `changes`, `reserved_tags`. The rows of `admin_levels`, `admin_level_overrides`, `partial_levels`, `iso_subdivision_types`, `territorial_overlaps`, `relations` and `code_systems` may change in a spine release when the change keeps every REQ above (for example a new subdivision type).
- `_mundi_meta.spine_version` is the CalVer of the distribution.

## Compatibility

- Compatible: adding regions, aliases, edge changes, relations, code systems, subdivision types, `admin_levels` and `admin_level_overrides` rows, `former_codes`, `common_names`, `territorial_overlaps`, `changes` and `reserved_tags` rows, user-assigned codes (by spine release); adding nullable columns to any table; retiring a region.
- Breaking (needs an ADR and a `schema_version` change per ADR 0007): removing or renaming a column, removing a row from any append-only table, removing a reserved tag, changing the meaning of an id, adding an alias kind or a `type` level, changing G1, G2 or G3.

## Acceptance tests

Tests marked "with dtb" need `mundi-data-ibge` (provider `dtb`) installed; "with susterr" needs the DATASUS territorial package; the others need only `mundi-spine`. "Fixture" means a synthetic previous release, upstream extract or package built for the test. Error classes are those of `mundi.errors` (REQ-60).

- AT-1 (REQ-38, REQ-39). Given dtb, when `code("Brazil/MUN:Brasília")` and `code("Brazil/DF/MUN:Brasília")` run, then both return `"BR-MUN:5300108"`.
- AT-2 (REQ-38). Given dtb, `code("Brazil/Brasília")` raises `UntypedSegmentError` (not `AmbiguousRegion`) with `systems == ["DIST", "MUN"]`, and the message contains `MUN` and `DIST` and not `MICRO` (micro-region 53001 is retired). Given only the spine, it raises `UnknownRegion`.
- AT-3 (REQ-39, REQ-40). Given dtb: `code("Brazil/MUN:Bom Jesus")` raises `AmbiguousRegion` with `candidates == ["BR-MUN:2201903", "BR-MUN:2401701", "BR-MUN:2502201", "BR-MUN:4202537", "BR-MUN:4302303"]`; `code("Brazil/PI/MUN:Bom Jesus") == "BR-MUN:2201903"`; `code("Brazil/PI/MUN:Bom Jesus/DIST:Bom Jesus") == "BR-DIST:220190305"`.
- AT-4 (REQ-39). Given dtb: `code("Brazil/SP/DIST:Campo Grande")` raises `AmbiguousRegion` with `candidates == ["BR-DIST:350950235", "BR-DIST:355030816"]`; `code("Brazil/SP/MUN:São Paulo/DIST:Campo Grande") == "BR-DIST:355030816"`; `code("Brazil/SP/MUN:Campinas/DIST:Campo Grande") == "BR-DIST:350950235"`.
- AT-5 (REQ-38). Given dtb: `code("Brazil/SP/São Paulo/DIST:Campo Grande")` and `code("Brazil/PI/Bom Jesus")` raise `UntypedSegmentError`, and each has `"MUN"` in `systems`.
- AT-6 (REQ-12, REQ-36, REQ-38, REQ-41). Given the spine: `code("PR")`, `code("US-PR")`, `code("US/PR")`, `code("United States/Puerto Rico")`, `code("PRI")` and `code("630")` all return `"PR"`. For each of the 25 `dual` rows `(c2, c1)` of `dual_identities`, `code(c2) == c1` and `code(c2[:2] + "/" + c2[3:]) == c1` (`code("CN/HK") == "HK"`, `code("FI/01") == "AX"`, `code("FR/971") == "GP"`, `code("FR/NC") == "NC"`). No `region` row has any of the 25 ISO 3166-2 codes as id.
- AT-7 (REQ-12, REQ-29, REQ-32, REQ-33). Given the spine: no `region` row has id `US-PR`; `aliases` has `("US-PR", "iso3166_2_dual", "PR")`; `relation` has `("PR", "US", "sovereignty")` and `("PR", "XX", "default")` and no row `("PR", "US", "default")`; `relations` has `("sovereignty", "overlay")`; `region("PR").admin_level == 0`; `"PR"` is not among the `default` descendants of `"US"`; the current regions with `admin_level == 0` contain `"PR"` exactly once; aggregating an additive column over `sovereignty` raises.
- AT-8 (REQ-25, REQ-26, REQ-29, REQ-52, REQ-53). Given the spine:
  - `admin_level` is 2 for `FR-67`, `FR-68`, `FR-75C`, `FR-69M`; 1 for `FR-GES`, `FR-20R`, `FR-CP`; NA for `FR-6AE`;
  - `region("FR-6AE").type == "subdivision"` and `.subtype == "european_collectivity"`; `region("FR-CP").subtype == "dependency"`;
  - `default` parents: `FR-67` → `FR-GES`, `FR-75C` → `FR-IDF`, `FR-69M` → `FR-ARA`, `FR-2A` → `FR-20R`, `FR-CP` → `FR`; `FR-6AE` has no `default` edge;
  - `subdivision_overlay` has `("FR-67", "FR-6AE")`, `("FR-68", "FR-6AE")`, `("FR-6AE", "FR-GES")`;
  - `FR-67` appears exactly once in L(FR, 2), and `FR-6AE` is not in it;
  - the REQ-26 checks of L(FR, 1) and L(FR, 2) pass with no `partial_levels` row for FR;
  - none of the 12 French duals (`GP`, `NC`, ...) is a `default` descendant of `FR`; each is linked to `FR` by `sovereignty`.
- AT-9 (REQ-37, REQ-38). Given the spine: `code("Niger") == "NE"`; `code("Nigeria/Niger") == "NG-NI"`; `code("Georgia") == "GE"`; `code("United States/Georgia") == "US-GA"`; `code("Luxembourg") == "LU"`; `code("Belgium/Luxembourg") == "BE-WLX"`; `code("Distrito Federal")` raises `UnknownRegion`.
- AT-10 (REQ-16, REQ-36). Given the spine: `former_codes` has a row `("IN-OR", "IN-OD")` with non-empty `source`; `aliases` has `("IN-OR", "former_code", "IN-OD")`; no `region` row has id `IN-OR`; `code("IN-OR") == "IN-OD"`, `code("IN-UT") == "IN-UK"`, `code("IN-CT") == "IN-CG"`, `code("IN-TG") == "IN-TS"`, `code("ZA-GT") == "ZA-GP"`, `code("ZA-NL") == "ZA-KZN"`. Given a fixture `former_codes.csv` with an empty `source`, the spine build fails.
- AT-11 (REQ-18, REQ-19, REQ-20). Given a fixture previous release that has region `FR-6AE`, and an upstream extract without it, when the spine build runs, then it succeeds; `FR-6AE` is still a row with non-NA `valid_to`; `code("FR-6AE") == "FR-6AE"`; `code("France/6AE")` raises `UnknownRegion`; `regions(country="FR")` does not contain it; `regions(valid_at=<valid_to minus one day>)` does and `regions(valid_at=<valid_to>)` does not.
- AT-12 (REQ-11, REQ-20, REQ-49, REQ-50). Package diff. Given a fixture dtb previous release with `BR-MUN:2299998` named "Alpha" under `default` parent `BR-PI`:
  - an upstream extract where 2299998 is named "Beta", still under `BR-PI`, and no `changes.csv` row: the build succeeds, the region is named "Beta", and `aliases` has `("Alpha", "former_name", "BR-MUN:2299998")`;
  - the same extract plus a `changes.csv` row `(BR-MUN:2299998, territory_change, 2031-01-01, <source>)`: the build fails and the error contains `BR-MUN:2299998`, `Alpha` and `Beta`. After appending to `ids.csv` the row `BR-MUN:2299998~2031,BR-MUN,2299998,Beta,disambiguation,2031-01-01,<version>`, the build succeeds; `BR-MUN:2299998` is named "Alpha" with `valid_to = 2031-01-01`; `BR-MUN:2299998~2031` is named "Beta" with `valid_from = 2031-01-01` and `default` parent `BR-PI`; `code("BR-MUN:2299998") == "BR-MUN:2299998"`;
  - a disambiguation row whose id year differs from `effective` fails the build.
- AT-13 (REQ-21, REQ-40, REQ-50). Given a fixture previous release where `RU-TYU` is named "Tjumenskaja oblast'" and the pinned upstream names it "Tyumenskaya oblast'", and no `changes.csv` row, when the build runs, then `aliases` has `("Tjumenskaja oblast'", "former_name", "RU-TYU")` with `valid_to` equal to the release date of the pinned upstream, `edge_changes` has no row for `RU-TYU`, and `code("Russian Federation/Tjumenskaja oblast'") == "RU-TYU"`.
- AT-14 (REQ-22, REQ-50). Given a fixture previous release where `FR-01` has `default` parent `FR-ARA` and an upstream extract that puts it under `FR-GES` with the same name:
  - with no `changes.csv` row, the build succeeds and `edge_changes` has `("FR-01", "default", "FR-ARA", "FR-GES", <release date of the pinned upstream>, "release", <new spine_version>)`;
  - with a `changes.csv` row `(FR-01, reparented, 2030-06-01, <source>)`, the row is `("FR-01", "default", "FR-ARA", "FR-GES", 2030-06-01, "day", <new spine_version>)`.
- AT-15 (REQ-1, REQ-7, REQ-8, REQ-10). Given dtb: `code("BR-MICRO:53001") == "BR-MICRO:53001"`; `code("BR-RGI:530001") == "BR-RGI:530001"`; `code("BR-MUN6:530010") == "BR-MUN:5300108"`; `code("BR-RGI:110001") == "BR-RGI:110001"` while `code("BR-MUN6:110001") == "BR-MUN:1100015"`; `code("BR-MESO:5301") == "BR-MESO:5301"` and `code("BR-RGINT:5301") == "BR-RGINT:5301"`. `"BR-110001"` and `"BR-5300108"` do not match G1. A fixture registry with two rows of prefix `BR-MUN6:` fails the build; a fixture id `BR-MICRO:530010` (6 digits) fails the shape check.
- AT-16 (REQ-23, REQ-15). Given a fixture previous release, removing any row of `ids.csv` or `aliases.csv`, or changing any column of an `ids.csv` row, fails the build; appending a row does not.
- AT-17 (REQ-1). G1 accepts `XX`, `BR`, `XK`, `BR-DF`, `JP-13`, `FR-6AE`, `GB-ENG`, `CSHH`, `XAF`, `BR-MUN:5300108`, `BR-SUBDIST:43004060506`, `XX-M49:419`, `BR-MUN:1234567~2031`; it rejects `br`, `BR-`, `BR-ABCD`, `BR-5300108`, `BR-MUN:`, `BR-MUN:530~2031x`, `BR-M:1`, `BRA-MUN:1`, `BR-DF~2031`.
- AT-18 (REQ-34). Given the spine: `region("XK").type == "country"`, `admin_level == 0`, and `ids.csv` has a `user_assigned` row for `XK`. Given a fixture package that emits a region of type country with id `XX-WB:XKX`, or an id `QZ` not in the spine, its build fails.
- AT-19 (REQ-31). Given the spine: `relation` has `("RU", "XEU", "continent")`, `("RU", "XAS", "continent")`, `("XK", "XEU", "continent")` and `("EH", "XAF", "continent")`; every current country has at least one `continent` row.
- AT-20 (REQ-36). Given the spine: `code("CS")` raises `UnknownRegion`; `code("CSHH") == "CSHH"`; `code("010") == "AQ"`; `code("BRA") == "BR"`; `code("076")`, `code("76")` and `code(76)` return `"BR"`.
- AT-21 (REQ-57, REQ-58). Given the spine: `code("Africa") == "XAF"`; `code("Antarctica") == "AQ"`; `code("XAN") == "XAN"`; `code("CONTINENT:Antarctica") == "XAN"`; `code("continent:antarctica") == "XAN"`; `code("M49:Africa") == "XX-M49:002"`; `code("002") == "XX-M49:002"`; `code("XX-M49:002") == "XX-M49:002"`; `code("Micronesia") == "FM"` while `code("M49:Micronesia") == "XX-M49:057"`; `code("MUN:Brasília")` raises `UnknownRegion`. Given a fixture spine with two countries named "Fixtureland", `code("Fixtureland")` raises `AmbiguousRegion` with both ids.
- AT-22 (REQ-26). Given the spine: the REQ-26 checks pass for JP (L(JP, 2) empty), AQ (no subdivisions) and BR (spine only: states at level 1, no level 2), with no `partial_levels` row for any of them. `level_coverage` has `(BE, 2, BE-BRU)`, `(IT, 2, IT-23)`, the 47 JP prefectures at level 2, and `(AQ, 1, AQ)`, `(AQ, 2, AQ)`; `regions(admin_level=2, country="BE", cover=True)` contains `BE-BRU` and the 10 provinces, and without `cover=True` it has the 10 provinces only. Given a fixture where a level-1 region has a `default` child at level 2 and a sibling level-2 region sits directly under the country, the check fails and lists the sibling.
- AT-23 (REQ-52). Given the spine: `admin_level` is 2 for `AZ-BAB`, `AZ-NV`, `IQ-AR`, `RS-01`, `RS-25`, and 1 for `AZ-NX`, `AZ-ABS`, `AZ-BA`, `IQ-KR`, `IQ-BG`, `RS-VO`, `RS-KM`, `RS-08`, `RS-00`; the REQ-26 checks pass for AZ, IQ and RS at levels 1 and 2. Given a fixture `admin_level_overrides.csv` without the row for `AZ-BAB`, the build fails and the error contains `AZ-BAB`. A fixture override row for an id that is not a spine region fails the build.
- AT-24 (REQ-54, REQ-29). Given the spine: `territorial_overlaps` has `("XK", "RS-KM", "disputed")`, `("EH", "MA-11", "disputed")`, `("EH", "MA-12", "disputed")`; `relations` has `("territorial_overlap", "overlay")`; the `default` parent of `XK` and `EH` is `XX`, of `RS-KM` is `RS`, of `MA-11` and `MA-12` is `MA`; `aliases` has no row whose `id` is `XK` and whose `alias` is `RS-KM`; `code("Kosovo") == "XK"`; `code("RS-KM") == "RS-KM"`; `code("Serbia/Kosovo-Metohija") == "RS-KM"`. Given a fixture column with values for `XK` and for `RS` in the same year and no `overlap_basis`, the build fails naming `XK` and `RS-KM` (as AT-41); with `overlap_basis` declared it passes.
- AT-25 (REQ-53). Given the spine: for `GB-ENG`, `GB-SCT` and `GB-WLS`, `type == "subdivision"`, `subtype == "constituent_country"`, `admin_level == 1`; the regions of `type == "country"` are exactly the ISO 3166-1 entries of the pinned source plus `XK`. Given a fixture upstream with a subdivision of a type absent from `iso_subdivision_types.csv`, the build fails and names the type.
- AT-26 (REQ-47). Given the spine: `code("Russia") == "RU"`, `code("Vietnam") == "VN"`, `code("Turkey") == "TR"`, `code("South Korea") == "KR"`, `code("Iran") == "IR"`, `code("Bolivia") == "BO"`, `code("Syria") == "SY"`, `code("Tanzania") == "TZ"`, `code("Venezuela") == "VE"`, `code("North Korea") == "KP"`, `code("Laos") == "LA"`, `code("Moldova") == "MD"`, `code("Czech Republic") == "CZ"`, `code("DR Congo") == "CD"`, `code("Democratic Republic of the Congo") == "CD"`, `code("Palestine") == "PS"`, `code("Taiwan") == "TW"`. Every `common_names.csv` row has a non-empty `source`. Given a fixture `common_names.csv` that gives "Fixture" to two countries, `code("Fixture")` raises `AmbiguousRegion`.
- AT-27 (REQ-55, REQ-39). Given a fixture susterr with `BR-CIR:23001` named "Fixture Norte" and an edge `BR-CIR:23001 → BR-CE` in its CIR partition: `code("Brazil/CE/CIR:Fixture Norte") == "BR-CIR:23001"` and `code("Brazil/CIR:Fixture Norte") == "BR-CIR:23001"`. A fixture package region with no partition edge to a region reachable from the spine fails the package build.
- AT-28 (REQ-49). With susterr fixtures built from the DATASUS snapshots: given a previous release with `BR-CIR:23011` "11ª Região Sobral" and its 2023 member set, and an upstream with `23011` "5ª RS Sobral - CE" and the jun26 member set, both under `BR-CE`, the build fails and the error contains `BR-CIR:23011`. After the `ids.csv` disambiguation row `BR-CIR:23011~2026` (fixture `effective` 2026-06-01), the build succeeds; `BR-CIR:23011` has `valid_to = 2026-06-01`; `aliases` has no `former_name` row for it. Given the same member set under the new name, the build succeeds and writes `("11ª Região Sobral", "former_name", "BR-CIR:23011")`.
- AT-29 (REQ-49, REQ-22). With susterr fixtures built from the DATASUS releases 2025-10 and 2026-02: `BR-MUN:3163904` (São Pedro da União) moves from `BR-CIR:31002` (Guaxupé) to `BR-CIR:31092` (Passos); both keep their names and parent, with member-set Jaccard 0.875 and 0.900, and macro `3116` is unchanged. The build succeeds, both ids stay, and `edge_changes` has exactly one row (child = `BR-MUN:3163904`, relation = the municipality → CIR relation, old_parent = `BR-CIR:31002`, new_parent = `BR-CIR:31092`). `BR-CIR:31030` (Formiga, 8 municipalities) swapping one municipality with name and parent unchanged keeps its id; `BR-CIR:31087` at Jaccard exactly 0.800 keeps its id. The 2024 reorganization of the MG Sul macro-region (`3101` keeps 50 of 154 municipalities, Jaccard 0.32) fails the build until `ids.csv` has `BR-MACSUS:3101~2024`. (rounds 11 D5, 12 D6)
- AT-30 (REQ-43, REQ-36, REQ-39). Given the spine: `code("BR-SUS:3101")` and `code("br-sus:3101")` raise `LegacyIdError`, which is a `LookupError`, and the message contains `0.x` and `SUS`; `code("Brazil/SUS:Fixture")` raises `LegacyIdError`. A fixture spine `code_systems` row with system `SUS` fails the spine build; a fixture package that registers `BR-SUS` fails its build.
- AT-31 (REQ-45, REQ-16). Given a fixture `former_codes.csv` with rows `(ZA-ZZ, ZA-GP)` and `(ZA-ZZ, ZA-NW)`, `code("ZA-ZZ")` raises `AmbiguousRegion` with `candidates == ["ZA-GP", "ZA-NW"]`. Given a fixture retired region `FR-ZZ` with `successor` rows to `FR-GES` and `FR-IDF`, `code("FR-ZZ") == "FR-ZZ"`.
- AT-32 (REQ-59). Given the spine: `code("br") == "BR"`; `code("bra") == "BR"`; `code("us-pr") == "PR"`; `code("xx-m49:002") == "XX-M49:002"`; `code("France/6ae") == "FR-6AE"`; `code("chad") == "TD"`. Given dtb: `code("br-mun:5300108") == "BR-MUN:5300108"`; `code("Brazil/df/mun:Brasília") == "BR-MUN:5300108"`.
- AT-33 (REQ-60, REQ-36, REQ-39). `mundi.errors.RegionLookupError` is a subclass of `LookupError`, and `UnknownRegion`, `AmbiguousRegion`, `UntypedSegmentError`, `ProviderNotInstalled` and `LegacyIdError` are subclasses of it. Given only the spine: `code("Atlantis")` raises `UnknownRegion`; `code("Brazil/MUN:Brasília")` and `code("BR-MUN:5300108")` raise `ProviderNotInstalled` with `distribution == "mundi-data-ibge"`; `code("Brazil/FOO:Bar")` raises `UnknownRegion` whose message says `FOO` is not registered.
- AT-34 (REQ-48, REQ-54). Given the spine: `dual_identities` has `kind = "composite"` rows for `NO-21`, `NO-22` (with `SJ`) and `NL-BQ1`, `NL-BQ2`, `NL-BQ3` (with `BQ`); the `default` parent of `NO-21` is `NO` and of `NL-BQ1` is `NL`; `SJ` and `BQ` have `default` parent `XX`; `territorial_overlaps` has `("SJ", "NO-21", "composite")` and `("BQ", "NL-BQ1", "composite")`; `aliases` has no `iso3166_2_dual` row for any of the five; `relation` has no `sovereignty` row with child `SJ` or `BQ`; `code("NO-21") == "NO-21"`. Given a fixture where `dual_identities` has a composite row with no matching `territorial_overlaps` row, the build fails.
- AT-35 (REQ-18). Given dtb: `region("BR-MESO:5301").valid_to == 2023-01-01`; `regions(valid_at="2022-12-31")` contains `BR-MESO:5301` and `BR-MICRO:53001`; `regions(valid_at="2023-01-01")` contains neither.
- AT-36 (REQ-51). Given the first release built against the pycountry 24.6.1 seed: `aliases` has 121 `former_name` rows from the seed diff, among them `("Baf", "former_name", "CY-05")`; `code("Cyprus/Baf") == "CY-05"`; `region("CY-05").name == "Pafos"`.
- AT-37 (REQ-9, REQ-56, REQ-58). Given the spine, `code_systems` has exactly the rows `(XX, M49)` and `(XX, CONTINENT)`, the latter with `head_only = true`. Given dtb, its `_mundi_namespaces` row for `BR-MUN` has `admin_level == 2` and `region("BR-MUN:5300108").admin_level == 2`.
- AT-38 (REQ-46, REQ-14). Given the spine, every `aliases.id` is a spine region id. Given dtb, for each of the 9 municipality codes c of Data facts, `code("BR-MUN6:" + c[:6]) == "BR-MUN:" + c`. A fixture package that declares an alias whose target is a spine id fails its build; two fixture packages that declare the same `alternate_code` string are both disabled at import, and the spine still loads.

- AT-39 (REQ-61). Given the spine: `XX-M49:015` (Northern Africa) is an `m49` child of `XX-M49:002` (Africa); `BR` has `m49` parent `XX-M49:005` (South America); `CY` has `m49` parent `XX-M49:145`; `AQ` has `m49` parent `XX`; `code("001") == "XX"`; every M49 area has at least one `m49` child.
- AT-40 (REQ-52). Given a fixture upstream where `RS-25` has ISO parent `RS` instead of `RS-KM`, the spine build fails and the error names `RS-25`, `expected_parent` and the new parent.
- AT-41 (REQ-54). Given a fixture provider with column `pop` carrying values on `RS` and `XK` and no `overlap_basis`, the build fails naming `XK`/`RS-KM`; with `overlap_basis = "claimant"` it passes and the additivity over `XX` counts Kosovo once.
- AT-42 (REQ-62). `region("BR").parent == region("XX")`. `regions(parent_id="XSA")` raises `ValueError` whose message contains `continent=`. Given a fixture column with values for `CSHH`, `CZ` and `SK` at reference date 1990-01-01 and `fill_policy = sum_children(default)`, the filled `XX` value excludes `CSHH`; with `territory_basis = as_reported` it includes `CSHH`.
- AT-43 (REQ-63). Given two fixture packages that each declare a system with scope `BR` and admin_level 2, both are disabled at import with a reason naming the other, and the spine stays enabled; with one of them uninstalled, the other loads.
- AT-44 (REQ-64). Given a fixture where `BR-CIR:2` is current and its only CIR-partition parent `BR-CIR:1` has `valid_to` set, the build fails naming `BR-CIR:2` (rule `retired_parent`).

## Conformance

No file exists yet. Planned: tests under `packages/mundi-spine/tests/`, core resolver tests under `tests/`, and the shared diff tests under the `mundi-build` package (M1, ADR 0013). This section gets the paths when they exist.

## Rationale

- B2, bare names (REQ-57). Architecture voted for a precedence over all spine types; Breaker voted for `AmbiguousRegion` on any clash and M49 by code only. The coordinator chose the synthesis: M49 areas never resolve by bare name, and the remaining collision class (country, continent, world) uses a fixed precedence. Merging a continent and an M49 area of the same name was rejected because mundi's continents are not M49 sets (Russia is in `XEU` and `XAS`; M49 puts it only in Europe, 150).
- S1, leaf exemption (REQ-26). It replaces both the `partition_exempt` marker and the about 220 `partial_levels` rows the old condition (c) needed for countries with one ISO level or none.
- S4, disputes (REQ-54). An alias from `RS-KM` to `XK` would be a political choice; an overlay records the overlap without one, and additivity over `XX` counts each country-level entity once.
- B3, composites (REQ-48). Making `NO-21` and `NO-22` children of `SJ` would remove them from Norway's partition; keeping the ISO parent and linking with an overlay leaves both partitions intact.

## Open points

### Closed in round 8

- O1. Alternate names: alias kind `common_name`, REQ-47.
- O2. Name clashes among untyped single names: REQ-57 and REQ-58.
- O3. Scope of dual identities: the 25 duals of REQ-12, plus SJ and BQ as composites, REQ-48.
- O4. Clipperton: leaf exemption of REQ-26; `(FR, Dependency)` → 1, so `FR-CP` is a level-1 leaf.
- O7. `valid_to` bound: exclusive, meso and micro end at 2023-01-01, REQ-18.
- O8. Dates written by the diff: `changes.csv` or the upstream release date, with precision, REQ-50.
- O12. Owner of package-level aliases: REQ-46.
- O13. Registry of first-party package namespaces: the core's static table, REQ-44 and REQ-9.
- O14. `admin_level` of package regions: declared per system in `_mundi_namespaces`, REQ-56.
- O15. Type and subtype vocabulary: REQ-53.
- O16. "Under the previous segment": `default`, `subdivision_overlay` or `sovereignty` at any depth, REQ-38.
- O17. Case of codes: case-insensitive, REQ-59.
- O20. Error classes: REQ-60.
- O21. Baseline: REQ-51.
- O23. Territory changes: member sets for non-ISO systems (REQ-49), `changes.csv` for ISO codes (REQ-50).

### Deferred, not blocking M1

- O5. The name of the overlay for NA-level ISO subdivisions (`FR-6AE`). This spec uses `subdivision_overlay`, and the committee keeps that name until an ADR fixes it.
- O6. Closed in round 9: one `m49` partition, REQ-61 (C9.3).
- O9. Reuse of a bare ISO 3166-2 code, which has no `~YYYY` form under G1. Options: (a) allow `~YYYY` on `iso3166_2`; (b) move the retired entity to a spine namespace `CC-ISO2:`; (c) by hand. Lean: (b).
- O10. Two reuses of one code in the same year collide on `~YYYY`. Options: (a) the build fails; (b) a longer suffix. Lean: (a).
- O11. `successor` semantics. Partly closed: option (a) (informational, never followed) is REQ-45, and the form of an ISO recode is REQ-2. Left: how the import warning and `Region` present successors, which belongs to the API spec.
- O18. Codes in typed segments (`Brazil/MUN:5300108`). Lean: yes, a code in a typed segment resolves.
- O19. Path edge cases. Lean: `/` is not allowed in names in paths (use the id), segments are stripped, and an empty segment (`Brazil//PI`) raises `UnknownRegion`.
- O22. A retired id that reappears upstream. Lean: a revival needs a curated `changes.csv` row; otherwise it is a reuse.

---
by: Architecture

## Architecture: rules for open points O2, O3/O4 and O12 (committee round 7)

These rules are now in ADRs 0005, 0010 and 0011 (amended in round 7). The spec should take them as requirements in its next revision.

### B1 / O12: who owns aliases (ADR 0005, 0006; Breaker C0005.5, C0006.3)

- An alias belongs to the provider that owns its target id.
- The spine owns every alias whose target is a spine id. Its kinds are `former_code`, `former_name`, `successor`, `iso3166_2_dual` and `legacy_0x`. Only the spine may create `iso3166_2_dual` aliases and ISO `former_code` aliases.
- A data package may declare aliases only for ids inside its own namespaces. Its kinds are `alternate_code`, `former_name`, `successor` and `legacy_0x`. It never aliases a spine id.
- An alias string is unique across the spine and all enabled providers, and it never equals an id. A clash disables the providers involved, the same way a namespace overlap does.
- `BR-MUN6:<6 digits>` is an `alternate_code` owned by `dtb`. It is built from the DATASUS `tb_municip` table, never computed from a check digit.
- Test: the 9 municipalities whose check digit breaks mod 10 (2201919, 2201988, 2202251, 2611533, 3117836, 3152131, 4305871, 5203939, 5203962) resolve correctly through `BR-MUN6:`.

### B2 / O2: untyped single names that match several spine types (ADR 0010)

- A single untyped name resolves only among the world, continents, M49 areas and countries.
- When it matches more than one of these types, a fixed precedence picks the answer: country, then continent, then M49 area, then world.
- Two matches of the same type still raise `AmbiguousRegion`.
- The rule reads only the spine, so installing packages never changes it.
- The M49 area is always reachable:
  - by code, as `code("002")` or `code("XX-M49:002")`;
  - by a typed head, as `code("M49:Africa")`.
- Tests:
  - `code("Antarctica") == "AQ"`
  - `code("Africa") == "XAF"`
  - `code("M49:Africa") == "XX-M49:002"`
  - `code("002") == "XX-M49:002"`
- Dedupe was rejected: merging a continent and an M49 area with the same name into one entity is wrong, because mundi's continents are not the same sets as M49 areas (Russia is in XEU and XAS; M49 puts it only in Europe, 150).

### B3 / O3, O4: dual identity scope, France's tree, Clipperton (ADR 0005, 0011)

- The closed list of dual identities, verified in pycountry 26.2.16. These are ISO 3166-1 entries whose whole territory is also one ISO 3166-2 subdivision:
  - US: AS, GU, MP, PR, UM, VI;
  - CN: HK, MO, TW;
  - NL: AW, CW, SX;
  - FI: AX (FI-01);
  - FR: GF (973), GP (971), MQ (972), RE (974), YT (976), BL, MF, PM, WF, PF, NC, TF.
- In each pair:
  - the ISO 3166-1 id is canonical, and it is a `default` child of its continent;
  - the ISO 3166-2 code is its `iso3166_2_dual` alias;
  - the sovereign links to it through `sovereignty`, an overlay.
- Partial overlaps are not duals: SJ is NO-21 plus NO-22, and BQ is NL-BQ1 to NL-BQ3. Both sides stay as entities. The subdivisions are `default` children of SJ and BQ, and `sovereignty` links SJ to NO and BQ to NL.
- France's `default` tree holds metropolitan France only, at two levels:
  - level 1: the metropolitan regions, plus FR-20R (Corsica);
  - level 2: the metropolitan departments.
  The overseas entities are countries in `default` and appear under France only through `sovereignty`.
- Clipperton: CP has no ISO 3166-1 assignment, so `FR-CP` (type Dependency) stays a French subdivision. Its `admin_levels` row `(FR, Dependency)` is `partition_exempt`: `admin_level` is NULL, its `default` parent is FR, and the partition check skips it.
- FR-6AE (European collectivity) has `admin_level` NULL and is linked by an overlay. My recommendation for O5 is to use `subdivision_overlay` as its name.
- Test: (FR, 1) and (FR, 2) each partition FR's `default` descendants, minus the exempt rows. FR-67 has level 2, FR-GES has level 1, and FR-6AE and FR-CP are NULL.
- Non-ISO systems get their `admin_level` from the owning provider, declared in `_mundi_namespaces` (C0011.1). For example, `dtb` declares `BR-MUN` = 2.

---
by: breaker

## Breaker review of the spec (round 7)

"Ran" means executed against pycountry 26.2.16, against the IBGE localidades API dump of 2026-11-07, or with the spec's own G1 regex in the scratch Python 3.12 venv. "Traced" means followed by hand through the requirements.

Verdict: **accept with corrections.** No objection. The grammar is sound. The partition rule and the `admin_levels` key break on real ISO data, and the reuse rule misclassifies a real DATASUS case. All of these are fixable in the text.

### Findings

**S1. REQ-26 fails the spine build for about 220 countries as written (high)**
- Affected Scope: REQ-26 (c), AT-8, `partial_levels`.
- Scenario: in pycountry 26.2.16, 171 countries have ISO subdivisions at depth 1 only (JP: 47 prefectures, nothing below), and 49 have no ISO subdivisions at all (AQ, AI, AW, BV, ...). REQ-26 applies to every C and every k in {1, 2}.
- Result: for JP, L(JP,2) is empty, so condition (c) ("every member of L(C,1) has a member of L(C,2) among itself and its descendants") fails for all 47 prefectures. For AQ, L(AQ,1) is empty and (c) fails for AQ itself. The build fails unless `partial_levels` gets about 220 rows, which turns the check into noise. Spine-only BR (states, with municipalities in `dtb`) fails the same way.
- Confirmed by: ran (counts); traced (rule).
- Direction: take O4 (c) and generalize it. Condition (c) applies only to members that have at least one `default` child with `admin_level >= k`. Leaves are exempt, so JP, AQ and `FR-CP` pass. Coverage of package levels (BR municipalities at level 2) is checked by the package build that adds them, against its own namespaces.

**S2. `admin_levels(country, subdivision_type)` cannot describe France, Azerbaijan, Iraq or Serbia (high)**
- Affected Scope: REQ-25, REQ-26, `admin_levels`, AT-8.
- Scenario: in France, the ISO type "Metropolitan collectivity with special status" covers `FR-20R` Corse (no parent, region-level) and also `FR-75C` Paris and `FR-69M` Métropole de Lyon (parents `FR-IDF` and `FR-ARA`, department-level). One `(FR, type)` row gives all three the same level.
- Result:
  - If that level is 1, Paris sits at level 1 inside `FR-IDF`, also at level 1, so condition (a) fails.
  - If it is 2, Corse's departments `FR-2A`/`FR-2B` have no level-1 ancestor, so condition (b) fails.
  - AT-8 cannot pass either way.
  - The same split of one `(country, type)` across two ISO depths exists for `(AZ, Rayon)`, `(AZ, Municipality)`, `(IQ, Governorate)` and `(RS, District)`. In the last case, the Kosovo districts `RS-25..29` sit under `RS-KM`.
- Confirmed by: ran.
- Direction: add an override table `admin_level_overrides(id, admin_level, reason)`, curated and applied after the type table. Or key `admin_levels` by `(country, subdivision_type, has_iso_parent)`. AT-8 then also pins `FR-20R` → 1, `FR-75C` → 2 and `FR-69M` → 2.

**S3. The rename/reuse rule of REQ-20 misclassifies a real DATASUS reuse (high)**
- Affected Scope: REQ-20, O23, ADR 0005 correction C0005.6.
- Scenario: DATASUS `CO_REGSAUD 23011` was "11ª Região Sobral" in the 2015 and 2023 bases, and is "5ª RS Sobral - CE" in jun26. Ceará regrouped from 22 regions into 5, so the member municipalities changed. The `default` parent (CE) is the same.
- Result: REQ-20 sees "name differs, parent equal" and classifies it as *renamed*. The id is kept, a `former_name` alias is written, and every frame keyed by `BR-CIR:23011` now silently points at a larger territory. In any flat system whose parent is the state (CIR, MACSUS), a renumbering inside one state always looks like a rename and never as a reuse. Macro `3101` (MG) kept its number while Piumhi moved to `3116`, and the rule does not see that at all.
- Confirmed by: ran (DATASUS snapshots, round 5); traced (rule).
- Direction: for non-ISO areal units, the identity is the member set in the source's link table (C0005.6), and the diff compares member sets. A changed member set means a reuse (`~YYYY`); same members with a new name means a rename. O23 is then answered by the link tables, not by a "declared" flag. Add AT cases with `23011` and with Piumhi/`3101`.

**S4. The one-to-one dual-identity rule misses disputed overlaps (medium; with B3)**
- Affected Scope: REQ-12, REQ-29, O3.
- Scenario:
  - `XK` (Kosovo, user-assigned, a country under `XX`) and `RS-KM` "Kosovo-Metohija" (an ISO subdivision of RS, with 5 districts) describe the same territory.
  - `MA-12` "Dakhla-Oued Ed-Dahab (EH)" and `MA-11` "Laâyoune-Sakia El Hamra (EH-partial)" overlap `EH` Western Sahara, fully and partly.
  - None of these pairs is one-to-one with an ISO 3166-1 code in the sense of REQ-12.
- Result: the `default` partition counts Kosovo twice (under `XX` as `XK`, and under `RS` as `RS-KM`), and Western Sahara one and a half times. Every additive check over `XX` either fails or is silently wrong.
- Confirmed by: ran (pycountry).
- Direction: add an overlay `territorial_overlap(child, other, kind = disputed | partial)` and an additivity rule over `XX`: sum countries only. Add a curated `disputed.csv` with `XK`/`RS-KM` and `EH`/`MA-11`/`MA-12`. Do not alias `RS-KM` to `XK`; that would be a political choice the spine should not make.

**S5. The ISO subdivision type "Country" collides with `region.type = country` (medium)**
- Affected Scope: REQ-3, REQ-25, REQ-34, O15.
- Scenario: `GB-ENG`, `GB-SCT` and `GB-WLS` have ISO type "Country", and so does `NL-SX` (and `NL-AW`/`NL-CW` if they are not aliased).
- Result: if O15 maps the ISO type verbatim, REQ-25 gives England `admin_level` 0, making it a second country inside GB, and REQ-34 would reject such a row from a package.
- Confirmed by: ran.
- Direction: O15 must state that ISO types never map to `country`. `(GB, Country)` maps to `type = constituent_country, admin_level = 1`. `region.type = country` is set only from ISO 3166-1 and the user-assigned list.

**S6. Without O1, common country names do not resolve (medium, must close)**
- Affected Scope: REQ-37, REQ-40, O1.
- Scenario: pycountry names "Russian Federation", "Viet Nam", "Türkiye", "Korea, Republic of", "Iran, Islamic Republic of", "Bolivia, Plurinational State of", "Tanzania, United Republic of", "Syrian Arab Republic", "Venezuela, Bolivarian Republic of", and others. 18 entries contain a comma or carry a `common_name`.
- Result: `code("Russia")`, `code("Vietnam")`, `code("Turkey")`, `code("South Korea")`, `code("Iran")` and `code("Bolivia")` all raise `LookupError`. Fuzzy `search()` is the only way out, which pushes users back to a fuzzy-first habit.
- Confirmed by: ran.
- Direction: O1 option (a): an alias kind `common_name` (amends ADR 0006). Seed it from pycountry `common_name`, plus a curated short list (Russia, Vietnam, Turkey, Syria, Tanzania, Venezuela, Czech Republic, DR Congo, Micronesia, Palestine). Same uniqueness rule as names, with ambiguity raised at lookup.

**S7. Typed segments cannot reach health regions (medium)**
- Affected Scope: REQ-39, ADR 0011.
- Scenario: `code("Brazil/CE/CIR:5ª RS Sobral - CE")`. ADR 0011 declares `municipality → CIR` and `municipality → MACSUS` partitions. In both, CIR and MACSUS regions are parents, never children.
- Result: REQ-39 searches "descendants of P through a partition in which regions of that namespace appear as children", so no CIR is ever found.
- Confirmed by: traced.
- Direction: every package region must be a child, in some partition, of a spine region or of a region reachable from the spine. For CIR and MACSUS that means a `CIR → UF` and a `MACSUS → UF` edge. The package build checks this reachability.

**S8. `edge_changes` cannot replay the hierarchy at a date (medium)**
- Affected Scope: REQ-22, O8, ADR 0011 (deferred temporal edges).
- Scenario: you want the `default` parent of `FR-01` as it was on 2015-06-30.
- Result: the table holds `(child, old_parent, new_parent, spine_version)`. A spine version is not a date: several upstream changes can land in one release, and a release can come months after the change. The relation is implicitly `default` only.
- Confirmed by: traced.
- Direction: add `effective` (date, under the O8 rule) and `relation`. Change the PK to `(child, relation, effective)`.

**S9. The shapes table and the data facts contradict the source facts already accepted for the ADRs (medium)**
- Affected Scope: G2 "Registered shapes", Data facts.
- Result:
  - `BR-MESO`/`BR-MICRO` "retired 2017-12-31" should be 2022-12-31 (C0005.1).
  - `BR-CIR`/`BR-MACSUS` "per `ids.csv`, minted until a source is cited, owner `cnes`" should use the official DATASUS `CO_REGSAUD` (digits{5,5}) and `CO_MACSAUD` (digits{4,4}), owned by the DATASUS territorial provider (C0005.2, C0008.2).
  - `BR-SUBDIST:` (digits{11,11}) is missing (C0005.3).
  - The data facts should add that `BR-MUN6:` aliases come from the code table, never from a computed check digit (9 exceptions, C0005.4).
- Confirmed by: ran (round 5).
- Direction: apply the corrections when Architecture's ADR pass lands. The rest of the data facts check out (see the end of this comment).

**S10. Legacy forms still match G1 (low)**
- Affected Scope: REQ-1, REQ-17.
- Scenario and result: `BR-1`..`BR-5` (the 0.x macro-regions) match `iso3166_2`, and `BR-SUS:3101` (the 0.x alphabetical SUS id) matches `system_id`. REQ-2 keeps the first harmless. The second becomes a silent wrong answer the day any provider registers a `BR-SUS` namespace.
- Confirmed by: ran.
- Direction: add a tombstone list of system tags that may never be registered, starting with `SUS`. `code("BR-SUS:3101")` raises "0.x SUS id, not portable" instead of "unregistered system".

**S11. `former_codes` cannot express a split (low)**
- Affected Scope: `former_codes` (PK `old_code`), REQ-14.
- Scenario: an ISO subdivision is split into two new codes, and neither keeps the old one.
- Result: one `old_code` can have only one `new_code`, and a `former_code` alias resolves one-to-one. A split cannot be recorded without lying about one half.
- Confirmed by: traced.
- Direction: allow several rows per `old_code`. `code(old)` then raises `AmbiguousRegion` listing the successors, the same treatment as O11 `successor`.

**S12. Acceptance-test precision (low)**
- AT-2: the hint must list `MICRO`, a retired system. REQ-38 should say the hint covers retired regions, while answers never return them.
- AT-12: the fixture `BR-MUN:1234567` under `BR-PI` contradicts the UF prefix (12 is Acre). If the build validates that only the UF is a prefix, which it should, the test fails for the wrong reason. Use a code with prefix 22. AT-12 also exercises a package namespace while REQ-20 is written for the spine build: state that the diff applies to package builds too.
- AT-15: `code("BR-MESO:5301") != code("BR-RGINT:5301")` does not pin outputs. Assert `== "BR-MESO:5301"` and `== "BR-RGINT:5301"`.
- AT-8 cannot be written until S2 and O3/O4 are settled. Once they are, add the Corse, Paris and Lyon levels from S2.
- REQ-2 says only `iso3166_2_dual` and `former_code` aliases take the bare form, but a `successor` alias holds a retired id, which can be a bare ISO 3166-2 code. Reword it.

### Positions on B1, B2 and B3

- **B1 (alias ownership).** O12 option (b), as in C0005.5:
  - The spine owns identity aliases: `former_code`, `iso3166_2_dual`, `successor`, `former_name` and `common_name` for spine regions, and `legacy_0x` for spine ids.
  - A package may ship `_mundi_aliases` only for strings in its own alias-only namespaces (`BR-MUN6:`, kind `alternate_code`) and `legacy_0x` rows whose target is in its own namespaces (`BR-5300108` → `BR-MUN:5300108`).
  - Package alias targets are checked by the package build. The spine never references package ids, so the spine orphan check needs no deferral.
- **B2 (Africa, Antarctica).** O2 option (b): M49 areas resolve by code only (`002`, `XX-M49:002`), never by name. That removes Africa, Asia, Europe and Oceania from the clash. For Antarctica (`AQ` country vs `XAN` continent), keep the `AmbiguousRegion` with candidates `["AQ", "XAN"]`, because they are different entities (`XAN` also contains BV, HM, GS and TF per the 0.x table). No precedence by spine type: that is the type-preference rule ADR 0010 rejected, and this one tie does not justify it.
- **B3 (dual-identity scope, Clipperton).**
  - O3 option (a): every one-to-one pair in the pinned ISO data becomes a dual identity. That covers the ten pairs plus `MP`, `UM`, `AX`/`FI-01` and the 12 French overseas entities. Option (b) leaves MP, UM and the French overseas entities counted twice in the world total, which is the N1 bug again.
  - France's `default` subtree then holds metropolitan France plus `FR-CP` Clipperton, with the overseas entities linked through `sovereignty`. This matches how WPP and the World Bank list them as separate areas (unverified for each one; check in M2).
  - Not one-to-one cases (`NO-21`/`NO-22` vs `SJ`, `NL-BQ1..3` vs `BQ`) become aggregates: `SJ` gets `default` children `NO-21` and `NO-22`? No: they keep their ISO parents, and a `composed_of` overlay records the relation. They are listed in `dual_identities.csv` with `kind = composite`.
  - For Clipperton, use O4 option (c), generalized as in S1, so `(FR, 2)` needs no `partial_levels` row and the check keeps its value for the rest of France.
  - If Architecture's rule differs on (a) or on (c), I ask for a vote: my vote is (a) plus (c), and my reason is that (b) reintroduces N1 double counting.

### Open points: must close before M1 implementation

- **O1** (S6): alternate names.
- **O2** (B2).
- **O3, O4** (B3, S1): these settle AT-8.
- **O7**: the `valid_to` bound. It changes the meso/micro date and the fill rule.
- **O8**: the dates written by the diff. S8 depends on it.
- **O12** (B1).
- **O13**: the namespace registry. REQ-39 error messages need it.
- **O14**: `admin_level` of package regions. It is part of the spine schema, so changing it later is a breaking change.
- **O15** (S5): type vocabulary.
- **O16**: confirm the reading REQ-38 already uses.
- **O17**: case of codes. `code("br")` is in every 0.x notebook.
- **O20**: error classes. They are public API.
- **O21**: baseline. The first release needs a defined "previous release" (an empty baseline plus the 121 pycountry 24.6.1→26.2.16 renames seeded as `former_name`, or not).

**Can wait** (each can be added compatibly, or is needed only from M3 on):
- O5 (a name).
- O6 (the M49 relation: adding a relation is compatible; needed by M2).
- O9 and O10 (bare ISO reuse, same-year double reuse: rare, handle when they happen).
- O11 (`successor` following: `code()` returning the retired id is safe for the alpha).
- O18, O19 and O22.
- O23 is answered by S3, and is needed in M3.

### Attacks that found nothing

- G1's regex accepts all 5046 ISO 3166-2 codes and all 31 ISO 3166-3 codes in pycountry 26.2.16. It also accepts `GB-ENG`, `JP-13`, `FR-6AE`, `XX-M49:419`, `BR-MUN:5300108`, `BR-MUN6:530010`, `BR-SUBDIST:43004060506`, `BR-MUN:1234567~2031`, `XX-WESP:LDC` and `XK`. It rejects every AT-17 negative, plus `AU-X02~` and `BR-110001`.
- Data facts verified against the IBGE API:
  - the five "Bom Jesus" municipalities and district `220190305`;
  - the "Campo Grande" districts `350950235` (Campinas) and `355030816` (São Paulo);
  - exactly three regions named "Brasília" (micro `53001`, municipality `5300108`, district `530010805`), which supports AT-2's hint;
  - 63 six-digit municipality prefixes equal to immediate-region codes;
  - the `FR-67` → `FR-6AE` → `FR-GES` chain.
- GB's ISO structure works with type-keyed levels: `Country` and `Province` at level 1, and the seven depth-2 types partition England, Scotland, Wales and Northern Ireland. S5 still applies to the type name.
- US is consistent under O3 (a): 50 states plus DC at level 1, with the six outlying areas as duals.

---
by: breaker

Erratum to the Breaker round 7 review, B3 position, composite cases: the sentence with a question mark reads, cleanly: NO-21/NO-22 keep their ISO parent NO and NL-BQ1..3 keep NL; a `composed_of` overlay links SJ to NO-21 and NO-22 and BQ to NL-BQ1..3; these rows go in `dual_identities.csv` with `kind = composite`, and additivity over XX counts the ISO 3166-1 side only.

---
by: breaker

## Breaker round 9: confirmation pass on the revised spec

"Ran" means executed against pycountry 26.2.16, against the DATASUS Base Territorial 2023 and jun26 link tables (scratch copies from round 5), or with the round 5 pycountry 24.6.1 vs 26.2.16 diff.

Verdict: **accept with corrections** (C9.1–C9.6 below). Every S-finding is fixed, and every closed open point is testable. Two of the new rules create counterexamples that need a rule change: member-set identity has no threshold (C9.1), and the leaf exemption hides real coverage gaps (C9.2). One "can wait" point from my round 7 has to close now, because an M1 acceptance criterion depends on it (C9.3).

### S-findings

| | Status | Where |
|---|---|---|
| S1 | fixed | REQ-26 (c), AT-22. See C9.2 for the side effect. |
| S2 | fixed | REQ-52 (25 overrides), AT-23. See C9.4 for drift. |
| S3 | fixed as asked, but my direction was too strict | REQ-49, AT-28, AT-29. See C9.1. |
| S4 | fixed | REQ-54, AT-24. See C9.5. |
| S5 | fixed | REQ-53, AT-25. |
| S6 | fixed | REQ-47, AT-26. |
| S7 | fixed | REQ-55, AT-27. |
| S8 | fixed | REQ-22, `edge_changes` with `relation`, `effective` and `date_precision`. |
| S9 | fixed | Shapes table: meso/micro `2023-01-01`, CIR/MACSUS official DATASUS codes owned by `susterr`, `BR-SUBDIST` added. |
| S10 | fixed | REQ-43, AT-30. |
| S11 | fixed | REQ-45, AT-31. |
| S12 | fixed | AT-2 now excludes retired `MICRO`, which is consistent with REQ-38; AT-12 uses `2299998` under PI; AT-15 pinned; REQ-2 reworded. |

### Closed open points

All are testable. Each has a rule plus an AT, or a direct assertion:
- O1: REQ-47 and AT-26.
- O2: REQ-57 and AT-21.
- O3: REQ-12, 25 pairs.
- O4: REQ-26 and AT-22.
- O7: REQ-18 and AT-35.
- O8: REQ-50, fixture-testable through `date_precision`.
- O12: REQ-46 and AT-38.
- O13: REQ-44 and AT-33.
- O14: REQ-56 and AT-37.
- O15: REQ-53 (109 ISO types in one file) and AT-25.
- O16: REQ-38.
- O17: REQ-59 and AT-32.
- O20: REQ-60 and AT-33.
- O21: REQ-51 and AT-36. I confirmed `CY-05` is "Baf" in 24.6.1 and "Pafos" in 26.2.16.

The one untestable sentence is the process rule in REQ-12 ("reviewed against the ISO 3166-1 remarks"). That is acceptable.

### Corrections

**C9.1 (high). Member-set identity without a threshold turns every municipality transfer into a new id**
- Affected Scope: REQ-49, AT-29, ADR 0005, ADR 0013 M3.
- Scenario: compare the DATASUS link tables of 2023 and jun26.
- Result:
  - 33 health regions present in both changed their member set. 27 of them changed by only 1 or 2 municipalities (for example `15004` lost one, `22006` gained two).
  - For macro-regions, 16 changed and 13 of those by 1 or 2.
  - Under REQ-49, each of these is a reuse that needs a `~YYYY` id and retires the old one. That is about 40 id changes in three years, both sides of every transfer, for units users see as the same region.
  - `3101` (MG Sul, well over a hundred municipalities) losing Piumhi is exactly such a case, and AT-29 makes it a reuse. My S3 direction caused this: I named Piumhi as a reuse example, and that was wrong. `23011` (Ceará regrouped from 22 regions to 5) is a real reuse.
- Confirmed by: ran.
- Direction: the identity rule gets a threshold. Same entity when at least 90% of the previous members remain and the new set is at most 10% larger (or Jaccard >= 0.8; pick one and state it). A same-entity membership change writes `edge_changes` rows for the moved municipalities, on the `municipality → CIR` / `municipality → MACSUS` relation, not on the region. REQ-22 currently writes only `relation = default`: extend it to every partition that the diff covers. AT-29 flips: Piumhi moving from `3101` to `3116` gives one `edge_changes` row for Piumhi, and both macro ids stay. AT-28 stays a reuse.

**C9.2 (medium). The leaf exemption passes partitions that do not cover the country**
- Affected Scope: REQ-26 (c), AT-22, `regions(admin_level=k)`, additivity and fill over levels.
- Scenario: in pycountry 26.2.16, 12 countries have top-level subdivisions with ISO children next to top-level leaves:
  - `BE-BRU` beside Flanders and Wallonia;
  - `IT-23` Aosta Valley;
  - `CZ-10` Prague;
  - `ES-CE` and `ES-ML`;
  - `PH-00` NCR;
  - `FJ-R`, `GN-C`, `GW-BS`;
  - in FR, `FR-CP`, plus the overseas entities, which are duals now;
  - in AZ, IQ and RS, every region outside the overridden autonomous units.
- Result: L(BE,2) is the 10 provinces and passes, yet it does not contain Brussels. `regions(admin_level=2, country="BE")` summed is Belgium minus about 1.2M people, and L(AZ,2) is Naxçıvan only. Nothing tells the user.
- Confirmed by: ran.
- Direction: the build writes a derived table `level_coverage(country, admin_level, leaf_id)` listing every exempted leaf that is needed to cover C at level k. `regions(admin_level=k, country=C, cover=True)` returns L(C,k) plus those leaves, which is a real partition. Additivity and `sum_children` over a level use the covered set. AT-22 adds `BE-BRU` in `level_coverage` for `(BE, 2)` and `IT-23` for `(IT, 2)`.

**C9.3 (medium). O6 (the M49 relation) must close now**
- Affected Scope: REQ-28, issue `spine-data-build-...`, REQ-29.
- Result: the M1 spine issue's acceptance criterion says "every M49 area and continent has children". Under REQ-29, countries are `default` children of `XX` only, and the M49 relation is still undecided, so M49 areas have no children and the criterion cannot pass.
- Direction: decide O6 now. One `m49` partition (each country under exactly one M49 intermediate region or sub-region, sub-regions under regions, regions under `XX-M49:001`) works: M49 is a true tree, and Cyprus is only in Western Asia. Add an AT, for example `XX-M49:002` has `XX-M49:015` among its children, and `BR` is under `XX-M49:005`.

**C9.4 (low). Overrides can go stale on a spine refresh**
- Affected Scope: REQ-52.
- Scenario: a later iso-codes release reparents one of the 25 overridden ids, or changes its type (for example `RS-25` moved out of `RS-KM`).
- Result: the override still applies because the id still exists, so the level silently stays 2. New children are caught by REQ-26 (a); changed ones are not.
- Direction: each override row also records the expected `subdivision_type` and ISO parent, and the build fails when upstream differs. That forces a review.

**C9.5 (low). The overlap warning can hide a real double count**
- Affected Scope: REQ-54, last bullet.
- Scenario: a provider ships `RS` including Kosovo and also ships `XK` (both at `admin_level` 0).
- Result: XX additivity sums level 0, so Kosovo counts twice, and the check only warns. Warnings are not read in CI.
- Direction: when both sides of a `disputed` overlap carry values and the column does not declare its territory basis, the build fails. The column fixes it by declaring `territory_basis` for disputed areas in `schema.toml`.

**C9.6 (low). Countries under `XX` change two 0.x idioms, and historic fills can double count**
- Affected Scope: REQ-29, REQ-18.
- Results:
  - `region("BR").parent` is `XX` (0.x and the old test say `XSA`), and `regions(parent_id="XSA")` silently returns an empty set. Make the `parent_id` filter with a continent id raise a hint ("continents are the `continent` overlay; use `continent=`"), and list the change in the README breaking changes.
  - Withdrawn countries are also `default` children of `XX`, and current countries have NA `valid_from`. For a reference date before 1993, `CSHH`, `CZ` and `SK` are all valid. A `sum_children(default)` fill on `XX` would count Czechoslovakia twice whenever any provider carries `CSHH` values. Fill over `default` must exclude `withdrawn_country` unless the column declares `territory_basis = as_reported`.

### Attacks on the new rules that found nothing

- `common_names.csv` and pycountry common or official names do not collide between countries. Their only clashes are with subdivision names (Georgia, Niger, Mali, Luxembourg, Puerto Rico, ...), which REQ-37 excludes from single-name resolution.
- The `CONTINENT` head exception is consistent: `code_systems.system` allows it explicitly, `head_only` keeps it out of ids, and REQ-59 detects it by name.
- REQ-59 upper-casing does not capture names: no country, common or continent name of 2 to 4 letters equals an ISO 3166-3 code or an alpha-3 code once upper-cased (`code("chad") == "TD"` stays a name).
- The 25 overrides add up (2 FR, 8 AZ, 3 IQ, 12 RS).

---
by: Architecture

Architecture draft for the committee (round 11, ADR 0011 amended for D3): new rule after REQ-56, numbered REQ-63 (next free number): '63. REQ-63. Across the installed data packages, at most one code system has a given (scope, admin_level) with admin_level 1 or 2. When two or more enabled packages declare such a system, the import check disables every package involved and providers() names the other packages in the reason, as for a namespace overlap (REQ-8); the spine is never disabled. mundi.verify() runs the REQ-26 check over the union of the regions of all enabled providers. (ADR 0011, round 11 D3)'. New acceptance test: 'AT-43 (REQ-63). Given two fixture packages that each declare a system with scope BR and admin_level 2, both are disabled at import with a reason naming the other, and the spine stays enabled; with one of them uninstalled, the other loads. Given two packages whose BR level-2 regions overlap but whose systems declare different levels, verify() reports the REQ-26 double coverage.' Conformance: mundi/_providers.py (import check), mundi/verify.py (verify).

---
by: Architecture

Architecture wording for D4 (round 11, unanimous), for the coordinator to apply: (1) REQ-26, replace the sentence starting 'The exemption does not make L(C, k) cover C' with: 'The exemption does not make L(C, k) cover C. For every country C and k in {1, 2}, the build writes the derived table level_coverage(country, admin_level, leaf_id) listing every current region of C with admin_level < k (C itself included) that has no descendant in L(C, k), so that L(C, k) plus those leaves partitions C: (BE, 2, BE-BRU), (IT, 2, IT-23), the 47 prefectures for (JP, 2), and (AQ, 1, AQ) and (AQ, 2, AQ) for a country without subdivisions.' AT-22 gains: 'level_coverage has the 47 JP prefectures at level 2 and (AQ, 1, AQ), (AQ, 2, AQ).' (2) REQ-54, last bullet, after 'carry values in a column': 'that is, both sides have a non-NA value in the same column for the same value of the remaining primary-key columns (for example year), whatever their _source or _ref; every non-key Int64 or Float64 column is checked, whatever its fill_policy.' (3) New rule REQ-64: '64. REQ-64. A current region (valid_to null) whose parent in a partition relation is a retired region fails the build; the release that retires a parent gives its current children a current parent in the same release (REQ-20). (round 11 D4)' with 'AT-44 (REQ-64). Given a fixture where BR-CIR:2 is current and its only CIR-partition parent BR-CIR:1 has valid_to set, the build fails naming BR-CIR:2 (rule retired_parent).'

---
by: Architecture

Architecture wording, committee round 12 (fixes the Breaker's spec contradictions; D6-D8 wording depends on the votes and is marked):
(1) AT-24, replace the last sentence ('Given a fixture column with values for XK and for RS, the additivity check over XX warns and does not fail; with the column's metadata declaring the side, it does not warn.') with: 'Given a fixture column with values for XK and for RS in the same year and no overlap_basis, the build fails naming XK and RS-KM (as AT-41); with overlap_basis declared it passes.'
(2) AT-29, replace the whole test with: 'AT-29 (REQ-49, REQ-22). With susterr fixtures built from the DATASUS releases 2025-10 and 2026-02: BR-MUN:3163904 (São Pedro da União) moves from health region 31002 (Guaxupé) to 31092 (Passos); both keep their names and parent, with member-set Jaccard 0.875 and 0.900, and macro 3116 is unchanged. The build succeeds, both ids stay, and edge_changes has exactly one row (child = BR-MUN:3163904, relation = the municipality → CIR relation, old_parent = BR-CIR:31002, new_parent = BR-CIR:31092). The 2024 reorganization of the MG Sul macro-region (3101 keeps 50 of 154 municipalities, Jaccard 0.32) fails the build until ids.csv has BR-MACSUS:3101~2024 (ADR 0013 round 11 D5).' [If D6 (a) passes, add: 'BR-CIR:31030 (Formiga, 8 municipalities) swapping one municipality with name and parent unchanged keeps its id (REQ-49 small-region clause).']
(3) D7 if Architecture's position wins: Tables, remove the region.name_key row and 'region.name_key' from the derived list; REQ-40 step (3) reads 'equality of name_key(x) with name_key(name), where name_key is computed by the installed core (NFKD, ...)'; add 'name_key is never stored in a data file. Its transliteration table is part of the core's contract and changes only in a core major.' Also Tables: region.parent_id moves from 'derived' to 'generated and committed' (the build checks it equals the default parent).
(4) D6 if (a) passes, REQ-49 gains: 'A region keeps its identity when the Jaccard index of its member sets is at least 0.8 (inclusive), or when its name (casefold NFC) and its parent are unchanged and the symmetric difference of the member sets has at most 2 municipalities.'
(5) D8 if per-universe uniqueness passes: ADR 0009 and the spec gain 'Within one provider a column name is unique per universe (region, historic); the same name may exist once in each. <provider>.<column> reads the region-universe column unless the call selects the historic universe (the year argument of the historic API, decided before M2).'

---
by: Coordinator

Amendment of REQ-53 and REQ-55 for `wup` (accepted RFC on the cities of the World Urbanization Prospects, 2026-12-17).

- REQ-53: `city` joins the types of package regions.
- REQ-55: regions of type `city` (`XX-WUP:`) are exempt from the partition too, because a city lies inside a country without covering it together with its siblings. Each city needs exactly one edge, in an overlay of the owning package (`wup_country`, city to country), to a current region of type `country`. A city with none, with two, or whose parent is not a current country fails the build (rule `city_country` of the validator).
