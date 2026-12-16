"""Prepare the committed ``censo2022`` tables from SIDRA table 9514 (Census 2022).

This is the maintainer step (ADR 0004, 0008, 0012); neither the hatch hook nor ``r2 check``
runs it. The raw inputs are the API responses of ``censo2022/sources.toml``, fetched into the
sources cache (``MUNDI_CACHE_DIR``) and never copied into git. That file explains how the
requests are split to stay below the size limit of the API.

Outputs, in ``censo2022/data/``: ``census`` (the total and the 5-year bins by sex, one row per
region) and ``_prov``. The schema is the hand-kept file of ``censo2022/schema/``.

The figures of Brazil, the macro-regions, the states and the municipalities are the published
ones. No level is computed from another; the sums are only checks.

The reference date is 2022-08-01. IBGE counts the residents of the night of 31 July to
1 August 2022 and writes the date as "1º de agosto de 2022, data de referência" (technical note
of the names release, https://censo2022.ibge.gov.br/nomes/nota_tecnica/notatecnica.pdf).

Rules, each of which fails the step when broken:

* a response has the variable, period, categories and unit expected, and every place has one
  value for every sex and age, in one response only;
* ``-`` is an exact zero, and any other text that is not a positive integer fails. SIDRA defines
  ``..`` as not applicable, ``...`` as not available, ``X`` as withheld and ``0`` as a zero that
  comes from rounding; the pinned responses have none of them, so a new one needs a decision;
* a code maps to a region of the committed ``dtb`` and spine tables that was valid on the
  reference date, with the same name for macro-regions and states, and every such region has a
  row. A municipality created later has no row;
* bins add up to the total of each sex, and the two sexes to the published total of each bin;
* municipalities add up to their state, states to their macro-region and these to Brazil, in
  every sex and age.

The release breaks none of the sums, so there is no list of exceptions.

Run it from the repository root::

    uv run python packages/mundi-data-ibge/censo2022/prepare.py
    uv run python packages/mundi-data-ibge/censo2022/prepare.py --check

``--check`` regenerates in memory and fails when ``censo2022/data/`` differs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from mundi_build import codec
from mundi_build.schema import PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceError, fetch, load_sources

__all__ = [
    "Place",
    "PrepareError",
    "Territory",
    "check_sums",
    "main",
    "parse_count",
    "parse_response",
    "prepare",
    "read_territory",
    "territory_of",
]

ROOT = Path(__file__).resolve().parent
DTB_ROOT = ROOT.parent / "dtb"
SPINE_ROOT = ROOT.parent.parent / "mundi-spine"
PROVIDER = "censo2022"
REFERENCE_DATE = dt.date(2022, 8, 1)
PERIOD = "2022"
VARIABLE = ("93", "População residente", "Pessoas")

SEX, AGE, DECLARATION = "2", "287", "286"
"""SIDRA classifications; the third is the form of declaration of the age."""
BOTH, MALE, FEMALE = "Total", "Homens", "Mulheres"
SEX_CODES = {"6794": BOTH, "4": MALE, "5": FEMALE}
ALL_AGES = -1
"""The age key of the total; the others are the first age of the bin."""
BIN_STARTS = tuple(range(0, 101, 5))
_BIN_CODES = (
    "93070",
    "93084",
    "93085",
    "93086",
    "93087",
    "93088",
    "93089",
    "93090",
    "93091",
    "93092",
    "93093",
    "93094",
    "93095",
    "93096",
    "93097",
    "93098",
    "49108",
    "49109",
    "60040",
    "60041",
    "6653",
)
AGE_CODES = {"100362": ALL_AGES, **dict(zip(_BIN_CODES, BIN_STARTS, strict=True))}
TOTAL_DECLARATION = {"113635": "Total"}

COUNTRY_LEVEL, MACRO_LEVEL, STATE_LEVEL, MUNICIPALITY_LEVEL = "N1", "N2", "N3", "N6"
REFUSED_MARKERS = {
    "0": "a zero that comes from rounding",
    "..": "not applicable",
    "...": "not available",
    "X": "withheld",
}

_POSITIVE = re.compile(r"[1-9][0-9]*", re.ASCII)

type PlaceKey = tuple[str, str]
"""SIDRA territorial level and code; the code ``1`` is both Brazil and Norte."""
type Cell = tuple[str, int]
"""Sex and age key."""

CELLS: frozenset[Cell] = frozenset((s, a) for s in SEX_CODES.values() for a in AGE_CODES.values())


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""


@dataclass(frozen=True)
class Place:
    """One place of the census: the published persons by sex and age, and its response."""

    name: str
    source: str
    counts: Mapping[Cell, int]


@dataclass(frozen=True)
class Territory:
    """The regions valid on the reference date. ``parents`` has the region that each
    municipality, state and macro-region must add up to."""

    ids: Mapping[PlaceKey, str]
    names: Mapping[str, str]
    parents: Mapping[str, str]


#
# READING
#


def parse_count(text: str, /) -> int:
    """Persons from the text of a SIDRA value. Raises ``PrepareError`` for an unknown value.

    Example:
        >>> parse_count("203080756"), parse_count("-")
        (203080756, 0)
    """
    if text == "-":
        return 0
    if _POSITIVE.fullmatch(text):
        return int(text)
    raise PrepareError(f"{text!r} is not a count ({REFUSED_MARKERS.get(text, 'unexpected text')})")


def _age_label(start: int) -> str:
    if start == ALL_AGES:
        return "Total"
    return "100 anos ou mais" if start == BIN_STARTS[-1] else f"{start} a {start + 4} anos"


def _cell(classifications: Iterable[Mapping[str, Any]], where: str) -> Cell:
    """Sex and age of one block of results, checked by code and by label."""
    found = {c["id"]: c["categoria"] for c in classifications}
    if found.keys() == {SEX, AGE, DECLARATION} and found[DECLARATION] == TOTAL_DECLARATION:
        ((sex, sex_label),) = found[SEX].items()
        ((age, age_label),) = found[AGE].items()
        if (
            SEX_CODES.get(sex) == sex_label
            and age in AGE_CODES
            and _age_label(AGE_CODES[age]) == age_label
        ):
            return sex_label, AGE_CODES[age]
    raise PrepareError(f"{where}: unexpected categories {found}")


def parse_response(payload: bytes, source: str) -> dict[PlaceKey, Place]:
    """The places of one API response. Raises ``PrepareError``."""
    (variable,) = json.loads(payload)
    described = (variable["id"], variable["variavel"], variable["unidade"])
    if described != VARIABLE:
        raise PrepareError(f"{source}: unexpected variable {described}")
    names: dict[PlaceKey, str] = {}
    counts: dict[PlaceKey, dict[Cell, int]] = {}
    problems: list[str] = []
    for block in variable["resultados"]:
        cell = _cell(block["classificacoes"], source)
        for series in block["series"]:
            locality = series["localidade"]
            key = (locality["nivel"]["id"], locality["id"])
            where = f"{source}: {' '.join(key)} ({locality['nome']}), {cell}"
            names[key] = locality["nome"]
            values = counts.setdefault(key, {})
            if series["serie"].keys() != {PERIOD}:
                problems.append(f"{where}: periods {sorted(series['serie'])}")
            elif cell in values:
                problems.append(f"{where}: repeated")
            else:
                try:
                    values[cell] = parse_count(series["serie"][PERIOD])
                except PrepareError as exc:
                    problems.append(f"{where}: {exc}")
    _raise_for(problems)
    incomplete = [f"{source}: {k} lacks {len(CELLS - v.keys())} values" for k, v in counts.items()
                  if v.keys() != CELLS]  # fmt: skip
    _raise_for(incomplete)
    return {key: Place(names[key], source, counts[key]) for key in counts}


def _merge(responses: Iterable[Mapping[PlaceKey, Place]]) -> dict[PlaceKey, Place]:
    places: dict[PlaceKey, Place] = {}
    for response in responses:
        _raise_for(
            [
                f"{k} is in {places[k].source} and {response[k].source}"
                for k in response.keys() & places
            ]
        )
        places.update(response)
    return places


def _raise_for(problems: Sequence[str]) -> None:
    if problems:
        shown = "\n".join(f"- {p}" for p in problems[:30])
        raise PrepareError(f"{len(problems)} problem(s):\n{shown}")


#
# MAPPING TO REGIONS
#


def territory_of(
    dtb_region: pd.DataFrame, dtb_relation: pd.DataFrame, spine_names: Mapping[str, str]
) -> Territory:
    """The regions the census may have, from the tables of ``dtb`` and the spine names.

    The IBGE code of a state is the first 2 digits of the codes of its municipalities, and
    ``dtb`` gives their state. Raises ``PrepareError`` when a code has several states.
    """

    def parents_in(relation: str, prefix: str) -> dict[str, str]:
        rows = dtb_relation[
            (dtb_relation["relation"] == relation) & dtb_relation["child"].str.startswith(prefix)
        ]
        return dict(zip(rows["child"], rows["parent"], strict=True))

    date = pd.Timestamp(REFERENCE_DATE)
    valid = dtb_region[
        (dtb_region["valid_from"].isna() | (dtb_region["valid_from"] <= date))
        & (dtb_region["valid_to"].isna() | (dtb_region["valid_to"] > date))
    ]
    macros = valid[valid["type"] == "macro_region"]
    municipalities = valid[valid["type"] == "municipality"]
    default = parents_in("default", "BR-MUN:")
    states: dict[str, str] = {}
    for rid, code in zip(municipalities["id"], municipalities["short_code"], strict=True):
        if states.setdefault(code[:2], default[rid]) != default[rid]:
            raise PrepareError(f"state code {code[:2]}: {states[code[:2]]} and {default[rid]}")
    return Territory(
        ids={
            (COUNTRY_LEVEL, "1"): "BR",
            **{
                (MACRO_LEVEL, c): i for i, c in zip(macros["id"], macros["short_code"], strict=True)
            },
            **{(STATE_LEVEL, code): rid for code, rid in states.items()},
            **{
                (MUNICIPALITY_LEVEL, c): i
                for i, c in zip(municipalities["id"], municipalities["short_code"], strict=True)
            },
        },
        names={
            **dict(zip(macros["id"], macros["name"], strict=True)),
            **{rid: spine_names[rid] for rid in states.values()},
        },
        parents={**default, **parents_in("ibge_region", "BR-")},
    )


def read_territory(dtb_root: Path = DTB_ROOT, spine_root: Path = SPINE_ROOT) -> Territory:
    """The territory from the committed tables of ``dtb`` and of the spine."""

    def read(root: Path, name: str) -> pd.DataFrame:
        return codec.read_table(load_schema(root / "schema" / f"{name}.schema.toml"), root / "data")

    spine = read(spine_root, "region")
    names = dict(zip(spine["id"], spine["name"], strict=True))
    return territory_of(read(dtb_root, "region"), read(dtb_root, "relation"), names)


def _by_region(places: Mapping[PlaceKey, Place], territory: Territory) -> dict[str, Place]:
    """Places by region id, exactly the regions of the territory. Raises ``PrepareError``."""
    problems = [
        f"{' '.join(key)} ({place.name}) is no region valid on {REFERENCE_DATE}"
        for key, place in places.items()
        if key not in territory.ids
    ]
    problems += [f"{rid} has no figures" for k, rid in territory.ids.items() if k not in places]
    _raise_for(problems)
    regions = {territory.ids[key]: place for key, place in places.items()}
    _raise_for(
        [
            f"{rid}: {regions[rid].name!r} in SIDRA, {name!r} in mundi"
            for rid, name in territory.names.items()
            if regions[rid].name != name
        ]
    )
    return regions


#
# CHECKS AND TABLES
#


def check_sums(regions: Mapping[str, Place], parents: Mapping[str, str]) -> None:
    """Ages to sexes, sexes to totals and children to parents. Raises ``PrepareError``."""
    problems: list[str] = []

    def compare(what: str, added: int, published: int) -> None:
        if added != published:
            problems.append(f"{what}: the parts add up to {added}, published {published}")

    sums: dict[str, Counter[Cell]] = {}
    for rid, place in regions.items():
        counts = place.counts
        for sex in SEX_CODES.values():
            compare(f"{rid} {sex}", sum(counts[sex, a] for a in BIN_STARTS), counts[sex, ALL_AGES])
        for age in AGE_CODES.values():
            label = f"{rid} {_age_label(age)}, sexes"
            compare(label, counts[MALE, age] + counts[FEMALE, age], counts[BOTH, age])
        if rid in parents:
            sums.setdefault(parents[rid], Counter()).update(counts)
    for parent, added in sums.items():
        for cell, published in regions[parent].counts.items():
            compare(f"{parent} {cell}, children", added[cell], published)
    _raise_for(problems)


def _census_row(rid: str, place: Place, prov: int) -> dict[str, object]:
    row: dict[str, object] = {"id": rid, "population": place.counts[BOTH, ALL_AGES]}
    for letter, sex in (("m", MALE), ("f", FEMALE)):
        for start in BIN_STARTS:
            ages = f"{start}_{start + 4}" if start < BIN_STARTS[-1] else f"{start}"
            row[f"pop_{letter}_{ages}"] = place.counts[sex, start]
    return {**row, "_prov": prov}


def _frame(schema: TableSchema, rows: Sequence[Mapping[str, object]]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            spec.name: pd.Series([row[spec.name] for row in rows], dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType, reportCallIssue]
            for spec in schema.storage_columns()
        }
    )


def prepare(
    root: Path, responses: Mapping[str, bytes], territory: Territory
) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, from the responses by source name.

    Raises ``PrepareError``.
    """
    places = _merge(parse_response(payload, name) for name, payload in responses.items())
    regions = _by_region(places, territory)
    check_sums(regions, territory.parents)
    prov = {name: n for n, name in enumerate(responses, start=1)}
    census = [_census_row(rid, regions[rid], prov[regions[rid].source]) for rid in sorted(regions)]
    ref = REFERENCE_DATE.isoformat()
    return {
        "census": _frame(load_schema(root / "schema" / "census.schema.toml"), census),
        "_prov": _frame(
            PROV_SCHEMA,
            [
                {"prov": n, "source_id": name, "ref": ref, "method": "observed"}
                for name, n in prov.items()
            ],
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
        schema = PROV_SCHEMA if name == "_prov" else load_schema(path)
        written += codec.write_table(frames[name], schema, target)
    return written


def _check(root: Path, frames: Mapping[str, pd.DataFrame]) -> int:
    with tempfile.TemporaryDirectory(prefix="mundi-censo2022-check-") as scratch:
        fresh = {p.name: p.read_bytes() for p in write(root, frames, Path(scratch))}
    committed = {p.name: p.read_bytes() for p in (root / "data").glob("*.csv")}
    stale = sorted(n for n in fresh.keys() | committed if fresh.get(n) != committed.get(n))
    if stale:
        print(f"prepare --check: out of date: {stale}", file=sys.stderr)
        return 1
    print("prepare --check: censo2022/data/ is up to date")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed censo2022 tables.")
    parser.add_argument("--check", action="store_true", help="fail if censo2022/data/ would change")
    args = parser.parse_args(argv)
    try:
        entries = load_sources(ROOT / "sources.toml")
        responses = {entry.name: fetch(entry, PROVIDER).read_bytes() for entry in entries}
        frames = prepare(ROOT, responses, read_territory())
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
