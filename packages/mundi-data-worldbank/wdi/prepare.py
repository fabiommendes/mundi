"""Prepare the committed ``wdi`` schemas and tables from the World Development Indicators.

This is the maintainer step (ADR 0004, 0012, 0013); neither the hatch hook nor ``r2 check`` runs
it. The raw input is the entry of ``wdi/sources.toml``, a zip with one Excel file. It is fetched
into the sources cache (``MUNDI_CACHE_DIR``), read without extracting it, and never copied into
git.

Two tables are edited by hand. ``curated/indicators.csv`` has the indicators that are shipped,
with their column names, units and docs. ``curated/economies.csv`` has the region of each entity
of the source, or the reason it has none.

Outputs, in ``wdi/schema/`` and ``wdi/data/``:

* ``series``: every value of the source, by region and year, without the empty rows;
* ``latest_<column>``: the most recent value of one indicator by region, not older than
  ``FIRST_RECENT``. ``_prov`` is per row, so each indicator has its own table;
* ``income``: the income group of each economy;
* ``_prov``, with one record per year, and ``_dropped``, with one row per entity without a region.

Rules, each of which fails the step when broken:

* every shipped indicator is in the source, with the same name, under CC BY 4.0, without a
  restriction in its notes, and credited to the producers of ``indicators.csv``;
* every entity has a row in ``economies.csv`` and every row has an entity, with the same name;
* the id is the region of the ISO alpha-3 code, or the row has a note that says why it is another
  one; it is a country or the World, and no two entities share it;
* an entity excluded as an aggregate has no ``Region`` in the source, so it is not an economy;
* the last year with a value is ``LAST_YEAR``.

The numbers are the ones of the source: nothing is rounded, computed or filled.

Run it from the repository root::

    uv run python packages/mundi-data-worldbank/wdi/prepare.py
    uv run python packages/mundi-data-worldbank/wdi/prepare.py --check

``--check`` regenerates everything apart and fails when ``wdi/schema/`` or ``wdi/data/`` differs.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import sys
import tempfile
import zipfile
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from xml.etree.ElementTree import Element, fromstring, iterparse

import pandas as pd
from mundi_build import codec
from mundi_build.schema import DROPPED_SCHEMA, PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceError, fetch, load_sources

__all__ = [
    "Economy",
    "Entity",
    "Indicator",
    "Lookup",
    "MundiLookup",
    "PrepareError",
    "Release",
    "Workbook",
    "main",
    "prepare",
    "read_curated",
    "read_economies",
    "read_indicators",
    "read_release",
    "render_schemas",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "wdi"
BOOKKEEPING = {"_prov": PROV_SCHEMA, "_dropped": DROPPED_SCHEMA}

SOURCE = "wdi-2026-11-11"
"""The entry of ``sources.toml``."""
FIRST_YEAR, LAST_YEAR = 1960, 2025
"""The years of the source. ``LAST_YEAR`` is the last one with a value of a shipped indicator."""
MAX_AGE = 10
"""Years, ``LAST_YEAR`` included, in which a value still counts as the most recent one."""
FIRST_RECENT = LAST_YEAR - MAX_AGE + 1

INCOME_YEAR = "1 July 2026 to 30 June 2027"
INCOME_REF = "2026-07-01"
"""The income groups in force. The WDI do not say the period. These are the groups of the World
Bank for the fiscal year 2027, from the GNI per capita of 2025: on 2026-12-16 all 217 economies
had the group of the file CLASS.xlsx, which states it, linked from
https://datahelpdesk.worldbank.org/knowledgebase/articles/906519."""
INCOME_PROV = 1
"""The ``_prov`` record of the income groups. The one of a value is its year."""
INCOME_LEVELS = {
    "High income": "high",
    "Upper middle income": "upper_middle",
    "Lower middle income": "lower_middle",
    "Low income": "low",
}
"""Income Group in the source and the level of ``wdi.income``, the same as in ``wesp.income``."""

LICENSES = frozenset({"CC BY-4.0", "CC BY 4.0"})
"""The two spellings of one licence in the source."""
RESTRICTION = "restricted use"
"""In the ``Other notes`` of 3 series that the licence column gives as CC BY 4.0."""

WORLD = "XX"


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
    producers: str


@dataclass(frozen=True)
class Economy:
    """A row of ``economies.csv``."""

    code: str
    name: str
    id: str | None
    reason: str | None
    note: str | None


@dataclass(frozen=True)
class Entity:
    """A country or group of the source. ``row`` is its first row in the Data sheet, from 1."""

    code: str
    name: str
    row: int


