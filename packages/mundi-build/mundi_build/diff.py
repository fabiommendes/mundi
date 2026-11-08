"""The release diff: never delete, retire, aliases and edge changes (REQ-18..REQ-24, REQ-49..REQ-51).

Every package build compares what it extracted from upstream with the committed tables of
its previous release, per region id, and writes the consequences instead of overwriting:

* a removed id is kept and gets ``valid_to``;
* a rename of the same entity writes a ``former_name`` alias;
* a changed parent in ``default`` (or in a member relation, see ``ByMembers``) writes an
  ``edge_changes`` row;
* an id that now names a different entity (a reuse) fails the build until ``ids.csv`` has a
  ``disambiguation`` row ``<id>~<year>``; the old entity is then retired and the new one
  takes the ``~YYYY`` id;
* an id retired earlier that reappears (a revival) fails unless ``changes.csv`` has an
  ``added`` row for it;
* ``ids.csv`` and ``aliases`` only grow; a removed or changed row fails the build;
* a ``changes.csv`` row that matches nothing fails the build.

The engine is pure: it works on in-memory frames and reads no git and no network. Locating
the previous release (a git tag, or the committed baseline of the first release) is the
caller's job. ``diff`` never raises on a data problem: the failures come back in
``DiffResult.failures`` (collected, each with the ids involved) and
``DiffResult.raise_for_failures`` turns them into one ``DiffError``.

Identity, "is this still the same entity?", is a strategy: ``ByCode`` for ISO and other
stable-code systems, ``ByMembers`` for areal units listed in a link table.

Dates (REQ-50): a ``changes.csv`` row of the matching id and change gives the date with
precision ``day``; otherwise the date is ``release_date`` with precision ``release``. A
row of ``changes.csv`` that an earlier release already had (``Previous.changes``) never
dates a new event and is never reported as unmatched.

Choices the spec leaves open:

* the ``aliases`` columns that are compared for REQ-15 are the key ``(alias, kind, id)`` and
  ``valid_to`` (which may only go from NA to a date); ``source`` and ``_prov`` are
  provenance and may be refreshed;
* alias rows of kinds ``former_name`` and ``successor``, and alias rows of regions that are no
  longer extracted (retired), are carried forward from the previous release: upstream cannot
  regenerate them. Every other previous alias row must be in ``current.aliases``;
* ``territory_change`` declares a different entity for any strategy;
* new rows get ``_prov`` NA; the caller assigns the provenance of the diff.
"""

from __future__ import annotations

import datetime as dt
import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import pandas as pd

__all__ = [
    "ByCode",
    "ByMembers",
    "DiffError",
    "DiffResult",
    "Failure",
    "Identity",
    "Previous",
    "Tables",
    "View",
    "diff",
]

DEFAULT = "default"
FORMER_NAME = "former_name"
CARRIED_ALIAS_KINDS = frozenset({FORMER_NAME, "successor"})
JACCARD_NUMERATOR = 4
JACCARD_DENOMINATOR = 5  # Jaccard >= 4/5 in integers: no float rounding at exactly 0.800
SMALL_REGION_DIFFERENCE = 2
_DISAMBIGUATION = re.compile(r"(?P<base>.+)~(?P<year>\d{4})")

Row = dict[str, Any]


# ----------------------------------------------------------------------------- inputs


@dataclass(frozen=True)
class Tables:
    """The tables an extraction produces, with the committed column names and dtypes."""

    region: pd.DataFrame
    relation: pd.DataFrame
    aliases: pd.DataFrame


@dataclass(frozen=True)
class Previous(Tables):
    """The previous release: the tables, its ``ids.csv`` and ``edge_changes``, optionally its ``changes.csv``.

    ``edge_changes`` also gives the dtypes of the rows the diff writes. ``label`` names the
    release in the ``source`` of the aliases the diff writes.
    """

    ids: pd.DataFrame
    edge_changes: pd.DataFrame
    changes: pd.DataFrame | None = None
    label: str = "previous release"


def _py(value: object) -> Any:
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    item = getattr(value, "item", None)
    return item() if callable(item) else value


