---
type: note
status: open
kind: research
tags: [committee, sources]
created: 2026-11-07
creator: breaker
---

# Source facts for the spine and M2-M3 providers

Verified on 2026-11-07 by the Breaker member. Every URL below was actually fetched, unless marked "not fetched" or "denied". Scratch copies are in `$TMPDIR/ibge`. Nothing was committed.

## 1. IBGE code systems

Fetched:
- `https://servicodados.ibge.gov.br/api/v1/localidades/{regioes,estados,mesorregioes,microrregioes,regioes-intermediarias,regioes-imediatas,municipios,distritos,subdistritos}`: HTTP 200 for all nine.
- `https://geoftp.ibge.gov.br/organizacao_do_territorio/estrutura_territorial/divisao_territorial/`: directory listing with DTB years 1940..2025. Downloaded `DTB_2017.zip`..`DTB_2025.zip` (including `DTB_2019_v2.zip` and `DTB_2020_v2.zip`).
- `https://www.ibge.gov.br/.../23701-divisao-territorial-brasileira.html`: HTTP 403, a Cloudflare "Just a moment" challenge. The DTB landing page is not reachable from a script; geoftp is.

| Level | Proposed tag | Official code | Count (API, 2026-11-07) | Embeds parent prefix? |
|---|---|---|---|---|
| Major region | `BR-RGN` | 1 digit (1 Norte .. 5 Centro-Oeste; Sul = 4) | 5 | n/a |
| State (UF) | ISO `BR-SP`; IBGE code is an alternate | 2 digits (`35`) | 27 | first digit = region (0 violations) |
| Meso-region | `BR-MESO` | 4 digits = UF(2) + 2 | 137 | UF yes (0 violations) |
| Micro-region | `BR-MICRO` | 5 digits = UF(2) + 3 | 558 | UF yes; meso **no** (554 of 558 do not start with their meso code) |
| Intermediate region | `BR-RGINT` | 4 digits = UF(2) + 2 | 133 | UF yes |
| Immediate region | `BR-RGI` | 6 digits = UF(2) + 4 | 510 | UF yes; intermediate **no** (510 of 510) |
| Municipality | `BR-MUN` | 7 digits = UF(2) + 4 + check digit | 5571 | UF yes; micro and immediate **no** |
| District | `BR-DIST` | 9 digits = municipality(7) + 2 | 10751 | municipality yes (0 violations) |
| Subdistrict | `BR-SUBDIST` | 11 digits = district(9) + 2 | 646 | district yes (0 violations) |

- Meso and intermediate codes collide: 122 of the 137 meso codes are also intermediate-region codes (e.g. `1101` = meso "Madeira-Guaporé" and intermediate "Porto Velho"). Separate tags are required. **Confirmed.**
- Only the UF is a reliable prefix. A micro-region, immediate region or municipality code does not contain its regional parent, so `parent_id` must come from the source and can never be derived from the code. **Confirmed.**
- Root cause of F1: the DTB column "Microrregião Geográfica" is 3 digits, and the official id is UF + those 3 digits (`11006`). The legacy script built `UF + meso(2) + micro(2)` (`110206`), a 6-digit id IBGE never issued. That is what collided with the 6-digit municipality codes. **Confirmed** (the API ids against the legacy CSV columns).
- Meso/micro "abolished in 2017": **contradicted as worded.** IBGE published the new intermediate/immediate division in 2017, but the DTB files show:
  - DTB 2017 and 2018: meso and micro columns only.
  - DTB 2019 to DTB 2022: both systems side by side.
  - DTB 2023, 2024 and 2025: intermediate and immediate only; meso and micro are gone.
  - The localidades API still serves meso and micro (137/558), and still links every municipality to one, except `5101837` Boa Esperança do Norte (first in DTB 2024), which has an immediate region (`510008`) but no micro-region.
  - Defensible `valid_to` values for meso/micro: 2022-12-31 (last DTB that carries them). The 2017 date is when the replacement was published, not when the old system stopped being maintained.
