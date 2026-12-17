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

The code is MIT; the data keeps the terms of its sources, see `NOTICE`. The United Nations
does not endorse this package.