def _records(frame: pd.DataFrame) -> list[Row]:
    return [{str(k): _py(v) for k, v in row.items()} for row in frame.to_dict("records")]


def _frame_like(rows: Iterable[Mapping[str, Any]], like: pd.DataFrame) -> pd.DataFrame:
    """A frame with the columns and dtypes of ``like`` from row dicts."""
    listed = list(rows)
    data: dict[str, Any] = {}
    for column in like.columns:
        dtype = like[column].dtype
        values = [row.get(str(column)) for row in listed]
        if getattr(dtype, "kind", "") == "M":
            stamps = pd.to_datetime(pd.Series(values, dtype=object))
            data[str(column)] = stamps.astype(dtype)
        else:
            data[str(column)] = pd.Series(values, dtype=dtype)  # pyright: ignore[reportArgumentType]
    return pd.DataFrame(data)


# ------------------------------------------------------------------------------ views


class View:
    """Names, parents and members of one release, read from its region and relation tables.

    ``relations`` are the partitions the diff covers: each child must have at most one parent
    in each of them.
    """

    def __init__(
        self, region: Iterable[Row], relation: Iterable[Row], relations: Sequence[str]
    ) -> None:
        self._names = {str(r["id"]): r["name"] for r in region}
        self._parents: dict[str, dict[str, str]] = {name: {} for name in relations}
        self._members: dict[str, dict[str, set[str]]] = {name: {} for name in relations}
        for edge in relation:
            name = str(edge["relation"])
            if name not in self._parents:
                continue
            child, parent = str(edge["child"]), str(edge["parent"])
            known = self._parents[name].setdefault(child, parent)
            if known != parent:
                raise ValueError(
                    f"relation {name!r} is not a partition: {child} has the parents "
                    f"{known} and {parent}"
                )
            self._members[name].setdefault(parent, set()).add(child)

    def name(self, rid: str) -> str | None:
        return self._names.get(rid)

    def parent(self, rid: str, relation: str = DEFAULT) -> str | None:
        return self._parents[relation].get(rid)

    def parents(self, relation: str) -> Mapping[str, str]:
        return self._parents[relation]

    def members(self, rid: str, relation: str) -> frozenset[str]:
        return frozenset(self._members[relation].get(rid, ()))


