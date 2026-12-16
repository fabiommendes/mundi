"""``Region`` and ``RegionSet``: the object API over ``select`` (ADR 0010, ADR 0011).

A ``Region`` is immutable and interned per (snapshot, id). ``region[col]`` is one indexed
lookup; an unknown attribute raises ``AttributeError`` (so ``hasattr(r, "shape")`` is
false) and a missing value is ``None``. A ``RegionSet`` is an immutable set of ids with
set semantics; whole-set reads go through ``select`` once per call.

``regions()`` takes ids or filters (the DSL of ``mundi._dsl``); names and paths are ``code()`` (a later wave).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Self, overload
from weakref import WeakValueDictionary

import numpy as np
import pandas as pd

from mundi import _dsl, _geo, _select
from mundi.errors import OverlayAggregationError, UnknownRegion

if TYPE_CHECKING:
    import geopandas

__all__ = ["Region", "RegionSet", "countries", "region", "regions"]

_LISTING_LIMIT = 5
_COUNTRIES_REFUSED = frozenset({"admin_level", "country", "cover"})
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

    def get(self, col: str, *, year: _select.YearArg | None = None) -> Any:
        """The value of ``col``, as ``region[col]``, or its value in ``year`` (historic column).

        Without ``year`` it is ``region[col]``. With a scalar ``year`` it is the value of
        that year, ``None`` when missing. With an iterable of years it is a ``Series``
        indexed by ``year`` (``int64``) and named ``col``, with the schema dtype of the
        column. See ``mundi.select`` for the accepted years and the columns allowed.
        """
        if year is None:
            return self[col]
        return _select.lookup(col, self._id, year=year)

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

    def to_dataframe(
        self,
        cols: Sequence[str] = (),
        *,
        bind: Mapping[str, str] | None = None,
        year: _select.YearArg | None = None,
    ) -> pd.DataFrame:
        """``cols`` for every region, indexed by id, one ``select`` call.

        ``bind`` maps short names to qualified ones for this call (``mundi.bind`` is the
        process-wide form). ``year`` reads historic columns, as in ``mundi.select``: the
        index is then ``id`` for a scalar year and ``(id, year)`` for an iterable.
        """
        return _select.select(cols, self._ids, bind=bind, year=year)

    def to_geodataframe(
        self,
        cols: Sequence[str] = (),
        *,
        geometry: str | None = None,
        bind: Mapping[str, str] | None = None,
    ) -> geopandas.GeoDataFrame:
        """``to_dataframe(cols)`` plus the shapes, in the active geometry column ``geometry``.

        The shapes are in EPSG:4326, and a region without one has a missing geometry. They
        come from the column ``geometry``, such as ``"naturalearth.shape"``; without it,
        from the binding of ``geometry`` (``bind``, then ``mundi.bind``); else from the only
        geometry column of the enabled providers. Needs ``mundi[geo]``.

        Raises:
            ImportError: geopandas or shapely is not installed.
            AmbiguousColumn: several geometry columns are installed and none was chosen.
            StrictNameError: none was chosen and ``MUNDI_STRICT_NAMES=1``.
            ProviderNotInstalled: no enabled provider has a geometry column.
            ValueError: the chosen column does not hold geometries.
        """
        return _geo.to_geodataframe(cols, self._ids, geometry=geometry, bind=bind)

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

    def max(self, col: str, *, bind: Mapping[str, str] | None = None) -> Region | None:
        """The region with the largest ``col``; ties go to the lowest id; ``None`` if all NA."""
        return self._extreme(col, largest=True, bind=bind)

    def min(self, col: str, *, bind: Mapping[str, str] | None = None) -> Region | None:
        """The region with the smallest ``col``; ties go to the lowest id; ``None`` if all NA."""
        return self._extreme(col, largest=False, bind=bind)

    def _extreme(self, col: str, *, largest: bool, bind: Mapping[str, str] | None) -> Region | None:
        _, (vals,) = _select.values([col], self._ids, bind=bind)
        best: Any = None
        best_id: str | None = None
        for id, value in zip(self._ids, vals, strict=True):
            if value is None:
                continue
            if best_id is None or (value > best if largest else value < best):
                best, best_id = value, id
        return None if best_id is None else _get(best_id, False)

    @overload
    def aggregate(
        self,
        col: str,
        weights: str | None = None,
        *,
        bind: Mapping[str, str] | None = None,
        year: _select.Year | None = None,
        skipna: bool = False,
    ) -> float | int | None: ...

    @overload
    def aggregate(
        self,
        col: str,
        weights: str | None = None,
        *,
        bind: Mapping[str, str] | None = None,
        year: Iterable[_select.Year],
        skipna: bool = False,
    ) -> pd.Series: ...

    def aggregate(
        self,
        col: str,
        weights: str | None = None,
        *,
        bind: Mapping[str, str] | None = None,
        year: _select.YearArg | None = None,
        skipna: bool = False,
    ) -> float | int | pd.Series | None:
        """Sum ``col`` over the set, or its mean weighted by the column ``weights``.

        Without ``weights`` the result is the sum: an ``int`` for an ``Int64`` column, a
        ``float`` otherwise. With ``weights`` it is ``sum(col * w) / sum(w)``. The result
        is missing (``None``) when any member lacks a value (for ``weights``, also a
        weight), because a partial sum is a coverage artefact, not a total; ``skipna=True``
        aggregates the members that have the values. It is also missing when there is
        nothing to aggregate: an empty set, every value missing or a zero weight sum. A
        world total comes from the provider's own ``XX`` row.

        With ``year`` the columns are historic (see ``mundi.select``) and every year is
        aggregated on its own. A scalar year gives a scalar. An iterable of years gives a
        ``Series`` indexed by ``year`` (``int64``) and named ``col``, where a missing result
        is ``pd.NA``. Its dtype is ``Int64`` for the sum of an ``Int64`` column and
        ``Float64`` otherwise.

        Raises:
            OverlayAggregationError: a sum would count a territory twice: the set came
                from an overlay relation, or a member lies inside another member through
                a partition relation, at any depth (``regions(country="BR")`` holds ``BR``
                and its states). A weighted mean is allowed.
            TypeError: a column is not numeric.
            OverflowError: a yearly sum does not fit in the ``Int64`` of the ``Series``.
        """
        if weights is None:
            self._check_additive(col)
        names = [col] if weights is None else [col, weights]
        wanted: int | list[int] | None = None
        width = 1
        if year is not None:  # read once: `year` may be a one-shot iterator
            years, scalar = _select.as_years(year)
            wanted = years[0] if scalar else years
            width = len(years)
        frame = _select.select(names, self._ids, bind=bind, year=wanted)
        for name, dtype in zip(names, frame.dtypes, strict=True):
            if not isinstance(dtype, (pd.Int64Dtype, pd.Float64Dtype, pd.BooleanDtype)):
                raise TypeError(f"cannot aggregate {dtype} column {name!r}")
        values = [_numbers(frame.iloc[:, k], len(self._ids), width) for k in range(len(names))]
        if weights is None:
            data, mask = _total(*values[0], skipna=skipna)
            integer = isinstance(frame.dtypes.iloc[0], pd.Int64Dtype)
        else:
            data, mask = _weighted_mean(values[0], values[1], skipna=skipna)
            integer = False
        if not isinstance(wanted, list):
            if mask[0]:
                return None
            return int(data[0]) if integer else float(data[0])
        index = pd.Index(np.array(wanted, dtype="int64"), name="year")
        if not integer:
            return pd.Series(
                pd.arrays.FloatingArray(data.astype("float64"), mask), index=index, name=col
            )
        try:
            exact = np.array(data.tolist(), dtype="int64")
        except OverflowError as exc:
            raise OverflowError(f"a yearly sum of {col!r} does not fit in Int64") from exc
        return pd.Series(pd.arrays.IntegerArray(exact, mask), index=index, name=col)

    def _check_additive(self, col: str) -> None:
        """Raise ``OverlayAggregationError`` when summing the members would count a territory twice."""
        if self._overlay:
            raise OverlayAggregationError(
                f"cannot sum {col!r} over the overlay relation {self._relation!r}: its "
                "members overlap (use weights= for a weighted mean)"
            )
        nested = _select.find_nested(self._ids)
        if nested is not None:
            raise OverlayAggregationError(
                f"cannot sum {col!r}: {nested.descendant!r} lies inside {nested.ancestor!r} "
                f"({nested.relation!r} relation) and both are in the set, so it would be "
                "counted twice; keep one level, for example with admin_level= (or use "
                "weights= for a weighted mean)"
            )


def _numbers(column: pd.Series, members: int, width: int) -> tuple[np.ndarray, np.ndarray]:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
    """``(values, missing)`` of a column as ``members x width`` arrays; missing values are 0.

    ``Int64`` values stay Python ints, because an ``int64`` sum wraps around silently.
    A ``RegionSet`` has unique ids, so the frame of ``select`` is the grid in id-major order.
    """
    missing = column.isna().to_numpy()
    kind = "object" if isinstance(column.dtype, pd.Int64Dtype) else "float64"
    data = column.to_numpy(dtype=kind, na_value=0)
    return data.reshape(members, width), missing.reshape(members, width)


def _total(
    data: np.ndarray,
    missing: np.ndarray,
    *,
    skipna: bool,  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
) -> tuple[np.ndarray, np.ndarray]:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
    """The sum over the members (axis 0) and where it is missing."""
    present = ~missing
    usable = present.any(axis=0) & (present.all(axis=0) | skipna)
    return data.sum(axis=0), ~usable


def _weighted_mean(
    values: tuple[np.ndarray, np.ndarray],  # pyright: ignore[reportMissingTypeArgument]
    weights: tuple[np.ndarray, np.ndarray],  # pyright: ignore[reportMissingTypeArgument]
    *,
    skipna: bool,
) -> tuple[np.ndarray, np.ndarray]:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
    """The weighted mean over the members (axis 0) and where it is missing."""
    (v, v_missing), (w, w_missing) = values, weights
    v, w = v.astype("float64"), w.astype("float64")
    both = ~(v_missing | w_missing)
    total = np.where(both, w, 0).sum(axis=0)
    usable = both.any(axis=0) & (both.all(axis=0) | skipna) & (total != 0)
    numerator = np.where(both, v * w, 0).sum(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        mean = numerator / total
    return mean, ~usable


def _listing(ids: Sequence[str]) -> str:
    shown = ", ".join(repr(i) for i in ids[:_LISTING_LIMIT])
    extra = len(ids) - _LISTING_LIMIT
    return f"{shown} (+{extra} more)" if extra > 0 else shown


def region(id: str) -> Region:
    """The region with this id. Raises ``UnknownRegion``; names and paths are ``code()``."""
    return Region(id)


def regions(
    ids: Iterable[str] | None = None,
    *,
    valid_at: dt.date | str | None = None,
    admin_level: int | None = None,
    country: str | None = None,
    cover: bool = False,
    parent_id: str | None = None,
    continent: str | None = None,
    m49: str | None = None,
    bind: Mapping[str, str] | None = None,
    **filters: Any,
) -> RegionSet:
    """A ``RegionSet`` of explicit ``ids``, or of the regions that satisfy the filters.

    Without ``ids`` the candidates are the regions valid at ``valid_at`` (today by
    default), with half-open validity ``valid_from <= valid_at < valid_to`` (REQ-18).
    Explicit ids reach retired regions (REQ-19) and raise ``UnknownRegion`` for ids no
    provider defines; passing ``valid_at`` with ``ids`` raises ``ValueError``. Every
    constraint below narrows the candidates (AND):

    * ``admin_level=k`` and ``country=C``: identity columns ``admin_level`` and
      ``country_id``. With ``cover=True`` (both needed) the result also holds the
      ``level_coverage`` leaves of ``(C, k)``, so it is a partition of ``C`` (REQ-26);
    * ``parent_id=P``: the ``default`` parent. A continent or an M49 area raises
      ``ValueError`` that points to ``continent=`` or ``m49=`` (REQ-62);
    * ``continent=X``: the members of the ``continent`` overlay under continent ``X``;
      ``m49=A``: every region below the M49 area ``A`` in the ``m49`` partition (areas
      included; add ``type="country"`` for countries only);
    * ``provider__column[__op]=value`` or ``**{"provider.column__op": value}``: a filter
      of the closed DSL, operators ``eq ne gt ge lt le in isnull``. A single name is a
      reserved identity name (``type="country"``) or a short name (see ``bind``).
      Missing values match only ``isnull=True``;
    * ``bind={...}``: short names to qualified ones for this call.

    Short names are errors when ambiguous, and qualified names whose provider is not
    installed raise ``ProviderNotInstalled`` naming the distribution to install.
    """
    constrained = bool(
        filters
        or cover
        or any(v is not None for v in (admin_level, country, parent_id, continent, m49))
    )
    if ids is None:
        found = _dsl.find(
            None,
            _select.as_date(valid_at),
            filters=filters,
            admin_level=admin_level,
            country=country,
            cover=cover,
            parent_id=parent_id,
            continent=continent,
            m49=m49,
            bind=bind,
        )
        return RegionSet._make(found, None, False)  # pyright: ignore[reportPrivateUsage]
    if valid_at is not None:
        raise ValueError(
            "valid_at applies to regions() without ids; explicit ids reach retired regions"
        )
    id_list = _select.check_ids(ids)
    missing = sorted(set(id_list) - _select.known_ids(id_list))
    if missing:
        raise UnknownRegion(f"unknown region ids: {_listing(missing)}")
    if constrained:
        id_list = _dsl.find(
            id_list,
            _select.as_date(None),
            filters=filters,
            admin_level=admin_level,
            country=country,
            cover=cover,
            parent_id=parent_id,
            continent=continent,
            m49=m49,
            bind=bind,
        )
    return RegionSet._make(id_list, None, False)  # pyright: ignore[reportPrivateUsage]


def countries(
    *,
    valid_at: dt.date | str | None = None,
    continent: str | None = None,
    m49: str | None = None,
    bind: Mapping[str, str] | None = None,
    **filters: Any,
) -> RegionSet:
    """The regions of type ``country`` valid at ``valid_at`` that satisfy the filters.

    Same filters as ``regions()``, minus the level ones (``admin_level``, ``country``,
    ``cover``). ``type`` cannot be a filter: it is fixed.

    Raises:
        TypeError: a level argument (``admin_level``, ``country`` or ``cover``) was given.
        ValueError: ``type`` was given.
    """
    refused = sorted(_COUNTRIES_REFUSED & filters.keys())
    if refused:
        raise TypeError(
            f"countries() does not take {', '.join(refused)}; use regions() for level filters"
        )
    if "type" in filters:
        raise ValueError("countries() fixes type='country'; use regions() to filter by type")
    return regions(
        valid_at=valid_at, continent=continent, m49=m49, bind=bind, type="country", **filters
    )
