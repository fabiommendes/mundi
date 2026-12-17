"""Prepare the committed ``hdr`` schemas and tables from the Human Development Report 2026.

This is the maintainer step (ADR 0004, 0012, 0014); neither the hatch hook nor ``r2 check`` runs
it. The raw inputs are two entries of ``hdr/sources.toml``, both ``kind = "manual"`` because the
server refuses a client without a browser User-Agent: the CSV of the composite indices, and the
Excel codebook that defines its columns. They are read from the sources cache
(``MUNDI_CACHE_DIR``) and never copied into git.

Two tables are edited by hand. ``curated/indicators.csv`` has the indicators that are shipped,
with their column names, units and docs. ``curated/entities.csv`` has the region of each entity
of the source, or the reason it has none.

Outputs, in ``hdr/schema/`` and ``hdr/data/``:

* ``series``: every value of the source by region and year, without the empty rows;
* ``latest_<column>``: the most recent value of one indicator by region, not older than
  ``FIRST_RECENT``. ``_prov`` is per row, so each indicator has its own table;
* ``ranking``: ``hdi_rank`` and ``hdi_group`` of 2025, which the source gives for that year only;
* ``_prov``, with one record per year, and ``_dropped``, with one row per entity without a region.

Rules, each of which fails the step when broken:

* every column of the source is a shipped indicator, a column in ``NOT_SHIPPED`` with its reason,
  or one that ``prepare`` reads; each one is in the codebook;
* every shipped indicator is a column of the source with the full name of ``indicators.csv`` in
  the codebook, the years of the codebook, and a value in ``LAST_YEAR``;
* every entity has a row in ``entities.csv`` and every row has an entity, with the same name;
* the id is the region of the ISO alpha-3 code, or the row has a note that says why it is another
  one; it is a country or the World, and no two entities share it. A code with a dot is a group
  of the report: the World, or an aggregate that is dropped;
* the rank and the group of 2025 come together, only with an HDI value of 2025, the group is the
  one of the limits of the report and the rank does not fall as the value rises.

The numbers are the ones of the source: nothing is rounded, computed or filled.

Run it from the repository root::

    uv run python packages/mundi-data-un/hdr/prepare.py
    uv run python packages/mundi-data-un/hdr/prepare.py --check

``--check`` regenerates everything apart and fails when ``hdr/schema/`` or ``hdr/data/`` differs.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
import tempfile
import zipfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any, Protocol
from xml.etree.ElementTree import Element, fromstring

import pandas as pd
from mundi_build import codec
from mundi_build.schema import DROPPED_SCHEMA, PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceError, fetch, load_sources

__all__ = [
    "Entity",
    "Indicator",
    "Lookup",
    "MundiLookup",
    "PrepareError",
    "Release",
    "main",
    "prepare",
    "read_codebook",
    "read_indicators",
    "read_release",
    "render_schemas",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "hdr"
BOOKKEEPING = {"_prov": PROV_SCHEMA, "_dropped": DROPPED_SCHEMA}

SOURCE = "hdr-2026"
CODEBOOK = "hdr-2026-codebook"
"""The entries of ``sources.toml``: the data, and the codebook that defines its columns."""
FIRST_YEAR, LAST_YEAR = 1990, 2025
"""The years of the source. ``LAST_YEAR`` is the last one with a value of every shipped indicator."""
MAX_AGE = 10
"""Years, ``LAST_YEAR`` included, in which a value still counts as the most recent one."""
FIRST_RECENT = LAST_YEAR - MAX_AGE + 1

WORLD = "XX"
GROUP_SEPARATOR = "."
"""The codes of the groups of the report have a dot, as in ``ZZK.WORLD``; a country has none."""

HDI_GROUPS = {"Very High": "very_high", "High": "high", "Medium": "medium", "Low": "low"}
"""``hdicode`` in the source and the level of ``hdi_group``, in the order of the source: the one
of the groups ``ZZA.VHHD`` to ``ZZD.LHD`` and of the tables of the report, from the highest."""
HDI_LIMITS = {"very_high": 0.8, "high": 0.7, "medium": 0.55, "low": 0.0}
"""The lowest HDI of each group, from the technical notes of the report."""

READ_COLUMNS = ("iso3", "country", "hdicode", "hdi_rank_2025")
"""The columns that ``prepare`` reads without shipping them as indicators."""
NOT_SHIPPED = {
    "region": "the region of UNDP, which no region of mundi has",
    "gdi_group_2025": "a group of the Gender Development Index, 1 to 5; only the index is shipped",
    "gii_rank_2025": "the rank of the Gender Inequality Index; only the index is shipped",
    "rankdiff_hdi_phdi_2025": "a difference of ranks, which anyone can compute",
    **dict.fromkeys(
        ("le_f", "eys_f", "mys_f", "gni_pc_f", "le_m", "eys_m", "mys_m", "gni_pc_m"),
        "a component of the HDI of one sex; only the HDI of each sex is shipped",
    ),
    **dict.fromkeys(
        ("coef_ineq", "loss", "ineq_le", "ineq_edu", "ineq_inc"),
        "a component of the inequality-adjusted HDI; only the index is shipped",
    ),
    **dict.fromkeys(
        ("mmr", "abr", "se_f", "se_m", "pr_f", "pr_m", "lfpr_f", "lfpr_m"),
        "an input of the Gender Inequality Index that other providers have",
    ),
    "diff_hdi_phdi": "a difference of indices, which anyone can compute",
    "co2_prod": "an emissions figure copied from elsewhere (ADR 0014)",
    "mf": "the material footprint, copied from elsewhere (ADR 0014)",
    "pop_total": "the population, copied from elsewhere (ADR 0014)",
}
"""Columns of the source, or the short names of their ``<name>_<year>`` columns, that are not
shipped, each with the reason. A column of the source that is in neither this table nor
``indicators.csv`` fails the step."""

_YEAR = re.compile(r"^(.+)_(\d{4})$")


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""


class Lookup(Protocol):
    """What prepare needs from the spine."""

    def resolve(self, code: str, /) -> str | None:
        """The region of an ISO alpha-3 code; ``None`` when there is none."""
        ...

    def is_country(self, rid: str, /) -> bool | None:
        """Whether the region is a country; ``None`` when there is no region ``rid``."""
        ...


class MundiLookup:
    """The installed spine, through the public core."""

    def resolve(self, code: str, /) -> str | None:
        import mundi
        from mundi.errors import UnknownRegion

        try:
            return mundi.code(code)
        except UnknownRegion:
            return None

    def is_country(self, rid: str, /) -> bool | None:
        import mundi
        from mundi.errors import UnknownRegion

        try:
            return mundi.region(rid).type == "country"
        except UnknownRegion:
            return None


@dataclass(frozen=True)
class Indicator:
    """A row of ``indicators.csv``."""

    column: str
    code: str
    indicator: str
    unit: str
    doc: str


@dataclass(frozen=True)
class _Row:
    """A row of ``entities.csv``."""

    code: str
    name: str
    id: str | None
    reason: str | None
    note: str | None


@dataclass(frozen=True)
class Entity:
    """A row of the source. ``row`` is its line in the file, from 1 for the header.

    ``group`` is ``hdicode`` and ``rank`` is ``hdi_rank_2025``; both are ``None`` when empty.
    """

    code: str
    name: str
    row: int
    group: str | None = None
    rank: int | None = None


@dataclass(frozen=True)
class Release:
    """What prepare reads from the data file.

    ``columns`` is the header and ``values`` has, by entity code and short name of an
    indicator, the values of the shipped indicators by year.
    """

    columns: Sequence[str]
    entities: Sequence[Entity]
    values: Mapping[tuple[str, str], Mapping[int, float]] = field(default_factory=dict)


#
# READING THE SOURCE
#


def read_release(path: Path, codes: Iterable[str], encoding: str) -> Release:
    """Read the CSV at ``path``, with the values of the indicators ``codes`` only.

    Raises:
        PrepareError: the file does not have the expected layout, or repeats a row.
    """
    try:
        text = path.read_bytes().decode(encoding)
    except UnicodeDecodeError as exc:
        raise PrepareError(f"{path.name} is not {encoding}: {exc}") from None
    reader = csv.reader(io.StringIO(text, newline=""))
    columns = next(reader, [])
    if len(set(columns)) != len(columns):
        raise PrepareError(f"the header repeats a column: {sorted(columns)}")
    missing = [name for name in READ_COLUMNS if name not in columns]
    if missing:
        raise PrepareError(f"the source has no column {missing}")
    wanted = set(codes)
    shipped: dict[str, list[tuple[int, int]]] = {}
    for position, name in enumerate(columns):
        match = _YEAR.match(name)
        if match and match[1] in wanted:
            shipped.setdefault(match[1], []).append((position, int(match[2])))
    entities: list[Entity] = []
    values: dict[tuple[str, str], dict[int, float]] = {}
    seen: set[str] = set()
    for fields in reader:
        if len(fields) != len(columns):
            raise PrepareError(f"line {reader.line_num}: {len(fields)} fields, not {len(columns)}")
        row = dict(zip(columns, fields, strict=True))
        code = row["iso3"]
        if not code or code in seen:
            raise PrepareError(f"line {reader.line_num}: iso3 is empty or repeated: {code!r}")
        seen.add(code)
        entities.append(
            Entity(code, row["country"], reader.line_num, *_group_and_rank(row, reader.line_num))
        )
        for indicator, cells in shipped.items():
            found = {year: _number(fields[at], code, indicator) for at, year in cells if fields[at]}
            if found:
                values[code, indicator] = found
    return Release(columns, entities, values)


def _group_and_rank(row: Mapping[str, str], line: int) -> tuple[str | None, int | None]:
    rank = row["hdi_rank_2025"]
    if rank and not rank.isdigit():
        raise PrepareError(f"line {line}: hdi_rank_2025 is not a whole number: {rank!r}")
    return row["hdicode"] or None, int(rank) if rank else None


def _number(text: str, code: str, indicator: str) -> float:
    try:
        return float(text)
    except ValueError:
        raise PrepareError(
            f"{code} {indicator} has a value that is not a number: {text!r}"
        ) from None


@dataclass(frozen=True)
class _Definition:
    """A row of the codebook: ``years`` is its Time series, as the source writes it."""

    name: str
    years: str


_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_SHEET = "codebook"


def read_codebook(path: Path) -> dict[str, _Definition]:
    """The codebook of the Excel file at ``path``: the definition of each short name, in lower case.

    Raises:
        PrepareError: the file does not have the expected layout, or repeats a short name.
    """
    with zipfile.ZipFile(path) as book:
        targets = {
            rel.get("Id"): rel.get("Target", "")
            for rel in fromstring(book.read("xl/_rels/workbook.xml.rels"))
        }
        parts = {
            sheet.get("name"): "xl/" + targets[sheet.get(_REL)].removeprefix("/xl/")
            for sheet in fromstring(book.read("xl/workbook.xml")).iter(f"{_MAIN}sheet")
        }
        if _SHEET not in parts:
            raise PrepareError(f"the codebook has no sheet {_SHEET!r}")
        strings = [
            "".join(text.text or "" for text in item.iter(f"{_MAIN}t"))
            for item in fromstring(book.read("xl/sharedStrings.xml")).iter(f"{_MAIN}si")
        ]
        sheet = fromstring(book.read(parts[_SHEET]))
    rows = [dict(_cells(row, strings)) for row in sheet.iter(f"{_MAIN}row")]
    if not rows or [rows[0].get(n) for n in range(3)] != ["Full name", "Short name", "Time series"]:
        raise PrepareError("the codebook does not start with Full name, Short name, Time series")
    book_rows: dict[str, _Definition] = {}
    for cells in rows[1:]:
        if 1 in cells:
            short = cells[1].casefold()
            if short in book_rows:
                raise PrepareError(f"the codebook repeats {cells[1]!r}")
            book_rows[short] = _Definition(cells.get(0, ""), cells.get(2, ""))
    return book_rows


def _cells(row: Element, strings: Sequence[str]) -> Iterator[tuple[int, str]]:
    """The text of the cells of a row of the codebook, by column from 0."""
    for cell in row.iter(f"{_MAIN}c"):
        value = cell.find(f"{_MAIN}v")
        if value is not None and value.text is not None:
            position = _column(cell.get("r", ""))
            yield position, strings[int(value.text)] if cell.get("t") == "s" else value.text


def _column(reference: str) -> int:
    """The position of the column of ``"AB12"``, from 0."""
    position = 0
    for letter in reference.rstrip("0123456789"):
        position = position * 26 + ord(letter) - ord("A") + 1
    return position - 1


#
# THE CURATED TABLES
#


def _read_curated(root: Path, name: str, columns: Iterable[str]) -> Iterator[tuple[Any, ...]]:
    folder = root / "curated"
    table = codec.read_table(load_schema(folder / f"{name}.schema.toml"), folder)
    cells: Any = table[list(columns)].astype(object)
    return cells.where(cells.notna(), None).itertuples(index=False, name=None)


def read_indicators(root: Path) -> list[Indicator]:
    """The rows of ``indicators.csv``, in the order of the columns."""
    rows = _read_curated(root, "indicators", Indicator.__dataclass_fields__)
    return [Indicator(*row) for row in rows]


def _read_entities(root: Path) -> dict[str, _Row]:
    rows = _read_curated(root, "entities", _Row.__dataclass_fields__)
    return {row[0]: _Row(*row) for row in rows}


def _family(column: str) -> str:
    """The short name of a column: ``hdi_2025`` is ``hdi`` and ``hdi_rank_2025`` is ``hdi_rank``."""
    match = _YEAR.match(column)
    return match[1] if match else column


def _years(columns: Sequence[str]) -> dict[str, list[int]]:
    """The years of each ``<name>_<year>`` column."""
    found: dict[str, list[int]] = {}
    for column in columns:
        match = _YEAR.match(column)
        if match:
            found.setdefault(match[1], []).append(int(match[2]))
    return found


def _check_columns(
    indicators: Sequence[Indicator],
    release: Release,
    codebook: Mapping[str, _Definition],
) -> Iterator[str]:
    """What is wrong between the columns of the source, ``indicators.csv`` and the codebook."""
    codes = [row.code for row in indicators]
    for code in sorted({code for code in codes if codes.count(code) > 1}):
        yield f"indicators.csv: {code} is the code of two columns"
    known = {*codes, *READ_COLUMNS, *NOT_SHIPPED}
    years = _years(release.columns)
    for column in release.columns:
        if column not in known and _family(column) not in known:
            yield f"the source has the column {column!r}, which is not shipped nor excused"
        if _family(column).casefold() not in codebook:
            yield f"the source has the column {column!r}, which is not in the codebook"
    for name, found in sorted(years.items()):
        wanted = list(range(found[0], LAST_YEAR + 1))
        if found != wanted or found[0] < FIRST_YEAR:
            yield f"the years of {name} are {found[0]} to {found[-1]}, not up to {LAST_YEAR}"
    for row in indicators:
        where = f"indicators.csv: {row.column} ({row.code})"
        if row.code not in years:
            yield f"{where} is not a column of the source"
            continue
        definition = codebook.get(row.code.casefold())
        if definition is None:
            continue
        if definition.name != row.indicator:
            yield (
                f"{where}: the indicator is {row.indicator!r} and the codebook has "
                f"{definition.name!r}"
            )
        if definition.years != f"{years[row.code][0]}-{LAST_YEAR}":
            yield f"{where}: the codebook has the years {definition.years!r}"
    present = {*release.columns, *map(_family, release.columns)}
    for name in sorted(set(NOT_SHIPPED) - present):
        yield f"NOT_SHIPPED: {name} is not a column of the source"
    for name in sorted(set(NOT_SHIPPED) & set(codes)):
        yield f"{name} is both shipped and in NOT_SHIPPED"


def _check_values(indicators: Sequence[Indicator], release: Release) -> Iterator[str]:
    for (entity, code), values in release.values.items():
        if not all(map(math.isfinite, values.values())):
            yield f"{entity} {code} has a value that is not a number"
        if min(values) < FIRST_YEAR or max(values) > LAST_YEAR:
            yield f"{entity} {code} has a value outside {FIRST_YEAR} to {LAST_YEAR}"
    for row in indicators:
        last = {
            year
            for (_, code), values in release.values.items()
            if code == row.code
            for year in values
        }
        if not last or max(last) != LAST_YEAR:
            yield f"indicators.csv: {row.column} ({row.code}) has no value in {LAST_YEAR}"


def _check_entities(
    entities: Mapping[str, _Row], release: Release, lookup: Lookup
) -> Iterator[str]:
    """What is wrong between ``entities.csv`` and the source."""
    found = {entity.code: entity for entity in release.entities}
    for code in sorted(found.keys() - entities.keys()):
        yield f"{code} ({found[code].name}) has no row in entities.csv"
    for code in sorted(entities.keys() - found.keys()):
        yield f"entities.csv: {code} is not an entity of the source"
    owner: dict[str, str] = {}
    for code in sorted(entities.keys() & found.keys()):
        row = entities[code]
        where = f"entities.csv: {code} ({row.name})"
        if row.name != found[code].name:
            yield f"{where}: the source has {found[code].name!r}"
        yield from (f"{where}: {problem}" for problem in _check_region(row, lookup))
        if row.id is not None and owner.setdefault(row.id, code) != code:
            yield f"{where}: {row.id} is also the id of {owner[row.id]}"


def _check_region(row: _Row, lookup: Lookup) -> Iterator[str]:
    if (row.id is None) == (row.reason is None):
        yield "needs either an id or a reason"
        return
    group = GROUP_SEPARATOR in row.code
    if row.reason is not None:
        if not group:
            yield "is a country code, not a group of the report"
        return
    if group:
        if row.id != WORLD or row.note is None:
            yield f"is a group of the report: only the World can have an id ({WORLD}), with a note"
        return
    if row.id != lookup.resolve(row.code) and row.note is None:
        yield f"{row.code} is {lookup.resolve(row.code)}, not {row.id}: a note must say why"
    if lookup.is_country(str(row.id)) is not True:
        yield f"{row.id} is not a country of the spine"


def _check_ranking(release: Release, entities: Mapping[str, _Row]) -> Iterator[str]:
    """The rank and the group of 2025 against each other and against the HDI of 2025."""
    ranked: list[tuple[float, int]] = []
    for entity in release.entities:
        where = f"{entity.code} ({entity.name})"
        hdi = release.values.get((entity.code, "hdi"), {}).get(LAST_YEAR)
        if (entity.group is None) != (entity.rank is None):
            yield f"{where} has only one of hdicode and hdi_rank_2025"
        if entity.rank is None or entity.group is None:
            continue
        row = entities.get(entity.code)
        if row is not None and row.id is None:
            yield f"{where} is dropped and has a rank"
        if entity.group not in HDI_GROUPS:
            yield f"{where}: unknown hdicode {entity.group!r}"
        elif hdi is None:
            yield f"{where} has a rank and no HDI in {LAST_YEAR}"
        elif math.isfinite(hdi):
            level = HDI_GROUPS[entity.group]
            above = [name for name, limit in HDI_LIMITS.items() if hdi >= limit]
            if level != above[0]:
                yield f"{where}: HDI {hdi} is {above[0]}, the source says {level}"
            ranked.append((hdi, entity.rank))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]))
    for (_, first), (_, second) in pairwise(ranked):
        if second < first:
            yield f"hdi_rank_2025 {second} has a lower HDI than a country with rank {first}"
            break


#
# THE SCHEMAS
#


def _render(comment: str, options: Sequence[str], columns: Iterable[Mapping[str, Any]]) -> str:
    """The text of a schema file. A JSON string is also a TOML basic string."""
    lines = ["# Generated by hdr/prepare.py from curated/indicators.csv: do not edit."]
    lines += [f"# {line}" for line in comment.splitlines()]
    lines += options
    for column in columns:
        lines += ["", "[[columns]]"]
        lines += (
            f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in column.items()
        )
    return "\n".join(lines) + "\n"


_ID = {
    "name": "id",
    "dtype": "string",
    "nullable": False,
    "doc": "A country, or XX for the World.",
}
_YEAR_COLUMN = {
    "name": "year",
    "dtype": "Int64",
    "nullable": False,
    "doc": "Year of the values, as the source assigns them.",
}
_TERRITORY = ('territory_basis = "as_reported"', 'overlap_basis = "listed"')


def render_schemas(indicators: Sequence[Indicator]) -> dict[str, str]:
    """The text of each schema file, by table."""
    schemas = {
        "series": _render(
            "Every value of the source by region and year. A year without any value has no row.\n"
            "The territory of a country follows UNDP and the producers of its inputs. Hong Kong\n"
            "(SAR) is apart from China and Macao is not in the source. Kosovo is not in the source\n"
            "either, and Table 1 of the report of 2026 has no note on Serbia, which the annexes up\n"
            "to 2018 marked as including Kosovo. No value is on both sides of that overlap, and\n"
            "overlap_basis says that the countries are those that the source lists.",
            ('universe = "historic"', 'primary_key = ["id", "year"]', *_TERRITORY),
            [
                _ID,
                _YEAR_COLUMN,
                *(
                    _value_column(row, f"{row.doc} HDR {row.code}.", nullable=True)
                    for row in indicators
                ),
            ],
        ),
        "ranking": _render(
            f"The rank and the group of the HDI of {LAST_YEAR}, as the source gives them. Only the\n"
            f"countries with an HDI value in {LAST_YEAR} have them.",
            ('primary_key = ["id"]', *_TERRITORY),
            [
                {**_ID, "doc": "A country."},
                {
                    "name": "hdi_rank",
                    "dtype": "Int64",
                    "nullable": False,
                    "unit": "rank, 1 is the highest HDI",
                    "doc": f"Position by the Human Development Index of {LAST_YEAR}. Countries "
                    "with the same value share a rank and the next ranks are skipped. HDR "
                    "hdi_rank_2025.",
                },
                {
                    "name": "hdi_group",
                    "dtype": "category",
                    "nullable": False,
                    "doc": f"Human development group of {LAST_YEAR}, by the HDI: very high from "
                    f"{HDI_LIMITS['very_high']:.3f}, high from {HDI_LIMITS['high']:.3f}, medium "
                    f"from {HDI_LIMITS['medium']:.3f} and low below it. The levels run from "
                    "the highest to the lowest group, as the source lists them. HDR hdicode.",
                    "levels": list(HDI_GROUPS.values()),
                },
            ],
        ),
    }
    for row in indicators:
        doc = (
            f"{row.doc} Most recent value, from {FIRST_RECENT} on: its year can change with the "
            f"country and mundi.provenance gives it. HDR {row.code}."
        )
        schemas[f"latest_{row.column}"] = _render(
            f"The most recent value of {row.code} by region, from the table series.",
            ('primary_key = ["id"]', "mixed_ref = true", *_TERRITORY),
            [_ID, _value_column(row, doc, nullable=False)],
        )
    return schemas


def _value_column(row: Indicator, doc: str, *, nullable: bool) -> dict[str, Any]:
    spec: dict[str, Any] = {"name": row.column, "dtype": "Float64"}
    if not nullable:
        spec["nullable"] = False
    return {**spec, "unit": row.unit, "doc": doc}


def _load_schemas(texts: Mapping[str, str]) -> dict[str, TableSchema]:
    with tempfile.TemporaryDirectory(prefix="mundi-hdr-schema-") as scratch:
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


def prepare(
    root: Path, release: Release, codebook: Mapping[str, _Definition], lookup: Lookup
) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` and ``_dropped`` included.

    Raises:
        PrepareError: one of the rules of the module is broken.
    """
    indicators, entities = read_indicators(root), _read_entities(root)
    _raise(
        [
            *_check_columns(indicators, release, codebook),
            *_check_values(indicators, release),
            *_check_entities(entities, release, lookup),
            *_check_ranking(release, entities),
        ]
    )

    series: list[dict[str, Any]] = []
    latest: dict[str, list[dict[str, Any]]] = {row.column: [] for row in indicators}
    ranking: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for entity in release.entities:
        rid = entities[entity.code].id
        if rid is None:
            dropped.append(_dropped_row(entity, str(entities[entity.code].reason)))
            continue
        years: dict[int, dict[str, Any]] = {}
        for row in indicators:
            values = release.values.get((entity.code, row.code), {})
            for year, value in values.items():
                years.setdefault(year, {})[row.column] = value
            last = max(values, default=FIRST_YEAR)
            if last >= FIRST_RECENT:
                latest[row.column].append({"id": rid, row.column: values[last], "_prov": last})
        series += (
            {"id": rid, "year": year, **cells, "_prov": year} for year, cells in years.items()
        )
        if entity.rank is not None and entity.group is not None:
            group = HDI_GROUPS[entity.group]
            ranking.append(
                {"id": rid, "hdi_rank": entity.rank, "hdi_group": group, "_prov": LAST_YEAR}
            )

    # Only the year of `ref` has a meaning. The source mixes reported figures and estimates and
    # does not say which is which, hence one method.
    prov = (
        {"prov": year, "ref": f"{year}-12-31", "method": "estimated"}
        for year in sorted({row["year"] for row in series})
    )
    rows = {"series": series, "ranking": ranking}
    rows.update({f"latest_{column}": values for column, values in latest.items()})
    schemas = _load_schemas(render_schemas(indicators))
    return {
        **{name: _frame(schemas[name], rows[name]) for name in schemas},
        "_dropped": _frame(DROPPED_SCHEMA, dropped),
        "_prov": _frame(PROV_SCHEMA, ({"source_id": SOURCE, **record} for record in prov)),
    }


