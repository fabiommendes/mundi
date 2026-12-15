"""Batch reads: ``select(cols, ids)`` and the lookups behind ``Region`` and ``RegionSet``.

Implements ADR 0002 (dtype casts), ADR 0009 (qualified names) and ADR 0010 (reads go
batch-first through one primitive).

Column references in part (a) of the core reads:

* ``provider.column``: a column of a data table of the ``region`` universe, or, with
  ``year=``, of the ``historic`` universe (RFC ``reading-historic-id-year-columns``). A
  column that exists only in the other universe raises ``ValueError``;
* a bare identity name (``name``, ``type``, ...): read from the ``region`` tables of the
  enabled providers, the spine first. Ids are unique across providers, so at most one
  row answers. With ``year=`` it is repeated on every row of its id;
* a short name, which ``mundi._names`` resolves (uniqueness, ``bind``, strict mode) within
  the universe of the call.

Everything is read through ``mundi._providers.query``, so a read sees one consistent
snapshot. The catalog of columns is rebuilt when the snapshot changes.
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import numbers
import threading
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

import numpy as np
import pandas as pd

from mundi import _providers
from mundi._providers import SPINE_PROVIDER

__all__ = [
    "IDENTITY_COLUMNS",
    "PROVENANCE_COLUMNS",
    "ColumnRef",
    "YearArg",
    "pandas_dtype",
    "provenance",
    "select",
]

IDENTITY_COLUMNS = (
    "name",
    "type",
    "subtype",
    "country_id",
    "admin_level",
    "short_code",
    "long_code",
    "numeric_code",
    "valid_from",
    "valid_to",
    "parent_id",
)
"""Columns of the ``region`` table that ADR 0009 reserves; they are read by bare name."""

Year = int | np.integer[Any]
"""A year of ``year=``: an ``int``, or a numpy integer."""
YearArg = Year | Iterable[Year]
"""The ``year=`` argument: one year or an iterable of years (see ``as_years``)."""

PROVENANCE_COLUMNS = (
    "provider",
    "source_id",
    "ref",
    "method",
    "publisher",
    "dataset",
    "revision",
    "url",
    "license",
    "license_status",
    "attribution",
)
"""Columns of the frame ``provenance`` returns."""

_PROV_COLUMN = "_prov"
_REGION_TABLE = "region"
_RELATION_TABLE = "region_m2m"
_REGION_UNIVERSE = "region"
_HISTORIC_UNIVERSE = "historic"
_DATE_FORMAT = "%Y-%m-%d"


# ------------------------------------------------------------------------ dtypes


def _string_dtype() -> pd.StringDtype:
    """``StringDtype("python", na_value=pd.NA)``, also on pandas 2.2 (ADR 0002).

    A core copy of ``mundi_build.schema.string_dtype``: the core never imports the build.
    """
    try:
        return pd.StringDtype("python", na_value=pd.NA)  # pyright: ignore[reportCallIssue]
    except TypeError:  # pandas 2.2: the python-storage dtype already uses pd.NA
        return pd.StringDtype("python")


STRING_DTYPE = _string_dtype()


def pandas_dtype(dtype: str, levels: Sequence[str] = ()) -> Any:
    """The pandas dtype of a schema dtype (ADR 0007), as ``ColumnSpec.pandas_dtype`` gives it."""
    match dtype:
        case "Int64":
            return pd.Int64Dtype()
        case "Float64":
            return pd.Float64Dtype()
        case "string":
            return STRING_DTYPE
        case "boolean":
            return pd.BooleanDtype()
        case "category":
            return pd.CategoricalDtype(list(levels), ordered=False)
        case "date":
            return pd.api.types.pandas_dtype("datetime64[s]")
        case "wkb":
            return pd.api.types.pandas_dtype("object")
    raise ValueError(f"unknown schema dtype {dtype!r}")


def _cast(values: list[Any], dtype: str, levels: Sequence[str]) -> pd.Series:
    """Cast SQLite values (``None`` for NULL) to the schema dtype; NA is ``pd.NA``/``NaT``."""
    target = pandas_dtype(dtype, levels)
    match dtype:
        case "boolean":
            values = [None if v is None else bool(v) for v in values]
            return pd.Series(pd.array(values, dtype=target))
        case "Int64" | "Float64" | "string":
            return pd.Series(pd.array(values, dtype=target))
        case "category":
            return pd.Series(pd.Categorical(values, dtype=target))
        case "date":
            parsed = pd.to_datetime(pd.Series(values, dtype=object), format=_DATE_FORMAT)
            return parsed.astype(target)
        case _:
            return pd.Series(values, dtype=target)


def scalar(value: Any, dtype: str) -> Any:
    """A SQLite value as the Python value of a ``Region``: ``None`` when missing."""
    if value is None:
        return None
    match dtype:
        case "Int64":
            return int(value)
        case "Float64":
            return float(value)
        case "boolean":
            return bool(value)
        case "string" | "category":
            return str(value)
        case "date":
            return dt.date.fromisoformat(value)
        case _:
            return value


# ---------------------------------------------------------------------- catalog


@dataclass(frozen=True)
class ColumnRef:
    """A resolved column.

    ``sqlite_table`` is ``region`` for an identity column: the value comes from the
    ``region`` table of the first provider that has a row for the id (the spine first),
    and ``levels`` is then the union of the levels declared by those providers.
    """

    provider: str
    sqlite_table: str
    column: str
    dtype: str
    universe: str
    levels: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Info:
    table: str
    dtype: str
    universe: str
    levels: tuple[str, ...]


class _Catalog:
    """What ``_mundi_columns`` and ``_mundi_relations`` say, for one snapshot."""

    _generations = itertools.count(1)

    def __init__(self, snap: dict[str, _providers._Provider]) -> None:  # pyright: ignore[reportPrivateUsage]
        self.snap = snap
        self.generation = next(self._generations)
        self.data: dict[str, dict[str, list[_Info]]] = {}
        self.region: dict[str, dict[str, _Info]] = {}
        self.relation_providers: list[str] = []
        self.relations: dict[str, str] = {}
        self.refs: dict[tuple[str, str], ColumnRef] = {}  # (name, universe) to its reference
        names = sorted(snap, key=lambda n: (n != SPINE_PROVIDER, n))
        for name in names:
            if snap[name].enabled:
                self._load(name)

    def _load(self, name: str) -> None:
        rows = _providers.query(
            name,
            "SELECT table_name, column_name, dtype, universe, levels FROM _mundi_columns "
            "ORDER BY table_name, column_name",
        )
        data: dict[str, list[_Info]] = {}
        region: dict[str, _Info] = {}
        for table, column, dtype, universe, levels in rows:
            info = _Info(table, dtype, universe, tuple(json.loads(levels)) if levels else ())
            if table == _REGION_TABLE:
                region[column] = info
            elif table == _RELATION_TABLE:
                if name not in self.relation_providers:
                    self.relation_providers.append(name)
            elif _providers.is_data_table(table) and column not in _providers.KEY_COLUMNS:
                data.setdefault(column, []).append(info)
        self.data[name] = data
        if region:
            self.region[name] = region
        for relation, kind in _providers.query(name, "SELECT relation, kind FROM _mundi_relations"):
            self.relations.setdefault(relation, kind)

    def region_sources(self, column: str) -> list[tuple[str, str]]:
        """``(provider, table)`` pairs whose ``region`` table has ``column``, spine first."""
        return [(p, _REGION_TABLE) for p, cols in self.region.items() if column in cols]


_catalog_lock = threading.Lock()
_catalog_cache: _Catalog | None = None


def _catalog() -> _Catalog:
    """The catalog of the current snapshot; rebuilt after ``close()``."""
    global _catalog_cache
    snap = _providers._get_snapshot()  # pyright: ignore[reportPrivateUsage]
    cat = _catalog_cache
    if cat is not None and cat.snap is snap:
        return cat
    with _catalog_lock:
        cat = _catalog_cache
        if cat is None or cat.snap is not snap:
            cat = _catalog_cache = _Catalog(snap)
        return cat


def generation() -> int:
    """A number that changes whenever a new snapshot is taken."""
    return _catalog().generation


def _resolve(
    cols: Sequence[str],
    bind: Mapping[str, str] | None = None,
    universe: str = _REGION_UNIVERSE,
) -> list[ColumnRef]:
    """Resolve column references (``mundi._names``: qualified and short names, ``bind``)."""
    from mundi import _names  # here, not at the top: ``_names`` imports this module

    return _names.resolve(cols, bind=bind, universe=universe)


def _sources(cat: _Catalog, ref: ColumnRef) -> list[tuple[str, str]]:
    if ref.sqlite_table == _REGION_TABLE:
        return cat.region_sources(ref.column)
    return [(ref.provider, ref.sqlite_table)]


# ------------------------------------------------------------------------ inputs


def check_ids(ids: Iterable[str]) -> list[str]:
    """The ids as a list of plain ``str``; anything else raises ``TypeError``.

    ``str`` subclasses (``numpy.str_``) are accepted. A single ``str`` is refused: it
    would be read as a sequence of one-character ids.
    """
    if isinstance(ids, (str, bytes)):
        raise TypeError(f"ids must be a sequence of str, not a single {type(ids).__name__}")
    try:
        raw = list(ids)
    except TypeError:
        raise TypeError(f"ids must be a sequence of str, got {type(ids).__name__}") from None
    out = [i if type(i) is str else _plain(i) for i in raw]
    return out


def _plain(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"ids must be str, got {type(value).__name__}: {value!r}")
    return str.__str__(value)


def as_years(year: object) -> tuple[list[int], bool]:
    """The years of a ``year=`` argument, ascending and unique, and whether it was a scalar.

    Accepts an ``int`` (numpy integers included) or an iterable of integers that is not a
    ``str`` or ``bytes`` (``range``, ``list``, ``set``, ``np.ndarray``, ``pd.Index``,
    ``pd.Series``, an ``Int64`` array). ``bool``, ``str``, ``float`` and ``slice`` raise
    ``TypeError`` (a slice would be exclusive in Python and inclusive in pandas); a missing
    element raises ``ValueError``.
    """
    if _is_missing(year):
        raise ValueError("year must not be missing")
    if _is_year(year):
        return [int(year)], True  # pyright: ignore[reportArgumentType]
    if isinstance(year, (str, bytes, slice)) or not isinstance(year, Iterable):
        raise TypeError(
            f"year must be an int or an iterable of ints, got {type(year).__name__}: {year!r}"
        )
    found: set[int] = set()
    for item in year:  # pyright: ignore[reportUnknownVariableType]
        if _is_missing(item):
            raise ValueError("year must not contain missing values")
        if not _is_year(item):
            raise TypeError(f"years must be ints, got {type(item).__name__}: {item!r}")  # pyright: ignore[reportUnknownArgumentType]
        found.add(int(item))  # pyright: ignore[reportUnknownArgumentType]
    return sorted(found), False


def _is_year(value: object) -> bool:
    return isinstance(value, numbers.Integral) and not isinstance(value, (bool, np.bool_))


def _is_missing(value: object) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    return isinstance(value, (float, np.floating)) and bool(np.isnan(value))


def as_date(value: dt.date | str | None) -> dt.date:
    """``valid_at`` as a date: ``None`` is today; ISO ``YYYY-MM-DD`` strings are accepted."""
    if value is None:
        return today()
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        try:
            return dt.date.fromisoformat(value)
        except ValueError:
            raise ValueError(f"valid_at must be a date or YYYY-MM-DD, got {value!r}") from None
    raise TypeError(f"valid_at must be a date or YYYY-MM-DD, got {type(value).__name__}")


def today() -> dt.date:
    """Today's date. The core may read the clock (REQ-19); only build code may not."""
    return dt.date.today()  # noqa: TID251


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


