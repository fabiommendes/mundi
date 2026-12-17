"""Prepare the committed ``wgi`` schemas and tables from the Worldwide Governance Indicators.

This is the maintainer step (ADR 0004, 0012, 0014); neither the hatch hook nor ``r2 check`` runs
it. The raw input is the entry of ``wgi/sources.toml``, one Excel file with a sheet for each of
the six governance dimensions. It is fetched into the sources cache (``MUNDI_CACHE_DIR``) and
never copied into git. The file is read with the reader of ``wdi/prepare.py``.

Two tables are edited by hand. ``curated/dimensions.csv`` has the sheets that are shipped, with
the name of each column. ``curated/economies.csv`` has the entities of the source that
``wdi/curated/economies.csv`` does not settle in the same way. Every other entity takes the row of
``wdi`` under the same code, so the two lists cannot drift apart: what differs is in the file.

Outputs, in ``wgi/schema/`` and ``wgi/data/``:

* ``series``: every value of the source, by region and year;
* ``latest_<dimension>``: the most recent year of one dimension by region, not older than
  ``FIRST_RECENT``. The estimate, its standard error and the score always come together, so they
  share a table. ``_prov`` is per row;
* ``_prov``, with one record per year, and ``_dropped``, with one row per entity without a region.

Rules, each of which fails the step when broken:

* the sheets are those of ``dimensions.csv`` and the columns are the known ones: the sixteen of
  ``HEADER`` and then one ``<source> mean`` for each underlying data source;
* a cell of a shipped column is a number or one of ``MISSING``; the estimate, the standard error
  and the score of a row are all present or all missing;
* the key of a row is its code, dimension and year, which are the ones of the sheet, and no key
  repeats; a code has one name;
* every entity has the row of ``wdi`` or one in ``economies.csv`` and a row there that ``wdi``
  already gives is redundant; no two entities share a region and a region is a country;
* the last year with a value is ``LAST_YEAR``.

The numbers are the ones of the source: nothing is rounded, computed or filled. Excel stores a
double with 17 digits and the databank CSV with the shortest text that gives the same double, so
the two differ in the last digit of some values and are equal as numbers.

Run it from the repository root::

    uv run python packages/mundi-data-worldbank/wgi/prepare.py
    uv run python packages/mundi-data-worldbank/wgi/prepare.py --check
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from mundi_build import codec
from mundi_build.schema import DROPPED_SCHEMA, PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceError, fetch, load_sources

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))  # `wdi/` is a folder of scripts, not a package
from wdi import prepare as wdi

__all__ = [
    "Dimension",
    "Entity",
    "PrepareError",
    "Release",
    "main",
    "prepare",
    "read_dimensions",
    "read_release",
    "render_schemas",
]

PrepareError = wdi.PrepareError
PROVIDER = "wgi"
BOOKKEEPING = {"_prov": PROV_SCHEMA, "_dropped": DROPPED_SCHEMA}

SOURCE = "wgi-2026"
"""The entry of ``sources.toml``."""
FIRST_YEAR, LAST_YEAR = 1996, 2025
"""The years of the source: every two years until 2002, then every year."""
MAX_AGE = 10
"""Years, ``LAST_YEAR`` included, in which a value still counts as the most recent one."""
FIRST_RECENT = LAST_YEAR - MAX_AGE + 1

MISSING = frozenset({"", "..", "#N/A"})
"""The marks of a missing number. The source has none in the shipped columns of the 2026 file;
``..`` marks the data sources that have no value, in the columns that are not shipped."""
SOURCE_MEAN = " mean"
"""The columns after ``HEADER`` are the means of the underlying data sources, named ``ADB mean``."""

HEADER = (
    "ID variable (economy code/ gov. dimension/ year)",
    "Economy (name)",
    "Economy (code)",
    "Region",
    "Income classification",
    "Year",
    "Governance dimension",
    "Number of sources",
    "Governance estimate (approx. -2.5 to +2.5)",
    "Standard error (estimate)",
    "Lower threshold (90% conf. int. estimate)",
    "Upper threshold (90% conf. int. estimate)",
    "Governance score (0-100)",
    "Standard error (gov. score)",
    "Lower threshold (90% conf. int. score)",
    "Upper threshold (90% conf. int. score)",
)
"""The columns of every sheet, in order."""
KEY, NAME, CODE, YEAR, DIMENSION = (HEADER.index(name) for name in HEADER[:3] + HEADER[5:7])


@dataclass(frozen=True)
class Measure:
    """One of the three numbers of a row that are shipped, for each dimension."""

    suffix: str
    header: str
    unit: str


MEASURES = (
    Measure("", "Governance estimate (approx. -2.5 to +2.5)", "index, about -2.5 to 2.5"),
    Measure("_se", "Standard error (estimate)", "index, as the estimate"),
    Measure("_score", "Governance score (0-100)", "index, 0 to 100"),
)
POSITIONS = tuple(HEADER.index(measure.header) for measure in MEASURES)

Values = tuple[float, float, float]
"""The estimate, its standard error and the score of one economy, dimension and year."""


@dataclass(frozen=True)
class Dimension:
    """A row of ``dimensions.csv``."""

    code: str
    column: str
    name: str
    doc: str


@dataclass(frozen=True)
class Entity:
    """An economy of the source. ``row`` is its first row in sheet ``sheet``, from 1."""

    code: str
    name: str
    sheet: str
    row: int


@dataclass(frozen=True)
class Release:
    """What prepare reads from the source.

    ``values`` has the numbers by economy code and sheet, and then by year. A row where the three
    numbers are missing is not in it.
    """

    entities: Sequence[Entity]
    sheets: Sequence[str]
    values: Mapping[tuple[str, str], Mapping[int, Values]]


#
# READING THE SOURCE
#


def read_release(path: Path) -> Release:
    """Read the Excel file at ``path``.

    Raises:
        PrepareError: the file does not have the expected layout, or a row is wrong.
    """
    problems: list[str] = []
    entities: dict[str, Entity] = {}
    values: dict[tuple[str, str], dict[int, Values]] = {}
    with zipfile.ZipFile(path) as archive:
        workbook = wdi.Workbook(archive)
        sheets = workbook.sheets
        extras: dict[str, tuple[str, ...]] = {}
        for sheet in sheets:
            rows = workbook.rows(sheet)
            extras[sheet] = _check_header(sheet, next(rows, {}), problems)
            for number, row in enumerate(rows, start=2):
                if row:
                    _read_row(sheet, number, row, entities, values, problems)
    if len(set(extras.values())) > 1:
        problems.append(f"the sheets do not have the same data sources: {extras}")
    _raise(problems)
    return Release(list(entities.values()), sheets, values)


def _check_header(sheet: str, header: Mapping[int, str], problems: list[str]) -> tuple[str, ...]:
    """The data sources of a sheet; the problems with its columns go to ``problems``."""
    columns = [header.get(position, "") for position in range(len(HEADER))]
    for position, (found, expected) in enumerate(zip(columns, HEADER, strict=True)):
        if found != expected:
            problems.append(f"sheet {sheet}: column {position + 1} is {found!r}, not {expected!r}")
    extra = [header[position] for position in sorted(header) if position >= len(HEADER)]
    if sorted(header) != list(range(len(header))):
        problems.append(f"sheet {sheet}: the header has an empty cell")
    for name in extra:
        if not name.endswith(SOURCE_MEAN):
            problems.append(f"sheet {sheet}: unknown column {name!r}")
    return tuple(extra)


def _read_row(
    sheet: str,
    number: int,
    row: Mapping[int, str],
    entities: dict[str, Entity],
    values: dict[tuple[str, str], dict[int, Values]],
    problems: list[str],
) -> None:
    where = f"sheet {sheet}, row {number}"
    code, name = row.get(CODE, ""), row.get(NAME, "")
    if not code or not name:
        problems.append(f"{where}: the code or the name of the economy is empty")
        return
    entity = entities.setdefault(code, Entity(code, name, sheet, number))
    if entity.name != name:
        problems.append(f"{where}: {code} is {name!r} and was {entity.name!r}")
    if row.get(DIMENSION, "") != sheet:
        problems.append(f"{where}: the dimension is {row.get(DIMENSION, '')!r}")
    try:
        year = int(row.get(YEAR, ""))
    except ValueError:
        problems.append(f"{where}: the year is {row.get(YEAR, '')!r}")
        return
    if not FIRST_YEAR <= year <= LAST_YEAR:
        problems.append(f"{where}: the year {year} is not within {FIRST_YEAR} and {LAST_YEAR}")
    if row.get(KEY, "") != f"{code}{sheet}{year}":
        problems.append(f"{where}: the key is {row.get(KEY, '')!r}")
    estimate, error, score = (
        _number(row.get(position, ""), where, HEADER[position], problems) for position in POSITIONS
    )
    if estimate is None or error is None or score is None:
        if not (estimate is None and error is None and score is None):
            problems.append(
                f"{where}: {code} {year} has only some of the estimate, error and score"
            )
        return
    if year in values.setdefault((code, sheet), {}):
        problems.append(f"{where}: {code} {sheet} {year} is repeated")
    values[code, sheet][year] = (estimate, error, score)


def _number(text: str, where: str, column: str, problems: list[str]) -> float | None:
    """The number in a cell, or ``None`` for a mark of a missing one."""
    if text in MISSING:
        return None
    try:
        number = float(text)
    except ValueError:
        number = math.nan
    if not math.isfinite(number):
        problems.append(f"{where}: {column} is {text!r}, not a number or a mark of a missing one")
        return None
    return number


#
# THE CURATED TABLES
#


def read_dimensions(root: Path) -> list[Dimension]:
    """The rows of ``dimensions.csv``, in the order of the columns."""
    rows = wdi.read_curated(root, "dimensions", Dimension.__dataclass_fields__)
    return [Dimension(*row) for row in rows]


def _economies(root: Path, release: Release, lookup: wdi.Lookup) -> dict[str, wdi.Economy]:
    """The row of every entity: its own in ``economies.csv`` or else the one of ``wdi``."""
    own = {
        row[0]: wdi.Economy(*row)
        for row in wdi.read_curated(root, "economies", wdi.Economy.__dataclass_fields__)
    }
    other = wdi.read_economies(wdi.ROOT)
    problems: list[str] = []
    found = {entity.code: entity for entity in release.entities}
    for code in sorted(own.keys() - found.keys()):
        problems.append(f"economies.csv: {code} is not an entity of the source")
    resolved: dict[str, wdi.Economy] = {}
    owner: dict[str, str] = {}
    for entity in release.entities:
        code = entity.code
        row, shared = own.get(code), other.get(code)
        if row is None:
            if shared is None:
                problems.append(f"{code} ({entity.name}) has no row in economies.csv or in wdi")
                continue
            if shared.id is None:
                problems.append(
                    f"{code} ({entity.name}): wdi leaves it out as {shared.reason}, "
                    "so economies.csv needs a row"
                )
                continue
            row = wdi.Economy(code, entity.name, shared.id, None, shared.note)
        else:
            where = f"economies.csv: {code} ({row.name})"
            if row.name != entity.name:
                problems.append(f"{where}: the source has {entity.name!r}")
            if shared is not None and (shared.id, shared.reason) == (row.id, row.reason):
                problems.append(f"{where}: wdi says the same, so the row is redundant")
            if row.note is None and (shared is None or shared.id != row.id):
                problems.append(f"{where}: a note must say why wdi does not have it")
        resolved[code] = row
        problems += (f"{code} ({entity.name}): {text}" for text in _check_region(row, lookup))
        if row.id is not None and owner.setdefault(row.id, code) != code:
            problems.append(f"{code} ({entity.name}): {row.id} is also the id of {owner[row.id]}")
    _raise(problems)
    return resolved


def _check_region(row: wdi.Economy, lookup: wdi.Lookup) -> list[str]:
    if (row.id is None) == (row.reason is None):
        return ["needs either an id or a reason"]
    if row.id is None:
        return [] if row.note is not None else ["an entity excluded needs a note"]
    problems: list[str] = []
    if lookup.is_country(row.id) is not True or row.id == wdi.WORLD:
        problems.append(f"{row.id} is not a country of the spine")
    if row.id != lookup.resolve(row.code) and row.note is None:
        problems.append(
            f"{row.code} is {lookup.resolve(row.code)}, not {row.id}: a note must say why"
        )
    return problems


#
# THE SCHEMAS
#


def _render(comment: str, options: Sequence[str], columns: Iterable[Mapping[str, Any]]) -> str:
    """The text of a schema file. A JSON string is also a TOML basic string."""
    lines = ["# Generated by wgi/prepare.py from curated/dimensions.csv: do not edit."]
    lines += [f"# {line}" for line in comment.splitlines()]
    lines += options
    for column in columns:
        lines += ["", "[[columns]]"]
        lines += (
            f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in column.items()
        )
    return "\n".join(lines) + "\n"


_ID = {"name": "id", "dtype": "string", "nullable": False, "doc": "A country."}
_YEAR = {
    "name": "year",
    "dtype": "Int64",
    "nullable": False,
    "doc": "Year of the values, as the source assigns them.",
}
_DOCS = (
    (
        "{name}, governance estimate: an index built from perceptions of governance, with a mean "
        "near 0 and values from about -2.5 to 2.5; higher is better. {doc}"
    ),
    (
        "Standard error of {column}. It matters when two countries or two years are compared: a "
        "difference smaller than the errors is not clear."
    ),
    (
        "{column} on a scale from 0 to 100 between two fixed benchmarks, 100 the best. The bounds "
        "of its 90% interval are not shipped."
    ),
)


def _columns(dimension: Dimension, *, nullable: bool, recent: bool) -> list[dict[str, Any]]:
    """The three columns of a dimension. ``recent`` is for the table of the latest year."""
    more = (
        f" Most recent value since {FIRST_RECENT}: the year changes with the country and "
        "mundi.provenance gives it."
        if recent
        else ""
    )
    columns: list[dict[str, Any]] = []
    for measure, doc in zip(MEASURES, _DOCS, strict=True):
        text = doc.format(name=dimension.name, doc=dimension.doc, column=dimension.column)
        spec: dict[str, Any] = {"name": dimension.column + measure.suffix, "dtype": "Float64"}
        if not nullable:
            spec["nullable"] = False
        columns.append({**spec, "unit": measure.unit, "doc": f"{text}{more} WGI {dimension.code}."})
    return columns


_TERRITORY = ('territory_basis = "as_reported"', 'overlap_basis = "listed"')


def render_schemas(dimensions: Sequence[Dimension]) -> dict[str, str]:
    """The text of each schema file, by table."""
    schemas = {
        "series": _render(
            "Every value of the source by region and year. An economy and year without a\n"
            "governance estimate in any dimension has no row. The territory of a country\n"
            "follows the source and can change with the year. Serbia and Kosovo are listed\n"
            "apart in the source, as in wdi, hence overlap_basis.",
            ('universe = "historic"', 'primary_key = ["id", "year"]', *_TERRITORY),
            [
                _ID,
                _YEAR,
                *(c for d in dimensions for c in _columns(d, nullable=True, recent=False)),
            ],
        )
    }
    for dimension in dimensions:
        schemas[f"latest_{dimension.column}"] = _render(
            f"The most recent year of WGI {dimension.code} by region, from the table series.",
            ('primary_key = ["id"]', "mixed_ref = true", *_TERRITORY),
            [_ID, *_columns(dimension, nullable=False, recent=True)],
        )
    return schemas


def _load_schemas(texts: Mapping[str, str]) -> dict[str, TableSchema]:
    with tempfile.TemporaryDirectory(prefix="mundi-wgi-schema-") as scratch:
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


def _raise(problems: Sequence[str]) -> None:
    if problems:
        shown = "\n".join(f"- {p}" for p in problems[:30])
        raise PrepareError(f"{len(problems)} problem(s):\n{shown}")


def _check_release(dimensions: Sequence[Dimension], release: Release) -> list[str]:
    problems: list[str] = []
    codes = [dimension.code for dimension in dimensions]
    for code in sorted(set(release.sheets) - set(codes)):
        problems.append(f"the source has a sheet {code!r} that dimensions.csv does not")
    for code in sorted(set(codes) - set(release.sheets)):
        problems.append(f"dimensions.csv: {code} is not a sheet of the source")
    years = {year for series in release.values.values() for year in series}
    if years and max(years) != LAST_YEAR:
        problems.append(f"the values go from {min(years)} to {max(years)}, not up to {LAST_YEAR}")
    return problems


def prepare(root: Path, release: Release, lookup: wdi.Lookup) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` and ``_dropped`` included.

    Raises:
        PrepareError: one of the rules of the module is broken.
    """
    dimensions = read_dimensions(root)
    _raise(_check_release(dimensions, release))
    economies = _economies(root, release, lookup)

    series: list[dict[str, Any]] = []
    latest: dict[str, list[dict[str, Any]]] = {d.column: [] for d in dimensions}
    dropped: list[dict[str, Any]] = []
    for entity in release.entities:
        rid = economies[entity.code].id
        if rid is None:
            dropped.append(_dropped_row(entity, str(economies[entity.code].reason)))
            continue
        years: dict[int, dict[str, Any]] = {}
        for dimension in dimensions:
            by_year = release.values.get((entity.code, dimension.code), {})
            for year, numbers in by_year.items():
                years.setdefault(year, {}).update(_cells(dimension, numbers))
            last = max(by_year, default=FIRST_YEAR)
            if last >= FIRST_RECENT:
                row = {"id": rid, **_cells(dimension, by_year[last]), "_prov": last}
                latest[dimension.column].append(row)
        series += (
            {"id": rid, "year": year, **cells, "_prov": year} for year, cells in years.items()
        )

    # Only the year of `ref` has a meaning. The values are estimates of a model, hence one method.
    prov = (
        {"source_id": SOURCE, "prov": year, "ref": f"{year}-12-31", "method": "estimated"}
        for year in sorted({row["year"] for row in series})
    )
    rows = {"series": series, **{f"latest_{column}": rows for column, rows in latest.items()}}
    schemas = _load_schemas(render_schemas(dimensions))
    return {
        **{name: _frame(schemas[name], rows[name]) for name in schemas},
        "_dropped": _frame(DROPPED_SCHEMA, dropped),
        "_prov": _frame(PROV_SCHEMA, prov),
    }


