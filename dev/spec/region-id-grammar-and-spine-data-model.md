---
type: spec
status: draft
tags: [phase-1, m1, spine, ids]
relatedTo: [0005-region-id-grammar-and-stability-code-system-tags-append-only-ids-retire-never-delete, 0006-mundi-spine-is-its-own-distribution-with-its-own-version, 0011-hierarchies-admin-levels-and-build-time-fill-policies, phase-1-structure-of-the-mundi-monorepo]
created: 2026-11-07
creator: claude
---

# Region id grammar and spine data model

# Region id grammar and spine data model

This contract fixes the grammar of region ids, the namespaces and code-system registry, the tables of the `mundi-spine` distribution (provider id `mundi`), the checks the spine build runs against the previous release, and the rules of `mundi.code()` that depend on the spine. Writers: the spine build in `mundi-build` and the maintainers who edit the curated spine tables. Readers: the core resolver (`mundi.code()`, `regions()`), every data package build (namespace, orphan and alias checks), and `mundi.verify()`.

Final text of the decisions: ADR 0005 (ids), 0006 (spine distribution), 0011 (hierarchies and admin levels), with 0004 (committed CSV), 0007 (package contract, dtypes, `_prov`) and 0010 (`code()`). Breaker findings covered: F1, F10, F16, N1, N2, N3, N8, N9, B7, B8, B9, B10. ISO facts below were checked against pycountry 26.2.16; IBGE facts against `servicodados.ibge.gov.br/api/v1/localidades` on 2026-11-07. Anything not checked is marked "unverified".

## Example

An excerpt of the committed spine tables (CSV codec of ADR 0004, NA token `\N`). The `type` values are illustrative until O15 is settled.

`region.csv`:

```
id,name,type,subtype,subdivision_type,country_id,admin_level,short_code,long_code,numeric_code,valid_from,valid_to,_prov
FR,France,country,\N,\N,FR,0,FR,FRA,250,\N,\N,1
FR-67,Bas-Rhin,department,\N,Metropolitan department,FR,2,67,\N,\N,\N,\N,1
FR-6AE,Alsace,collectivity,\N,European collectivity,FR,\N,6AE,\N,\N,\N,\N,1
FR-GES,Grand-Est,region,\N,Metropolitan region,FR,1,GES,\N,\N,\N,\N,1
PR,Puerto Rico,country,\N,\N,PR,0,PR,PRI,630,\N,\N,1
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
FR-GES,FR,default,1
PR,US,sovereignty,1
PR,XX,default,1
```

`aliases.csv`:

```
alias,kind,id,valid_to,source,_prov
IN-OR,former_code,IN-OD,\N,<cited source filled in M1>,3
US-PR,iso3166_2_dual,PR,\N,\N,1
```

`ids.csv`:

```
id,system,key,name,reason,effective,minted_in
XAF,continent,\N,Africa,minted,\N,2026.11.0
XK,user_assigned,XK,Kosovo,user_assigned,\N,2026.11.0
XX,world,\N,World,minted,\N,2026.11.0
```

## Rules

### Region ids

1. REQ-1. Every region id matches the production `region_id` of grammar G1 (below). The core checks it with one compiled regular expression derived from G1. A string that does not match is never an id: `code()` treats it as a code, alias, name or path, and a build that emits it as an id fails. (ADR 0005)
2. REQ-2. The bare form `CC-<suffix>` (production `iso3166_2`) is reserved for ISO 3166-2 codes. A spine region in that form is an ISO 3166-2 code present in the pinned ISO source, or one that was present in an earlier spine release (retired, REQ-18). No namespace, package id, or alias of kind `legacy_0x` uses that form. Aliases of kind `iso3166_2_dual` and `former_code` are the only aliases in that form. (ADR 0005, rev3 S3)
3. REQ-3. An id in the `iso3166_1` form is a current ISO 3166-1 alpha-2 entry of the pinned source, or a member of the closed list of user-assigned codes (REQ-34). `XX` is the world and never a country. (ADR 0005, N11)
4. REQ-4. A withdrawn country has its ISO 3166-3 four-letter code as id (`CSHH`, `CSXX`) and is retired (REQ-17). A withdrawn ISO 3166-1 alpha-2 code that ISO reassigned (`CS`) is not an id. (ADR 0005, F16)
5. REQ-5. Continent ids keep the 0.x form `X` plus two letters and are minted in the spine `ids.csv`: `XAF` Africa, `XAN` Antarctica, `XAS` Asia, `XEU` Europe, `XNA` North America, `XOC` Oceania, `XSA` South America. (ADR 0005; list from `mundi-data/data/XX/region/continents.csv`)
6. REQ-6. Every other code system uses the form `<scope>-<SYSTEM>:<code>[~YYYY]`. `<code>` is the issuing authority's code, verbatim, when the system's registry row cites a source; otherwise it is a row of the owning provider's `ids.csv` (REQ-35). No id is derived from row order, position or alphabetical rank. (ADR 0005, F10)

### Namespaces and code-system registry

7. REQ-7. A namespace is a literal prefix `<scope>-<SYSTEM>:` plus a fixed shape: one character class from the closed set `digits`, `upper`, `upper_digits`, and a length range `min_len..max_len` (grammar G2). The code part of every id in the namespace matches the shape, optionally followed by `~` and four digits. A free regular expression is not a shape. (ADR 0005, rev3 S3, N3)
8. REQ-8. Two namespaces overlap exactly when their prefixes are equal. Each code system is its own namespace, also inside one provider. A registry with two rows of the same prefix fails the spine build; two installed providers that declare the same prefix are disabled at import (ADR 0007). (ADR 0005, rev3 S3)
9. REQ-9. The table `code_systems` (SQLite `_mundi_namespaces`) holds one row per namespace with its owner provider. The spine registers its own namespaces (`XX-M49`). Where first-party package namespaces are registered is O13. (ADR 0005, ADR 0007)
10. REQ-10. A namespace may be alias-only (`alias_only = true`): its strings resolve through `aliases` and never appear as region ids. The 6-digit DATASUS municipality code is such a namespace (`BR-MUN6:`). (rev2 R1, F1)
11. REQ-11. The suffix `~YYYY` appears only in an id that has a row of reason `disambiguation` in the owning `ids.csv` (REQ-20), and `YYYY` equals the year of that row's `effective` date. (ADR 0005, N3)

