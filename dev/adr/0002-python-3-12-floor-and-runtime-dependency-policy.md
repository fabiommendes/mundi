---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Python 3.12 floor and runtime dependency policy

Source: RFC D2, and the measurements in its Context section.

Amended in committee round 7 (Breaker C0002.1, C0002.2).

## Context

The legacy core needs Python 3.8 because of `sidekick`, which breaks on Python 3.10 and later. It also uses the SQLAlchemy 1.x API, HDF5 through `pd.HDFStore`, `pkg_resources` and `click` at runtime. The rewrite has no installed base to protect on old Pythons. The measured costs are: SQLAlchemy import 127 ms and 21 MiB installed; pyarrow 52 MiB wheel and 165 MiB installed; stdlib `sqlite3` import 3 ms.

## Options considered

- Python floor: 3.11 (the pandas 3 floor), 3.12, or 3.13 (where SPEC 0 sits in Nov 2026).
- Runtime dependencies: keep SQLAlchemy/HDF5/sidekick, or reduce them to pandas plus the stdlib.

## Decision

- `requires-python = ">=3.12"` for every distribution.
- The runtime dependencies of `mundi` are `pandas>=2.2` and `mundi-spine`. Nothing else.
- Removed: `sidekick` (replaced by `functools`), SQLAlchemy (replaced by a small query compiler over stdlib `sqlite3`), HDF5 (multi-column values become wide tables in SQLite), `pkg_resources` (replaced by `importlib.metadata`), and `click` at runtime.
- Data distributions have no runtime dependencies beyond `mundi-spine`/`mundi` version bounds.
- Optional extra `mundi[geo]`: `geopandas>=1.0`, `shapely>=2`. Geometry is stored as WKB and decoded with `shapely.from_wkb`, so GDAL, pyogrio and pyarrow are not needed.
- Build-only dependencies (pycountry, requests, ...) live in the workspace-internal `mundi-build` package and in the uv lock. They never enter a runtime wheel.
- Adding a runtime dependency to `mundi` requires a new ADR. `r2 check` compares `mundi`'s `[project.dependencies]` with an allowlist kept next to `scripts/check.sh` and fails on any difference (C0002.2).
- The core always casts read results to the schema dtypes. `string` maps to `pd.StringDtype("python", na_value=pd.NA)` on every supported pandas, because pandas 3 gives `StringDtype(na_value=nan)` by default and pandas 2.2 gives `object` with `None`. A test asserts the dtypes and the NA marker on pandas 2.2 and on 3.x (C0002.1).

## Consequences

- `import mundi` costs about the pandas import, and the data layer adds about 3 ms.
- Users on Python 3.11 cannot install mundi 1.x.
- The core owns its query compiler and has to test it. The DSL is closed (see the ADR on the public API), which keeps the compiler small.

---
by: Coordinator

Correction of the floors (2026-12-16). The CI job `minimal-deps` installed the latest versions, because `uv sync` ignored a lock made with another resolution mode. With `UV_RESOLUTION` set for the whole job, three floors failed and were raised to the first version that works on Python 3.12:

- `shapely>=2.0.2` in `mundi[geo]`: 2.0.0 and 2.0.1 have no wheel for 3.12.
- `hatchling>=1.27` in `mundi-build`: older ones refuse `LicenseRef-*` and a list in `license-files`.
- `pyyaml>=6.0.1` in the dev group: 6.0 does not build on 3.12.

`pandas>=2.2` and `geopandas>=1.0` pass the whole test suite.
