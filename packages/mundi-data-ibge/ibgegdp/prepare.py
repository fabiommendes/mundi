"""Prepare the committed ``ibgegdp`` tables from the GDP of the municipalities (SIDRA 5938).

This is the maintainer step (ADR 0004, 0008, 0012, 0014); neither the hatch hook nor ``r2 check``
runs it. The raw inputs are the entries of ``ibgegdp/sources.toml``, one response of the IBGE
aggregates API per year, fetched into the sources cache (``MUNDI_CACHE_DIR``) and never copied
into git. The regions come from the committed tables of ``dtb``, never from an installed file.

Outputs, in ``ibgegdp/data/``: ``series`` (every year, historic, one file per decade),
``current`` (the GDP of the latest year), ``current_components`` (the other columns, from the
latest year that has them) and ``_prov`` (one row per year). The schemas are the hand-kept files
of ``ibgegdp/schema/``.

The source gives thousands of reais ("Mil Reais"). The tables hold reais, the figure times 1000,
as exact integers: the source is rounded to thousands, so every value is a multiple of 1000.

Special marks of SIDRA (``https://sidra.ibge.gov.br``, "Símbolos"), by their meaning:

* ``-``: a numeric zero that is not a rounding. Read as 0.
* ``0``: zero from rounding a positive figure (under R$ 500 here). Read as 0.
* ``...``: not available. For a municipality in all seven variables it means that the
  municipality has no figure yet: the row is absent. For a variable in all the places of a year
  it means that the source holds nothing for it (2022 and 2023): the column is missing.
  Anywhere else it fails.
* ``..``: not applicable, and ``X``: withheld to avoid identifying the informant. Neither is in
  the reviewed responses. Both would leave a hole in the sums, so they fail the step.

Negative figures are real (the taxes net of subsidies, and some value added of 2010-2016) and
are kept.

Rules, each of which fails the step when broken:

* a response holds the seven variables, each once, with the unit "Mil Reais" (the empty unit of
  a variable that is all ``...`` is the one exception), one figure per place for the year asked;
* every place maps to a region of ``dtb``, every municipality of ``dtb`` is there except the
  ones listed in ``Expected.absent`` with a reason, and every year has Brazil, all the
  macro-regions and all the states;
* each year has the expected number of municipalities with a figure, and one that had a figure
  keeps it;
* the blank columns of each year are the expected ones;
* the levels add up, within the rounding of the source: municipalities to states, states to
  macro-regions, macro-regions to Brazil; ``gdp = gva + taxes_on_products`` and ``gva`` is the
  sum of its four parts, at every level, where the year has all the columns. The largest
  differences are ``Expected.tolerance``; a larger one fails, and the figures are never
  corrected.

Run it from the repository root::

    uv run python packages/mundi-data-ibge/ibgegdp/prepare.py
    uv run python packages/mundi-data-ibge/ibgegdp/prepare.py --check

``--check`` regenerates in memory and fails when ``ibgegdp/data/`` differs.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from mundi_build import codec
from mundi_build.schema import PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceEntry, SourceError, fetch, load_sources

__all__ = [
    "EXPECTED",
    "Expected",
    "PrepareError",
    "Regions",
    "YearFigures",
    "check_figures",
    "load_regions",
    "main",
    "measure",
    "parse_year",
    "prepare",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "ibgegdp"
UNIT = "Mil Reais"
SCALE = 1000
"""Reais per unit of the source."""
VARIABLES = {
    "37": "gdp",
    "543": "taxes_on_products",
    "498": "gva",
    "513": "gva_agriculture",
    "517": "gva_industry",
    "6575": "gva_services",
    "525": "gva_public_administration",
}
"""SIDRA variable id to column name, in the column order of the tables."""
COLUMNS = tuple(VARIABLES.values())
PARTS = ("gva_agriculture", "gva_industry", "gva_services", "gva_public_administration")
GDP = "gdp"
COMPONENTS = COLUMNS[1:]
COUNTRY, MACRO_REGION, STATE, MUNICIPALITY = LEVELS = ("N1", "N2", "N3", "N6")
"""The territorial levels of SIDRA that the provider ships."""
COUNTRY_CODE = "1"
NOT_AVAILABLE = "..."
MARKS = {
    "-": "zero that is not a rounding",
    "..": "not applicable",
    "...": "not available",
    "X": "withheld to avoid identifying the informant",
}
"""The special marks of SIDRA and their meaning."""

_FIGURE = re.compile(r"0|-?[1-9][0-9]*")

Place = tuple[str, str]
"""A level of SIDRA and an IBGE code; the code alone repeats (Brazil and Norte are both 1)."""


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""


@dataclass(frozen=True)
class Expected:
    """What the reviewed responses contain; a new response that differs fails the step.

    ``municipalities`` is the number of municipalities with a figure, by year; its keys are the
    years of the series. ``blank`` maps a year to the columns that are ``...`` for every place.
    ``absent`` maps the IBGE code of a municipality of ``dtb`` that the table does not have to
    the reason. ``tolerance`` is the largest difference, in reais, that each sum or identity has
    in the reviewed responses (see ``measure``).
    """

    municipalities: Mapping[int, int]
    blank: Mapping[int, frozenset[str]] = field(default_factory=dict)
    absent: Mapping[str, str] = field(default_factory=dict)
    tolerance: Mapping[str, int] = field(default_factory=dict)


EXPECTED = Expected(
    municipalities={
        **dict.fromkeys((2002, 2003, 2004), 5560),
        **dict.fromkeys((2005, 2006, 2007, 2008), 5564),
        **dict.fromkeys((2009, 2010, 2011, 2012), 5565),
        **dict.fromkeys(range(2013, 2024), 5570),
    },
    blank=dict.fromkeys((2022, 2023), frozenset(COMPONENTS)),
    absent={"5101837": "Boa Esperança do Norte was created in 2025, after the last year (2023)"},
    tolerance={
        "state": 24_000,
        "macro_region": 2_000,
        "country": 2_000,
        "gdp_identity": 1_000,
        "gva_parts": 2_000,
    },
)
"""The municipalities that enter in 2005, 2009 and 2013 are listed in the data tests."""


@dataclass(frozen=True)
class Regions:
    """The region ids of the places of SIDRA, and the macro-region code of each state code."""

    ids: Mapping[Place, str]
    macro_of_state: Mapping[str, str]

    def codes(self, level: str) -> set[str]:
        """The IBGE codes known for a level."""
        return {code for found, code in self.ids if found == level}


@dataclass(frozen=True)
class YearFigures:
    """The figures of one year in reais, and what the response leaves out.

    ``figures`` has, for each place, the columns that the year has. ``unavailable`` are the
    municipalities that have no figure yet. ``blank`` are the columns that no place has.
    """

    figures: Mapping[Place, Mapping[str, int]]
    unavailable: frozenset[str]
    blank: frozenset[str]

    def of(self, level: str) -> dict[str, Mapping[str, int]]:
        """The figures of one level by IBGE code."""
        return {code: cells for (found, code), cells in self.figures.items() if found == level}


#
# READING
#


def _figure(text: object) -> int | str | None:
    """A figure of the source as an integer, ``...`` as such, ``None`` when it is neither.

    Raises ``PrepareError`` for a mark that this step does not accept.
    """
    if not isinstance(text, str):
        return None
    if text == NOT_AVAILABLE:
        return text
    if text == "-":
        return 0
    if text in MARKS:
        raise PrepareError(f"{text!r} ({MARKS[text]}) is not in the reviewed responses")
    return int(text) if _FIGURE.fullmatch(text) else None


def parse_year(payload: bytes, year: int) -> YearFigures:
    """The figures of one response of the API. Raises ``PrepareError``."""
    try:
        by_variable = {variable["id"]: variable for variable in json.loads(payload)}
        if sorted(by_variable) != sorted(VARIABLES):
            raise PrepareError(f"{year}: the variables are {sorted(by_variable)}")
        cells: dict[str, dict[Place, str]] = {}
        units: dict[str, str] = {}
        problems: list[str] = []
        for variable_id, variable in by_variable.items():
            (result,) = variable["resultados"]
            if result["classificacoes"]:
                problems.append(f"{variable_id}: classified")
            units[variable_id] = variable["unidade"]
            places: dict[Place, str] = {}
            for entry in result["series"]:
                place = (entry["localidade"]["nivel"]["id"], entry["localidade"]["id"])
                by_year = entry["serie"]
                if place[0] not in LEVELS or list(by_year) != [str(year)]:
                    problems.append(f"{variable_id} {place}: unexpected level or years")
                elif place in places:
                    problems.append(f"{variable_id} {place}: repeated")
                else:
                    places[place] = by_year[str(year)]
            cells[variable_id] = places
    except (ValueError, KeyError, TypeError) as exc:
        raise PrepareError(f"{year}: the response does not hold the variables: {exc!r}") from exc

    all_places = set(cells["37"])
    for variable_id, places in cells.items():
        if set(places) != all_places:
            problems.append(f"{variable_id}: not the places of the GDP")
    blank = {
        VARIABLES[variable_id]
        for variable_id, places in cells.items()
        if all(text == NOT_AVAILABLE for text in places.values())
    }
    for variable_id, unit in units.items():
        if unit != UNIT and not (unit == "" and VARIABLES[variable_id] in blank):
            problems.append(f"{variable_id}: the unit is {unit!r}, not {UNIT!r}")

    figures: dict[Place, dict[str, int]] = {}
    unavailable: set[str] = set()
    for place in sorted(all_places):
        row: dict[str, int] = {}
        missing: list[str] = []
        for variable_id, places in cells.items():
            column = VARIABLES[variable_id]
            try:
                value = _figure(places.get(place))
            except PrepareError as exc:
                problems.append(f"{place[0]} {place[1]} {column}: {exc}")
                continue
            if column in blank:
                continue
            if value == NOT_AVAILABLE:
                missing.append(column)
            elif isinstance(value, int):
                row[column] = value * SCALE
            else:
                problems.append(
                    f"{place[0]} {place[1]} {column}: {places.get(place)!r} is not a figure"
                )
        if missing and place[0] == MUNICIPALITY and not row:
            unavailable.add(place[1])
        elif missing:
            problems.append(f"{place[0]} {place[1]}: {missing} are not available")
        else:
            figures[place] = row
    _raise_for(problems, str(year))
    return YearFigures(figures, frozenset(unavailable), frozenset(blank))


def load_regions(dtb: Path) -> Regions:
    """The regions from the committed tables of the ``dtb`` folder. Raises ``PrepareError``.

    The state of an IBGE code is the state of its municipalities in ``dtb``, as the code of a
    municipality starts with the code of its state.
    """
    region, relation = (
        codec.read_table(load_schema(dtb / "schema" / f"{name}.schema.toml"), dtb / "data")
        for name in ("region", "relation")
    )
    ids: dict[Place, str] = {(COUNTRY, COUNTRY_CODE): "BR"}
    levels = {"macro_region": MACRO_REGION, "municipality": MUNICIPALITY}
    for rid, kind, code in zip(region["id"], region["type"], region["short_code"], strict=True):
        if kind in levels:
            ids[levels[kind], code] = rid

    macro_codes = {rid: code for (level, code), rid in ids.items() if level == MACRO_REGION}
    macro_of_state: dict[str, str] = {}
    macro_of_id: dict[str, str] = {}
    problems: list[str] = []
    edges = list(zip(relation["child"], relation["parent"], relation["relation"], strict=True))
    for child, parent, kind in edges:
        if kind == "ibge_region" and parent in macro_codes:
            macro_of_id[child] = macro_codes[parent]
    for child, parent, kind in edges:
        if kind == "default" and child.startswith("BR-MUN:"):
            code = child.removeprefix("BR-MUN:")[:2]
            if ids.setdefault((STATE, code), parent) != parent:
                problems.append(f"state {code}: {ids[STATE, code]} and {parent}")
            elif parent not in macro_of_id:
                problems.append(f"state {parent}: no macro-region")
            else:
                macro_of_state[code] = macro_of_id[parent]
    _raise_for(problems, "dtb")
    return Regions(ids, macro_of_state)


def _raise_for(problems: Sequence[str], what: str) -> None:
    if problems:
        shown = "\n".join(f"- {p}" for p in problems[:30])
        raise PrepareError(f"{what}: {len(problems)} problem(s):\n{shown}")


#
# CHECKS
#


def check_figures(figures: Mapping[int, YearFigures], regions: Regions, expected: Expected) -> None:
    """The rules that span places and years. Raises ``PrepareError`` with every problem."""
    problems: list[str] = []
    if set(figures) != set(expected.municipalities):
        odd = sorted(set(figures) ^ set(expected.municipalities))
        problems.append(f"the years differ from the expected ones: {odd}")
    known = regions.codes(MUNICIPALITY)
    problems += [
        f"municipality {c}: not in the table, and not listed"
        for c in sorted(known - set(expected.absent) - _all_codes(figures))
    ]
    problems += [
        f"municipality {c}: listed as absent but in the table"
        for c in sorted(set(expected.absent) & _all_codes(figures))
    ]
    seen: set[str] = set()
    for year, found in sorted(figures.items()):
        places = {*found.figures, *((MUNICIPALITY, code) for code in found.unavailable)}
        problems += [f"{year}: {p} has no region id" for p in sorted(places - set(regions.ids))]
        for level in (COUNTRY, MACRO_REGION, STATE):
            if missing := sorted(regions.codes(level) - set(found.of(level))):
                problems.append(f"{year}: {level} has no figure for {missing}")
        municipalities = set(found.of(MUNICIPALITY))
        if lost := sorted(seen - municipalities):
            problems.append(f"{year}: municipalities that had a figure have none: {lost}")
        seen |= municipalities
        count = expected.municipalities.get(year)
        if len(municipalities) != count:
            problems.append(f"{year}: {len(municipalities)} municipalities, expected {count}")
        if found.blank != expected.blank.get(year, frozenset()):
            problems.append(f"{year}: blank columns {sorted(found.blank)}")
    _raise_for(problems, "figures")
    worst = measure(figures, regions)
    for name, (largest, where) in sorted(worst.items()):
        limit = expected.tolerance.get(name)
        if limit is None or largest > limit:
            problems.append(f"{name}: differs by {largest} at {where}, the limit is {limit}")
    _raise_for(problems, "sums")


def _all_codes(figures: Mapping[int, YearFigures]) -> set[str]:
    return {
        code for found in figures.values() for code in (*found.of(MUNICIPALITY), *found.unavailable)
    }


def measure(
    figures: Mapping[int, YearFigures], regions: Regions
) -> dict[str, tuple[int, tuple[object, ...]]]:
    """The largest absolute difference of each sum and identity, with where it happens.

    The keys are ``state`` (municipalities against their state), ``macro_region`` (states),
    ``country`` (macro-regions), ``gdp_identity`` (``gdp - gva - taxes_on_products``) and
    ``gva_parts`` (``gva`` minus its four parts). The values are in reais, and the place is
    ``(year, level, code, column)``.
    """
    worst: dict[str, tuple[int, tuple[object, ...]]] = {}

    def note(name: str, difference: int, where: tuple[object, ...]) -> None:
        if abs(difference) >= worst.get(name, (-1, ()))[0]:
            worst[name] = (abs(difference), where)

    for year, found in sorted(figures.items()):
        columns = [c for c in COLUMNS if c not in found.blank]
        state_of = {code: code[:2] for code in found.of(MUNICIPALITY)}
        for child, parent_of, level in (
            (MUNICIPALITY, state_of, STATE),
            (STATE, regions.macro_of_state, MACRO_REGION),
            (MACRO_REGION, dict.fromkeys(found.of(MACRO_REGION), COUNTRY_CODE), COUNTRY),
        ):
            sums: dict[str, Counter[str]] = {c: Counter() for c in columns}
            for code, cells in found.of(child).items():
                for column in columns:
                    sums[column][parent_of[code]] += cells[column]
            name = {STATE: "state", MACRO_REGION: "macro_region", COUNTRY: "country"}[level]
            for code, cells in found.of(level).items():
                for column in columns:
                    note(name, sums[column][code] - cells[column], (year, level, code, column))
        if not found.blank:
            for (level, code), cells in found.figures.items():
                gdp = cells[GDP] - cells["gva"] - cells["taxes_on_products"]
                parts = cells["gva"] - sum(cells[p] for p in PARTS)
                note("gdp_identity", gdp, (year, level, code, GDP))
                note("gva_parts", parts, (year, level, code, "gva"))
    return worst


#
# DERIVING THE TABLES
#


def source_name(year: int) -> str:
    """The ``sources.toml`` entry of a year."""
    return f"sidra-5938-{year}"


def _frame(schema: TableSchema, rows: Iterable[tuple[object, ...]]) -> pd.DataFrame:
    """A frame with the exact schema dtypes from rows in the column order of the schema."""
    specs = schema.storage_columns()
    columns: list[tuple[object, ...]] = list(zip(*rows, strict=True))
    return pd.DataFrame(
        {
            spec.name: pd.Series(list(values), dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
            for spec, values in zip(specs, columns, strict=True)
        }
    )


def prepare(
    root: Path,
    figures: Mapping[int, YearFigures],
    regions: Regions,
    expected: Expected = EXPECTED,
) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` included. Raises ``PrepareError``."""
    check_figures(figures, regions, expected)
    years = sorted(figures)
    prov = {year: n for n, year in enumerate(years, start=1)}

    def by_id(year: int) -> list[tuple[str, Mapping[str, int]]]:
        return sorted((regions.ids[p], cells) for p, cells in figures[year].figures.items())

    def row(cells: Mapping[str, int], columns: Sequence[str]) -> tuple[object, ...]:
        return tuple(cells.get(column) for column in columns)

    full = [year for year in years if not figures[year].blank]
    latest, latest_full = years[-1], full[-1]
    return {
        "series": _frame(
            _schema(root, "series"),
            [
                (rid, year, *row(cells, COLUMNS), prov[year])
                for year in years
                for rid, cells in by_id(year)
            ],
        ),
        "current": _frame(
            _schema(root, "current"),
            [(rid, cells[GDP], prov[latest]) for rid, cells in by_id(latest)],
        ),
        "current_components": _frame(
            _schema(root, "current_components"),
            [
                (rid, *row(cells, COMPONENTS), prov[latest_full])
                for rid, cells in by_id(latest_full)
            ],
        ),
        "_prov": _frame(
            PROV_SCHEMA, ((prov[y], source_name(y), f"{y}-12-31", "estimated") for y in years)
        ),
    }


