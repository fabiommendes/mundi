# mundi-data-un

United Nations data for [mundi](https://github.com/fabiommendes/mundi):

- `wpp`: population by sex and 5-year age group, 1950 to 2100, from World Population
  Prospects 2024 (CC BY 3.0 IGO).
- `wesp`: the country classifications of World Economic Situation and Prospects 2026, such
  as development group, income group and least developed countries (Copyright United
  Nations, 2026).
- `hdr`: the Human Development Index and 10 related indicators (life expectancy, schooling,
  GNI per capita, gender and inequality indices), 1990 to 2025, with the HDI rank and group of
  2025, from the Human Development Report 2026 (CC BY 3.0 IGO).
- `wup`: the 16,828 cities of the World Urbanization Prospects 2025, with population and area
  every five years from 1975 to 2050 (CC BY 3.0 IGO).
- `codps`: the population by sex and age of 19 countries of Latin America and their 351
  first-level units, from the COD-PS files of OCHA and UNFPA on the Humanitarian Data Exchange
  (CC BY-IGO). The reference year differs by country, 2011 to 2025.

```python
import mundi

mundi.select(["wpp.population", "wesp.income"], ["BR", "IN"])
mundi.provenance("wpp.population", ["BR"])  # source, reference date and licence
```

## hdr

The provider `hdr` has the indicators of the
[Human Development Report 2026](https://hdr.undp.org/data-center/documentation-and-downloads),
composite indices, 1990 to 2025. It covers 195 countries and the World (`XX`); the other
groups of the report are left out.

```python
mundi.select(["hdr.hdi", "hdr.hdi_rank", "hdr.hdi_group"], ["BR", "PT", "XX"])
mundi.select(["hdr.hdi"], ["BR"], year=range(1990, 2026))
```

Each indicator has two forms under one name. With `year=`, the value of that year, from 1990 to
2025 (`ihdi` starts in 2010), missing where the source has none. Without it, the most recent
value of each country, if it is from 2016 or later; an older one is left out and stays in the
series. `mundi.provenance` gives the year of each value, in `ref`. In this release every most
recent value is of 2025, except that Syria has `ihdi` only up to 2015, so it is left out.

`hdi_rank` and `hdi_group` are only in this form and are of 2025. They are for the 193
countries with an HDI value. Countries with the same value share a rank, as in the source
(Brazil, Colombia and Azerbaijan are 83). `hdi_group` is a category with the levels
`very_high`, `high`, `medium` and `low`, in the order of the source.

The values are the ones of the source, not rounded. The HDI caps life expectancy at 85 years,
expected schooling at 18 years and GNI per capita at $75,000; the columns of the components are
not capped. `gni_per_capita_ppp` is in 2021 PPP dollars.

| Column | Unit | HDR code | Countries |
| --- | --- | --- | --- |
| `expected_schooling_years` | years | `eys` | 195 |
| `gdi` | ratio | `gdi` | 184 |
| `gii` | index, 0 to 1 | `gii` | 181 |
| `gni_per_capita_ppp` | 2021 PPP$ | `gnipc` | 193 |
| `hdi` | index, 0 to 1 | `hdi` | 193 |
| `hdi_f` | index, 0 to 1 | `HDI_f` | 184 |
| `hdi_m` | index, 0 to 1 | `HDI_m` | 184 |
| `ihdi` | index, 0 to 1 | `ihdi` | 176 |
| `life_expectancy` | years | `le` | 195 |
| `mean_schooling_years` | years | `mys` | 193 |
| `phdi` | index, 0 to 1 | `phdi` | 156 |

`life_expectancy` is also a column of `wdi`, so with both installed use the
qualified name, `hdr.life_expectancy`.

The territory follows UNDP. Hong Kong (SAR) is a country apart from China, Macao and Kosovo are
not in the source, and Table 1 of the report of 2026 has no note on Serbia (annexes up to 2018
said that it includes Kosovo).

## wup

The provider `wup` has the cities of the
[World Urbanization Prospects 2025](https://population.un.org/wup/): 16,828 cities in 194
countries, 1975 to 2050. A city here is an urban centre of the Degree of Urbanization, a dense
cluster of at least 50,000 people drawn from a population grid. It ignores administrative
borders, so a city is not a municipality: São Paulo has 18.9 million people here and the
municipality about 12 million, and São Gonçalo is a city of its own, apart from Rio de Janeiro.
The numbers do not compare with the ones of the older editions, which used the definition of
each country.

A city is a region of type `city` with the id `XX-WUP:<code>`, where the code is the `City_Code`
of the source (`XX-WUP:7303` is São Paulo). Its `country_id` is the country of the source, and
the overlay `wup_country` links the city to it. Cities do not cover their country, so a city has
no parent and the sum of the cities of a country is not its population: `aggregate` refuses to
sum over `wup_country`.

```python
mundi.regions(country="BR", type="city")
mundi.search("São Paulo", country="BR", types="city")
mundi.select(["wup.population", "wup.area"], ["XX-WUP:7303"], year=[2025, 2050])
```

| Column | Unit | Universe |
| --- | --- | --- |
| `population` | persons, on 1 July | region (2025) and historic |
| `area` | km2 | region (2025) and historic |
| `density` | persons per km2 | region (2025) |
| `built_up_area` | km2 | region (2025) |
| `latitude`, `longitude` | degrees, centre weighted by population | region (2025) |
| `is_capital` | boolean | region (2025) |
| `population_plausibility` | `high`, `moderate`, `low` | region (2025) |

The historic columns have a row every five years, 1975 to 2050, for the years in which the city
has 50,000 people or more; the source interpolates the years between, so they are not shipped.
`mundi.provenance` says `estimated` up to 2025 and `projected` after it, with the 1 July of the
year in `ref`. A city that reaches 50,000 people only in a projection (3,637 of them) has no
value without `year=`. The values are the ones of the source; the population is its `Pop` in
thousands times 1000.

Names are the `City_Name` of the source, some in local script. When a capital is written as
`Tōkyō (Tokyo)`, the name is `Tōkyō` and `Tokyo` is an alias that `mundi.search` finds. Any other
parenthesis stays in the name (`Frankfurt (Oder)`). 190 names repeat inside a country in 2025
(two Campo Grande in Brazil), so find a city by name with `mundi.search(name, country=...,
types="city")` and take the id. `mundi.code` does not return cities: it reads the spine only, so
`mundi.code("Luxembourg")` and `mundi.code("Singapore")` stay the countries.

Hong Kong, Macao, Taiwan, Kosovo and the French overseas departments have their own cities, in
their own countries.

## codps

The provider `codps` has the population by sex and age from the Common Operational Datasets on
population statistics (COD-PS) that OCHA and UNFPA publish on the
[Humanitarian Data Exchange](https://data.humdata.org/): Argentina, Bolivia, Chile, Colombia,
Costa Rica, Cuba, the Dominican Republic, Ecuador, El Salvador, Guatemala, Honduras, Haiti,
Mexico, Nicaragua, Panama, Paraguay, Peru, Uruguay and Venezuela, each with its first-level units
(351). Brazil is not here: its census of 2022 is in `censo2022`, from IBGE. There is one edition
per country, the most recent one on HDX on 2026-12-17, as it was published.

```python
mundi.select(["codps.population", "codps.pop_f_65"], ["AR", "AR-B", "CL-RM"])
mundi.select(["codps.census_population"], ["VE", "PA"])
mundi.provenance("codps.population", ["AR"])  # reference date and method
```

The count of Panama leaves out 137,792 people that the office added from administrative records,
without their sex, age or place.

**The reference years differ by country** (`mundi.provenance` gives them in `ref`; the files give
a year, so `ref` is the last day of it, except for the censuses: the reference date in Venezuela, and
the first day of the count, 8 January to 6 March 2023, in Panama):

| Year | Countries |
| --- | --- |
| 2011 | Venezuela (census) |
| 2020 | Ecuador, Nicaragua |
| 2021 | Argentina, Costa Rica |
| 2022 | Bolivia, Chile |
| 2023 | Dominican Republic, Panama (census), Paraguay, Uruguay |
| 2024 | Cuba, El Salvador, Guatemala, Haiti, Honduras, Mexico, Peru |
| 2025 | Colombia |

Do not compare the countries without allowing for that. Most figures are **projections** made by
the national statistics offices, some with UNFPA, from a census that can be 10 or 20 years old
(Argentina and Ecuador come from the census of 2010, Costa Rica from 2011, Paraguay from 2002).
The nature of each file is in `codps/curated/countries.csv`, with the place where each file says
it. The HDX tag says Census for Guatemala, Honduras and Uruguay; the metadata sheet of each file
and the notes of the dataset say projection, and that is what the provider follows.

**Projections and census counts are in separate columns.** A projection is in `population`,
`population_f`, `population_m` and the `pop_f_*` and `pop_m_*` columns, with the method
`projected`. A census count has the same names with the prefix `census_` and the method
`observed`: it is Panama (census of 2023) and Venezuela (census of 2011). A region has one kind or
the other, never both.

**Age groups** have the names of `wpp`: `pop_f_0_4` to `pop_f_95_99` for the closed groups of five
years that the country publishes (the male ones are `pop_m_*`; Ecuador's `0` and `1-4` are added up
as `0_4`). The last group of each country is open and differs: 65+ in Venezuela, 70+ in Guatemala,
75+ in Costa Rica, 80+ in most, 85+ in Mexico, 90+ in Uruguay and 100+ in Argentina, Colombia,
Cuba and Panama. The three columns `pop_f_65`, `pop_f_80` and `pop_f_100` (and `pop_m_*`) are the
sum of the published groups from that age on. They overlap the closed groups on purpose, and are
missing where the groups of a country have no boundary at that age: Guatemala has no `pop_f_80`,
and only Argentina, Colombia, Cuba and Panama have `pop_f_100`.

The figures are the ones of the source, not rounded, and not adjusted to the other providers. The
sources have the following gaps, each with its row and reason in `codps/curated/exceptions.csv`:

- Paraguay: the total of each row and age group is larger than the sum of female and male, by 0.03
  percent for the country. `population` is the total as published.
- Uruguay: the age groups add up to 8 to 12 persons less than the total of each unit (170 for the
  country), because the source truncated its cells. The open columns are sums of the groups.
- Dominican Republic: the national file holds one region, so the country row is the sum of its ten
  regions.
- Argentina: one male column of the first level is misspelled in the source (`M_00Plus` for
  `M_100Plus`) and is read by name.
- Nicaragua: the two autonomous regions are both called Las Minas in the file; they are told
  apart by their codes and by their municipalities.

**Units that differ from the spine** (`territory_basis` is `as_reported`):

- `PE-LIM` is the department of Lima and includes the Municipalidad Metropolitana de Lima, so
  `PE-LMA` has no value.
- `PA-1` (Bocas del Toro) includes the comarca Naso Tjër Di, created in 2020: the census tables
  of INEC do not separate it, so `PA-NT` has no value.
- The federal dependencies of Venezuela, `VE-W`, are not in the file and have no value.
- The zona no delimitada of Ecuador (41,907 persons in 2020) has no region. It is dropped (see
  `_mundi_dropped`) and stays in the figures of `EC`, so the provinces of Ecuador add up to less
  than the country.

The codes of the files are not ISO 3166-2, even where they look alike (the numbers of Paraguay,
Cuba and Chile differ), so each unit was matched to its region by name, in
`codps/curated/units.csv`.

The code is MIT; the data keeps the terms of its sources, see `NOTICE`. The United Nations
does not endorse this package.
