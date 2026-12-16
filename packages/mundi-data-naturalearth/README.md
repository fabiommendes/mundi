# mundi-data-naturalearth

Shapes of countries and subdivisions for [mundi](https://github.com/fabiommendes/mundi), from
[Natural Earth](https://www.naturalearthdata.com) v5.1.2 at 1:50m. The column
`naturalearth.shape` has one Polygon or MultiPolygon per region, in longitude and latitude
(EPSG:4326), as WKB:

```python
import mundi
import shapely

shapes = mundi.select(["naturalearth.shape"], ["BR", "BR-DF"])["naturalearth.shape"]
shapely.from_wkb(shapes["BR"])
```

## Coverage

- 247 countries. Bouvet Island (`BV`), Gibraltar (`GI`) and the United States Minor Outlying
  Islands (`UM`) have no shape at this scale.
- The states or provinces of 9 countries only: Australia, Brazil, Canada, China, India,
  Indonesia, Russia, South Africa and the United States.
- Small islands are missing and coastlines are simplified: use the shapes for maps, not to
  measure areas or to find the region of a point near a border.
- The provinces of Indonesia are older than the splits of 2012 and 2022. `ID-KI`, `ID-PA` and
  `ID-PB` include the provinces that left them, and `ID-KU`, `ID-PD`, `ID-PE`, `ID-PS` and
  `ID-PT` have no shape.

## Borders

The borders are the ones Natural Earth draws: who controls the area, not who claims it. mundi
does not edit them, and they are not a position of mundi on any dispute. This is how some of
the disputed areas come out:

- Crimea and Sevastopol are in the shape of `RU`, not in the one of `UA`. Their own shapes are
  `UA-43` and `UA-40`.
- `XK` (Kosovo), `TW` (Taiwan) and `PS` (West Bank and Gaza) have their own shapes. The Golan
  Heights are in the one of `IL`.
- `EH` (Western Sahara) has only the part that Morocco does not control. The rest is in `MA`.
- Somaliland, Northern Cyprus and the Siachen Glacier are drawn apart and have no ISO code, so
  they are in no shape: `SO`, `CY`, `IN` and `PK` leave them out.

The two layers were simplified apart, so the states of a country do not add up exactly to its
shape. The difference is below 0.2% of the area in the 9 countries. The states of India include
an area at 79.3° E, 32.9° N (in `IN-LA`) that the country layer has in `CN`, and `US-AK` leaves
out the Aleutian Islands beyond the antimeridian, which are in `US`.

`naturalearth/curated/ne_ids.csv`, in the repository, has the region of each feature of the
source, or the reason it is left out.

The code is MIT and the data is in the public domain, see `NOTICE`. Made with Natural Earth.
