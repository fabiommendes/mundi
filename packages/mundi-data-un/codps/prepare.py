"""Prepare the committed ``codps`` schema and tables from the COD-PS files of OCHA and UNFPA.

This is the maintainer step (ADR 0004, 0012, 0015); neither the hatch hook nor ``r2 check`` runs
it. The raw inputs are the entries ``codps-<iso3>-adm0`` and ``codps-<iso3>-adm1`` of
``codps/sources.toml``: for each of 19 countries, the national CSV and the CSV of the first
administrative level of the Common Operational Dataset on population statistics, from the
Humanitarian Data Exchange. They are read from the sources cache (``MUNDI_CACHE_DIR``) and never
copied into git.

Four tables are edited by hand, in ``curated/``, and none of them is shipped:

* ``countries``: the reference year, the nature of the figures (projection or census count, each
  with its evidence), the open age group, the name column and the origin of the national row;
* ``units``: the region of each first-level unit of the files, found by name, or the reason it
  has none. The numbers of the P-codes are not the ones of ISO 3166-2, so no code is used;
* ``missing``: the first-level regions of the spine that have no unit in the files;
* ``exceptions``: the checks below that a country fails in its source, with the size of the gap.

Output, in ``codps/schema/`` and ``codps/data/``: ``current`` (one row per country and unit),
``_prov`` (one record per file) and ``_dropped`` (the units without a region).

Rules, each of which fails the step when broken:

* every file has a header of key columns (ADM0_*, ADM1_*, ISO3, Year) and of age columns
  ``F_``, ``M_`` and ``T_`` (female, male, total) of ``TL`` (all ages), of closed groups of five
  years and of one open group, the same for the three sexes. The one header error known, the
  column ``M_00Plus`` of the first level of Argentina (the male 100+), is fixed by name in
  ``HEADER_FIXES``; the pair ``00_00`` and ``01_04`` of Ecuador is added up as ``0_4``;
* every value is a whole number, and the year of the files, the open age and the P-code of the
  country are the ones of ``countries.csv``;
* the units of a file and the rows of ``units.csv`` are the same, with the same names; a unit has
  a region that is a first-level child of its country, or a reason; the regions are not repeated;
  a name that differs from the one of the spine needs a note; the first-level regions of the
  spine without a unit are those of ``missing.csv``;
* four checks on the figures, each failing with the largest gap in persons: ``sex_total`` (female
  plus male is the total of the row), ``sex_bins`` (the same for every age group), ``bins_total``
  (the age groups add up to the total of each sex) and ``units_national`` (the units, those
  without a region included, add up to the national file). A failure needs a row in
  ``exceptions.csv`` with the reason and the exact largest gap; a row whose check does not fail,
  or fails by another gap, fails the step. A national file that the units contradict is
  replaced by their sum, when ``countries.csv`` says so.

The numbers are the ones of the source. Only the groups are rearranged: the closed groups from
``0_4`` to ``95_99`` that the country publishes, and the open columns ``pop_<sex>_65``,
``pop_<sex>_80`` and ``pop_<sex>_100``, each the sum of the published groups from that age on,
empty where the groups of the country have no boundary at that age.

Run it from the repository root::

    uv run python packages/mundi-data-un/codps/prepare.py
    uv run python packages/mundi-data-un/codps/prepare.py --check

``--check`` regenerates everything apart and fails when ``codps/schema/`` or ``codps/data/``
differs.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import tempfile
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import pandas as pd
from mundi_build import codec
from mundi_build.schema import DROPPED_SCHEMA, PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceError, fetch, load_sources

__all__ = [
    "Country",
    "Lookup",
    "MundiLookup",
    "PrepareError",
    "Release",
    "SourceFile",
    "SourceRow",
    "main",
    "prepare",
    "read_source",
    "render_schema",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "codps"
BOOKKEEPING = {"_prov": PROV_SCHEMA, "_dropped": DROPPED_SCHEMA}

SEXES = {"F": "f", "M": "m"}
"""The sex prefixes of the source that are shipped, with the letter of the column; ``T`` (total)
is read to check the others and its age groups are not shipped."""
OPEN_AGES = (65, 80, 100)
"""The columns ``pop_<sex>_<age>``: the people of that age and older."""
LAST_CLOSED = 95
"""The last closed group is ``95_99``."""
CHECKS = ("sex_total", "sex_bins", "bins_total", "units_national")

HEADER_FIXES = {"codps-arg-adm1": {"M_00Plus": "M_100Plus"}}
"""Columns that the source spells wrong, by source: the male 100+ of the first level of
Argentina is ``M_00Plus``. The step fails when the wrong name is not in the file, and the totals
check fails when the fix is wrong."""

_AGE = re.compile(r"^([FMT])_(TL|(\d+)_(\d+)|(\d+)plus)$", re.IGNORECASE)
_KEY = re.compile(r"^(ADM[01]_[A-Z0-9_]+|ISO3|YEAR)$", re.IGNORECASE)
_WORDS = re.compile(r"\b(region|regiones|de|del|la|el|los|las)\b")


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""


class Lookup(Protocol):
    """What prepare needs from the spine."""

    def is_country(self, rid: str, /) -> bool | None:
        """Whether the region is a country; ``None`` when there is no region ``rid``."""
        ...

    def units(self, country: str, /) -> dict[str, str]:
        """The first-level children of the country: id to name."""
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

    def units(self, country: str, /) -> dict[str, str]:
        import mundi

        return {
            region.id: str(region.name)
            for region in mundi.region(country).children()
            if region.admin_level == 1
        }


@dataclass(frozen=True)
class Country:
    """A row of ``countries.csv``."""

    id: str
    iso3: str
    year: int
    year_in_file: bool
    ref: str
    nature: str
    top_open: int
    name_column: str
    national: str
    evidence: str


@dataclass(frozen=True)
class _Unit:
    """A row of ``units.csv``."""

    country: str
    pcode: str
    name: str
    id: str | None
    spine_name: str | None
    reason: str | None
    note: str | None


@dataclass(frozen=True)
class _Exception:
    """A row of ``exceptions.csv``."""

    country: str
    check: str
    max_gap: int
    reason: str


@dataclass(frozen=True)
class SourceRow:
    """A row of a file. ``line`` counts from 1 for the header.

    ``cells`` has the figures by sex (``F``, ``M``, ``T``) and age: ``TL`` for all ages, ``a_b``
    for a closed group and ``a+`` for the open one. ``pcode`` and ``name`` are those of the unit
    (empty in a national file); ``country`` is ``ADM0_PCODE``; ``year`` is ``None`` when the file
    has no year column.
    """

    line: int
    country: str
    pcode: str
    name: str
    year: int | None
    cells: Mapping[tuple[str, str], int]


@dataclass(frozen=True)
class SourceFile:
    """A file read: its rows and the lower bound of its open age group."""

    rows: Sequence[SourceRow]
    top_open: int
    has_year: bool = True


@dataclass(frozen=True)
class Release:
    """What prepare reads from the files: the national and the first-level file of each country,
    by source name (``codps-<iso3>-adm0``)."""

    files: Mapping[str, SourceFile] = field(default_factory=dict)


#
# READING THE SOURCE
#


def read_source(path: Path, source: str, name_column: str | None) -> SourceFile:
    """Read the CSV at ``path``; ``source`` is its entry in ``sources.toml``.

    ``name_column`` is the column with the name of the unit (a first-level file).

    Raises:
        PrepareError: the file does not have the expected layout or a value is not a whole number.
    """
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PrepareError(f"{source}: not UTF-8: {exc}") from None
    reader = csv.reader(io.StringIO(text, newline=""))
    header = [name.strip() for name in next(reader, [])]
    fixes = HEADER_FIXES.get(source, {})
    for wrong in sorted(set(fixes) - set(header)):
        raise PrepareError(f"{source}: HEADER_FIXES has {wrong}, which is not in the header")
    header = [fixes.get(name, name) for name in header]
    named = [name for name in header if name]
    if len(set(named)) != len(named):
        raise PrepareError(f"{source}: the header repeats a column")
    ages: dict[int, tuple[str, str]] = {}
    for at, name in enumerate(header):
        if name and (match := _AGE.match(name)):
            ages[at] = (match[1].upper(), _age(match))
        elif name and not _KEY.match(name):
            raise PrepareError(f"{source}: the column {name!r} is not a key nor an age column")
    keys = {name.upper(): at for at, name in enumerate(header) if name and at not in ages}
    for needed in ("ADM0_PCODE", *(("ADM1_PCODE", name_column.upper()) if name_column else ())):
        if needed not in keys:
            raise PrepareError(f"{source}: the file has no column {needed}")
    merge = _merge(source, ages)
    rows = [
        _row(source, reader.line_num, fields, header, ages, keys, merge, name_column)
        for fields in reader
        if any(cell.strip() for cell in fields)
    ]
    shapes = {tuple(sorted(row.cells)) for row in rows}
    if len(shapes) != 1:
        raise PrepareError(f"{source}: the rows do not have the same age groups")
    top = _check_groups(source, next(iter(shapes)))
    return SourceFile(rows, top, "YEAR" in keys)


def _age(match: re.Match[str]) -> str:
    if match[2].upper() == "TL":
        return "TL"
    if match[5] is not None:
        return f"{int(match[5])}+"
    return f"{int(match[3])}_{int(match[4])}"


def _merge(source: str, ages: Mapping[int, tuple[str, str]]) -> bool:
    """Whether the file has the groups ``0_0`` and ``1_4`` (Ecuador) that are added up as ``0_4``."""
    found = {age for _, age in ages.values()}
    has = {"0_0", "1_4"} <= found
    if ("0_0" in found) != ("1_4" in found):
        raise PrepareError(f"{source}: it has only one of the groups 0_0 and 1_4")
    return has


def _row(
    source: str,
    line: int,
    fields: Sequence[str],
    header: Sequence[str],
    ages: Mapping[int, tuple[str, str]],
    keys: Mapping[str, int],
    merge: bool,
    name_column: str | None,
) -> SourceRow:
    if len(fields) != len(header):
        raise PrepareError(f"{source} line {line}: {len(fields)} fields, not {len(header)}")
    for at, name in enumerate(header):
        if not name and fields[at].strip():
            raise PrepareError(f"{source} line {line}: a value under a column without a name")
    cells: dict[tuple[str, str], int] = {}
    for at, key in ages.items():
        text = fields[at].strip()
        if not text.isdigit():
            raise PrepareError(
                f"{source} line {line}: {header[at]} is not a whole number: {text!r}"
            )
        sex, age = key
        if merge and age in ("0_0", "1_4"):
            age = "0_4"
        cells[sex, age] = cells.get((sex, age), 0) + int(text)
    year = None
    if "YEAR" in keys:
        text = fields[keys["YEAR"]].strip()
        if not text.isdigit():
            raise PrepareError(f"{source} line {line}: the year is not a number: {text!r}")
        year = int(text)
    return SourceRow(
        line=line,
        country=fields[keys["ADM0_PCODE"]].strip(),
        pcode=fields[keys["ADM1_PCODE"]].strip() if "ADM1_PCODE" in keys else "",
        name=fields[keys[name_column.upper()]].strip() if name_column else "",
        year=year,
        cells=cells,
    )


def _check_groups(source: str, shape: tuple[tuple[str, str], ...]) -> int:
    """The age groups of the file: the same for each sex, contiguous, of five years, one open.

    Returns the lower bound of the open group.
    """
    by_sex = {sex: sorted(age for s, age in shape if s == sex) for sex in "FMT"}
    if not (by_sex["F"] == by_sex["M"] == by_sex["T"]) or "TL" not in by_sex["F"]:
        raise PrepareError(f"{source}: female, male and total do not have the same groups")
    groups = [age for age in by_sex["F"] if age != "TL"]
    opened = [age for age in groups if age.endswith("+")]
    closed = sorted(tuple(map(int, age.split("_"))) for age in groups if "_" in age)
    if len(opened) != 1:
        raise PrepareError(f"{source}: it needs one open age group, it has {opened}")
    top = int(opened[0][:-1])
    if [lo for lo, _ in closed] != list(range(0, top, 5)) or any(hi != lo + 4 for lo, hi in closed):
        raise PrepareError(f"{source}: the closed groups are not of five years from 0 to {top}")
    return top


#
# THE CURATED TABLES
#


def _read_curated(root: Path, name: str, fields: Iterable[str]) -> Iterator[tuple[Any, ...]]:
    folder = root / "curated"
    table = codec.read_table(load_schema(folder / f"{name}.schema.toml"), folder)
    cells: Any = table[list(fields)].astype(object)
    return cells.where(cells.notna(), None).itertuples(index=False, name=None)


def read_countries(root: Path) -> list[Country]:
    """The rows of ``countries.csv``, in order of the id."""
    rows = _read_curated(root, "countries", Country.__dataclass_fields__)
    return [
        Country(
            id=r[0],
            iso3=r[1],
            year=int(r[2]),
            year_in_file=bool(r[3]),
            ref=str(r[4])[:10],
            nature=r[5],
            top_open=int(r[6]),
            name_column=r[7],
            national=r[8],
            evidence=r[9],
        )
        for r in rows
    ]


def _read_units(root: Path) -> list[_Unit]:
    return [_Unit(*row) for row in _read_curated(root, "units", _Unit.__dataclass_fields__)]


def _read_missing(root: Path) -> dict[str, str]:
    return {row[0]: row[1] for row in _read_curated(root, "missing", ("id", "note"))}


def _read_exceptions(root: Path) -> dict[tuple[str, str], _Exception]:
    rows = _read_curated(root, "exceptions", _Exception.__dataclass_fields__)
    return {(r[0], r[1]): _Exception(r[0], r[1], int(r[2]), r[3]) for r in rows}


def source_names(country: Country) -> tuple[str, str]:
    """The entries of ``sources.toml`` of a country: the national and the first-level file."""
    return f"codps-{country.iso3}-adm0", f"codps-{country.iso3}-adm1"


#
# THE CHECKS
#


def _plain(name: str) -> str:
    """The name without accents, case, punctuation and the words region, de, del, la, el."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", _WORDS.sub(" ", re.sub(r"['’]", "", text)))