- Municipality count: DTB 2022 and 2023 have 5570; DTB 2024 and 2025 have 5571 (`5101837` Boa Esperança do Norte, MT). The repo's `divisao-do-territorio-distritos.csv` has 5570 municipalities and 10496 districts, against 10751 districts in the API today. **Confirmed.**
- DTB cadence: yearly, with "DATA BASE: 31/12/<year>" in the header, a "novos e extintos" districts/subdistricts sheet per year, and occasional in-year re-releases (`DTB_2019_v2.zip`, `DTB_2020_v2.zip`). Format: `.xls` and `.ods` inside a zip, with 6 title rows before the header. **Confirmed.**
- DATASUS 6-digit code = the first 6 digits of the IBGE 7-digit code:
  - The 6-digit prefixes of all 5571 codes are unique, so the mapping is one to one. **Confirmed.**
  - Check digit algorithm: not documented in anything I fetched. **Unverified.** The commonly cited mod-10 rule (weights 1,2,1,2,1,2, sum the digits of each product, DV = (10 - sum mod 10) mod 10) reproduces 5562 of 5571 codes. Nine codes do not follow it: 2201919, 2201988, 2202251, 2611533, 3117836, 3152131, 4305871, 5203939, 5203962. **Ran.**
  - Consequence: `BR-MUN6:` aliases must come from the code table (truncation of known 7-digit codes). Computing a check digit to go from 6 to 7 digits gives a wrong code for those 9 municipalities.

## 2. SUS health regions (CIR) and health macro-regions

Fetched by a research subagent; I spot-checked code reuse myself in the downloaded snapshots.
- `ftp://ftp.datasus.gov.br/territorio/` (subdirs `tabelas/`, `conversoes/`, `doc/`, `mapas/`).
- `ftp://ftp.datasus.gov.br/territorio/tabelas/2026/06-base_territorial_jun26.zip`, plus the 2015 and 2023 snapshots.
- `ftp://ftp.datasus.gov.br/territorio/doc/bases_territoriais.pdf`.
- `http://tabnet.datasus.gov.br/cgi/deftohtm.exe?sih/cnv/nibr.def` (200).
- `https://datasus.saude.gov.br/transferencia-de-arquivos/`.
- `https://tabnet.datasus.gov.br/tabdata/` returned 403. SAGE and dados.gov.br are JS apps with nothing usable by script.

Findings:
- **Official source: confirmed.** The Ministério da Saúde "Base Territorial" (DATASUS FTP) has:
  - `tb_regsaud` with `CO_REGSAUD`: 5 characters, `uu` + 3.
  - `tb_macsaud` with `CO_MACSAUD`: 4 characters, `uu` + 2.
  - The link tables `rl_municip_regsaud`, `rl_municip_macsaud` and `rl_regsaud_macsaud`.
  - `tb_municip`, with `CO_MUNICIP` (6 digits) and `CO_MUNICDV` (7 digits).
  - Per `bases_territoriais.pdf`, health regions are the CIR territories defined by the CIBs (Decreto 7.508/2011), and macro-regions are CIB groupings of health regions. TabNet uses the same codes (e.g. `1101 MACRORREGIONAL II (CACOAL)`).
- **Official macro-region codes exist: confirmed.** Examples: `3101` SUL (MG), `3116` SUDOESTE (MG), `1102` MACRORREGIAO I - PORTO VELHO (RO). The jun26 base has 121 active macros. This contradicts the legacy note "there is no official code" and the ADR 0005 plan to mint `BR-MACSUS` in `ids.csv`.
- **N4 re-checked against the official tables:**
  - `11003` Central (RO) is officially split between `1101` and `1102`, so a region → macro edge is not a partition. Confirmed.
  - `31093` Piumhi (now in `3116` only) and `31095` Serro (now in `3104` only) are no longer split; the legacy CSV is an older snapshot.
- **Codes are reused: confirmed (ran).**
  - `23011` was "11ª Região Sobral" in 2015 and 2023, and is "5ª RS Sobral - CE" in jun26, after Ceará regrouped into 5 regions.
  - Retired CE codes (`23002`–`23022`) remain in `tb_regsaud` with status `S`/ATIVO, but no municipality points to them. The status column does not reveal retirement.
  - Macro codes keep their number while their contents change (Piumhi moved from `3101` to `3116`). Ceará retired `2301`–`2305` and created `2306`–`2310` with the same names.
  - So N3 is real here: "authority code verbatim" and "never reused" collide. They need `~YYYY` disambiguation, and retirement must be inferred from the link tables, not from `CO_STATUS`.