#
# DRIVER
#


def _schema(root: Path, name: str) -> TableSchema:
    return load_schema(root / "schema" / f"{name}.schema.toml")


def load_figures(entries: Iterable[SourceEntry]) -> dict[int, YearFigures]:
    """Fetch the responses into the cache and parse them. Raises ``PrepareError``."""
    by_name = {entry.name: entry for entry in entries}
    wanted = {source_name(year): year for year in EXPECTED.municipalities}
    if odd := sorted(set(wanted) ^ set(by_name)):
        raise PrepareError(f"ibgegdp/sources.toml and the expected years differ in {odd}")
    return {
        year: parse_year(fetch(by_name[name], PROVIDER).read_bytes(), year)
        for name, year in wanted.items()
    }


def write(root: Path, frames: Mapping[str, pd.DataFrame], target: Path) -> list[Path]:
    """Write the generated tables with the codec; return the written paths."""
    written: list[Path] = []
    for name in sorted(frames):
        schema = PROV_SCHEMA if name == "_prov" else _schema(root, name)
        written += codec.write_table(frames[name], schema, target)
    return written


def _stale(root: Path, frames: Mapping[str, pd.DataFrame]) -> list[str]:
    """Names of the committed files that differ from a fresh write, or are unexpected."""
    with tempfile.TemporaryDirectory(prefix="mundi-ibgegdp-check-") as scratch:
        fresh = {path.name: path.read_bytes() for path in write(root, frames, Path(scratch))}
    committed = {path.name: path.read_bytes() for path in (root / "data").glob("*.csv")}
    return sorted(n for n in {*fresh, *committed} if fresh.get(n) != committed.get(n))


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed ibgegdp tables.")
    parser.add_argument("--check", action="store_true", help="fail if ibgegdp/data/ would change")
    args = parser.parse_args(argv)
    try:
        figures = load_figures(load_sources(ROOT / "sources.toml"))
        frames = prepare(ROOT, figures, load_regions(ROOT.parent / "dtb"))
        if not args.check:
            write(ROOT, frames, ROOT / "data")
        elif stale := _stale(ROOT, frames):
            print(f"prepare --check: out of date: {stale}", file=sys.stderr)
            return 1
        else:
            print("prepare --check: ibgegdp/data/ is up to date")
            return 0
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
