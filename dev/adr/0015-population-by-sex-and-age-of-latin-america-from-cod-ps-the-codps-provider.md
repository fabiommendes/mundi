---
type: adr
status: accepted
tags: [data]
created: 2026-12-17
decided: 2026-12-17
creator: Coordinator
---

# Population by sex and age of Latin America from COD-PS: the codps provider

Relates to the RFC on census and household survey sources by country (accepted on 2026-12-17), ADR 0008 (provider ids) and ADR 0011 (territory basis).

## Context

The RFC sets the order of the census work. The first step is the population by sex and age of Latin America at the first administrative level, from the Common Operational Datasets on population statistics (COD-PS) of OCHA and UNFPA. The files of 20 countries were opened on 2026-12-17. All have the licence CC BY-IGO, one row per unit, and the same kind of columns (`F_00_04`, `M_TL`, `T_80Plus`). In 19 of them the units add up to the national file; the national file of the Dominican Republic holds one region.

## Decision

A provider `codps` in `mundi-data-un`, because OCHA and UNFPA are part of the United Nations (as ADR 0014 did for UNDP).

- **Countries**: AR, BO, CL, CO, CR, CU, DO, EC, SV, GT, HN, HT, MX, NI, PA, PY, PE, UY, VE. Brazil is left out: its file is the census of 2022, which `censo2022` already has from IBGE.
- **Level**: the country and its first-level subdivisions. No new ids.
- **Universe**: the region universe only, one edition per country, the most recent on HDX. The reference year differs by country (2011 to 2025) and is the `ref` of `mundi.provenance`. Years of different countries are not comparable without care, and the documentation says so.
- **Projections and census counts are separate columns**, as the RFC decided. A projection goes to `population`, `population_f`, `population_m`, `pop_f_*` and `pop_m_*`, with the method `projected`. A census count goes to the same names with the prefix `census_`, with the method `observed`. A country has one of the two. The nature of each file is a curated value with its evidence.
- **Age**: the names of `wpp`. Closed bins of five years from `0_4` to `95_99`, where the country has them, and three open columns: `pop_f_65` (65 and over, which every country has), `pop_f_80` and `pop_f_100`. An open column is the sum of the published bins above its age, and is missing where the bins do not allow it. The open columns overlap the closed ones on purpose: the last bin of a country goes from 65+ to 100+, and with these columns nothing is lost and one column compares all countries.
- **Codes**: a curated table maps each P-code to a region id, with the name in the source. The numbers of P-codes are not the ones of ISO 3166-2, even where they look the same.
- **Units that differ from the spine**: `territory_basis = "as_reported"`. The department of Lima goes to `PE-LIM` and includes the metropolitan municipality, so `PE-LMA` is missing. Bocas del Toro includes the comarca Naso Tjër Di, created in 2020. The undelimited zone of Ecuador has no region: it is dropped with a reason and stays in the national total.
- **Checks in `prepare.py`**: female plus male is the total, the bins add up to the totals, and the units add up to the national file. Any exception is a curated row with the reason. A wrong national file is replaced by the sum of the units.

## Consequences

- 19 countries get population by sex and age for their states and provinces.
- The figures are projections made by or with the national offices, some from a census of 2010 (Argentina, Ecuador). Newer censuses come with the packages by country.
- The files on HDX may be replaced at the same address. The sha256 in `sources.toml` makes that visible.

---
by: Coordinator

Built and reviewed on 2026-12-17: 370 rows, equal to the source files in every cell (36,260 compared with a separate script).

- Panama is a census count too, not only Venezuela: the metadata of its file says "Census enumeration", and the count was from 8 January to 6 March 2023. The title on HDX says "projected" and is wrong. It is in the `census_` columns.
- Guatemala, Honduras and Uruguay have the tag "Census" on HDX, but the metadata of the files says "Population projection". They are in the projection columns.
- The federal dependencies of Venezuela (`VE-W`) are not in the file.
- In Paraguay the published total is 2,113 persons more than female plus male, and in Uruguay the age groups add up to about 170 persons less than the total. The figures are shipped as published, and the gaps are rows of `curated/exceptions.csv`.