- **Format:**
  - CSV, DBF, fixed-width TXT and XML, plus layout files.
  - Not stable across releases: encoding (ISO-8859-1 in 2015, cp1252-like in 2023, UTF-8 in 2026), separator (`,` vs `;` within one release) and quoting all change, and a header (`CO_MACRORREGIONAL`) differs from its layout file.
  - The link tables contain placeholders: `uu0000` "município ignorado", `uu000` regions, and `1190 REGIAO NAO DEFINIDA`.
- **Cadence:** irregular (2024 monthly, 2025 six releases, 2026 three so far). Old snapshots stay online, so a release can be pinned by sha256.
- **License: unverified.** The only statement found is on the DATASUS site: "Licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada" (CC BY-ND 3.0) for site content. If it applies to the FTP files, "NoDerivatives" conflicts with shipping processed data. Nothing found states an open-data license for the files themselves.

## 3. BR municipal population projection (Freire, Gonzaga, Queiroz 2019)

Fetched by a research subagent:
- `https://demografiaufrn.net/projecao-populacional/`
- `https://demografiaufrn.net/laboratorios/lepp/`
- `https://revistarelap.org/index.php/relap/article/view/51`
- `https://rebep.org.br/revista/article/view/2705`
- `https://ftp.ibge.gov.br/Projecao_da_Populacao/Projecao_da_Populacao_2024/` (and `projecoes_2024_tab2_grupo_quinquenal.xlsx`)
- `https://ftp.ibge.gov.br/Estimativas_de_Populacao/Estimativas_2026/`
- SIDRA API `https://servicodados.ibge.gov.br/api/v3/agregados/{7358,6579,9514}/metadados`
- `https://sidra.ibge.gov.br/tabela/9514`
- `www.ibge.gov.br`, `agenciadenoticias.ibge.gov.br` and `biblioteca.ibge.gov.br`: **denied** by a Cloudflare challenge (HTTP 403).

Findings:
- **Provenance: confirmed.** LEPP (Laboratório de Estimativas e Projeções Populacionais), PPGDem/UFRN, in the "Brasil 3 Tempos" project (SAE/PR, UNDP, IPC-IG). Method paper: Freire, Gonzaga & Gomes (2019), RELAP 14(26), doi:10.31406/relap2020.v14.i1.n26.6. Download only after filling a registration Google Form. The file format behind the form was not checked.
- **License: none stated (confirmed absence).** No license or terms of use appear on the page; the form exists "for security and control of how this data will be used". The RELAP article is CC BY-NC 4.0, which covers the paper, not the data. Redistributing processed data has no stated legal basis without written permission from LEPP.
- **Coverage (ran on the repo file):**
  - 2010–2030 annual, 5570 municipalities, sexes `f`/`m`, 233,940 rows.
  - 19 five-year bins `0..90`, where `90` is open-ended (`total` equals the sum of the bins within 5).
  - The legacy `95 = 100 = 0` padding is misleading.
- **Accuracy:** the 2022 total in the projection is 214.8M, while Census 2022 (SIDRA 9514, fetched) counted 203,080,756, so the projection is +5.8% high. For 2025 it gives 219.0M, against IBGE's estimate of 213,421,037 (SIDRA 6579).
- **Newer LEPP edition:** municipal estimates and projections by sex only, without age, 2010–2070 (REBEP 2026), behind the same form.
- **Official IBGE replacements:**
  - Projeções da População, 2024 revision: Brazil, regions and UFs only, by sex and age (single years and 5-year bins up to 90+), 2000–2070, xlsx/ods. **Confirmed.**
  - Estimativas da População (SIDRA 6579): municipal totals only, annual 2001–2026, 5571 municipalities in 2026. **Confirmed.**
  - Censo 2022 (SIDRA 9514): municipal population by sex and age (single years and 5-year bins up to 100+), 2022 only. **Confirmed.**
  - IBGE does not publish municipal projections or estimates by age and sex (only table 6579 is listed under estimates). **Confirmed, per the SIDRA catalogue.**
  - IBGE terms of use: **unverified** (host denied). The FTP index says "Todos os arquivos aqui disponíveis são públicos", which is not a license.

