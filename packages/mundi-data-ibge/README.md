# mundi-data-ibge

IBGE data for [mundi](https://github.com/fabiommendes/mundi):

- `dtb`: the Brazilian territorial division (Divisão Territorial Brasileira 2025):
  macro-regions, intermediate and immediate regions, municipalities, districts and
  subdistricts, plus the meso and micro-regions that IBGE dropped after 2022.

```python
import mundi

mundi.code("Brazil/MUN:Brasília")  # 'BR-MUN:5300108'
mundi.code("BR-MUN6:530010")       # the code without its check digit, as DATASUS uses
mundi.regions(country="BR", admin_level=2)  # the 5571 municipalities
```

The code is MIT; the data keeps the terms of its source, see `NOTICE`. IBGE does not
endorse this package.
