"""Prepare the committed ``wesp`` tables from the transcription of the WESP 2026 annex.

This is the maintainer step (ADR 0004, 0008, 0012); neither the hatch hook nor ``r2 check``
runs it. The only raw source is the WESP 2026 PDF (``kind = "manual"`` in
``build/sources.toml``), transcribed by hand into ``build/transcription/wesp2026.csv``: one
row per (table, group, printed country name), with the ISO alpha-3 code that table I of the
annex gives (empty when the annex has none, as for Hong Kong SAR) and the printed page. The
transcription is the single source of truth; every committed table is derived from it.

Inputs, besides the transcription:

* ``build/curated/groups.csv``: the groups that become regions ``XX-WESP:<key>``;
* ``build/curated/name_exceptions.csv``: printed names that ``mundi.code()`` does not resolve
  to the right country by itself, each with a reason;
* ``build/curated/ids.csv``: the minted ids (ADR 0005). Append-only: this step appends a row for
  every group that has none and never rewrites or removes a row.

Outputs, in ``data/``: ``classification`` (the categorical columns ``wesp.development``,
``wesp.region``, ``wesp.income`` and the booleans ``wesp.fuel_exporter``, ``wesp.ldc``,
``wesp.sids``, ``wesp.lldc``), ``region`` (the groups, type ``country_group``), ``relation``
(the overlay ``wesp_member``, country to group) and ``_prov``. ``relations.csv`` and
``code_systems.csv`` are edited by hand. The same inputs give the same bytes.

Mapping checks, run against the real spine through ``mundi.code``: every ISO alpha-3 code
resolves to a current country; the printed name resolves to the same id, or has a row in
``name_exceptions.csv``; a name without an ISO code resolves too; an exception that the spine
would resolve by itself is an error. A table never puts a country in two development groups, two
subregions or two income groups.

The reference date of the values is the edition, 2026-01-01 (the income groups are as at
1 July 2025 and the LDC list as at December 2025, said in the column docs). Run it from the
repository root::

    uv run python packages/mundi-data-un/build/prepare.py
    uv run python packages/mundi-data-un/build/prepare.py --check

``--check`` regenerates in memory and fails when ``data/`` or ``ids.csv`` differ.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
import tempfile
import tomllib
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import pandas as pd
from mundi_build import codec
from mundi_build.schema import PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceError, load_sources

__all__ = [
    "Lookup",
    "MundiLookup",
    "PrepareError",
    "Row",
    "main",
    "prepare",
    "read_transcription",
]

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "wesp-2026"
REFERENCE_DATE = "2026-01-01"
SYSTEM = "XX-WESP"
PROV = 1
TABLES = "ABCDEFGH"
PAGES = {"A": 149, "B": 149, "C": 150, "D": 151, "E": 151, "F": 152, "G": 152, "H": 152}
DEVELOPMENT = {"A": "developed", "B": "transition", "C": "developing"}
INCOME = {
    "High-income": "high",
    "Upper-middle-income": "upper_middle",
    "Lower-middle-income": "lower_middle",
    "Low-income": "low",
}
FLAGS = {"fuel_exporter": "D", "ldc": "F", "sids": "G", "lldc": "H"}
NOT_A_SUBREGION = {("A", "Major developed economies (G7)")}
PATH_SEPARATOR = " > "
GENERATED = ("classification", "region", "relation")
HEADER = ["table", "group", "name", "iso3", "page"]


class PrepareError(Exception):
    """The transcription or a curated table is wrong; the message lists every problem."""


class Lookup(Protocol):
    """What prepare needs from the spine."""

    def code(self, query: str) -> str:
        """The id for a code or a name. Raises ``LookupError`` when there is none."""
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
class Row:
    """One transcribed name."""

    table: str
    group: str
    name: str
    iso3: str | None
    page: int


# ----------------------------------------------------------------------- reading


def read_transcription(path: Path) -> list[Row]:
    """Read ``wesp2026.csv`` and check its shape. Raises ``PrepareError``."""
    text = path.read_bytes().decode("utf-8")
    if "\r" in text:
        raise PrepareError(f"{path}: CR line ending")
    reader = csv.reader(text.splitlines())
    header = next(reader, None)
    if header != HEADER:
        raise PrepareError(f"{path}: header is {header}, expected {HEADER}")
    rows: list[Row] = []
    problems: list[str] = []
    seen: set[tuple[str, str, str]] = set()
    for number, fields in enumerate(reader, start=2):
        if len(fields) != len(HEADER):
            problems.append(f"line {number}: {len(fields)} fields")
            continue
        table, group, name, iso3, page = fields
        where = f"line {number} ({table} {name})"
        if table not in TABLES:
            problems.append(f"{where}: unknown table")
        elif not page.isdigit() or int(page) != PAGES[table]:
            problems.append(f"{where}: page {page!r}, table {table} is on page {PAGES[table]}")
        if iso3 and not (len(iso3) == 3 and iso3.isascii() and iso3.isupper() and iso3.isalpha()):
            problems.append(f"{where}: bad ISO alpha-3 {iso3!r}")
        if not name or not group or name != name.strip() or "  " in name:
            problems.append(f"{where}: empty or untidy name or group")
        if (table, group, name) in seen:
            problems.append(f"{where}: repeated in group {group!r}")
        seen.add((table, group, name))
        rows.append(Row(table, group, name, iso3 or None, int(page) if page.isdigit() else 0))
    names: dict[str, set[str | None]] = defaultdict(set)
    for row in rows:
        names[row.name].add(row.iso3)
    for name, codes in sorted(names.items()):
        if len(codes) > 1:
            problems.append(f"{name!r} has several ISO codes: {sorted(map(str, codes))}")
    if problems:
        raise PrepareError("\n".join(problems))
    return rows


def _schema(root: Path, name: str, *, curated: bool) -> TableSchema:
    folder = root / "build" / "curated" if curated else root / "schema"
    return load_schema(folder / f"{name}.schema.toml")


def _curated(root: Path, name: str) -> pd.DataFrame:
    return codec.read_table(_schema(root, name, curated=True), root / "build" / "curated")


def _project_version(root: Path) -> str:
    with (root / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


# -------------------------------------------------------------------- resolution


def _resolve(
    rows: Sequence[Row], exceptions: Mapping[str, tuple[str, str]], lookup: Lookup
) -> dict[str, str]:
    """Printed name to spine id, for every transcribed name. Raises ``PrepareError``."""
    problems: list[str] = []
    ids: dict[str, str] = {}
    used: set[str] = set()
    iso_of = {row.name: row.iso3 for row in rows}
    for name in sorted(iso_of):
        iso3 = iso_of[name]
        by_iso = _try(lookup, iso3) if iso3 else None
        if iso3 and by_iso is None:
            problems.append(f"{name!r}: ISO code {iso3} does not resolve in the spine")
            continue
        by_name = _try(lookup, name.replace("’", "'"))
        if name in exceptions:
            used.add(name)
            chosen = exceptions[name][0]
            if by_name == chosen:
                problems.append(f"{name!r}: the exception is not needed, the spine resolves it")
        else:
            chosen = by_name
        if chosen is None:
            problems.append(f"{name!r}: no id by name and no exception")
            continue
        if by_iso is not None and by_iso != chosen:
            problems.append(f"{name!r}: ISO code {iso3} is {by_iso}, the name gives {chosen}")
            continue
        if not lookup.is_current_country(chosen):
            problems.append(f"{name!r}: {chosen} is not a current country of the spine")
            continue
        ids[name] = chosen
    for name in sorted(set(exceptions) - used):
        problems.append(f"{name!r}: the exception names no transcribed name")
    if problems:
        raise PrepareError("\n".join(problems))
    return ids


def _try(lookup: Lookup, query: str) -> str | None:
    try:
        return lookup.code(query)
    except LookupError:
        return None


# --------------------------------------------------------------------- deriving


def _members(rows: Sequence[Row], ids: Mapping[str, str], table: str, path: str | None) -> set[str]:
    """The countries of the transcription rows in ``table`` under heading ``path``."""
    return {
        ids[r.name]
        for r in rows
        if r.table == table
        and (path is None or r.group == path or r.group.startswith(path + PATH_SEPARATOR))
    }


def _classification(rows: Sequence[Row], ids: Mapping[str, str]) -> list[dict[str, Any]]:
    """One row per listed country; raises ``PrepareError`` on a conflicting classification."""
    problems: list[str] = []
    development: dict[str, set[str]] = defaultdict(set)
    region: dict[str, set[str]] = defaultdict(set)
    income: dict[str, set[str]] = defaultdict(set)
    flags: dict[str, set[str]] = defaultdict(set)
    countries: set[str] = set()
    for r in rows:
        who = ids[r.name]
        countries.add(who)
        if r.table in DEVELOPMENT:
            development[who].add(DEVELOPMENT[r.table])
            if (r.table, r.group) not in NOT_A_SUBREGION:
                region[who].add(r.group.split(PATH_SEPARATOR)[-1])
        if r.table == "E":
            if r.group in INCOME:
                income[who].add(INCOME[r.group])
            else:
                problems.append(f"table E group {r.group!r} is not an income group")
        for flag, table in FLAGS.items():
            if r.table == table:
                flags[who].add(flag)
    out: list[dict[str, Any]] = []
    for who in sorted(countries):
        for label, found in (("development", development), ("region", region), ("income", income)):
            if len(found[who]) > 1:
                problems.append(f"{who}: several {label} values {sorted(found[who])}")
        monitored = bool(development[who])
        out.append(
            {
                "id": who,
                "development": next(iter(development[who]), None),
                "region": next(iter(region[who]), None),
                "income": next(iter(income[who]), None),
                "fuel_exporter": ("fuel_exporter" in flags[who]) if monitored else None,
                "ldc": "ldc" in flags[who],
                "sids": "sids" in flags[who],
                "lldc": "lldc" in flags[who],
                "_prov": PROV,
            }
        )
    if problems:
        raise PrepareError("\n".join(problems))
    return out


def _frame(schema: TableSchema, rows: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
    """A frame with the exact schema dtypes (``_prov`` last) from row dicts."""
    listed = list(rows)
    data: dict[str, Any] = {}
    for spec in schema.storage_columns():
        values = [row.get(spec.name) for row in listed]
        if spec.dtype == "date":
            data[spec.name] = pd.to_datetime(pd.Series(values, dtype=object)).astype(
                "datetime64[s]"
            )
        else:
            data[spec.name] = pd.Series(values, dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
    return pd.DataFrame(data)


def _mint(
    ids: pd.DataFrame, groups: pd.DataFrame, schema: TableSchema, version: str
) -> pd.DataFrame:
    """Append an ``ids`` row for every group without one; never change an existing row."""
    mine = ids[ids["system"] == SYSTEM]
    keys = {str(k) for k in mine["key"]}
    wanted = {str(k) for k in groups["key"]}
    stray = sorted(keys - wanted)
    if stray:
        raise PrepareError(f"ids.csv rows without a group in groups.csv (retire them): {stray}")
    clash = sorted(
        str(i) for i in ids["id"] if str(i).startswith(f"{SYSTEM}:") and str(i)[8:] not in wanted
    )
    if clash:
        raise PrepareError(f"ids.csv ids outside the groups: {clash}")
    added = [
        {
            "id": f"{SYSTEM}:{key}",
            "system": SYSTEM,
            "key": key,
            "name": name,
            "reason": "minted",
            "effective": None,
            "minted_in": version,
            "_prov": PROV,
        }
        for key, name in zip(groups["key"], groups["name"], strict=True)
        if key not in keys
    ]
    if not added:
        return ids
    return _frame(schema, [*ids.to_dict("records"), *added]) if len(ids) else _frame(schema, added)


# ----------------------------------------------------------------------- driver


def prepare(root: Path, lookup: Lookup) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name (``ids`` included, written to ``build/curated``).

    Raises ``PrepareError`` or ``SourceError``.
    """
    entries = {e.name: e for e in load_sources(root / "build" / "sources.toml")}
    if SOURCE not in entries:
        raise PrepareError(f"build/sources.toml has no entry {SOURCE!r}")
    rows = read_transcription(root / "build" / "transcription" / "wesp2026.csv")
    groups = _curated(root, "groups")
    exceptions_frame = _curated(root, "name_exceptions")
    exceptions = {
        str(n): (str(i), str(r))
        for n, i, r in zip(
            exceptions_frame["name"],
            exceptions_frame["id"],
            exceptions_frame["reason"],
            strict=True,
        )
    }
    ids = _resolve(rows, exceptions, lookup)

    problems: list[str] = []
    present = {(r.table, r.group) for r in rows}
    members: dict[str, set[str]] = {}
    for key, name, table, path in zip(
        groups["key"], groups["name"], groups["table"], groups["path"], strict=True
    ):
        found = _members(rows, ids, str(table), None if pd.isna(path) else str(path))
        if not found:
            problems.append(f"group {key} ({name}) has no member: table {table}, path {path!r}")
        members[str(key)] = found
    for table, group in sorted(present):
        if table in "ABC" and not any(
            str(t) == table
            and (pd.isna(p) or group == p or group.startswith(f"{p}{PATH_SEPARATOR}"))
            for t, p in zip(groups["table"], groups["path"], strict=True)
        ):
            problems.append(f"table {table} group {group!r} is in no group of groups.csv")
    if problems:
        raise PrepareError("\n".join(problems))

    classification = _classification(rows, ids)
    region_schema = _schema(root, "region", curated=False)
    relation_schema = _schema(root, "relation", curated=False)
    region = _frame(
        region_schema,
        (
            {
                "id": f"{SYSTEM}:{key}",
                "name": name,
                "type": "country_group",
                "short_code": key,
                "_prov": PROV,
            }
            for key, name in zip(groups["key"], groups["name"], strict=True)
        ),
    )
    relation = _frame(
        relation_schema,
        (
            {
                "child": child,
                "parent": f"{SYSTEM}:{key}",
                "relation": "wesp_member",
                "_prov": PROV,
            }
            for key, found in members.items()
            for child in sorted(found)
        ),
    )
    prov = pd.DataFrame(
        {
            "prov": pd.Series([PROV], dtype="Int64"),
            "source_id": pd.Series([SOURCE], dtype=PROV_SCHEMA.column("source_id").pandas_dtype()),  # pyright: ignore[reportArgumentType]
            "ref": pd.Series([REFERENCE_DATE], dtype=PROV_SCHEMA.column("ref").pandas_dtype()),  # pyright: ignore[reportArgumentType]
            "method": pd.Series(["observed"], dtype=PROV_SCHEMA.column("method").pandas_dtype()),  # pyright: ignore[reportArgumentType]
        }
    )
    minted = _mint(
        _curated(root, "ids"), groups, _schema(root, "ids", curated=True), _project_version(root)
    )
    return {
        "classification": _frame(_schema(root, "classification", curated=False), classification),
        "region": region,
        "relation": relation,
        "_prov": prov,
        "ids": minted,
    }