def _check_files(countries: Sequence[Country], release: Release) -> Iterator[str]:
    wanted = {name for country in countries for name in source_names(country)}
    for name in sorted(release.files.keys() - wanted):
        yield f"{name} is not the file of a country of countries.csv"
    for country in countries:
        national, units = (release.files.get(name) for name in source_names(country))
        for name, file in zip(source_names(country), (national, units), strict=True):
            if file is None:
                yield f"{name} is not in the release"
                continue
            where = f"{name}"
            if file.top_open != country.top_open:
                yield f"{where}: the open group is {file.top_open}+, countries.csv has {country.top_open}"
            if file.has_year != country.year_in_file:
                yield f"{where}: year column is {file.has_year}, countries.csv has {country.year_in_file}"
            for row in file.rows:
                if row.country != country.id:
                    yield f"{where} line {row.line}: ADM0_PCODE is {row.country!r}, not {country.id}"
                if row.year is not None and row.year != country.year:
                    yield f"{where} line {row.line}: year {row.year}, countries.csv has {country.year}"
        if national is not None and len(national.rows) != 1:
            yield f"{source_names(country)[0]} has {len(national.rows)} rows, not one"
        if units is not None and len({r.pcode for r in units.rows}) != len(units.rows):
            yield f"{source_names(country)[1]} repeats a P-code"


