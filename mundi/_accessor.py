"""``DataFrame.mundi``: enrich a frame indexed by region id (ADR 0010, RFC D5).

Importing this module registers the accessor. The frame's index holds region ids; columns
are read with ONE ``mundi._select.select`` call per accessor call, aligned to ``df.index``
(order and repeated ids kept, ``pd.NA`` for missing ids)::

    df.mundi["population"]            # Series
    df.mundi[["population", "area"]]  # DataFrame
    df.mundi[..., "population"]       # df with the columns appended on the right
    df.mundi["population", ...]       # df with the columns prepended on the left
    df.mundi.select("population", bind={"population": "wpp.population"})
    df.mundi.select("wpp.population", year=2020)   # historic column of one year
    df.mundi.code("country_name")     # names or codes to region ids
    df.mundi.geometry()               # GeoSeries of shapes; needs mundi[geo]

A frame whose ids live in a column is the user's ``set_index``. A frame indexed by
``(id, year)``, as ``mundi.select(..., year=range(...))`` returns, takes its ids from the
``id`` level.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

import pandas as pd

from mundi import _geo, _names, _resolve, _select

if TYPE_CHECKING:
    import geopandas

__all__ = ["MundiAccessor"]


def _check_cols(cols: object) -> str | list[str]:
    """``cols`` as a column name or a list of column names; anything else is a ``TypeError``."""
    if isinstance(cols, str):
        return cols
    if isinstance(cols, list):
        items: list[Any] = list(cols)  # pyright: ignore[reportUnknownArgumentType]
        for item in items:
            if not isinstance(item, str):
                raise TypeError(f"column names must be str, got {type(item).__name__}: {item!r}")
        return list(items)
    raise TypeError(f"columns must be a str or a list of str, not {type(cols).__name__}")


@pd.api.extensions.register_dataframe_accessor("mundi")
class MundiAccessor:
    """The ``df.mundi`` accessor: reads columns of the installed providers for the index ids."""

    def __init__(self, obj: pd.DataFrame) -> None:
        self._df = obj

    def _ids(self) -> pd.Index:
        """The ids the frame holds: its index, or the ``id`` level of a ``MultiIndex``."""
        index = self._df.index
        if isinstance(index, pd.MultiIndex) and "id" in index.names:
            return index.get_level_values("id")
        return index

    def _read(
        self,
        cols: str | list[str],
        bind: Mapping[str, str] | None,
        year: _select.YearArg | None = None,
    ) -> pd.DataFrame:
        """One ``select`` call for the ids of the frame; the result is indexed like the frame."""
        names = [cols] if isinstance(cols, str) else cols
        index = self._df.index
        if year is not None and not _select.as_years(year)[1]:
            raise ValueError(
                "df.mundi.select takes a single year: several years cannot align to the "
                "index of the frame; use mundi.select(cols, ids, year=...)"
            )
        if (
            year is None
            and isinstance(index, pd.MultiIndex)
            and "year" in index.names
            and any(name not in _select.IDENTITY_COLUMNS for name in names)
        ):
            raise ValueError(
                "the frame has a year level, so a provider column read without year= would "
                "repeat its current value on every year; use mundi.select(cols, ids, year=...) "
                "or read identity columns only, or drop the level with df.droplevel('year')"
            )
        out = _select.select(names, self._ids(), bind=bind, year=year)
        out.index = index
        return out

    def select(
        self,
        cols: str | list[str],
        *,
        bind: Mapping[str, str] | None = None,
        year: _select.Year | None = None,
    ) -> pd.Series | pd.DataFrame:
        """Read ``cols`` for the ids in the index; same result as ``df.mundi[cols]``.

        A ``str`` gives a Series, a list a DataFrame, both aligned to ``df.index``. ``bind``
        maps short names to qualified ones for this call and wins over ``mundi.bind``.
        ``year`` reads historic columns for that year; several years raise ``ValueError``,
        since the result could not align to the index (use ``mundi.select``). A
        ``MultiIndex`` with an ``id`` level supplies the ids from that level. If it also has a
        ``year`` level, a read without ``year`` accepts identity columns only (``ValueError``
        otherwise). Non-``str`` ids raise ``TypeError``.
        """
        checked = _check_cols(cols)
        out = self._read(checked, bind, year)
        return out.iloc[:, 0] if isinstance(checked, str) else out

    def __getitem__(self, key: object) -> pd.Series | pd.DataFrame:
        if not isinstance(key, tuple):
            return self.select(_check_cols(key))
        parts: tuple[object, ...] = key  # pyright: ignore[reportUnknownVariableType]
        if len(parts) != 2 or sum(part is Ellipsis for part in parts) != 1:
            raise IndexError(
                "df.mundi[...] takes columns, (..., columns) or (columns, ...), "
                f"got a tuple of {len(parts)}"
            )
        append = parts[0] is Ellipsis
        cols = _check_cols(parts[1] if append else parts[0])
        out = self._read(cols, None)
        result = self._df.copy()
        at = len(result.columns) if append else 0
        for offset, name in enumerate(out.columns):
            # ``.array`` skips index alignment, so a repeated index is safe.
            result.insert(at + offset, name, out.iloc[:, offset].array)
        return result

    def geometry(
        self, column: str | None = None, *, bind: Mapping[str, str] | None = None
    ) -> geopandas.GeoSeries:
        """The shapes of the ids in the index, as a ``GeoSeries`` called ``geometry``.

        It is aligned to ``df.index`` as in ``select``, in EPSG:4326, and an id without a
        shape gives a missing geometry. ``column`` is the geometry column to read, such as
        ``"naturalearth.shape"``; without it the choice and the errors are those of
        ``RegionSet.to_geodataframe``. Needs ``mundi[geo]``.
        """
        _geo.require_geopandas()
        ref = _names.resolve_geometry(column, bind=bind)
        return _geo.decode(self._read(f"{ref.provider}.{ref.column}", None).iloc[:, 0])

    def code(self, column: str) -> pd.Series:
        """Map the names or codes in ``column`` to region ids with ``mundi.code``.

        Each distinct value is resolved once. Missing values stay ``pd.NA``. The first value
        that does not resolve raises the ``code()`` error (``UnknownRegion``,
        ``AmbiguousRegion``, ...). The result is aligned to the frame and named ``column``.
        """
        values: list[Any] = self._df[column].tolist()
        resolved: dict[tuple[type, Any], str] = {}
        for value in values:
            if pd.isna(value):
                continue
            key = (type(value), value)
            if key not in resolved:
                resolved[key] = _resolve.code(value)
        ids = [None if pd.isna(v) else resolved[(type(v), v)] for v in values]
        return pd.Series(ids, index=self._df.index, name=column, dtype=_select.STRING_DTYPE)