## 4. UN WPP 2024 and WESP

Fetched by a research subagent:
- `https://population.un.org/wpp/assets/downloads.json`. The page `https://population.un.org/wpp/downloads` is a JavaScript app and returns 404 to curl.
- `WPP2024_PopulationByAge5GroupSex_Medium.csv.gz` (downloaded, measured, deleted).
- `https://creativecommons.org/licenses/by/3.0/igo/`
- `https://desapublications.un.org/publications/world-economic-situation-and-prospects-2026` and the PDF `https://desapublications.un.org/file/21554/download`.
- `https://www.un.org/en/about-us/terms-of-use` and `https://www.un.org/en/about-us/copyright`.
- `https://data.un.org/Host.aspx?Content=UNdataUse`.
- `policy.desa.un.org`: CloudFront 403 (the site blocks bots; not our sandbox).

WPP 2024:
- **License: CC BY 3.0 IGO, confirmed** (footer of every file entry). Redistributing processed values is allowed with attribution and the license notice.
- **Format:** xlsx and `.csv.gz`. There is no separate 1950–2023 file for 5-year age groups; you filter `WPP2024_PopulationByAge5GroupSex_Medium.csv.gz` (1950–2100) on `Time <= 2023`. **Confirmed.**
- **Columns:** include `LocID` (M49), `ISO3_code`, `ISO2_code`, `LocTypeName`, `AgeGrpStart`, `PopMale`, `PopFemale`, `PopTotal`. Values are in thousands with decimals (China 2023 = 1,422,584.932), and the file starts with a UTF-8 BOM. **Confirmed.**
- **Size (measured):**
  - Full file: 29.9 MB gzipped, 190.1 MB uncompressed, 1,759,905 rows.
  - Filtered to `LocTypeName == "Country/Area"` and 1950–2023: 368,298 rows = 237 locations × 74 years × 21 age groups (0–4 … 95–99, 100+).
  - With the columns `LocID, ISO3, ISO2, Time, AgeGrpStart, PopMale, PopFemale`, that is 11.7 MiB as CSV (3.1 MiB gzipped).
  - It fits the 50 MB per provider budget, but exceeds the 10 MB per file limit, so it is partitioned (`year:10`).
  - Wide on bins per ADR 0004 (one row per id × year × sex with 21 bin columns), it is about 35k rows, which is smaller.
- **Release schedule:** a 19 Jan 2026 interim update corrects Togo only. The next WPP release is scheduled for 11 July 2027. **Confirmed.**

WESP:
- **Latest edition:** WESP 2026 (January 2026). Its statistical annex (pp. 147–153) still publishes the classifications:
  - A developed, B economies in transition, C developing by region;
  - D fuel exporters;
  - E income groups by per-capita GNI (as at 1 July 2025);
  - F LDC (44), G SIDS, H LLDC (32);
  - I ISO codes.
  - **Confirmed.**
- **Format:** PDF only. No machine-readable file found, so the provider must transcribe the tables into a committed CSV, with the edition and page cited.
- **License:** "Copyright © United Nations, 2026. All rights reserved". Not CC. The generic un.org terms forbid redistribution and derivative works except where specific terms apply. Group lists are facts and the risk is low, but no license explicitly allows shipping them. **Confirmed (the statement); legal reading unverified.**
- **Against the repo's WESP 2020 copy (`packages/pycountry_un`):**
  - All groups still exist. "North America" is now "Northern America".
  - The UK is in "Other Europe" and the EU is listed as 27. Korea is in "Developed Asia and Pacific". Ethiopia and Venezuela are unclassified by income.
  - The repo lacks fuel exporters, SIDS and LLDC.
  - Repo bugs: `KOR` and `HKG` are in no set, and `eu13` carries `eu15`'s name.
  - Whether WESP 2020 had a HIPC table: **unverified**.

