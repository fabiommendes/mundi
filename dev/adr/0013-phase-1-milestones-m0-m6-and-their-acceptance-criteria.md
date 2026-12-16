---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Phase 1 milestones M0-M6 and their acceptance criteria

Source: RFC D7, revision 3 S8, coordinator rulings on Q1, Q2, Q5 and Q6.

Amended in committee round 5 (Breaker B6, B10, B11, B12, B13).

Amended in committee round 7 (Breaker C0013.1-C0013.6; human decisions on PyPI and pycountry-un).

Amended in committee round 8 (spec O7, S7).

Amended in committee round 9 (Breaker C9.1).

Amended in committee round 11 (D5: M3 member-set criterion redone after the MG 2024 macro-region reorganization).

## Context

The goals set by the human: a usable mundi; every data loader working; at least one new data source; geopandas with bundled free geography; the r2 scheme. Coordinator rulings: the Factbook stays as a static source built from the archived editions (it ended in Feb 2026); epidemic, pydemic and covid19 are out of scope.

## Decision

Milestones, in order. Each one is done when `r2 check` passes with its acceptance criteria.

- **M0, tooling.**
  - Workspace, hatchling, Python 3.12, ruff, pyright, pytest, `r2 check`, CI.
  - Delete `mundi-contact-matrix`, `mundi-epidemic` and the epidemic code.
  - Stop tracking the `mundi-data/` extracts.
  - Glossary terms: region, region id, code system, namespace, provider, distribution, spine, universe, reference date.
- **M1, core 1.0 alpha and `mundi-spine`.**
  - `mundi-build`: codec, writer, validators, source cache.
  - The spine, built from pinned iso-codes/pycountry and M49, with never-delete checks, aliases and `admin_levels`.
  - Core reader with the snapshot connection policy, query compiler and public API, each per its spec (ids, `code()`, hierarchy).
  - Tests rewritten against the specs, including Breaker's F2 cases, the France `admin_level` case, and the B7/B8/B9 path cases.
  - README rewritten against the 1.0 API, with its examples run as doctests (B13).
  - `former_codes.csv` curated in the spine, starting with the six Natural Earth codes (B10).
- **M2, `mundi-data-un` (`wesp`, `wpp`); first PyPI release.**
  - WESP groups as relations and categorical columns.
  - WPP population and 5-year age distribution for an explicit reference year, plus a wide historic table.
  - Size re-measured against the budgets.
  - `wesp` transcribed from the WESP 2026 annex, tables A-H, including fuel exporters, SIDS and LLDC. It fixes the bugs of the 2020 copy (`KOR` and `HKG` in no set; `eu13` named as `eu15`) and uses the 2026 names ("Northern America"). `wpp` cites WPP 2024 (CC BY 3.0 IGO) and its 19 Jan 2026 Togo correction (C0013.4).
  - A release workflow publishes to PyPI with trusted publishing. The human maintains the existing PyPI project `mundi` (0.2.3) and authorizes it. `pycountry-un` stays on PyPI as it is, with no deprecation release (C0013.6, human decisions).