def _dropped_row(entity: Entity, reason: str) -> dict[str, Any]:
    return {
        "source_id": SOURCE,
        "row": entity.row,
        "reason": reason,
        "raw": f"iso3={entity.code}; country={entity.name}",
    }


def _raise(problems: Sequence[str]) -> None:
    if problems:
        shown = "\n".join(f"- {p}" for p in problems[:30])
        raise PrepareError(f"{len(problems)} problem(s):\n{shown}")


#
# DRIVER
#


def write(root: Path, frames: Mapping[str, pd.DataFrame], target: Path) -> list[Path]:
    """Write ``schema/`` and ``data/`` in ``target``; return the paths, relative to it."""
    for folder in ("schema", "data"):
        (target / folder).mkdir(exist_ok=True)
    paths = dict(_write_texts(render_schemas(read_indicators(root)), target / "schema"))
    written = list(paths.values())
    for name in sorted(frames):
        schema = BOOKKEEPING.get(name) or load_schema(paths[name])
        written += codec.write_table(frames[name], schema, target / "data")
    return [path.relative_to(target) for path in written]


def stale(root: Path, frames: Mapping[str, pd.DataFrame]) -> list[str]:
    """The committed files that differ from a fresh write, are missing or are unexpected."""
    committed = {
        path.relative_to(root): path.read_bytes()
        for pattern in ("schema/*.schema.toml", "data/*.csv")
        for path in root.glob(pattern)
    }
    with tempfile.TemporaryDirectory(prefix="mundi-hdr-check-") as scratch:
        target = Path(scratch)
        fresh = {path: (target / path).read_bytes() for path in write(root, frames, target)}
    return sorted(
        path.as_posix()
        for path in committed.keys() | fresh.keys()
        if committed.get(path) != fresh.get(path)
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed hdr schemas and tables.")
    parser.add_argument(
        "--check", action="store_true", help="fail if hdr/schema/ or hdr/data/ would change"
    )
    args = parser.parse_args(argv)
    try:
        entries = {entry.name: entry for entry in load_sources(ROOT / "sources.toml")}
        codes = [row.code for row in read_indicators(ROOT)]
        data = entries[SOURCE]
        release = read_release(fetch(data, PROVIDER), codes, data.encoding or "utf-8")
        codebook = read_codebook(fetch(entries[CODEBOOK], PROVIDER))
        frames = prepare(ROOT, release, codebook, MundiLookup())
        if not args.check:
            write(ROOT, frames, ROOT)
        # After a write, only a file of a table that no longer exists is out of date.
        different = stale(ROOT, frames)
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    if different:
        print(f"prepare: out of date: {different}", file=sys.stderr)
        return 1
    if args.check:
        print("prepare --check: hdr/schema/ and hdr/data/ are up to date")
        return 0
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
