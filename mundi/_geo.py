"""Geometry reads: ``RegionSet.to_geodataframe`` and ``df.mundi.geometry`` (ADR 0010, M4).

A geometry column is a region-universe column of dtype ``wkb``; ``mundi._names`` chooses
it (``resolve_geometry``) and ``mundi._select`` reads it as ``bytes``. This module decodes
the bytes. geopandas and shapely come with ``mundi[geo]`` and are imported at the call:
``import mundi`` must work, and stay fast, without them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from mundi import _names, _select

if TYPE_CHECKING:
    import geopandas

__all__ = ["CRS", "decode", "require_geopandas", "to_geodataframe"]

CRS = "EPSG:4326"
"""The CRS of every geometry column: longitude, then latitude (ADR 0010)."""


def require_geopandas() -> tuple[Any, Any]:
    """The modules ``(geopandas, shapely)``; ``ImportError`` with the install command."""
    try:
        import geopandas
        import shapely
    except ImportError as exc:
        raise ImportError(
            f"geometries need geopandas and shapely: pip install 'mundi[geo]' ({exc})"
        ) from exc
    return geopandas, shapely


def decode(wkb: pd.Series) -> geopandas.GeoSeries:
    """A ``wkb`` column of ``select`` as a ``GeoSeries`` called ``geometry``, with its index.

    A missing value gives a missing geometry (``None``).
    """
    geopandas, shapely = require_geopandas()
    shapes = shapely.from_wkb(wkb.to_numpy(dtype=object))
    return geopandas.GeoSeries(
        np.asarray(shapes, dtype=object), index=wkb.index, crs=CRS, name=_names.GEOMETRY
    )


def to_geodataframe(
    cols: Sequence[str],
    ids: Sequence[str],
    *,
    geometry: str | None = None,
    bind: Mapping[str, str] | None = None,
) -> geopandas.GeoDataFrame:
    """``select(cols, ids, bind=bind)`` plus the active geometry column ``geometry``.

    One ``select`` call reads everything. ``geometry`` is a reserved name, so no column of
    ``cols`` can have it; the wkb column itself may be in ``cols`` and stays as ``bytes``.
    """
    geopandas, _ = require_geopandas()
    ref = _names.resolve_geometry(geometry, bind=bind)
    names = [*_select._check_cols(cols), f"{ref.provider}.{ref.column}"]  # pyright: ignore[reportPrivateUsage]
    frame = _select.select(names, ids, bind=bind)
    return geopandas.GeoDataFrame(frame.iloc[:, :-1], geometry=decode(frame.iloc[:, -1]))