- **M3, `mundi-data-ibge` (`dtb`, `ibgepop`, `censo2022`) and `mundi-data-datasus` (`susterr`).** Acceptance criteria:
  - official IBGE codes under the code-system tags;
  - minted `ids.csv` wherever no official source is cited;
  - no alphabetical 0.x ids;
  - health regions and macros follow the member-set threshold (Jaccard >= 0.8), tested on real DATASUS data (C9.1; committee D5, round 11): (i) reuse: the 2024 reorganization of the MG Sul macro-region kept 50 of 154 municipalities in `3101` (Jaccard 0.32), so `BR-MACSUS:3101` is a reuse; the build fails until `ids.csv` has `BR-MACSUS:3101~2024`, `BR-MACSUS:3101` gets `valid_to` at the effective date and the new ids `3115` and `3116` are minted; `23011` is a reuse too; (ii) transfer: a real pair of releases where one region moves between two others with Jaccard >= 0.8 on both, chosen by the Breaker from the data, writes exactly one `edge_changes` row;
  - the pinned DATASUS release passes the partition checks: releases that carry two macro-region organizations at once (2024-02, 2024-03, 2024-05 to 2024-10, where 157-159 health regions point to two macros) fail `partition_single_parent` and cannot be pinned;
  - meso and micro-regions retired with `valid_to = 2023-01-01`, exclusive, i.e. last valid on 2022-12-31 (C0013.1, spec O7);
  - `susterr` declares `CIR → UF` and `MACSUS → UF`, so `Brazil/CE/CIR:<name>` resolves (spec S7);
  - 5571 municipalities, including `BR-MUN:5101837` (Boa Esperança do Norte), which has an immediate region and no micro-region;
  - `BR-CIR` and `BR-MACSUS` with official DATASUS codes, with `23011` and `3101~2024` (reuse, `~YYYY`) and a Breaker-chosen real transfer as regression tests (C0005.6, C9.1);
  - `BR-MUN6:` aliases built from the table, with the 9 check-digit exceptions as a test (C0005.4);
  - DATASUS placeholder rows dropped into `_mundi_dropped` (C0011.2);
  - the DATASUS CC BY-ND risk recorded in `_mundi_sources` (C0013.3);
  - zero orphans, with the F1 data as a regression test;
  - IBGE population from SIDRA 6579 (`ibgepop`) and Census 2022 by sex and age from SIDRA 9514 (`censo2022`), with normalized `_prov`, replacing the dropped `freire2019` (C0013.2, human licence ruling).
- **M4, `mundi[geo]` and `mundi-data-naturalearth` (`naturalearth`).**
  - 1:50m only: admin-0 for the world (242 features) and admin-1 for the 9 countries NE covers at that scale (AU, BR, CA, US, CN, IN, ID, RU, ZA; 294 features), about 2.92 MiB (B11).
  - A committed `ne_ids.csv` in which every feature is mapped or explicitly excluded. At 1:50m, 8 admin-0 features have `ISO_A2 = -99`. `ISO_A2_EH` resolves France and Norway and leaves 3 plus Kosovo (`XK`); each of the 3 is mapped or excluded explicitly. The 7 admin-1 features that miss ISO (the six former codes and `AU-X02~`) resolve through `former_codes.csv` or an explicit exclusion (C0013.5).
- **M5, `mundi-data-worldbank` (`wdi`), the new source.** Most-recent-value columns declare `mixed_ref`.
- **M6, `mundi-data-factbook` (`factbook`).** Static, built from the archived editions, with the edition recorded in `_mundi_sources.revision`.

## Consequences

- `mundi` plus `mundi-data-un` is the first usable release.
- Geography and the new source come after the identity contract is proven.

---
by: breaker

## Breaker review of the phase 1 ADR set

This review checks the 13 proposed ADRs against my findings (F, R, N, B series) and against `dev/notes/source-facts-for-the-spine-and-m2-m3-providers.md`, and applies the coordinator's provisional licence rulings (freire2019 dropped; SUS provider limited to codes and link tables; wesp transcribed by hand). New checks this round, all ran on 2026-11-07:
- Under pandas 3.1.1, `dtype="str"`, `read_csv` and `read_sql` produce `StringDtype(na_value=nan)`, while `dtype="string"` gives `na_value=<NA>`.
- The PyPI project `mundi` exists (0.2.3, author Fábio Macêdo Mendes, 5 releases), and so does `pycountry-un` (0.1.1). The names `mundi-spine`, `mundi-data-un`, `mundi-build` and `mundi-ibge` are free.
- The same `servicodados` request fetched twice returned identical bytes (localidades and SIDRA 6579), so pinning API responses by sha256 works, at least in the short term.

No objection. Every ADR is ACCEPT or ACCEPT WITH CORRECTIONS. The corrections are numbered `C<adr>.<n>` so they can be applied in one pass.

### 0001 Monorepo layout and tooling: ACCEPT WITH CORRECTIONS
- (b) The libfaketime double build depends on a system library, not a Python package, and it works badly on macOS (SIP).
- (c) CI runs "floor and newest Python" but says nothing about pandas, although `pandas>=2.2` is the floor and the development environment runs pandas 3.1.1.
- **C0001.1:** the CI matrix includes the lowest direct dependencies (`uv sync --resolution lowest-direct`, i.e. pandas 2.2) next to the newest.
- **C0001.2:** state that the reproducibility double build runs on Linux CI only. Name libfaketime as a CI prerequisite, and give a documented skip with a message for macOS development.
- **C0001.3:** state the reproducibility scope: byte-identical output within one environment (same Python and SQLite versions), not across environments.