def _check_units(
    countries: Sequence[Country],
    release: Release,
    units: Sequence[_Unit],
    missing: Mapping[str, str],
    lookup: Lookup,
) -> Iterator[str]:
    by_country: dict[str, dict[str, _Unit]] = {}
    for unit in units:
        by_country.setdefault(unit.country, {})[unit.pcode] = unit
    for extra in sorted(by_country.keys() - {c.id for c in countries}):
        yield f"units.csv: {extra} is not a country of countries.csv"
    covered: set[str] = set()
    children: set[str] = set()
    for country in countries:
        if lookup.is_country(country.id) is not True:
            yield f"countries.csv: {country.id} is not a country of the spine"
            continue
        spine = lookup.units(country.id)
        children |= spine.keys()
        file = release.files.get(source_names(country)[1])
        rows = by_country.get(country.id, {})
        found = {row.pcode: row for row in file.rows} if file else {}
        for pcode in sorted(found.keys() - rows.keys()):
            yield f"{country.id} {pcode} ({found[pcode].name}) has no row in units.csv"
        for pcode in sorted(rows.keys() - found.keys()):
            yield f"units.csv: {country.id} {pcode} is not a unit of the source"
        for pcode in sorted(rows.keys() & found.keys()):
            row = rows[pcode]
            where = f"units.csv: {country.id} {pcode} ({row.name})"
            if row.name != found[pcode].name:
                yield f"{where}: the source has {found[pcode].name!r}"
            yield from (f"{where}: {problem}" for problem in _check_unit(row, spine))
            if row.id is not None:
                if row.id in covered:
                    yield f"{where}: {row.id} is the region of another unit"
                covered.add(row.id)
    for rid in sorted(children - covered - missing.keys()):
        yield f"{rid} has no unit in the files and is not in missing.csv"
    for rid in sorted(missing.keys() & covered):
        yield f"missing.csv: {rid} has a unit"
    for rid in sorted(missing.keys() - children):
        yield f"missing.csv: {rid} is not a first-level region of a country of countries.csv"