### Canonical ids and aliases

12. REQ-12. Each entity has exactly one canonical id. When an entity has both an ISO 3166-1 code and an ISO 3166-2 code, the ISO 3166-1 code is canonical, the ISO 3166-2 code is an alias of kind `iso3166_2_dual`, and no region row carries the ISO 3166-2 code. The pairs come from the curated `dual_identities.csv`; it holds at least `PR`/`US-PR`, `HK`/`CN-HK`, `MO`/`CN-MO`, `TW`/`CN-TW`, `AW`/`NL-AW`, `CW`/`NL-CW`, `SX`/`NL-SX`, `GU`/`US-GU`, `VI`/`US-VI`, `AS`/`US-AS` (all ten verified present in pycountry 26.2.16). Whether more pairs join is O3. (ADR 0005, N1, B8)
13. REQ-13. Alias kinds form the closed set below. A build that writes another kind fails.

    | kind | `alias` holds | `id` holds | resolution by `code()` |
    | --- | --- | --- | --- |
    | `successor` | a retired region id | a region that took over its territory | see O11 |
    | `former_code` | an ISO 3166-2 code that was never a spine id (from `former_codes.csv`) | the current region | resolves to `id` |
    | `former_name` | a name the region had in an earlier spine release | the region | matched as a name, step 2 of REQ-40 |
    | `iso3166_2_dual` | the ISO 3166-2 code of a dual entity | the ISO 3166-1 canonical id | resolves to `id` |
    | `legacy_0x` | a 0.x id | the 1.0 id | resolves to `id` |

    (ADR 0006, rev3 O4, N8)
14. REQ-14. An alias string of kind `former_code`, `iso3166_2_dual` or `legacy_0x` is unique across those three kinds and never equals a region id. A `successor` alias equals a retired region id by definition. A `former_name` alias may repeat across regions; ambiguity is resolved at lookup (REQ-40). (ADR 0005)
15. REQ-15. `aliases` only grows. A row of the previous release that is missing or changed fails the build, except that `valid_to` may go from NA to a date. (ADR 0006)
16. REQ-16. `former_codes.csv` is curated by hand. Every row has a non-empty `source` citing an ISO 3166 newsletter or an OBP change-log entry. The first release holds at least `IN-OR`→`IN-OD`, `IN-UT`→`IN-UK`, `IN-CT`→`IN-CG`, `IN-TG`→`IN-TS`, `ZA-GT`→`ZA-GP`, `ZA-NL`→`ZA-KZN` (old codes absent and new codes present in pycountry 26.2.16, verified; citations unverified, to be filled in M1). `old_code` is never a region id; `new_code` is. The build turns each row into one `former_code` alias. Data packages map former codes through this table and ship no `former_code` aliases of their own. (ADR 0005, B10)
17. REQ-17. A `legacy_0x` alias exists only where the 0.x id maps one-to-one to a 1.0 id. The alphabetical `BR-SUS:<uf><nn>` ids get no alias. A 0.x id in the bare `CC-<suffix>` form that is not an ISO 3166-2 code (such as 0.x `BR-1`) gets no alias (REQ-2). (ADR 0005, F10)

### Validity

18. REQ-18. `region` has nullable `valid_from` and `valid_to` dates. NA `valid_from` means valid since before the data; NA `valid_to` means still valid. When both are set, `valid_from < valid_to`. Whether `valid_to` is inclusive or exclusive is O7. (ADR 0005, F16)
19. REQ-19. Never delete. Every region id present in the previous spine release is present in the new one. Name resolution, untyped path resolution and default `regions()` see only regions valid at today's date; an explicit id (REQ-36 step 1) reaches a retired region. (ADR 0005, rev2 R4, N9)

### Build diff against the previous release

20. REQ-20. The spine build compares the regions it extracts from upstream with the committed tables of the previous release, per id, and acts as follows. Each case is checked independently; one region falls in exactly one row.

    | case | condition | action |
    | --- | --- | --- |
    | removed | id in previous release, absent upstream | keep the row; set `valid_to` (date: O8) |
    | added | id absent from previous release | new row; `valid_from` per O8 |
    | renamed | same id, name differs, `default` parent equal | new name in `region.name`; old name becomes a `former_name` alias (REQ-21) |
    | reparented | same id, name equal, `default` parent differs | update the edge; write an `edge_changes` row (REQ-22) |
    | reused | same id, name differs and `default` parent differs; or the source declares a territory change (O23) | build fails, naming the id and both entities, until resolved (below) |
    | revived | id retired in previous release, present upstream again | build fails (O22) |

    A reuse is resolved by adding an `ids.csv` row of reason `disambiguation` with `key` = the authority code and an `effective` date. The new entity gets the id `<prefix><code>~<year of effective>` with `valid_from = effective`; the old entity keeps the verbatim id with `valid_to = effective`. Reuse of a bare ISO 3166-2 code has no resolution under G1 (O9). (ADR 0005, N3, N8, N9)