## Facts that change an ADR as written

- **ADR 0005 (id grammar):**
  - "IBGE meso and micro-regions ship retired at 2017-12-31" is contradicted. They were published in DTB through 2022 and dropped in DTB 2023. Use `valid_to = 2022-12-31`, or record both dates.
  - "`BR-CIR` and `BR-MACSUS` stay minted in `ids.csv` until a source is cited": the source is now cited (DATASUS Base Territorial), so use the official `CO_REGSAUD`/`CO_MACSAUD` codes.
  - The `~YYYY` reuse rule is needed in practice: `23011` was reused, and macro codes keep their number while their contents change.
  - Add the subdistrict level (11 digits).
  - Note that only the UF is embedded as a prefix; parents must come from the source.
  - The code lengths in the ADR are confirmed.
- **ADR 0011 (hierarchies):** `municipality → CIR` and `municipality → MACSUS` as two separate partitions is confirmed by the official link tables. The builder must drop the placeholder rows (`uu0000` "ignorado" municipalities, `uu000` regions, `1190 REGIAO NAO DEFINIDA`) and infer retirement from the link tables, not from `CO_STATUS`.
- **ADR 0008 (providers) and ADR 0013 (M3):**
  - `freire2019` has no stated license and no scriptable download (a registration form).
  - Its numbers are +5.8% off the 2022 Census.
  - Shipping it needs written permission from LEPP. Without it, replace it with IBGE sources: SIDRA 6579 for municipal totals and SIDRA 9514 for the 2022 age/sex structure, each its own provider (`ibge_est`, `censo2022`, or similar).
  - Also: there are 5571 municipalities since DTB 2024.
- **ADR 0012 (sources cache):**
  - `www.ibge.gov.br` sits behind a Cloudflare challenge, so build inputs must use `geoftp.ibge.gov.br`, `ftp.ibge.gov.br` and the `servicodados` API.
  - DATASUS is FTP only, and its files change encoding and separator between releases. The SUS reader must sniff both, and the sha256 pin is per release.
  - Freire cannot be fetched by `mundi-build` at all.
- **ADR 0013 (M3 acceptance):** "meso and micro-regions retired at 2017-12-31" has the same error as ADR 0005. The `cnes`/SUS provider license (CC BY-ND site statement) must be cleared before M3 ships.
- **ADR 0013 (M2):** WESP has no machine-readable source and is "all rights reserved", so M2's `wesp` is a hand transcription of the PDF annex, and its license status must be stated in `_mundi_sources`. WPP is clear (CC BY 3.0 IGO).

---
by: breaker

## Breaker (second instance): re-checks of unverified items, 2026-11-07

Scripts in `$TMPDIR/w2/` (not in git). Raw files stay in `$TMPDIR/ibge` and `$TMPDIR/sus`.

1. **BR-SUBDIST is 11 digits: confirmed (ran, `b1_subdist.py`).** `RELATORIO_DTB_BRASIL_2025_SUBDISTRITOS.xls` (from `DTB_2025.zip`, geoftp), column "Código de Subdistrito Completo": 646 rows, all 11 digits; the district column is 9 digits and is the prefix (sample `110020505` → `11002050506`). The set equals the localidades API `subdistritos` dump exactly (0 only in DTB, 0 only in API). The spec's "not re-verified here" for subdistricts can be dropped.
2. **The 9 mod-10 check-digit exceptions: confirmed (ran, `b2_dv.py`).** Over the 5571 API municipality codes, the weights 1,2,1,2,1,2 rule fails for exactly 2201919, 2201988, 2202251, 2611533, 3117836, 3152131, 4305871, 5203939, 5203962. All nine appear as `CO_MUNICDV` in DATASUS `tb_municip.csv` (jun26 base), so building `BR-MUN6:` aliases from the DATASUS table gives the right 7-digit codes. `tb_municip` also holds placeholder rows such as `110000;110000;IGNR;IGNR;Municipio Ignorado`, which the C0011.2 drop rule must cover (it lists `uu0000`; `tb_municip` uses `uu0000` in the 6-digit column, and `CO_MUNICDV` also equals `110000`, 6 digits, in the 7-digit column).
3. **DATASUS licence for the FTP files: still unverified as law; the absence is confirmed (fetched).** `ftp://ftp.datasus.gov.br/`, `/territorio/`, `/territorio/doc/` (`bases_territoriais.pdf`, `registro_de_alteracoes.pdf`) and `/territorio/tabelas/2026/` contain no licence, readme or terms file; `bases_territoriais.pdf` has no licence text; `06-base_territorial_jun26.zip` (1,766,516 bytes, unchanged since our copy) contains no licence file. The CC BY-ND 3.0 statement on the DATASUS site remains the only statement found. The `restricted-risk` recording (C0013.3) stays the right status; only the DATASUS/Ministério da Saúde can settle whether it covers the files.