def _check_unit(unit: _Unit, spine: Mapping[str, str]) -> Iterator[str]:
    if (unit.id is None) == (unit.reason is None):
        yield "needs either an id or a reason"
        return
    if unit.id is None:
        if unit.note is None:
            yield "a unit without a region needs a note"
        return
    if unit.id not in spine:
        yield f"{unit.id} is not a first-level region of the country in the spine"
    elif unit.spine_name is None:
        yield "needs the spine_name that was checked by hand"
    elif _plain(unit.name) != _plain(unit.spine_name) and unit.note is None:
        yield f"the name differs from the spine ({unit.spine_name!r}): a note must say why"


def _gaps(country: Country, release: Release) -> Iterator[tuple[str, int, str]]:
    """Every gap of the four checks of a country that is not zero: check, size and place."""
    national, units = (release.files.get(name) for name in source_names(country))
    if national is None or units is None:
        return
    for file in (national, units):
        for row in file.rows:
            place = f"{row.pcode or country.id} line {row.line}"
            cells = row.cells
            ages = sorted({age for _, age in cells})
            totals = {sex: cells[sex, "TL"] for sex in "FMT"}
            yield "sex_total", cells["F", "TL"] + cells["M", "TL"] - totals["T"], place
            for age in ages:
                if age == "TL":
                    continue
                gap = cells["F", age] + cells["M", age] - cells["T", age]
                yield "sex_bins", gap, f"{place} {age}"
            for sex in "FMT":
                added = sum(cells[sex, age] for age in ages if age != "TL")
                yield "bins_total", added - totals[sex], f"{place} {sex}"
    for key in national.rows[0].cells:
        added = sum(row.cells[key] for row in units.rows)
        yield "units_national", added - national.rows[0].cells[key], "".join(key)


