# mundi-data-un

United Nations data for [mundi](https://github.com/fabiommendes/mundi):

- `wpp`: population by sex and 5-year age group, 1950 to 2100, from World Population
  Prospects 2024 (CC BY 3.0 IGO).
- `wesp`: the country classifications of World Economic Situation and Prospects 2026, such
  as development group, income group and least developed countries (Copyright United
  Nations, 2026).

```python
import mundi

mundi.select(["wpp.population", "wesp.income"], ["BR", "IN"])
mundi.provenance("wpp.population", ["BR"])  # source, reference date and licence
```

The code is MIT; the data keeps the terms of its sources, see `NOTICE`. The United Nations
does not endorse this package.