def write(root: Path, frames: Mapping[str, pd.DataFrame], target: Path | None = None) -> list[Path]:
    """Write the tables with the codec: ``ids`` to ``build/curated``, the rest to ``data/``."""
    written: list[Path] = []
    for name in sorted(frames):
        if name == "ids":
            directory = (target or root) / ("curated" if target else "build/curated")
            schema = _schema(root, name, curated=True)
        else:
            directory = target or root / "data"
            schema = PROV_SCHEMA if name == "_prov" else _schema(root, name, curated=False)
        directory.mkdir(parents=True, exist_ok=True)
        written += codec.write_table(frames[name], schema, directory)
    return written


def _check(root: Path, frames: Mapping[str, pd.DataFrame]) -> int:
    with tempfile.TemporaryDirectory(prefix="mundi-wesp-check-") as scratch:
        fresh = Path(scratch)
        written = write(root, frames, fresh)
        stale = [
            p.name
            for p in written
            if not (_committed(root, p).is_file())
            or _committed(root, p).read_bytes() != p.read_bytes()
        ]
        shutil.rmtree(fresh, ignore_errors=True)
    if stale:
        print(f"prepare --check: out of date: {sorted(stale)}", file=sys.stderr)
        return 1
    print("prepare --check: data/ and ids.csv are up to date")
    return 0


def _committed(root: Path, fresh: Path) -> Path:
    """Where the committed copy of a freshly written file lives."""
    if fresh.parent.name == "curated":
        return root / "build" / "curated" / fresh.name
    return root / "data" / fresh.name


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed wesp tables.")
    parser.add_argument("--root", type=Path, default=ROOT, help="the mundi-data-un directory")
    parser.add_argument("--check", action="store_true", help="fail if data/ would change")
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    try:
        frames = prepare(root, MundiLookup())
        if args.check:
            return _check(root, frames)
        write(root, frames)
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