# ------------------------------------------------------------------------- reads


def _values(refs: Sequence[ColumnRef], ids: list[str]) -> list[list[Any]]:
    """SQLite values of ``refs`` for ``ids``, in ``ids`` order; ``None`` where missing."""
    cat = _catalog()
    unique = list(dict.fromkeys(ids))
    groups: dict[tuple[str, str], set[str]] = {}
    for ref in refs:
        for source in _sources(cat, ref):
            groups.setdefault(source, set()).add(ref.column)
    maps: dict[tuple[str, str, str], dict[str, Any]] = {}
    if unique:
        payload = json.dumps(unique, separators=(",", ":"))
        for (provider, table), names in groups.items():
            found = _region_rows(provider, table, sorted(names), payload)
            maps.update({(provider, table, name): by_id for name, by_id in found.items()})
    result: list[list[Any]] = []
    for ref in refs:
        merged: dict[str, Any] = {}
        for provider, table in reversed(_sources(cat, ref)):  # the first source wins
            merged.update(maps.get((provider, table, ref.column), ()))
        result.append(list(map(merged.get, ids)))
    return result


def _region_rows(
    provider: str, table: str, columns: list[str], payload: str
) -> dict[str, dict[str, Any]]:
    """``{column: {id: value}}`` of one table for the ids of the JSON array ``payload``.

    One statement; an id the table lacks is absent from every inner mapping.
    """
    select_list = ", ".join(_quote(c) for c in columns)
    rows = _providers.query(
        provider,
        f'SELECT "id", {select_list} FROM {_quote(table)} '
        'WHERE "id" IN (SELECT value FROM json_each(?))',
        (payload,),
    )
    if not rows:
        return {}
    transposed = list(zip(*rows, strict=True))
    return {
        name: dict(zip(transposed[0], transposed[j], strict=True))
        for j, name in enumerate(columns, start=1)
    }


