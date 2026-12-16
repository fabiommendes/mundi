"""Prepare the committed ``susterr`` tables from the DATASUS Base Territorial.

This is the maintainer step (ADR 0004, 0008, 0012); neither the hatch hook nor ``r2 check``
runs it. The raw inputs are the entries of ``susterr/sources.toml``, fetched into the sources
cache (``MUNDI_CACHE_DIR``) and never copied into git. The municipalities come from the
installed ``dtb`` provider (``mundi-data-ibge``).

The first release of the package has no earlier release to diff against, so it replays the
releases of ``RELEASES``: the 2023 base is the baseline and each later one is compared with the
result so far by the release diff (REQ-20).

A region exists in a release when a municipality points to it in the link tables. That is also
how it retires; ``CO_STATUS`` is not used, because DATASUS keeps it active for retired codes. A
health region is its set of municipalities (REQ-49): when the set changes too much under one
code, the code was reused, and the step fails until ``curated/ids.csv`` has the ``~YYYY`` id of
the new region.

The date of a change is the date of the first release read here that shows it: the newest
modification date, inside the zip, of the five tables read. DATASUS gives no other date, so it
is an upper bound: the change happened after the release read before, and a release left out may
have shown it earlier (2025-02 has the links of 2025-03, but no table of names). A row of
``curated/changes.csv`` gives the exact day when a legal act is known (REQ-50).

Outputs, in ``susterr/data/``: ``region``, ``relation``, ``aliases``, ``edge_changes``,
``_prov`` and ``_dropped``. ``relations.csv`` and ``code_systems.csv`` are edited by hand, and so
are ``curated/ids.csv`` and ``curated/changes.csv``.

Rules, each of which fails the step when broken:

* a municipality has at most one health region and one macro-region in a release, all in its state;
* every municipality of ``dtb`` has both, except the ``LATE_MUNICIPALITIES`` in old releases;
* a health region declared under several macro-regions has municipalities in each of them
  (``partition_single_parent``). The releases of 2024-02, 2024-03 and 2024-05 to 2024-10 break
  this rule because they carry two organizations of the macro-regions at once;
* every region in use has a name;
* a row that is not a municipality is a known placeholder or an area of the Federal District.

Run it from the repository root::

    uv run python packages/mundi-data-datasus/susterr/prepare.py
    uv run python packages/mundi-data-datasus/susterr/prepare.py --check

``--check`` regenerates in memory and fails when ``susterr/data/`` differs.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import re
import sys
import tempfile
import tomllib
import unicodedata
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any, Protocol

import pandas as pd
from mundi_build import codec
from mundi_build.diff import ByCode, ByMembers, DiffError, Identity, Previous, Tables, View, diff
from mundi_build.schema import DROPPED_SCHEMA, PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceEntry, SourceError, fetch, load_sources

from mundi._text import name_key

__all__ = [
    "Archive",
    "ByMunicipalities",
    "Dropped",
    "Lookup",
    "MundiLookup",
    "PrepareError",
    "Release",
    "main",
    "parse_release",
    "prepare",
    "read_archive",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "susterr"
RELEASES = (
    "2023-08",
    "2024-04",
    "2024-11",
    "2024-12",
    "2025-03",
    "2025-09",
    "2025-10",
    "2026-02",
    "2026-04",
    "2026-06",
)
"""Oldest first: the first is the baseline and the last the current one. ``sources.toml``
says why each one is here and why the others are not."""
GENERATED = ("region", "relation", "aliases", "edge_changes")
BOOKKEEPING = {"_prov": PROV_SCHEMA, "_dropped": DROPPED_SCHEMA}

CIR, MACSUS = "BR-CIR", "BR-MACSUS"
CIR_RELATION, MACSUS_RELATION, OVERLAY = "sus_cir", "sus_macsus", "sus_cir_macsus"
REGION_TYPES = {CIR: "health_region", MACSUS: "health_macro_region"}
CODE_LENGTHS = {CIR: 5, MACSUS: 4}
STATE_DIGITS, MUN6_DIGITS = 2, 6
"""DATASUS writes the municipality code without its check digit."""

MUN_CIR, MUN_MACSUS, CIR_MACSUS = "rl_municip_regsaud", "rl_municip_macsaud", "rl_regsaud_macsaud"
CIR_NAMES, MACSUS_NAMES = "tb_regsaud", "tb_macsaud"
HEADERS = {
    MUN_CIR: ({"CO_MUNICIP", "CO_MUNINIP"}, {"CO_REGSAUD"}),
    MUN_MACSUS: ({"CO_MUNICIP", "CO_MUNINIP"}, {"CO_MACSAUD", "CO_MACSAUDE", "MACSAUDE"}),
    CIR_MACSUS: (
        {"CO_REGSAUD", "CO_MICRORREGIAO", "CO_MICRORR"},
        {"CO_MACSAUD", "CO_MACRORREGIONAL", "CO_MACRORR"},
    ),
    CIR_NAMES: ({"CO_REGSAUD", "REGSAUD"}, {"CO_STATUS"}, {"DS_NOME"}),
    MACSUS_NAMES: ({"CO_MACSAUD", "CO_MACSAUDE", "MACSAUD"}, {"CO_STATUS"}, {"DS_NOME"}),
}
"""The tables read and the accepted names of their first columns, which vary by release."""
FILE_NAMES = {"tb_macsaude": MACSUS_NAMES}
"""File names that differ from the table name (2024-04)."""

FALLBACK_ENCODINGS = {"2023-08": "latin-1", "2025-03": "cp850"}
"""For the names that are not UTF-8. A release that is not here must be UTF-8."""
GARBLED = {"2023-08": {"¬": "ª"}}
"""Characters already wrong in the bytes of the release ("5¬ MACRO" for "5ª MACRO")."""
ACTIVE = frozenset({"ATIVO", "S"})
"""``CO_STATUS`` of the row to use when a code has several names in one release."""
NAMED_LATER = {"2023-08": frozenset({"3209", "5106"})}
"""Macro-regions in use that the release leaves without a name: the next release gives it."""
STALE_PAIRS = frozenset({("2023-08", "43025")})
"""Health regions with an outdated macro-region in ``rl_regsaud_macsaud``: 43025 was left in
4305, where it has no municipality. A single leftover, not a second organization."""
LATE_MUNICIPALITIES = frozenset({"510183"})
"""Municipalities of ``dtb`` that older releases lack: Boa Esperança do Norte (MT) has existed
as a municipality since January 2025 and DATASUS lists it from the release of 2024-12 on."""
FEDERAL_DISTRICT, BRASILIA = "53", "530010"
STATE_CODES = re.compile(
    "AC|AL|AM|AP|BA|CE|DF|ES|GO|MA|MG|MS|MT|PA|PB|PE|PI|PR|RJ|RN|RO|RR|RS|SC|SE|SP|TO"
)


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""


class Lookup(Protocol):
    """What prepare needs from the spine and from ``dtb``."""

    def states(self) -> Mapping[str, str]:
        """The spine id of each state by its 2-digit IBGE code."""
        ...

    def municipalities(self) -> Mapping[str, str]:
        """The ``BR-MUN`` id of each current municipality by its first 6 digits."""
        ...


class MundiLookup:
    """The installed spine and ``dtb``, through the public core."""

    def states(self) -> Mapping[str, str]:
        import mundi

        return {
            rid.removeprefix("BR-MUN:")[:STATE_DIGITS]: state.id
            for state in mundi.regions(country="BR", admin_level=1)
            for rid in state.children().ids
        }

    def municipalities(self) -> Mapping[str, str]:
        import mundi

        ids = mundi.regions(country="BR", admin_level=2).ids
        found = {rid.removeprefix("BR-MUN:")[:MUN6_DIGITS]: rid for rid in ids}
        if len(found) != len(ids):
            raise PrepareError("two municipalities share their first 6 digits")
        return found


@dataclass(frozen=True)
class Archive:
    """The tables of one zip: ``rows`` maps a table to its rows, header included.

    Text that is not UTF-8 keeps its bytes as surrogate escapes. ``date`` is the newest
    modification date of the tables read.
    """

    date: dt.date
    rows: Mapping[str, Sequence[Sequence[str]]]


@dataclass(frozen=True)
class Dropped:
    """A source row that is not in the tables. ``row`` counts from 1, the header."""

    table: str
    row: int
    reason: str
    raw: str


@dataclass
class Release:
    """One release of the Base Territorial, with the codes of DATASUS.

    ``links`` maps each link relation to the region code of each 6-digit municipality, and
    ``names`` maps ``(prefix, code)`` to the name, for the regions with a municipality.
    """

    label: str
    date: dt.date
    links: dict[str, dict[str, str]] = field(default_factory=dict)
    names: dict[tuple[str, str], str] = field(default_factory=dict)
    dropped: list[Dropped] = field(default_factory=list)

    def regions(self, prefix: str) -> set[str]:
        """The codes of ``prefix`` with at least one municipality."""
        relation = CIR_RELATION if prefix == CIR else MACSUS_RELATION
        return set(self.links[relation].values())

    def overlaps(self) -> set[tuple[str, str]]:
        """The (health region, macro-region) pairs with a municipality in common."""
        macros = self.links[MACSUS_RELATION]
        return {
            (cir, macros[mun]) for mun, cir in self.links[CIR_RELATION].items() if mun in macros
        }


#
# READING
#


def read_archive(path: Path) -> Archive:
    """The tables of ``HEADERS`` from the zip of a release. Raises ``PrepareError``."""
    rows: dict[str, list[list[str]]] = {}
    dates: list[dt.date] = []
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            member = Path(info.filename)
            table = FILE_NAMES.get(member.stem, member.stem)
            if member.suffix != ".csv" or table not in HEADERS:
                continue
            if table in rows:
                raise PrepareError(f"{path.name} has {table} twice")
            text = archive.read(info).decode("utf-8-sig", "surrogateescape")
            separator = ";" if ";" in text.split("\n", 1)[0] else ","
            rows[table] = list(csv.reader(io.StringIO(text, newline=""), delimiter=separator))
            dates.append(dt.date(*info.date_time[:3]))
    if missing := sorted(set(HEADERS) - set(rows)):
        raise PrepareError(f"{path.name} has no table {missing}")
    return Archive(max(dates), rows)


def parse_release(
    archive: Archive,
    label: str,
    municipalities: Iterable[str],
    *,
    later: Release | None = None,
    current: bool = False,
) -> Release:
    """The links and names of one release.

    Args:
        archive: the tables of the release.
        label: the release, as in ``RELEASES``.
        municipalities: the 6-digit codes of the municipalities of ``dtb``.
        later: the next release, for the names of ``NAMED_LATER``.
        current: whether this is the last release, where every municipality must be linked.

    Raises:
        PrepareError: one of the rules of the module is broken.
    """
    parser = _Parser(archive, label, frozenset(municipalities))
    return parser.run(later, current)


class _Parser:
    """The steps of ``parse_release``; problems are collected and raised together."""

    def __init__(self, archive: Archive, label: str, municipalities: frozenset[str]) -> None:
        self.archive = archive
        self.municipalities = municipalities
        self.release = Release(label, archive.date)
        self.problems: list[str] = []

    def run(self, later: Release | None, current: bool) -> Release:
        self.check_headers()
        self.read_links(MUN_CIR, CIR_RELATION, CIR)
        self.read_links(MUN_MACSUS, MACSUS_RELATION, MACSUS)
        self.check_coverage(current)
        self.check_pairs()
        self.read_names(CIR_NAMES, CIR, later)
        self.read_names(MACSUS_NAMES, MACSUS, later)
        self.raise_problems()
        return self.release

    def raise_problems(self) -> None:
        if self.problems:
            shown = "\n".join(f"- {p}" for p in self.problems[:30])
            count = len(self.problems)
            raise PrepareError(f"{self.release.label}: {count} problem(s):\n{shown}")

    def check_headers(self) -> None:
        for table, accepted in HEADERS.items():
            header = self.archive.rows[table][0]
            found = [name.strip() for name in header[: len(accepted)]]
            if len(found) < len(accepted) or any(
                name not in names for name, names in zip(found, accepted, strict=True)
            ):
                self.problems.append(f"{table}: unexpected header {header}")
        self.raise_problems()

    def rows(self, table: str) -> Iterable[tuple[int, list[str]]]:
        for number, row in enumerate(self.archive.rows[table][1:], start=2):
            if any(cell.strip() for cell in row):
                yield number, [cell.strip() for cell in row]

    def drop(self, table: str, number: int, row: Sequence[str], reason: str) -> None:
        raw = ";".join(self.text(cell) for cell in row)
        self.release.dropped.append(Dropped(table, number, reason, raw))

    def text(self, cell: str) -> str:
        """``cell`` in NFC with single spaces, its encoding and known garbling repaired."""
        label = self.release.label
        if not cell.isascii():
            data = cell.encode("utf-8", "surrogateescape")
            try:
                cell = data.decode("utf-8")
            except UnicodeDecodeError:
                if label not in FALLBACK_ENCODINGS:
                    self.problems.append(f"{data!r} is not UTF-8")
                cell = data.decode(FALLBACK_ENCODINGS.get(label, "latin-1"))
        for wrong, right in GARBLED.get(label, {}).items():
            cell = cell.replace(wrong, right)
        return " ".join(unicodedata.normalize("NFC", cell).split())

    def read_links(self, table: str, relation: str, prefix: str) -> None:
        links = self.release.links.setdefault(relation, {})
        unknown: list[str] = []
        for number, row in self.rows(table):
            mun, code = row[0], row[1]
            if mun.endswith("0000"):
                self.drop(table, number, row, "placeholder")
            elif mun.startswith(FEDERAL_DISTRICT) and mun != BRASILIA:
                self.drop(table, number, row, "federal_district_area")
            elif mun not in self.municipalities:
                unknown.append(mun)
            elif not _is_code(code, prefix) or code[:STATE_DIGITS] != mun[:STATE_DIGITS]:
                self.problems.append(f"{table} line {number}: {mun} in the region {code!r}")
            elif links.setdefault(mun, code) != code:
                self.problems.append(f"{table}: {mun} has the regions {links[mun]} and {code}")
        if unknown:
            self.problems.append(
                f"{table}: {len(unknown)} code(s) that are not a municipality of dtb: {unknown[:5]}"
            )

    def check_coverage(self, current: bool) -> None:
        allowed = frozenset() if current else LATE_MUNICIPALITIES
        for relation, links in self.release.links.items():
            if missing := sorted(self.municipalities - links.keys() - allowed):
                self.problems.append(f"{relation}: municipalities without a region: {missing}")
        cir, macsus = self.release.links[CIR_RELATION], self.release.links[MACSUS_RELATION]
        if cir.keys() != macsus.keys():
            odd = sorted(cir.keys() ^ macsus.keys())
            self.problems.append(f"municipalities in one link table only: {odd}")

    def read_names(self, table: str, prefix: str, later: Release | None) -> None:
        in_use = self.release.regions(prefix)
        candidates: dict[str, list[tuple[int, list[str]]]] = defaultdict(list)
        for number, row in self.rows(table):
            if row[0] in in_use:
                candidates[row[0]].append((number, row))
            else:
                self.drop(table, number, row, _unused(row[0], prefix))
        for code in sorted(in_use):
            rows = candidates.get(code, [])
            if len(rows) > 1:
                for number, row in rows:
                    if row[1] not in ACTIVE:
                        self.drop(table, number, row, "superseded_name")
                rows = [(number, row) for number, row in rows if row[1] in ACTIVE]
            if len(rows) == 1:
                name = _without_state(self.text(rows[0][1][2]))
            elif not rows and later and code in NAMED_LATER.get(self.release.label, ()):
                name = later.names.get((prefix, code), "")
            else:
                self.problems.append(f"{table}: {code} is in use and has {len(rows)} names")
                continue
            if not name or "�" in name:
                self.problems.append(f"{table}: {code} has the name {name!r}")
            self.release.names[prefix, code] = name

    def check_pairs(self) -> None:
        """The table from health region to macro-region agrees with the municipality links."""
        regions, overlaps = self.release.regions(CIR), self.release.overlaps()
        declared: dict[str, set[str]] = defaultdict(set)
        for number, row in self.rows(CIR_MACSUS):
            cir, macsus = row[0], row[1]
            if cir in regions:
                declared[cir].add(macsus)
            if (cir, macsus) not in overlaps:
                reason = "stale_link" if cir in regions else _unused(cir, CIR)
                self.drop(CIR_MACSUS, number, row, reason)
        double = {
            cir: sorted(macros)
            for cir, macros in sorted(declared.items())
            if len(macros) > 1
            and any((cir, macsus) not in overlaps for macsus in macros)
            and (self.release.label, cir) not in STALE_PAIRS
        }
        if double:
            shown = dict(list(double.items())[:5])
            self.problems.append(
                f"partition_single_parent: {len(double)} health region(s) are declared in "
                f"macro-regions where they have no municipality: {shown}"
            )


def _is_code(code: str, prefix: str) -> bool:
    return len(code) == CODE_LENGTHS[prefix] and code.isascii() and code.isdigit()


def _unused(code: str, prefix: str) -> str:
    """Why a region code without municipalities is dropped.

    Placeholders are the codes with only zeros after the state and, for macro-regions, the
    "REGIAO NAO DEFINIDA" codes, which end in 90.
    """
    rest = code[STATE_DIGITS:]
    placeholder = not rest.strip("0") or (prefix == MACSUS and rest == "90")
    return "placeholder" if placeholder else "region_without_municipality"


def _without_state(name: str) -> str:
    """``name`` without the state that DATASUS appends since 2024-11 ("Guaxupé - MG").

    The state is the parent of the region, so a path has it already, and the addition is not
    a change of name.
    """
    head, separator, tail = name.rpartition(" - ")
    return head if separator and STATE_CODES.fullmatch(tail) else name


#
# DERIVING THE TABLES
#


@dataclass(frozen=True)
class ByMunicipalities:
    """A health region or macro-region is its set of municipalities, each in its own link table."""

    @property
    def relations(self) -> tuple[str, ...]:
        return ("default", CIR_RELATION, MACSUS_RELATION)

    def _identity(self, rid: str) -> Identity:
        if rid.startswith(f"{CIR}:"):
            return ByMembers(CIR_RELATION)
        if rid.startswith(f"{MACSUS}:"):
            return ByMembers(MACSUS_RELATION)
        return ByCode()

    def same_entity(self, rid: str, previous: View, current: View) -> bool:
        return self._identity(rid).same_entity(rid, previous, current)

    def describe(self, rid: str, previous: View, current: View) -> str:
        return self._identity(rid).describe(rid, previous, current)


def _frame(schema: TableSchema, rows: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
    """A frame with the exact schema dtypes (``_prov`` last) from row dicts."""
    listed = list(rows)
    data: dict[str, Any] = {}
    for spec in schema.storage_columns():
        values = [row.get(spec.name) for row in listed]
        if spec.dtype == "date":
            column = pd.to_datetime(pd.Series(values, dtype=object))
            data[spec.name] = column.astype("datetime64[s]")
        else:
            data[spec.name] = pd.Series(values, dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
    return pd.DataFrame(data)


def build_tables(
    release: Release,
    states: Mapping[str, str],
    municipalities: Mapping[str, str],
    schemas: Mapping[str, TableSchema],
    prov: int,
) -> Tables:
    """The tables of one release, as the release diff wants them.

    ``region`` also has the municipalities, because the diff records the change of parent of
    a region only when the table has it. ``prepare`` takes them out at the end: they belong to
    ``dtb``. Their id stands for their name, so the diff sees no rename.
    """
    regions: list[dict[str, Any]] = [
        {
            "id": f"{prefix}:{code}",
            "name": name,
            "type": REGION_TYPES[prefix],
            "country_id": "BR",
            "short_code": code,
            "_prov": prov,
        }
        for (prefix, code), name in release.names.items()
    ]
    edges: list[tuple[str, str, str]] = []
    for prefix, relation in ((CIR, CIR_RELATION), (MACSUS, MACSUS_RELATION)):
        for code in release.regions(prefix):
            edges.append((f"{prefix}:{code}", states[code[:STATE_DIGITS]], relation))
        for mun, code in release.links[relation].items():
            edges.append((municipalities[mun], f"{prefix}:{code}", relation))
    for cir, macsus in release.overlaps():
        edges.append((f"{CIR}:{cir}", f"{MACSUS}:{macsus}", OVERLAY))
    for mun in release.links[CIR_RELATION]:
        rid = municipalities[mun]
        regions.append({"id": rid, "name": rid, "country_id": "BR", "_prov": prov})
    return Tables(
        region=_frame(schemas["region"], regions),
        relation=_frame(
            schemas["relation"],
            ({"child": c, "parent": p, "relation": r, "_prov": prov} for c, p, r in edges),
        ),
        aliases=_frame(schemas["aliases"], []),
    )


def _distinct_names(region: pd.DataFrame, aliases: pd.DataFrame) -> pd.DataFrame:
    """The former names that differ from the current name, and from each other, in more than case
    or accents. The releases change those back and forth, and the name lookup of the core ignores
    them. Of several spellings of one former name the last one stays."""
    key = [(rid, name_key(alias)) for rid, alias in zip(aliases["id"], aliases["alias"])]
    current = {(rid, name_key(name)) for rid, name in zip(region["id"], region["name"])}
    last = {k: position for position, k in enumerate(key)}
    keep = [k not in current and last[k] == position for position, k in enumerate(key)]
    return aliases.loc[keep].reset_index(drop=True)


def _until(table: pd.DataFrame, date: dt.date) -> pd.DataFrame:
    """The curated rows in effect on ``date``; a row without a date always is."""
    effective = table["effective"]
    keep = effective.isna() | (effective <= pd.Timestamp(date))
    return table.loc[keep].reset_index(drop=True)


def _check_curated(table: pd.DataFrame, what: str, first: dt.date, last: dt.date) -> None:
    """Every dated row falls in a step of the replay, so the diff checks it there."""
    outside = table.loc[
        (table["effective"] <= pd.Timestamp(first)) | (table["effective"] > pd.Timestamp(last))
    ]
    if len(outside):
        raise PrepareError(
            f"{what}.csv: {sorted(outside['id'])} are not after {first} and up to {last}"
        )


def _dropped_rows(release: Release) -> pd.DataFrame:
    """The ``_mundi_dropped`` rows of one release; ``raw`` starts with the table of the row."""
    return _frame(
        DROPPED_SCHEMA,
        (
            {
                "source_id": source_id(release.label),
                "row": row.row,
                "reason": row.reason,
                "raw": f"{row.table}: {row.raw}",
            }
            for row in release.dropped
        ),
    )


def package_version(root: Path) -> str:
    with (root.parent / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def source_id(label: str) -> str:
    return f"base-territorial-{label}"


def load_inputs(entries: Mapping[str, SourceEntry], municipalities: Iterable[str]) -> list[Release]:
    """Fetch the sources into the cache and parse them, in the order of ``RELEASES``.

    Raises ``PrepareError`` or ``SourceError``.
    """
    if missing := sorted({source_id(label) for label in RELEASES} - set(entries)):
        raise PrepareError(f"susterr/sources.toml has no entry {missing}")
    releases: list[Release] = []
    later: Release | None = None
    for label in reversed(RELEASES):
        archive = read_archive(fetch(entries[source_id(label)], PROVIDER))
        later = parse_release(archive, label, municipalities, later=later, current=later is None)
        releases.insert(0, later)
    return releases


def prepare(root: Path, releases: Sequence[Release], lookup: Lookup) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` and ``_dropped`` included.

    ``releases`` is oldest first. ``_dropped`` has the rows of the last one only, which is the
    release that the tables carry; the others only date the changes. Raises ``PrepareError``.
    """
    states, municipalities = lookup.states(), lookup.municipalities()
    schemas = {n: load_schema(root / "schema" / f"{n}.schema.toml") for n in GENERATED}
    curated = {
        n: codec.read_table(load_schema(root / "curated" / f"{n}.schema.toml"), root / "curated")
        for n in ("ids", "changes")
    }
    dates = [release.date for release in releases]
    if dates != sorted(set(dates)):
        raise PrepareError(f"the releases are not in date order: {dates}")
    for what, table in curated.items():
        _check_curated(table, what, dates[0], dates[-1])

    tables = build_tables(releases[0], states, municipalities, schemas, 1)
    edge_changes = _frame(schemas["edge_changes"], [])
    version = package_version(root)
    for prov, (before, release) in enumerate(pairwise(releases), start=2):
        result = diff(
            Previous(
                region=tables.region,
                relation=tables.relation,
                aliases=tables.aliases,
                ids=_until(curated["ids"], before.date),
                edge_changes=edge_changes,
                changes=_until(curated["changes"], before.date),
                label=f"DATASUS {before.label}",
            ),
            build_tables(release, states, municipalities, schemas, prov),
            identity=ByMunicipalities(),
            ids=_until(curated["ids"], release.date),
            changes=_until(curated["changes"], release.date),
            release_date=release.date,
            version=version,
        )
        try:
            result.raise_for_failures()
        except DiffError as exc:
            raise PrepareError(f"{release.label}, released on {release.date}: {exc}") from exc
        aliases, edge_changes = result.aliases, result.edge_changes
        for table in (aliases, edge_changes):  # only the rows the diff wrote are NA
            table["_prov"] = table["_prov"].fillna(prov)
        tables = Tables(result.region, result.relation, aliases)

    own = tables.region["type"].notna()
    region = tables.region.loc[own].reset_index(drop=True)
    return {
        "region": region,
        "relation": tables.relation,
        "aliases": _distinct_names(region, tables.aliases),
        "edge_changes": edge_changes,
        "_dropped": _dropped_rows(releases[-1]),
        "_prov": _frame(
            PROV_SCHEMA,
            (
                {
                    "prov": n,
                    "source_id": source_id(release.label),
                    "ref": release.date.isoformat(),
                    "method": "observed",
                }
                for n, release in enumerate(releases, start=1)
            ),
        ),
    }