21. REQ-21. A rename writes one `former_name` alias row (`alias` = old name, `id` = the region, `valid_to` = the date of the change per O8). Names are append-only like ids. (N8)
22. REQ-22. A changed `default` parent writes one `edge_changes` row `(child, old_parent, new_parent, spine_version)`. A region that gains its first `default` parent or loses its last one also writes a row, with NA on the missing side. (ADR 0005, ADR 0006, N9)
23. REQ-23. `ids.csv` only grows. A row of the previous release that is removed or changed in any column fails the build. (ADR 0005, F10)
24. REQ-24. The previous release is read from committed CSV at a pinned version, never from an installed database (ADR 0007, hermetic builds). How the build locates it, and what the first release diffs against, is O21.

### Hierarchy, relations and admin levels

25. REQ-25. `admin_level` is 0 for a region of type country, and for an ISO 3166-2 region it is the value of the `admin_levels` row keyed by `(country_id, subdivision_type)`. An ISO 3166-2 region whose pair has no `admin_levels` row fails the build. `admin_level` is NA for every other region (world, continents, M49 areas, and subdivision types mapped to NA). The column `level` does not exist. How package regions get `admin_level` is O14. (ADR 0011, N2, F11)
26. REQ-26. For each country C and level k in {1, 2}, the set L(C, k) of current regions with `country_id = C` and `admin_level = k` partitions C, unless `partial_levels` has a row `(C, k)`. L(C, k) partitions C when (a) no member is a `default` ancestor of another member, and (b) every current region R with `country_id = C`, `admin_level >= k` and no `default` child has exactly one member of L(C, k) among R and its `default` ancestors, and (c) every member of L(C, k-1) (C itself for k = 1) has at least one member of L(C, k) among itself and its `default` descendants. A failure fails the build and lists the uncovered or double-covered regions. (ADR 0011, N2)
27. REQ-27. `type` and `subtype` are `category` columns whose levels are declared in `region.schema.toml`. A value outside the levels fails the build. The level lists are O15. (ADR 0011, F11)
28. REQ-28. Every relation that appears in `relation` has exactly one row in `relations` declaring it `partition` or `overlay`. The spine declares at least `default` (partition), `continent` (overlay) and `sovereignty` (overlay), plus the overlay for NA-level ISO subdivisions (provisional name `subdivision_overlay`, O5) and the M49 relation (O6). (ADR 0011, F12)
29. REQ-29. `default` holds exactly the administrative partition: `XX` is its only root; every current or withdrawn country, including `XK` and the canonical ids of dual entities, has `default` parent `XX`; an ISO 3166-2 region with non-NA `admin_level` has as `default` parent its nearest ISO ancestor with non-NA `admin_level`, or its country. Continents, M49 areas and NA-level ISO subdivisions have no `default` edge. An ISO parent link that skips an NA-level region is also written to `subdivision_overlay` (child to the NA-level region, and the NA-level region to its own nearest non-NA ancestor). (ADR 0011, N1, N2)
30. REQ-30. In a `partition` relation each child has at most one parent. In `default` every region except `XX`, continents, M49 areas and NA-level ISO subdivisions has exactly one parent. No relation has a cycle. Every endpoint is a region id. (ADR 0007, ADR 0011)
31. REQ-31. `continent` is complete: every current country has one row per continent it belongs to, the primary one included. Russia has rows to `XEU` and `XAS`. A current country without a `continent` row fails the build. (ADR 0011, F12, F3)
32. REQ-32. `sovereignty` has exactly one row per `iso3166_2_dual` alias: child = the canonical id, parent = the country whose code prefixes the alias (`PR`→`US` for `US-PR`), and no other rows. (ADR 0011, N1)
33. REQ-33. The relation kind in `relations` is what the core and `mundi-build` read to refuse aggregating an additive column over an overlay and to refuse `sum_children` over an overlay. (ADR 0011)

### User-assigned codes

34. REQ-34. Non-ISO entities with user-assigned codes form a closed list in the spine, held as `ids.csv` rows of reason `user_assigned`. The first release holds `XK` (Kosovo; absent from pycountry 26.2.16, verified). The list changes only by spine release. A data package build fails if it emits a region of type country, or any id in the `iso3166_1`, `iso3166_2` or `iso3166_3` form that the spine does not hold. (ADR 0005, N11)

### Minting: ids.csv

35. REQ-35. Each provider that mints ids keeps a committed `ids.csv` (format in Tables). A minted id is assigned once, by appending a row, and the id is never derived from the position of the row. In the spine it holds `XX`, the continents, the user-assigned list, and every `~YYYY` disambiguation of a spine namespace. `(system, key)` is unique among rows of reason `minted`. (ADR 0005, F10, N4)

### `code()` resolution

36. REQ-36. A query without `/` is resolved in this order, and the first step that matches returns:
    1. a region id, exact and case-sensitive (retired ids included);
    2. an alias of kind `former_code`, `iso3166_2_dual` or `legacy_0x` (exact);
    3. an ISO 3166-1 alpha-3 code (`long_code`);
    4. a three-digit numeric code: the ISO 3166-1 numeric code of a country first (`010` is `AQ`), otherwise an M49 area code;
    5. a name, per REQ-37 and REQ-40.
    Case folding of codes is O17. (ADR 0010)
