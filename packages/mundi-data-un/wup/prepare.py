"""Prepare the committed ``wup`` schemas and tables from the World Urbanization Prospects 2025.

This is the maintainer step (ADR 0004, 0005, 0012, 0014); neither the hatch hook nor ``r2 check``
runs it. The only raw input is the entry ``wup-2025`` of ``wup/sources.toml``, the gzip of the
cities of the Degree of Urbanization: one row per city and year, 1975 to 2050. It is read from
the sources cache (``MUNDI_CACHE_DIR``) and never copied into git.

The ids are the codes of the source, verbatim (RFC on the ids of the cities): ``XX-WUP:7303`` is
the ``City_Code`` 7303. Nothing is minted.

Outputs, in ``wup/data/`` (the schemas in ``wup/schema/`` are edited by hand and read here):

* ``region``: one city per code, type ``city``, with the country of the source in ``country_id``;
* ``relation``: the overlay ``wup_country``, city to country, one row per city;
* ``aliases``: the name that follows the name of a capital, kind ``common_name``;
* ``current``: the cities that have a row in 2025, with the columns of the region universe;
* ``series``: population and area of every city in every fifth year, 1975 to 2050;
* ``_prov``: one record per year, ``estimated`` up to 2025 and ``projected`` after it.

``code_systems.csv`` and ``relations.csv`` are edited by hand.

Rules, each of which fails the step when broken:

* every column of the source is read or in ``NOT_SHIPPED`` with its reason, and every column that
  is read is there;
* a ``City_Code`` is an integer of 1 to 5 digits with one name and one country; a country has one
  ``LocID``, one ISO 3166-1 alpha-3 code and one name; a city has no repeated or missing year
  between its first and its last, and the years are 1975 to 2050;
* the id of a country is its ISO alpha-2 code, which must be a current country of the spine, and
  its alpha-3 code and its ``LocID`` must resolve to the same one (Kosovo, ``XK``, has neither
  in the spine and is excused);
* ``Pop`` is in thousands with at most three decimals, so the population in persons is exact;
* the capital flag is 0 or 1, the plausibility is high, moderate or low, and ``TimeMid`` is the
  year plus one half (population on 1 July).

The names. Only the trailing ``(alias)`` of a city that the source flags as a capital in some
year is split off: ``Tōkyō (Tokyo)`` is the name ``Tōkyō`` and the alias ``Tokyo``. Elsewhere the
parenthesis is part of the name (``Frankfurt (Oder)``, ``Halle (Saale)``, ``Shīr Khān (3)``), so
the name stays as the source writes it. Names that repeat in a country stay as they are: the id
tells the cities apart.

The numbers are the ones of the source: nothing is rounded, computed or interpolated. The years
between two steps of five are interpolations in the source, so they are not shipped.

Run it from the repository root::

    uv run python packages/mundi-data-un/wup/prepare.py
    uv run python packages/mundi-data-un/wup/prepare.py --check

``--check`` regenerates everything apart and fails when ``wup/data/`` differs.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import math
import re
import sys
import tempfile
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import IO, Any, Protocol

import pandas as pd
from mundi_build import codec
from mundi_build.schema import PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceError, fetch, load_sources

__all__ = [
    "City",
    "Lookup",
    "MundiLookup",
    "PrepareError",
    "Release",
    "Step",
    "main",
    "prepare",
    "read_release",
    "split_name",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "wup"
SOURCE = "wup-2025"
SCOPE = "XX-WUP"
RELATION = "wup_country"
FIRST_YEAR, LAST_YEAR, STEP = 1975, 2050, 5
LAST_ESTIMATE = 2025
"""The values up to this year are estimates and after it projections; it is the year of
``current``."""
MAX_CODE = 99_999
"""A ``City_Code`` has 1 to 5 digits, as the code system ``XX-WUP`` declares."""
NO_NUMERIC_CODE = {
    "XK": "Kosovo has a user-assigned alpha-2 code in ISO 3166-1, and no alpha-3 or numeric code"
}
"""Countries of the spine whose alpha-3 code and ``LocID`` of the source the spine cannot resolve."""
PLAUSIBILITY = {"High": "high", "Moderate": "moderate", "Low": "low"}

READ_COLUMNS = (
    "LocID",
    "Location",
    "ISO3_Code",
    "ISO2_Code",
    "City_Code",
    "City_Name",
    "Capital",
    "Year",
    "TimeMid",
    "PWCent_Latitude",
    "PWCent_Longitude",
    "Pop_plausibility",
    "Pop",
    "AREA_km2",
    "Pop_density",
    "BU_km2",
)
"""The columns that ``prepare`` reads."""
NOT_SHIPPED = {
    "Notes": "a code of a note that the file does not define",
    **dict.fromkeys(
        ("Pop_1Jan", "AREA_km2_1Jan", "BU_km2_1Jan", "BU_m2_per_capita_1Jan"),
        "the same quantity on 1 January; the values on 1 July are shipped",
    ),
    **dict.fromkeys(
        (
            "percPop_1Jan",
            "percAREA_km2_1Jan",
            "percBU_km2_1Jan",
            "percPop",
            "percAREA_km2",
            "percBU_km2",
        ),
        "a share of the country, which anyone can compute",
    ),
    "BU_m2_per_capita": "a ratio of two shipped columns",
    **dict.fromkeys(
        (
            "Pop_rate",
            "AREA_km2_rate",
            "BU_km2_rate",
            "percPop_rate",
            "percAREA_km2_rate",
            "percBU_km2_rate",
        ),
        "a growth rate, which anyone can compute",
    ),
}
"""Columns of the source that are not shipped, each with the reason. A column that is in neither
this table nor ``READ_COLUMNS`` fails the step."""

_ALIASED = re.compile(r"^(?P<name>.+?) \((?P<alias>[^()]+)\)$")


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""


class Lookup(Protocol):
    """What prepare needs from the spine."""

    def resolve(self, code: str, /) -> str | None:
        """The region of a code or number; ``None`` when there is none."""
        ...

    def is_country(self, rid: str, /) -> bool | None:
        """Whether the region is a current country; ``None`` when there is no region ``rid``."""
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
            region = mundi.region(rid)
        except UnknownRegion:
            return None
        return region.type == "country" and region.valid_to is None


@dataclass(frozen=True)
class Country:
    """A country of the source, as its first row writes it."""

    iso2: str
    iso3: str
    loc_id: str
    name: str


@dataclass
class City:
    """A city of the source. ``years`` are all of its years, in the order of the file."""

    code: int
    name: str
    country: str
    line: int
    capital: bool = False
    years: list[int] = field(default_factory=list[int])


@dataclass(frozen=True)
class Step:
    """The row of a city in a year that is a multiple of five. ``population`` is in persons."""

    code: int
    year: int
    population: int
    area: float
    density: float
    built_up: float
    latitude: float
    longitude: float
    plausibility: str
    capital: bool


@dataclass(frozen=True)
class Release:
    """What prepare reads from the data file."""

    columns: Sequence[str]
    countries: Mapping[str, Country]
    cities: Mapping[int, City]
    steps: Sequence[Step]


#
# READING THE SOURCE
#


def read_release(path: Path) -> Release:
    """Read the gzip at ``path``.

    Raises:
        PrepareError: the file does not have the expected layout, or a row is not valid.
    """
    try:
        with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
            return _read(stream)
    except (UnicodeDecodeError, gzip.BadGzipFile, EOFError) as exc:
        raise PrepareError(f"{path.name} is not a gzip of UTF-8 text: {exc}") from None


def _read(stream: IO[str]) -> Release:
    reader = csv.reader(stream)
    columns = next(reader, [])
    problems = list(_check_header(columns))
    _raise(problems)
    countries: dict[str, Country] = {}
    cities: dict[int, City] = {}
    steps: list[Step] = []
    seen: set[tuple[int, int]] = set()
    for fields in reader:
        line = reader.line_num
        if len(fields) != len(columns):
            problems.append(f"line {line}: {len(fields)} fields, not {len(columns)}")
            continue
        row = dict(zip(columns, fields, strict=True))
        try:
            step = _read_row(row, line, countries, cities, seen)
        except PrepareError as exc:
            problems.append(str(exc))
            continue
        if step is not None:
            steps.append(step)
    _raise(problems)
    return Release(columns, countries, cities, steps)


def _check_header(columns: Sequence[str]) -> Iterable[str]:
    if len(set(columns)) != len(columns):
        yield f"the header repeats a column: {sorted(c for c in columns if columns.count(c) > 1)}"
    known = {*READ_COLUMNS, *NOT_SHIPPED}
    for name in columns:
        if name not in known:
            yield f"the source has the column {name!r}, which is not read nor excused"
    for name in READ_COLUMNS:
        if name not in columns:
            yield f"the source has no column {name!r}"
    for name in sorted(set(NOT_SHIPPED) - set(columns)):
        yield f"NOT_SHIPPED: {name} is not a column of the source"


def _read_row(
    row: Mapping[str, str],
    line: int,
    countries: dict[str, Country],
    cities: dict[int, City],
    seen: set[tuple[int, int]],
) -> Step | None:
    """Check a row and keep what it adds; the row of a year that is not a step has no ``Step``."""
    where = f"line {line}"
    code = _integer(row["City_Code"], f"{where}: City_Code")
    year = _integer(row["Year"], f"{where}: Year")
    if not 1 <= code <= MAX_CODE:
        raise PrepareError(f"{where}: City_Code {code} is not of 1 to {MAX_CODE}")
    if not FIRST_YEAR <= year <= LAST_YEAR:
        raise PrepareError(f"{where}: Year {year} is not in {FIRST_YEAR} to {LAST_YEAR}")
    if row["TimeMid"] != f"{year}.5":
        raise PrepareError(f"{where}: TimeMid is {row['TimeMid']!r}, not {year}.5")
    if (code, year) in seen:
        raise PrepareError(f"{where}: city {code} repeats the year {year}")
    seen.add((code, year))

    country = Country(row["ISO2_Code"], row["ISO3_Code"], row["LocID"], row["Location"])
    if not all((country.iso2, country.iso3, country.loc_id, country.name)):
        raise PrepareError(f"{where}: the country of the row has an empty field")
    first = countries.setdefault(country.iso2, country)
    if first != country:
        raise PrepareError(f"{where}: the country {country.iso2} is {country}, not {first}")
    name = unicodedata.normalize("NFC", row["City_Name"])
    if not name or name != name.strip():
        raise PrepareError(f"{where}: City_Name {row['City_Name']!r} is empty or has spaces")
    city = cities.setdefault(code, City(code, name, country.iso2, line))
    if (city.name, city.country) != (name, country.iso2):
        raise PrepareError(
            f"{where}: city {code} is {name!r} in {country.iso2}, "
            f"not {city.name!r} in {city.country} (line {city.line})"
        )
    capital = _flag(row["Capital"], f"{where}: Capital")
    city.capital = city.capital or capital
    city.years.append(year)
    if year % STEP:
        return None
    plausibility = PLAUSIBILITY.get(row["Pop_plausibility"])
    if plausibility is None:
        raise PrepareError(f"{where}: Pop_plausibility {row['Pop_plausibility']!r} is unknown")
    population = _persons(row["Pop"], f"{where}: Pop")
    area = _number(row["AREA_km2"], f"{where}: AREA_km2")
    if population <= 0 or area <= 0:
        raise PrepareError(f"{where}: population and area must be positive")
    return Step(
        code,
        year,
        population,
        area,
        _number(row["Pop_density"], f"{where}: Pop_density"),
        _number(row["BU_km2"], f"{where}: BU_km2"),
        _number(row["PWCent_Latitude"], f"{where}: PWCent_Latitude"),
        _number(row["PWCent_Longitude"], f"{where}: PWCent_Longitude"),
        plausibility,
        capital,
    )


def _integer(text: str, what: str) -> int:
    if not text.isascii() or not text.isdigit():
        raise PrepareError(f"{what} is not a whole number: {text!r}")
    return int(text)


def _flag(text: str, what: str) -> bool:
    if text not in ("0", "1"):
        raise PrepareError(f"{what} is {text!r}, not 0 or 1")
    return text == "1"


def _number(text: str, what: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise PrepareError(f"{what} is not a number: {text!r}") from None
    if not math.isfinite(value):
        raise PrepareError(f"{what} is not finite: {text!r}")
    return value


def _persons(text: str, what: str) -> int:
    """Thousands, with at most three decimals, as whole persons."""
    try:
        thousands = Decimal(text)
    except InvalidOperation:
        raise PrepareError(f"{what} is not a number: {text!r}") from None
    persons = thousands * 1000
    if not persons.is_finite() or persons != persons.to_integral_value():
        raise PrepareError(f"{what} {text!r} does not give a whole number of persons")
    return int(persons)


def split_name(name: str, *, capital: bool) -> tuple[str, str | None]:
    """The name and the alias of ``City_Name``.

    Only a trailing ``(alias)`` of a capital is split off, so ``("Tōkyō", "Tokyo")`` for
    ``Tōkyō (Tokyo)``. Any other parenthesis is part of the name.
    """
    found = _ALIASED.match(name) if capital else None
    if found is None:
        return name, None
    return found["name"], found["alias"]


#
# THE CHECKS
#


def _check_countries(release: Release, lookup: Lookup) -> Iterable[str]:
    for iso2, country in sorted(release.countries.items()):
        where = f"{iso2} ({country.name})"
        if lookup.is_country(iso2) is not True:
            yield f"{where}: {iso2} is not a current country of the spine"
            continue
        if iso2 in NO_NUMERIC_CODE:
            continue
        for kind, code in (("ISO3_Code", country.iso3), ("LocID", country.loc_id)):
            found = lookup.resolve(code)
            if found != iso2:
                yield f"{where}: {kind} {code} is {found}, not {iso2}"


def _check_cities(release: Release) -> Iterable[str]:
    steps = {(s.code, s.year) for s in release.steps}
    for code, city in sorted(release.cities.items()):
        where = f"city {code} ({city.name})"
        years = sorted(city.years)
        if years != list(range(years[0], years[-1] + 1)):
            yield f"{where}: the years of the source have a gap: {years[0]} to {years[-1]}"
        if not any((code, year) in steps for year in years):
            yield f"{where}: no year that is a multiple of {STEP}"
        if city.country not in release.countries:
            yield f"{where}: unknown country {city.country}"


def _raise(problems: Sequence[str]) -> None:
    if problems:
        shown = "\n".join(f"- {p}" for p in problems[:30])
        more = f"\n... and {len(problems) - 30} more" if len(problems) > 30 else ""
        raise PrepareError(f"{len(problems)} problem(s):\n{shown}{more}")


#
# DERIVING THE TABLES
#


def _schema(root: Path, name: str) -> TableSchema:
    return load_schema(root / "schema" / f"{name}.schema.toml")


def _frame(schema: TableSchema, rows: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
    """A frame with the exact schema dtypes (``_prov`` last) from row dicts."""
    listed = list(rows)
    return pd.DataFrame(
        {
            spec.name: pd.Series([row.get(spec.name) for row in listed], dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
            for spec in schema.storage_columns()
        }
    )


def city_id(code: int) -> str:
    """The region id of a ``City_Code``."""
    return f"{SCOPE}:{code}"


def prepare(root: Path, release: Release, lookup: Lookup) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` included.

    Raises:
        PrepareError: one of the rules of the module is broken.
    """
    _raise([*_check_countries(release, lookup), *_check_cities(release)])
    if not any(step.year == LAST_ESTIMATE for step in release.steps):
        raise PrepareError(f"no city has a row in {LAST_ESTIMATE}")

    regions: list[dict[str, Any]] = []
    relation: list[dict[str, Any]] = []
    aliases: list[dict[str, Any]] = []
    for code, city in sorted(release.cities.items()):
        name, alias = split_name(city.name, capital=city.capital)
        rid = city_id(code)
        regions.append(
            {
                "id": rid,
                "name": name,
                "type": "city",
                "country_id": city.country,
                "short_code": str(code),
                "_prov": LAST_ESTIMATE,
            }
        )
        relation.append(
            {"child": rid, "parent": city.country, "relation": RELATION, "_prov": LAST_ESTIMATE}
        )
        if alias is not None:
            aliases.append(
                {"alias": unicodedata.normalize("NFC", alias), "kind": "common_name", "id": rid,
                 "source": SOURCE, "_prov": LAST_ESTIMATE}
            )  # fmt: skip

    ordered = sorted(release.steps, key=lambda step: (step.code, step.year))
    series = [
        {
            "id": city_id(s.code),
            "year": s.year,
            "population": s.population,
            "area": s.area,
            "_prov": s.year,
        }
        for s in ordered
    ]
    current = [
        {
            "id": city_id(s.code),
            "population": s.population,
            "area": s.area,
            "density": s.density,
            "built_up_area": s.built_up,
            "latitude": s.latitude,
            "longitude": s.longitude,
            "is_capital": s.capital,
            "population_plausibility": s.plausibility,
            "_prov": s.year,
        }
        for s in ordered
        if s.year == LAST_ESTIMATE
    ]
    # Only the year of `ref` has a meaning: the population is the one on 1 July.
    prov = [
        {
            "prov": year,
            "source_id": SOURCE,
            "ref": f"{year}-07-01",
            "method": "estimated" if year <= LAST_ESTIMATE else "projected",
        }
        for year in range(FIRST_YEAR, LAST_YEAR + 1, STEP)
    ]
    rows = {
        "region": regions,
        "relation": relation,
        "aliases": aliases,
        "current": current,
        "series": series,
    }
    return {
        **{name: _frame(_schema(root, name), values) for name, values in rows.items()},
        "_prov": _frame(PROV_SCHEMA, prov),
    }


