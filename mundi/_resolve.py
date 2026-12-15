"""``code()``: one query to one canonical region id (ADR 0010, spec REQ-36..REQ-47, REQ-57..REQ-60).

A query without ``/`` is resolved by REQ-36 in this order:

0. a text before the first ``:`` that is a system tag is a typed head (``CONTINENT:`` and
   ``M49:`` only, REQ-58);
1. a region id, exact (retired ids included);
2. an alias of kind ``former_code``, ``iso3166_2_dual``, ``legacy_0x`` or ``alternate_code``;
3. any other string of the ``system_id`` form: a reserved tag is a ``LegacyIdError``, a system
   of a first-party provider that is not installed a ``ProviderNotInstalled``;
4. an ISO 3166-1 alpha-3 code;
5. a numeric code (1 to 3 digits, or an ``int``): a country first, then an M49 area;
6. a name (REQ-37, REQ-40, REQ-57).

A query with ``/`` is a path (REQ-38, REQ-39): a head resolved as above and restricted to the
world, continents, M49 areas and countries, then segments. An untyped segment names an ISO
3166-2 subdivision among the descendants of the previous segment; a typed segment
``SYSTEM:name`` names a region of the system ``<scope>-SYSTEM`` below the previous segment.

Names and untyped segments read the spine only, so installing a data package never changes
an untyped answer. Names are matched through an in-memory index of the names of every enabled
provider, built on the first name lookup of a snapshot and rebuilt when
``mundi._select.generation()`` changes. ``code()`` never calls ``search()`` and never matches a
substring or a prefix.
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from mundi import _firstparty, _providers, _select
from mundi._providers import SPINE_PROVIDER
from mundi._text import name_key, tidy
from mundi.errors import (
    AmbiguousRegion,
    LegacyIdError,
    ProviderDisabled,
    ProviderNotInstalled,
    UnknownRegion,
    UntypedSegmentError,
)

__all__ = ["code"]

_CODE_ALIAS_KINDS = ("former_code", "iso3166_2_dual", "legacy_0x", "alternate_code")
_NAME_ALIAS_KINDS = ("common_name", "former_name")
_TYPED_HEADS = {"CONTINENT": "continent", "M49": "m49_area"}
_HEAD_TYPES = frozenset({"world", "continent", "m49_area", "country"})
_BARE_NAME_TYPES = ("country", "continent", "world")
_ISO_RELATIONS = ("default", "subdivision_overlay", "sovereignty")
_SYSTEM = re.compile(r"[A-Z][A-Z0-9]{1,7}")
_SYSTEM_ID = re.compile(r"([A-Z]{2})-([A-Z][A-Z0-9]{1,7}):[A-Z0-9]+(?:~[0-9]{4})?")
_ISO_3166_2 = re.compile(r"[A-Z]{2}-([A-Z0-9]{1,3})")
_NUMERIC = re.compile(r"[0-9]{1,3}")


# ------------------------------------------------------------------------- index


@dataclass(frozen=True, slots=True)
class Entry:
    """One row of a ``region`` table, with the columns the resolver and ``search`` read."""

    id: str
    provider: str
    name: str
    type: str | None
    admin_level: int | None
    country_id: str | None
    valid_from: str | None
    valid_to: str | None

    def current(self, day: str) -> bool:
        """True when the region is valid at ``day`` (ISO date; half-open, REQ-18)."""
        return (self.valid_from is None or self.valid_from <= day) and (
            self.valid_to is None or day < self.valid_to
        )


@dataclass
class Index:
    """The in-memory name index of one snapshot (never stored, never shared across snapshots)."""

    generation: int
    entries: dict[str, Entry] = field(default_factory=dict[str, Entry])
    exact: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    keyed: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    aliased: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    search_keys: list[tuple[str, str, bool]] = field(default_factory=list[tuple[str, str, bool]])
    long_codes: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    numeric_codes: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    iso_by_suffix: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    iso_ids: set[str] = field(default_factory=set[str])
    namespaces: dict[str, str] = field(default_factory=dict[str, str])
    relations: dict[str, str] = field(default_factory=dict[str, str])
    reserved: frozenset[str] = frozenset()


def fold(text: str) -> str:
    """``casefold(NFC(tidy(text)))``: the key of the exact name match (REQ-40 step 1)."""
    return unicodedata.normalize("NFC", tidy(text)).casefold()


_index_lock = threading.Lock()
_index_cache: Index | None = None


def index() -> Index:
    """The name index of the current snapshot; rebuilt when the snapshot changes."""
    global _index_cache
    generation = _select.generation()
    idx = _index_cache
    if idx is not None and idx.generation == generation:
        return idx
    with _index_lock:
        idx = _index_cache
        if idx is None or idx.generation != generation:
            idx = _index_cache = _build_index(generation)
        return idx


def _enabled() -> list[str]:
    """Ids of the enabled providers, the spine first."""
    names = [p.provider for p in _providers.providers() if p.disabled_reason is None]
    return sorted(names, key=lambda n: (n != SPINE_PROVIDER, n))


def _add(table: dict[str, list[str]], key: str, value: str) -> None:
    bucket = table.setdefault(key, [])
    if value not in bucket:
        bucket.append(value)


def _build_index(generation: int) -> Index:
    idx = Index(generation)
    for provider in _enabled():
        _read_regions(idx, provider)
        _read_aliases(idx, provider)
        for scope, system in _providers.query(
            provider, "SELECT scope, system FROM _mundi_namespaces"
        ):
            idx.namespaces.setdefault(f"{scope}-{system}", provider)
        for relation, kind in _providers.query(
            provider, "SELECT relation, kind FROM _mundi_relations"
        ):
            idx.relations.setdefault(relation, kind)
    try:
        rows = _providers.query(SPINE_PROVIDER, "SELECT tag FROM _mundi_reserved_tags")
    except (ProviderNotInstalled, ProviderDisabled):
        rows = []
    idx.reserved = frozenset(r[0] for r in rows)
    return idx


def _read_regions(idx: Index, provider: str) -> None:
    present = {r[1] for r in _providers.query(provider, 'PRAGMA table_info("region")')}
    if not {"id", "name"} <= present:
        return
    optional = ("type", "admin_level", "country_id", "valid_from", "valid_to")
    selected = [c for c in optional if c in present]
    extra = [c for c in ("long_code", "numeric_code") if c in present]
    columns = ", ".join(f'"{c}"' for c in ("id", "name", *selected, *extra))
    for row in _providers.query(provider, f'SELECT {columns} FROM "region"'):
        values = dict(zip(("id", "name", *selected, *extra), row, strict=True))
        rid, name = values["id"], values["name"]
        if name is None or rid in idx.entries:
            continue
        level = values.get("admin_level")
        entry = Entry(
            rid,
            provider,
            name,
            values.get("type"),
            None if level is None else int(level),
            values.get("country_id"),
            values.get("valid_from"),
            values.get("valid_to"),
        )
        idx.entries[rid] = entry
        _add(idx.exact, fold(name), rid)
        key = name_key(name)
        _add(idx.keyed, key, rid)
        idx.search_keys.append((rid, key, False))
        if values.get("long_code"):
            _add(idx.long_codes, values["long_code"], rid)
        if values.get("numeric_code"):
            _add(idx.numeric_codes, values["numeric_code"], rid)
        match = _ISO_3166_2.fullmatch(rid)
        if provider == SPINE_PROVIDER and match:
            idx.iso_ids.add(rid)
            _add(idx.iso_by_suffix, match.group(1), rid)


def _read_aliases(idx: Index, provider: str) -> None:
    kinds = ",".join(f"'{k}'" for k in (*_NAME_ALIAS_KINDS, "iso3166_2_dual"))
    rows = _providers.query(
        provider, f"SELECT alias, kind, id FROM _mundi_aliases WHERE kind IN ({kinds})"
    )
    for alias, kind, rid in rows:
        if kind == "iso3166_2_dual":
            match = _ISO_3166_2.fullmatch(alias)
            if provider == SPINE_PROVIDER and match:
                idx.iso_ids.add(rid)
                _add(idx.iso_by_suffix, match.group(1), rid)
        else:
            _add(idx.aliased, fold(alias), rid)
            idx.search_keys.append((rid, name_key(alias), True))


# ------------------------------------------------------------------------ helpers


def _listing(ids: Iterable[str]) -> str:
    items = sorted(ids)
    shown = ", ".join(items[:8])
    return shown + (f" (+{len(items) - 8} more)" if len(items) > 8 else "")


def _today() -> str:
    return _select.today().isoformat()


def _system_of(region_id: str) -> str:
    """The system tag of ``BR-MUN:5300108``: ``MUN``."""
    return region_id.partition(":")[0].partition("-")[2]


def _one(ids: Sequence[str], query: str, what: str = "") -> str:
    """The single id of ``ids``; ``UnknownRegion`` when empty, ``AmbiguousRegion`` when several."""
    unique = sorted(set(ids))
    if not unique:
        raise UnknownRegion(f"no region matches {query!r}{what}")
    if len(unique) > 1:
        raise AmbiguousRegion(f"{query!r} is ambiguous{what}: {_listing(unique)}", unique)
    return unique[0]


def _missing_provider(owner: str) -> ProviderNotInstalled:
    for info in _providers.providers():
        if info.provider == owner and info.disabled_reason is not None:
            distribution = _firstparty.distribution_of(owner)
            return ProviderNotInstalled(
                f"provider {owner!r} is disabled ({info.disabled_reason}); "
                f"it is provided by {distribution}",
                distribution,
            )
    return _firstparty.not_installed(owner)


def _ancestors_reach(candidates: Iterable[str], parent: str, relations: Sequence[str]) -> list[str]:
    """The ``candidates`` that are descendants of ``parent`` through ``relations``, any depth.

    The walk goes upward from the candidates (a few) instead of downward from ``parent``
    (maybe thousands), over the ``region_m2m`` table of every enabled provider.
    """
    visited: dict[str, set[str]] = {}
    frontier = {c: {c} for c in candidates}
    result: set[str] = set()
    names = json.dumps(list(relations))
    providers = _enabled()
    while frontier:
        payload = json.dumps(sorted(frontier), separators=(",", ":"))
        step: dict[str, set[str]] = {}
        for provider in providers:
            rows = _providers.query(
                provider,
                'SELECT "child", "parent" FROM "region_m2m" WHERE "relation" IN '
                '(SELECT value FROM json_each(?)) AND "child" IN (SELECT value FROM json_each(?))',
                (names, payload),
            )
            for child, up in rows:
                step.setdefault(up, set()).update(frontier[child])
        frontier = {}
        for node, origins in step.items():
            if node == parent:
                result |= origins
                continue
            fresh = origins - visited.get(node, set())
            if fresh:
                visited.setdefault(node, set()).update(fresh)
                frontier[node] = fresh
    return sorted(result)


def _match_names(idx: Index, text: str, accept: Callable[[list[str]], list[str]]) -> list[str]:
    """REQ-40: the candidates of the first step that yields any (after ``accept``)."""
    steps = (
        idx.exact.get(fold(text), []),
        idx.aliased.get(fold(text), []),
        idx.keyed.get(name_key(text), []),
    )
    for ids in steps:
        found = accept(sorted(set(ids)))
        if found:
            return found
    return []


# ------------------------------------------------------------------- single query


def code(query: str | int) -> str:
    """Resolve ``query`` to a canonical region id.

    ``query`` is an id, an ISO 3166-1 alpha-2, alpha-3 or numeric code, an M49 code (numeric
    codes as strings of 1 to 3 digits or as ``int``), an alias, a single name of the world, a
    continent or a country, or a path ``head/segment/...`` (``"France/Ain"``,
    ``"Brazil/PI/MUN:Bom Jesus"``). Codes and system tags are case-insensitive; names keep
    their case-folded, accent-sensitive match, then declared aliases, then an accent-blind
    key. A subdivision always needs its country in front.

    Raises ``UnknownRegion``, ``AmbiguousRegion`` (``candidates``), ``UntypedSegmentError``
    (``systems``), ``ProviderNotInstalled`` (``distribution``) or ``LegacyIdError``, all
    ``LookupError`` subclasses. It never calls ``search()``. Untyped answers depend only on
    the spine, never on installed data packages.
    """
    if isinstance(query, bool) or not isinstance(query, str | int):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError(f"code() takes a str or an int, not {type(query).__name__}")
    if isinstance(query, int):
        if not 0 <= query <= 999:
            raise UnknownRegion(f"no numeric code {query}: codes have at most 3 digits")
        query = f"{query:03d}"
    query = query.strip()
    if not query:
        raise UnknownRegion("empty query")
    if "/" in query:
        return _path(query)
    return _single(query, head=False)


def _single(text: str, *, head: bool) -> str:
    """One head or one query without ``/`` (REQ-36). ``head`` restricts the type (REQ-38)."""
    tag, colon, rest = text.partition(":")
    tag = tag.strip()
    if colon and (upper := tag.upper()) in _TYPED_HEADS:
        return _typed_head(upper, rest, text)
    if colon and _SYSTEM.fullmatch(tag.upper()):
        raise UnknownRegion(
            f"{text!r}: system {tag.upper()} is not allowed in a head; "
            f"a path needs a country first, such as Brazil/{tag.upper()}:..."
        )
    found = _code_steps(text.upper() if not _NUMERIC.fullmatch(text) else text.zfill(3))
    if found is None:
        found = _bare_name(text)
    if head:
        entry = index().entries.get(found)
        if entry is None or entry.type not in _HEAD_TYPES:
            raise UnknownRegion(
                f"{text!r} is {found!r}, which cannot start a path: "
                "a path starts with the world, a continent, an M49 area or a country"
            )
    return found


def _code_steps(up: str) -> str | None:
    """REQ-36 steps 1 to 5 on the upper-cased query; ``None`` when none matches."""
    if up in _select.known_ids([up]):
        return up
    targets: set[str] = set()
    kinds = json.dumps(_CODE_ALIAS_KINDS)
    for provider in _enabled():
        rows = _providers.query(
            provider,
            'SELECT "id" FROM "_mundi_aliases" WHERE "alias" = ? AND "kind" IN '
            "(SELECT value FROM json_each(?))",
            (up, kinds),
        )
        targets.update(r[0] for r in rows)
    if len(targets) == 1:
        return next(iter(targets))
    if targets:
        raise AmbiguousRegion(
            f"{up!r} is a former code with several successors: {_listing(targets)}",
            sorted(targets),
        )
    if (match := _SYSTEM_ID.fullmatch(up)) is not None:
        _system_id_error(up, match.group(1), match.group(2))
    idx = index()
    spine = lambda ids: [i for i in ids if idx.entries[i].provider == SPINE_PROVIDER]
    long_ids = spine(idx.long_codes.get(up, []))
    if long_ids:
        return _one(long_ids, up)
    if _NUMERIC.fullmatch(up):
        numeric = spine(idx.numeric_codes.get(up, []))
        for kind in ("country", "m49_area"):
            ids = [i for i in numeric if idx.entries[i].type == kind]
            if ids:
                return _one(ids, up)
    return None


def _system_id_error(up: str, scope: str, system: str) -> None:
    """REQ-36 step 3: raise for a ``system_id`` that step 1 did not find."""
    idx = index()
    if system in idx.reserved:
        raise LegacyIdError(
            f"{up!r} is a 0.x {system} id; the alphabetical 0.x ids ({system}) are not "
            "portable to 1.0 and have no alias"
        )
    namespace = f"{scope}-{system}"
    if namespace in idx.namespaces:
        raise UnknownRegion(f"no region {up!r}: the system {namespace} is registered")
    owner = _firstparty.owner_of_system(namespace)
    if owner is not None:
        raise _missing_provider(owner)
    raise UnknownRegion(f"no region {up!r}: the system {namespace} is not registered")


def _bare_name(text: str) -> str:
    """REQ-37, REQ-40, REQ-57: a name among the current world, continents and countries."""
    idx = index()
    day = _today()

    def accept(ids: list[str]) -> list[str]:
        return [
            i
            for i in ids
            if idx.entries[i].provider == SPINE_PROVIDER
            and idx.entries[i].type in _BARE_NAME_TYPES
            and idx.entries[i].current(day)
        ]

    found = _match_names(idx, text, accept)
    for kind in _BARE_NAME_TYPES:
        same = [i for i in found if idx.entries[i].type == kind]
        if same:
            return _one(same, text, f" among {kind} names")
    raise UnknownRegion(f"no world, continent or country named {text!r}")


def _typed_head(tag: str, name: str, text: str) -> str:
    """REQ-58: ``CONTINENT:<name>`` and ``M49:<name>``, by name."""
    idx = index()
    day = _today()
    wanted = _TYPED_HEADS[tag]

    def accept(ids: list[str]) -> list[str]:
        return [
            i
            for i in ids
            if idx.entries[i].provider == SPINE_PROVIDER
            and idx.entries[i].type == wanted
            and idx.entries[i].current(day)
        ]

    return _one(_match_names(idx, name, accept), text)


# ------------------------------------------------------------------------- paths


def _path(text: str) -> str:
    parts = [part.strip() for part in text.split("/")]
    if "" in parts:
        raise UnknownRegion(f"empty segment in the path {text!r}")
    current = _single(parts[0], head=True)
    entry = index().entries[current]
    scope = current if entry.type == "country" else "XX"
    for segment in parts[1:]:
        tag, colon, name = segment.partition(":")
        tag = tag.strip()
        if colon and _SYSTEM.fullmatch(tag.upper()):
            current = _typed_segment(current, scope, tag.upper(), name, segment)
        else:
            current = _untyped_segment(current, segment)
    return current


def _untyped_segment(parent: str, segment: str) -> str:
    """REQ-38: an ISO 3166-2 subdivision among the descendants of ``parent``."""
    idx = index()
    day = _today()

    def current_iso(ids: list[str]) -> list[str]:
        return [i for i in ids if i in idx.iso_ids and idx.entries[i].current(day)]

    def accept(ids: list[str]) -> list[str]:
        spine = [i for i in current_iso(ids) if idx.entries[i].provider == SPINE_PROVIDER]
        return _ancestors_reach(spine, parent, _ISO_RELATIONS)

    by_suffix = accept(sorted(set(idx.iso_by_suffix.get(segment.upper(), []))))
    if by_suffix:
        return _one(by_suffix, segment, f" below {parent}")
    found = _match_names(idx, segment, accept)
    if found:
        return _one(found, segment, f" below {parent}")
    systems = _hint_systems(idx, parent, segment, day)
    if systems:
        listed = ", ".join(systems)
        raise UntypedSegmentError(
            f"{segment!r} below {parent} is not an ISO 3166-2 subdivision; it exists in the "
            f"code systems {listed}: write {systems[0]}:{segment}",
            systems,
        )
    raise UnknownRegion(
        f"no subdivision named {segment!r} below {parent}; regions below ISO 3166-2 "
        f"subdivisions need a typed segment, written SYSTEM:name{_providing_packages(idx, parent)}"
    )


def _providing_packages(idx: Index, parent: str) -> str:
    """``" (systems of BR: MUN, ... from mundi-data-ibge; ...)"`` or ``""``.

    Built from the first-party table for the country of ``parent``; empty when it has no
    system there.
    """
    entry = idx.entries[parent]
    scope = parent if entry.type == "country" else entry.country_id
    if scope is None:
        return ""
    by_distribution: dict[str, list[str]] = {}
    for row in _firstparty.FIRST_PARTY.values():
        for namespace in row.systems:
            if namespace.startswith(f"{scope}-"):
                by_distribution.setdefault(row.distribution, []).append(namespace[len(scope) + 1 :])
    if not by_distribution:
        return ""
    listed = "; ".join(
        f"{', '.join(systems)} from {distribution}"
        for distribution, systems in sorted(by_distribution.items())
    )
    return f" (systems of {scope}: {listed})"


def _hint_systems(idx: Index, parent: str, segment: str, day: str) -> list[str]:
    """Systems of installed providers with a current region named ``segment`` below ``parent``."""
    ids = [
        i
        for i in idx.keyed.get(name_key(segment), [])
        if idx.entries[i].provider != SPINE_PROVIDER and idx.entries[i].current(day)
    ]
    relations = [r for r, kind in idx.relations.items() if kind == "partition" and r != "m49"]
    below = _ancestors_reach(ids, parent, relations)
    return sorted({_system_of(i) for i in below if ":" in i})


def _typed_segment(parent: str, scope: str, tag: str, name: str, segment: str) -> str:
    """REQ-39: ``SYSTEM:name`` among the descendants of ``parent`` in ``<scope>-SYSTEM``."""
    idx = index()
    if tag in idx.reserved:
        raise LegacyIdError(
            f"{segment!r}: the system tag {tag} is reserved (0.x {tag} ids are not portable)"
        )
    namespace = f"{scope}-{tag}"
    owner = idx.namespaces.get(namespace)
    if owner is None:
        first_party = _firstparty.owner_of_system(namespace)
        if first_party is not None:
            raise _missing_provider(first_party)
        raise UnknownRegion(f"{segment!r}: the system {tag} is not registered as {namespace}")
    prefix = f"{namespace}:"
    day = _today()
    relations = _partitions_of(idx, prefix)

    def accept(ids: list[str]) -> list[str]:
        members = [i for i in ids if i.startswith(prefix) and idx.entries[i].current(day)]
        return _ancestors_reach(members, parent, relations)

    return _one(_match_names(idx, name, accept), segment, f" in {namespace} below {parent}")


def _partitions_of(idx: Index, prefix: str) -> list[str]:
    """``default`` and the partitions in which regions of ``prefix`` appear as children."""
    relations = {"default"}
    for provider in _enabled():
        rows = _providers.query(
            provider,
            'SELECT DISTINCT "relation" FROM "region_m2m" WHERE substr("child", 1, ?) = ?',
            (len(prefix), prefix),
        )
        relations.update(r[0] for r in rows if idx.relations.get(r[0], "partition") == "partition")
    return sorted(relations)
