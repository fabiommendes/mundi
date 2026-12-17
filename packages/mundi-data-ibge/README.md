# mundi-data-ibge

IBGE data for [mundi](https://github.com/fabiommendes/mundi):

- `dtb`: the Brazilian territorial division (Divisão Territorial Brasileira 2025):
  macro-regions, intermediate and immediate regions, municipalities, districts and
  subdistricts, plus the meso and micro-regions that IBGE dropped after 2022.
- `censo2022`: the resident population of the 2022 census, total and by sex and 5-year age
  group, for Brazil, the macro-regions, the states and the 5570 municipalities of that year.
- `ibgepop`: the yearly population estimates (Estimativas de População, SIDRA table 6579)
  of Brazil, the macro-regions, the states and the municipalities, 2001 to 2026. There is no
  estimate for 2007, 2010, 2022 and 2023.
- `ibgegdp`: the GDP of Brazil, the macro-regions, the states and the municipalities, 2002 to
  2023 (Produto Interno Bruto dos Municípios, SIDRA table 5938, reference 2010): `gdp`,
  `taxes_on_products`, `gva` (gross value added) and its four parts, `gva_agriculture`,
  `gva_industry`, `gva_services` (without public administration) and
  `gva_public_administration`. Values are in reais at current prices, so years do not compare
  without a deflator. The source gives thousands of reais, so every value is a multiple of 1000.
  Negative taxes and value added are real and are kept. A municipality has no value before its
  first year. In 2022 and 2023 the source holds the GDP only: the other columns are missing
  for those years, and without `year=` they hold 2021, the latest year with a figure. The levels
  add up within the rounding of the source: municipalities to their state by up to R$ 24,000,
  states to macro-regions and those to Brazil by up to R$ 2,000. IBGE revises past years (the
  API dates 2021 to 2023 at 2025-12-19), so the last years can still change.

```python
import mundi

mundi.code("Brazil/MUN:Brasília")  # 'BR-MUN:5300108'
mundi.code("BR-MUN6:530010")       # the code without its check digit, as DATASUS uses
mundi.regions(country="BR", admin_level=2)  # the 5571 municipalities
mundi.region("BR")["censo2022.population"]  # 203080756, on 1 August 2022

mundi.region("BR-MUN:5300108")["ibgepop.population"]                    # the latest year
mundi.select(["ibgepop.population"], ["BR-DF"], year=range(2001, 2027))  # the series
mundi.select(["ibgegdp.gdp"], ["BR-MUN:5300108"], year=2021)  # R$ 286,943,782,000, current prices
```

The code is MIT; the data keeps the terms of its source, see `NOTICE`. IBGE does not
endorse this package.
