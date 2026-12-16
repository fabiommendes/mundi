---
type: issue
status: completed
tags: [m4, core]
relatedTo: [0010-public-api-of-mundi-1-0]
kind: task
milestone: M4
created: 2026-12-16
creator: Coordinator
closed: 2026-12-16
---

# mundi[geo]: to_geodataframe and df.mundi.geometry in the core

Implement the geometry contract in the last comment of ADR 0010.

## Acceptance criteria
- `RegionSet.to_geodataframe` and `DataFrame.mundi.geometry` follow the contract: choice of the column, missing shapes, alignment with repeated and missing ids, CRS EPSG:4326.
- `import mundi` does not import geopandas nor shapely, and the call without them raises `ImportError` with the install command. Both are tested.
- Tests use a small fixture provider with a `wkb` column, not `mundi-data-naturalearth`.
- The README documents both calls.

---
by: Coordinator

Done, merged into `m4-maps`. Reviewed by the coordinator. The README example is a doctest over the real shapes.
