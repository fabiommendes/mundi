"""Prepare the committed ``ibgepop`` tables from the IBGE population estimates (SIDRA 6579).

This is the maintainer step (ADR 0004, 0008, 0012); neither the hatch hook nor ``r2 check``
runs it. The raw inputs are the entries of ``ibgepop/sources.toml``, one response of the IBGE
aggregates API per year, fetched into the sources cache (``MUNDI_CACHE_DIR``) and never copied
into git. The regions come from the committed tables of ``dtb``, never from an installed file.

Outputs, in ``ibgepop/data/``: ``series`` (every year, historic), ``current`` (the latest year)
and ``_prov`` (one row per year). The schemas are the hand-kept files of ``ibgepop/schema/``.

The figures of the four levels (Brazil, macro-regions, states, municipalities) are shipped as
published. The sums across levels are checked, never used to fill or correct a level.

The reference date is 1 July. The API does not say it, but IBGE's own spreadsheets do, for each
of the 22 years (``https://ftp.ibge.gov.br/Estimativas_de_Populacao/``).

Rules, each of which fails the step when broken:

* a response holds the one variable, year and unit asked for, and each place once;
* every place maps to a region of ``dtb`` or a state, and every year has Brazil, all the
  macro-regions and all the states;
* a figure is a positive whole number. Of the markers of SIDRA only ``...`` (not available) is
  accepted, only for a municipality, and only before its first figure: the row is then absent.
  ``-`` (zero), ``..`` (not applicable) and ``X`` (withheld) are unexpected here;
* each year has the expected number of municipalities;
* states add up to macro-regions and those to Brazil; municipalities add up to their state,
  except for the differences listed in ``Expected``, which must match exactly.

Run it from the repository root::

    uv run python packages/mundi-data-ibge/ibgepop/prepare.py
    uv run python packages/mundi-data-ibge/ibgepop/prepare.py --check

``--check`` regenerates in memory and fails when ``ibgepop/data/`` differs.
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
from typing import Any

import pandas as pd
from mundi_build import codec
from mundi_build.schema import PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceEntry, SourceError, fetch, load_sources

__all__ = [
    "EXPECTED",
    "Expected",
    "PrepareError",
    "Regions",
    "YearEstimates",
    "check_estimates",
    "load_regions",
    "main",
    "parse_year",
    "prepare",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "ibgepop"
VARIABLE = "9324"
UNIT = "Pessoas"
COUNTRY, MACRO_REGION, STATE, MUNICIPALITY = LEVELS = ("N1", "N2", "N3", "N6")
"""The territorial levels of SIDRA that the table has."""
COUNTRY_CODE = "1"
NOT_AVAILABLE = "..."
TABLES = ("series", "current")

_FIGURE = re.compile(r"[1-9][0-9]*")

Place = tuple[str, str]
"""A level of SIDRA and an IBGE code; the code alone repeats (Brazil and Norte are both 1)."""


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""


@dataclass(frozen=True)
class Expected:
    """What the reviewed responses contain; a new response that differs fails the step.

    ``municipalities`` is the number of municipalities with a figure, by year; its keys are the
    years of the series. ``state_gaps`` maps ``(year, state code)`` to the sum of the
    municipalities minus the published figure of the state, where that is not zero.
    """

    municipalities: Mapping[int, int]
    state_gaps: Mapping[tuple[int, str], int] = field(default_factory=dict)


EXPECTED = Expected(
    municipalities={
        **dict.fromkeys((2001, 2002, 2003), 5560),
        **dict.fromkeys((2004, 2005, 2006), 5564),
        **dict.fromkeys((2008, 2009, 2011), 5565),
        **dict.fromkeys((*range(2012, 2022), 2024), 5570),
        **dict.fromkeys((2025, 2026), 5571),
    },
    # Each gap is the population of the municipalities that enter the table in that year.
    state_gaps={
        (2004, "22"): 2561,  # Aroeiras do Itaim
        (2004, "50"): 2908,  # Figueirão
        (2004, "51"): 6499,  # Ipiranga do Norte 2445, Itanhangá 4054
        (2008, "22"): 7817,  # Nazária
        (2012, "15"): 15018,  # Mojuí dos Campos
        (2012, "42"): 20552,  # Pescaria Brava 9416, Balneário Rincão 11136
        (2012, "43"): 2578,  # Pinto Bandeira
        (2012, "50"): 4723,  # Paraíso das Águas
    },
)


@dataclass(frozen=True)
class Regions:
    """The region ids of the places of SIDRA, and the macro-region code of each state code."""

    ids: Mapping[Place, str]
    macro_of_state: Mapping[str, str]

    def codes(self, level: str) -> set[str]:
        """The IBGE codes known for a level."""
        return {code for found, code in self.ids if found == level}


@dataclass(frozen=True)
class YearEstimates:
    """The figures of one year, and the municipalities that have none (``...``)."""

    figures: Mapping[Place, int]
    unavailable: frozenset[str]

    def of(self, level: str) -> dict[str, int]:
        """The figures of one level by IBGE code."""
        return {code: value for (found, code), value in self.figures.items() if found == level}


#
# READING
#


def parse_year(payload: bytes, year: int) -> YearEstimates:
    """The figures of one response of the API. Raises ``PrepareError``."""
    try:
        (variable,) = json.loads(payload)
        (result,) = variable["resultados"]
        series: list[dict[str, Any]] = result["series"]
        if (variable["id"], variable["unidade"]) != (VARIABLE, UNIT) or result["classificacoes"]:
            raise PrepareError(f"{year}: not the variable {VARIABLE} in {UNIT}, unclassified")
        cells = [
            ((row["localidade"]["nivel"]["id"], row["localidade"]["id"]), row["serie"])
            for row in series
        ]
    except (ValueError, KeyError, TypeError) as exc:
        raise PrepareError(f"{year}: the response does not hold one variable: {exc!r}") from exc

    problems = [f"{place}: repeated" for place, n in Counter(p for p, _ in cells).items() if n > 1]
    figures: dict[Place, int] = {}
    unavailable: set[str] = set()
    for (level, code), by_year in cells:
        text = by_year.get(str(year))
        if level not in LEVELS or list(by_year) != [str(year)]:
            problems.append(f"{level} {code}: unexpected level or years {list(by_year)}")
        elif level == MUNICIPALITY and text == NOT_AVAILABLE:
            unavailable.add(code)
        elif isinstance(text, str) and _FIGURE.fullmatch(text):
            figures[level, code] = int(text)
        else:
            problems.append(f"{level} {code}: {text!r} is not a figure")
    _raise_for(problems, str(year))
    return YearEstimates(figures, frozenset(unavailable))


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


def check_estimates(
    estimates: Mapping[int, YearEstimates], regions: Regions, expected: Expected
) -> None:
    """The rules that span places and years. Raises ``PrepareError`` with every problem."""
    problems: list[str] = []
    if set(estimates) != set(expected.municipalities):
        odd = sorted(set(estimates) ^ set(expected.municipalities))
        problems.append(f"the years differ from the expected ones: {odd}")
    seen: set[str] = set()
    for year, found in sorted(estimates.items()):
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
    _raise_for(problems, "estimates")
    for year, found in sorted(estimates.items()):
        problems += _sum_problems(year, found, regions, expected)
    _raise_for(problems, "sums")


def _sum_problems(
    year: int, found: YearEstimates, regions: Regions, expected: Expected
) -> list[str]:
    """The differences between a level and the one below that ``expected`` does not list."""

    def total(level: str, parent_of: Mapping[str, str]) -> Counter[str]:
        sums: Counter[str] = Counter()
        for code, value in found.of(level).items():
            sums[parent_of[code]] += value
        return sums

    def compare(level: str, sums: Mapping[str, int], gaps: Mapping[str, int]) -> list[str]:
        return [
            f"{year}: {level} {code} has {value}, its parts {sums[code]}"
            for code, value in found.of(level).items()
            if sums[code] - value != gaps.get(code, 0)
        ]

    state_of = {code: code[:2] for code in found.of(MUNICIPALITY)}
    gaps = {state: gap for (y, state), gap in expected.state_gaps.items() if y == year}
    country_of = dict.fromkeys(found.of(MACRO_REGION), COUNTRY_CODE)
    return [
        *compare(STATE, total(MUNICIPALITY, state_of), gaps),
        *compare(MACRO_REGION, total(STATE, regions.macro_of_state), {}),
        *compare(COUNTRY, total(MACRO_REGION, country_of), {}),
    ]


#
# DERIVING THE TABLES
#


def source_name(year: int) -> str:
    """The ``sources.toml`` entry of a year."""
    return f"sidra-6579-{year}"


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
    estimates: Mapping[int, YearEstimates],
    regions: Regions,
    expected: Expected = EXPECTED,
) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` included. Raises ``PrepareError``."""
    check_estimates(estimates, regions, expected)
    years = sorted(estimates)
    prov = {year: n for n, year in enumerate(years, start=1)}

    def by_id(year: int) -> list[tuple[str, int]]:
        return sorted((regions.ids[p], value) for p, value in estimates[year].figures.items())

    latest = years[-1]
    return {
        "series": _frame(
            _schema(root, "series"),
            sorted((rid, year, value, prov[year]) for year in years for rid, value in by_id(year)),
        ),
        "current": _frame(
            _schema(root, "current"),
            ((rid, value, prov[latest]) for rid, value in by_id(latest)),
        ),
        "_prov": _frame(
            PROV_SCHEMA, ((prov[y], source_name(y), f"{y}-07-01", "estimated") for y in years)
        ),
    }