### 0002 Python 3.12 floor and dependency policy: ACCEPT WITH CORRECTIONS
- (c) pandas 3 changed the default text dtype. `str`, `read_csv` and `read_sql` give `StringDtype(na_value=nan)`, while ADR 0010 promises `pd.NA` in frames. Under pandas 2.2 the default is `object` with `None`. Without an explicit cast, the same query returns different missing-value markers on the two supported pandas lines.
- **C0002.1:** the core always casts read results to the schema dtypes, with `string` mapped to `pd.StringDtype("python", na_value=pd.NA)` on every supported pandas. A test asserts the dtypes and the NA marker on pandas 2.2 and 3.x.
- **C0002.2 (testability):** "Adding a runtime dependency requires a new ADR" gets a check in `r2 check` that compares `mundi`'s `[project.dependencies]` with an allowlist.

### 0003 Read-only SQLite and snapshot policy: ACCEPT WITH CORRECTIONS
- Consistent with R2, R3, R4, R5, R14, B1 and B2.
- **C0003.1:** the editable-install staleness check runs only when the committed inputs exist next to the package (an editable or workspace install). For a wheel install it is skipped silently, since wheels do not contain the CSV inputs.

### 0004 Source of truth in git: ACCEPT WITH CORRECTIONS
- (a) This ADR conflicts with 0007: `_mundi_meta.inputs` records the mtime of each input. Git does not preserve mtimes, so two clones build different bytes, which breaks "reproducible builds" here. See C0007.1.
- (c) Open-ended top bins differ between sources: WPP and Census 2022 end at 100+, the IBGE 2024 projections and the old Freire file at 90+.
- (c) WPP values are thousands with three decimals, while counts must be `Int64`.
- **C0004.1:** `schema.toml` declares the bin edges of each `frame` table and whether the last bin is open-ended. Comparing or joining frames with different edges is an error, not a silent reindex.
- **C0004.2:** state the unit conversion rule. Values are scaled to persons at build time, and the build fails if a scaled value is not an integer, so there is no rounding.

### 0005 Region id grammar and stability: ACCEPT WITH CORRECTIONS
(a) contradictions with the source facts:
- **C0005.1:** "IBGE meso and micro-regions ship retired at 2017-12-31" is wrong. DTB 2019–2022 still carries meso and micro, and DTB 2023 is the first without them. Set `valid_to = 2022-12-31` (and record that the replacement was published in 2017). Same fix in 0013 M3.
- **C0005.2:** replace "`BR-CIR` and `BR-MACSUS` stay minted in `ids.csv` until a source is cited" (twice in the ADR). The source is now cited: DATASUS Base Territorial, `CO_REGSAUD` (5 digits) and `CO_MACSAUD` (4 digits). Use the official codes. Only the WESP group short codes and the continents stay minted in `ids.csv`.
- **C0005.3:** add `BR-SUBDIST` (11 digits = district + 2) to the examples and to the verified-lengths list. Add that only the UF is a reliable prefix: micro, immediate and municipality codes do not embed their regional parent, so `parent_id` always comes from the source.
- **C0005.4:** state that the DATASUS 6-digit municipality code (`BR-MUN6:`) is an alias built from the official table (DATASUS `tb_municip` `CO_MUNICIP`/`CO_MUNICDV`, or truncation of known 7-digit codes), never by computing a check digit. The common mod-10 rule fails for 9 of 5571 codes (2201919, 2201988, 2202251, 2611533, 3117836, 3152131, 4305871, 5203939, 5203962).
- **C0005.5:** the rule "data packages never add aliases of their own" contradicts C0005.4, because `BR-MUN6:` belongs to a data package. Narrow the rule: packages never alias spine ids, but they may declare aliases of kind `alternate_code` for ids inside their own namespaces. Add `alternate_code` to the alias kinds in 0006.

(b) a rule that cannot be tested as written:
- **C0005.6:** "a code that now names another entity" has no criterion. DATASUS kept `23011` while it went from "11ª Região Sobral" to "5ª RS Sobral" with a different set of municipalities, and macro `3101` kept its number while Piumhi moved out. Define it: for an areal unit outside ISO, the identity is its member set in the source's link table. A changed member set means a new entity (`~YYYY`, old one retired). A changed name with the same member set is a `former_name`. `23011` and Piumhi become the regression tests.
- **C0005.7:** for DATASUS, retirement is inferred from the link tables (a code that no municipality points to), never from `CO_STATUS`. Retired CE codes still say `S`/ATIVO.