def values(
    cols: Sequence[str], ids: Iterable[str], *, bind: Mapping[str, str] | None = None
) -> tuple[list[ColumnRef], list[list[Any]]]:
    """Resolve ``cols`` and read their raw Python values for ``ids`` (``None`` when missing)."""
    refs = _resolve(_check_cols(cols), bind)
    return refs, _values(refs, check_ids(ids))


def _check_cols(cols: Sequence[str]) -> Sequence[str]:
    if isinstance(cols, (str, bytes)):
        raise TypeError(
            f"cols must be a sequence of column names, not a single {type(cols).__name__}"
        )
    return list(cols)


def select(
    cols: Sequence[str],
    ids: Iterable[str],
    *,
    bind: Mapping[str, str] | None = None,
    year: YearArg | None = None,
) -> pd.DataFrame:
    """Read ``cols`` for ``ids``: one statement per ``(provider, table)``, ids via ``json_each``.

    Without ``year`` the result has one row per input id, in the input order, duplicates
    kept, indexed by ``id`` (dtype ``STRING_DTYPE``), and reads the ``region`` universe. A
    value that does not exist is ``pd.NA``, except where pandas has no such marker: it is
    ``NaN`` in a ``category`` column (a ``pd.Categorical`` cannot hold ``pd.NA``) and
    ``NaT`` in a ``date`` column. Test for it with ``isna()``, never with ``is pd.NA``.
    Columns are cast to the schema dtypes (ADR 0002). Non-``str`` ids raise ``TypeError``. Retired regions are
    reached: validity filters belong to ``regions()`` and ``children()``. Column
    references: see the module docstring. ``bind`` maps short names to qualified ones for
    this call and wins over ``mundi.bind``.

    With ``year`` the call reads the ``historic`` universe, and only historic columns and
    the identity columns (``IDENTITY_COLUMNS``) are allowed. An identity value is repeated
    on every row of its id. A scalar year gives one row per input id, indexed by ``id``. An
    iterable of years (see ``as_years``) gives the full grid, ``len(ids) * len(unique
    years)`` rows indexed by ``(id, year)``: ids in input order, years ascending, NA where
    a value is missing. ``valid_at`` plays no part: a historic row can lie outside the
    validity of its region. With duplicate ids the ``(id, year)`` index is not unique, so
    ``.loc`` returns several rows and ``.unstack()`` raises.

    Raises:
        TypeError: ``ids`` or ``year`` have the wrong type.
        ValueError: ``year`` has a missing element, or a column belongs to the other
            universe (a historic column without ``year``, a region column with it).
    """
    names = _check_cols(cols)
    id_list = check_ids(ids)
    if year is None:
        return _select_region(names, id_list, bind)
    years, scalar = as_years(year)
    return _select_historic(names, id_list, years, scalar, bind)