#
# DRIVER
#


def _schema(root: Path, name: str) -> TableSchema:
    return load_schema(root / "schema" / f"{name}.schema.toml")


def load_estimates(entries: Iterable[SourceEntry]) -> dict[int, YearEstimates]:
    """Fetch the responses into the cache and parse them. Raises ``PrepareError``."""
    by_name = {entry.name: entry for entry in entries}
    wanted = {source_name(year): year for year in EXPECTED.municipalities}
    if odd := sorted(set(wanted) ^ set(by_name)):
        raise PrepareError(f"ibgepop/sources.toml and the expected years differ in {odd}")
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
    with tempfile.TemporaryDirectory(prefix="mundi-ibgepop-check-") as scratch:
        fresh = {path.name: path.read_bytes() for path in write(root, frames, Path(scratch))}
    committed = {path.name: path.read_bytes() for path in (root / "data").glob("*.csv")}
    return sorted(n for n in {*fresh, *committed} if fresh.get(n) != committed.get(n))


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed ibgepop tables.")
    parser.add_argument("--check", action="store_true", help="fail if ibgepop/data/ would change")
    args = parser.parse_args(argv)
    try:
        estimates = load_estimates(load_sources(ROOT / "sources.toml"))
        frames = prepare(ROOT, estimates, load_regions(ROOT.parent / "dtb"))
        if not args.check:
            write(ROOT, frames, ROOT / "data")
        elif stale := _stale(ROOT, frames):
            print(f"prepare --check: out of date: {stale}", file=sys.stderr)
            return 1
        else:
            print("prepare --check: ibgepop/data/ is up to date")
            return 0
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
