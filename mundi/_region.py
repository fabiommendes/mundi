"""``Region`` and ``RegionSet``: the object API over ``select`` (ADR 0010, ADR 0011).

A ``Region`` is immutable and interned per (snapshot, id). ``region[col]`` is one indexed
lookup; an unknown attribute raises ``AttributeError`` (so ``hasattr(r, "shape")`` is
false) and a missing value is ``None``. A ``RegionSet`` is an immutable set of ids with
set semantics; whole-set reads go through ``select`` once per call.

Part (a) accepts ids only: names and paths are ``code()`` (a later wave).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Iterator, Sequence
from typing import Any, Self
from weakref import WeakValueDictionary

import pandas as pd

from mundi import _select
from mundi.errors import UnknownRegion

__all__ = ["Region", "RegionSet", "region", "regions"]

_LISTING_LIMIT = 5
_interned: WeakValueDictionary[tuple[int, str], Region] = WeakValueDictionary()


def _get(id: str, check: bool) -> Region:
    """The interned ``Region`` of ``id``; ``check`` verifies that the id exists."""
    key = (_select.generation(), id)
    found = _interned.get(key)
    if found is not None:
        return found
    if check and not _select.known_ids([id]):
        raise UnknownRegion(f"no region with id {id!r}")
    new = object.__new__(Region)
    object.__setattr__(new, "_id", id)
    object.__setattr__(new, "_cache", {})
    return _interned.setdefault(key, new)


class Region:
    """One region, identified by its id.

    ``Region(id)`` and ``mundi.region(id)`` give the same object for the same id and
    snapshot, and raise ``UnknownRegion`` for an id that no installed provider defines.
    Equality and hash depend on the id only, so they hold across ``mundi.close()``.

    Identity columns (``name``, ``type``, ``subtype``, ``country_id``, ``admin_level``,
    ``short_code``, ``long_code``, ``numeric_code``, ``valid_from``, ``valid_to``,
    ``parent_id``) are attributes; any column is ``region["provider.column"]``. Each is
    one indexed lookup, or a dictionary hit after ``RegionSet.prefetch``.
    """

    __slots__ = ("__weakref__", "_cache", "_id")

    _id: str
    _cache: dict[str, Any]

    def __new__(cls, id: str) -> Self:
        if not isinstance(id, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError(f"a region id must be str, got {type(id).__name__}: {id!r}")
        return _get(str.__str__(id), True)  # pyright: ignore[reportReturnType]

    @property
    def id(self) -> str:
        """The region id."""
        return self._id

    def __getitem__(self, col: str) -> Any:
        """The value of ``col`` for this region; ``None`` when there is none."""
        try:
            return self._cache[col]
        except KeyError:
            return _select.lookup(col, self._id)
        except TypeError:  # unhashable: let the lookup report it
            return _select.lookup(col, self._id)

    def __getattr__(self, name: str) -> Any:
        if name in _select.IDENTITY_COLUMNS:
            try:
                return self[name]
            except KeyError as exc:  # no installed region table has this column
                raise AttributeError(str(exc.args[0])) from None
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

    def __dir__(self) -> list[str]:
        return sorted({*super().__dir__(), *_select.IDENTITY_COLUMNS})

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Region):
            return self._id == other._id
        return NotImplemented

    def __hash__(self) -> int:
        return hash(("mundi.Region", self._id))

    def __repr__(self) -> str:
        return f"Region({self._id!r})"

    def __reduce__(self) -> tuple[type[Region], tuple[str]]:
        return (Region, (self._id,))

    @property
    def parent(self) -> Region | None:
        """The ``default`` parent (``region("BR").parent == region("XX")``); ``None`` for ``XX``."""
        parent_id = self["parent_id"]
        return None if parent_id is None else _get(parent_id, False)

    def children(
        self, relation: str = "default", *, valid_at: dt.date | str | None = None
    ) -> RegionSet:
        """The children in ``relation`` valid at ``valid_at`` (today by default).

        The set remembers ``relation``: summing over an overlay raises (ADR 0011).
        """
        ids = _select.children_ids(self._id, relation, _select.as_date(valid_at))
        overlay = _select.relation_kind(relation) == "overlay"
        return RegionSet._make(ids, relation, overlay)  # pyright: ignore[reportPrivateUsage]


class RegionSet:
    """An immutable set of regions. Iteration yields ``Region`` in id order.

    Equality and hash depend on the ids only. ``relation`` tells which relation the set
    was taken from, when it came from ``Region.children``.
    """

    __slots__ = ("_hash", "_ids", "_idset", "_members", "_overlay", "_relation")

    _ids: tuple[str, ...]
    _idset: frozenset[str]
    _hash: int
    _relation: str | None
    _overlay: bool
    _members: tuple[Region, ...] | None

    def __init__(self, regions: Iterable[Region | str] = ()) -> None:
        if isinstance(regions, (str, Region)):
            raise TypeError("RegionSet takes an iterable of Region or str ids")
        items = list(regions)
        named = [i for i in items if not isinstance(i, Region)]
        ids = _select.check_ids(named)
        missing = sorted(set(ids) - _select.known_ids(ids))
        if missing:
            raise UnknownRegion(f"unknown region ids: {_listing(missing)}")
        found = {i.id for i in items if isinstance(i, Region)} | set(ids)
        self._set(tuple(sorted(found)), None, False)

    def _set(self, ids: tuple[str, ...], relation: str | None, overlay: bool) -> None:
        idset = frozenset(ids)
        for name, value in (
            ("_ids", ids),
            ("_idset", idset),
            ("_hash", hash(idset)),
            ("_relation", relation),
            ("_overlay", overlay),
            ("_members", None),
        ):
            object.__setattr__(self, name, value)

    @classmethod
    def _make(cls, ids: Iterable[str], relation: str | None, overlay: bool) -> RegionSet:
        """A set from ids already known to exist."""
        new = object.__new__(cls)
        new._set(tuple(sorted(set(ids))), relation, overlay)
        return new

    @property
    def ids(self) -> tuple[str, ...]:
        """The ids, ascending."""
        return self._ids

    @property
    def relation(self) -> str | None:
        """The relation the set was taken from, or ``None``."""
        return self._relation

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"{type(self).__name__} is immutable")

    # -- set semantics

    def __len__(self) -> int:
        return len(self._ids)

    def __iter__(self) -> Iterator[Region]:
        if self._members is not None:
            return iter(self._members)
        return (_get(i, False) for i in self._ids)

    def __contains__(self, item: object) -> bool:
        if isinstance(item, Region):
            return item.id in self._idset
        return isinstance(item, str) and item in self._idset

    def __eq__(self, other: object) -> bool:
        if isinstance(other, RegionSet):
            return self._idset == other._idset
        return NotImplemented

    def __hash__(self) -> int:
        return self._hash

    def __repr__(self) -> str:
        shown = ", ".join(repr(i) for i in self._ids[:_LISTING_LIMIT])
        more = f", ... ({len(self._ids)} ids)" if len(self._ids) > _LISTING_LIMIT else ""
        return f"RegionSet([{shown}{more}])"

    def _combine(self, other: RegionSet, ids: Iterable[str]) -> RegionSet:
        relation = self._relation if self._relation == other._relation else None
        return RegionSet._make(ids, relation, self._overlay or other._overlay)

    def __or__(self, other: object) -> RegionSet:
        if not isinstance(other, RegionSet):
            return NotImplemented
        return self._combine(other, self._idset | other._idset)

    def __and__(self, other: object) -> RegionSet:
        if not isinstance(other, RegionSet):
            return NotImplemented
        return self._combine(other, self._idset & other._idset)

    def __sub__(self, other: object) -> RegionSet:
        if not isinstance(other, RegionSet):
            return NotImplemented
        return self._combine(other, self._idset - other._idset)

    def __xor__(self, other: object) -> RegionSet:
        if not isinstance(other, RegionSet):
            return NotImplemented
        return self._combine(other, self._idset ^ other._idset)

    def __le__(self, other: object) -> bool:
        if not isinstance(other, RegionSet):
            return NotImplemented
        return self._idset <= other._idset

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, RegionSet):
            return NotImplemented
        return self._idset < other._idset

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, RegionSet):
            return NotImplemented
        return self._idset >= other._idset

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, RegionSet):
            return NotImplemented
        return self._idset > other._idset

    def isdisjoint(self, other: RegionSet) -> bool:
        """True when the two sets share no region."""
        return self._idset.isdisjoint(other._idset)

    # -- reads

    def to_dataframe(self, cols: Sequence[str] = ()) -> pd.DataFrame:
        """``cols`` for every region, indexed by id, one ``select`` call."""
        return _select.select(cols, self._ids)

    def prefetch(self, cols: Sequence[str]) -> RegionSet:
        """Read ``cols`` once and cache them on the regions of this set; return the set.

        Afterwards ``region[col]`` is a dictionary hit for the regions yielded by this
        set, as long as the set is alive. The cache is valid for the snapshot in use.
        """
        names = list(cols)
        if isinstance(cols, str):
            raise TypeError("cols must be a sequence of column names, not a single str")
        refs, columns = _select.values(names, self._ids)
        members = tuple(_get(i, False) for i in self._ids)
        for name, ref, vals in zip(names, refs, columns, strict=True):
            converted = [_select.scalar(v, ref.dtype) for v in vals]
            for member, value in zip(members, converted, strict=True):
                member._cache[name] = value  # pyright: ignore[reportPrivateUsage]
        object.__setattr__(self, "_members", members)
        return self

    def max(self, col: str) -> Region | None:
        """The region with the largest ``col``; ties go to the lowest id; ``None`` if all NA."""
        return self._extreme(col, largest=True)

    def min(self, col: str) -> Region | None:
        """The region with the smallest ``col``; ties go to the lowest id; ``None`` if all NA."""
        return self._extreme(col, largest=False)

    def _extreme(self, col: str, *, largest: bool) -> Region | None:
        _, (vals,) = _select.values([col], self._ids)
        best: Any = None
        best_id: str | None = None
        for id, value in zip(self._ids, vals, strict=True):
            if value is None:
                continue
            if best_id is None or (value > best if largest else value < best):
                best, best_id = value, id
        return None if best_id is None else _get(best_id, False)

    def aggregate(self, col: str, weights: str | None = None) -> float | int | None:
        """Sum ``col`` over the set, or its mean weighted by the column ``weights``.

        Without ``weights`` the result is the sum of the non-missing values: an ``int``
        for an ``Int64`` column, a ``float`` otherwise. It raises ``ValueError`` when
        the set came from an overlay relation (ADR 0011, REQ-33): the members overlap,
        so the sum counts regions twice. With ``weights`` it is ``sum(col * w) / sum(w)``
        over the regions that have both values, allowed over an overlay. The result is
        ``None`` when there is nothing to aggregate. Both columns must be numeric.
        """
        if weights is None and self._overlay:
            raise ValueError(
                f"cannot sum {col!r} over the overlay relation {self._relation!r}: its "
                "members overlap (use weights= for a weighted mean)"
            )
        names = [col] if weights is None else [col, weights]
        refs, columns = _select.values(names, self._ids)
        for ref in refs:
            if ref.dtype not in ("Int64", "Float64", "boolean"):
                raise TypeError(f"cannot aggregate {ref.dtype} column {ref.provider}.{ref.column}")
        if weights is None:
            present = [v for v in columns[0] if v is not None]
            if not present:
                return None
            total = sum(present)
            return int(total) if refs[0].dtype == "Int64" else float(total)
        pairs = [(v, w) for v, w in zip(*columns, strict=True) if v is not None and w is not None]
        denominator = sum(w for _, w in pairs)
        if not pairs or denominator == 0:
            return None
        return float(sum(v * w for v, w in pairs) / denominator)


def _listing(ids: Sequence[str]) -> str:
    shown = ", ".join(repr(i) for i in ids[:_LISTING_LIMIT])
    extra = len(ids) - _LISTING_LIMIT
    return f"{shown} (+{extra} more)" if extra > 0 else shown


def region(id: str) -> Region:
    """The region with this id. Raises ``UnknownRegion``; names and paths are ``code()``."""
    return Region(id)


def regions(
    ids: Iterable[str] | None = None, *, valid_at: dt.date | str | None = None
) -> RegionSet:
    """A ``RegionSet`` of explicit ``ids``, or of every region valid at ``valid_at``.

    Explicit ids reach retired regions (REQ-19) and raise ``UnknownRegion`` for ids no
    provider defines; passing ``valid_at`` with ``ids`` raises ``ValueError``. Without
    ``ids`` the set holds the regions valid at ``valid_at`` (today by default), with
    half-open validity ``valid_from <= valid_at < valid_to`` (REQ-18). Filters, names
    and paths arrive in later waves.
    """
    if ids is None:
        found = _select.valid_ids(None, _select.as_date(valid_at))
        return RegionSet._make(found, None, False)  # pyright: ignore[reportPrivateUsage]
    if valid_at is not None:
        raise ValueError(
            "valid_at applies to regions() without ids; explicit ids reach retired regions"
        )
    id_list = _select.check_ids(ids)
    missing = sorted(set(id_list) - _select.known_ids(id_list))
    if missing:
        raise UnknownRegion(f"unknown region ids: {_listing(missing)}")
    return RegionSet._make(id_list, None, False)  # pyright: ignore[reportPrivateUsage]
