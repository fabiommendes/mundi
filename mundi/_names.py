"""Column-name resolution: qualified names, short names, ``bind`` and strict mode (ADR 0009).

A column reference is one of:

* ``provider.column``: always works. A provider that is not installed raises
  ``ProviderNotInstalled`` (naming the distribution for a first-party provider), never
  "unknown column". A column is read in the universe the call selects (``region`` without
  ``year=``, ``historic`` with it); one that exists only in the other universe raises
  ``OtherUniverseColumn``;
* a reserved identity name (``name``, ``type``, ...): read from the ``region`` tables, the
  spine first;
* a short name: the binding of the call, else the binding of the process (``bind``), else
  the only enabled provider that exports it in the requested universe. Several providers
  raise ``AmbiguousColumn`` and none raise ``UnknownColumn``. A name exported only in the
  other universe raises ``OtherUniverseColumn``. The error happens at use and never at
  import.

With ``MUNDI_STRICT_NAMES=1`` a short name that is not bound raises ``StrictNameError``,
which suggests the qualified name. Reserved identity names are not provider columns and
stay allowed.

``geometry`` is reserved too: it is not a column that can be read, but it can be bound, and
the binding says which ``wkb`` column ``to_geodataframe`` and ``df.mundi.geometry`` use
(``resolve_geometry``, ADR 0010).
"""

from __future__ import annotations

import os
import threading
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from mundi import _firstparty, _select
from mundi._providers import SPINE_PROVIDER
from mundi._select import IDENTITY_COLUMNS, ColumnRef
from mundi.errors import (
    AmbiguousColumn,
    ProviderDisabled,
    StrictNameError,
    UnknownColumn,
)

if TYPE_CHECKING:
    from mundi._select import _Catalog, _Info  # pyright: ignore[reportPrivateUsage]

__all__ = [
    "ENV_STRICT_NAMES",
    "GEOMETRY",
    "OPERATORS",
    "RESERVED_NAMES",
    "OtherUniverseColumn",
    "bind",
    "resolve",
    "resolve_geometry",
]

ENV_STRICT_NAMES = "MUNDI_STRICT_NAMES"
OPERATORS = ("eq", "ne", "gt", "ge", "lt", "le", "in", "isnull")
"""The closed set of DSL operators (ADR 0010)."""
GEOMETRY = "geometry"
"""The name of the geometry that ``mundi`` returns; binding it chooses the ``wkb`` column."""
RESERVED_NAMES = frozenset({*IDENTITY_COLUMNS, "name_key", GEOMETRY, *OPERATORS})
"""Names no provider may export (ADR 0009); ``bind`` refuses them all, except ``geometry``."""

_REGION_UNIVERSE = "region"
_HISTORIC_UNIVERSE = "historic"
_REGION_TABLE = "region"
_WKB = "wkb"
_GEOMETRY_PROVIDER = "naturalearth"  # the provider to suggest when there is no shape
_TRUTHY = frozenset({"1", "true", "yes", "on"})


class OtherUniverseColumn(ValueError):
    """A column exists, but only in the universe that the call does not read (ADR 0009)."""

    def __init__(self, message: str, column: str, universe: str) -> None:
        super().__init__(message)
        self.column = column
        self.universe = universe
        """The universe where the column exists."""


_bind_lock = threading.Lock()
_process_binds: dict[str, str] = {}


# ------------------------------------------------------------------------- bind


def bind(**short_names: str) -> None:
    """Bind short names to qualified columns for the whole process.

    ``mundi.bind(income_group="wesp.income_group")`` makes ``income_group`` mean that
    column in every later call, which settles an ambiguity. A per-call ``bind={...}`` wins
    over it. A target must be ``provider.column``. When its provider is enabled the column
    must exist, or ``UnknownColumn`` is raised now; a target whose provider is not
    installed or is disabled is accepted and fails at use. Reserved identity names cannot
    be bound (``ValueError``). ``mundi.bind(geometry="provider.column")`` chooses the column
    that ``to_geodataframe()`` and ``df.mundi.geometry()`` read.
    """
    checked = _check_bind(short_names)
    cat = _select._catalog()  # pyright: ignore[reportPrivateUsage]
    for target in checked.values():
        provider, _, column = target.partition(".")
        entry = cat.snap.get(provider)
        if entry is not None and entry.reason is None:
            _check_exists(cat, provider, column)
    with _bind_lock:
        _process_binds.update(checked)


def _clear_binds() -> None:
    """Drop every process binding (tests)."""
    with _bind_lock:
        _process_binds.clear()