37. REQ-37. A single untyped name resolves only among the world, the continents, the M49 areas and the countries (canonical ids, user-assigned included), and the `former_name` aliases of those. It never resolves to a subdivision, so a spine refresh that adds a subdivision named like a country does not change the answer. Name clashes between continents, M49 areas and countries are O2. (ADR 0010, B7)
38. REQ-38. A query with `/` is a path (grammar G3). The head resolves as REQ-36 restricted to the world, continents, M49 areas and countries. An untyped segment S after segment P resolves among the current regions that (a) have an ISO 3166-2 code, as id or as `iso3166_2_dual` alias, and (b) are reachable from P through `default`, `subdivision_overlay` or `sovereignty` edges; S matches the ISO 3166-2 suffix (the part after `CC-`, case-sensitive) or the name (REQ-40). If no such region matches, `code()` raises a `LookupError` whose message lists the code systems in which a region named S exists among the descendants of P, across installed providers. The reading of "under the previous segment" taken here is O16. (ADR 0010, B8, B9)
39. REQ-39. A typed segment `SYSTEM:name` after segment P resolves among the current regions of namespace `<scope>-SYSTEM:` (scope = the country of the path, else `XX`) that are descendants of P through a single `partition` relation in which regions of that namespace appear as children. Typed segments may appear at any depth, middle segments included. A `SYSTEM` that is registered to a provider that is not installed raises an error naming the distribution to install; an unregistered `SYSTEM` raises a `LookupError` saying so. (ADR 0010, B9)
40. REQ-40. A name matches in three steps, and the first step that yields any candidate decides: (1) equality of `casefold(NFC(x))` with the region name, accent-sensitive; (2) equality with a `former_name` alias; (3) equality of `name_key(x)` with the region's `name_key` (NFKD, combining marks removed, then the transliteration table `ł→l ø→o đ→d æ→ae œ→oe ß→ss þ→th ı→i`). One candidate returns its id. More than one raises `AmbiguousRegion`, a subclass of `LookupError`, whose `candidates` attribute lists the candidate ids in ascending order. (ADR 0010, rev3 S6, F2)
41. REQ-41. `code()` always returns a canonical id: every route to a dual entity gives its ISO 3166-1 code. Untyped answers depend only on the installed spine, never on installed data packages. Name and untyped-path answers never return a retired region. (ADR 0010, B7, B8)
42. REQ-42. `code()` never calls `search()`, never matches a substring or prefix of a name, and has no type-preference order. (ADR 0010, F2, B15)

### Grammar