### 0006 mundi-spine as its own distribution: ACCEPT WITH CORRECTIONS
- (c) `built_against_spine` lives in the SQLite and `Requires-Dist: mundi-spine>=` lives in package metadata, and nothing says which one is derived from the other.
- (c) A spine release can raise its own `schema_version`. With only `mundi` → `mundi-spine>=X`, an older core can then be installed with a spine it cannot read, and every provider is disabled.
- **C0006.1:** a hatchling metadata hook generates `Requires-Dist: mundi-spine>=<built_against_spine>` from the built file. `r2 check` asserts that the two agree.
- **C0006.2:** a spine release that raises `schema_version` declares `Requires-Dist: mundi>=<first core that reads it>`. The core never drops support for a spine `schema_version` within a major.
- **C0006.3:** add `alternate_code` to the alias kinds (see C0005.5).

### 0007 Contract between core and data packages: ACCEPT WITH CORRECTIONS
- **C0007.1:** drop `mtime` from `_mundi_meta.inputs` and keep path, size and sha256. The mtime breaks byte reproducibility across clones (0004). The staleness check in 0003 can compare sizes, then hashes, which costs little on a 50 MB budget.
- **C0007.2:** define `Y` in `Requires-Dist: mundi>=X,<Y` as the next core major, and state that the core never drops a data `schema_version` within a major. Without this, the bound is either guessed at publish time or open.
- **C0007.3:** `_mundi_sources` gains `attribution` (the exact text the licence requires) and `license_status` (`open`, `attribution-required`, `restricted-risk`).
  - WPP is CC BY 3.0 IGO and needs attribution.
  - WESP is "all rights reserved" (transcribed group lists).
  - The DATASUS site states CC BY-ND 3.0, the risk recorded by the coordinator's ruling.
- (c) How a data package's own CI runs `mundi.verify()` is answered only for the workspace (`r2 check`). That is enough for phase 1, since `mundi-build` stays unpublished. Third-party verification goes to the later decision on publishing `mundi-build`.

### 0008 Provider ids per dataset: ACCEPT WITH CORRECTIONS
(a) contradicts the provisional ruling, and one provider id is wrong.
- **C0008.1:** remove `freire2019` and `mundi-data-freire2019`. Add two providers per dataset for IBGE: one for SIDRA 6579 (municipal population estimates, annual totals) and one for SIDRA 9514 (Census 2022 by sex and age). My proposed ids are `ibgepop` and `censo2022`; any stable identifiers work. Both ship in `mundi-data-ibge`, next to `dtb`.
- **C0008.2:** health regions and macro-regions come from the DATASUS Base Territorial, not from CNES. Add a provider id for it (`susterr` or similar), restricted per the ruling to codes and link tables (municipality → CIR, municipality → MACSUS), with no derived indicators. Keep `cnes` for healthcare capacity. Under the per-publisher rule, both ship in one distribution (`mundi-data-datasus`), not in a `mundi-data-cnes` named after one dataset.
- **C0008.3:** `wesp` is recorded as a manual transcription of the WESP 2026 PDF annex (tables A–H), with its licence status (see C0007.3).

### 0009 Column naming: ACCEPT WITH CORRECTIONS
- **C0009.1:** the Context says `population` comes from `wpp` and `dtb`, but `dtb` is the territorial division and has no population. Replace it with the IBGE population provider (C0008.1).
- **C0009.2:** the parse rule says the first segment is a provider "when it matches an installed provider id", while the error rule needs uninstalled first-party ids too. Make the parse rule match installed ids plus the core's first-party table. Otherwise `wdi__population__gt` without WDI parses as a column and the promised error never fires.
- (b) "The documentation requires qualified names in library code" is guidance, not a testable rule. That is acceptable, because `MUNDI_STRICT_NAMES=1` is the testable half.

