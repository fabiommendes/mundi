# mundi-data-worldbank

World Bank data for [mundi](https://github.com/fabiommendes/mundi), in two providers: `wdi`, the
World Development Indicators, and `wgi`, the Worldwide Governance Indicators (see the end).

The provider `wdi` has 41 indicators of the
[World Development Indicators](https://datatopics.worldbank.org/world-development-indicators/),
release of 2026-11-11, and the income group of each economy. It covers 216 countries and the
World (`XX`), except in `gini`.

```python
import mundi

mundi.select(["wdi.life_expectancy", "wdi.income"], ["BR", "PT", "XX"])
mundi.select(["wdi.life_expectancy"], ["BR", "PT"], year=range(2000, 2025))
```

## The year of a value

Each indicator has two forms under one name:

- With `year=`, the value of that year, from 1960 to 2025. It is missing where the source has no
  value.
- Without it, the most recent value of each country, if it is from 2016 or later. An older value is
  left out, and is still in the series.

So the values of one column, or of one row, can come from different years. `mundi.provenance`
gives the year of each one, in `ref`. Only the year of `ref` has a meaning:

```python
mundi.provenance("wdi.gini", ["BR", "PT", "US"])["ref"].dt.year
```

To compare countries in one year, use `year=`.

## Columns

The values are the ones of the source, not rounded. A percentage goes from 0 to 100.

| Column | Unit | WDI code | Countries | Producers |
| --- | --- | --- | --- | --- |
| `basic_sanitation_access` | % of population | `SH.STA.BASS.ZS` | 213 | WHO/UNICEF Joint Monitoring Programme (JMP) for Water Supply, Sanitation and Hygiene |
| `basic_water_access` | % of population | `SH.H2O.BASW.ZS` | 214 | WHO/UNICEF Joint Monitoring Programme (JMP) for Water Supply, Sanitation and Hygiene |
| `birth_rate` | per 1,000 people | `SP.DYN.CBRT.IN` | 216 | United Nations; National Statistical Offices; Eurostat |
| `co2_per_capita` | t CO2e per person | `EN.GHG.CO2.PC.CE.AR5` | 203 | Joint Research Centre; International Energy Agency |
| `death_rate` | per 1,000 people | `SP.DYN.CDRT.IN` | 216 | United Nations; National Statistical Offices; Eurostat |
| `diabetes_prevalence` | % of population aged 20-79 | `SH.STA.DIAB.ZS` | 209 | International Diabetes Federation |
| `education_spending_pct_gdp` | % of GDP | `SE.XPD.TOTL.GD.ZS` | 190 | UNESCO Institute for Statistics |
| `electricity_access` | % of population | `EG.ELC.ACCS.ZS` | 214 | World Bank |
| `exports_pct_gdp` | % of GDP | `NE.EXP.GNFS.ZS` | 187 | National Statistical Offices; Central Banks; World Bank |
| `fertility_rate` | births per woman | `SP.DYN.TFRT.IN` | 216 | United Nations; National Statistical Offices; Eurostat |
| `gdp` | current US$ | `NY.GDP.MKTP.CD` | 211 | National Statistical Organizations; Central Banks; Organisation for Economic Co-operation and Development; World Bank |
| `gdp_constant` | constant 2015 US$ | `NY.GDP.MKTP.KD` | 208 | National Statistical Organizations; Central Banks; Organisation for Economic Co-operation and Development; World Bank |
| `gdp_growth` | % per year | `NY.GDP.MKTP.KD.ZG` | 210 | National Statistical Organizations; Central Banks; Organisation for Economic Co-operation and Development; World Bank |
| `gdp_per_capita` | current US$ | `NY.GDP.PCAP.CD` | 211 | National Statistical Organizations; Central Banks; Organisation for Economic Co-operation and Development; World Bank |
| `gdp_per_capita_ppp` | current international $ | `NY.GDP.PCAP.PP.CD` | 199 | International Comparison Program; Eurostat; Organisation for Economic Co-operation and Development; World Bank |
| `gdp_ppp` | current international $ | `NY.GDP.MKTP.PP.CD` | 199 | International Comparison Program; Eurostat; Organisation for Economic Co-operation and Development; World Bank |
| `gini` | index, 0 to 100 | `SI.POV.GINI` | 147 | Poverty and Inequality Platform |
| `gni_per_capita` | current US$ | `NY.GNP.PCAP.CD` | 203 | National Statistical Organizations; Central Banks; Organisation for Economic Co-operation and Development; World Bank |
| `health_spending_pct_gdp` | % of GDP | `SH.XPD.CHEX.GD.ZS` | 193 | World Health Organization |
| `health_spending_per_capita` | current US$ | `SH.XPD.CHEX.PC.CD` | 193 | World Health Organization |
| `hiv_prevalence` | % of population aged 15-49 | `SH.DYN.AIDS.ZS` | 153 | UNAIDS |
| `hospital_beds_per_1000` | per 1,000 people | `SH.MED.BEDS.ZS` | 157 | World Health Organization |
| `imports_pct_gdp` | % of GDP | `NE.IMP.GNFS.ZS` | 187 | National Statistical Offices; Central Banks; World Bank |
| `infant_mortality` | per 1,000 live births | `SP.DYN.IMRT.IN` | 196 | UN Inter-agency Group for Child Mortality Estimation |
| `inflation` | % per year | `FP.CPI.TOTL.ZG` | 190 | International Monetary Fund |
| `internet_users_pct` | % of population | `IT.NET.USER.ZS` | 207 | International Telecommunication Union |
| `labor_force_participation` | % of population aged 15 and over | `SL.TLF.CACT.ZS` | 186 | International Labour Organization |
| `land_area` | km2 | `AG.LND.TOTL.K2` | 215 | Food and Agriculture Organization of the United Nations |
| `life_expectancy` | years | `SP.DYN.LE00.IN` | 216 | United Nations; National Statistical Offices; Eurostat |
| `life_expectancy_f` | years | `SP.DYN.LE00.FE.IN` | 216 | United Nations; National Statistical Offices; Eurostat |
| `life_expectancy_m` | years | `SP.DYN.LE00.MA.IN` | 216 | United Nations; National Statistical Offices; Eurostat |
| `literacy_rate` | % of population aged 15 and over | `SE.ADT.LITR.ZS` | 119 | UNESCO Institute for Statistics |
| `maternal_mortality` | per 100,000 live births | `SH.STA.MMRT` | 194 | World Health Organization; UN Children's Fund; UN Population Fund; World Bank |
| `measles_immunization` | % of children aged 12-23 months | `SH.IMM.MEAS` | 193 | World Health Organization; UN Children's Fund |
| `nurses_per_1000` | per 1,000 people | `SH.MED.NUMW.P3` | 196 | World Health Organization; Organisation for Economic Co-operation and Development |
| `physicians_per_1000` | per 1,000 people | `SH.MED.PHYS.ZS` | 187 | World Health Organization; Organisation for Economic Co-operation and Development |
| `poverty_rate` | % of population | `SI.POV.DDAY` | 147 | Poverty and Inequality Platform |
| `tuberculosis_incidence` | per 100,000 people | `SH.TBS.INCD` | 208 | World Health Organization |
| `under5_mortality` | per 1,000 live births | `SH.DYN.MORT` | 196 | UN Inter-agency Group for Child Mortality Estimation |
| `unemployment_rate` | % of labor force | `SL.UEM.TOTL.ZS` | 186 | International Labour Organization |
| `urban_population_pct` | % of population | `SP.URB.TOTL.IN.ZS` | 216 | United Nations |

`Countries` is the number of countries with a most recent value. The producers are the ones that
the World Bank credits in the metadata of the series.

`wdi.income` has the groups `high`, `upper_middle`, `lower_middle` and `low`, like `wesp.income`.
They are the ones in force from 1 July 2026 to 30 June 2027 (fiscal year 2027 of the World Bank),
set from the GNI per capita of 2025. The release does not say the period: it was confirmed
against the [list of the World
Bank](https://datahelpdesk.worldbank.org/knowledgebase/articles/906519-world-bank-country-and-lending-groups).

Some columns need care:

- `gdp_constant` is in US$ of 2015, and `poverty_rate` uses a line of $3.00 a day at 2021 prices.
  Both change when the World Bank revises them.
- `poverty_rate` and `gini` come from surveys of income in some countries and of consumption in
  others.
- `hiv_prevalence` is 0.1 where the source has "below 0.1".
- `unemployment_rate`, `labor_force_participation`, `maternal_mortality` and others are estimates
  of a model. The source does not mark which values are estimated, so the method in
  `mundi.provenance` is `estimated` for all of them.
- `population` is not here: the World Bank takes most of it from the United Nations. Use
  `wpp.population`, of `mundi-data-un`.

## Territories

The World Bank decides what each country covers. It is not the same in all the columns, and it
is not a position of mundi on any dispute. According to the notes of the source:

- Serbia (`RS`) leaves out Kosovo in most indicators from 1999 on. Kosovo is `XK`.
- China (`CN`) leaves out Hong Kong (`HK`), Macao (`MO`) and Taiwan. The source has no values for
  Taiwan (`TW`).
- Georgia, Moldova and Cyprus: the national accounts leave out Abkhazia and South Ossetia,
  Transnistria, and the area that the government of Cyprus does not control. The demographic
  indicators of Georgia and Moldova include those areas.
- Morocco: the national accounts include Western Sahara.
- Ukraine and Russia: the national accounts follow the official statistics of each country.
- Tanzania: the national accounts cover the mainland only.
- France: the demographic indicators include French Guiana, Guadeloupe, Martinique and Réunion.
- Sudan leaves out South Sudan, in the national accounts only after 9 July 2011. Indonesia
  includes Timor-Leste until 1999.

Jersey and Guernsey have no values, because the source only has the two together. The groups of
countries of the World Bank are left out as well. `wdi/curated/economies.csv`, in the repository,
has the region of each entity of the source, or the reason it is left out.

## A new release

The source is the dated Excel file of the
[WDI archives](https://datatopics.worldbank.org/world-development-indicators/wdi-archives.html).
The usual `WDI_CSV.zip` has no version and changes at each release, so it cannot be pinned by its
hash. To update, add the new file to `wdi/sources.toml`, change the constants at the top of
`wdi/prepare.py` and run it. It fails with the list of indicators whose name, licence or producer
changed, and of entities that are new or gone.

## wgi: Worldwide Governance Indicators

The provider `wgi` has the
[Worldwide Governance Indicators](https://www.worldbank.org/en/publication/worldwide-governance-indicators)
of the 2026 update, for 1996 to 2025: every two years until 2002 and every year after that. It
covers 215 countries.

```python
import mundi

mundi.select(["wgi.rule_of_law", "wgi.rule_of_law_se"], ["BR", "PT", "DK"])
mundi.select(["wgi.control_of_corruption"], ["BR"], year=range(2015, 2026))
```

Each of the six dimensions has three columns, and each column has the two forms of `wdi` (see "The
year of a value"): with `year=` the value of that year, and without it the most recent one, if it
is from 2016 or later. In this release every most recent value is from 2025, except for the voice and
accountability of American Samoa and Guam (2024) and of Anguilla, Bermuda, the Virgin Islands
(U.S.), Martinique and Réunion (2017).

- `<dimension>`: the governance estimate. A standard normal scale, with mean near 0 and values from
  about -2.5 to 2.5. Higher is better governance.
- `<dimension>_se`: the standard error of the estimate.
- `<dimension>_score`: the estimate on a scale from 0 to 100, between a best and a worst case that
  are fixed for each dimension and year. 100 is the best.

| Dimension | Column | Sheet | Countries |
| --- | --- | --- | --- |
| Voice and Accountability | `voice_and_accountability` | `va` | 215 |
| Political Stability and Absence of Violence/Terrorism | `political_stability` | `pv` | 215 |
| Government Effectiveness | `government_effectiveness` | `ge` | 213 |
| Regulatory Quality | `regulatory_quality` | `rq` | 213 |
| Rule of Law | `rule_of_law` | `rl` | 215 |
| Control of Corruption | `control_of_corruption` | `cc` | 215 |

`Countries` is the number of countries with a most recent value. New Caledonia and French
Polynesia have no government effectiveness and no regulatory quality. The bounds of the 90%
intervals, the number of sources of each value and the means of the data sources are in the file of
the World Bank and are not here. The bounds of the estimate are close to the estimate plus and minus 1.645 standard errors.

### What the numbers are

- The estimate is an index made from perceptions: the WGI combine 35 data sources, from household
  and firm surveys and expert assessments, with a statistical model. The World Bank describes them
  as "annual composite indicators based on perceptions of governance quality". They are not a count
  of anything.
- The standard error matters when countries are compared. The documentation says: "When comparing
  governance scores between two countries, it is important to take margins of error into account.
  A useful rule of thumb is that if the two confidence intervals overlap, the difference is not
  statistically, or likely practically, significant". It says the same of the change of one
  country over time, and that most year-to-year movements are small against their margins.
- The numbers of this release do not compare with the ones of editions before the 2025 change of
  methodology. The World Bank revised the method in 2025 ("The Worldwide Governance Indicators:
  2025 Methodology Revision", listed in the documentation) and says that "this release of the WGI
  supersedes previous releases". Its documentation does not say in so many words that the old and
  new numbers cannot be compared, so this is a reading of those two facts: do not mix the values of
  this package with the ones of an older copy of the dataset. Within this release the years are
  comparable, with the margins in mind.
- The source gives the year of the data, not a date: `mundi.provenance` has 31 December of that
  year in `ref`, and the method is `estimated`.

Documentation: <https://www.worldbank.org/en/publication/worldwide-governance-indicators/documentation>.

### Territories

The list of economies is the one of `wdi` (see "Territories"), with these differences, all in
`wgi/curated/economies.csv`:

- Anguilla, the Cook Islands, French Guiana, Martinique, Niue, Réunion and Taiwan (`TW`) have
  values here and none in `wdi`. Jersey (`JE`) has values here too: the source has Jersey alone
  with no Guernsey, while `wdi` has the Channel Islands together and drops them.
- The Netherlands Antilles (a former entity, with values up to 2017) are left out: the territory
  was dissolved in 2010 and the spine has no region for it.
- Kosovo (`XK`) is an economy of its own, as in `wdi`. Hong Kong (`HK`) and Macao (`MO`) are apart
  from China.

### A new release

The source is the dated Excel file of the 2026 update, which the data page of the project links.
The CSV of the databank (`WGI_CSV.zip`) has the same data, but its address has no version, so its
hash cannot be pinned. To update, add the new file to `wgi/sources.toml`, change the constants at
the top of `wgi/prepare.py` and run it. It fails with the list of sheets, columns, missing-value
marks and economies that are new or gone.

The code is MIT and the data is CC BY 4.0, see `NOTICE`.
