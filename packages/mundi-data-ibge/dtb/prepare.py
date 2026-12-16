"""Prepare the committed ``dtb`` tables from the IBGE territorial division (DTB).

This is the maintainer step (ADR 0004, 0008, 0012); neither the hatch hook nor ``r2 check``
runs it. The raw inputs are the entries of ``dtb/sources.toml``, fetched into the sources
cache (``MUNDI_CACHE_DIR``) and never copied into git: the DTB releases 2022 to 2025 and the
list of states of the localities API, which gives the macro-region of each state.

The first release of the package has no earlier release to diff against, so it replays the
DTB releases: the tables of 2022 are the baseline and each later year is compared with the
result so far by the release diff (REQ-20). That gives the former names (Açu, now Assú), the
retired districts and the dates of the new regions. The date of a change is the data base
date in the header of the release that shows it (REQ-50).

Outputs, in ``dtb/data/``: ``region``, ``relation``, ``aliases``, ``edge_changes`` and
``_prov``. ``relations.csv`` and ``code_systems.csv`` are edited by hand, and so are
``curated/ids.csv`` and ``curated/changes.csv``.

Rules, each of which fails the step when broken:

* a code has its official length and starts with the code of its state; a district starts with
  its municipality and a subdistrict with its district;
* a code has one name and one parent in a release, the same in its three spreadsheets;
* every state of the DTB is a current spine region with the same name;
* parents come from the columns of the DTB, never from the code: the code of a micro-region,
  an immediate region or a municipality does not embed its regional parent.

``BR-MUN6:`` aliases are the first 6 digits of the known 7-digit codes. No check digit is ever
computed: the usual mod-10 rule is wrong for 9 municipalities (ADR 0005, C0005.4).

Run it from the repository root::

    uv run python packages/mundi-data-ibge/dtb/prepare.py
    uv run python packages/mundi-data-ibge/dtb/prepare.py --check

``--check`` regenerates in memory and fails when ``dtb/data/`` differs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import tempfile
import tomllib
import zipfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import pandas as pd
from mundi_build import codec
from mundi_build.diff import ByCode, DiffError, Previous, Tables, diff
from mundi_build.schema import PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceEntry, SourceError, fetch, load_sources
from python_calamine import CalamineWorkbook

__all__ = [
    "Lookup",
    "MundiLookup",
    "PrepareError",
    "Release",
    "State",
    "main",
    "parse_release",
    "parse_states",
    "prepare",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "dtb"
YEARS = (2022, 2023, 2024, 2025)
"""The DTB releases, oldest first; the first is the baseline and the last the current one."""
STATES_SOURCE = "ibge-states"
STATES_DATE = "2026-12-15"
"""The API has no edition; its reference date is the day it was read."""
LEGACY_RETIRED = dt.date(2023, 1, 1)
"""Meso and micro-regions: DTB 2022 is the last release that carries them (REQ-18)."""
GENERATED = ("region", "relation", "aliases", "edge_changes")
TITLE_ROWS = 6
SHEETS = ("MUNICIPIO", "SUBDISTRITO", "DISTRITO")
"""Spreadsheet kinds, as their file names spell them; ``SUBDISTRITO`` contains ``DISTRITO``."""

UF, UF_NAME = "UF", "Nome_UF"
RGINT, RGINT_NAME = "Região Geográfica Intermediária", "Nome Região Geográfica Intermediária"
RGI, RGI_NAME = "Região Geográfica Imediata", "Nome Região Geográfica Imediata"
MESO, MESO_NAME = "Mesorregião Geográfica", "Nome_Mesorregião"
MICRO, MICRO_NAME = "Microrregião Geográfica", "Nome_Microrregião"
MUN, MUN_NAME = "Código Município Completo", "Nome_Município"
DIST, DIST_NAME = "Código de Distrito Completo", "Nome_Distrito"
SUBDIST, SUBDIST_NAME = "Código de Subdistrito Completo", "Nome_Subdistrito"

SYSTEMS = {
    "RGN": (1, "macro_region"),
    "MESO": (4, "meso_region"),
    "MICRO": (5, "micro_region"),
    "RGINT": (4, "intermediate_region"),
    "RGI": (6, "immediate_region"),
    "MUN": (7, "municipality"),
    "DIST": (9, "district"),
    "SUBDIST": (11, "subdistrict"),
}
"""Code system to the length of its codes and its region type."""

_DATA_BASE = re.compile(r"DATA BASE: (\d{2})/(\d{2})/(\d{4})")


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""


class Lookup(Protocol):
    """What prepare needs from the spine."""

    def state_name(self, region_id: str) -> str | None:
        """The name of a current ISO 3166-2 region, or ``None`` when there is none."""
        ...


class MundiLookup:
    """The installed spine, through the public core."""

    def state_name(self, region_id: str) -> str | None:
        import mundi

        try:
            found = mundi.region(region_id)
        except LookupError:
            return None
        return str(found["name"]) if found["valid_to"] is None else None


@dataclass(frozen=True)
class State:
    """A state of the localities API: its IBGE code, spine id and macro-region."""

    code: str
    id: str
    name: str
    macro_code: str
    macro_name: str


@dataclass
class Release:
    """One DTB release. ``regions`` maps ``(system, code)`` to the name.

    ``edges`` maps ``(system, code)`` to its parent per relation, where the parent is a
    ``(system, code)`` pair, or ``("UF", code)`` for a state.
    """

    date: dt.date
    state_names: dict[str, str] = field(default_factory=dict)
    regions: dict[tuple[str, str], str] = field(default_factory=dict)
    edges: dict[tuple[str, str], dict[str, tuple[str, str]]] = field(default_factory=dict)


Sheet = Sequence[Sequence[object]]


#
# READING
#


def parse_states(payload: bytes) -> list[State]:
    """The states of the localities API, by code."""
    states = [
        State(
            code=str(row["id"]),
            id=f"BR-{row['sigla']}",
            name=row["nome"],
            macro_code=str(row["regiao"]["id"]),
            macro_name=row["regiao"]["nome"],
        )
        for row in json.loads(payload)
    ]
    return sorted(states, key=lambda s: s.code)


def read_archive(path: Path) -> dict[str, Sheet]:
    """The first sheet of the three ``RELATORIO`` spreadsheets of a DTB zip, by kind.

    Only the ``.xls`` files are read: some ``.ods`` of 2022 are ``.xls`` files renamed.
    """
    sheets: dict[str, Sheet] = {}
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            stem = Path(member).name
            if not stem.startswith("RELATORIO_") or not stem.endswith(".xls"):
                continue
            kind = next(k for k in SHEETS if k in stem)
            with tempfile.TemporaryFile() as buffer:
                buffer.write(archive.read(member))
                buffer.seek(0)
                book = CalamineWorkbook.from_filelike(buffer)
                sheets[kind] = book.get_sheet_by_index(0).to_python(skip_empty_area=False)
    missing = sorted(set(SHEETS) - set(sheets))
    if missing:
        raise PrepareError(f"{path.name} has no spreadsheet for {missing}")
    return sheets


def _records(sheet: Sheet, what: str) -> Iterator[dict[str, str]]:
    """The rows below the title block as dicts. A repeated header keeps its first column,
    because some sheets of 2024 and 2025 carry leftover copies on the right."""
    header = [str(h) for h in sheet[TITLE_ROWS]]
    first = {name: header.index(name) for name in header if name}
    for number, row in enumerate(sheet[TITLE_ROWS + 1 :], start=TITLE_ROWS + 2):
        record = {name: row[i] for name, i in first.items()}
        if not any(record.values()):
            continue
        if not isinstance(record[UF], str) or not record[UF]:
            raise PrepareError(f"{what} line {number}: no state code")
        yield {name: value for name, value in record.items() if isinstance(value, str)}


def _data_base(sheet: Sheet, what: str) -> dt.date:
    for row in sheet[:TITLE_ROWS]:
        found = _DATA_BASE.fullmatch(str(row[0]).strip())
        if found:
            day, month, year = map(int, found.groups())
            return dt.date(year, month, day)
    raise PrepareError(f"{what}: no DATA BASE in the title rows")


def parse_release(sheets: Mapping[str, Sheet], label: str) -> Release:
    """The regions and parents of one release. Raises ``PrepareError``."""
    dates = {_data_base(sheets[kind], f"{label} {kind}") for kind in SHEETS}
    if len(dates) != 1:
        raise PrepareError(f"{label}: the spreadsheets have several dates {sorted(dates)}")
    release = Release(date=dates.pop())
    problems: list[str] = []

    def put(system: str, code: str, name: str, prefix: str, **parents: tuple[str, str]) -> None:
        key = (system, code)
        if len(code) != SYSTEMS[system][0] or not (code.isascii() and code.isdigit()):
            problems.append(f"{system} {code!r} ({name}): bad code")
        if not code.startswith(prefix):
            problems.append(f"{system} {code} ({name}): does not start with {prefix}")
        if not name or name != " ".join(name.split()):
            problems.append(f"{system} {code}: empty or untidy name {name!r}")
        if release.regions.setdefault(key, name) != name:
            problems.append(f"{system} {code}: names {release.regions[key]!r} and {name!r}")
        if release.edges.setdefault(key, parents) != parents:
            problems.append(f"{system} {code}: parents {release.edges[key]} and {parents}")

    for kind in SHEETS:
        for row in _records(sheets[kind], f"{label} {kind}"):
            uf = row[UF]
            state = (UF, uf)
            if release.state_names.setdefault(uf, row[UF_NAME]) != row[UF_NAME]:
                problems.append(f"state {uf}: several names")
            put("RGINT", row[RGINT], row[RGINT_NAME], uf, ibge_immediate=state)
            put("RGI", row[RGI], row[RGI_NAME], uf, ibge_immediate=("RGINT", row[RGINT]))
            mun_parents = {"default": state, "ibge_immediate": ("RGI", row[RGI])}
            if MICRO in row:
                meso, micro = uf + row[MESO], uf + row[MICRO]
                put("MESO", meso, row[MESO_NAME], uf, ibge_legacy=state)
                put("MICRO", micro, row[MICRO_NAME], uf, ibge_legacy=("MESO", meso))
                mun_parents["ibge_micro"] = ("MICRO", micro)
            put("MUN", row[MUN], row[MUN_NAME], uf, **mun_parents)
            if DIST in row:
                put("DIST", row[DIST], row[DIST_NAME], row[MUN], default=("MUN", row[MUN]))
            if SUBDIST in row:
                parent = ("DIST", row[DIST])
                put("SUBDIST", row[SUBDIST], row[SUBDIST_NAME], row[DIST], default=parent)
    if problems:
        shown = "\n".join(f"- {p}" for p in problems[:30])
        raise PrepareError(f"{label}: {len(problems)} problem(s):\n{shown}")
    return release


#
# DERIVING THE TABLES
#


@dataclass(frozen=True)
class ByIbgeCode(ByCode):
    """Stable codes; the diff also records municipalities that change immediate region."""

    @property
    def relations(self) -> tuple[str, ...]:
        return ("default", "ibge_immediate")


def region_id(system: str, code: str) -> str:
    return f"BR-{system}:{code}"


def check_states(states: Sequence[State], releases: Iterable[Release], lookup: Lookup) -> None:
    """The states of the API, the DTB and the spine agree. Raises ``PrepareError``."""
    problems = [
        f"{s.id}: {s.name!r} in the API, {lookup.state_name(s.id)!r} in the spine"
        for s in states
        if lookup.state_name(s.id) != s.name
    ]
    expected = {s.code: s.name for s in states}
    for release in releases:
        if release.state_names != expected:
            odd = sorted(set(release.state_names.items()) ^ set(expected.items()))
            problems.append(f"DTB of {release.date}: states differ from the API: {odd}")
    if problems:
        raise PrepareError("\n".join(problems))


def with_legacy(release: Release, baseline: Release) -> Release:
    """``release`` plus the meso and micro-regions of ``baseline``, which it no longer has."""
    regions = dict(release.regions)
    edges = {key: dict(parents) for key, parents in release.edges.items()}
    for key, parents in baseline.edges.items():
        if key[0] in ("MESO", "MICRO"):
            regions[key] = baseline.regions[key]
            edges[key] = dict(parents)
        elif "ibge_micro" in parents and key in edges:
            edges[key]["ibge_micro"] = parents["ibge_micro"]
    return Release(release.date, release.state_names, regions, edges)


def _frame(schema: TableSchema, rows: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
    """A frame with the exact schema dtypes (``_prov`` last) from row dicts."""
    listed = list(rows)
    data: dict[str, Any] = {}
    for spec in schema.storage_columns():
        values = [row.get(spec.name) for row in listed]
        if spec.dtype == "date":
            column = pd.to_datetime(pd.Series(values, dtype=object))
            data[spec.name] = column.astype("datetime64[s]")
        else:
            data[spec.name] = pd.Series(values, dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
    return pd.DataFrame(data)


def build_tables(
    release: Release,
    states: Sequence[State],
    schemas: Mapping[str, TableSchema],
    prov: int,
    legacy_prov: int,
    states_prov: int,
    legacy_0x: Iterable[str],
) -> Tables:
    """The tables of one release. ``legacy_0x`` holds the municipality codes of mundi 0.x."""
    state_ids = {s.code: s.id for s in states}

    def row_prov(system: str, relation: str | None = None) -> int:
        old = system in ("MESO", "MICRO") or relation == "ibge_micro"
        return legacy_prov if old else prov

    regions: list[dict[str, Any]] = []
    relation: list[dict[str, Any]] = []

    def add(system: str, code: str, name: str, source: int, parent: str | None = None) -> None:
        regions.append(
            {
                "id": region_id(system, code),
                "name": name,
                "type": SYSTEMS[system][1],
                "country_id": "BR",
                "admin_level": 2 if system == "MUN" else None,
                "short_code": code,
                "valid_to": LEGACY_RETIRED if system in ("MESO", "MICRO") else None,
                "parent_id": parent,
                "_prov": source,
            }
        )

    for (system, code), name in release.regions.items():
        parents = {
            kind: state_ids[above_code] if above == UF else region_id(above, above_code)
            for kind, (above, above_code) in release.edges[system, code].items()
        }
        add(system, code, name, row_prov(system), parents.get("default"))
        for kind, parent in parents.items():
            relation.append(
                {
                    "child": region_id(system, code),
                    "parent": parent,
                    "relation": kind,
                    "_prov": row_prov(system, kind),
                }
            )
    for code, name in sorted({(s.macro_code, s.macro_name) for s in states}):
        add("RGN", code, name, states_prov)
        edge = {"child": region_id("RGN", code), "parent": "BR", "relation": "ibge_region"}
        relation.append({**edge, "_prov": states_prov})
    for s in states:
        edge = {"child": s.id, "parent": region_id("RGN", s.macro_code), "relation": "ibge_region"}
        relation.append({**edge, "_prov": states_prov})

    codes = sorted(code for system, code in release.regions if system == "MUN")
    if len({code[:6] for code in codes}) != len(codes):
        raise PrepareError("two municipalities share their first 6 digits")
    aliases = [
        {
            "alias": f"BR-MUN6:{code[:6]}",
            "kind": "alternate_code",
            "id": region_id("MUN", code),
            "source": "IBGE code without the check digit",
            "_prov": prov,
        }
        for code in codes
    ]
    aliases += [
        {
            "alias": f"BR-{code}",
            "kind": "legacy_0x",
            "id": region_id("MUN", code),
            "source": "mundi 0.x id",
            "_prov": legacy_prov,
        }
        for code in sorted(legacy_0x)
    ]
    return Tables(
        region=_frame(schemas["region"], regions),
        relation=_frame(schemas["relation"], relation),
        aliases=_frame(schemas["aliases"], aliases),
    )


def _without_current_names(tables: Tables) -> pd.DataFrame:
    """The aliases without the former names that a region has again: DTB 2023 alone writes
    "Unas" for Una, so the replay records "Una" as a former name of Una."""
    names = dict(zip(tables.region["id"], tables.region["name"], strict=True))
    aliases = tables.aliases
    keep = [
        kind != "former_name" or alias != names[rid]
        for alias, kind, rid in zip(aliases["alias"], aliases["kind"], aliases["id"], strict=True)
    ]
    return aliases.loc[keep].reset_index(drop=True)


def package_version(root: Path) -> str:
    with (root.parent / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def load_inputs(entries: Mapping[str, SourceEntry]) -> tuple[list[State], list[Release]]:
    """Fetch the sources into the cache and parse them. Raises ``PrepareError``."""
    wanted = {f"dtb-{year}" for year in YEARS} | {STATES_SOURCE}
    if missing := sorted(wanted - set(entries)):
        raise PrepareError(f"dtb/sources.toml has no entry {missing}")
    states = parse_states(fetch(entries[STATES_SOURCE], PROVIDER).read_bytes())
    releases = [
        parse_release(read_archive(fetch(entries[f"dtb-{year}"], PROVIDER)), f"DTB {year}")
        for year in YEARS
    ]
    return states, releases


def prepare(
    root: Path, states: Sequence[State], releases: Sequence[Release], lookup: Lookup
) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` included.

    ``releases`` is in the order of ``YEARS``. Raises ``PrepareError`` or ``DiffError``.
    """
    check_states(states, releases, lookup)
    schemas = {n: load_schema(root / "schema" / f"{n}.schema.toml") for n in GENERATED}
    curated = {
        n: codec.read_table(load_schema(root / "curated" / f"{n}.schema.toml"), root / "curated")
        for n in ("ids", "changes")
    }
    baseline = releases[0]
    states_prov = len(YEARS) + 1
    legacy_0x = [code for system, code in baseline.regions if system == "MUN"]

    def tables_of(release: Release, prov: int) -> Tables:
        full = with_legacy(release, baseline)
        return build_tables(full, states, schemas, prov, 1, states_prov, legacy_0x)

    tables = tables_of(baseline, 1)
    edge_changes = _frame(schemas["edge_changes"], [])
    version = package_version(root)
    steps = list(zip(YEARS, releases, strict=True))
    for prov, (year, release) in enumerate(steps[1:], start=2):
        result = diff(
            Previous(
                region=tables.region,
                relation=tables.relation,
                aliases=tables.aliases,
                ids=curated["ids"],
                edge_changes=edge_changes,
                label=f"DTB {YEARS[prov - 2]}",
            ),
            tables_of(release, prov),
            identity=ByIbgeCode(),
            ids=curated["ids"],
            changes=curated["changes"],
            release_date=release.date,
            version=version,
        )
        try:
            result.raise_for_failures()
        except DiffError as exc:
            raise PrepareError(f"DTB {year}: {exc}") from exc
        aliases, edge_changes = result.aliases, result.edge_changes
        for table in (aliases, edge_changes):  # only the rows the diff wrote are NA
            table["_prov"] = table["_prov"].fillna(prov)
        tables = Tables(result.region, result.relation, aliases)

    prov_rows = [
        {"prov": n, "source_id": f"dtb-{year}", "ref": release.date.isoformat()}
        for n, (year, release) in enumerate(steps, start=1)
    ]
    prov_rows.append({"prov": states_prov, "source_id": STATES_SOURCE, "ref": STATES_DATE})
    return {
        "region": tables.region,
        "relation": tables.relation,
        "aliases": _without_current_names(tables),
        "edge_changes": edge_changes,
        "_prov": _frame(PROV_SCHEMA, ({**row, "method": "observed"} for row in prov_rows)),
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
    with tempfile.TemporaryDirectory(prefix="mundi-dtb-check-") as scratch:
        stale = [
            fresh.name
            for fresh in write(root, frames, Path(scratch))
            if not (root / "data" / fresh.name).is_file()
            or (root / "data" / fresh.name).read_bytes() != fresh.read_bytes()
        ]
    if stale:
        print(f"prepare --check: out of date: {sorted(stale)}", file=sys.stderr)
        return 1
    print("prepare --check: dtb/data/ is up to date")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed dtb tables.")
    parser.add_argument("--check", action="store_true", help="fail if dtb/data/ would change")
    args = parser.parse_args(argv)
    try:
        entries = {e.name: e for e in load_sources(ROOT / "sources.toml")}
        states, releases = load_inputs(entries)
        frames = prepare(ROOT, states, releases, MundiLookup())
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