### 0010 Public API of mundi 1.0: ACCEPT WITH CORRECTIONS
- **C0010.1:** "An untyped seg may only name an ISO 3166-2 subdivision under the previous segment". Say "among the ISO descendants of the previous segment, at any depth". Otherwise `France/Ain` fails, because Ain's ISO parent is `FR-ARA`, and so does `France/Bas-Rhin` (its parent is `FR-6AE`, under `FR-GES`). An ambiguous name still raises.
- **C0010.2:** "A missing value is `pd.NA` in frames" holds only with the explicit casts of C0002.1. Reference it.
- **C0010.3:** `providers()` returns, per provider, the licence, `attribution` and `license_status` from `_mundi_sources` (C0007.3), so users can meet CC BY attribution duties.
- **C0010.4:** ISO numeric and M49 codes are accepted as zero-padded 3-digit strings, plus integers. `code("76")` and `code(76)` both give `BR`, or state that they are rejected.

### 0011 Hierarchies, admin levels and fill policies: ACCEPT WITH CORRECTIONS
- Consistent with the source facts: `municipality → CIR` and `municipality → MACSUS` as two partitions is right. In the official DATASUS link tables, `11003` Central (RO) belongs to two macros, so `CIR → MACSUS` is not a partition.
- **C0011.1:** `admin_levels(country, subdivision_type)` covers ISO types only, yet BR municipalities (`BR-MUN`, owned by `dtb`) are admin level 2. State who assigns `admin_level` to non-ISO code systems. Either the spine table is keyed by `(country, SYSTEM)` as well, or a provider declares it for its own systems, subject to the partition check.
- **C0011.2:** the build drops the DATASUS placeholder rows (`uu0000` "município ignorado", `uu000` regions, `1190 REGIAO NAO DEFINIDA`) into `_mundi_dropped` with a reason, before the partition check.

### 0012 Downloaded-sources cache: ACCEPT WITH CORRECTIONS
- (a) This ADR is silent on the host facts.
- **C0012.1:** `www.ibge.gov.br` answers scripts with a Cloudflare challenge (HTTP 403). IBGE inputs in `sources.toml` use `geoftp.ibge.gov.br`, `ftp.ibge.gov.br` or `servicodados.ibge.gov.br`.
- **C0012.2:** the downloader supports `ftp://` (the DATASUS Base Territorial lives at `ftp://ftp.datasus.gov.br/territorio/`). DATASUS files change encoding (ISO-8859-1, cp1252, UTF-8) and separator (`,`/`;`) between releases, even between tables of one release, so the reader sniffs both and records them in `_mundi_sources`.
- **C0012.3:** add `kind = "manual"` entries for inputs a maintainer obtains by hand and transcribes (the WESP 2026 PDF). They are pinned by sha256 of the obtained file, and the transcription is reviewed against the cited pages.

### 0013 Milestones: ACCEPT WITH CORRECTIONS
- **C0013.1 (M3):** replace "meso and micro-regions retired at 2017-12-31" with 2022-12-31 (C0005.1).
- **C0013.2 (M3):** replace the `freire2019` bullet with the IBGE population providers (C0008.1), and rename `mundi-data-cnes` per C0008.2.
- **C0013.3 (M3):** add these acceptance criteria:
  - 5571 municipalities, including `BR-MUN:5101837` (Boa Esperança do Norte) with an immediate region and no micro-region;
  - `BR-CIR` and `BR-MACSUS` with official DATASUS codes, with `23011` and the Piumhi macro move as `~YYYY` and former-name regression tests (C0005.6);
  - `BR-MUN6:` aliases built from the table, with the 9 check-digit exceptions as a test (C0005.4);
  - placeholder rows dropped (C0011.2);
  - the DATASUS CC BY-ND risk recorded in `_mundi_sources`.
- **C0013.4 (M2):** `wesp` is transcribed from the WESP 2026 annex, tables A–H, including fuel exporters, SIDS and LLDC, which the 2020 copy lacks. It fixes the 2020 copy's bugs (`KOR` and `HKG` in no set; `eu13` named as `eu15`) and uses the 2026 names ("Northern America"). `wpp` cites WPP 2024 (CC BY 3.0 IGO) and its 19 Jan 2026 Togo correction.
- **C0013.5 (M4):** "`-99` features map to `XK` and the like" is imprecise.
  - At 1:50m, 8 admin-0 features have `ISO_A2 = -99`. Using `ISO_A2_EH` resolves France and Norway, and leaves 3 at `-99` plus `XK`. Each of those 3 is mapped or excluded explicitly in `ne_ids.csv`.
  - The 7 admin-1 features that miss ISO (the six former codes and `AU-X02~`) resolve through `former_codes.csv` or an explicit exclusion.