#
# DRIVER
#


def write(root: Path, frames: Mapping[str, pd.DataFrame], target: Path) -> list[Path]:
    """Write the generated tables with the codec; return the written paths."""
    written: list[Path] = []
    for name in sorted(frames):
        path = root / "schema" / f"{name}.schema.toml"
        schema = BOOKKEEPING.get(name) or load_schema(path)
        written += codec.write_table(frames[name], schema, target)
    return written


def _check(root: Path, frames: Mapping[str, pd.DataFrame]) -> int:
    with tempfile.TemporaryDirectory(prefix="mundi-susterr-check-") as scratch:
        stale = [
            fresh.name
            for fresh in write(root, frames, Path(scratch))
            if not (root / "data" / fresh.name).is_file()
            or (root / "data" / fresh.name).read_bytes() != fresh.read_bytes()
        ]
    if stale:
        print(f"prepare --check: out of date: {sorted(stale)}", file=sys.stderr)
        return 1
    print("prepare --check: susterr/data/ is up to date")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed susterr tables.")
    parser.add_argument("--check", action="store_true", help="fail if susterr/data/ would change")
    args = parser.parse_args(argv)
    lookup = MundiLookup()
    try:
        entries = {e.name: e for e in load_sources(ROOT / "sources.toml")}
        releases = load_inputs(entries, lookup.municipalities())
        frames = prepare(ROOT, releases, lookup)
        if args.check:
            return _check(ROOT, frames)
        write(ROOT, frames, ROOT / "data")
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
