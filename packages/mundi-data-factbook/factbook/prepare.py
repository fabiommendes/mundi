"""Prepare the committed ``factbook`` schemas and tables from the last edition of the World Factbook.

This is the maintainer step (ADR 0004, 0012, 0013); neither the hatch hook nor ``r2 check`` runs
it. The raw input is the entry of ``factbook/sources.toml``: a zip of the repository
``factbook.json`` at one commit, with one JSON profile per entity. It is fetched into the sources
cache (``MUNDI_CACHE_DIR``), read without extracting it, and never copied into git.

Four tables are edited by hand, in ``curated/``:

* ``profiles.csv``: the region of each profile, or the reason it has none. The codes of the
  profiles are GEC (former FIPS 10-4), not ISO;
* ``columns.csv``: the columns that are shipped, with unit and doc;
* ``texts.csv``: the texts that no form of a column accepts, each with its value;
* ``notes.csv``: every note of a field that feeds a numeric column, read and judged.

The readers of the texts are in ``factbook_parsers.py``. They are strict: a text that no form
accepts fails this step with the profile, the column and the text, unless ``texts.csv`` has the
text, whole, in a row. Nothing is dropped in silence and no number is taken out of a text that a
form does not match in full.

Outputs, in ``factbook/schema/`` and ``factbook/data/``:

* ``latest_<column>``, one table per numeric column: the most recent value of each region, not
  older than ``FIRST_RECENT``. ``_prov`` is per row, so each column has its own table;
* ``descriptions``: the text columns, as the source writes them, without HTML;
* ``_prov``, with one record per year, and ``_dropped``, with one row per profile without a region.

Rules, each of which fails the step when broken:

* every profile has a row in ``profiles.csv`` and every row has a profile, with the same folder
  and name; the region is a country, the World, or has a note that says why not; and the internet
  country code of the profile is the region, or the row has a note that says why not;
* a region with several profiles (``PS``, ``SJ``, ``UM``) has the sum of an additive column when
  every profile has a value of the same year, and nothing for any other column;
* every note on a field of a numeric column is in ``notes.csv``. A note that says the numbers
  cover a region that has its own value leaves the field out;
* a value older than ``FIRST_RECENT`` is left out. The numbers are the ones of the source.

Run it from the repository root::

    uv run python packages/mundi-data-factbook/factbook/prepare.py
    uv run python packages/mundi-data-factbook/factbook/prepare.py --check

``--check`` regenerates everything apart and fails when ``factbook/schema/`` or
``factbook/data/`` differs.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol

import factbook_parsers as parsers
import pandas as pd
from mundi_build import codec
from mundi_build.schema import DROPPED_SCHEMA, PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceError, fetch, load_sources

__all__ = [
    "ColumnRow",
    "Lookup",
    "MundiLookup",
    "Omission",
    "PrepareError",
    "Prepared",
    "Profile",
    "Release",
    "main",
    "prepare",
    "read_columns",
    "read_release",
    "render_schemas",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "factbook"
BOOKKEEPING = {"_prov": PROV_SCHEMA, "_dropped": DROPPED_SCHEMA}

SOURCE = "factbook-2026-01-22"
"""The entry of ``sources.toml``."""
EDITION = "2026-01-22"
"""Date of the commit: the last update of ``factbook.json`` before the Factbook ended."""
EDITION_PROV = 1
"""The ``_prov`` record of a value without a date. The one of a dated value is its year."""
MAX_AGE = 10
"""Years: a value is old when it is more than this many years before the edition."""
FIRST_RECENT = parsers.EDITION_YEAR - MAX_AGE

WORLD = "XX"
DESCRIPTIONS = "descriptions"

_MEMBER = re.compile(r"[^/]+/(?P<folder>[a-z][a-z-]*)/(?P<code>[a-z]{2})\.json")
_TLD = re.compile(r"\.([a-z]{2})")


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        shown = "\n".join(f"- {p}" for p in self.problems[:30])
        more = f"\n- ... and {len(self.problems) - 30} more" if len(self.problems) > 30 else ""
        super().__init__(f"{len(self.problems)} problem(s):\n{shown}{more}")


class Lookup(Protocol):
    """What prepare needs from the spine."""

    def is_country(self, rid: str, /) -> bool | None:
        """Whether the region is a country; ``None`` when there is no region ``rid``."""
        ...


class MundiLookup:
    """The installed spine, through the public core."""

    def is_country(self, rid: str, /) -> bool | None:
        import mundi
        from mundi.errors import UnknownRegion

        try:
            return mundi.region(rid).type == "country"
        except UnknownRegion:
            return None


@dataclass(frozen=True)
class Profile:
    """A profile of the source. ``row`` is its position in the order of the files, from 1."""

    code: str
    folder: str
    data: Mapping[str, Any]
    row: int

    @property
    def name(self) -> str | None:
        """The conventional short form of the name, or the long form; ``None`` if neither."""
        node = self.data.get("Government", {}).get("Country name", {})
        for key in ("conventional short form", "conventional long form"):
            leaf = node.get(key)
            text = leaf.get("text") if isinstance(leaf, dict) else None  # pyright: ignore[reportUnknownMemberType]
            if isinstance(text, str) and text.lower() != "none":
                return parsers.clean_text(text)
        return None

    @property
    def tld(self) -> str | None:
        """The country of the internet code, when the profile has just one."""
        leaf = self.data.get("Communications", {}).get("Internet country code")
        text = leaf.get("text") if isinstance(leaf, dict) else None  # pyright: ignore[reportUnknownMemberType]
        match = _TLD.fullmatch(text or "")
        return match[1].upper() if match else None


@dataclass(frozen=True)
class Release:
    """What prepare reads from the source."""

    profiles: Mapping[str, Profile]


@dataclass(frozen=True)
class _ProfileRow:
    """A row of ``profiles.csv``."""

    profile: str
    folder: str
    name: str
    id: str | None
    reason: str | None
    note: str | None


@dataclass(frozen=True)
class ColumnRow:
    """A row of ``columns.csv``."""

    column: str
    kind: str
    dtype: str
    unit: str | None
    additive: bool
    source: str
    doc: str


@dataclass(frozen=True)
class _TextRow:
    """A row of ``texts.csv``."""

    profile: str
    column: str
    raw: str
    value: str | None
    year: int | None
    why: str


@dataclass(frozen=True)
class _NoteRow:
    """A row of ``notes.csv``."""

    profile: str
    field: str
    note: str
    effect: str
    covers: str | None
    why: str | None


@dataclass(frozen=True)
class Omission:
    """A value of the source that is not in the tables, and why.

    ``reason`` is ``not_available`` (the source says it has none), ``older`` (before
    ``FIRST_RECENT``), ``note`` (the numbers cover another region that has its own value),
    ``several_profiles`` (a column that is not additive, in a region with several profiles) or
    ``incomplete`` (a sum that lacks a profile or mixes years).
    """

    region: str
    profile: str
    column: str
    reason: str
    year: int | None = None


@dataclass(frozen=True)
class Prepared:
    """The tables by committed name, ``_prov`` and ``_dropped`` included, and what was left out."""

    tables: Mapping[str, pd.DataFrame]
    omissions: Sequence[Omission]


#
# READING THE SOURCE
#


def read_release(path: Path) -> Release:
    """Read the profiles of the zip at ``path``; the ``meta`` folder is not a profile.

    Raises:
        PrepareError: a file is not JSON, or a profile is repeated.
    """
    found: dict[str, tuple[str, Mapping[str, Any]]] = {}
    problems: list[str] = []
    with zipfile.ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            match = _MEMBER.fullmatch(name)
            if not match or match["folder"] == "meta":
                continue
            try:
                data = json.loads(io.TextIOWrapper(archive.open(name), "utf-8").read())
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                problems.append(f"{name}: {exc}")
                continue
            if match["code"] in found:
                problems.append(f"{name}: the profile {match['code']} is repeated")
            found[match["code"]] = (match["folder"], data)
    if not found:
        problems.append("the source has no profile")
    if problems:
        raise PrepareError(problems)
    ordered = sorted(found, key=lambda code: (found[code][0], code))
    return Release(
        {
            code: Profile(code, found[code][0], found[code][1], row)
            for row, code in enumerate(ordered, start=1)
        }
    )


#
# THE CURATED TABLES
#


def _read_curated(root: Path, name: str, columns: Iterable[str]) -> Iterator[tuple[Any, ...]]:
    folder = root / "curated"
    table = codec.read_table(load_schema(folder / f"{name}.schema.toml"), folder)
    cells: Any = table[list(columns)].astype(object)
    return cells.where(cells.notna(), None).itertuples(index=False, name=None)


def read_columns(root: Path) -> list[ColumnRow]:
    """The rows of ``columns.csv``, in the order of the file."""
    return [
        ColumnRow(*row) for row in _read_curated(root, "columns", ColumnRow.__dataclass_fields__)
    ]


def _read_profiles(root: Path) -> dict[str, _ProfileRow]:
    rows = _read_curated(root, "profiles", _ProfileRow.__dataclass_fields__)
    return {row[0]: _ProfileRow(*row) for row in rows}


def _read_texts(root: Path) -> dict[tuple[str, str, str], _TextRow]:
    rows = _read_curated(root, "texts", _TextRow.__dataclass_fields__)
    return {(row[0], row[1], row[2]): _TextRow(*row) for row in rows}


def _read_notes(root: Path) -> dict[tuple[str, str, str], _NoteRow]:
    rows = _read_curated(root, "notes", _NoteRow.__dataclass_fields__)
    return {(row[0], row[1], row[2]): _NoteRow(*row) for row in rows}


def _check_columns(columns: Sequence[ColumnRow]) -> Iterator[str]:
    """What is wrong between ``columns.csv`` and the readers."""
    names = [row.column for row in columns]
    numbers, texts = parsers.NUMBER_COLUMNS, parsers.TEXT_COLUMNS
    for name in sorted(set(names) - numbers.keys() - texts.keys()):
        yield f"columns.csv: {name} has no reader in factbook_parsers.py"
    for name in sorted((numbers.keys() | texts.keys()) - set(names)):
        yield f"columns.csv: the reader of {name} has no row"
    for row in columns:
        where = f"columns.csv: {row.column}"
        if names.count(row.column) > 1:
            yield f"{where} is repeated"
        locator = numbers[row.column].locator if row.column in numbers else texts.get(row.column)
        if locator is None:
            continue
        expected = "number" if row.column in numbers else "text"
        if row.kind != expected:
            yield f"{where}: the reader makes a {expected}, not a {row.kind}"
        if row.source != locator.path:
            yield f"{where}: the reader looks at {locator.path!r}, not {row.source!r}"
        if row.kind == "number" and (row.unit is None or row.dtype == "string"):
            yield f"{where}: a number needs a unit and a number type"
        if row.kind == "text" and (row.unit is not None or row.dtype != "string" or row.additive):
            yield f"{where}: a text has no unit, is a string and is not additive"


def _check_profiles(
    rows: Mapping[str, _ProfileRow], release: Release, lookup: Lookup
) -> Iterator[str]:
    """What is wrong between ``profiles.csv``, the source and the spine."""
    profiles = release.profiles
    for code in sorted(profiles.keys() - rows.keys()):
        yield f"{code} ({profiles[code].name}) has no row in profiles.csv"
    for code in sorted(rows.keys() - profiles.keys()):
        yield f"profiles.csv: {code} is not a profile of the source"
    owners: dict[str, list[str]] = defaultdict(list)
    for code in sorted(rows.keys() & profiles.keys()):
        row, profile = rows[code], profiles[code]
        where = f"profiles.csv: {code} ({row.name})"
        if row.folder != profile.folder:
            yield f"{where}: the folder is {profile.folder!r}, not {row.folder!r}"
        if profile.name is not None and row.name != profile.name:
            yield f"{where}: the source has {profile.name!r}"
        if (row.id is None) == (row.reason is None):
            yield f"{where} needs either an id or a reason"
            continue
        if row.id is None:
            continue
        owners[row.id].append(code)
        yield from (f"{where}: {problem}" for problem in _check_region(row, profile, lookup))
    for rid, codes in sorted(owners.items()):
        if len(codes) > 1 and any(rows[code].note is None for code in codes):
            yield f"profiles.csv: {rid} has the profiles {codes}; each needs a note that says so"


def _check_region(row: _ProfileRow, profile: Profile, lookup: Lookup) -> Iterator[str]:
    assert row.id is not None
    if row.id != WORLD:
        is_country = lookup.is_country(row.id)
        if is_country is None:
            yield f"{row.id} is not a region of the spine"
        elif not is_country and row.note is None:
            yield f"{row.id} is not a country: a note must say why it is the region"
    tld = profile.tld
    if tld is not None and tld != row.id and row.note is None:
        yield f"the internet code of the profile is .{tld.lower()}, not {row.id}: a note must say why"


#
# NOTES
#


def _fields() -> dict[str, parsers.Locator]:
    """The fields that feed a numeric column, by ``section / field``."""
    return {
        f"{spec.locator.section} / {spec.locator.field}": spec.locator
        for spec in parsers.NUMBER_COLUMNS.values()
    }


def _note_of(profile: Profile, locator: parsers.Locator) -> str | None:
    node = profile.data.get(locator.section, {}).get(locator.field)
    note = node.get("note") if isinstance(node, dict) else None  # pyright: ignore[reportUnknownMemberType]
    return note if isinstance(note, str) else None


def _check_notes(
    notes: Mapping[tuple[str, str, str], _NoteRow],
    rows: Mapping[str, _ProfileRow],
    release: Release,
    lookup: Lookup,
) -> Iterator[str]:
    """What is wrong between ``notes.csv`` and the notes of the profiles that have a region."""
    seen: set[tuple[str, str, str]] = set()
    for code, profile in release.profiles.items():
        if code not in rows or rows[code].id is None:
            continue
        for field_name, locator in _fields().items():
            note = _note_of(profile, locator)
            if note is None:
                continue
            seen.add((code, field_name, note))
            if (code, field_name, note) not in notes:
                yield f"{code} ({profile.name}) / {field_name}: the note is not in notes.csv: {note!r}"
    for key in sorted(notes.keys() - seen):
        yield f"notes.csv: {key[0]} / {key[1]}: the note is not in the profile: {key[2]!r}"
    for key, row in sorted(notes.items()):
        for region in (row.covers or "").split():
            if lookup.is_country(region) is None:
                yield f"notes.csv: {key[0]} / {key[1]}: {region} is not a region of the spine"
        if row.effect == "leave_out" and row.covers is None:
            yield f"notes.csv: {key[0]} / {key[1]}: leave_out needs the regions it covers"


#
# THE SCHEMAS
#

_ID = {
    "name": "id",
    "dtype": "string",
    "nullable": False,
    "doc": "A country, or XX for the World; FR-CP for Clipperton Island.",
}
_TERRITORY = ('territory_basis = "as_reported"', 'overlap_basis = "listed"')


def _render(comment: str, options: Sequence[str], columns: Iterable[Mapping[str, Any]]) -> str:
    """The text of a schema file. A JSON string is also a TOML basic string."""
    lines = ["# Generated by factbook/prepare.py from curated/columns.csv: do not edit."]
    lines += [f"# {line}" for line in comment.splitlines()]
    lines += options
    for column in columns:
        lines += ["", "[[columns]]"]
        lines += (
            f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in column.items()
        )
    return "\n".join(lines) + "\n"


def render_schemas(columns: Sequence[ColumnRow]) -> dict[str, str]:
    """The text of each schema file, by table."""
    schemas: dict[str, str] = {}
    texts: list[Mapping[str, Any]] = []
    for row in columns:
        if row.kind == "text":
            doc = f"{row.doc} The text of the source without HTML. Source: {row.source}."
            texts.append({"name": row.column, "dtype": "string", "doc": doc})
            continue
        doc = (
            f"{row.doc} Most recent value since {FIRST_RECENT}: the year changes with the region "
            f"and mundi.provenance gives it. A value without a date has the date of the edition, "
            f"{EDITION}. Source: {row.source}."
        )
        spec = {"name": row.column, "dtype": row.dtype, "nullable": False, "unit": row.unit}
        schemas[f"latest_{row.column}"] = _render(
            f"The most recent value of {row.column} by region.",
            ('primary_key = ["id"]', "mixed_ref = true", *_TERRITORY),
            [_ID, {**spec, "doc": doc}],
        )
    schemas[DESCRIPTIONS] = _render(
        "The text columns, by region, as the source writes them. A region with several profiles\n"
        "has none. All values have the date of the edition.",
        ('primary_key = ["id"]', *_TERRITORY),
        [_ID, *texts],
    )
    return schemas


def _load_schemas(texts: Mapping[str, str]) -> dict[str, TableSchema]:
    with tempfile.TemporaryDirectory(prefix="mundi-factbook-schema-") as scratch:
        return {name: load_schema(path) for name, path in _write_texts(texts, Path(scratch))}


def _write_texts(texts: Mapping[str, str], folder: Path) -> list[tuple[str, Path]]:
    paths = [(name, folder / f"{name}.schema.toml") for name in sorted(texts)]
    for name, path in paths:
        path.write_text(texts[name], "utf-8")
    return paths


#
# DERIVING THE TABLES
#


def _frame(schema: TableSchema, rows: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
    """A frame with the exact schema dtypes (``_prov`` last) from row dicts."""
    listed = list(rows)
    return pd.DataFrame(
        {
            spec.name: pd.Series([row.get(spec.name) for row in listed], dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
            for spec in schema.storage_columns()
        }
    )


@dataclass(frozen=True)
class _Pick:
    """The value that a profile gives to a column. ``year`` is ``None`` without a date."""

    value: Decimal
    year: int | None

    @property
    def age_year(self) -> int:
        return self.year if self.year is not None else parsers.EDITION_YEAR


@dataclass
class _Work:
    """What the extraction collects."""

    problems: list[str] = field(default_factory=list[str])
    omissions: list[Omission] = field(default_factory=list[Omission])
    used_texts: set[tuple[str, str, str]] = field(default_factory=set[tuple[str, str, str]])


def _read_number(
    profile: Profile,
    column: str,
    texts: Mapping[tuple[str, str, str], _TextRow],
    work: _Work,
) -> tuple[_Pick | None, bool]:
    """The most recent value of the column in the profile, and whether the profile has a text."""
    where = f"{profile.code} ({profile.name}) / {column}"
    spec = parsers.NUMBER_COLUMNS[column]
    try:
        raws = parsers.locate(profile.data, spec.locator)
    except parsers.ParseError as exc:
        work.problems.append(f"{where}: {exc}")
        return None, False
    picks: list[_Pick] = []
    for raw in raws:
        key = (profile.code, column, raw.text)
        try:
            if key in texts:
                work.used_texts.add(key)
                reading = _curated_reading(column, texts[key], raw)
            else:
                reading = parsers.parse(column, raw)
        except (parsers.ParseError, InvalidOperation) as exc:
            work.problems.append(f"{where} ({raw.where}): {exc}")
            continue
        if reading.value is not None:
            picks.append(_Pick(reading.value, reading.year))
    if not picks:
        return None, bool(raws)
    best = max(pick.age_year for pick in picks)
    top = [pick for pick in picks if pick.age_year == best]
    if len(top) > 1 and len({pick.value for pick in top}) > 1:
        work.problems.append(f"{where}: two values for {best}")
    return top[0], True


def _curated_reading(column: str, row: _TextRow, raw: parsers.Raw) -> parsers.Reading:
    value = Decimal(row.value) if row.value is not None else None
    if raw.key_year is not None and row.year is not None and raw.key_year != row.year:
        raise parsers.ParseError(f"the key says {raw.key_year} and texts.csv {row.year}")
    reading = parsers.Reading(value, row.year if row.year is not None else raw.key_year)
    parsers.check_reading(column, reading, raw.text)
    return reading


def _value(dtype: str, value: Decimal) -> int | float:
    if dtype == "Int64":
        return int(value)
    return float(value)


def prepare(root: Path, release: Release, lookup: Lookup) -> Prepared:
    """The generated tables by committed name, ``_prov`` and ``_dropped`` included.

    Raises:
        PrepareError: one of the rules of the module is broken, or a text is not accepted.
    """
    columns = read_columns(root)
    rows, texts, notes = _read_profiles(root), _read_texts(root), _read_notes(root)
    problems = [
        *_check_columns(columns),
        *_check_profiles(rows, release, lookup),
        *_check_notes(notes, rows, release, lookup),
    ]
    if problems:
        raise PrepareError(problems)

    regions: dict[str, list[Profile]] = defaultdict(list)
    dropped: list[dict[str, Any]] = []
    for code, profile in release.profiles.items():
        rid = rows[code].id
        if rid is None:
            dropped.append(_dropped_row(profile, rows[code]))
        else:
            regions[rid].append(profile)

    work = _Work()
    latest: dict[str, list[dict[str, Any]]] = {c.column: [] for c in columns if c.kind == "number"}
    years: set[int] = set()
    for column in (c for c in columns if c.kind == "number"):
        for rid, members in sorted(regions.items()):
            pick = _region_pick(column, rid, members, texts, notes, work)
            if pick is None:
                continue
            prov = pick.year if pick.year is not None else EDITION_PROV
            years |= {pick.year} if pick.year is not None else set()
            latest[column.column].append(
                {"id": rid, column.column: _value(column.dtype, pick.value), "_prov": prov}
            )
    description_rows = _descriptions(columns, regions)
    unused = sorted(texts.keys() - work.used_texts)
    problems = [*work.problems]
    problems += (
        f"texts.csv: {p} / {c}: the text is not in the profile: {t!r}" for p, c, t in unused
    )
    if problems:
        raise PrepareError(problems)

    schemas = _load_schemas(render_schemas(columns))
    tables = {
        name: _frame(schemas[name], latest[name.removeprefix("latest_")])
        for name in schemas
        if name != DESCRIPTIONS
    }
    tables[DESCRIPTIONS] = _frame(schemas[DESCRIPTIONS], description_rows)
    prov = [{"prov": EDITION_PROV, "ref": EDITION, "method": "observed"}]
    prov += ({"prov": y, "ref": f"{y}-12-31", "method": "estimated"} for y in sorted(years))
    tables["_prov"] = _frame(PROV_SCHEMA, ({"source_id": SOURCE, **record} for record in prov))
    tables["_dropped"] = _frame(DROPPED_SCHEMA, dropped)
    return Prepared(tables, work.omissions)


def _region_pick(
    column: ColumnRow,
    rid: str,
    members: Sequence[Profile],
    texts: Mapping[tuple[str, str, str], _TextRow],
    notes: Mapping[tuple[str, str, str], _NoteRow],
    work: _Work,
) -> _Pick | None:
    """The value of a column for a region, or ``None`` with the reason in ``work``."""
    several = len(members) > 1
    if several and not column.additive:
        work.omissions += (
            Omission(rid, p.code, column.column, "several_profiles") for p in members
        )
        return None
    picks: list[_Pick | None] = []
    spec = parsers.NUMBER_COLUMNS[column.column]
    field_name = f"{spec.locator.section} / {spec.locator.field}"
    for profile in members:
        pick, found = _read_number(profile, column.column, texts, work)
        note = _note_of(profile, spec.locator)
        if pick is None:
            if found:
                work.omissions.append(Omission(rid, profile.code, column.column, "not_available"))
        elif note is not None and notes[profile.code, field_name, note].effect == "leave_out":
            work.omissions.append(Omission(rid, profile.code, column.column, "note", pick.year))
            pick = None
        elif pick.age_year < FIRST_RECENT:
            work.omissions.append(Omission(rid, profile.code, column.column, "older", pick.year))
            pick = None
        picks.append(pick)
    present = [pick for pick in picks if pick is not None]
    if not present:
        return None
    if not several:
        return present[0]
    if len(present) < len(picks) or len({pick.age_year for pick in present}) > 1:
        work.omissions += (Omission(rid, p.code, column.column, "incomplete") for p in members)
        return None
    return _Pick(sum((pick.value for pick in present), Decimal(0)), present[0].year)


def _descriptions(
    columns: Sequence[ColumnRow], regions: Mapping[str, Sequence[Profile]]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rid, members in sorted(regions.items()):
        if len(members) > 1:
            continue
        row: dict[str, Any] = {"id": rid, "_prov": EDITION_PROV}
        for column in (c for c in columns if c.kind == "text"):
            raws = parsers.locate(members[0].data, parsers.TEXT_COLUMNS[column.column])
            if raws and not parsers.is_not_available(raws[0].text):
                row[column.column] = parsers.clean_text(raws[0].text) or None
        if len(row) > 2:
            rows.append(row)
    return rows


def _dropped_row(profile: Profile, row: _ProfileRow) -> dict[str, Any]:
    return {
        "source_id": SOURCE,
        "row": profile.row,
        "reason": row.reason,
        "raw": f"profile={profile.code}; folder={profile.folder}; name={row.name}",
    }


#
# DRIVER
#


def write(root: Path, tables: Mapping[str, pd.DataFrame], target: Path) -> list[Path]:
    """Write ``schema/`` and ``data/`` in ``target``; return the paths, relative to it."""
    for folder in ("schema", "data"):
        (target / folder).mkdir(exist_ok=True)
    paths = dict(_write_texts(render_schemas(read_columns(root)), target / "schema"))
    written = list(paths.values())
    for name in sorted(tables):
        schema = BOOKKEEPING.get(name) or load_schema(paths[name])
        written += codec.write_table(tables[name], schema, target / "data")
    return [path.relative_to(target) for path in written]


def stale(root: Path, tables: Mapping[str, pd.DataFrame]) -> list[str]:
    """The committed files that differ from a fresh write, are missing or are unexpected."""
    committed = {
        path.relative_to(root): path.read_bytes()
        for pattern in ("schema/*.schema.toml", "data/*.csv")
        for path in root.glob(pattern)
    }
    with tempfile.TemporaryDirectory(prefix="mundi-factbook-check-") as scratch:
        target = Path(scratch)
        fresh = {path: (target / path).read_bytes() for path in write(root, tables, target)}
    return sorted(
        path.as_posix()
        for path in committed.keys() | fresh.keys()
        if committed.get(path) != fresh.get(path)
    )


def summary(prepared: Prepared) -> list[str]:
    """Lines that say what was left out, by reason and column."""
    count = Counter((o.reason, o.column) for o in prepared.omissions)
    lines = [f"left out ({reason}): {column} {n}" for (reason, column), n in sorted(count.items())]
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(
        description="Prepare the committed factbook schemas and tables."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if factbook/schema/ or factbook/data/ would change",
    )
    args = parser.parse_args(argv)
    try:
        entries = {entry.name: entry for entry in load_sources(ROOT / "sources.toml")}
        release = read_release(fetch(entries[SOURCE], PROVIDER))
        prepared = prepare(ROOT, release, MundiLookup())
        if not args.check:
            write(ROOT, prepared.tables, ROOT)
        # After a write, only a file of a table that no longer exists is out of date.
        different = stale(ROOT, prepared.tables)
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    if different:
        print(f"prepare: out of date: {different}", file=sys.stderr)
        return 1
    if args.check:
        print("prepare --check: factbook/schema/ and factbook/data/ are up to date")
        return 0
    for name in sorted(prepared.tables):
        print(f"{name}: {len(prepared.tables[name])} rows")
    print(*summary(prepared), sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