---
by: breaker

## Breaker: macro 3101 and the 2024 DATASUS releases, IBGE API stability (2026-11-07)

Scripts: `$TMPDIR/w3/b3_piumhi.py`, `b4_macro_series.py`, `b5_link_partition.py`. Fetched every release listed under `ftp://ftp.datasus.gov.br/territorio/tabelas/{2024,2025,2026}/` (20 zips, in `$TMPDIR/w3/susrel/`, not in git), plus the 2023 base already in `$TMPDIR/sus`.

1. **"Macro 3101 kept its number while Piumhi moved to 3116": contradicted as worded (ran).** In 2024 Minas Gerais regrouped its macro "Sul": by `rl_municip_macsaud`, `3101` SUL had 154 municipalities in the 2023 base and 50 from 2024-03 on (all 50 among the old 154; Jaccard 0.32). The other health regions went to the new `3116` SUDOESTE (51 municipalities, among them Piumhi, `3151503`) and `3115` EXTREMO SUL (53). By the C9.1 rule (Jaccard >= 0.8 keeps identity), `3101` from 2024 on is a **reuse** (`BR-MACSUS:3101~2024`), not the same macro with one transfer. ADR 0013's M3 line "Piumhi `3101` → `3116` is a transfer recorded in `edge_changes`" needs re-pinning: Piumhi's municipality edge moves from the retired `3101` to `3116`, and `3101` itself is re-identified. The predecessor's "macro size" unverified item is now answered: 154 → 50.
2. **Several 2024 releases are union snapshots (ran).** In `rl_regsaud_macsaud`, the releases 2024-02, 03 and 05 to 10 hold 742-745 rows over 559 health regions, and 157-159 regions point to two macros (old and new organization side by side, for example `31045` → `3105` and `3101`). The 2023 base, 2024-04 and every release from 2024-11 on hold 436-468 rows with 1-4 such regions (`11003` → `1101`, `1102` throughout; the known N4 split). So a build pinned to one of the union releases gets wrong region→macro links. The municipality link tables (`rl_municip_regsaud`, `rl_municip_macsaud`) stay one parent per municipality in every release checked (2023, 2024-03, 2024-11, jun26), which supports the spec's choice of municipality → CIR and municipality → MACSUS as the partitions.
3. **Release format drift, again:** the macro table is `tb_macsaude.csv` (comma) in 2024-04/05 and `tb_macsaud.csv` elsewhere; the separator changes `,` / `;` and the quoting changes month to month; `CO_STATUS` is `ATIVO` in 2024 and `S` in 2026; 2025-09 nests its files in a subdirectory (`09-base_territorial_set25 2/`).
4. **IBGE localidades API bytes: stable over 6 hours (fetched).** `municipios` (2,470,036 bytes) and `subdistritos` (357,744 bytes) re-fetched at 20:28 have the same sha256 as the 14:40 dump. Only the short term is verified; longer-term stability stays unverified.

---
by: breaker

## Breaker: D5 (ii) real transfer for the M3 regression test (2026-11-07)

