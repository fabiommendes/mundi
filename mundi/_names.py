"""Column-name resolution: qualified names, short names, ``bind`` and strict mode (ADR 0009).

A column reference is one of:

* ``provider.column``: always works. A provider that is not installed raises
  ``ProviderNotInstalled`` (naming the distribution for a first-party provider), never
  "unknown column";
* a reserved identity name (``name``, ``type``, ...): read from the ``region`` tables, the
  spine first;
* a short name: the binding of the call, else the binding of the process (``bind``), else
  the only enabled provider that exports it in the requested universe. Several providers
  raise ``AmbiguousColumn`` and none raise ``UnknownColumn``. The error happens at use and
  never at import.

With ``MUNDI_STRICT_NAMES=1`` a short name that is not bound raises ``StrictNameError``,
which suggests the qualified name. Reserved identity names are not provider columns and
stay allowed.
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
    "OPERATORS",
    "RESERVED_NAMES",
    "bind",
    "resolve",
]

ENV_STRICT_NAMES = "MUNDI_STRICT_NAMES"
OPERATORS = ("eq", "ne", "gt", "ge", "lt", "le", "in", "isnull")
"""The closed set of DSL operators (ADR 0010)."""
RESERVED_NAMES = frozenset({*IDENTITY_COLUMNS, "name_key", "geometry", *OPERATORS})
"""Names no provider may export (ADR 0009); ``bind`` refuses them as short names."""

_REGION_UNIVERSE = "region"
_HISTORIC_UNIVERSE = "historic"
_REGION_TABLE = "region"
_DERIVED_TABLES = frozenset({"level_coverage"})
"""Spine tables that hold derived data, not columns users select."""
_TRUTHY = frozenset({"1", "true", "yes", "on"})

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
    be bound (``ValueError``).
    """
    checked = _check_bind(short_names)
    cat = _select._catalog()  # pyright: ignore[reportPrivateUsage]
    for target in checked.values():
        provider, _, column = target.partition(".")
        entry = cat.snap.get(provider)
        if entry is not None and entry.reason is None:
            _qualified(cat, provider, column)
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
        if short in RESERVED_NAMES:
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

    ``bind`` is the per-call binding and wins over the process binding. ``universe`` is
    ``region``; ``historic`` raises ``NotImplementedError`` until its API is decided.
    """
    if universe == _HISTORIC_UNIVERSE:
        raise NotImplementedError(
            "reading the historic universe needs the year argument of the M2 API, which is "
            "not decided yet"
        )
    if universe != _REGION_UNIVERSE:
        raise ValueError(f"unknown universe {universe!r}: use 'region' or 'historic'")
    call_binds = {} if bind is None else _check_bind(bind)
    cat = _select._catalog()  # pyright: ignore[reportPrivateUsage]
    return [_resolve_one(cat, col, call_binds) for col in cols]


def _resolve_one(cat: _Catalog, col: str, call_binds: Mapping[str, str]) -> ColumnRef:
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
    elif col in RESERVED_NAMES:
        raise UnknownColumn(f"{col!r} is a reserved name and is not readable as a column")
    else:
        return _short(cat, col, call_binds)
    cat.refs[col] = ref
    return ref


def _qualified(cat: _Catalog, provider: str, column: str) -> ColumnRef:
    p = cat.snap.get(provider)
    if p is None:
        raise _firstparty.not_installed(provider)
    if p.reason is not None:
        raise ProviderDisabled(provider, p.reason)
    infos = [i for i in cat.data[provider].get(column, ()) if i.table not in _DERIVED_TABLES]
    if not infos:
        raise UnknownColumn(f"provider {provider!r} has no column {column!r}")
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


def _exports(cat: _Catalog, short: str) -> tuple[list[str], list[str]]:
    """Enabled providers exporting ``short`` in the region universe, and in another only."""
    here: list[str] = []
    elsewhere: list[str] = []
    for provider, columns in cat.data.items():
        infos: list[_Info] = [i for i in columns.get(short, ()) if i.table not in _DERIVED_TABLES]
        if any(i.universe == _REGION_UNIVERSE for i in infos):
            here.append(provider)
        elif infos:
            elsewhere.append(provider)
    return sorted(here), sorted(elsewhere)


def _short(cat: _Catalog, short: str, call_binds: Mapping[str, str]) -> ColumnRef:
    target = call_binds.get(short)
    if target is None:
        with _bind_lock:
            target = _process_binds.get(short)
    if target is not None:
        provider, _, column = target.partition(".")
        return _qualified(cat, provider, column)
    here, elsewhere = _exports(cat, short)
    if _strict() and (here or elsewhere):
        names = [f"{p}.{short}" for p in here or elsewhere]
        raise StrictNameError(
            f"short column name {short!r} is not allowed with {ENV_STRICT_NAMES}=1; "
            f"use {_either(names)}",
            names,
        )
    if len(here) == 1:
        return _qualified(cat, here[0], short)
    if here:
        names = [f"{p}.{short}" for p in here]
        raise AmbiguousColumn(
            f"column {short!r} is exported by several providers: {', '.join(names)}; "
            "use a qualified name or mundi.bind",
            names,
        )
    if elsewhere:
        return _qualified(cat, elsewhere[0], short)  # raises: historic data is not readable yet
    raise UnknownColumn(f"no enabled provider exports a column {short!r}")


def _either(names: Sequence[str]) -> str:
    quoted = [repr(n) for n in names]
    return quoted[0] if len(quoted) == 1 else "one of " + ", ".join(quoted)
