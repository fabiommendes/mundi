"""Batch reads: ``select(cols, ids)`` and the lookups behind ``Region`` and ``RegionSet``.

Implements ADR 0002 (dtype casts), ADR 0009 (qualified names) and ADR 0010 (reads go
batch-first through one primitive).

Column references in part (a) of the core reads:

* ``provider.column``: a column of a data table of the ``region`` universe. A column that
  exists only in a ``historic`` table raises ``NotImplementedError`` (the year argument
  of a historic read is an open API decision);
* a bare identity name (``name``, ``type``, ...): read from the ``region`` tables of the
  enabled providers, the spine first. Ids are unique across providers, so at most one
  row answers.

Short names, ``bind`` and the DSL arrive with part (b), which replaces ``_resolve`` only.

Everything is read through ``mundi._providers.query``, so a read sees one consistent
snapshot. The catalog of columns is rebuilt when the snapshot changes.
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import pandas as pd

from mundi import _providers
from mundi._providers import SPINE_PROVIDER
from mundi.errors import ProviderDisabled, ProviderNotInstalled

__all__ = [
    "IDENTITY_COLUMNS",
    "ColumnRef",
    "pandas_dtype",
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

_REGION_TABLE = "region"
_RELATION_TABLE = "region_m2m"
_REGION_UNIVERSE = "region"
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
        self.refs: dict[str, ColumnRef] = {}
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


def _resolve(cols: Sequence[str]) -> list[ColumnRef]:
    """Resolve column references. Part (b) replaces this function (short names, ``bind``)."""
    cat = _catalog()
    return [_resolve_one(cat, col) for col in cols]


def _resolve_one(cat: _Catalog, col: str) -> ColumnRef:
    if not isinstance(col, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError(f"column names must be str, got {type(col).__name__}: {col!r}")
    ref = cat.refs.get(col)
    if ref is not None:
        return ref
    provider, dot, column = col.partition(".")
    if dot:
        ref = _qualified(cat, provider, column)
    elif col in IDENTITY_COLUMNS:
        ref = _identity(cat, col)
    else:
        raise NotImplementedError(
            f"short column name {col!r}: only qualified names ('provider.column') and the "
            "identity columns work for now"
        )
    cat.refs[col] = ref
    return ref


def _qualified(cat: _Catalog, provider: str, column: str) -> ColumnRef:
    p = cat.snap.get(provider)
    if p is None:
        raise ProviderNotInstalled(f"no provider {provider!r} installed")
    if p.reason is not None:
        raise ProviderDisabled(provider, p.reason)
    infos = cat.data[provider].get(column)
    if not infos:
        raise KeyError(f"provider {provider!r} has no column {column!r}")
    for info in infos:
        if info.universe == _REGION_UNIVERSE:
            return ColumnRef(provider, info.table, column, info.dtype, info.universe, info.levels)
    raise NotImplementedError(
        f"column {provider}.{column} is in a {infos[0].universe!r} table; reading historic "
        "data needs the year argument of the M2 API, which is not decided yet"
    )


def _identity(cat: _Catalog, column: str) -> ColumnRef:
    sources = cat.region_sources(column)
    if not sources:
        if SPINE_PROVIDER not in cat.snap:
            raise ProviderNotInstalled(f"no provider {SPINE_PROVIDER!r} installed")
        spine = cat.snap[SPINE_PROVIDER]
        if spine.reason is not None:
            raise ProviderDisabled(SPINE_PROVIDER, spine.reason)
        raise KeyError(f"no installed provider has the identity column {column!r}")
    first = cat.region[sources[0][0]][column]
    levels: list[str] = []
    for provider, _ in sources:
        levels.extend(lv for lv in cat.region[provider][column].levels if lv not in levels)
    return ColumnRef(
        sources[0][0], _REGION_TABLE, column, first.dtype, _REGION_UNIVERSE, tuple(levels)
    )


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
            columns = sorted(names)
            select_list = ", ".join(_quote(c) for c in columns)
            rows = _providers.query(
                provider,
                f'SELECT "id", {select_list} FROM {_quote(table)} '
                'WHERE "id" IN (SELECT value FROM json_each(?))',
                (payload,),
            )
            if not rows:
                continue
            transposed = list(zip(*rows, strict=True))
            for j, name in enumerate(columns, start=1):
                maps[(provider, table, name)] = dict(zip(transposed[0], transposed[j], strict=True))
    result: list[list[Any]] = []
    for ref in refs:
        merged: dict[str, Any] = {}
        for provider, table in reversed(_sources(cat, ref)):  # the first source wins
            merged.update(maps.get((provider, table, ref.column), ()))
        result.append(list(map(merged.get, ids)))
    return result


def values(cols: Sequence[str], ids: Iterable[str]) -> tuple[list[ColumnRef], list[list[Any]]]:
    """Resolve ``cols`` and read their raw Python values for ``ids`` (``None`` when missing)."""
    refs = _resolve(_check_cols(cols))
    return refs, _values(refs, check_ids(ids))


def _check_cols(cols: Sequence[str]) -> Sequence[str]:
    if isinstance(cols, (str, bytes)):
        raise TypeError(
            f"cols must be a sequence of column names, not a single {type(cols).__name__}"
        )
    return list(cols)


def select(cols: Sequence[str], ids: Iterable[str]) -> pd.DataFrame:
    """Read ``cols`` for ``ids``: one statement per ``(provider, table)``, ids via ``json_each``.

    The result has one row per input id, in the input order, duplicates kept, indexed by
    ``id``. A value that does not exist is NA (``pd.NA``, ``NaT`` for dates). Columns are
    cast to the schema dtypes (ADR 0002). Non-``str`` ids raise ``TypeError``. Retired
    regions are reached: validity filters belong to ``regions()`` and ``children()``.
    Column references: see the module docstring.
    """
    names = _check_cols(cols)
    id_list = check_ids(ids)
    refs = _resolve(names)
    columns = _values(refs, id_list)
    index = pd.Index(id_list, name="id")
    series: list[pd.Series] = []
    for name, ref, vals in zip(names, refs, columns, strict=True):
        cast = _cast(vals, ref.dtype, ref.levels)
        cast.index = index
        cast.name = name
        series.append(cast)
    if not series:
        return pd.DataFrame(index=index)
    return pd.concat(series, axis=1)


def lookup(col: str, id: str) -> Any:
    """One indexed lookup: the Python value of ``col`` for ``id``, ``None`` when missing."""
    cat = _catalog()
    ref = _resolve_one(cat, col)
    column = _quote(ref.column)
    for provider, table in _sources(cat, ref):
        rows = _providers.query(
            provider, f'SELECT {column} FROM {_quote(table)} WHERE "id" = ?', (id,)
        )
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