#
# DRIVER
#

HAND_EDITED = ("code_systems.csv", "relations.csv")


def write(root: Path, frames: Mapping[str, pd.DataFrame], target: Path) -> list[Path]:
    """Write ``data/`` in ``target``; return the paths, relative to it."""
    (target / "data").mkdir(exist_ok=True)
    written: list[Path] = []
    for name in sorted(frames):
        schema = PROV_SCHEMA if name == "_prov" else _schema(root, name)
        written += codec.write_table(frames[name], schema, target / "data")
    return [path.relative_to(target) for path in written]


def stale(root: Path, frames: Mapping[str, pd.DataFrame]) -> list[str]:
    """The committed files that differ from a fresh write, are missing or are unexpected."""
    committed = {
        path.relative_to(root): path.read_bytes()
        for path in root.glob("data/*.csv")
        if path.name not in HAND_EDITED
    }
    with tempfile.TemporaryDirectory(prefix="mundi-wup-check-") as scratch:
        target = Path(scratch)
        fresh = {path: (target / path).read_bytes() for path in write(root, frames, target)}
    return sorted(
        path.as_posix()
        for path in committed.keys() | fresh.keys()
        if committed.get(path) != fresh.get(path)
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed wup tables.")
    parser.add_argument("--check", action="store_true", help="fail if wup/data/ would change")
    args = parser.parse_args(argv)
    try:
        entries = {entry.name: entry for entry in load_sources(ROOT / "sources.toml")}
        release = read_release(fetch(entries[SOURCE], PROVIDER))
        frames = prepare(ROOT, release, MundiLookup())
        if not args.check:
            write(ROOT, frames, ROOT)
        different = stale(ROOT, frames)
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    if different:
        print(f"prepare: out of date: {different}", file=sys.stderr)
        return 1
    if args.check:
        print("prepare --check: wup/data/ is up to date")
        return 0
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