G1, region id (ISO 14977 EBNF; `upper` = `A`..`Z`, `digit` = `0`..`9`):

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
```

The equivalent regular expression, used by REQ-1:

```
^(?:XX|[A-Z]{2}|[A-Z]{2}-[A-Z0-9]{1,3}|[A-Z]{4}|X[A-Z]{2}|(?:[A-Z]{2})-[A-Z][A-Z0-9]{1,7}:[A-Z0-9]+(?:~[0-9]{4})?)$
```

The productions overlap only in shape (`XX` and `XK` match `iso3166_1`; `XAF` matches `continent`); membership in the spine decides which entity an id is.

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

Registered shapes (Brazilian lengths verified, see Data facts):

| prefix | shape | owner | note |
| --- | --- | --- | --- |
| `XX-M49:` | digits{3,3} | `mundi` | M49 areas that are not countries |
| `BR-RGN:` | digits{1,1} | `dtb` | macro-region: N=1, NE=2, SE=3, S=4, CO=5 |
| `BR-MESO:` | digits{4,4} | `dtb` | retired 2017-12-31 |
| `BR-MICRO:` | digits{5,5} | `dtb` | retired 2017-12-31 |
| `BR-RGINT:` | digits{4,4} | `dtb` | same length as MESO, own tag |
| `BR-RGI:` | digits{6,6} | `dtb` | |
| `BR-MUN:` | digits{7,7} | `dtb` | |
| `BR-MUN6:` | digits{6,6} | `dtb` or spine (O12) | alias-only |
| `BR-DIST:` | digits{9,9} | `dtb` | |
| `BR-CIR:`, `BR-MACSUS:` | per `ids.csv` | `cnes` | minted until a source is cited (N4) |
| `XX-WESP:` | upper{2,8} (unverified) | `wesp` | |

G3, `code()` path:

```ebnf
path         = head , { "/" , segment } ;
head         = token ;                     (* id, ISO alpha-2/alpha-3/numeric, M49, alias, or name of world, continent, M49 area, country *)
segment      = typed | untyped ;
typed        = system , ":" , token ;      (* system as in G1 *)
untyped      = token ;                     (* ISO 3166-2 suffix or name; may not start with system ":" *)
token        = token_char , { token_char } ;
token_char   = ? any Unicode character except "/" ? ;
```

A segment is typed when it starts with a string matching `system` followed by `:`; otherwise it is untyped (so `Foo: Bar` is untyped). Names that contain `/`, surrounding whitespace and empty segments are O19.

### Tables

Storage per ADR 0004: each committed table is `<table>.schema.toml` plus a UTF-8, NFC, LF, primary-key-sorted CSV under `packages/mundi-spine/data/`. Three classes:

- curated: edited by hand, reviewed in diffs, append-only where stated: `ids.csv`, `former_codes.csv`, `dual_identities.csv`, `admin_levels.csv`, `partial_levels.csv`, `relations.csv`, `code_systems.csv`;
- generated and committed: written by the spine build from pinned upstream plus the curated tables, committed so the next release can diff against them: `region.csv`, `relation.csv`, `aliases.csv`, `edge_changes.csv`, `_prov.csv`;
- derived: only in the built `data.sqlite`: `region.name_key`, `region.parent_id` (the `default` parent), `_mundi_meta` (with `spine_version`), `_mundi_columns`, `_mundi_sources`.

All dtypes are from the ADR 0007 set. "PK" is the primary key; "FK" means the value is a `region.id` (current or retired).

`region` (generated; SQLite `region`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `id` | string | no | PK; G1 |
| `name` | string | no | NFC |
| `type` | category | no | levels in schema (O15) |
| `subtype` | category | yes | levels in schema (O15) |
| `subdivision_type` | string | yes | ISO 3166-2 type verbatim from the pinned source; not null iff `id` is in the `iso3166_2` form |
| `country_id` | string | yes | FK to a region of type country; equals `id` for a country; null for `XX`, continents, M49 areas |
| `admin_level` | Int64 | yes | REQ-25; 0, 1, 2 or null |
| `short_code` | string | yes | ISO 3166-2 suffix for `iso3166_2` ids; the code part for `system_id`; the id for countries |
| `long_code` | string | yes | ISO 3166-1 alpha-3, countries only; unique when not null |
| `numeric_code` | string | yes | `[0-9]{3}`: ISO 3166-1 numeric for countries, M49 code for M49 areas; unique when not null |
| `valid_from` | date | yes | REQ-18 |
| `valid_to` | date | yes | REQ-18; `valid_from < valid_to` |
| `_prov` | Int64 | no | FK `_prov.prov` (ADR 0007) |
| `name_key` | string | no | derived in SQLite, REQ-40 |
| `parent_id` | string | yes | derived in SQLite from `default` |

`relation` (generated; SQLite `region_m2m`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `child` | string | no | FK |
| `parent` | string | no | FK; `parent != child` |
| `relation` | string | no | FK `relations.relation` |
| `_prov` | Int64 | no | FK `_prov.prov` |

PK `(child, parent, relation)`. REQ-29 to REQ-32 apply.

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
| `source` | string | yes | not null when `kind = former_code` (copied from `former_codes.source`) |
| `_prov` | Int64 | no | FK `_prov.prov` |

PK `(alias, kind, id)`. Append-only (REQ-15).

`former_codes` (curated; not shipped as its own SQLite table, materialized as `former_code` aliases):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `old_code` | string | no | PK; `iso3166_2` form; not a region id |
| `new_code` | string | no | FK; current region |
| `changed_on` | date | yes | date of the change, when the source gives it |
| `source` | string | no | citation: newsletter number or OBP change-log entry, with URL; non-empty |
| `note` | string | yes | |

Append-only.

`dual_identities` (curated; materialized as `iso3166_2_dual` aliases and `sovereignty` edges):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `iso3166_2` | string | no | PK; present in the pinned ISO 3166-2 source |
| `iso3166_1` | string | no | unique; present in the pinned ISO 3166-1 source |
| `note` | string | yes | |

Constraint: the country prefix of `iso3166_2` differs from `iso3166_1`.

`admin_levels` (curated; SQLite `admin_levels`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `country` | string | no | `iso3166_1` form; FK |
| `subdivision_type` | string | no | ISO type verbatim (`Metropolitan department`) |
| `admin_level` | Int64 | yes | 1, 2 or null |
| `type` | category | no | levels as `region.type` |
| `subtype` | category | yes | levels as `region.subtype` |

PK `(country, subdivision_type)`. Every pair present among current ISO 3166-2 regions has a row (REQ-25). France rows required by AT-8: `(FR, Metropolitan region) → 1`, `(FR, Metropolitan department) → 2`, `(FR, European collectivity) → null, type collectivity`.

`partial_levels` (curated):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `country` | string | no | FK |
| `admin_level` | Int64 | no | 1 or 2 |
| `reason` | string | no | non-empty |

PK `(country, admin_level)`.

`edge_changes` (generated; SQLite `_mundi_edge_changes`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `child` | string | no | FK |
| `old_parent` | string | yes | FK |
| `new_parent` | string | yes | FK |
| `spine_version` | string | no | CalVer of the release that recorded the change |

PK `(child, spine_version)`. At least one parent is not null, and `old_parent != new_parent`. Append-only.

`code_systems` (curated; SQLite `_mundi_namespaces`):

| column | dtype | null | constraint |
| --- | --- | --- | --- |
| `scope` | string | no | `iso3166_1` form or `XX` |
| `system` | string | no | G1 `system` |
| `shape_class` | category | no | levels `digits`, `upper`, `upper_digits` |
| `min_len` | Int64 | no | >= 1 |
| `max_len` | Int64 | no | >= `min_len` |
| `alias_only` | boolean | no | REQ-10 |
| `region_type` | category | yes | levels as `region.type`; null iff `alias_only` |
| `authority` | string | no | issuing authority (`IBGE`, `UN Statistics Division`) |
| `source` | string | yes | citation of the official code list; null means codes are minted in `ids.csv` |
| `owner` | string | no | provider id |
| `doc` | string | no | |

PK `(scope, system)`; the prefix `<scope>-<system>:` is unique by construction.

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

- IBGE code lengths (verified 2026-11-07): macro-region 1, meso 4, micro 5, intermediate 4, immediate 6, municipality 7, district 9. Brasília: municipality 5300108, district 530010805, micro-region 53001 "Brasília", immediate region 530001 "Distrito Federal", intermediate region 5301.
- The 6-digit DATASUS code is the 7-digit IBGE code without its check digit. 63 of the 6-digit municipality codes equal an immediate-region code (for example 110001: municipality 1100015 Alta Floresta D'Oeste, and immediate region 110001 Porto Velho), verified.
- "Bom Jesus" municipalities (verified): PI 2201903, RN 2401701, PB 2502201, SC 4202537, RS 4302303. District 220190305 "Bom Jesus" in 2201903.
- "Campo Grande" districts in SP (verified): 350950235 in Campinas (3509502), 355030816 in São Paulo (3550308).
- pycountry 26.2.16 (verified): 5046 ISO 3166-2 codes, all matching `[A-Z]{2}-[A-Z0-9]{1,3}`; 31 ISO 3166-3 entries; `FR-67` and `FR-68` (type `Metropolitan department`) have parent `FR-6AE` (`European collectivity`), whose parent is `FR-GES` (`Metropolitan region`); `NG-NI` "Niger" (State); `US-GA` "Georgia"; `BE-WLX` "Luxembourg" under `BE-WAL`; `RU-TYU` "Tyumenskaya oblast'"; country names "United States", "Russian Federation", "Nigeria", "Belgium"; `XK` absent.

## Reading

- The core reads the spine only from the installed `mundi-spine` `data.sqlite`. It never reads the CSV.
- Builds read committed CSV through the ADR 0004 codec with the schema dtypes; `NA` (Namibia) is data.
- A reader ignores columns it does not know in `region` (a later spine may add columns, see Compatibility).
- `valid_to` comparisons follow O7 once settled; until then tests avoid dates on the boundary.

## Writing

- The spine build writes the generated tables sorted by primary key, NFC, LF, through the codec. It never edits curated tables.
- Maintainers change curated tables only by appending rows, except `admin_levels`, `partial_levels`, `relations` and `code_systems`, whose rows may change in a spine release when the change keeps every REQ above (for example a new subdivision type).
- `_mundi_meta.spine_version` is the CalVer of the distribution.

## Compatibility

- Compatible: adding regions, aliases, edge changes, relations, code systems, subdivision types, `admin_levels` rows, `former_codes` rows, user-assigned codes (by spine release); adding nullable columns to any table; retiring a region.
- Breaking (needs an ADR and a `schema_version` change per ADR 0007): removing or renaming a column, removing a row from any append-only table, changing the meaning of an id, adding an alias kind, changing G1, G2 or G3.

## Acceptance tests

Tests marked "with dtb" need `mundi-data-ibge` (provider `dtb`) installed; the others need only `mundi-spine`. "Fixture" means a synthetic previous release or upstream extract built for the test.

- AT-1 (REQ-38, REQ-39). Given dtb, when `code("Brazil/MUN:Brasília")` and `code("Brazil/DF/MUN:Brasília")` run, then both return `"BR-MUN:5300108"`.
- AT-2 (REQ-38). Given dtb, when `code("Brazil/Brasília")` runs, then it raises `LookupError` (not `AmbiguousRegion`), and the message contains `MUN`, `DIST` and `MICRO`. Given only the spine, it raises `LookupError`.
- AT-3 (REQ-39, REQ-40). Given dtb: `code("Brazil/MUN:Bom Jesus")` raises `AmbiguousRegion` with `candidates == ["BR-MUN:2201903", "BR-MUN:2401701", "BR-MUN:2502201", "BR-MUN:4202537", "BR-MUN:4302303"]`; `code("Brazil/PI/MUN:Bom Jesus") == "BR-MUN:2201903"`; `code("Brazil/PI/MUN:Bom Jesus/DIST:Bom Jesus") == "BR-DIST:220190305"`.
- AT-4 (REQ-39). Given dtb: `code("Brazil/SP/DIST:Campo Grande")` raises `AmbiguousRegion` with `candidates == ["BR-DIST:350950235", "BR-DIST:355030816"]`; `code("Brazil/SP/MUN:São Paulo/DIST:Campo Grande") == "BR-DIST:355030816"`; `code("Brazil/SP/MUN:Campinas/DIST:Campo Grande") == "BR-DIST:350950235"`.
- AT-5 (REQ-38). Given dtb: `code("Brazil/SP/São Paulo/DIST:Campo Grande")` and `code("Brazil/PI/Bom Jesus")` raise `LookupError`, and each message contains `MUN`.
- AT-6 (REQ-12, REQ-36, REQ-38, REQ-41). Given the spine: `code("PR")`, `code("US-PR")`, `code("US/PR")`, `code("United States/Puerto Rico")`, `code("PRI")` and `code("630")` all return `"PR"`. For each pair `(c1, c2)` in `dual_identities` among the ten of REQ-12, `code(c2) == c1` and `code(c2[:2] + "/" + c2[3:]) == c1` (`code("CN/HK") == "HK"`, `code("NL/AW") == "AW"`, `code("US/AS") == "AS"`).
- AT-7 (REQ-12, REQ-29, REQ-32, REQ-33). Given the spine: no `region` row has id `US-PR`; `aliases` has `("US-PR", "iso3166_2_dual", "PR")`; `relation` has `("PR", "US", "sovereignty")` and `("PR", "XX", "default")` and no row `("PR", "US", "default")`; `relations` has `("sovereignty", "overlay")`; `region("PR").admin_level == 0`; `"PR"` is not among the `default` descendants of `"US"`; the current regions with `admin_level == 0` contain `"PR"` exactly once; aggregating an additive column over `sovereignty` raises.
- AT-8 (REQ-25, REQ-26, REQ-29). Given the spine: `admin_level` of `FR-67` is 2, of `FR-68` is 2, of `FR-GES` is 1, of `FR-6AE` is NA; `region("FR-6AE").type == "collectivity"`; the `default` parent of `FR-67` is `FR-GES`; `FR-6AE` has no `default` edge; `subdivision_overlay` has `("FR-67", "FR-6AE")`, `("FR-68", "FR-6AE")`, `("FR-6AE", "FR-GES")`; `FR-67` appears exactly once in L(FR, 2) and `FR-6AE` is not in it; the REQ-26 partition check of L(FR, 2) passes with no `partial_levels` row for `(FR, 2)`. Blocked on O3 and O4 (French overseas entities and Clipperton decide whether the check can pass without a `partial_levels` row).
- AT-9 (REQ-37, REQ-38). Given the spine: `code("Niger") == "NE"`; `code("Nigeria/Niger") == "NG-NI"`; `code("Georgia") == "GE"`; `code("United States/Georgia") == "US-GA"`; `code("Luxembourg") == "LU"`; `code("Belgium/Luxembourg") == "BE-WLX"`; `code("Distrito Federal")` raises `LookupError`.
- AT-10 (REQ-16, REQ-36). Given the spine: `former_codes` has a row `("IN-OR", "IN-OD")` with non-empty `source`; `aliases` has `("IN-OR", "former_code", "IN-OD")`; no `region` row has id `IN-OR`; `code("IN-OR") == "IN-OD"`, `code("IN-UT") == "IN-UK"`, `code("IN-CT") == "IN-CG"`, `code("IN-TG") == "IN-TS"`, `code("ZA-GT") == "ZA-GP"`, `code("ZA-NL") == "ZA-KZN"`. Given a fixture `former_codes.csv` with an empty `source`, the spine build fails.
- AT-11 (REQ-19, REQ-20). Given a fixture previous release that has region `FR-6AE`, and an upstream extract without it, when the spine build runs, then it succeeds; `FR-6AE` is still a row with non-NA `valid_to`; `code("FR-6AE") == "FR-6AE"`; `code("France/6AE")` raises `LookupError`; `regions(country="FR")` does not contain it; `regions(valid_at=<a date before valid_to>)` does.
- AT-12 (REQ-11, REQ-20). Given a fixture previous release with `BR-MUN:1234567` named "Alpha" under `default` parent `BR-PI`, and an upstream extract where code 1234567 is named "Beta" under `BR-MA`, when the build runs, then it fails and the error contains `BR-MUN:1234567`, `Alpha` and `Beta`. After appending to `ids.csv` the row `BR-MUN:1234567~2031,BR-MUN,1234567,Beta,disambiguation,2031-01-01,<version>`, the build succeeds; `BR-MUN:1234567` is named "Alpha" with `valid_to = 2031-01-01`; `BR-MUN:1234567~2031` is named "Beta" with `valid_from = 2031-01-01` and `default` parent `BR-MA`; `code("BR-MUN:1234567") == "BR-MUN:1234567"`. A disambiguation row whose id year differs from `effective` fails the build.
- AT-13 (REQ-21, REQ-40). Given a fixture previous release where `RU-TYU` is named "Tjumenskaja oblast'" and the pinned upstream names it "Tyumenskaya oblast'", when the build runs, then `aliases` has `("Tjumenskaja oblast'", "former_name", "RU-TYU")`, `edge_changes` has no row for `RU-TYU`, and `code("Russian Federation/Tjumenskaja oblast'") == "RU-TYU"`.
- AT-14 (REQ-22). Given a fixture previous release where `FR-01` has `default` parent `FR-ARA` and an upstream extract that puts it under `FR-GES` with the same name, when the build runs, then it succeeds and `edge_changes` has `("FR-01", "FR-ARA", "FR-GES", <new spine_version>)`.
- AT-15 (REQ-1, REQ-7, REQ-8, REQ-10). Given dtb: `code("BR-MICRO:53001") == "BR-MICRO:53001"`; `code("BR-RGI:530001") == "BR-RGI:530001"`; `code("BR-MUN6:530010") == "BR-MUN:5300108"`; `code("BR-RGI:110001") == "BR-RGI:110001"` while `code("BR-MUN6:110001") == "BR-MUN:1100015"`; `code("BR-MESO:5301") != code("BR-RGINT:5301")`. `"BR-110001"` and `"BR-5300108"` do not match G1. A fixture registry with two rows of prefix `BR-MUN6:` fails the build; a fixture id `BR-MICRO:530010` (6 digits) fails the shape check.
- AT-16 (REQ-23, REQ-15). Given a fixture previous release, removing any row of `ids.csv` or `aliases.csv`, or changing any column of an `ids.csv` row, fails the build; appending a row does not.
- AT-17 (REQ-1). G1 accepts `XX`, `BR`, `XK`, `BR-DF`, `JP-13`, `FR-6AE`, `CSHH`, `XAF`, `BR-MUN:5300108`, `XX-M49:419`, `BR-MUN:1234567~2031`; it rejects `br`, `BR-`, `BR-ABCD`, `BR-5300108`, `BR-MUN:`, `BR-MUN:530~2031x`, `BR-M:1`, `BRA-MUN:1`, `BR-DF~2031`.
- AT-18 (REQ-34). Given the spine: `region("XK").type == "country"`, `admin_level == 0`, and `ids.csv` has a `user_assigned` row for `XK`. Given a fixture package that emits a region of type country with id `XX-WB:XKX`, or an id `QZ` not in the spine, its build fails.
- AT-19 (REQ-31). Given the spine: `relation` has `("RU", "XEU", "continent")` and `("RU", "XAS", "continent")`; every current country has at least one `continent` row.
- AT-20 (REQ-36). Given the spine: `code("CS")` raises `LookupError`; `code("CSHH") == "CSHH"`; `code("010") == "AQ"`; `code("BRA") == "BR"`; `code("076") == "BR"`.

## Conformance

No file exists yet. Planned: tests under `packages/mundi-spine/tests/`, core resolver tests under `tests/`, and the shared diff tests under the `mundi-build` package (M1, ADR 0013). This section gets the paths when they exist.

## Open points

The ADRs leave these undecided. Each lists the options; none is decided here.

- O1. Alternate names. pycountry names countries "Russian Federation", "Congo, The Democratic Republic of the", "Taiwan, Province of China" (common name "Taiwan"). The closed alias kinds of ADR 0006 have no kind for a non-official or common name, so `code("Russia")` cannot resolve (F2 lists the DRC case). Options: (a) add an alias kind such as `name` (amends ADR 0006); (b) a separate `region_names` table; (c) none in 1.0, users go through `search()`.
- O2. Name clashes among untyped single names. Continents and M49 areas share names: `XAF` Africa and M49 002 Africa, likewise Asia, Europe, Oceania; `AQ` (country) and `XAN` (continent) are both "Antarctica". Under REQ-37 and REQ-40, `code("Africa")` and `code("Antarctica")` raise `AmbiguousRegion`. Options: (a) an M49 area with the same extent as a continent is not a separate region (needs an alias kind for its M49 code); (b) M49 areas resolve only by code (`XX-M49:002`, `002`), not by name; (c) continents and M49 areas keep distinct names; (d) accept the ambiguity.
- O3. Scope of dual identities. By the ADR 0005 rule, pycountry 26.2.16 also has `MP`/`US-MP`, `UM`/`US-UM`, `AX`/`FI-01`, and the French overseas entities `GP`/`FR-971`, `MQ`/`FR-972`, `GF`/`FR-973`, `RE`/`FR-974`, `YT`/`FR-976`, `PM`/`FR-PM`, `BL`/`FR-BL`, `MF`/`FR-MF`, `WF`/`FR-WF`, `PF`/`FR-PF`, `NC`/`FR-NC`, `TF`/`FR-TF` (verified present). Not one-to-one: `NO-21`, `NO-22` against `SJ`; `NL-BQ1..3` against `BQ`. Options: (a) every one-to-one pair; (b) only the ten listed in ADR 0005; (c) a reviewed list per country. This decides France's `default` subtree and AT-8.
- O4. Clipperton. `FR-CP` (type `Dependency`, no parent, no ISO 3166-1 code in pycountry) is a leaf with no level-2 region below it, so L(FR, 2) cannot cover it. Options: (a) map `(FR, Dependency)` to 1 and add `partial_levels (FR, 2)`; (b) map it to null and add `partial_levels (FR, 1)`; (c) change REQ-26 (b) to skip leaves whose `admin_level < k`.
- O5. The name of the overlay that links NA-level ISO subdivisions (`FR-6AE`). This spec uses `subdivision_overlay` provisionally. ADR 0011 names no relation for it.
- O6. M49 membership. The spine holds M49 areas but ADR 0011 declares no relation for them. Options: one `m49` overlay; one partition per M49 tier (region, sub-region, intermediate region).
- O7. `valid_to` bound. ADR 0005 says meso and micro-regions "ship retired at 2017-12-31"; N7 (revision 4) fills with `valid_from <= R < valid_to`. Options: (a) exclusive, and the retirement date becomes 2018-01-01; (b) inclusive, and the fill rule becomes `R <= valid_to`.
- O8. Dates written by the diff. When a code is removed, added or renamed, the build knows the upstream release, not the real date of the change. Options: (a) the build's explicit reference date; (b) the release date of the pinned upstream (iso-codes); (c) a curated date per change, failing the build when missing.
- O9. Reuse of a bare ISO 3166-2 code. G1 admits `~YYYY` only on `system_id`, so a reused `CC-XXX` has no resolution. Options: (a) allow `~YYYY` on `iso3166_2` (amends ADR 0005); (b) move the retired entity to a spine namespace such as `CC-ISO2:XXX`; (c) handle by hand at each occurrence.
- O10. Two reuses of one code in the same year collide on `~YYYY`. Options: (a) forbid (build fails); (b) a longer suffix such as `~YYYYMMDD` (amends ADR 0005).
- O11. `successor` semantics and later recodes. Options: (a) informational: `code()` returns the retired id, the import warning and `Region` name successors; (b) `code()` follows a single successor. Separately, when ISO recodes an entity after the first spine release (same entity, new code), the old id must stay (REQ-19); this spec records it as a retired region plus a `successor` row, which gives one entity two ids with disjoint validity. Confirm or choose another form.
- O12. Owner of package-level aliases (`BR-MUN6:`, `legacy_0x` for `BR-5300108`). ADR 0005 says data packages "never add aliases of their own" (written about former codes); revision 2 R1 puts `BR-MUN6` in the alias table. Options: (a) the spine holds them, so spine aliases reference package ids and the orphan check must defer them; (b) packages ship `_mundi_aliases` limited to their own alias-only namespaces and to `legacy_0x` rows for their own ids.
- O13. Registry of first-party package namespaces, needed so a typed segment can name the distribution to install (REQ-39). Options: (a) rows in the spine `code_systems` with `owner`; (b) extend the core's static provider table (ADR 0008) with systems.
- O14. `admin_level` of package regions. Revision 2 R6 gives BR municipalities level 2, but `admin_levels` is keyed by ISO subdivision type. Options: (a) `admin_levels` rows keyed by `(country, SYSTEM)` for package systems; (b) an `admin_level` column in `code_systems`; (c) packages assign it, checked against the spine's partition rule.
- O15. The level lists of `type` and `subtype` (ADR 0011 calls the vocabulary closed but does not list it), including whether ISO types such as `Metropolitan department` map to `department`, and the type of continents, M49 areas and withdrawn countries.
- O16. "Under the previous segment" (ADR 0010) for an untyped segment. This spec reads it as reachable through `default`, `subdivision_overlay` or `sovereignty` (REQ-38), which `France/6AE` and `US/PR` need. Alternative: direct children only.
- O17. Case of codes. 0.x accepted `code("br")`. Options: (a) codes case-sensitive (REQ-36 as written); (b) upper-case the query before steps 1 to 4.
- O18. Codes in typed segments: whether `Brazil/MUN:5300108` resolves like `Brazil/MUN:<name>`.
- O19. Path edge cases: names containing `/`, leading or trailing whitespace in a segment, and the error type for an empty segment (`Brazil//PI`).
- O20. Error classes for "untyped segment below the spine" and "provider not installed" (ADR 0010 names only `AmbiguousRegion`).
- O21. Baseline. How the build locates the previous release (a git tag, or a pinned version in the build config), and what the first release diffs against. Between pycountry 24.6.1 and 26.2.16, 121 names changed (N8); a first release built only from 26.2.16 records none of them as `former_name`.
- O22. A retired id that reappears upstream: revival of the same entity, or a reuse.
- O23. Input format for a territory change "declared by the source" (N3), the only reuse trigger that does not depend on name and parent.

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