- **C0013.6 (M2, decision for the human):** the first PyPI release needs maintainer access to the existing PyPI project `mundi` (0.2.3, Fábio Macêdo Mendes). The plan should also say what happens to `pycountry-un` on PyPI (a final release pointing to `mundi-data-un`?). This is not a committee decision; the coordinator should ask the human.

### Attacks that found nothing
- The snapshot, fork and platform rules in 0003 match what I ran in rounds 2 and 4.
- The codec rules in 0004 cover B4 and B5 as tested.
- The identical bytes on repeated `servicodados` requests mean sha256 pinning of API inputs (0012) does not fail spuriously in the short term.
- 0010's path grammar handles every B9 case, given C0010.1.
- No ADR contradicts another except 0004 against 0007 (mtime, C0007.1) and 0005 against its own alias rule (C0005.5).

---
by: breaker

## Breaker round 9: ADR set after the round 8 amendments

Verdict: **accept with corrections**. The six amended ADRs (0005, 0006, 0008, 0010, 0011, 0013) carry every round 6 correction and the round 8 rulings. Remaining items, mirroring the spec comment of the same round:
- **ADR 0005 and 0013 (M3):** add the member-set threshold, so a transfer of 1 or 2 municipalities is a membership edge change, not a new entity (spec C9.1, ran on DATASUS 2023 vs jun26: 27 of 33 changed regions moved by 1 or 2 municipalities). In 0013 M3, the Piumhi regression test asserts an `edge_changes` row with both macro ids kept. `23011` stays a reuse.
- **ADR 0011:** the leaf exemption needs the `level_coverage` table, and aggregation over a level uses the covered set (spec C9.2: BE-BRU, IT-23, CZ-10, ES-CE/ES-ML and PH-00 are uncovered at level 2 today). Also state the M49 relation (spec C9.3), and that `sum_children(default)` excludes withdrawn countries unless the column declares `as_reported` (spec C9.6).
- **ADR 0010:** the path grammar line `head := [SYSTEM ":"] name | code | alias` allows any system in a head, while the spec (REQ-58) allows only `CONTINENT` and `M49`. Narrow the ADR line. Add the `parent_id`-with-continent hint (spec C9.6).
- **ADR 0006:** `admin_level_overrides` rows carry their expected ISO type and parent (spec C9.4).
- **ADR 0005:** the disputed-overlap warning becomes a failure unless the column declares its territory basis (spec C9.5).

No objection. When these land, I accept the set without another round. They are small textual changes, and the coordinator can verify them against this list.

---
by: Architecture

Architecture position on committee D5 (round 11): agree with the Breaker. C9.1 works as designed on the MG 2024 reorganization (3101 kept 50 of 154 municipalities, Jaccard 0.32), so it is a reuse. Proposed wording for the M3 criterion that cites Piumhi/3101: 'Member-set identity is tested on real DATASUS data: (i) reuse: the 2024 reorganization of the MG Sul macro-region makes BR-MACSUS:3101 a reuse, so the build fails until ids.csv has BR-MACSUS:3101~2024; BR-MACSUS:3101 then has valid_to set to the effective date and the new ids 3115 and 3116 are minted; (ii) transfer: a real pair of releases where one region moves between two others with Jaccard >= 0.8 on both, chosen by the Breaker from the data, writes exactly one edge_changes row. The pinned DATASUS release must pass the partition checks: releases that carry two macro-region organizations at once (2024-02, 2024-03, 2024-05 to 2024-10, where 157-159 health regions point to two macros) fail partition_single_parent and cannot be pinned.' The source-facts note records the mixed releases. No new mechanism is needed.

---
by: Coordinator

Correction to M4 (2026-12-16), from Natural Earth v5.1.2 at 1:50m: the country shapes come from `admin_0_map_units` (265 features), not `admin_0_countries` (242).

