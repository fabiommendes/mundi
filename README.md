# mundi

Data about countries and sub-regions of the world (identity, hierarchy,
demography, healthcare, geography and more) as pandas objects.

This is the 1.0 API. Mundi 1.0 is a rewrite: it breaks 0.x in several places,
listed in [Breaking changes from 0.x](#breaking-changes-from-0x). The decisions
behind it are in [`dev/adr/`](dev/adr/).

Every example below that is not marked as skipped runs as a doctest with only
`mundi` and `mundi-spine` installed. Examples that need a data package say which
milestone ships it, and are skipped.

- [Install](#install)
- [Regions and ids](#regions-and-ids)
- [Finding a region: `code()`](#finding-a-region-code)
- [Many regions: `regions()` and `countries()`](#many-regions-regions-and-countries)
- [Region sets](#region-sets)
- [Historic columns: `year=`](#historic-columns-year)
- [Data frames: the `df.mundi` accessor](#data-frames-the-dfmundi-accessor)
- [Shapes: `to_geodataframe()` and `df.mundi.geometry()`](#shapes-to_geodataframe-and-dfmundigeometry)
- [Fuzzy matching: `search()`](#fuzzy-matching-search)
- [Providers, licences and attribution](#providers-licences-and-attribution)
- [Column names: qualified names and `bind`](#column-names-qualified-names-and-bind)
- [Checking the installed data: `verify()`](#checking-the-installed-data-verify)
- [Platform support](#platform-support)
- [Breaking changes from 0.x](#breaking-changes-from-0x)

## Install

```sh
pip install --pre mundi
```

`mundi` depends on `mundi-spine`, which holds the identity and hierarchy of every
region (the *spine*). That is enough for everything in this README except the
examples marked as skipped. Data packages (`mundi-data-*`) add columns such as
population and are installed separately. The extra `mundi[geo]` installs geopandas and
shapely, for the [shapes](#shapes-to_geodataframe-and-dfmundigeometry) of regions.
Mundi needs Python 3.12 or later and pandas 2.2 or later.

```python
>>> import mundi
>>> mundi.__version__
'1.0.0a1'

```

## Regions and ids

A region is identified by its id. Countries use their ISO 3166-1 alpha-2 code,
ISO 3166-2 subdivisions use the ISO code (`BR-PI`), the world is `XX`, and
continents are `XAF`, `XAN`, `XAS`, `XEU`, `XNA`, `XOC` and `XSA`.

`mundi.region(id)` returns a `Region`. Identity columns are attributes. A region
is immutable, and two lookups of the same id give equal objects.

```python
>>> br = mundi.region("BR")
>>> br
Region('BR')
>>> br.name, br.type, br.admin_level
('Brazil', 'country', 0)
>>> br.short_code, br.long_code, br.numeric_code
('BR', 'BRA', '076')
>>> br == mundi.region("BR")
True

```

The identity attributes are `name`, `type`, `subtype`, `country_id`,
`admin_level`, `short_code`, `long_code`, `numeric_code`, `valid_from`,
`valid_to` and `parent_id`. A missing value is `None`. Any other column is
`region["provider.column"]` (see [Column names](#column-names-qualified-names-and-bind)).
An unknown attribute raises `AttributeError`, so `hasattr(br, "shape")` is `False`.

An id that no installed provider defines raises `UnknownRegion`. `region()` takes
ids only. Ids are case-sensitive here; use `code()` for names and for any
spelling that is not the canonical id.

```python
>>> mundi.region("ZZ")
Traceback (most recent call last):
    ...
mundi.errors.UnknownRegion: no region with id 'ZZ'

```

### Hierarchy

Countries are children of the world, `XX`. `parent` is the `default` parent and
`children()` lists the children in a relation (`default` unless you pass another).

```python
>>> br.parent
Region('XX')
>>> mundi.region("XX").parent is None
True
>>> len(br.children())
27
>>> br.children()
RegionSet(['BR-AC', 'BR-AL', 'BR-AM', 'BR-AP', 'BR-BA', ... (27 ids)])
>>> mundi.region("BR-PI").parent
Region('BR')

```

Continents and M49 areas are not parents of countries. They are separate
relations, `continent` and `m49`:

```python
>>> len(mundi.region("XSA").children("continent"))
14
>>> len(mundi.region("XX").children("m49"))
6

```

## Finding a region: `code()`

`mundi.code(query)` turns a string or an integer into a region id. It is exact:
it returns one id, or raises. It never guesses; for fuzzy matching use
[`search()`](#fuzzy-matching-search).

### Ids and codes

`code()` accepts region ids, ISO 3166-1 alpha-2, alpha-3 and numeric codes, and
M49 codes. A numeric code is a string of 1 to 3 digits (zero-padded to 3) or an
integer. Codes and system tags are case-insensitive.

```python
>>> mundi.code("BR"), mundi.code("br"), mundi.code("BRA")
('BR', 'BR', 'BR')
>>> mundi.code("076"), mundi.code("76"), mundi.code(76)
('BR', 'BR', 'BR')
>>> mundi.code("002")
'XX-M49:002'

```

An alias always resolves to the canonical id. `US-PR` is an older way to write
Puerto Rico, whose id is `PR`:

```python
>>> mundi.code("US-PR"), mundi.code("US/PR")
('PR', 'PR')

```

### Names

A single name resolves among the world, the continents and the countries, and
nothing else. Comparison ignores case but keeps accents; if nothing matches that
way, declared aliases are tried (current and former names), and last a form of
the name without accents. White space around a name (a no-break space too) is
ignored, and the typographic quotes `‘`, `’` and `ʼ` count as the apostrophe `'`,
as in the UN sources. This holds for names in paths (`"Brazil / Pará"`) and in
`search()` too; white space inside a name is kept, and a string with nothing but
white space raises `UnknownRegion`.

```python
>>> mundi.code("Brazil"), mundi.code("brazil")
('BR', 'BR')
>>> mundi.code("Cote d'Ivoire"), mundi.code("Côte d'Ivoire"), mundi.code("Côte d’Ivoire ")
('CI', 'CI', 'CI')
>>> mundi.code("World")
'XX'

```

The bare-name rule:

- A name that matches several types resolves by this order: country, then
  continent, then world. `Antarctica` is both a country (`AQ`, in
  ISO 3166-1) and a continent; the country wins. Ask for the other type with a typed head:
  `CONTINENT:Antarctica`.
- M49 areas never resolve by bare name. Use the code (`"002"`, `"XX-M49:002"`) or
  the typed head `M49:Africa`.
- Two matches of the same type raise `AmbiguousRegion`.

```python
>>> mundi.code("Africa"), mundi.code("M49:Africa"), mundi.code("CONTINENT:Africa")
('XAF', 'XX-M49:002', 'XAF')
>>> mundi.code("Antarctica"), mundi.code("CONTINENT:Antarctica")
('AQ', 'XAN')

```

A name that is not a world, a continent or a country raises `UnknownRegion`:

```python
>>> mundi.code("Atlantis")
Traceback (most recent call last):
    ...
mundi.errors.UnknownRegion: no world, continent or country named 'Atlantis'

```

### Subdivisions and paths

A subdivision always needs its country in front, so `Niger` is the country and
`Nigeria/Niger` is the state:

```python
>>> mundi.code("Niger"), mundi.code("Nigeria/Niger")
('NE', 'NG-NI')

```

A path is `head/segment/segment...`. The head is the world, a continent, an M49
area or a country (by id, code or name). Each later segment is `[SYSTEM:]name`.

- An untyped segment may only name an ISO 3166-2 subdivision, at any depth below
  the previous segment, so `France/Ain` and `France/Bas-Rhin` resolve even though
  `Bas-Rhin` sits two levels down. Former names resolve too.
- Every segment below the ISO subdivisions must be typed with a code system:
  `Brazil/MUN:Brasília`. The `MUN` system comes from a data package. Middle
  segments are typed as well: `Brazil/PI/MUN:Bom Jesus/DIST:Bom Jesus`.
- There is no type preference. An untyped answer comes from the spine only, so it
  does not change when you install a package.

```python
>>> mundi.code("France/Ain")
'FR-01'
>>> mundi.code("Cyprus/Pafos"), mundi.code("Cyprus/Baf")
('CY-05', 'CY-05')
>>> mundi.code("Russian Federation/Tjumenskaja oblast'")
'RU-TYU'

```

Data packages add code systems. Here `mundi-data-ibge` (municipalities) and
`mundi-data-datasus` (health regions) are installed:

```python
>>> mundi.code("Brazil/MUN:Brasília")
'BR-MUN:5300108'
>>> mundi.code("Brazil/MG/CIR:Passos")
'BR-CIR:31092'

```

Without the package of its code system, a typed segment raises
`ProviderNotInstalled`, which names the distribution to install:
`provider 'susterr' is not installed: install mundi-data-datasus`.

DATASUS reused some codes for different health regions. The plain code stays with
the old region, which is retired, and the new one has the year of the change:

```python
>>> mundi.code("Brazil/CE/CIR:5ª RS Sobral")
'BR-CIR:23011~2024'
>>> mundi.region("BR-CIR:23011").name
'11ª Região Sobral'

```

An untyped name below the spine raises. With the data package installed, the
error is `UntypedSegmentError` and lists the systems where the name exists, so
you can pick one. Without it, the spine knows no such subdivision and the error
is `UnknownRegion`, which says that regions below ISO 3166-2 subdivisions need a
typed segment `SYSTEM:name` and which packages provide the systems of the country:

```python
>>> mundi.code("Brazil/Brasília")
Traceback (most recent call last):
    ...
mundi.errors.UntypedSegmentError: 'Brasília' below BR is not an ISO 3166-2 subdivision; it exists in the code systems DIST, MUN: write DIST:Brasília

```

### Errors

All lookup errors are in `mundi.errors` and are subclasses of `LookupError` through
`RegionLookupError`:

| Error | When |
|---|---|
| `UnknownRegion` | nothing matches |
| `AmbiguousRegion` | several regions of the same type match; `.candidates` lists their ids |
| `UntypedSegmentError` | an untyped path segment names a region below the spine; `.systems` lists the systems where the name exists |
| `ProviderNotInstalled` | a typed segment or a column needs a provider that is not installed; `.distribution` is the package to install |
| `LegacyIdError` | a 0.x id that is not portable, such as the `BR-SUS:` ids |

A value that is not a `str` or an `int` raises `TypeError`.

```python
>>> mundi.code(["BR"])
Traceback (most recent call last):
    ...
TypeError: code() takes a str or an int, not list

```

## Many regions: `regions()` and `countries()`

`mundi.regions(ids=None, **constraints)` returns a [`RegionSet`](#region-sets).
Without `ids`, the candidates are the regions valid today. Every constraint
narrows the result (they are combined with AND).

```python
>>> len(mundi.countries())
250
>>> len(mundi.regions(country="BR", admin_level=1))
27
>>> mundi.regions(["BR", "AR"])
RegionSet(['AR', 'BR'])

```

Explicit ids reach retired regions and raise `UnknownRegion` for an id no
provider defines. `valid_at=` picks the date for the candidates (an ISO date or a
`datetime.date`; the validity range is half-open, `valid_from <= valid_at <
valid_to`) and cannot be combined with explicit ids.

```python
>>> mundi.regions(["BR", "ZZ"])
Traceback (most recent call last):
    ...
mundi.errors.UnknownRegion: unknown region ids: 'ZZ'
>>> mundi.regions(["BR"], valid_at="2020-01-01")
Traceback (most recent call last):
    ...
ValueError: valid_at applies to regions() without ids; explicit ids reach retired regions

```

### Constraints

| Constraint | Meaning |
|---|---|
| `admin_level=k`, `country=C` | regions of level `k`, regions of country `C` (an id) |
| `cover=True` | with both of the above: also the leaves that stand in for a missing level, so the result partitions the country |
| `parent_id=P` | the `default` children of `P` |
| `continent=X` | the countries of continent `X`, by continent id |
| `m49=A` | every region below M49 area `A`, by M49 area id; areas included |
| `column=value`, `column__op=value` | a filter on an identity column or a data column |
| `bind={...}` | short names to qualified ones for this call |

A wrong id does not give an empty set. An id that names no region raises
`UnknownRegion` in `country=`, `parent_id=`, `continent=` and `m49=` alike, and a region
of the wrong type, such as `country="BR-SP"`, raises `ValueError`. Ids are
not folded to upper case there, so `country="br"` raises; `code()` turns a name or a
code into an id. An operator outside the closed set raises `ValueError` that lists it.

`countries()` is `regions(type="country")` and takes the same constraints, minus
`admin_level`, `country` and `cover`, which raise `TypeError`. It rejects `type=`.

```python
>>> mundi.regions(parent_id="BR", admin_level=1) == mundi.region("BR").children()
True
>>> mundi.regions(country="CY", admin_level__le=1, name__in=["Pafos", "Cyprus"]).ids
('CY', 'CY-05')
>>> mundi.regions(type="country", long_code__in=["BRA", "ARG"]).ids
('AR', 'BR')
>>> mundi.countries(type="country")
Traceback (most recent call last):
    ...
ValueError: countries() fixes type='country'; use regions() to filter by type
>>> mundi.countries(admin_level=1)
Traceback (most recent call last):
    ...
TypeError: countries() does not take admin_level; use regions() for level filters
>>> mundi.regions(country="br")
Traceback (most recent call last):
    ...
mundi.errors.UnknownRegion: country: no region with id 'br' (ids are exact, not case-folded; code() resolves names and codes to ids)
>>> mundi.regions(name__contains="Bra")
Traceback (most recent call last):
    ...
ValueError: unknown operator 'contains' in filter 'name__contains': the closed set is eq ne gt ge lt le in isnull

```

### Filters

A filter is `name=value` or `name__operator=value`. The operators are a closed
set, with no chaining:

| Operator | Meaning |
|---|---|
| `eq` | equal (the default when there is no operator) |
| `ne` | not equal |
| `gt`, `ge`, `lt`, `le` | greater than, at least, less than, at most |
| `in` | the value is in a list |
| `isnull` | the value is missing (`True`) or present (`False`) |

A missing value matches only `isnull=True`. For data columns the name is
`provider__column[__operator]`, parsed from the right: the last segment is an
operator when it is in the set. In a dict, `**{"provider.column__op": value}` is
the same. See [Column names](#column-names-qualified-names-and-bind).

```python
>>> mundi.regions(country="BR", admin_level=1, name__isnull=True)
RegionSet([])
>>> mundi.regions(country="BR", admin_level=1, name__isnull=False) == mundi.region("BR").children()
True

```

### Continents and M49 areas

`continent=` and `m49=` take ids. Get the id of a continent or an area with
`code()`.

```python
>>> south_america = mundi.code("South America")
>>> south_america
'XSA'
>>> len(mundi.countries(continent=south_america))
14
>>> africa = mundi.code("M49:Africa")
>>> len(mundi.regions(m49=africa)), len(mundi.regions(m49=africa, type="country"))
(66, 60)

```

`parent_id` is the `default` parent only. Passing a continent or an M49 area
raises, with a hint to the right argument:

```python
>>> mundi.regions(parent_id="XSA")
Traceback (most recent call last):
    ...
ValueError: 'XSA' is a continent: continents are the `continent` overlay, not default parents; use `continent=`

```

A filter on a data column needs the package that provides it. With `mundi-data-un`
installed, `wpp.population` is the population of the reference year (2026, the medium
variant). A provider that is not installed raises an error. For the providers of mundi
(`wdi`, `factbook` and the others) it names the package to install. `zzz` is a provider that
no package has:

```python
>>> "BR" in mundi.countries(wpp__population__gt=100_000_000)
True
>>> "AR" in mundi.countries(wpp__population__gt=100_000_000)
False
>>> mundi.regions(zzz__population__gt=1)
Traceback (most recent call last):
    ...
mundi.errors.ProviderNotInstalled: no provider 'zzz' installed

```

## Region sets

A `RegionSet` is an immutable set of regions with set semantics. Iteration yields
`Region` objects in id order. `len`, `in`, `|`, `&`, `-`, `^`, `<=` and the other
comparisons work on the ids. Equality depends on the ids only.

```python
>>> south = mundi.countries(continent="XSA")
>>> mundi.region("BR") in south, "AR" in south
(True, True)
>>> southern_cone = mundi.regions(["AR", "CL", "UY"])
>>> sorted((south & southern_cone).ids)
['AR', 'CL', 'UY']
>>> len(south - southern_cone)
11
>>> southern_cone <= south
True
>>> [r.name for r in southern_cone]
['Argentina', 'Chile', 'Uruguay']

```

`RegionSet(ids)` builds a set from `Region` objects or ids. `ids` is the sorted
tuple of ids.

### Reading columns

`to_dataframe(cols)` reads the columns for every region, in one call. The frame
is indexed by region id and sorted by id.

```python
>>> df = southern_cone.to_dataframe(["name", "long_code", "admin_level"])
>>> df.index.tolist()
['AR', 'CL', 'UY']
>>> df["name"].tolist(), df["long_code"].tolist(), df["admin_level"].tolist()
(['Argentina', 'Chile', 'Uruguay'], ['ARG', 'CHL', 'URY'], [0, 0, 0])

```

For a loop over regions, read the columns once with `prefetch(cols)`, which caches
them on the regions of the set. Afterwards `region[col]` is a dictionary hit.
Without it, every `region[col]` is a separate lookup.

```python
>>> [r["name"] for r in southern_cone.prefetch(["name"])]
['Argentina', 'Chile', 'Uruguay']

```

`max(col)` and `min(col)` return the region with the largest or smallest value (ties
go to the lowest id; `None` when every value is missing). `aggregate(col)` sums a
numeric column; `aggregate(col, weights=other)` gives the mean of `col` weighted by
`other`.

A sum refuses sets that count a territory twice. `aggregate(col)` raises
`OverlayAggregationError` (a `ValueError`) when the set was taken from an overlay
relation (such as `continent`), whose members overlap, and also when a member lies
inside another member through a partition relation, at any depth: a state with its
country, a municipality with the world. The set of `regions(country="BR")` holds `BR`
and its states (and its municipalities and cities, when those providers are installed), so it
cannot be summed; `regions(country="BR", admin_level=1)` can. The
error shows one such pair. The check reads the relations of the installed providers
for the members, so it does not depend on how the set was built, and it applies with
and without `year=`. A weighted mean is allowed.

The check does not cover members linked only by an overlay in a set you build yourself,
such as `mundi.regions(["XSA", "BR"])`, a continent and one of its countries. It cannot
refuse them all: `PR` is linked to `US` by an overlay too, and their populations do add.

`aggregate` is missing (`None`) when any member lacks a value, because a partial sum
is not a total and looks like one. For a weighted mean, a member that lacks the
weight counts too. Pass `skipna=True` to aggregate the members that have values.
The result is also `None` when there is nothing to aggregate: an empty set, every
value missing or a zero weight sum, with or without `skipna`.

```python
>>> mundi.regions(country="BR", admin_level=1).aggregate("admin_level")
27
>>> brazil_and_area = mundi.regions(["BR", "XX-M49:015"])  # an M49 area has no admin_level
>>> brazil_and_area.aggregate("admin_level") is None
True
>>> brazil_and_area.aggregate("admin_level", skipna=True)
0
>>> mundi.regions(country="BR").aggregate("admin_level")
Traceback (most recent call last):
    ...
mundi.errors.OverlayAggregationError: cannot sum 'admin_level': 'BR-AC' lies inside 'BR' ('default' relation) and both are in the set, so it would be counted twice; keep one level, for example with admin_level= (or use weights= for a weighted mean)
>>> southern_cone.max("long_code")
Region('UY')

```

A world total is not a sum over `countries()`: some countries have no data. Read it
from the provider's own row for the world, `XX`, or from a total that the package
computed when it was built.

Population-style aggregation needs a data package, here `wpp` of `mundi-data-un`:

```python
>>> south.aggregate("wpp.population") > 400_000_000
True
>>> south.aggregate("wpp.population", year=2020)
426213530

```

### Missing values

A missing value is `None` on a `Region`. In a frame it is `pd.NA`, except where pandas
has no such marker: `NaN` in a `category` column (a `pd.Categorical` cannot hold
`pd.NA`, and reading categories as strings would lose their levels and order) and
`NaT` in a `date` column. Test for it with `isna()`, which works for every dtype,
and never with `is pd.NA`.

```python
>>> import pandas as pd
>>> brazil = mundi.regions(["BR", "BR-PI"]).to_dataframe(["subtype", "valid_to", "admin_level"])
>>> brazil["subtype"].isna().tolist(), brazil["valid_to"].isna().tolist()
([True, False], [True, True])
>>> brazil["subtype"].iloc[0] is pd.NA, brazil["valid_to"].iloc[0] is pd.NaT
(False, True)
>>> mundi.region("BR").subtype is None
True

```

## Historic columns: `year=`

A data column is either a current value per region or a series per region and year.
The call decides which one it reads:

- Without `year=`, a call reads the current (region) columns. A column that exists
  only as a series raises `ValueError`.
- With `year=`, a call reads the series (historic) columns, and nothing else. A
  current provider column raises `ValueError`, so a row never pairs values of
  different years, and a package that adds a series next to a current column does
  not change what an existing call means. The identity columns (`name`, `type`, ...)
  are allowed and repeat on every year of their region.

`mundi.select(cols, ids, *, bind=None, year=None)` is the read primitive behind
`to_dataframe()`, `Region.get()` and the accessor. Ids keep their order and
repeats. A missing value is `<NA>`, with the exceptions of the section on missing
values above.

- `year=2020` (an `int`): one row per id, indexed by `id`.
- `year=range(2000, 2021)` (any iterable of integers: a list, a `set`, a numpy array,
  a pandas Index or Series): the full grid, `len(ids) * len(years)` rows indexed by
  `(id, year)`. Years are ascending and unique, and a row without data is `<NA>`.
  With repeated ids the index is not unique, so `.loc` returns several rows and
  `.unstack()` raises.
- A `bool`, a `str`, a `float` or a `slice` raises `TypeError`; a missing year raises
  `ValueError`.

```python
>>> mundi.select(["name"], ["BR", "AR"], year=2020).index.tolist()
['BR', 'AR']
>>> grid = mundi.select(["name", "type"], ["BR", "AR"], year=range(2000, 2003))
>>> list(grid.index.names), len(grid)
(['id', 'year'], 6)
>>> grid.index.tolist()[:4]
[('BR', 2000), ('BR', 2001), ('BR', 2002), ('AR', 2000)]
>>> grid["name"].tolist()[:4]
['Brazil', 'Brazil', 'Brazil', 'Argentina']
>>> mundi.select(["name"], ["BR"], year="2020")
Traceback (most recent call last):
    ...
TypeError: year must be an int or an iterable of ints, got str: '2020'

```

`year` selects data and `valid_at` selects regions; they are independent. A series
can have rows for years outside the validity of its region (a country measured on
today's borders), and explicit ids reach retired regions.

The `wpp` provider of `mundi-data-un` ships the population by year, 1950-2100 (the
estimates up to 2023, then the medium variant), as `wpp.population` and as 21 age
bins by sex, `wpp.pop_m_0_4` ... `wpp.pop_m_100` and `wpp.pop_f_0_4` ... `wpp.pop_f_100`.
The same names are also current columns, holding the value of 2026. The call decides
which one it reads:

```python
>>> mundi.select(["wpp.population"], ["BR"])["wpp.population"].tolist()
[213562669]
>>> mundi.select(["wpp.population"], ["BR"], year=2020)["wpp.population"].tolist()
[208660841]
>>> grid = mundi.select(["name", "wpp.population"], ["BR", "AR"], year=range(2000, 2021))
>>> len(grid)
42
>>> mundi.region("BR").get("wpp.population", year=2020)
208660841
>>> mundi.region("BR").get("wpp.population", year=range(2000, 2003)).tolist()
[174018282, 176301203, 178503484]
>>> mundi.countries().to_dataframe(["wpp.population"], year=2020).shape
(250, 1)
>>> mundi.select(["wpp.pop_f_100"], ["JP"], year=2023)["wpp.pop_f_100"].tolist()
[103321]

```

A country that WPP has no row for (Antarctica) has `<NA>`. The world is the row `XX`,
the sum of the countries.

The `ibgegdp` provider of `mundi-data-ibge` has the GDP of the Brazilian municipalities, 2002-2023
(SIDRA table 5938), in reais at current prices, so years do not compare without a deflator. It
splits the GDP into taxes on products and the value added of four sectors. In 2022 and 2023 the
source has the GDP only, and the other columns are `<NA>`:

```python
>>> mundi.select(["ibgegdp.gdp"], ["BR-MUN:5300108"], year=[2012, 2021])["ibgegdp.gdp"].tolist()
[164101336000, 286943782000]
>>> mundi.select(["ibgegdp.gdp", "ibgegdp.gva"], ["BR"], year=2023).iloc[0].tolist()
[10943345439000, <NA>]

```

`Region.get(col, year=...)` returns the value of one year (`None` when missing), or a
`Series` indexed by `year` for several years. `RegionSet.to_dataframe(cols, year=...)`
returns the frame of `select`.

`RegionSet.aggregate(col, weights=None, *, year=None, skipna=False)` aggregates each
year on its own, under the rule of [Region sets](#reading-columns): the result of a
year is missing when any member lacks a value that year, unless `skipna=True`. The
membership of a series changes by year (a municipality created in 2001 has no value
before; a country that split has none after), so a partial sum would show jumps that
are coverage artefacts. A scalar year gives a scalar. An iterable gives a `Series`
indexed by `year` and named after the column. A world total comes from the provider's
`XX` row, not from a sum over `countries()`.

For a frame, `df.mundi.select(cols, year=2020)` aligns the columns of one year to the
index. Several years cannot align to it and raise `ValueError`: use `mundi.select`.
A frame indexed by `(id, year)`, like the result of `select`, reads its ids from the
`id` level, so `grid.mundi["name"]` works. Such a frame accepts identity columns
without `year=`; a provider column without `year=` would repeat today's value on every
year, so it raises `ValueError`.

```python
>>> grid.mundi["name"].tolist()[-2:]
['Argentina', 'Argentina']
>>> import pandas as pd
>>> pd.DataFrame({"x": [1, 2]}, index=["BR", "CL"]).mundi.select(["name"], year=2020)["name"].tolist()
['Brazil', 'Chile']

```

## Provenance: `provenance()`

`mundi.provenance(col, ids, *, bind=None, year=None)` says where each value of one
column came from. It takes the same arguments as `select` and returns a frame with the
same index (same rows, same order, repeats kept). One column per call: a list of
columns raises `TypeError`.

The columns are `provider`; `source_id`, `ref` (the reference date, a date column) and
`method` of the record that the value points to (`observed`, `projected`, `estimated`,
or `derived:<policy>` for a value computed when the package was built, such as a world
total); and the fields of that source: `publisher`, `dataset`, `revision`, `url`,
`license`, `license_status` and `attribution`, the text the licence asks you to
credit. A row is missing where the value is missing (`pd.NA`, and `NaT` in `ref`).

Without `year=` it reads a current column or an identity column. With `year=` it reads
a historic column only, over the same grid as `select`.

```python
>>> prov = mundi.provenance("wpp.population", ["BR", "TG", "XX"], year=[2023, 2024])
>>> prov[["source_id", "ref", "method"]].loc[("BR", 2024)].tolist()
['wpp-2024', Timestamp('2024-07-01 00:00:00'), 'projected']
>>> prov["method"].loc["BR"].tolist(), prov["method"].loc["XX"].tolist()
(['estimated', 'projected'], ['derived:sum_children', 'derived:sum_children'])
>>> prov["source_id"].loc["TG"].unique().tolist()
['wpp-2024-togo-update']
>>> prov["license"].unique().tolist(), prov["license_status"].unique().tolist()
(['CC BY 3.0 IGO'], ['attribution-required'])
>>> mundi.provenance("wpp.population", ["BR", "ZZ"])["method"].isna().tolist()
[False, True]

```

Some columns hold the most recent value of each country, so the year changes from one row to
the next. The indicators of `wdi`, the World Development Indicators of `mundi-data-worldbank`,
are like that without `year=`, and `ref` gives the year of each value:

```python
>>> mundi.provenance("wdi.physicians_per_1000", ["BR", "CU"])["ref"].dt.year.tolist()
[2023, 2021]

```

The `wgi` provider of `mundi-data-worldbank` has the Worldwide Governance Indicators: six
dimensions of governance, each with an estimate (about -2.5 to 2.5), its standard error and a
score from 0 to 100. They are perceptions, not counts, and the error matters when countries are
compared. They are not comparable with editions before the 2025 change of methodology:

```python
>>> wgi = mundi.select(["wgi.rule_of_law", "wgi.rule_of_law_se"], ["BR", "PT"])
>>> wgi.round(2).to_dict("list")
{'wgi.rule_of_law': [-0.49, 1.05], 'wgi.rule_of_law_se': [0.15, 0.15]}
>>> mundi.provenance("wgi.voice_and_accountability", ["BR", "AI"])["ref"].dt.year.tolist()
[2025, 2017]

```

The `factbook` provider of `mundi-data-factbook` has the last edition of the CIA World Factbook
(2026-01-22): areas, coastlines, elevations, energy, transport and some texts, as plain units
(`km2`, `m`, `kWh`). It is like `wdi` in the year of a value, which `ref` gives. A value with no
date in the source, such as an area, has the date of the edition:

```python
>>> brazil = mundi.select(["factbook.area", "factbook.capital"], ["BR"]).loc["BR"]
>>> float(brazil["factbook.area"]), brazil["factbook.capital"]
(8515770.0, 'Brasília')
>>> mundi.provenance("factbook.population", ["BR", "XK"])["ref"].dt.year.tolist()
[2025, 2024]
>>> str(mundi.provenance("factbook.area", ["BR"])["ref"].iloc[0])[:10]
'2026-01-22'

```

The `hdr` provider of `mundi-data-un` has the Human Development Report 2026: the Human
Development Index and ten related indicators for 1990 to 2025, and the rank and group of 2025,
which have one date. Each value is as the source writes it:

```python
>>> hdi = mundi.select(["hdr.hdi", "hdr.hdi_rank", "hdr.hdi_group"], ["BR", "PT"])
>>> hdi["hdr.hdi"].tolist(), hdi["hdr.hdi_rank"].tolist(), hdi["hdr.hdi_group"].tolist()
([0.798, 0.892], [83, 43], ['high', 'very_high'])
>>> mundi.select(["hdr.hdi"], ["BR"], year=[1990, 2025])["hdr.hdi"].tolist()
[0.654, 0.798]
>>> str(mundi.provenance("hdr.hdi_rank", ["BR"])["ref"].iloc[0])[:10]
'2025-12-31'

```

The `wup` provider of `mundi-data-un` has the 16,828 cities of the World Urbanization Prospects
2025, with population and area every five years from 1975 to 2050. A city is an urban centre of
the Degree of Urbanization, a dense cluster of at least 50,000 people that ignores administrative
borders. It is not a municipality: São Paulo has 18.9 million people here, and the municipality
about 12 million. A city has the id `XX-WUP:<code>`, type `city` and no parent, and `mundi.code`
does not return cities (`mundi.code("Luxembourg")` is still the country), because 190 names
repeat inside a country. Find a city with `search` and the country, then use its id. The sum of
the cities of a country is not the country, so `aggregate` refuses the overlay `wup_country`:

```python
>>> found = mundi.search("São Paulo", country="BR", types="city")
>>> found["id"].iloc[0], float(found["score"].iloc[0])
('XX-WUP:7303', 1.0)
>>> mundi.code("Luxembourg"), mundi.region("XX-WUP:7303").type
('LU', 'city')
>>> sp = mundi.select(["wup.population"], ["XX-WUP:7303"], year=[2025, 2050])
>>> sp["wup.population"].tolist()
[18949790, 18217300]
>>> mundi.provenance("wup.population", ["XX-WUP:7303"], year=[2025, 2050])["method"].tolist()
['estimated', 'projected']
>>> mundi.region("BR").children(relation="wup_country").aggregate("wup.population")
Traceback (most recent call last):
    ...
mundi.errors.OverlayAggregationError: cannot sum 'wup.population' over the overlay relation 'wup_country': its members overlap (use weights= for a weighted mean)

```

The `codps` provider of `mundi-data-un` has the population by sex and age of 19 countries of Latin
America and their first-level units (351 of them), from the COD-PS files of OCHA and UNFPA. The
reference year differs by country, from 2011 (Venezuela) to 2025 (Colombia), so compare countries
with care: `mundi.provenance` gives the date. Most figures are projections, in `population` and the
`pop_f_*` and `pop_m_*` columns; the census counts of Panama (2023) and Venezuela (2011) are in the
same columns with the prefix `census_`, and a region has one kind or the other. The last open age
group differs (65+ in Venezuela, 100+ in Argentina), so the columns `pop_f_65`, `pop_f_80` and
`pop_f_100` add up the published groups from that age on, and are missing where the groups do not
start at that age. Some units differ from the spine: the department of Lima includes the
metropolitan municipality (`PE-LMA` has no value), Bocas del Toro includes the comarca Naso Tjër Di
(`PA-NT` has none), and the federal dependencies of Venezuela (`VE-W`) are not in the files:

```python
>>> ar = mundi.select(["codps.population", "codps.pop_f_65"], ["AR", "AR-B"])
>>> ar["codps.population"].tolist(), ar["codps.pop_f_65"].tolist()
([45808747, 17709598], [3133335, 1259931])
>>> ve = mundi.select(["codps.population", "codps.census_population"], ["VE", "VE-W"])
>>> ve["codps.population"].isna().all(), ve["codps.census_population"].tolist()
(np.True_, [27225775, <NA>])
>>> p = mundi.provenance("codps.census_population", ["VE"])
>>> p["method"].iloc[0], str(p["ref"].iloc[0])[:10]
('observed', '2011-10-30')

```

The `cldr` provider of `mundi-data-unicode` has the names of the regions in 99 languages, from
the Unicode CLDR, and the currency and the official languages of each country. A language has a
column `name_<code>` (`name_pt_pt` for `pt-PT`). A name that CLDR does not have is missing, never
the English one. In languages other than English, the names of states and provinces are
provisional: the reviewers of CLDR have not confirmed them, so check them before you show them to
readers.

```python
>>> names = mundi.select(["cldr.name_de", "cldr.name_ja", "cldr.name_pt"], ["DE", "BR-SP", "GB-WLS"])
>>> names["cldr.name_de"].tolist()
['Deutschland', 'São Paulo', 'Wales']
>>> names["cldr.name_ja"].tolist()
['ドイツ', 'サンパウロ州', 'ウェールズ']
>>> mundi.select(["cldr.name_pt_pt"], ["BR-SP"]).iloc[0, 0]
<NA>
>>> ch = mundi.select(["cldr.currency", "cldr.official_languages", "cldr.regional_languages"], ["CH"]).loc["CH"]
>>> ch.tolist()
['CHF', 'de,gsw,fr,it', 'rm']

```

## Data frames: the `df.mundi` accessor

Importing `mundi` registers `DataFrame.mundi`. It reads columns for the ids in
the frame's **index** and aligns them to the frame: order and repeated ids are
kept, and an id that is not a region gives `<NA>`. If your ids are in a column, use
`set_index` first.

```python
>>> import pandas as pd
>>> cases = pd.DataFrame({"cases": [10, 20, 30]}, index=["BR", "CL", "AR"])
>>> cases.mundi["name"].tolist()
['Brazil', 'Chile', 'Argentina']
>>> cases.mundi[["name", "long_code"]].to_dict("list")
{'name': ['Brazil', 'Chile', 'Argentina'], 'long_code': ['BRA', 'CHL', 'ARG']}

```

A single name gives a Series, a list gives a DataFrame. Put `...` on one side to
add the columns to the frame itself: `df.mundi[..., cols]` appends them on the
right, `df.mundi[cols, ...]` puts them on the left.

```python
>>> cases.mundi[..., ["name"]].columns.tolist()
['cases', 'name']
>>> cases.mundi[["name"], ...].columns.tolist()
['name', 'cases']
>>> cases.mundi[..., "long_code"].to_dict("list")
{'cases': [10, 20, 30], 'long_code': ['BRA', 'CHL', 'ARG']}

```

If your frame has names or codes instead of ids, `df.mundi.code(column)` maps a
column to region ids with `mundi.code()`. Each distinct value is resolved once,
missing values stay `<NA>`, and the first value that does not resolve raises the
`code()` error. The result is aligned to the frame.

```python
>>> frame = pd.DataFrame({"country": ["Brazil", "Chile", "Peru"], "cases": [10, 20, 30]})
>>> frame["id"] = frame.mundi.code("country")
>>> frame["id"].tolist()
['BR', 'CL', 'PE']
>>> frame.set_index("id").mundi[..., "long_code"]["long_code"].tolist()
['BRA', 'CHL', 'PER']
>>> pd.DataFrame({"country": ["Atlantis"]}).mundi.code("country")
Traceback (most recent call last):
    ...
mundi.errors.UnknownRegion: no world, continent or country named 'Atlantis'

```

`df.mundi.select(cols, bind={...})` is the same as `df.mundi[cols]` with a
per-call [binding](#column-names-qualified-names-and-bind). Column names must be
`str`, and index values that are not `str` raise `TypeError`.

Data columns use qualified names:

```python
>>> cases.mundi[..., "wpp.population"]
    cases  wpp.population
BR     10       213562669
CL     20        19945848
AR     30        46003733

```

## Shapes: `to_geodataframe()` and `df.mundi.geometry()`

The shapes of regions come as [geopandas](https://geopandas.org) objects. They need
geopandas and shapely, which the `geo` extra installs, and a data package that has
shapes, such as `mundi-data-naturalearth` (countries, and the states of 9 of them):

```sh
pip install --pre 'mundi[geo]' mundi-data-naturalearth
```

`RegionSet.to_geodataframe(cols=(), *, geometry=None, bind=None)` is `to_dataframe(cols)`
plus a geometry column called `geometry`. `df.mundi.geometry(column=None, *, bind=None)`
gives a `GeoSeries` aligned to the index of the frame, like every read of the accessor.

```python
>>> import geopandas
>>> south_america = mundi.countries(continent="XSA")
>>> gdf = south_america.to_geodataframe(["name", "wpp.population"])
>>> gdf.columns.tolist(), gdf.crs.to_string()
(['name', 'wpp.population', 'geometry'], 'EPSG:4326')
>>> cases = pd.DataFrame({"cases": [10, 20, 30]}, index=["BR", "CL", "AR"])
>>> cases_gdf = geopandas.GeoDataFrame(cases, geometry=cases.mundi.geometry())
>>> cases_gdf.geometry.geom_type.tolist()
['MultiPolygon', 'MultiPolygon', 'MultiPolygon']

```

Shapes are polygons or multipolygons in EPSG:4326 (longitude, then latitude). A region
without a shape has a missing geometry, never an error: test for it with `isna()`.

The shapes come from, in this order:

1. the column you pass: `to_geodataframe(geometry="naturalearth.shape")` or
   `df.mundi.geometry("naturalearth.shape")`. A column that does not hold shapes raises
   `ValueError`;
2. the [binding](#binding) of `geometry`: `bind={"geometry": "naturalearth.shape"}` for
   one call, or `mundi.bind(geometry="naturalearth.shape")` for the process;
3. the only geometry column of the installed providers. If there are several, the call
   raises `AmbiguousColumn`; if there is none, it raises `ProviderNotInstalled`. With
   `MUNDI_STRICT_NAMES=1` this automatic choice raises `StrictNameError`.

Without geopandas or shapely both calls raise `ImportError` with the install command.
`import mundi` never loads them.

## Fuzzy matching: `search()`

`code()` is exact. For a misspelled, partial or accent-free text, use
`mundi.search(text, *, country=None, types=None, providers=None)`. It returns a
DataFrame of candidates, best first, with the columns `id`, `name`, `type`,
`admin_level`, `country_id`, `provider` and `score` (0 to 1).

- Only regions valid today appear, once each, with the score of the best name or
  alias.
- Ordering: score descending, then `admin_level` ascending (missing last), then id.
- `country` keeps one country (an id), `types` keeps those `type` values (a string
  or a list), `providers` keeps the regions owned by those provider ids.
- The result depends on the installed providers: installing a data package can
  add candidates. Use `code()` for an answer that does not.
- It does not raise when nothing is similar enough: the frame is empty.

```python
>>> found = mundi.search("Cote d Ivoire")
>>> found.columns.tolist()
['id', 'name', 'type', 'admin_level', 'country_id', 'provider', 'score']
>>> found["id"].tolist()
['CI']
>>> mundi.search("Ger", types="country")["id"].tolist()
['DE', 'NE', 'DZ', 'NG']
>>> mundi.search("qqqqqq").empty
True

```

## Providers, licences and attribution

Each data package is a *provider*, with its own id. The spine is the provider
`mundi`. `mundi.providers()` lists the providers that were found, sorted by id,
as `ProviderInfo` objects:

| Field | Meaning |
|---|---|
| `provider` | provider id |
| `distribution` | the package that ships it |
| `path` | the `data.sqlite` file |
| `data_version`, `schema_version`, `built_against_spine` | what the file was built from |
| `licenses` | one `(source_id, license, attribution, license_status)` tuple per source |
| `stale` | `True` when the file on disk changed since this process opened it |
| `disabled_reason` | `None` for a working provider, or why it was disabled |

Use `licenses` to meet the attribution duties of the sources behind the data you
use. `license_status` is `open` when no attribution is required and
`attribution-required` when it is; `attribution` is the text to credit.

```python
>>> [(p.provider, p.disabled_reason) for p in mundi.providers() if p.provider == "mundi"]
[('mundi', None)]
>>> spine = next(p for p in mundi.providers() if p.provider == "mundi")
>>> sorted({status for *_, status in spine.licenses})
['attribution-required', 'open']
>>> [attribution for source, _, attribution, _ in spine.licenses if source == "un-m49"]
['United Nations Statistics Division, Standard country or area codes for statistical use (M49)']

```

A provider that fails the checks made when mundi opens it (an inconsistent
hierarchy, a clash with another provider, an unsupported file) is disabled, not
fatal. `disabled_reason` says why, and using it raises `ProviderDisabled`. The spine
is never disabled.

`mundi.snapshot_id()` returns a hash of the providers, data versions and files in
use. Compare it between a parent process and its workers to check that they read the
same data. `mundi.close()` releases the snapshot, and the next call takes a new
one; installed or upgraded data is seen only after that, or after a restart.

## Column names: qualified names and `bind`

Several providers can export a column with the same name (`population` from
`wpp` and from `ibgepop`, `income` from `wesp` and `wdi`). Mundi never picks
one for you, so the same line of code gives the same number on every machine.

- Every column has a qualified name, `provider.column`, which always works.
  Examples and library code should use it.
- A short name works only when exactly one enabled provider exports it. If several
  do, the call raises `AmbiguousColumn` and lists the qualified names
  (`.candidates`). If none does, it raises `UnknownColumn`. Both happen when the
  name is used, never at import.
- Installing a package can therefore turn a working short name into an error. The
  fix is one explicit edit.
- A short name resolves among the columns of the universe that the call reads
  (current columns without [`year=`](#historic-columns-year), series columns with
  it), so adding a series for a name never changes a call that has no `year=`. A name
  that exists only in the other universe raises `ValueError`, and a `bind` target in
  the other universe raises too.
- Identity names (`name`, `type`, `subtype`, `parent_id`, `country_id`,
  `admin_level`, `short_code`, `long_code`, `numeric_code`, `valid_from`,
  `valid_to`, and the operator names) are reserved: no provider can export them, and
  they cannot be bound. `geometry` is reserved too, but it can be bound, to choose
  where [shapes](#shapes-to_geodataframe-and-dfmundigeometry) come from.
- `MUNDI_STRICT_NAMES=1` turns every short data-column name into a
  `StrictNameError`, which is useful in CI for code that must stay on qualified
  names.
- A qualified name whose provider is not installed raises `ProviderNotInstalled`, not
  "unknown column". For a provider of mundi, the error names the package to install.

```python
>>> cases.mundi["income_group"]
Traceback (most recent call last):
    ...
mundi.errors.UnknownColumn: no enabled provider exports a column 'income_group'
>>> cases.mundi["zzz.population"]
Traceback (most recent call last):
    ...
mundi.errors.ProviderNotInstalled: no provider 'zzz' installed
>>> mundi.region("BR")["zzz.population"]
Traceback (most recent call last):
    ...
mundi.errors.ProviderNotInstalled: no provider 'zzz' installed

```

### Binding

`mundi.bind(short="provider.column")` binds a short name for the whole process.
`bind={...}` on `regions()`, `countries()`, `to_dataframe()`, `max()`, `min()`,
`aggregate()`, `to_geodataframe()`, `df.mundi.select()` and `df.mundi.geometry()` binds
it for one call and wins over the process binding. Reserved identity names raise `ValueError`.

```python
>>> mundi.bind(name="mundi.name")
Traceback (most recent call last):
    ...
ValueError: cannot bind 'name': it is a reserved identity or operator name

```

With `wpp` and `ibgepop` installed, `population` is ambiguous. The qualified call
needs `mundi-data-un`; the others need `mundi-data-ibge` (M3) too:

```python
>>> len(mundi.regions(wpp__population__gt=100_000_000, type="country"))
16
>>> mundi.regions(population__gt=100_000_000, bind={"population": "wpp.population"})  # doctest: +SKIP
RegionSet([...])
>>> mundi.bind(population="wpp.population")  # doctest: +SKIP
>>> mundi.countries(population__gt=100_000_000)  # doctest: +SKIP
RegionSet([...])

```

## Checking the installed data: `verify()`

`mundi.verify()` scans all enabled providers together and reports what no single
package can check on its own: orphan ids, clashing code systems or aliases, and
whether the levels of each country still partition it. It never raises for a data
problem. It returns a `VerifyReport` with `findings` (provider id to a tuple of
findings), `ok`, `rules()` and a readable `str()`. A disabled provider shows up
as a `provider_disabled` finding.

```python
>>> report = mundi.verify()
>>> report.ok
True
>>> print(report)
verify: ok

```

## Platform support

The data is read-only SQLite, one file per package, opened once per process.
What that guarantees depends on the platform:

- Linux and macOS on a local filesystem (ext4, xfs, btrfs, APFS, overlayfs): full
  support. A process keeps reading one consistent snapshot, even if a package is
  rebuilt or upgraded underneath it.
- Windows: reading is supported. Rebuilding data (including the build hook of an
  editable install) or upgrading a package while any process holds mundi is not
  supported. Stop the readers first.
- NFS, SMB and other network filesystems: reading works. The snapshot guarantee
  does not hold, and upgrading under open readers can raise `ESTALE`.

The guarantee is per process. A forked or spawned worker takes its own snapshot
from the files on disk when it starts; upgrading data during a multi-process job
is not supported. A package installed as a zip is refused, with the reason in
`providers()`. An editable install warns (`MundiStaleDataWarning`) when its
`data.sqlite` is older than its inputs.

## Breaking changes from 0.x

Mundi 1.0 does not run 0.x code unchanged.

- **New ids.** Region ids follow a new grammar. A 0.x id that maps one to one to
  a 1.0 id is an alias and resolves with `code()`. A 0.x id that does not (the
  `BR-SUS:` ids) raises `LegacyIdError`.
- **Countries are children of the world.** `region("BR").parent` is `XX`. In 0.x
  it was the continent, `XSA`.
- **Continents are not parents.** `regions(parent_id="XSA")` raises `ValueError`
  with a hint to use `continent="XSA"`. M49 areas likewise point to `m49=`.
- **`code("Brazil/Brasília")` raises.** Municipalities are no longer found by an
  untyped name. Use a typed segment, `code("Brazil/MUN:Brasília")`, which needs
  the `mundi-data-ibge` package.
- **Untyped segments below the spine raise.** Only ISO 3166-2 subdivisions can be
  untyped in a path (`Nigeria/Niger`). Anything lower needs `SYSTEM:name`.
- **No more substring matching in `code()`.** In 0.x `code("Ira")` returned `AE`.
  Now it raises `UnknownRegion`. Fuzzy matching is `search()`.
- **Short column names can become errors.** `population` stops working when a
  second provider exports it. Use qualified names or `bind`.
- **Dropped modules and functions:** `mundi.db`, `mundi.pipeline`,
  `mundi.plugins.*`, `regions_dataframe()`, `countries_dataframe()`,
  `country_id()` and the `.demography` accessor. Use `regions()`/`countries()`
  with `RegionSet.to_dataframe()` and the `df.mundi` accessor instead. The
  `pop-sum` and `pop-mean` modes are `RegionSet.aggregate()`.
- **No shared cache in the home directory.** 0.x wrote `~/.local/lib/mundi`. 1.0
  never reads or writes it, and its data ships in packages.

```python
>>> mundi.region("BR").parent
Region('XX')
>>> mundi.code("Ira")
Traceback (most recent call last):
    ...
mundi.errors.UnknownRegion: no world, continent or country named 'Ira'

```