Cell = tuple[str, int] | None
"""Where a value came from: ``(provider, _prov)``, or ``None`` when the value is missing."""


def provenance(
    col: str,
    ids: Iterable[str],
    *,
    bind: Mapping[str, str] | None = None,
    year: YearArg | None = None,
) -> pd.DataFrame:
    """Say where each value of the column ``col`` came from, for ``ids``.

    The result has the index ``select([col], ids, bind=bind, year=year)`` has (same rows,
    same order, duplicates kept) and the columns ``PROVENANCE_COLUMNS``: the ``provider``
    that holds the value; ``source_id``, ``ref`` (the reference date, ``datetime64[s]``)
    and ``method`` (``observed``, ``projected``, ``estimated`` or ``derived:<policy>``) of
    the record the value points to; and the fields of that source in ``_mundi_sources``
    (``publisher``, ``dataset``, ``revision``, ``url``, ``license``, ``license_status``,
    ``attribution``). Where the value is missing the whole row is missing: ``pd.NA``, and
    ``NaT`` in ``ref``.

    Without ``year`` it reads a region-universe column or an identity column. With
    ``year`` it reads a historic column only, over the grid of ``select``.

    Raises:
        TypeError: ``col`` is not a ``str`` (one column per call), or ``ids`` or ``year``
            have the wrong type.
        ValueError: ``year`` has a missing element, the column belongs to the other
            universe, or ``year`` is given with an identity column.
    """
    if not isinstance(col, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError(
            f"provenance reads one column per call: col must be a str, got {type(col).__name__}"
        )
    id_list = check_ids(ids)
    if year is None:
        ref = _resolve([col], bind)[0]
        by_id = _region_cells(ref, list(dict.fromkeys(id_list)))
        return _provenance_frame(
            [by_id[i] for i in id_list], pd.Index(id_list, dtype=STRING_DTYPE, name="id")
        )
    years, scalar = as_years(year)
    ref = _resolve([col], bind, _HISTORIC_UNIVERSE)[0]
    if ref.universe != _HISTORIC_UNIVERSE:
        raise ValueError(
            f"{col!r} is an identity column: with year= provenance reads historic columns only"
        )
    rows, index = _historic_layout(id_list, years, scalar)
    grid = _historic_provenance_cells(ref, list(dict.fromkeys(id_list)), years)
    return _provenance_frame([grid[i] for i in rows], index)


def _region_cells(ref: ColumnRef, unique: list[str]) -> dict[str, Cell]:
    """The cell of each id for a region-universe column; the first source with a row wins."""
    cells: dict[str, Cell] = {i: None for i in unique}
    if not unique:
        return cells
    payload = json.dumps(unique, separators=(",", ":"))
    decided: set[str] = set()
    for provider, table in _sources(_catalog(), ref):
        found = _region_rows(provider, table, sorted({ref.column, _PROV_COLUMN}), payload)
        if not found:
            continue
        for id, value in found[ref.column].items():
            if id not in decided:
                decided.add(id)
                cells[id] = None if value is None else (provider, found[_PROV_COLUMN][id])
    return cells


def _historic_provenance_cells(ref: ColumnRef, unique: list[str], years: list[int]) -> list[Cell]:
    """The cell of each point of the grid ``unique ids x years`` of a historic column."""
    found = _historic_cells([ref], unique, years, extra=(_PROV_COLUMN,))
    key = (ref.provider, ref.sqlite_table)
    values = found.get((*key, ref.column))
    prov = found.get((*key, _PROV_COLUMN))
    if values is None or prov is None:
        return [None] * (len(unique) * len(years))
    return [
        None if value is None else (ref.provider, int(record))
        for value, record in zip(values, prov, strict=True)
    ]


def _provenance_frame(cells: Sequence[Cell], index: pd.Index) -> pd.DataFrame:
    """The frame of ``PROVENANCE_COLUMNS`` for ``cells``: one statement per provider."""
    wanted: dict[str, set[int]] = {}
    for cell in cells:
        if cell is not None:
            wanted.setdefault(cell[0], set()).add(cell[1])
    records: dict[Cell, tuple[Any, ...]] = {}
    for provider, prov_ids in wanted.items():
        rows = _providers.query(
            provider, _PROVENANCE_SQL, (json.dumps(sorted(prov_ids), separators=(",", ":")),)
        )
        records.update({(provider, row[0]): (provider, *row[1:]) for row in rows})
    nothing = (None,) * len(PROVENANCE_COLUMNS)
    table = [nothing if cell is None else records[cell] for cell in cells]
    columns = list(zip(*table, strict=True)) if table else [()] * len(PROVENANCE_COLUMNS)
    series: list[pd.Series] = []
    for name, vals in zip(PROVENANCE_COLUMNS, columns, strict=True):
        cast = _cast(list(vals), "date" if name == "ref" else "string", ())
        cast.index = index
        cast.name = name
        series.append(cast)
    return pd.concat(series, axis=1)


_PROVENANCE_SQL = (
    'SELECT p."prov", p."source_id", p."ref", p."method", s."publisher", s."dataset", '
    's."revision", s."url", s."license", s."license_status", s."attribution" '
    'FROM "_mundi_prov" p JOIN "_mundi_sources" s ON s."source_id" = p."source_id" '
    'WHERE p."prov" IN (SELECT value FROM json_each(?))'
)


def _select_region(
    names: Sequence[str], id_list: list[str], bind: Mapping[str, str] | None
) -> pd.DataFrame:
    refs = _resolve(names, bind)
    columns = _values(refs, id_list)
    index = pd.Index(id_list, dtype=STRING_DTYPE, name="id")
    return _frame(names, refs, columns, index)


def _frame(
    names: Sequence[str], refs: Sequence[ColumnRef], columns: Sequence[Any], index: pd.Index
) -> pd.DataFrame:
    """The columns cast to their schema dtypes, all sharing ``index``."""
    series: list[pd.Series] = []
    for name, ref, vals in zip(names, refs, columns, strict=True):
        cast = _cast(vals, ref.dtype, ref.levels)
        cast.index = index
        cast.name = name
        series.append(cast)
    if not series:
        return pd.DataFrame(index=index)
    return pd.concat(series, axis=1)


def _select_historic(
    names: Sequence[str],
    id_list: list[str],
    years: list[int],
    scalar: bool,
    bind: Mapping[str, str] | None,
) -> pd.DataFrame:
    refs = _resolve(names, bind, _HISTORIC_UNIVERSE)
    unique = list(dict.fromkeys(id_list))
    width = len(years)
    identity = iter(_values([r for r in refs if r.universe == _REGION_UNIVERSE], id_list))
    grid = iter(
        _historic_grid([r for r in refs if r.universe == _HISTORIC_UNIVERSE], unique, years)
    )
    rows, index = _historic_layout(id_list, years, scalar)
    columns: list[Any] = []
    for ref in refs:
        if ref.universe == _REGION_UNIVERSE:  # an identity value repeats on the rows of its id
            values = np.empty(len(id_list), dtype=object)
            values[:] = next(identity)
            columns.append(np.repeat(values, width))
        else:
            columns.append(next(grid)[rows])
    return _frame(names, refs, columns, index)


def _historic_layout(
    id_list: list[str], years: list[int], scalar: bool
) -> tuple[np.ndarray[Any, Any], pd.Index]:
    """The grid row that each output row reads, and the index of the result.

    The grid is ``unique ids x years`` in id-major order (see ``_historic_grid``); the
    index is ``id`` for a scalar year and ``(id, year)`` otherwise (RFC item 11).
    """
    unique = list(dict.fromkeys(id_list))
    width = len(years)
    rows = (pd.Index(unique).get_indexer(id_list)[:, None] * width + np.arange(width)).ravel()
    ids_index = pd.Index(id_list, dtype=STRING_DTYPE, name="id")
    if scalar:
        return rows, ids_index
    index = pd.MultiIndex.from_arrays(
        [
            ids_index.repeat(width),
            pd.Index(np.tile(np.array(years, dtype="int64"), len(id_list)), name="year"),
        ]
    )
    return rows, index


def _historic_grid(refs: Sequence[ColumnRef], unique: list[str], years: list[int]) -> list[Any]:
    """Object arrays over the grid ``unique ids x years`` (``None`` where missing), one per ref."""
    found = _historic_cells(refs, unique, years)
    empty = np.full(len(unique) * len(years), None, dtype=object)
    return [found.get((r.provider, r.sqlite_table, r.column), empty) for r in refs]


def _historic_cells(
    refs: Sequence[ColumnRef],
    unique: list[str],
    years: list[int],
    extra: Sequence[str] = (),
) -> dict[tuple[str, str, str], np.ndarray[Any, Any]]:
    """The grid arrays of ``refs`` and of the ``extra`` columns of their tables.

    Keys are ``(provider, table, column)``; a table with no row in the grid is absent. One
    statement per ``(provider, table)``; ids and years are bound through ``json_each`` and
    served by the ``(id, year)`` primary key.
    """
    width = len(years)
    size = len(unique) * width
    groups: dict[tuple[str, str], set[str]] = {}
    for ref in refs:
        groups.setdefault((ref.provider, ref.sqlite_table), set()).add(ref.column)
    found: dict[tuple[str, str, str], np.ndarray[Any, Any]] = {}
    if unique and years:
        id_payload = json.dumps(unique, separators=(",", ":"))
        year_payload = json.dumps(years, separators=(",", ":"))
        id_index = pd.Index(unique)
        year_array = np.array(years, dtype="int64")
        for (provider, table), columns in groups.items():
            ordered = sorted(columns | set(extra))
            select_list = ", ".join(_quote(c) for c in ordered)
            # The range lets SQLite scan the years of an id in key order; the unary plus keeps
            # the exact years as a filter instead of one key lookup per (id, year) pair.
            rows = _providers.query(
                provider,
                f'SELECT "id", "year", {select_list} FROM {_quote(table)} '
                'WHERE "id" IN (SELECT value FROM json_each(?)) '
                'AND "year" BETWEEN ? AND ? AND +"year" IN (SELECT value FROM json_each(?))',
                (id_payload, years[0], years[-1], year_payload),
            )
            if not rows:
                continue
            transposed = list(zip(*rows, strict=True))
            at = id_index.get_indexer(transposed[0]) * width + np.searchsorted(
                year_array, np.array(transposed[1], dtype="int64")
            )
            for j, name in enumerate(ordered, start=2):
                grid = np.full(size, None, dtype=object)
                grid[at] = np.array(transposed[j], dtype=object)
                found[(provider, table, name)] = grid
    return found


def lookup(col: str, id: str, *, year: YearArg | None = None) -> Any:
    """One indexed lookup: the Python value of ``col`` for ``id``, ``None`` when missing.

    With a scalar ``year`` it reads the historic universe and gives the value of that year.
    With an iterable of years it gives the ``Series`` of ``select``, indexed by ``year``.
    """
    if year is None:
        return _lookup_row(col, id, _REGION_UNIVERSE, None)
    years, scalar = as_years(year)
    if scalar:
        return _lookup_row(col, id, _HISTORIC_UNIVERSE, years[0])
    return select([col], [id], year=years)[col].droplevel("id")


def _lookup_row(col: str, id: str, universe: str, year: int | None) -> Any:
    cat = _catalog()
    ref = _resolve([col], None, universe)[0]
    column = _quote(ref.column)
    sql = f'SELECT {column} FROM {{table}} WHERE "id" = ?'
    params: tuple[Any, ...] = (id,)
    if year is not None and ref.universe == _HISTORIC_UNIVERSE:
        sql += ' AND "year" = ?'
        params = (id, year)
    for provider, table in _sources(cat, ref):
        rows = _providers.query(provider, sql.format(table=_quote(table)), params)
        if rows:
            return scalar(rows[0][0], ref.dtype)
    return None


# --------------------------------------------------------- identity and hierarchy


def known_ids(ids: list[str]) -> set[str]:
    """The subset of ``ids`` that has a row in the ``region`` table of some provider."""
    cat = _catalog()
    found: set[str] = set()
    if not ids:
        return found
    payload = json.dumps(list(dict.fromkeys(ids)), separators=(",", ":"))
    for provider in cat.region:
        rows = _providers.query(
            provider,
            'SELECT "id" FROM "region" WHERE "id" IN (SELECT value FROM json_each(?))',
            (payload,),
        )
        found.update(r[0] for r in rows)
    return found


def _validity(cat: _Catalog, provider: str, day: dt.date) -> tuple[str, list[Any]]:
    """The SQL predicate (half-open validity, REQ-18) and its parameters."""
    columns = cat.region[provider]
    clauses: list[str] = []
    params: list[Any] = []
    if "valid_from" in columns:
        clauses.append('("valid_from" IS NULL OR "valid_from" <= ?)')
        params.append(day.isoformat())
    if "valid_to" in columns:
        clauses.append('("valid_to" IS NULL OR ? < "valid_to")')
        params.append(day.isoformat())
    return (" AND ".join(clauses) or "1"), params


def valid_ids(ids: list[str] | None, day: dt.date) -> list[str]:
    """The ids valid at ``day`` (``valid_from <= day < valid_to``), ascending.

    ``ids=None`` lists every valid region of the installed providers.
    """
    cat = _catalog()
    found: set[str] = set()
    payload = None if ids is None else json.dumps(list(dict.fromkeys(ids)), separators=(",", ":"))
    if payload == "[]":
        return []
    for provider in cat.region:
        predicate, params = _validity(cat, provider, day)
        sql = f'SELECT "id" FROM "region" WHERE {predicate}'
        if payload is not None:
            sql += ' AND "id" IN (SELECT value FROM json_each(?))'
            params.append(payload)
        found.update(r[0] for r in _providers.query(provider, sql, params))
    return sorted(found)


def relation_kind(relation: str) -> str:
    """``partition`` or ``overlay``; ``ValueError`` for a relation no provider declares."""
    kind = _catalog().relations.get(relation)
    if kind is None:
        known = ", ".join(sorted(_catalog().relations)) or "none"
        raise ValueError(f"unknown relation {relation!r} (declared: {known})")
    return kind


class NestedMembers(NamedTuple):
    """A member of a set that lies inside another member, through a partition relation."""

    descendant: str
    ancestor: str
    relation: str


def find_nested(ids: Iterable[str], /) -> NestedMembers | None:
    """One pair of ``ids`` where the first lies below the second in a partition relation.

    Ancestors are followed at any depth, through the partition relations of every enabled
    provider (``region_m2m``), so ``XX`` and a state of a country are found as well as a
    municipality and its state. The walk goes upward from the members, one statement per
    provider and level, and visits each region once: its cost depends on the number of
    members and ancestors, not on the size of the tables. Validity dates are ignored: a
    retired member still counts the territory twice. When several pairs exist, the
    smallest ``(descendant, ancestor)`` of the first level that has one is returned.
    """
    cat = _catalog()
    members = frozenset(ids)
    partitions = sorted(r for r, kind in cat.relations.items() if kind == "partition")
    if len(members) < 2 or not partitions:
        return None
    relation_payload = json.dumps(partitions, separators=(",", ":"))
    origin = {i: i for i in members}  # a region reached while walking up, to its member
    frontier = sorted(members)
    while frontier:
        payload = json.dumps(frontier, separators=(",", ":"))
        edges: list[tuple[str, str, str]] = []
        for provider in cat.relation_providers:
            edges += _providers.query(
                provider,
                'SELECT "child", "parent", "relation" FROM "region_m2m" '
                'WHERE "child" IN (SELECT value FROM json_each(?)) '
                'AND "relation" IN (SELECT value FROM json_each(?))',
                (payload, relation_payload),
            )
        found = [
            NestedMembers(origin[child], parent, relation)
            for child, parent, relation in edges
            if parent in members and parent != origin[child]
        ]
        if found:
            return min(found)
        frontier = []
        for child, parent, _ in sorted(edges):
            if parent not in origin:
                origin[parent] = origin[child]
                frontier.append(parent)
    return None


def children_ids(parent: str, relation: str, day: dt.date) -> list[str]:
    """Ids of the children of ``parent`` in ``relation`` that are valid at ``day``, ascending."""
    relation_kind(relation)
    cat = _catalog()
    children: set[str] = set()
    for provider in cat.relation_providers:
        rows = _providers.query(
            provider,
            'SELECT "child" FROM "region_m2m" WHERE "parent" = ? AND "relation" = ?',
            (parent, relation),
        )
        children.update(r[0] for r in rows)
    return valid_ids(sorted(children), day)
