"""``mundi.verify()``: the cross-provider scan of the built files (ADR 0001, 0007, 0011).

``verify`` scans the enabled providers' ``data.sqlite`` files together and reports,
per provider, what no single package build can see. It never raises for a data
problem: every problem is a ``Finding`` with a stable rule id. A provider that the
import checks disabled shows up as a ``provider_disabled`` finding carrying the reason.

The core never imports ``mundi_build``, so these checks are implemented here over the
built SQLite files. They reuse the ``mundi_build.validate`` rule ids where the rule is
the same, and ``tests/test_verify_conformance.py`` runs one table of cases through both
implementations and asserts the same verdict, so they cannot drift apart.

Rules (ids shared with ``mundi_build.validate``):

``orphan``
    An id in ``region_m2m`` or in a data table that is a region of no scanned provider.
``alias_owner``
    An alias whose target is not a region of its own provider (REQ-46).
``namespace_overlap``
    Two providers declare the same ``<scope>-<system>`` prefix (the spine is never blamed).
``namespace_reserved_tag``
    A provider other than the spine declares a system listed in the spine's reserved tags.
``level_partition``
    REQ-26 over the union of the regions of all scanned providers: for every country and
    level 1 and 2, the current regions of the level partition the country, unless
    ``partial_levels`` exempts the pair (REQ-63).
``default_cycle``, ``partition_single_parent``
    The ``default`` edges of the union have a cycle or a child with two parents; the
    level check is skipped.
``additivity_overlap``
    Both sides of a ``territorial_overlap`` carry values in an ``Int64``/``Float64``
    column that declares no ``overlap_basis`` (REQ-54), whatever the provider that owns
    the pair or the table.

Rules only ``verify`` has:

``provider_disabled``
    The import checks disabled the provider; the message is the reason.
``unreadable``
    The file is not a readable mundi file; the provider is left out of the scan.
``ref_unresolved``
    A ``_mundi_refs`` id is a region of no scanned provider.
``alias_unique``
    A code alias (``former_code``, ``iso3166_2_dual``, ``legacy_0x``, ``alternate_code``) is
    declared by two providers.

``verify_files`` scans the given files as they are, without the import checks, which is
what the tests and the conformance table use.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from mundi import _providers

__all__ = ["Finding", "VerifyReport", "verify", "verify_files"]

SPINE_PROVIDER = "mundi"
_ISO_LEVELS = (1, 2)
_ROOT = "XX"
_MAX_ROWS = 1000
_CODE_ALIAS_KINDS = ("former_code", "iso3166_2_dual", "legacy_0x", "alternate_code")
_NOT_DATA_TABLES = frozenset(
    {"region", "region_m2m", "level_coverage", "admin_levels", "partial_levels"}
)
_VALUE_DTYPES = ("Int64", "Float64")


@dataclass(frozen=True)
class Finding:
    """One problem. ``rows`` are the offending ids or tuples (at most 1000 are kept)."""

    rule: str
    table: str
    rows: tuple[Any, ...]
    message: str


@dataclass(frozen=True, eq=False)
class VerifyReport:
    """What ``verify`` found: ``findings`` maps every scanned provider to its findings."""

    findings: Mapping[str, tuple[Finding, ...]]

    @property
    def ok(self) -> bool:
        """True when no provider has a finding."""
        return not any(self.findings.values())

    def rules(self, provider: str | None = None) -> frozenset[str]:
        """The rule ids found, for one provider or for all of them."""
        chosen = self.findings.values() if provider is None else [self.findings[provider]]
        return frozenset(f.rule for found in chosen for f in found)

    def __str__(self) -> str:
        lines = [f"verify: {'ok' if self.ok else 'FAILED'}"]
        for provider, found in self.findings.items():
            for f in found:
                shown = ", ".join(map(str, f.rows[:5])) + (" ..." if len(f.rows) > 5 else "")
                lines.append(f"  [{provider}] {f.rule} {f.table}: {f.message} ({shown})")
        return "\n".join(lines)


# ------------------------------------------------------------------------- public


def verify() -> VerifyReport:
    """Scan the enabled providers together; disabled ones are reported, not scanned."""
    infos = _providers.providers()
    files = {i.provider: i.path for i in infos if i.disabled_reason is None and i.path is not None}
    report = verify_files(files)
    findings = {name: list(found) for name, found in report.findings.items()}
    for info in infos:
        if info.disabled_reason is not None:
            reason = Finding("provider_disabled", "", (), info.disabled_reason)
            findings.setdefault(info.provider, []).append(reason)
    return VerifyReport({name: tuple(found) for name, found in sorted(findings.items())})


def verify_files(files: Mapping[str, Path]) -> VerifyReport:
    """Scan ``{provider: data.sqlite}`` together, with no import check."""
    sink = _Sink()
    data: list[_Data] = []
    for name in sorted(files, key=lambda n: (n != SPINE_PROVIDER, n)):
        sink.touch(name)
        try:
            data.append(_Data.load(name, Path(files[name])))
        except (sqlite3.Error, OSError, ValueError) as exc:
            sink.add(name, "unreadable", "", (), f"not a readable mundi file: {exc}")
    try:
        _scan(data, sink)
    finally:
        for d in data:
            d.con.close()
    return VerifyReport({name: tuple(found) for name, found in sink.by_provider.items()})


# ------------------------------------------------------------------------ loading


class _Region(NamedTuple):
    id: str
    type: str | None
    country: str | None
    level: int | None
    current: bool


class _Sink:
    def __init__(self) -> None:
        self.by_provider: dict[str, list[Finding]] = {}

    def touch(self, provider: str) -> None:
        self.by_provider.setdefault(provider, [])

    def add(self, provider: str, rule: str, table: str, rows: Iterable[Any], message: str) -> None:
        kept = list(rows)
        if len(kept) > _MAX_ROWS:
            message = f"{message} [{len(kept)} rows, first {_MAX_ROWS} kept]"
            kept = kept[:_MAX_ROWS]
        self.by_provider.setdefault(provider, []).append(Finding(rule, table, tuple(kept), message))


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


class _Data:
    """One provider's file, read for the scan. A table that is absent counts as empty."""

    def __init__(self, name: str, con: sqlite3.Connection) -> None:
        self.name = name
        self.con = con
        self.regions = [
            _Region(i, t, c, None if lv is None else int(lv), vt is None)
            for i, t, c, lv, vt in self.select(
                "region", ("id", "type", "country_id", "admin_level", "valid_to")
            )
        ]
        self.edges: list[tuple[str, str, str]] = self.select(
            "region_m2m", ("child", "parent", "relation")
        )
        self.namespaces: list[tuple[str, str]] = self.select(
            "_mundi_namespaces", ("scope", "system")
        )
        self.aliases: list[tuple[str, str, str]] = self.select(
            "_mundi_aliases", ("alias", "kind", "id")
        )
        self.refs = [r[0] for r in self.select("_mundi_refs", ("id",))]
        self.reserved = {r[0].upper() for r in self.select("_mundi_reserved_tags", ("tag",))}
        self.partial = {
            (c, int(lv))
            for c, lv in self.select("partial_levels", ("country", "admin_level"))
            if lv is not None
        }
        self.data_tables = self._data_tables()

    @classmethod
    def load(cls, name: str, path: Path) -> _Data:
        if not path.is_file():
            raise OSError(f"{path} does not exist")
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
        try:
            con.execute("SELECT 1 FROM _mundi_meta LIMIT 1").fetchall()
            return cls(name, con)
        except BaseException:
            con.close()
            raise

    def select(self, table: str, columns: Sequence[str]) -> list[Any]:
        have = {r[1] for r in self.con.execute(f"PRAGMA table_info({_q(table)})")}
        if not have:
            return []
        wanted = ", ".join(_q(c) if c in have else "NULL" for c in columns)
        return self.con.execute(f"SELECT {wanted} FROM {_q(table)}").fetchall()

    def _data_tables(self) -> dict[str, list[str]]:
        """Data tables keyed by ``id``: table to its ``Int64``/``Float64`` columns that are
        not part of the primary key and declare no ``overlap_basis``."""
        found: dict[str, list[str]] = {}
        rows = self.select(
            "_mundi_columns", ("table_name", "column_name", "dtype", "overlap_basis")
        )
        for table, column, dtype, basis in rows:
            if table in _NOT_DATA_TABLES or table.startswith("_"):
                continue
            columns = found.setdefault(table, [])
            if dtype in _VALUE_DTYPES and basis is None and column not in self.key(table):
                columns.append(column)
        return {t: c for t, c in found.items() if "id" in self.columns(t)}

    def columns(self, table: str) -> list[str]:
        return [r[1] for r in self.con.execute(f"PRAGMA table_info({_q(table)})")]

    def key(self, table: str) -> list[str]:
        pk = [(r[5], r[1]) for r in self.con.execute(f"PRAGMA table_info({_q(table)})") if r[5]]
        return [name for _, name in sorted(pk)]

    def table_ids(self, table: str) -> list[str]:
        rows = self.con.execute(f"SELECT DISTINCT id FROM {_q(table)} WHERE id IS NOT NULL")
        return [r[0] for r in rows]


