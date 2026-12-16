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

```python
import mundi

mundi.code("Brazil/MUN:Brasília")  # 'BR-MUN:5300108'
mundi.code("BR-MUN6:530010")       # the code without its check digit, as DATASUS uses
mundi.regions(country="BR", admin_level=2)  # the 5571 municipalities
mundi.region("BR")["censo2022.population"]  # 203080756, on 1 August 2022

mundi.region("BR-MUN:5300108")["ibgepop.population"]                    # the latest year
mundi.select(["ibgepop.population"], ["BR-DF"], year=range(2001, 2027))  # the series
```

The code is MIT; the data keeps the terms of its source, see `NOTICE`. IBGE does not
endorse this package.
