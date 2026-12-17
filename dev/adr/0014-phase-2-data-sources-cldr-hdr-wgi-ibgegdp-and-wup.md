---
type: adr
status: accepted
tags: [phase-2, data]
created: 2026-12-17
decided: 2026-12-17
creator: Coordinator
---

# Phase 2 data sources: cldr, hdr, wgi, ibgegdp and wup

Relates to ADR 0008 (provider ids), ADR 0013 (phase 1, finished with M6).

## Context

Phase 1 ended with M6. The human chose five more sources on 2026-12-17: names, currencies and languages from CLDR, the Human Development Index, the Worldwide Governance Indicators, the GDP of the Brazilian municipalities, and the cities of the World Urbanization Prospects. All five were checked that day: address, edition and licence.

## Decision

Four providers are built now (M7). Each follows the pattern of `wdi`: a pinned source, curated tables for columns and entities, a strict `prepare.py`, one name per indicator in both universes, and one `latest_*` table per indicator with the most recent value and `mixed_ref` when the source is a series.

- **`cldr`**, in the new distribution `mundi-data-unicode`. Source: `cldr-49.0.0-json-full.zip` (CLDR 49, 2026-10-21, Unicode License v3). Region universe only.
  - `name_<language>`: the name of a region in that language, for the base languages with `modern` coverage in CLDR, plus the variants whose names differ for many readers: `name_pt_pt`, `name_es_419`, `name_zh_hant`, `name_sr_latn`. The base codes are the CLDR defaults (`pt` is Brazilian Portuguese, `zh` is simplified). They cover the countries, `XX`, the M49 areas and continents of the spine that CLDR has, and the ISO 3166-2 subdivisions. A name that CLDR does not translate, or fills with the code, is missing.
  - `currency`: the ISO 4217 code of the legal tender in use at the release date. Where there are several, the first in the order of CLDR, with the others in `other_currencies`.
  - `official_languages`: the codes of the languages with an official status in the whole country, separated by commas, largest population first. Regional official languages go to `regional_languages`.
- **`hdr`**, in `mundi-data-un`. Source: `HDR26_Composite_indices_complete_time_series.csv` (Human Development Report 2026, 1990-2025, CC BY 3.0 IGO).
  - Columns: `hdi`, `hdi_f`, `hdi_m`, `ihdi`, `gdi`, `gii`, `phdi`, `expected_schooling_years`, `mean_schooling_years`, `life_expectancy`, `gni_per_capita_ppp`; and, only in the region universe, `hdi_rank` and `hdi_group`.
  - Not shipped: `pop_total`, emissions and the other inputs copied from elsewhere. World is `XX`; the other aggregates are dropped with a reason.
- **`wgi`**, in `mundi-data-worldbank`. Source: `wgidataset_with_sourcedata-2026.xlsx` (2026 update, 1996-2025, CC BY 4.0). The CSV of the databank has the same data but no version in its address.
  - For each of the six dimensions (`voice_and_accountability`, `political_stability`, `government_effectiveness`, `regulatory_quality`, `rule_of_law`, `control_of_corruption`): the estimate under that name, its standard error as `<name>_se`, and the 0-100 score as `<name>_score`.
  - The methodology changed in the 2025 update; the README says that these numbers do not compare with older editions.
- **`ibgegdp`**, in `mundi-data-ibge`. Source: SIDRA table 5938 (GDP of the municipalities, reference 2010, 2002-2023), pinned per response as `ibgepop` does. Same licence status as the other IBGE tables.
  - Columns, in BRL at current prices (the source gives thousands): `gdp`, `taxes_on_products`, `gva`, `gva_agriculture`, `gva_industry`, `gva_services` (without public administration), `gva_public_administration`. Levels: Brazil, major regions, states, municipalities.
  - The shares that SIDRA publishes are not shipped. GDP per capita is not computed.

**`wup`**, the cities of the World Urbanization Prospects 2025, needs ids for cities and goes through its own RFC first.

`cldr` and `hdr` use distributions per publisher as ADR 0008 says. UNDP goes into `mundi-data-un`, which is the United Nations as a whole and not only DESA.

Adding a provider to a distribution that is already on PyPI bumps its version: `mundi-data-un` becomes 2026.12.0.

## Consequences

- One new distribution to register on PyPI, `mundi-data-unicode`.
- `life_expectancy` is exported by `wpp` or `wdi` and by `hdr`, `gdp` by `wdi` and `ibgegdp`: the short names become ambiguous and need the qualified name or `bind`, as ADR 0009 expects.
- `currency`, names in other languages and schooling become available; census and household surveys of other countries are studied in a separate RFC.

---
by: Claude

Decision of the human on 2026-12-17, after M7 was merged: `cldr` also ships the names of subdivisions that CLDR marks `draft="provisional"`.

- Why: the JSON release drops them, so the subdivisions had names almost only in English. With them, 5,021 subdivisions have up to 4,891 names in a language (German) and 4,576 in Portuguese.
- Source: a second entry in `sources.toml`, the XML of the same release (`cldr-common-49.zip`). All the names of subdivisions come from it, English included, so each row has one source. The English and approved names of the XML are equal to the ones of the JSON.
- The package has no flag per value: provenance is per row. The README, the schema and the provenance source `cldr-common-49` say that the names in other languages are provisional.
- CLDR puts `²` or `³` after a name that two subdivisions share (`Île-de-France²`). `prepare.py` takes this mark out; it is not part of the name.
- 107 more keys are dropped, retired codes of which most have a successor with its own names.
- `pt-PT`, `es-419` and `zh-Hant` have no provisional names in CLDR and are not filled from `pt`, `es` or `zh`.