# --------------------------------------------------------------------------- scan


def _scan(data: list[_Data], sink: _Sink) -> None:
    owner: dict[str, str] = {}
    for d in data:
        for r in d.regions:
            owner.setdefault(r.id, d.name)
    known = set(owner)
    _check_orphans(data, known, sink)
    _check_refs(data, known, sink)
    _check_aliases(data, sink)
    _check_namespaces(data, sink)
    _check_levels(data, owner, sink)
    _check_additivity(data, sink)


def _check_orphans(data: list[_Data], known: set[str], sink: _Sink) -> None:
    for d in data:
        columns: list[tuple[str, str, Iterable[str]]] = [
            ("region_m2m", "child", (e[0] for e in d.edges)),
            ("region_m2m", "parent", (e[1] for e in d.edges)),
        ]
        columns += [(t, "id", d.table_ids(t)) for t in d.data_tables]
        for table, column, ids in columns:
            missing = sorted({i for i in ids if i is not None} - known)
            if missing:
                sink.add(
                    d.name,
                    "orphan",
                    table,
                    missing,
                    f"column {column!r}: ids are not regions of any scanned provider",
                )


def _check_refs(data: list[_Data], known: set[str], sink: _Sink) -> None:
    for d in data:
        missing = sorted(set(d.refs) - known)
        if missing:
            sink.add(
                d.name,
                "ref_unresolved",
                "_mundi_refs",
                missing,
                "_mundi_refs ids are regions of no scanned provider",
            )