@dataclass(frozen=True)
class Release:
    """What prepare reads from the source.

    ``series`` and ``countries`` are the rows of the Series and Country sheets by code, and
    ``values`` the values of the shipped indicators by entity, indicator code and year.
    """

    entities: Sequence[Entity]
    series: Mapping[str, Mapping[str, str]]
    countries: Mapping[str, Mapping[str, str]]
    values: Mapping[tuple[str, str], Mapping[int, float]] = field(default_factory=dict)


#
# READING THE SOURCE
#

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


class Workbook:
    """The text of the cells of an Excel file, with the standard library only."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self._archive = archive
        targets = {
            rel.get("Id"): rel.get("Target", "")
            for rel in fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        }
        self._parts = {
            sheet.get("name"): "xl/" + targets[sheet.get(_REL)].removeprefix("/xl/")
            for sheet in fromstring(archive.read("xl/workbook.xml")).iter(f"{_MAIN}sheet")
        }
        self._strings = [
            "".join(text.text or "" for text in item.iter(f"{_MAIN}t"))
            for item in self._elements("xl/sharedStrings.xml", "si")
        ]

    @property
    def sheets(self) -> list[str]:
        """The names of the sheets, in the order of the file."""
        return [str(name) for name in self._parts]

    def rows(self, sheet: str) -> Iterator[dict[int, str]]:
        """The rows of a sheet, each with the text of its cells by column, from 0."""
        if sheet not in self._parts:
            raise PrepareError(f"the source has no sheet {sheet!r}")
        for row in self._elements(self._parts[sheet], "row"):
            yield dict(self._cells(row))

    def records(self, sheet: str) -> Iterator[dict[str, str]]:
        """The rows after the header, by column name; an empty cell is an empty string."""
        rows = self.rows(sheet)
        header = next(rows, {})
        for row in rows:
            yield {name: row.get(position, "") for position, name in header.items()}

    def _elements(self, part: str, tag: str) -> Iterator[Element]:
        with self._archive.open(part) as handle:
            for _, element in iterparse(handle):
                if element.tag == _MAIN + tag:
                    yield element
                    element.clear()

    def _cells(self, row: Element) -> Iterator[tuple[int, str]]:
        position = -1
        for cell in row.iter(f"{_MAIN}c"):
            # A cell without a reference comes right after the previous one.
            reference = cell.get("r")
            position = _column(reference) if reference else position + 1
            value = cell.find(f"{_MAIN}v")
            if value is not None and value.text is not None:
                shared = cell.get("t") == "s"
                yield position, self._strings[int(value.text)] if shared else value.text


def _column(reference: str) -> int:
    """The position of the column of ``"AB12"``, from 0."""
    position = 0
    for letter in reference.rstrip("0123456789"):
        position = position * 26 + ord(letter) - ord("A") + 1
    return position - 1


def read_release(path: Path, codes: Collection[str]) -> Release:
    """Read the Excel file inside the zip at ``path``, with the values of ``codes`` only.

    Raises:
        PrepareError: the file does not have the expected layout, or repeats a row.
    """
    with zipfile.ZipFile(path) as outer:
        members = [name for name in outer.namelist() if name.endswith(".xlsx")]
        if len(members) != 1:
            raise PrepareError(f"expected one Excel file in the source, found {members}")
        content = io.BytesIO(outer.read(members[0]))
    with zipfile.ZipFile(content) as inner:
        workbook = Workbook(inner)
        series = _by_code(workbook.records("Series"), "Series Code")
        countries = _by_code(workbook.records("Country"), "Country Code")
        entities, values = _read_data(workbook, codes)
    return Release(entities, series, countries, values)


def _by_code(records: Iterable[dict[str, str]], key: str) -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    for record in records:
        code = record.get(key, "")
        if not code or code in rows:
            raise PrepareError(f"{key} is missing or repeated: {code!r}")
        rows[code] = record
    return rows


def _read_data(
    workbook: Workbook, codes: Collection[str]
) -> tuple[list[Entity], dict[tuple[str, str], dict[int, float]]]:
    entities: dict[str, Entity] = {}
    values: dict[tuple[str, str], dict[int, float]] = {}
    for number, record in enumerate(workbook.records("Data"), start=2):
        try:
            entity, indicator = record["Country Code"], record["Indicator Code"]
            name = record["Country Name"]
        except KeyError as exc:
            raise PrepareError(f"the Data sheet has no column {exc}") from None
        entities.setdefault(entity, Entity(entity, name, number))
        if indicator not in codes:
            continue
        if (entity, indicator) in values:
            raise PrepareError(f"the Data sheet repeats {entity} {indicator}")
        values[entity, indicator] = {
            int(year): float(text) for year, text in record.items() if year.isdigit() and text
        }
    return list(entities.values()), values


#
# THE CURATED TABLES
#


def read_curated(root: Path, name: str, columns: Iterable[str]) -> Iterator[tuple[Any, ...]]:
    """The ``columns`` of ``<root>/curated/<name>.csv``, one tuple per row; null is ``None``."""
    folder = root / "curated"
    table = codec.read_table(load_schema(folder / f"{name}.schema.toml"), folder)
    cells: Any = table[list(columns)].astype(object)
    return cells.where(cells.notna(), None).itertuples(index=False, name=None)


def read_indicators(root: Path) -> list[Indicator]:
    """The rows of ``indicators.csv``, in the order of the columns."""
    rows = read_curated(root, "indicators", Indicator.__dataclass_fields__)
    return [Indicator(*row) for row in rows]


def read_economies(root: Path) -> dict[str, Economy]:
    rows = read_curated(root, "economies", Economy.__dataclass_fields__)
    return {row[0]: Economy(*row) for row in rows}


def _check_indicators(indicators: Sequence[Indicator], release: Release) -> Iterator[str]:
    """What is wrong between ``indicators.csv`` and the source."""
    codes = [row.code for row in indicators]
    for code in sorted({code for code in codes if codes.count(code) > 1}):
        yield f"indicators.csv: {code} is the code of two columns"
    for row in indicators:
        where = f"indicators.csv: {row.column} ({row.code})"
        series = release.series.get(row.code)
        if series is None:
            yield f"{where} is not a series of the source"
            continue
        if series["Indicator Name"] != row.indicator:
            yield (
                f"{where}: the indicator is {row.indicator!r} and the source has "
                f"{series['Indicator Name']!r}"
            )
        if series["License Type"] not in LICENSES:
            yield f"{where}: the licence is {series['License Type']!r}"
        if RESTRICTION in series["Other notes"].casefold():
            yield f"{where}: the notes restrict its use: {series['Other notes']!r}"
        for producer in row.producers.split("; "):
            if producer not in series["Source"]:
                yield f"{where}: the source does not credit {producer!r}"
        years = {
            year
            for (_, code), values in release.values.items()
            if code == row.code
            for year in values
        }
        if not years or max(years) < FIRST_RECENT:
            yield f"{where} has no value since {FIRST_RECENT}"


def _check_years(release: Release) -> Iterator[str]:
    years = {year for values in release.values.values() for year in values}
    if years and (min(years) < FIRST_YEAR or max(years) != LAST_YEAR):
        yield (
            f"the values go from {min(years)} to {max(years)}, "
            f"not within {FIRST_YEAR} and up to {LAST_YEAR}"
        )
    for (entity, code), values in release.values.items():
        if not all(map(math.isfinite, values.values())):
            yield f"{entity} {code} has a value that is not a number"


def _check_economies(
    economies: Mapping[str, Economy], release: Release, lookup: Lookup
) -> Iterator[str]:
    """What is wrong between ``economies.csv`` and the source."""
    entities = {entity.code: entity for entity in release.entities}
    for code in sorted(entities.keys() - economies.keys()):
        yield f"{code} ({entities[code].name}) has no row in economies.csv"
    for code in sorted(economies.keys() - entities.keys()):
        yield f"economies.csv: {code} is not an entity of the source"
    for code in sorted(release.countries.keys() - entities.keys()):
        yield f"{code} is in the Country sheet and not in the Data sheet"
    owner: dict[str, str] = {}
    for code in sorted(economies.keys() & entities.keys()):
        row = economies[code]
        where = f"economies.csv: {code} ({row.name})"
        if row.name != entities[code].name:
            yield f"{where}: the source has {entities[code].name!r}"
        country = release.countries.get(code, {})
        yield from (f"{where}: {problem}" for problem in _check_region(row, country, lookup))
        if row.id is not None and owner.setdefault(row.id, code) != code:
            yield f"{where}: {row.id} is also the id of {owner[row.id]}"


def _check_region(row: Economy, country: Mapping[str, str], lookup: Lookup) -> Iterator[str]:
    if (row.id is None) == (row.reason is None):
        yield "needs either an id or a reason"
        return
    is_economy = bool(country.get("Region"))
    if row.reason == "aggregate":
        if is_economy:
            yield "is an economy in the source, not an aggregate"
        return
    if row.id != lookup.resolve(row.code) and row.note is None:
        yield f"{row.code} is {lookup.resolve(row.code)}, not {row.id}: a note must say why"
    if row.id is None:
        if row.note is None:
            yield "an entity excluded for this reason needs a note"
        return
    if row.id == WORLD:
        return
    if lookup.is_country(row.id) is not True:
        yield f"{row.id} is not a country of the spine"
    if not is_economy:
        yield "is not an economy in the source"
    group = country.get("Income Group")
    if group and group not in INCOME_LEVELS:
        yield f"unknown income group {group!r}"


#
# THE SCHEMAS
#


def _render(comment: str, options: Sequence[str], columns: Iterable[Mapping[str, Any]]) -> str:
    """The text of a schema file. A JSON string is also a TOML basic string."""
    lines = ["# Generated by wdi/prepare.py from curated/indicators.csv: do not edit."]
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
_YEAR = {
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
            "The territory of a country follows each producer and can change with the year. The\n"
            "values of Serbia leave out Kosovo, at least since 1999, and Kosovo has its own, hence\n"
            "overlap_basis.",
            ('universe = "historic"', 'primary_key = ["id", "year"]', *_TERRITORY),
            [
                _ID,
                _YEAR,
                *(
                    _value_column(row, f"{row.doc} WDI {row.code}.", nullable=True)
                    for row in indicators
                ),
            ],
        ),
        "income": _render(
            "The income group that the World Bank gives to each economy.",
            ('primary_key = ["id"]',),
            [
                {**_ID, "doc": "A country."},
                {
                    "name": "income",
                    "dtype": "category",
                    "nullable": False,
                    "doc": "Income group by GNI per capita, as the World Bank sets it for "
                    f"{INCOME_YEAR} from the GNI of 2025.",
                    "levels": list(INCOME_LEVELS.values()),
                },
            ],
        ),
    }
    for row in indicators:
        doc = (
            f"{row.doc} Most recent value since {FIRST_RECENT}: the year changes with the country "
            f"and mundi.provenance gives it. WDI {row.code}."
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
    with tempfile.TemporaryDirectory(prefix="mundi-wdi-schema-") as scratch:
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


def prepare(root: Path, release: Release, lookup: Lookup) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` and ``_dropped`` included.

    Raises:
        PrepareError: one of the rules of the module is broken.
    """
    indicators, economies = read_indicators(root), read_economies(root)
    _raise(
        [
            *_check_indicators(indicators, release),
            *_check_years(release),
            *_check_economies(economies, release, lookup),
        ]
    )

    series: list[dict[str, Any]] = []
    latest: dict[str, list[dict[str, Any]]] = {row.column: [] for row in indicators}
    income: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for entity in release.entities:
        rid = economies[entity.code].id
        if rid is None:
            dropped.append(_dropped_row(entity, str(economies[entity.code].reason)))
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
        group = release.countries.get(entity.code, {}).get("Income Group")
        if group and rid != WORLD:
            income.append({"id": rid, "income": INCOME_LEVELS[group], "_prov": INCOME_PROV})

    prov = [{"prov": INCOME_PROV, "ref": INCOME_REF, "method": "observed"}]
    # Only the year of `ref` has a meaning. The source mixes reported figures and estimates and
    # does not say which is which, hence one method.
    prov += (
        {"prov": year, "ref": f"{year}-12-31", "method": "estimated"}
        for year in sorted({row["year"] for row in series})
    )
    rows = {"series": series, "income": income}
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
        "raw": f"Country Code={entity.code}; Country Name={entity.name}",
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
    with tempfile.TemporaryDirectory(prefix="mundi-wdi-check-") as scratch:
        target = Path(scratch)
        fresh = {path: (target / path).read_bytes() for path in write(root, frames, target)}
    return sorted(
        path.as_posix()
        for path in committed.keys() | fresh.keys()
        if committed.get(path) != fresh.get(path)
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed wdi schemas and tables.")
    parser.add_argument(
        "--check", action="store_true", help="fail if wdi/schema/ or wdi/data/ would change"
    )
    args = parser.parse_args(argv)
    try:
        entries = {entry.name: entry for entry in load_sources(ROOT / "sources.toml")}
        codes = {row.code for row in read_indicators(ROOT)}
        release = read_release(fetch(entries[SOURCE], PROVIDER), codes)
        frames = prepare(ROOT, release, MundiLookup())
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
        print("prepare --check: wdi/schema/ and wdi/data/ are up to date")
        return 0
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