def _check_figures(
    countries: Sequence[Country],
    release: Release,
    exceptions: Mapping[tuple[str, str], _Exception],
) -> Iterator[str]:
    ids = {c.id for c in countries}
    for country_id, check in sorted(exceptions):
        if country_id not in ids:
            yield f"exceptions.csv: {country_id} is not a country of countries.csv"
    for country in countries:
        worst: dict[str, tuple[int, str]] = {}
        for check, gap, place in _gaps(country, release):
            if abs(gap) > worst.get(check, (0, ""))[0]:
                worst[check] = (abs(gap), place)
        for check in CHECKS:
            seen, place = worst.get(check, (0, ""))
            known = exceptions.get((country.id, check))
            if known is None and seen:
                yield (
                    f"{country.id}: {check} fails by {seen} persons ({place}); "
                    "fix the source or add a row to exceptions.csv"
                )
            elif known is not None and known.max_gap != seen:
                yield (
                    f"exceptions.csv: {country.id} {check} has max_gap {known.max_gap}, "
                    f"the source has {seen}"
                )


#
# THE SCHEMA
#


def _ages() -> list[str]:
    return [f"{lo}_{lo + 4}" for lo in range(0, LAST_CLOSED + 1, 5)]


def _columns() -> list[tuple[str, str, bool]]:
    """Every shipped column of ``current`` as (name, doc, census): both kinds, in order."""
    columns: list[tuple[str, str, bool]] = []
    for census in (False, True):
        kind = "census count" if census else "projection"
        columns += [
            ("population", f"Total population, both sexes ({kind}).", census),
            ("population_f", f"Female population ({kind}).", census),
            ("population_m", f"Male population ({kind}).", census),
        ]
        for sex, letter in (("male", "m"), ("female", "f")):
            for age in _ages():
                low, high = age.split("_")
                doc = f"{sex.capitalize()} population aged {low}-{high} ({kind}). Empty where the country has a group that starts at {low} and goes on past {high}."
                columns.append((f"pop_{letter}_{age}", doc, census))
            for old in OPEN_AGES:
                doc = (
                    f"{sex.capitalize()} population aged {old} and over ({kind}): the sum of the "
                    f"published age groups from {old} on. Empty where the groups of the country "
                    f"have no boundary at {old}."
                )
                columns.append((f"pop_{letter}_{old}", doc, census))
    return columns


