"""The closed filter DSL behind ``regions()`` and ``countries()`` (ADR 0009, ADR 0010).

A filter is a keyword ``provider__column[__op]`` or, equivalently, a dict-form key
``"provider.column[__op]"``. A key is parsed from the right: its last segment is an
operator when it is in the closed set ``eq ne gt ge lt le in isnull`` (``eq`` otherwise),
and what is left is ``provider__column`` (qualified) or a single name (a reserved identity
name or a short name, resolved with ``bind``). There is no chaining.

Plan: one SQL statement per filter, on one provider table, then the ids are intersected in
Python. No statement ever ATTACHes a second file, so the SQLite limit of 10 attached files
(ADR 0003) cannot be reached, whatever the number of providers a call mentions. Values are
bound as SQL parameters and never interpolated; identifiers come from the catalog and are
quoted.

Missing values never match ``eq ne gt ge lt le in``. ``isnull=True`` matches the regions
whose value is missing, including those a provider has no row for, which is what
``select`` reports as NA.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np

from mundi import _names, _providers, _select
from mundi._select import ColumnRef
from mundi.errors import UnknownRegion

if TYPE_CHECKING:
    from mundi._select import _Catalog  # pyright: ignore[reportPrivateUsage]

__all__ = ["Clause", "find", "parse_key"]

_COMPARISONS = {"eq": "=", "ne": "<>", "gt": ">", "ge": ">=", "lt": "<", "le": "<="}
_NUMERIC = ("Int64", "Float64")
_CONTINENT_RELATION = "continent"
_M49_RELATION = "m49"
_M49_TYPE = "m49_area"
_CONTINENT_TYPE = "continent"
_ID_ARGUMENT_TYPES = {
    "country": ("country", "withdrawn_country"),
    "continent": (_CONTINENT_TYPE,),
    "m49": (_M49_TYPE, "world"),
}
"""Region types each id argument accepts; the world is the root of the ``m49`` partition."""
_COVERAGE_TABLE = "level_coverage"


@dataclass(frozen=True)
class Clause:
    """One filter: the column name as ``_names`` resolves it, the operator and the value."""

    name: str
    op: str
    value: Any


def parse_key(key: str) -> tuple[str, str]:
    """Split a filter key into ``(column name, operator)``. ``ValueError`` if malformed."""
    if not isinstance(key, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError(f"filter names must be str, got {type(key).__name__}: {key!r}")
    provider, dot, rest = key.partition(".")
    segments = rest.split("__") if dot else key.split("__")
    op = "eq"
    if len(segments) > 1 and segments[-1] in _names.OPERATORS:
        op = segments.pop()
    elif _has_unknown_operator(bool(dot), segments):
        raise _unknown_operator(key, segments[-1])
    if any(not s or "." in s for s in segments) or (dot and not provider):
        raise ValueError(f"malformed filter {key!r}")
    if dot:
        if len(segments) != 1:
            raise ValueError(f"malformed filter {key!r}: expected 'provider.column[__op]'")
        return f"{provider}.{segments[0]}", op
    if len(segments) > 2:
        raise ValueError(
            f"malformed filter {key!r}: expected 'provider__column[__op]' (operators do not chain)"
        )
    return ".".join(segments), op


def _unknown_operator(key: str, op: str) -> ValueError:
    return ValueError(
        f"unknown operator {op!r} in filter {key!r}: the closed set is {' '.join(_names.OPERATORS)}"
    )


def _check_operator(cat: _Catalog, key: str, name: str, bind: Mapping[str, str] | None) -> None:
    """``ValueError`` when ``key`` is ``column__something`` and not ``provider__column``.

    ``parse_key`` reads both as ``provider.column``; only the catalog tells them apart.
    """
    first, _, second = name.partition(".")
    if not second or "." in key or first in cat.snap:
        return
    if _names.is_short_name(cat, first, bind):
        raise _unknown_operator(key, second)


def _has_unknown_operator(qualified_by_dot: bool, segments: list[str]) -> bool:
    """Whether a key with no known operator ends in a segment that can only be one.

    ``provider__column`` also has two segments, so without a dot the key has an unknown
    operator only when its first segment is a reserved identity name (``name__contains``).
    """
    if len(segments) != 2 or not all(segments):
        return False
    return qualified_by_dot or segments[0] in _select.IDENTITY_COLUMNS


# ------------------------------------------------------------------------ values


def _plain(value: Any) -> Any:
    return value.item() if isinstance(value, np.generic) else value


def _scalar(ref: ColumnRef, key: str, value: Any) -> Any:
    """``value`` as the SQLite parameter for a comparison with column ``ref``."""
    value = _plain(value)
    where = f"filter {key!r} on {ref.dtype} column {ref.provider}.{ref.column}"
    if value is None:
        raise TypeError(f"{where}: None never matches; use {key.split('__')[0]}__isnull=True")
    match ref.dtype:
        case "Int64" | "Float64":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{where}: expected a number, got {value!r}")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"{where}: {value!r} is not finite")
            return value
        case "boolean":
            if not isinstance(value, bool):
                raise TypeError(f"{where}: expected a bool, got {value!r}")
            return int(value)
        case "string" | "category":
            if not isinstance(value, str):
                raise TypeError(f"{where}: expected a str, got {value!r}")
            return str(value)
        case "date":
            if isinstance(value, dt.datetime):
                return value.date().isoformat()
            if isinstance(value, dt.date):
                return value.isoformat()
            if isinstance(value, str):
                try:
                    return dt.date.fromisoformat(value).isoformat()
                except ValueError:
                    pass
            raise TypeError(f"{where}: expected a date or YYYY-MM-DD, got {value!r}")
    raise TypeError(f"{where}: columns of this dtype cannot be filtered")


def _members(value: Any, key: str) -> list[Any]:
    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, Iterable):
        raise TypeError(f"filter {key!r} takes a collection of values, got {value!r}")
    return list(value)  # pyright: ignore[reportUnknownArgumentType]


# ------------------------------------------------------------------ evaluation


def _quote(name: str) -> str:
    return _select._quote(name)  # pyright: ignore[reportPrivateUsage]


def _matching(cat: Any, ref: ColumnRef, key: str, op: str, value: Any) -> tuple[set[str], bool]:
    """The ids whose column satisfies ``op value``, and whether to exclude them instead."""
    column = _quote(ref.column)
    exclude = False
    params: list[Any]
    if op == "isnull":
        if not isinstance(_plain(value), bool):
            raise TypeError(f"filter {key!r} takes True or False, got {value!r}")
        exclude = bool(_plain(value))  # missing = every region minus the ones with a value
        predicate, params = f"{column} IS NOT NULL", []
    elif op == "in":
        members = [_scalar(ref, key, v) for v in _members(value, key)]
        predicate = f"{column} IN (SELECT value FROM json_each(?))"
        params = [json.dumps(members, separators=(",", ":"))]
    else:
        predicate, params = f"{column} {_COMPARISONS[op]} ?", [_scalar(ref, key, value)]
    if ref.sqlite_table == "region":
        sources = cat.region_sources(ref.column)
    else:
        sources = [(ref.provider, ref.sqlite_table)]
    found: set[str] = set()
    for provider, table in sources:
        rows = _providers.query(
            provider, f'SELECT "id" FROM {_quote(table)} WHERE {predicate}', params
        )
        found.update(r[0] for r in rows)
    return found, exclude


def _coverage_leaves(cat: Any, country: str, level: int) -> set[str]:
    """The ``level_coverage`` leaves of ``(country, level)``; a provider without the table adds none."""
    leaves: set[str] = set()
    for provider, p in cat.snap.items():
        if p.enabled:
            rows = _providers.query(
                provider,
                f'SELECT "leaf_id" FROM "{_COVERAGE_TABLE}" '
                'WHERE "country" = ? AND "admin_level" = ?',
                (country, level),
            )
            leaves.update(r[0] for r in rows)
    return leaves


def _descendants(root: str, relation: str, day: dt.date) -> set[str]:
    """Every region below ``root`` in ``relation`` valid at ``day`` (transitive)."""
    found: set[str] = set()
    queue = deque([root])
    while queue:
        for child in _select.children_ids(queue.popleft(), relation, day):
            if child not in found:
                found.add(child)
                queue.append(child)
    return found


def _check_known(id: str, what: str) -> None:
    if not isinstance(id, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError(f"{what} must be a region id (str), got {type(id).__name__}: {id!r}")
    if not _select.known_ids([id]):
        raise UnknownRegion(
            f"{what}: no region with id {id!r} (ids are exact, not case-folded; "
            "code() resolves names and codes to ids)"
        )


def _check_type(id: str, what: str) -> None:
    """``ValueError`` when the region ``id`` cannot be the argument ``what``, such as a state."""
    kind = _select.lookup("type", id)
    accepted = _ID_ARGUMENT_TYPES[what]
    if kind not in accepted:
        raise ValueError(
            f"{what}: {id!r} is a region of type {kind!r}, expected {' or '.join(accepted)}"
        )


def _check_parent(parent_id: str) -> None:
    """``ValueError`` with a hint when ``parent_id`` is a continent or an M49 area (REQ-62)."""
    kind = _select.lookup("type", parent_id)
    if kind == _CONTINENT_TYPE:
        raise ValueError(
            f"{parent_id!r} is a continent: continents are the `continent` overlay, "
            "not default parents; use `continent=`"
        )
    if kind == _M49_TYPE:
        raise ValueError(
            f"{parent_id!r} is an M49 area: M49 areas are the `m49` partition, "
            "not default parents; use `m49=`"
        )


def find(
    ids: list[str] | None,
    day: dt.date,
    *,
    filters: Mapping[str, Any],
    admin_level: int | None = None,
    country: str | None = None,
    cover: bool = False,
    parent_id: str | None = None,
    continent: str | None = None,
    m49: str | None = None,
    bind: Mapping[str, str] | None = None,
) -> list[str]:
    """The ids, ascending, that satisfy every constraint (they combine with AND).

    ``ids=None`` starts from the regions valid at ``day``; explicit ids start from
    themselves. See ``mundi.regions`` for the meaning of each constraint.
    """
    if cover and (admin_level is None or country is None):
        raise ValueError("cover=True needs both admin_level= and country=")
    if isinstance(admin_level, bool) or not (admin_level is None or isinstance(admin_level, int)):
        raise TypeError(f"admin_level must be an int, got {admin_level!r}")
    for what, value in (("country", country), ("parent_id", parent_id)):
        if value is not None and not isinstance(value, str):
            raise TypeError(f"{what} must be a region id (str), got {value!r}")
    cat = _select._catalog()  # pyright: ignore[reportPrivateUsage]

    explicit: list[tuple[str, str, Any]] = []
    if admin_level is not None:
        explicit.append(("admin_level", "eq", admin_level))
    if country is not None:
        explicit.append(("country_id", "eq", country))
    clauses = [(k, Clause(*parse_key(k), v)) for k, v in filters.items()]
    for key, clause in clauses:
        _check_operator(cat, key, clause.name, bind)
    names = [name for name, _, _ in explicit] + [c.name for _, c in clauses]
    try:
        refs = dict(zip(names, _names.resolve(names, bind=bind), strict=True))
    except _names.OtherUniverseColumn as exc:
        raise ValueError(
            f"filters on historic columns are not supported ({exc.column}, {exc.universe} "
            "universe); select with year= and filter the frame"
        ) from None
    if country is not None:
        _check_known(country, "country")
        _check_type(country, "country")
    if parent_id is not None:
        _check_known(parent_id, "parent_id")
        _check_parent(parent_id)
        refs["parent_id"] = _names.resolve(["parent_id"])[0]
    if continent is not None:
        _check_known(continent, "continent")
        _check_type(continent, "continent")
    if m49 is not None:
        _check_known(m49, "m49")
        _check_type(m49, "m49")

    result = set(_select.valid_ids(None, day) if ids is None else ids)
    core: set[str] | None = None
    for name, op, value in explicit:
        match, _ = _matching(cat, refs[name], name, op, value)
        core = match if core is None else core & match
    if cover and core is not None and admin_level is not None and country is not None:
        core |= _coverage_leaves(cat, country, admin_level)
    if core is not None:
        result &= core
    if parent_id is not None:
        match, _ = _matching(cat, refs["parent_id"], "parent_id", "eq", parent_id)
        result &= match
    if continent is not None:
        result &= set(_select.children_ids(continent, _CONTINENT_RELATION, day))
    if m49 is not None:
        result &= _descendants(m49, _M49_RELATION, day)
    for key, clause in clauses:
        if not result:
            break
        match, exclude = _matching(cat, refs[clause.name], key, clause.op, clause.value)
        result = result - match if exclude else result & match
    return sorted(result)
