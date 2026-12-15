# mundi-spine

The regions that every [mundi](https://github.com/fabiommendes/mundi) data package shares:
ids, names, codes and hierarchy of countries, ISO 3166-2 subdivisions, continents and UN
M49 areas. It ships one read-only SQLite file and no code of its own.

You do not need to install it by hand: `mundi` depends on it.

```python
import mundi

mundi.code("Brazil")        # 'BR'
mundi.region("BR").children()
```

The code is MIT. The data comes from pycountry (LGPL-2.1), the United Nations M49 standard
and curated tables; see `NOTICE` and `LICENSE.LGPL-2.1.txt`.
