"""Prepare the committed ``wpp`` tables from WPP 2024 and its January 2026 Togo update.

This is the maintainer step (ADR 0004, 0008, 0012); neither the hatch hook nor ``r2 check``
runs it. The raw inputs are the two files of ``wpp/sources.toml``, fetched into the sources
cache (``MUNDI_CACHE_DIR``) and never copied into git:

* the medium variant by 5-year age group and sex, 1950-2100, with every location of WPP;
* the interim update of 19 January 2026, whose medium file holds the corrected Togo. Every
  Togo row of the first file is replaced by it. The update leaves the aggregates alone, so the
  World row of the first file is stale; ``XX`` is the sum of the countries instead, and the
  World row is only used to check that sum (a stale Togo is no excuse for a wrong world).

Outputs, in ``wpp/data/``: ``series`` (total population, historic), ``series_male`` and
``series_female`` (the 21 age bins, historic frames), ``current`` (the reference year, all
columns) and ``_prov``. The schemas are the hand-kept files of ``wpp/schema/``.

Rules, each of which fails the step when broken:

* a location maps to a spine id by its M49 code and its ISO codes, never by its name; the
  codes that resolve agree, the id is a current country, no two locations share an id;
* values are thousands of persons with at most three decimals; a scaled value that is not an
  integer fails, nothing is rounded (ADR 0004);
* every location has every year of 1950-2100 and every one of the 21 age bins, once;
* the corrected Togo replaces exactly the Togo rows of the first file.

Run it from the repository root::

    MUNDI_CACHE_DIR=... uv run python packages/mundi-data-un/wpp/prepare.py
    MUNDI_CACHE_DIR=... uv run python packages/mundi-data-un/wpp/prepare.py --check

``--check`` regenerates in memory and fails when ``wpp/data/`` differs.
"""

# pandas-stubs types most frame operations as unions (Series | DataFrame | scalar), which no
# annotation here can narrow; the frames are checked by the tests instead.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportCallIssue=false
# pyright: reportReturnType=false

from __future__ import annotations

import argparse
import io
import re
import sys
import tempfile
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
import numpy.typing as npt
import pandas as pd
from mundi_build import codec
from mundi_build.schema import PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceEntry, SourceError, fetch, load_sources