def _name(name: str, census: bool) -> str:
    return f"census_{name}" if census else name


def render_schema() -> str:
    """The text of ``current.schema.toml``."""
    lines = [
        "# Generated by codps/prepare.py: do not edit.",
        "# Population by sex and age of 19 countries of Latin America and their first-level units,",
        "# from the COD-PS files of OCHA and UNFPA. One row per region. A country has projections",
        "# (population and pop_*) or census counts (census_*), never both; the reference year",
        "# differs by country and mundi.provenance gives it. The figures are the ones of the source.",
        'primary_key = ["id"]',
        'territory_basis = "as_reported"',
        "mixed_source = true",
        "mixed_ref = true",
        "",
        "[[columns]]",
        'name = "id"',
        'dtype = "string"',
        "nullable = false",
        f"doc = {json.dumps('A country, or one of its first-level units.')}",
    ]
    for name, doc, census in _columns():
        lines += [
            "",
            "[[columns]]",
            f"name = {json.dumps(_name(name, census))}",
            'dtype = "Int64"',
            'unit = "persons"',
            f"doc = {json.dumps(doc, ensure_ascii=False)}",
        ]
    return "\n".join(lines) + "\n"


def _load_schema(text: str) -> TableSchema:
    with tempfile.TemporaryDirectory(prefix="mundi-codps-schema-") as scratch:
        path = Path(scratch) / "current.schema.toml"
        path.write_text(text, "utf-8")
        return load_schema(path)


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


def _figures(cells: Mapping[tuple[str, str], int], census: bool) -> dict[str, int]:
    """The shipped columns of one row, by name."""
    out: dict[str, int] = {}
    prefix = "census_" if census else ""
    out[f"{prefix}population"] = cells["T", "TL"]
    out[f"{prefix}population_f"] = cells["F", "TL"]
    out[f"{prefix}population_m"] = cells["M", "TL"]
    lowers = {int(age.split("_")[0] if "_" in age else age[:-1]) for _, age in cells if age != "TL"}
    for sex, letter in SEXES.items():
        for (s, age), value in cells.items():
            if s == sex and "_" in age:
                out[f"{prefix}pop_{letter}_{age}"] = value
        for old in OPEN_AGES:
            if old in lowers:
                out[f"{prefix}pop_{letter}_{old}"] = sum(
                    value
                    for (s, age), value in cells.items()
                    if s == sex and age != "TL" and int(age.split("_")[0].rstrip("+")) >= old
                )
    return out


def _summed(file: SourceFile) -> dict[tuple[str, str], int]:
    total: dict[tuple[str, str], int] = {}
    for row in file.rows:
        for key, value in row.cells.items():
            total[key] = total.get(key, 0) + value
    return total