Script: `$TMPDIR/w3/b6_transfer.py <2023 base> <release dirs>` (uses `b4_macro_series.rd`). It compares consecutive *clean* releases (2023 base, 2024-04, 2024-11, 2024-12, 2025-01 to 04, 2025-09, 2025-10, 2026-02, 2026-04, 2026-06; the union releases 2024-02, 03, 05 to 10 are skipped), takes `rl_municip_regsaud` and `rl_municip_macsaud`, drops placeholder rows, and lists every municipality whose health region changed, with the Jaccard of the old and new member sets of both health regions and whether the municipality's macro stayed the same.

**Chosen pair:** municipality `BR-MUN:3163904` São Pedro da União (MG) moves from health region `31002` Guaxupé to `31092` Passos between the releases `10-base_territorial_out25.zip` (2025-10) and `02-base_territorial_fev26.zip` (2026-02).
- `31002`: 8 → 7 municipalities, Jaccard 0.875; `31092`: 9 → 10, Jaccard 0.900. Both are kept (C9.1, >= 0.8).
- The macro stays `3116` SUDOESTE in both releases, so the move writes exactly **one** `edge_changes` row: `(BR-MUN:3163904, <municipality→CIR relation>, BR-CIR:31002, BR-CIR:31092, effective, release)`, and none on municipality → MACSUS.
- Both releases are clean: one region→macro double link each (`11003`, the known N4 split), and one parent per municipality in both municipality link tables.
- Caveat for the test author: the same release pair holds 6 other moves (5 more in MG, for example `3112680` from `31096` to `31099`, Jaccard 0.833/0.917). A test on the full releases asserts the São Pedro da União row exactly and the total count separately (7 moves; 4 of them with a macro unchanged and both Jaccards >= 0.8: `3163904`, `3112680`, plus `3114960` and `3112695` whose macros change, which write two rows each). A synthetic fixture reduced to the two health regions gives "exactly one row" literally.

Alternates (one municipality, both Jaccards >= 0.8, macro unchanged): `2904209` Botuporã `29003` → `29007` (2023 → 2024-04, 0.952/0.957); `2931905` Tucano `29025` → `29019` (2025-01 → 2025-02, 0.947/0.938); `3111090` `31010` → `31012` and `3102208` `31040` → `31036` (2023 → 2024-04).

Also from the same run: the CE regrouping between 2024-04 and 2024-11 gives `23011` a Jaccard of 0.436 (24 → 55 municipalities), so it is a reuse, as ADR 0013 states. The only move in 2026-04 → 2026-06 (`2111631`, `21010` → `21004`) also changes macro, so it writes two rows.

---
by: breaker

Correction to the D5 caveat above (re-read of the `b6_transfer.py` output): the 2025-10 → 2026-02 pair holds **6** health-region moves in total, all in MG, so 5 besides São Pedro da União:
- `3112680` `31096` → `31099` (0.833/0.917, macro unchanged): one row;
- `3149600` `31024` → `31032` (0.958/0.889) and `3126950` `31102` → `31026` (0.909/0.923): macro changes, two rows each;
- `3119800` `31030` → `31028` (0.778/0.875) and `3104200` `31087` → `31030` (0.800/0.778): one Jaccard below 0.8, so one side is a reuse under C9.1.

A full-release test therefore asserts the São Pedro da União row exactly and treats the other five separately; the synthetic two-region fixture gives "exactly one row" literally.

---
by: breaker

## Breaker: evidence against the fixed C9.1 threshold on small health regions (2026-11-07)

From the same `b6_transfer.py` run: health region `31030` "Formiga - MG" keeps its name and its size (8 municipalities) between 2025-10 and 2026-02, losing `3119800` to `31028` and gaining `3104200` from `31087`. Jaccard = 7/9 = 0.778, so C9.1 makes it a reuse (`BR-CIR:31030~2026`), although nothing suggests an institutionally new region. In general one swap in a region of n members gives (n-1)/(n+1), below 0.8 for n <= 8, and one plain addition gives n/(n+1), below 0.8 for n <= 3. In the jun26 base, 147 of 439 health regions have at most 8 municipalities and 21 have at most 4. `31087` sits exactly on the boundary (5 → 4, Jaccard 0.800), so `>=` against `>` and float rounding decide its identity. Raised to the committee as a decision.