def _check_aliases(data: list[_Data], sink: _Sink) -> None:
    for d in data:
        own = {r.id for r in d.regions}
        foreign = sorted({a[2] for a in d.aliases if a[2] not in own})
        if foreign:
            sink.add(
                d.name,
                "alias_owner",
                "_mundi_aliases",
                foreign,
                "an alias belongs to the owner of its target id: targets must be own region ids",
            )
    holders: dict[str, set[str]] = defaultdict(set)
    for d in data:
        for alias, kind, _ in d.aliases:
            if kind in _CODE_ALIAS_KINDS:
                holders[alias].add(d.name)
    for d in data:
        if d.name == SPINE_PROVIDER:
            continue
        clashes = sorted(a for a, names in holders.items() if d.name in names and len(names) > 1)
        if clashes:
            sink.add(
                d.name,
                "alias_unique",
                "_mundi_aliases",
                clashes,
                "code aliases are also declared by another provider",
            )


def _check_namespaces(data: list[_Data], sink: _Sink) -> None:
    holders: dict[str, set[str]] = defaultdict(set)
    reserved: set[str] = set()
    for d in data:
        if d.name == SPINE_PROVIDER:
            reserved = d.reserved
        for scope, system in d.namespaces:
            holders[f"{scope}-{system}"].add(d.name)
    for d in data:
        if d.name == SPINE_PROVIDER:
            continue
        shared = sorted(p for p, names in holders.items() if d.name in names and len(names) > 1)
        if shared:
            sink.add(
                d.name,
                "namespace_overlap",
                "_mundi_namespaces",
                shared,
                "the prefix is also declared by another provider",
            )
        tags = sorted({f"{s}-{t}" for s, t in d.namespaces if t.upper() in reserved})
        if tags:
            sink.add(
                d.name,
                "namespace_reserved_tag",
                "_mundi_namespaces",
                tags,
                "the system is a reserved tag and can never be registered (REQ-43)",
            )


