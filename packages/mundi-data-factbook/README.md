# mundi-data-factbook

Data from the CIA World Factbook for [mundi](https://github.com/fabiommendes/mundi). The provider
`factbook` has 29 numbers and 8 texts for up to 243 regions (countries, `XX` for the World and
`FR-CP`, Clipperton Island), from the last edition of the Factbook, 2026-01-22. The Factbook ended
on 2026-02-04, so this is its final data and it will not be updated.

```python
import mundi

mundi.select(["factbook.population", "factbook.area", "factbook.capital"], ["BR", "PT", "XX"])
mundi.provenance("factbook.population", ["BR", "PT"])["ref"].dt.year
```

The package has no historic universe: the profiles give at most a few recent years of a number.

## The year of a value

Each number is the most recent value of the profile. A profile can give several years (military
spending has five), and the values of one column come from different years: `mundi.provenance`
gives the year in `ref`. Two rules:

- A value without a date in the source (areas, coastlines, elevations and others) has the date of
  the edition, 2026-01-22.
- A value that is more than 10 years older than the edition, before 2016, is left out.

## Numbers

Units are plain: `km2`, `km`, `m`, `kWh`, `barrels`, not "million" or "billion". The source writes
"1.15 billion" and the column has 1150000000. A percentage goes from 0 to 100. `Regions` is the
number of regions with a value.

| Column | Unit | Where in the profile | Regions |
| --- | --- | --- | --- |
| `agricultural_land_pct` | % of land area | Geography / Land use / agricultural land | 238 |
| `airports` | airports | Transportation / Airports / text | 231 |
| `alcohol_consumption_per_capita` | liters of pure alcohol per person | People and Society / Alcohol consumption per capita / total | 189 |
| `arable_land_pct` | % of land area | Geography / Land use / agricultural land: arable land | 227 |
| `area` | km2 | Geography / Area / total or text | 243 |
| `coastline` | km | Geography / Coastline / text | 237 |
| `electricity_consumption` | kWh | Energy / Electricity / consumption | 210 |
| `energy_consumption_per_capita` | Btu per person | Energy / Energy consumption per capita / text | 194 |
| `forest_pct` | % of land area | Geography / Land use / forest | 236 |
| `highest_elevation` | m | Geography / Elevation / highest point | 241 |
| `irrigated_land` | km2 | Geography / Irrigated land / text | 110 |
| `land_area` | km2 | Geography / Area / land | 242 |
| `latitude` | degrees | Geography / Geographic coordinates / text | 240 |
| `longitude` | degrees | Geography / Geographic coordinates / text | 240 |
| `lowest_elevation` | m | Geography / Elevation / lowest point | 240 |
| `mean_elevation` | m | Geography / Elevation / mean elevation | 169 |
| `median_age` | years | People and Society / Median age / total | 229 |
| `merchant_ships` | ships | Transportation / Merchant marine / total | 187 |
| `military_spending_pct_gdp` | % of GDP | Military and Security / Military expenditures / text | 167 |
| `mobile_subscriptions` | subscriptions | Communications / Telephones - mobile cellular / total subscriptions or text | 219 |
| `net_migration_rate` | per 1,000 people | People and Society / Net migration rate / text | 227 |
| `obesity_prevalence` | % of adults | People and Society / Obesity - adult prevalence rate / text | 190 |
| `oil_production` | barrels per day | Energy / Petroleum / total petroleum production | 119 |
| `oil_reserves` | barrels | Energy / Petroleum / crude oil estimated reserves | 100 |
| `population` | persons | People and Society / Population / total or text | 243 |
| `public_debt_pct_gdp` | % of GDP | Economy / Public debt / text | 195 |
| `railways_length` | km | Transportation / Railways / total or text | 82 |
| `tobacco_use_prevalence` | % of adults | People and Society / Tobacco use / total | 168 |
| `water_area` | km2 | Geography / Area / water | 237 |

The doc of each column in `mundi.columns()` says how the source writes it and what is not kept
(the name of the highest point, the electrified length of the railways).

## Texts

The table `descriptions` has the texts as the source writes them, without HTML: tags are removed,
entities decoded and spaces collapsed. They are dated with the edition. The shares inside
`languages`, `religions` and `ethnic_groups` are not read.

| Column | Where in the profile | Regions |
| --- | --- | --- |
| `capital` | Government / Capital / name | 231 |
| `climate` | Geography / Climate / text or Climate | 242 |
| `ethnic_groups` | People and Society / Ethnic groups / text | 234 |
| `government_type` | Government / Government type / text | 235 |
| `languages` | People and Society / Languages / text or Languages | 235 |
| `natural_resources` | Geography / Natural resources / text | 241 |
| `religions` | People and Society / Religions / text | 233 |
| `terrain` | Geography / Terrain / text or terrain | 241 |

## How the profiles are read

The reader of each column accepts a short list of forms and nothing else. A text that does not
match a form in full makes `prepare.py` fail with the profile, the column and the text, and no
number is taken out of a text that a form does not match. Years are checked too: the source has
typos, such as a year of 7172. The odd texts are in `factbook/curated/texts.csv`, each with the
raw text of the source, so a change of the text fails as well. That table has 65 rows: 44 give a
value and 21 say why there is none. Where the source gives two figures, the choice is in the row.
For example, France has two areas and the first, with the overseas regions, is the one used.

Some texts are read as a rule and not by a row of that table:

- `uninhabited` and `no permanent inhabitants` are a population of 0.
- `0 km (landlocked)` is a coastline of 0.
- `NA` and `not available` are no value.
- A total followed by its parts, as `5,835 km (mainland 1,777 km; islands 4,058 km)`, is the total
  when the parts add up to it.
- Coordinates in degrees and minutes are decimal degrees with 4 decimals, about 10 m.

## Regions

The codes of the Factbook are GEC (the former FIPS 10-4), not ISO: `gm` is Germany, `au` is
Austria and `sf` is South Africa. `factbook/curated/profiles.csv` maps each of the 261 profiles to
a region, and `prepare.py` checks the map against the name of the profile and its internet country
code. 12 profiles have no region and are in `_mundi_dropped`: the five oceans, the European Union,
Ashmore and Cartier Islands, the Coral Sea Islands, Akrotiri, Dhekelia and the Paracel and
Spratly Islands.

Three regions have more than one profile: `PS` (Gaza Strip and West Bank), `SJ` (Svalbard and Jan
Mayen) and `UM` (the seven islands in one profile, Wake Island and Navassa Island). A number that
adds up (population, areas, coastline, counts) is the sum when every profile has a value from the
same year, and is missing otherwise. Any other column, such as a median age or an elevation, is
missing for these regions, and so are their texts. For example, `SJ` has no population: the
population of Jan Mayen is "no permanent inhabitants", which has no date, and the one of Svalbard
is from 2025.

## Territories

Values are as the source reports them, and the tables declare `territory_basis = "as_reported"`.
It is not a position of mundi on any dispute.

- France: the source gives the overseas regions (`GF`, `GP`, `MQ`, `RE`, `YT`) in the profile of
  France, and they have no profile. The areas are the first figure, which includes them, and
  the note of the airports says it includes them too. For the other columns the source does not
  say, and the values are as it reports them.
- Serbia (`RS`) and Kosovo (`XK`) have a profile each, and the areas do not overlap. The
  declaration `overlap_basis = "listed"` is there for the pair.
- Gaza Strip and West Bank give the same numbers for the electricity, the energy, the petroleum and
  the mobile subscriptions, each covering both. Those numbers are left out of `PS`, as is the
  irrigated land, which has the same text and a date of 2013.
- The merchant fleet of France includes Monaco, which has its own value. It is left out for `FR`.
- The merchant fleet of the United Kingdom includes the Channel Islands, and the airports of the
  Netherlands include those of Bonaire, Sint Eustatius and Saba. Those have no value of their
  own, so the numbers stay.
- Sint Maarten (`SX`) and Saint Martin (`MF`) both give the coastline of the whole island. It is
  left out of both.
- A figure that leaves part of the country out, as the coastline of Vietnam without its islands,
  is left out as well.

`factbook/curated/notes.csv` has every note of the fields that feed a number, 237 in all, each
with the decision.

## Values left out

- 179 values are older than the limit: 105 of `irrigated_land`, 56 of `railways_length`, 6 of
  `public_debt_pct_gdp`, 5 of `mobile_subscriptions`, 2 of `agricultural_land_pct`, 2 of
  `obesity_prevalence` and one each of `airports`, `forest_pct` and `highest_elevation`.
- 5 values cover another region that has its own value (Gaza Strip and West Bank, France and
  Monaco): 2 of `electricity_consumption`, 2 of `mobile_subscriptions` and one of
  `merchant_ships`.
- 21 values of `PS`, `SJ` and `UM` are missing because a profile has no value or the years differ,
  and 112 because the column does not add up.
- 42 times the source says `NA` or gives no number, as for the water area that is "negligible".

The code is MIT and the data is CC0 1.0, see `NOTICE`.