def _fold(text: str | None) -> str:
    """Casefold NFC, for comparing names (REQ-49)."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", text or "").casefold())


# -------------------------------------------------------------------------- identity


class Identity(Protocol):
    """Decides whether an id still names the same entity in two releases (REQ-20, REQ-49)."""

    @property
    def relations(self) -> tuple[str, ...]:
        """The partitions whose parent changes the diff records, ``default`` first."""
        ...

    def same_entity(self, rid: str, previous: View, current: View) -> bool: ...

    def describe(self, rid: str, previous: View, current: View) -> str:
        """The two entities, for the message of a reuse."""
        ...


@dataclass(frozen=True)
class ByCode:
    """Stable codes (ISO 3166, M49): a different entity only when name and parent both differ."""

    @property
    def relations(self) -> tuple[str, ...]:
        return (DEFAULT,)

    def same_entity(self, rid: str, previous: View, current: View) -> bool:
        name_differs = previous.name(rid) != current.name(rid)
        parent_differs = previous.parent(rid) != current.parent(rid)
        return not (name_differs and parent_differs)

    def describe(self, rid: str, previous: View, current: View) -> str:
        return (
            f"name {previous.name(rid)!r} -> {current.name(rid)!r}, "
            f"parent {previous.parent(rid)} -> {current.parent(rid)}"
        )


@dataclass(frozen=True)
class ByMembers:
    """Areal units listed in a link table: the entity is its member set (REQ-49).

    ``link_relation`` is the relation from member to unit (municipality to CIR). The unit
    keeps its id when the Jaccard index of the member sets is at least 0.8 (inclusive), or
    when its name (casefold NFC) and its default parent are unchanged and the member sets
    differ by at most 2 members. Ids with no member in either release fall back to
    ``ByCode``. Members that moved write ``edge_changes`` rows on ``link_relation``.
    """

    link_relation: str

    @property
    def relations(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((DEFAULT, self.link_relation)))

    def _members(self, rid: str, previous: View, current: View) -> tuple[frozenset[str], ...]:
        return (
            previous.members(rid, self.link_relation),
            current.members(rid, self.link_relation),
        )

    def same_entity(self, rid: str, previous: View, current: View) -> bool:
        before, after = self._members(rid, previous, current)
        if not before and not after:
            return ByCode().same_entity(rid, previous, current)
        union = len(before | after)
        if len(before & after) * JACCARD_DENOMINATOR >= union * JACCARD_NUMERATOR:
            return True
        unchanged = _fold(previous.name(rid)) == _fold(current.name(rid)) and previous.parent(
            rid
        ) == current.parent(rid)
        return unchanged and len(before ^ after) <= SMALL_REGION_DIFFERENCE

    def describe(self, rid: str, previous: View, current: View) -> str:
        before, after = self._members(rid, previous, current)
        union = len(before | after)
        jaccard = len(before & after) / union if union else 1.0
        return (
            f"name {previous.name(rid)!r} with {len(before)} members -> "
            f"{current.name(rid)!r} with {len(after)} members "
            f"(Jaccard {jaccard:.3f}, {len(before & after)} in common, "
            f"parent {previous.parent(rid)} -> {current.parent(rid)})"
        )


# ------------------------------------------------------------------------------ result


@dataclass(frozen=True)
class Failure:
    """One reason the build must fail and the ids involved."""

    rule: str
    ids: tuple[str, ...]
    message: str


class DiffError(Exception):
    """The release diff found problems; ``failures`` holds every one."""

    def __init__(self, failures: Sequence[Failure]) -> None:
        self.failures = tuple(failures)
        shown = "\n".join(f"- [{f.rule}] {f.message}" for f in self.failures[:50])
        more = len(self.failures) - 50
        tail = f"\n... and {more} more" if more > 0 else ""
        super().__init__(f"{len(self.failures)} release diff problem(s):\n{shown}{tail}")


@dataclass(frozen=True)
class DiffResult:
    """The tables to write and the failures.

    ``region`` holds the current rows (new ids, ``valid_from`` and the ``~YYYY`` ids of
    resolved reuses applied) and the rows of retired regions with ``valid_to``. ``relation``
    holds the current edges and the edges of retired regions. ``aliases`` holds the current
    alias rows, the carried ones and the new ``former_name`` rows. ``edge_changes`` holds the
    previous rows and the new ones (``_prov`` NA on the new ones). ``new_aliases`` and
    ``new_edge_changes`` are the rows this diff added. When ``failures`` is not empty the
    tables are partial and must not be written.
    """

    region: pd.DataFrame
    relation: pd.DataFrame
    aliases: pd.DataFrame
    edge_changes: pd.DataFrame
    new_aliases: pd.DataFrame
    new_edge_changes: pd.DataFrame
    failures: tuple[Failure, ...]

    @property
    def ok(self) -> bool:
        return not self.failures

    def raise_for_failures(self) -> None:
        if self.failures:
            raise DiffError(self.failures)


# ------------------------------------------------------------------------------ engine


def _base(rid: str) -> str:
    return rid.split("~", 1)[0]


class _Dates:
    """The dates of REQ-50: ``changes.csv`` rows not already recorded by an earlier release."""

    def __init__(self, changes: pd.DataFrame, earlier: pd.DataFrame | None, release: dt.date):
        self.release = release
        known = (
            {(r["id"], r["change"], r["effective"]) for r in _records(earlier)}
            if earlier is not None
            else set()
        )
        self.rows: dict[tuple[str, str], list[tuple[dt.date, str | None]]] = defaultdict(list)
        for row in _records(changes):
            if (row["id"], row["change"], row["effective"]) not in known:
                self.rows[(row["id"], row["change"])].append((row["effective"], row["source"]))

    def has(self, rid: str, change: str) -> bool:
        return (rid, change) in self.rows or (_base(rid), change) in self.rows

    def when(self, rid: str, change: str) -> tuple[dt.date, str, str | None]:
        """(date, precision, source) of the change of ``rid``."""
        for key in (rid, _base(rid)):
            found = self.rows.get((key, change))
            if found:
                effective, source = max(found, key=lambda item: item[0])
                return effective, "day", source
        return self.release, "release", None


def _disambiguations(ids: Iterable[Row]) -> dict[str, Row]:
    """The latest ``disambiguation`` row per base id (latest ``effective``)."""
    latest: dict[str, Row] = {}
    for row in ids:
        found = _DISAMBIGUATION.fullmatch(str(row["id"]))
        if row["reason"] != "disambiguation" or found is None:
            continue
        base = found["base"]
        if base not in latest or (row["effective"] or dt.date.min, row["id"]) > (
            latest[base]["effective"] or dt.date.min,
            latest[base]["id"],
        ):
            latest[base] = row
    return latest


def diff(
    previous: Previous,
    current: Tables,
    *,
    identity: Identity,
    ids: pd.DataFrame,
    changes: pd.DataFrame,
    release_date: dt.date,
    version: str,
) -> DiffResult:
    """Compare ``current`` (extracted from upstream) with ``previous`` and write the consequences.

    ``ids`` and ``changes`` are the current curated ``ids.csv`` and ``changes.csv``;
    ``release_date`` is the release date of the pinned upstream and ``version`` the spine
    version recorded in ``edge_changes``.
    """
    failures: list[Failure] = []

    def fail(rule: str, rids: Iterable[str], message: str) -> None:
        failures.append(Failure(rule, tuple(rids), message))

    prev_ids = {str(r["id"]): r for r in _records(previous.ids)}
    cur_id_rows = _records(ids)
    cur_ids = {str(r["id"]): r for r in cur_id_rows}
    dates = _Dates(changes, previous.changes, release_date)

    # ---- REQ-23: ids.csv only grows
    id_columns = [str(c) for c in ids.columns if c != "_prov"]
    gone = sorted(i for i in prev_ids if i not in cur_ids)
    if gone:
        fail("ids_removed", gone, f"ids.csv lost the rows of {gone}; it only grows (REQ-23)")
    altered = sorted(
        i
        for i, row in prev_ids.items()
        if i in cur_ids and any(row.get(c) != cur_ids[i].get(c) for c in id_columns)
    )
    if altered:
        fail("ids_changed", altered, f"ids.csv changed the rows of {altered} (REQ-23)")

    # ---- REQ-11: disambiguation rows
    for row in cur_id_rows:
        if row["reason"] != "disambiguation":
            continue
        rid = str(row["id"])
        found = _DISAMBIGUATION.fullmatch(rid)
        if found is None:
            fail("disambiguation_id", [rid], f"{rid}: a disambiguation id ends in ~YYYY (REQ-11)")
        elif row["effective"] is None or row["effective"].year != int(found["year"]):
            fail(
                "disambiguation_year",
                [rid],
                f"{rid}: the year must equal the year of effective {row['effective']} (REQ-11)",
            )
        elif row["key"] is not None and (
            not row["system"] or _base(rid) != f"{row['system']}:{row['key']}"
        ):
            fail(
                "disambiguation_key",
                [rid],
                f"{rid}: system {row['system']!r} and key {row['key']!r} do not give {_base(rid)}",
            )
    standing = {base: str(row["id"]) for base, row in _disambiguations(prev_ids.values()).items()}
    new_rows = _disambiguations(r for r in cur_id_rows if str(r["id"]) not in prev_ids)

    # ---- current rows in the id space of the previous release
    def entity(rid: str) -> str:
        return standing.get(rid, rid)

    cur_region: dict[str, Row] = {}
    for row in _records(current.region):
        row["id"] = entity(str(row["id"]))
        if row.get("parent_id") is not None:
            row["parent_id"] = entity(str(row["parent_id"]))
        if row["id"] in cur_region:
            raise ValueError(f"region.id {row['id']} appears twice in the current region table")
        cur_region[row["id"]] = row
    cur_relation = [
        {**r, "child": entity(str(r["child"])), "parent": entity(str(r["parent"]))}
        for r in _records(current.relation)
    ]
    cur_aliases = [{**r, "id": entity(str(r["id"]))} for r in _records(current.aliases)]
    prev_region = {str(r["id"]): r for r in _records(previous.region)}
    prev_relation = _records(previous.relation)

    before = View(prev_region.values(), prev_relation, identity.relations)
    after = View(cur_region.values(), cur_relation, identity.relations)

    # ---- per id classification (REQ-20)
    out_region: dict[str, Row] = {}
    retired: set[str] = set()
    moved: dict[str, str] = {}  # an id reused: the entity now extracted under it -> its ~YYYY id
    events: set[tuple[str, str]] = set()
    consumed: set[str] = set()

    def happened(rid: str, change: str) -> None:
        events.add((rid, change))
        events.add((_base(rid), change))

    new_aliases: list[Row] = []

    def resolve_reuse(rid: str, old: Row, new: Row, why: str, *, old_retired: bool) -> None:
        """A different entity under ``rid``: the build fails until ids.csv disambiguates."""
        row = new_rows.get(_base(rid))
        detail = (
            f"{rid} now names a different entity ({why}); previous {old['name']!r}, "
            f"current {new['name']!r}"
        )
        if ":" not in rid:
            fail(
                "reuse_unresolvable", [rid], f"{detail}. A bare ISO 3166-2 code cannot take ~YYYY."
            )
            out_region[rid] = new
        elif row is None:
            fail(
                "reuse",
                [rid],
                f"{detail}. Add an ids.csv row {rid}~<year> of reason disambiguation "
                f"(key = the authority code, effective = the date of the change).",
            )
            out_region[rid] = new
        else:
            target, effective = str(row["id"]), row["effective"]
            out_region[rid] = old if old_retired else {**old, "valid_to": effective}
            out_region[target] = {**new, "id": target, "valid_from": effective, "valid_to": None}
            retired.add(rid)
            moved[rid] = target
            consumed.add(target)
            happened(target, "added")

    for rid in sorted(prev_region.keys() | cur_region.keys()):
        old, new = prev_region.get(rid), cur_region.get(rid)
        if old is None and new is not None:
            row = dict(new)
            if row.get("valid_from") is None:
                row["valid_from"] = dates.when(rid, "added")[0]
            out_region[rid] = row
            happened(rid, "added")
        elif old is not None and new is None:
            row = dict(old)
            if row.get("valid_to") is None:
                row["valid_to"] = dates.when(rid, "removed")[0]
                happened(rid, "removed")
            out_region[rid] = row
            retired.add(rid)
        elif old is not None and new is not None:
            if old.get("valid_to") is not None:
                if new.get("valid_to") is not None:  # still retired: keep the first date
                    out_region[rid] = {
                        **new,
                        "valid_from": new.get("valid_from") or old.get("valid_from"),
                        "valid_to": old["valid_to"],
                    }
                elif dates.has(rid, "added"):
                    out_region[rid] = {**new, "valid_from": dates.when(rid, "added")[0]}
                    happened(rid, "added")
                elif _base(rid) in new_rows:
                    resolve_reuse(rid, old, new, "it was retired", old_retired=True)
                else:
                    fail(
                        "revived",
                        [rid],
                        f"{rid} was retired (valid_to {old['valid_to']}) and is extracted "
                        "again. Add a changes.csv row (added) to revive it, or an ids.csv "
                        f"row {rid}~<year> to treat it as a new entity.",
                    )
                    out_region[rid] = new
                continue
            forced = dates.has(rid, "territory_change")
            if forced:
                happened(rid, "territory_change")
            if not forced and identity.same_entity(rid, before, after):
                row = dict(new)
                if row.get("valid_from") is None:
                    row["valid_from"] = old.get("valid_from")
                out_region[rid] = row
                if old["name"] != new["name"]:
                    date, _, source = dates.when(rid, "renamed")
                    happened(rid, "renamed")
                    new_aliases.append(
                        {
                            "alias": old["name"],
                            "kind": FORMER_NAME,
                            "id": rid,
                            "valid_to": date,
                            "source": source or f"{previous.label} name",
                            "_prov": None,
                        }
                    )
            else:
                why = "territory_change" if forced else identity.describe(rid, before, after)
                resolve_reuse(rid, old, new, why, old_retired=False)

    # ---- the current tables with the ids of resolved reuses
    def later(rid: str) -> str:
        return moved.get(rid, rid)

    for row in out_region.values():
        if row["id"] not in retired and row.get("parent_id") is not None:
            row["parent_id"] = later(str(row["parent_id"]))
    final_relation = {
        (later(r["child"]), later(r["parent"]), r["relation"]): {
            **r,
            "child": later(r["child"]),
            "parent": later(r["parent"]),
        }
        for r in cur_relation
    }
    for r in prev_relation:
        key = (r["child"], r["parent"], r["relation"])
        if r["child"] in retired and key not in final_relation:
            final_relation[key] = r

    # ---- REQ-22: parent changes in every covered partition
    final_view = View(out_region.values(), final_relation.values(), identity.relations)
    new_edges: list[Row] = []
    for relation in identity.relations:
        old_parents, new_parents = before.parents(relation), final_view.parents(relation)
        for child in sorted(old_parents.keys() | new_parents.keys()):
            was, now = prev_region.get(child), out_region.get(child)
            if was is None or was.get("valid_to") is not None or child in retired:
                continue
            if now is None:
                continue
            old_parent, new_parent = old_parents.get(child), new_parents.get(child)
            if old_parent == new_parent:
                continue
            date, precision, _ = dates.when(child, "reparented")
            happened(child, "reparented")
            new_edges.append(
                {
                    "child": child,
                    "relation": relation,
                    "old_parent": old_parent,
                    "new_parent": new_parent,
                    "effective": date,
                    "date_precision": precision,
                    "spine_version": version,
                    "_prov": None,
                }
            )

    # ---- unconsumed disambiguations and unmatched changes (REQ-50)
    for base, row in sorted(new_rows.items()):
        if str(row["id"]) not in consumed:
            fail(
                "disambiguation_unneeded",
                [str(row["id"])],
                f"ids.csv row {row['id']} resolves no reuse of {base} in this release",
            )
    for (rid, change), _rows in sorted(dates.rows.items()):
        if (rid, change) not in events and (_base(rid), change) not in events:
            fail(
                "changes_unmatched",
                [rid],
                f"changes.csv row ({rid}, {change}) matches no change of this release or an earlier one",
            )

    # ---- REQ-15: aliases only grow
    final_ids = {r["id"] for r in out_region.values() if r["id"] not in retired}
    final_aliases = {
        (r["alias"], r["kind"], later(r["id"])): {**r, "id": later(r["id"])} for r in cur_aliases
    }
    for row in _records(previous.aliases):
        key = (row["alias"], row["kind"], row["id"])
        carried = row["kind"] in CARRIED_ALIAS_KINDS or row["id"] not in final_ids
        if key in final_aliases and not carried:
            now = final_aliases[key]["valid_to"]
            if row["valid_to"] is not None and now != row["valid_to"]:
                fail(
                    "alias_changed",
                    [row["id"]],
                    f"alias {key} changed valid_to {row['valid_to']} -> {now} (REQ-15)",
                )
        elif key not in final_aliases:
            if carried:
                final_aliases[key] = row
            else:
                fail(
                    "alias_removed",
                    [row["id"]],
                    f"alias {key} is missing; aliases only grow (REQ-15)",
                )
    added_aliases = [
        a for a in new_aliases if (a["alias"], a["kind"], a["id"]) not in final_aliases
    ]
    for row in added_aliases:
        final_aliases[(row["alias"], row["kind"], row["id"])] = row

    edge_rows = [*_records(previous.edge_changes), *new_edges]
    return DiffResult(
        region=_frame_like(out_region.values(), current.region),
        relation=_frame_like(final_relation.values(), current.relation),
        aliases=_frame_like(final_aliases.values(), current.aliases),
        edge_changes=_frame_like(edge_rows, previous.edge_changes),
        new_aliases=_frame_like(added_aliases, current.aliases),
        new_edge_changes=_frame_like(new_edges, previous.edge_changes),
        failures=tuple(failures),
    )