# ------------------------------------------------------------------ REQ-26 levels


class _View(NamedTuple):
    """The union of the regions, in provider order; the first row of an id wins."""

    regions: dict[str, _Region]
    default: dict[str, set[str]]
    """Child to its ``default`` parents, over the union."""


def _union(data: list[_Data]) -> _View:
    regions: dict[str, _Region] = {}
    for d in data:
        for r in d.regions:
            regions.setdefault(r.id, r)
    default: dict[str, set[str]] = defaultdict(set)
    for d in data:
        for child, parent, relation in d.edges:
            if relation == "default":
                default[child].add(parent)
    return _View(regions, default)


def _country_of(r: _Region) -> str | None:
    if r.country is None and r.type == "country":
        return r.id
    return r.country


def _check_levels(data: list[_Data], owner: dict[str, str], sink: _Sink) -> None:
    view = _union(data)
    current = [r for r in view.regions.values() if r.current]
    index = {r.id: i for i, r in enumerate(current)}
    size = len(current)
    parent = [-1] * size
    many: set[str] = set()
    for child, parents in view.default.items():
        if child not in index:
            continue
        live = sorted(p for p in parents if p in index)
        if len(live) > 1:
            many.add(child)
        elif live:
            parent[index[child]] = index[live[0]]
    if many:
        _emit(sink, owner, "partition_single_parent", "region_m2m", sorted(many),
              "a child has more than one default parent")  # fmt: skip
        return
    order = _top_down(parent)
    if len(order) != size:
        stuck = sorted(current[i].id for i in set(range(size)) - set(order))
        _emit(sink, owner, "default_cycle", "region_m2m", stuck, "default has a cycle")
        return
    kids: list[list[int]] = [[] for _ in range(size)]
    for node, above in enumerate(parent):
        if above >= 0:
            kids[above].append(node)
    levels = [r.level for r in current]
    countries = [_country_of(r) for r in current]
    exempt = {pair for d in data for pair in d.partial}
    for k in _ISO_LEVELS:
        seen = [1 if lv == k else 0 for lv in levels]
        for node in order:
            if parent[node] >= 0:
                seen[node] += seen[parent[node]]
        under = [0] * size
        for node in reversed(order):
            if parent[node] >= 0:
                under[parent[node]] += (1 if levels[node] == k else 0) + under[node]
        problems: dict[str, list[int]] = {
            "a member is nested in another member": [],
            "leaves with no member of the level among themselves and their ancestors": [],
            "leaves covered by more than one member of the level": [],
            "parents with children at the level and no member among their descendants": [],
        }
        texts = list(problems)
        for i in range(size):
            country, lv = countries[i], levels[i]
            if country is None or (country, k) in exempt:
                continue
            leaf = not kids[i]
            deep = lv is not None and lv >= k
            if lv == k and seen[i] >= 2:
                problems[texts[0]].append(i)
            if leaf and deep and seen[i] == 0:
                problems[texts[1]].append(i)
            if leaf and deep and seen[i] >= 2:
                problems[texts[2]].append(i)
            if lv == k - 1 and under[i] == 0:
                below = sum(1 for c in kids[i] if (levels[c] or -1) >= k)
                if below > 0:
                    problems[texts[3]].append(i)
        for text, positions in problems.items():
            by_country: dict[str, list[str]] = defaultdict(list)
            for i in positions:
                by_country[str(countries[i])].append(current[i].id)
            for code in sorted(by_country):
                _emit(sink, owner, "level_partition", "region", sorted(by_country[code]),
                      f"{code} level {k} is not a partition: {text}")  # fmt: skip