def prepare(root: Path, release: Release, lookup: Lookup) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` and ``_dropped`` included.

    Raises:
        PrepareError: one of the rules of the module is broken.
    """
    countries = read_countries(root)
    units = _read_units(root)
    problems = [
        *_check_files(countries, release),
        *_check_units(countries, release, units, _read_missing(root), lookup),
        *_check_figures(countries, release, _read_exceptions(root)),
    ]
    _raise(problems)

    region = {(u.country, u.pcode): u for u in units}
    schema = _load_schema(render_schema())
    rows: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    prov: list[dict[str, Any]] = []
    for country in countries:
        census = country.nature == "census"
        method = "observed" if census else "projected"
        ids: dict[str, int] = {}
        for name in source_names(country):
            prov.append({"source_id": name, "ref": country.ref, "method": method})
            ids[name] = len(prov)
        national, first = (release.files[name] for name in source_names(country))
        cells = national.rows[0].cells if country.national == "file" else _summed(first)
        used = ids[source_names(country)[0 if country.national == "file" else 1]]
        rows.append({"id": country.id, **_figures(cells, census), "_prov": used})
        for row in first.rows:
            unit = region[country.id, row.pcode]
            if unit.id is None:
                dropped.append(
                    {
                        "source_id": source_names(country)[1],
                        "row": row.line,
                        "reason": str(unit.reason),
                        "raw": f"ADM1_PCODE={row.pcode}; name={row.name}; "
                        f"T_TL={row.cells['T', 'TL']}",
                    }
                )
                continue
            rows.append(
                {
                    "id": unit.id,
                    **_figures(row.cells, census),
                    "_prov": ids[source_names(country)[1]],
                }
            )
    for record, number in zip(prov, range(1, len(prov) + 1), strict=True):
        record["prov"] = number
    _check_exclusive(rows)
    return {
        "current": _frame(schema, rows),
        "_dropped": _frame(DROPPED_SCHEMA, dropped),
        "_prov": _frame(PROV_SCHEMA, prov),
    }


def _check_exclusive(rows: Iterable[Mapping[str, Any]]) -> None:
    both = [
        row["id"]
        for row in rows
        if any(k.startswith("census_") for k in row) and any(k.startswith("pop") for k in row)
    ]
    _raise([f"{rid} has projections and census counts" for rid in both])


def _raise(problems: Sequence[str]) -> None:
    if problems:
        shown = "\n".join(f"- {p}" for p in problems[:30])
        more = f"\n- and {len(problems) - 30} more" if len(problems) > 30 else ""
        raise PrepareError(f"{len(problems)} problem(s):\n{shown}{more}")


#
# DRIVER
#


def write(frames: Mapping[str, pd.DataFrame], target: Path) -> list[Path]:
    """Write ``schema/`` and ``data/`` in ``target``; return the paths, relative to it."""
    for folder in ("schema", "data"):
        (target / folder).mkdir(exist_ok=True)
    text = render_schema()
    path = target / "schema" / "current.schema.toml"
    path.write_text(text, "utf-8")
    schema = _load_schema(text)
    written = [path]
    for name in sorted(frames):
        written += codec.write_table(frames[name], BOOKKEEPING.get(name) or schema, target / "data")
    return [path.relative_to(target) for path in written]


def stale(root: Path, frames: Mapping[str, pd.DataFrame]) -> list[str]:
    """The committed files that differ from a fresh write, are missing or are unexpected."""
    committed = {
        path.relative_to(root): path.read_bytes()
        for pattern in ("schema/*.schema.toml", "data/*.csv")
        for path in root.glob(pattern)
    }
    with tempfile.TemporaryDirectory(prefix="mundi-codps-check-") as scratch:
        target = Path(scratch)
        fresh = {path: (target / path).read_bytes() for path in write(frames, target)}
    return sorted(
        path.as_posix()
        for path in committed.keys() | fresh.keys()
        if committed.get(path) != fresh.get(path)
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed codps schema and tables.")
    parser.add_argument(
        "--check", action="store_true", help="fail if codps/schema/ or codps/data/ would change"
    )
    args = parser.parse_args(argv)
    try:
        entries = {entry.name: entry for entry in load_sources(ROOT / "sources.toml")}
        files: dict[str, SourceFile] = {}
        for country in read_countries(ROOT):
            for level, name in zip(("adm0", "adm1"), source_names(country), strict=True):
                entry = entries.get(name)
                if entry is None:
                    raise PrepareError(f"sources.toml has no entry {name}")
                column = country.name_column if level == "adm1" else None
                files[name] = read_source(fetch(entry, PROVIDER), name, column)
        extra = sorted(entries.keys() - files.keys())
        if extra:
            raise PrepareError(f"sources.toml has entries that no country uses: {extra}")
        frames = prepare(ROOT, Release(files), MundiLookup())
        if not args.check:
            write(frames, ROOT)
        different = stale(ROOT, frames)
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    if different:
        print(f"prepare: out of date: {different}", file=sys.stderr)
        return 1
    if args.check:
        print("prepare --check: codps/schema/ and codps/data/ are up to date")
        return 0
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