__all__ = [
    "Lookup",
    "MundiLookup",
    "PrepareError",
    "Sources",
    "main",
    "prepare",
    "thousands_to_persons",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "wpp"
MAIN_SOURCE = "wpp-2024"
UPDATE_SOURCE = "wpp-2024-togo-update"
UPDATE_MEMBER = "WPP2024_PopulationByAge5GroupSex_Medium_Update.csv"
UPDATE_MEMBER_MAX_BYTES = 10 * 1024 * 1024
REFERENCE_YEAR = 2026
"""The year of the ``current`` table: an explicit input, recorded in the provenance."""
FIRST_YEAR = 1950
LAST_ESTIMATE_YEAR = 2023
LAST_YEAR = 2100
BIN_STARTS = tuple(range(0, 101, 5))
TOGO_LOC_ID = "768"
WORLD_LOC_ID = "900"
WORLD_ID = "XX"
WORLD_TOLERANCE = 100
"""Persons per cell: WPP rounds every figure on its own, so its World row differs from the sum of
its countries by up to 56 persons (measured on the 2024 files before the Togo update)."""
DERIVED = "derived:sum_children"
SEXES = {"m": "PopMale", "f": "PopFemale"}
SERIES_TABLES = {"m": "series_male", "f": "series_female"}
TABLES = ("series", "series_male", "series_female", "current")
USECOLS = [
    "LocID",
    "ISO3_code",
    "ISO2_code",
    "LocTypeName",
    "Location",
    "Variant",
    "Time",
    "AgeGrpStart",
    "PopMale",
    "PopFemale",
    "PopTotal",
]
VALUE_COLUMNS = ("PopMale", "PopFemale", "PopTotal")
COUNTRY = "Country/Area"
WORLD = "World"
_THOUSANDS = re.compile(r"^(\d+)(?:\.(\d+))?$")
_DECIMALS = 3

Ints = npt.NDArray[np.int64]


class PrepareError(Exception):
    """An input is wrong; the message lists every problem found."""


class Lookup(Protocol):
    """What prepare needs from the spine."""

    def code(self, query: str) -> str:
        """The id for a code. Raises ``LookupError`` when there is none."""
        ...

    def is_current_country(self, region_id: str) -> bool:
        """True for a spine region of type country that is valid today."""
        ...


class MundiLookup:
    """The installed spine, through the public core."""

    def code(self, query: str) -> str:
        import mundi

        return mundi.code(query)

    def is_current_country(self, region_id: str) -> bool:
        import mundi

        found = mundi.region(region_id)
        return found["type"] == "country" and found["valid_to"] is None


@dataclass(frozen=True)
class Sources:
    """The raw tables as strings, as read from the cached files."""

    main: pd.DataFrame
    update: pd.DataFrame


#
# READING
#


def read_sources(entries: Mapping[str, SourceEntry]) -> Sources:
    """Fetch the two files into the sources cache and read them. Raises ``PrepareError``."""
    missing = sorted({MAIN_SOURCE, UPDATE_SOURCE} - set(entries))
    if missing:
        raise PrepareError(f"wpp/sources.toml has no entry {missing}")
    main_path = fetch(entries[MAIN_SOURCE], PROVIDER)
    update_path = fetch(entries[UPDATE_SOURCE], PROVIDER)
    with zipfile.ZipFile(update_path) as archive:
        try:
            info = archive.getinfo(UPDATE_MEMBER)
        except KeyError:
            raise PrepareError(f"{update_path.name} has no member {UPDATE_MEMBER}") from None
        if info.file_size > UPDATE_MEMBER_MAX_BYTES:
            raise PrepareError(f"{UPDATE_MEMBER} is {info.file_size} bytes, expected a small file")
        update_bytes = archive.read(info)
    return Sources(
        main=_read_csv(main_path, "gzip"),
        update=_read_csv(io.BytesIO(update_bytes), None),
    )


def _read_csv(source: Path | io.BytesIO, compression: str | None) -> pd.DataFrame:
    """Read the columns used as strings. The BOM goes with ``utf-8-sig``, and the ISO2 code of
    Namibia stays ``NA`` because no token is a missing value (``keep_default_na=False``)."""
    frame = pd.read_csv(
        source,
        compression=compression,
        encoding="utf-8-sig",
        usecols=USECOLS,
        dtype=str,
        keep_default_na=False,
        na_filter=False,
    )
    return frame[frame["LocTypeName"].isin([COUNTRY, WORLD])].reset_index(drop=True)


#
# SCALING
#


def thousands_to_persons(values: pd.Series, what: str) -> Ints:
    """Persons from a column of thousands written with at most three decimals.

    Works on the decimal text, so no float is involved. Raises ``PrepareError`` for text that
    is not a plain non-negative decimal, or whose value in persons is not an integer.

    Example:
        >>> thousands_to_persons(pd.Series(["1422584.932", "5", "0.5"]), "x").tolist()
        [1422584932, 5000, 500]
    """
    parts = values.str.extract(_THOUSANDS)
    bad = parts[0].isna()
    if bad.any():
        raise PrepareError(f"{what}: not a decimal number: {values[bad].head(3).tolist()}")
    fraction = parts[1].fillna("")
    fractional = fraction.str[_DECIMALS:].str.strip("0") != ""
    if fractional.any():
        raise PrepareError(
            f"{what}: not a whole number of persons: {values[fractional].head(3).tolist()}"
        )
    digits = parts[0] + fraction.str[:_DECIMALS].str.ljust(_DECIMALS, "0")
    return digits.astype("int64").to_numpy()


def _numeric(frame: pd.DataFrame, what: str) -> pd.DataFrame:
    """Frame with ``year`` and ``start`` as ints and the three values in persons."""
    out = pd.DataFrame(
        {
            "loc_id": frame["LocID"],
            "year": pd.to_numeric(frame["Time"], errors="raise").astype("int64"),
            "start": pd.to_numeric(frame["AgeGrpStart"], errors="raise").astype("int64"),
        }
    )
    for column in VALUE_COLUMNS:
        out[column] = thousands_to_persons(frame[column], f"{what} {column}")
    return out


#
# MAPPING TO THE SPINE
#


def resolve_locations(frame: pd.DataFrame, lookup: Lookup) -> dict[str, str]:
    """Location id (M49) to spine id for every country or area of ``frame``.

    The M49 code, the ISO alpha-2 code and the ISO alpha-3 code are each looked up when the
    spine knows them (Kosovo has no M49 code in the spine, only its user-assigned ``XK``). The
    codes that resolve must agree. Raises ``PrepareError``.
    """
    problems: list[str] = []
    ids: dict[str, str] = {}
    owner: dict[str, str] = {}
    places = frame[frame["LocTypeName"] == COUNTRY]
    places = places[["LocID", "ISO2_code", "ISO3_code", "Location"]].drop_duplicates()
    for loc_id, iso2, iso3, name in places.itertuples(index=False):
        queries = {"M49": loc_id.zfill(3), "ISO2": iso2, "ISO3": iso3}
        found = _resolved(lookup, queries)
        label = f"{loc_id} ({name})"
        if not found:
            problems.append(f"{label}: no code resolves in the spine: {queries}")
        elif len(set(found.values())) > 1:
            problems.append(f"{label}: the codes disagree: {found}")
        else:
            chosen = next(iter(found.values()))
            if not lookup.is_current_country(chosen):
                problems.append(f"{label}: {chosen} is not a current country of the spine")
            elif chosen in owner:
                problems.append(f"{label}: {chosen} is also {owner[chosen]}")
            else:
                ids[loc_id] = chosen
                owner[chosen] = label
    if problems:
        raise PrepareError("\n".join(problems))
    return ids


def _resolved(lookup: Lookup, queries: Mapping[str, str]) -> dict[str, str]:
    """The ids that the non-empty codes of ``queries`` resolve to, by kind of code."""
    found: dict[str, str] = {}
    for kind, query in queries.items():
        if query:
            try:
                found[kind] = lookup.code(query)
            except LookupError:
                pass
    return found


#
# JOINING THE TWO FILES
#


def apply_togo_update(main: pd.DataFrame, update: pd.DataFrame) -> pd.DataFrame:
    """The countries of ``main`` with Togo replaced by the update; raises ``PrepareError``."""
    problems: list[str] = []
    if sorted(set(update["LocID"])) != [TOGO_LOC_ID]:
        problems.append(f"the update holds locations {sorted(set(update['LocID']))}, not Togo")
    if set(update["LocTypeName"]) != {COUNTRY} or set(update["Variant"]) != {"Medium"}:
        problems.append("the update is not the medium variant of one country or area")
    old = main[main["LocID"] == TOGO_LOC_ID]
    if set(old["Variant"]) != {"Medium"}:
        problems.append("Togo of the main file is not the medium variant")
    keys = ["Time", "AgeGrpStart"]
    if set(map(tuple, old[keys].values)) != set(map(tuple, update[keys].values)):
        problems.append("the update and the main file differ in the years or ages of Togo")
    if problems:
        raise PrepareError("\n".join(problems))
    return pd.concat([main[main["LocID"] != TOGO_LOC_ID], update], ignore_index=True)


def check_world_row(main: pd.DataFrame) -> None:
    """The World row of the main file against the sum of its countries, in persons per cell.

    The check runs before the Togo update is applied, because the World row has the stale
    Togo too. Raises ``PrepareError``.
    """
    countries = main[main["LocTypeName"] == COUNTRY]
    world = main[main["LocTypeName"] == WORLD]
    if sorted(set(world["LocID"])) != [WORLD_LOC_ID]:
        raise PrepareError(f"expected the one World location {WORLD_LOC_ID}")
    keys = ["year", "start"]
    total = _numeric(countries, "countries").groupby(keys)[list(VALUE_COLUMNS)].sum()
    row = _numeric(world, "World").set_index(keys)[list(VALUE_COLUMNS)].sort_index()
    if not row.index.equals(total.index):
        raise PrepareError("the World row and the countries cover different years or ages")
    worst = int((row - total).abs().to_numpy().max())
    if worst > WORLD_TOLERANCE:
        raise PrepareError(f"World differs from its countries by {worst} persons in a cell")


#
# DERIVING THE TABLES
#


@dataclass(frozen=True)
class Population:
    """Persons by region, year, sex and age bin, for the countries and ``XX``.

    ``bins[sex]`` has one row per ``(id, year)`` of ``index`` and one column per bin start.
    """

    index: pd.MultiIndex
    bins: Mapping[str, pd.DataFrame]
    total: pd.Series


def build_population(countries: pd.DataFrame, ids: Mapping[str, str]) -> Population:
    """Countries by spine id, ``XX`` added as their sum. Raises ``PrepareError``."""
    numbers = _numeric(countries, "population")
    numbers["id"] = countries["LocID"].map(ids)
    keys = ["id", "year", "start"]
    if numbers.duplicated(keys).any():
        raise PrepareError("a location repeats a year and age bin")
    years = range(FIRST_YEAR, LAST_YEAR + 1)
    complete = pd.MultiIndex.from_product([sorted(set(ids.values())), years, BIN_STARTS])
    if not pd.MultiIndex.from_frame(numbers[keys]).sort_values().equals(complete.sort_values()):
        raise PrepareError(f"a location lacks a year of {years} or an age bin of {BIN_STARTS}")
    world = numbers.assign(id=WORLD_ID).groupby(keys, as_index=False)[list(VALUE_COLUMNS)].sum()
    both = pd.concat([numbers.drop(columns="loc_id"), world]).set_index(keys).sort_index()
    bins = {sex: both[column].unstack("start").sort_index(axis=1) for sex, column in SEXES.items()}
    total = both["PopTotal"].groupby(["id", "year"]).sum()
    return Population(index=bins["m"].index, bins=bins, total=total)


Triple = tuple[str, str, str]


def provenance_of(id_: str, year: int, togo_id: str) -> Triple:
    """The ``(source_id, ref, method)`` of one row: values are on 1 July of the year."""
    ref = f"{year}-07-01"
    if id_ == WORLD_ID:
        return (MAIN_SOURCE, ref, DERIVED)
    method = "estimated" if year <= LAST_ESTIMATE_YEAR else "projected"
    return (UPDATE_SOURCE if id_ == togo_id else MAIN_SOURCE, ref, method)


def _typed(schema: TableSchema, columns: Mapping[str, object]) -> pd.DataFrame:
    """A frame whose columns have exactly the schema dtypes (``_prov`` last)."""
    return pd.DataFrame(
        {
            spec.name: pd.Series(columns[spec.name], dtype=spec.pandas_dtype())
            for spec in schema.storage_columns()
        }
    )


def build_tables(
    population: Population, schemas: Mapping[str, TableSchema], togo_id: str, reference_year: int
) -> dict[str, pd.DataFrame]:
    """The committed tables by name, ``_prov`` included."""
    ids = population.index.get_level_values("id")
    years = population.index.get_level_values("year")
    triples = [provenance_of(i, int(y), togo_id) for i, y in zip(ids, years, strict=True)]
    ordered = sorted(set(triples), key=lambda t: (t[1], t[0], t[2]))
    number = {triple: n for n, triple in enumerate(ordered, start=1)}
    prov = np.array([number[t] for t in triples], dtype="int64")
    key = {"id": ids.to_numpy(), "year": years.to_numpy()}
    wide: dict[str, dict[str, object]] = {}
    for sex, frame in population.bins.items():
        table = SERIES_TABLES[sex]
        bins = schemas[table].bins
        assert bins is not None, f"{table} is a frame"
        names = bins.columns
        wide[table] = {
            **key,
            **{n: frame[s].to_numpy() for n, s in zip(names, BIN_STARTS, strict=True)},
            "_prov": prov,
        }
    series = {**key, "population": population.total.reindex(population.index).to_numpy()}
    out = {
        "series": _typed(schemas["series"], {**series, "_prov": prov}),
        **{t: _typed(schemas[t], c) for t, c in wide.items()},
    }
    out["current"] = _current(out, reference_year, schemas["current"])
    out["_prov"] = pd.DataFrame(
        {
            "prov": pd.Series(range(1, len(ordered) + 1), dtype="Int64"),
            "source_id": pd.Series([t[0] for t in ordered], dtype=_prov_dtype("source_id")),
            "ref": pd.Series([t[1] for t in ordered], dtype=_prov_dtype("ref")),
            "method": pd.Series([t[2] for t in ordered], dtype=_prov_dtype("method")),
        }
    )
    return out


def _prov_dtype(column: str) -> pd.StringDtype:
    return PROV_SCHEMA.column(column).pandas_dtype()  # pyright: ignore[reportReturnType]


def _current(
    tables: Mapping[str, pd.DataFrame], reference_year: int, schema: TableSchema
) -> pd.DataFrame:
    """The rows of the reference year of the three historic tables, side by side."""
    picked = {
        name: frame[frame["year"] == reference_year].set_index("id")
        for name, frame in tables.items()
    }
    if picked["series"].empty:
        raise PrepareError(f"reference year {reference_year} is not in {FIRST_YEAR}-{LAST_YEAR}")
    joined = pd.concat(
        [picked["series"][["population"]], picked["series_male"], picked["series_female"]], axis=1
    )
    prov = picked["series"]["_prov"]
    values = {c: joined[c] for c in joined.columns if c not in ("year", "_prov")}
    columns = {"id": joined.index.to_numpy(), **{k: v.to_numpy() for k, v in values.items()}}
    return _typed(schema, {**columns, "_prov": prov.to_numpy()})


#
# DRIVER
#


def load_schemas(root: Path) -> dict[str, TableSchema]:
    """The hand-kept schemas of ``wpp/schema/`` by table name."""
    return {name: load_schema(root / "schema" / f"{name}.schema.toml") for name in TABLES}


def prepare(
    root: Path, lookup: Lookup, *, reference_year: int = REFERENCE_YEAR
) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name. Raises ``PrepareError`` or ``SourceError``."""
    entries = {e.name: e for e in load_sources(root / "sources.toml")}
    sources = read_sources(entries)
    ids = resolve_locations(sources.main, lookup)
    check_world_row(sources.main)
    countries = apply_togo_update(sources.main, sources.update)
    population = build_population(countries[countries["LocTypeName"] == COUNTRY], ids)
    return build_tables(population, load_schemas(root), ids[TOGO_LOC_ID], reference_year)


def write(root: Path, frames: Mapping[str, pd.DataFrame], target: Path | None = None) -> list[Path]:
    """Write the tables with the codec into ``target``, by default ``wpp/data/``."""
    directory = target or root / "data"
    directory.mkdir(parents=True, exist_ok=True)
    schemas = load_schemas(root)
    written: list[Path] = []
    for name in sorted(frames):
        schema = PROV_SCHEMA if name == "_prov" else schemas[name]
        written += codec.write_table(frames[name], schema, directory)
    return written


def _stale(root: Path, frames: Mapping[str, pd.DataFrame]) -> list[str]:
    """Names of the files whose committed bytes differ from a fresh write, or are unexpected."""
    with tempfile.TemporaryDirectory(prefix="mundi-wpp-check-") as scratch:
        fresh = {p.name: p.read_bytes() for p in write(root, frames, Path(scratch))}
    committed = {p.name: p for p in (root / "data").glob("*.csv")}
    stale = [
        n for n, data in fresh.items() if n not in committed or committed[n].read_bytes() != data
    ]
    return sorted(stale + [n for n in committed if n not in fresh])


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed wpp tables.")
    parser.add_argument("--root", type=Path, default=ROOT, help="the wpp directory")
    parser.add_argument("--reference-year", type=int, default=REFERENCE_YEAR)
    parser.add_argument("--check", action="store_true", help="fail if data/ would change")
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    try:
        frames = prepare(root, MundiLookup(), reference_year=args.reference_year)
        if args.check:
            stale = _stale(root, frames)
            if stale:
                print(f"prepare --check: out of date: {stale}", file=sys.stderr)
                return 1
            print("prepare --check: data/ is up to date")
            return 0
        write(root, frames)
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