def _top_down(parent: list[int]) -> list[int]:
    """Positions parents-first; shorter than ``parent`` when it has a cycle (nodes on or
    below the cycle are missing)."""
    kids: list[list[int]] = [[] for _ in parent]
    for node, above in enumerate(parent):
        if above >= 0:
            kids[above].append(node)
    order = [node for node, above in enumerate(parent) if above < 0]
    for node in order:  # the list grows while it is walked: breadth first
        order.extend(kids[node])
    return order


def _emit(
    sink: _Sink, owner: dict[str, str], rule: str, table: str, ids: list[str], message: str
) -> None:
    """One finding per provider that owns some of ``ids``."""
    by_owner: dict[str, list[str]] = defaultdict(list)
    for i in ids:
        by_owner[owner.get(i, SPINE_PROVIDER)].append(i)
    for name in sorted(by_owner):
        sink.add(name, rule, table, by_owner[name], message)


# --------------------------------------------------------------------- REQ-54


def _check_additivity(data: list[_Data], sink: _Sink) -> None:
    view = _union(data)
    pairs: list[tuple[str, str, set[str], set[str]]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for d in data:
        for child, other, relation in d.edges:
            if relation == "territorial_overlap" and (child, other) not in seen_pairs:
                seen_pairs.add((child, other))
                pairs.append((child, other, {child}, _other_side(other, view)))
    if not pairs:
        return
    needed = sorted({i for _, _, left, right in pairs for i in left | right})
    for d in data:
        for table, columns in d.data_tables.items():
            key = [c for c in d.key(table) if c != "id"]
            found: list[tuple[str, str, str]] = []
            for column in columns:
                keys_of: dict[str, set[tuple[Any, ...]]] = defaultdict(set)
                selected = ", ".join(_q(c) for c in ["id", *key])
                rows = d.con.execute(
                    f"SELECT {selected} FROM {_q(table)} WHERE {_q(column)} IS NOT NULL "
                    "AND id IN (SELECT value FROM json_each(?))",
                    (json.dumps(needed),),
                )
                for row in rows:
                    keys_of[row[0]].add(tuple(row[1:]))
                for child, other, left, right in pairs:
                    on_left = set().union(*(keys_of[i] for i in left if i in keys_of))
                    on_right = set().union(*(keys_of[i] for i in right if i in keys_of))
                    if on_left & on_right:
                        found.append((child, other, column))
            if found:
                sink.add(
                    d.name,
                    "additivity_overlap",
                    table,
                    found,
                    "both sides of a territorial_overlap carry values and the column declares "
                    "no overlap_basis (rows are (child, other, column); REQ-54)",
                )


def _other_side(other: str, view: _View) -> set[str]:
    """``other`` and its ``default`` ancestors up to its country (``RS-KM`` and ``RS``)."""
    side = {other}
    node = other
    for _ in range(32):
        parents = view.default.get(node)
        if not parents:
            break
        up = min(parents)
        if up == _ROOT:
            break
        side.add(up)
        region = view.regions.get(up)
        if region is not None and region.level == 0:
            break
        node = up
    return side