def _check_bind(mapping: Mapping[str, str]) -> dict[str, str]:
    """Validate the shape of binding entries; ``ValueError`` or ``TypeError`` otherwise."""
    out: dict[str, str] = {}
    for short, target in mapping.items():
        if not isinstance(short, str) or not short.isidentifier() or "__" in short:  # pyright: ignore[reportUnnecessaryIsInstance]
            raise ValueError(f"cannot bind {short!r}: a short name is an identifier without '__'")
        if short in RESERVED_NAMES and short != GEOMETRY:
            raise ValueError(f"cannot bind {short!r}: it is a reserved identity or operator name")
        if not isinstance(target, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError(f"bind target of {short!r} must be 'provider.column', got {target!r}")
        provider, dot, column = target.partition(".")
        if not (dot and provider and column) or "." in column:
            raise ValueError(f"bind target of {short!r} must be 'provider.column', got {target!r}")
        out[short] = target
    return out


# ---------------------------------------------------------------------- resolve


def resolve(
    cols: Sequence[str],
    *,
    bind: Mapping[str, str] | None = None,
    universe: str = _REGION_UNIVERSE,
) -> list[ColumnRef]:
    """Resolve column references, in order. See the module docstring for the rules.

    ``bind`` is the per-call binding and wins over the process binding. ``universe`` is the
    universe the call reads: ``region`` (no ``year=``) or ``historic`` (``year=`` given).
    Reserved identity names resolve in both, as region-table columns.
    """
    if universe not in (_REGION_UNIVERSE, _HISTORIC_UNIVERSE):
        raise ValueError(f"unknown universe {universe!r}: use 'region' or 'historic'")
    call_binds = {} if bind is None else _check_bind(bind)
    cat = _select._catalog()  # pyright: ignore[reportPrivateUsage]
    return [_resolve_one(cat, col, call_binds, universe) for col in cols]


def _resolve_one(
    cat: _Catalog, col: str, call_binds: Mapping[str, str], universe: str
) -> ColumnRef:
    if not isinstance(col, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError(f"column names must be str, got {type(col).__name__}: {col!r}")
    ref = cat.refs.get((col, universe))
    if ref is not None:
        return ref
    provider, dot, column = col.partition(".")
    if dot:
        ref = _qualified(cat, provider, column, universe)
    elif col in IDENTITY_COLUMNS:
        ref = _identity(cat, col)
    elif col in RESERVED_NAMES:
        raise UnknownColumn(f"{col!r} is a reserved name and is not readable as a column")
    else:
        return _short(cat, col, call_binds, universe)
    cat.refs[(col, universe)] = ref
    return ref


def _check_provider(cat: _Catalog, provider: str) -> None:
    p = cat.snap.get(provider)
    if p is None:
        raise _firstparty.not_installed(provider)
    if p.reason is not None:
        raise ProviderDisabled(provider, p.reason)


def _check_exists(cat: _Catalog, provider: str, column: str) -> None:
    """``UnknownColumn`` unless ``provider`` exports ``column`` in some universe."""
    _check_provider(cat, provider)
    if not cat.data[provider].get(column):
        raise UnknownColumn(f"provider {provider!r} has no column {column!r}")


def _qualified(
    cat: _Catalog, provider: str, column: str, universe: str, *, short: str | None = None
) -> ColumnRef:
    """``provider.column`` in ``universe``; ``short`` is the name that was bound to it, if any."""
    _check_provider(cat, provider)
    infos = list(cat.data[provider].get(column, ()))
    if not infos:
        raise UnknownColumn(f"provider {provider!r} has no column {column!r}")
    for info in infos:
        if info.universe == universe:
            return ColumnRef(provider, info.table, column, info.dtype, info.universe, info.levels)
    other = infos[0].universe
    qualified = f"{provider}.{column}"
    if short is not None:
        message = (
            f"{short!r} is bound to {qualified}, a column of the {other} universe, but this "
            f"call reads the {universe} universe"
        )
    elif universe == _REGION_UNIVERSE:
        message = f"pass year= to read historic column {qualified}"
    else:
        message = f"{qualified} is not a historic column; read it without year= in a second call"
    raise OtherUniverseColumn(message, qualified, other)


def _identity(cat: _Catalog, column: str) -> ColumnRef:
    sources = cat.region_sources(column)
    if not sources:
        if SPINE_PROVIDER not in cat.snap:
            raise _firstparty.not_installed(SPINE_PROVIDER)
        spine = cat.snap[SPINE_PROVIDER]
        if spine.reason is not None:
            raise ProviderDisabled(SPINE_PROVIDER, spine.reason)
        raise UnknownColumn(f"no installed provider has the identity column {column!r}")
    first = cat.region[sources[0][0]][column]
    levels: list[str] = []
    for provider, _ in sources:
        levels.extend(lv for lv in cat.region[provider][column].levels if lv not in levels)
    return ColumnRef(
        sources[0][0], _REGION_TABLE, column, first.dtype, _REGION_UNIVERSE, tuple(levels)
    )


# ------------------------------------------------------------------ short names


def _strict() -> bool:
    return os.environ.get(ENV_STRICT_NAMES, "").strip().lower() in _TRUTHY


def _exports(cat: _Catalog, short: str, universe: str) -> tuple[list[str], list[str]]:
    """Enabled providers exporting ``short`` in ``universe``, and in another universe only."""
    here: list[str] = []
    elsewhere: list[str] = []
    for provider, columns in cat.data.items():
        infos: list[_Info] = list(columns.get(short, ()))
        if any(i.universe == universe for i in infos):
            here.append(provider)
        elif infos:
            elsewhere.append(provider)
    return sorted(here), sorted(elsewhere)


def is_short_name(cat: _Catalog, name: str, bind: Mapping[str, str] | None = None) -> bool:
    """Whether ``name`` is bound, or exported by an enabled provider in some universe."""
    with _bind_lock:
        if name in _process_binds:
            return True
    return name in (bind or {}) or any(name in columns for columns in cat.data.values())


def _bound(
    cat: _Catalog, short: str, call_binds: Mapping[str, str], universe: str
) -> ColumnRef | None:
    """The column ``short`` is bound to, by the call or else by the process, if any."""
    target = call_binds.get(short)
    if target is None:
        with _bind_lock:
            target = _process_binds.get(short)
    if target is None:
        return None
    provider, _, column = target.partition(".")
    return _qualified(cat, provider, column, universe, short=short)


def _short(cat: _Catalog, short: str, call_binds: Mapping[str, str], universe: str) -> ColumnRef:
    bound = _bound(cat, short, call_binds, universe)
    if bound is not None:
        return bound
    here, elsewhere = _exports(cat, short, universe)
    if _strict() and here:
        names = [f"{p}.{short}" for p in here]
        raise StrictNameError(
            f"short column name {short!r} is not allowed with {ENV_STRICT_NAMES}=1; "
            f"use {_either(names)}",
            names,
        )
    if len(here) == 1:
        return _qualified(cat, here[0], short, universe)
    if here:
        names = [f"{p}.{short}" for p in here]
        raise AmbiguousColumn(
            f"column {short!r} is exported by several providers: {', '.join(names)}; "
            "use a qualified name or mundi.bind",
            names,
        )
    if elsewhere:
        other = _HISTORIC_UNIVERSE if universe == _REGION_UNIVERSE else _REGION_UNIVERSE
        names = [f"{p}.{short}" for p in elsewhere]
        hint = (
            "pass year= to read it"
            if universe == _REGION_UNIVERSE
            else "read it without year= in a second call"
        )
        raise OtherUniverseColumn(
            f"column {short!r} exists only in the {other} universe ({', '.join(names)}); {hint}",
            short,
            other,
        )
    raise UnknownColumn(f"no enabled provider exports a column {short!r}")


def _either(names: Sequence[str]) -> str:
    quoted = [repr(n) for n in names]
    return quoted[0] if len(quoted) == 1 else "one of " + ", ".join(quoted)


# --------------------------------------------------------------------- geometry


def resolve_geometry(
    column: str | None = None, *, bind: Mapping[str, str] | None = None
) -> ColumnRef:
    """The region-universe ``wkb`` column that a geometry call reads.

    It is ``column`` (a column reference, as in ``resolve``); else the binding of
    ``geometry``, of the call and then of the process; else the only ``wkb`` column of the
    enabled providers.

    Raises:
        ValueError: the column given or bound is not a region-universe ``wkb`` column.
        AmbiguousColumn: there are several ``wkb`` columns to choose from.
        StrictNameError: the choice is automatic and ``MUNDI_STRICT_NAMES=1``.
        ProviderNotInstalled: there is no ``wkb`` column.
    """
    ref: ColumnRef | None
    if column is not None:
        ref = resolve([column], bind=bind)[0]
    else:
        cat = _select._catalog()  # pyright: ignore[reportPrivateUsage]
        ref = _bound(cat, GEOMETRY, _check_bind(bind or {}), _REGION_UNIVERSE)
        if ref is None:
            return _only_geometry(cat)
    if ref.dtype != _WKB:
        shown = f"{ref.provider}.{ref.column}"
        raise ValueError(f"{shown} is not a geometry column: its dtype is {ref.dtype}, not wkb")
    return ref


def _only_geometry(cat: _Catalog) -> ColumnRef:
    """The only region-universe ``wkb`` column of the enabled providers."""
    found = sorted(
        (provider, column)
        for provider, columns in cat.data.items()
        for column, infos in columns.items()
        if any(i.universe == _REGION_UNIVERSE and i.dtype == _WKB for i in infos)
    )
    names = [f"{provider}.{column}" for provider, column in found]
    if not found:
        _check_provider(cat, _GEOMETRY_PROVIDER)
        raise UnknownColumn("no enabled provider exports a geometry column")
    if _strict():
        raise StrictNameError(
            f"the geometry column is not chosen automatically with {ENV_STRICT_NAMES}=1; "
            f"pass or bind {_either(names)}",
            names,
        )
    if len(found) > 1:
        raise AmbiguousColumn(
            f"several geometry columns are installed: {', '.join(names)}; "
            "pass one or use mundi.bind(geometry=...)",
            names,
        )
    return _qualified(cat, *found[0], _REGION_UNIVERSE)