def _cells(dimension: Dimension, numbers: Values) -> dict[str, float]:
    return {dimension.column + m.suffix: n for m, n in zip(MEASURES, numbers, strict=True)}


def _dropped_row(entity: Entity, reason: str) -> dict[str, Any]:
    return {
        "source_id": SOURCE,
        "row": entity.row,
        "reason": reason,
        "raw": f"Sheet={entity.sheet}; Economy (code)={entity.code}; Economy (name)={entity.name}",
    }


#
# DRIVER
#


def write(root: Path, frames: Mapping[str, pd.DataFrame], target: Path) -> list[Path]:
    """Write ``schema/`` and ``data/`` in ``target``; return the paths, relative to it."""
    for folder in ("schema", "data"):
        (target / folder).mkdir(exist_ok=True)
    paths = dict(_write_texts(render_schemas(read_dimensions(root)), target / "schema"))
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
    with tempfile.TemporaryDirectory(prefix="mundi-wgi-check-") as scratch:
        target = Path(scratch)
        fresh = {path: (target / path).read_bytes() for path in write(root, frames, target)}
    return sorted(
        path.as_posix()
        for path in committed.keys() | fresh.keys()
        if committed.get(path) != fresh.get(path)
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed wgi schemas and tables.")
    parser.add_argument(
        "--check", action="store_true", help="fail if wgi/schema/ or wgi/data/ would change"
    )
    args = parser.parse_args(argv)
    try:
        entries = {entry.name: entry for entry in load_sources(ROOT / "sources.toml")}
        release = read_release(fetch(entries[SOURCE], PROVIDER))
        frames = prepare(ROOT, release, wdi.MundiLookup())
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
        print("prepare --check: wgi/schema/ and wgi/data/ are up to date")
        return 0
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