In `admin_0_countries` the polygon of France includes GF, GP, MQ, RE and YT, which are countries of the spine with their own data, and 13 countries have no feature: BQ, BV, CC, CX, GF, GI, GP, MQ, RE, SJ, TK, UM, YT. `admin_0_map_units` has them apart, and only BV, GI and UM stay without a shape. Units that share an id (England, Scotland, Wales and Northern Ireland are `GB`) are merged into one shape.

Every feature is still mapped or excluded in `ne_ids.csv`. The admin-1 facts hold for v5.1.2: 294 features in 9 countries, 7 off ISO.

---
by: Coordinator

Scope of M5 (2026-12-16), from the bulk WDI file of 2026-11 (1498 series, 217 economies, CC BY 4.0 except 6 SIPRI series).

- `wdi` ships a chosen list of about 40 indicators, not the whole WDI, with readable column names; the WDI code of each one is in a curated table and in the `doc` of the column.
- Each indicator is exported in both universes under one name. Historic: every year of the source. Region: the most recent value, with `mixed_ref`, so `mundi.provenance` gives the year of each value. `_prov` is per row, so the most recent values take one table per indicator.
- A most recent value older than 10 years is left out of the region column: the last literacy rate of some countries is from the 1970s. It stays in the historic table.
- Not shipped: `population`, which WDI copies from WPP (`wpp.population`), and the SIPRI series, which have another licence.
- The income group comes from the country table of the same file, as `wdi.income`, with the levels of `wesp.income`: ADR 0009 calls it `income_group`, but `wesp` shipped it as `income`, and one concept has one name.
- The World aggregate is `XX`. The other aggregates of the World Bank have no region in the spine and go to `_mundi_dropped`, as do the Channel Islands (`CHI`, which is `JE` plus `GG`). Kosovo (`XKX`) is `XK`.

---
by: Coordinator

Scope of M6 (2026-12-16). The source is `factbook.json` at commit `783ed27f7a1116663c10e7b39d162d0c4500505d` (2026-01-22, CC0), not the CIA archives.

- The yearly archives of the CIA that the Wayback Machine holds stop at `factbook-2020.zip`, and cia.gov now redirects to a farewell page. `factbook.json` copied the profiles of the CIA each week; this commit is its last update before the end of the Factbook on 2026-02-04. The 262 profiles of the current head have the same content: later commits only moved files.
- `_mundi_sources.revision` is `2026-01-22`, the date of the edition.
- `factbook` ships what the other providers lack, and a few concepts where the estimate is its own (population, from the US Census Bureau). It has no historic universe: the profiles give at most a few recent years. Every numeric column takes the most recent value of the profile, with `mixed_ref` and one table per column, as `wdi` does. A value without a date in the source (areas, coastline, elevation) has the date of the edition.
- Numbers: `population`, `area`, `land_area`, `water_area`, `coastline`, `latitude`, `longitude`, `mean_elevation`, `highest_elevation`, `lowest_elevation`, `irrigated_land`, `agricultural_land_pct`, `arable_land_pct`, `forest_pct`, `median_age`, `net_migration_rate`, `obesity_prevalence`, `alcohol_consumption_per_capita`, `tobacco_use_prevalence`, `military_spending_pct_gdp`, `public_debt_pct_gdp`, `electricity_consumption`, `energy_consumption_per_capita`, `oil_production`, `oil_reserves`, `mobile_subscriptions`, `airports`, `railways_length`, `merchant_ships`.
- Text, as the source writes it, without HTML: `capital`, `government_type`, `languages`, `religions`, `ethnic_groups`, `climate`, `terrain`, `natural_resources`. The shares inside the texts are not parsed.
- A most recent value older than 10 years is left out, as in `wdi`, with the count of them in the README of the package.
- The codes are GEC (former FIPS), not ISO. A curated table maps each of the 262 profiles to a region or drops it with a reason (oceans, European Union, disputed islands, military bases). The World is `XX`.
- Some regions have several profiles: `PS` is the Gaza Strip and the West Bank, `SJ` is Svalbard and Jan Mayen, `UM` has the outlying islands in two or three. An additive column is their sum when every profile has a value of the same year; any other column is missing for that region. `prepare.py` never guesses.
- Not shipped: the land borders between countries. They are a relation between pairs, which the public API does not have.

---
by: Coordinator

Correction to M6: the source has 261 profiles, not 262; the count had included `package.json`. Clipperton Island is mapped to `FR-CP`, which is a subdivision and not a country.
