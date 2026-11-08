"""Prepare the committed spine tables from pycountry, UN M49 and the curated tables.

This is the maintainer step (ADR 0004, 0006; spec "Tables"); neither the hatch hook nor
``r2 check`` runs it. It reads:

* ISO 3166-1, 3166-2 and 3166-3 through the pinned pycountry 26.2.16 (a maintainer-only
  dependency; never a runtime dependency of ``mundi-spine``);
* the UN M49 table, listed in ``build/sources.toml`` and fetched through
  ``mundi_build.sources`` into the downloaded-sources cache (ADR 0012);
* the curated tables in ``build/curated/`` (read here, not shipped) and the hand-edited
  shipped tables in ``data/`` (``admin_levels``, ``territorial_overlaps``,
  ``reserved_tags``, ``relations``, ``code_systems``);

and writes the generated committed tables to ``data/`` with the CSV codec: ``region``,
``relation``, ``aliases``, ``edge_changes``, ``level_coverage`` and ``_prov``. The same
inputs give the same bytes: no clock, no randomness. The reference dates in ``_prov`` are
the ``retrieved`` dates of ``build/sources.toml``.

Run it from the repository root::

    uv run --with pycountry==26.2.16 python packages/mundi-spine/build/prepare.py
    uv run --with pycountry==26.2.16 python packages/mundi-spine/build/prepare.py --check
    uv run --with pycountry==26.2.16 python packages/mundi-spine/build/prepare.py seed

``--check`` regenerates in a scratch directory and fails when ``data/`` differs. ``seed``
appends proposals for the pairs and ISO types the curated ``admin_levels.csv`` and
``iso_subdivision_types.csv`` lack, and never changes an existing row.

Before writing, the generated tables go through ``mundi_build.validate`` as the spine
(REQ-14, 26, 29, 30, 31, 32, 48, 61 and the derived columns), together with the curated
``dual_identities``. Upstream-only rules run here because upstream is only visible here:
REQ-16 (``source`` per former code), REQ-25 (a level for every ISO type pair), REQ-52
(overrides against upstream type and parent), REQ-53 (subtype vocabulary), REQ-12 and
REQ-48 (duals and composites against ISO).

Release diff (REQ-20..24, REQ-49..51): the generated tables are compared with the previous
release by ``mundi_build.diff``. ``build/config.toml`` pins ``previous_release``: the
committed tables at the repository tag ``mundi-spine/v<previous_release>`` are read with
``show``. When it is empty (the first release) the previous release is built from the
committed baseline ``build/baseline/pycountry-24.6.1.csv`` (ISO 3166-2 names and parents of
pycountry 24.6.1, written once by ``build/make_baseline.py``), so the 121 subdivision names
that changed since become ``former_name`` aliases. ``release_date`` is the ``retrieved``
date of the pinned pycountry. ``edge_changes``, the ``valid_to`` of removed regions and the
``valid_from`` of added ones come from the diff; a failure (a reuse, a revival, a removed
``ids.csv`` or alias row, an unmatched ``changes.csv`` row) stops the build.

A withdrawn ISO 3166-3 country becomes a retired region whose ``valid_to`` is its withdrawal
date; a date given as a bare year becomes January 1 of that year, because ISO does not say
more.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import html.parser
import importlib
import io
import math
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pandas as pd
from mundi_build import codec
from mundi_build.diff import ByCode, Previous, Tables, diff
from mundi_build.hatch import edge_hash
from mundi_build.schema import (
    CODE_SYSTEMS_SCHEMA,
    PROV_SCHEMA,
    RELATIONS_SCHEMA,
    TableSchema,
    load_schema,
)
from mundi_build.sources import SourceEntry, SourceError, fetch, load_sources
from mundi_build.validate import Finding, validate
from mundi_build.writer import (
    LoadedTables,
    NamespaceSpec,
    PackageMeta,
    ProvRecord,
    RelationSpec,
    TableInput,
)

__all__ = [
    "Country",
    "DiffConfig",
    "M49Row",
    "PrepareError",
    "PreviousRelease",
    "Subdivision",
    "Upstream",
    "Withdrawn",
    "generate",
    "load_config",
    "load_upstream",
    "locate_previous",
    "main",
    "parse_m49",
    "prepare",
]

PYCOUNTRY_SOURCE = "pycountry-26.2.16"
PYCOUNTRY_VERSION = "26.2.16"
M49_SOURCE = "un-m49"
CURATED_SOURCE = "mundi-curated"
PROVIDER = "mundi"
WORLD = "XX"
ROOT = Path(__file__).resolve().parent.parent
GENERATED = ("region", "relation", "aliases", "edge_changes", "level_coverage")
CURATED = (
    "ids",
    "former_codes",
    "dual_identities",
    "common_names",
    "changes",
    "admin_level_overrides",
    "partial_levels",
    "iso_subdivision_types",
    "country_continents",
)
SHIPPED_CURATED = ("admin_levels", "territorial_overlaps", "reserved_tags")
_SUBTYPE_ISO_COUNTRY = "constituent_country"
_M49_HEADER = (
    "Global Code",
    "Global Name",
    "Region Code",
    "Region Name",
    "Sub-region Code",
    "Sub-region Name",
    "Intermediate Region Code",
    "Intermediate Region Name",
    "Country or Area",
    "M49 Code",
    "ISO-alpha2 Code",
    "ISO-alpha3 Code",
)


class PrepareError(Exception):
    """The upstream and the curated tables disagree; the message lists every problem."""


# --------------------------------------------------------------------------- upstream


@dataclass(frozen=True)
class Country:
    """An ISO 3166-1 entry."""

    alpha_2: str
    alpha_3: str
    numeric: str
    name: str
    common_name: str | None = None
    official_name: str | None = None


@dataclass(frozen=True)
class Subdivision:
    """An ISO 3166-2 entry; ``parent_code`` is the ISO parent or ``None``."""

    code: str
    name: str
    type: str
    country_code: str
    parent_code: str | None = None


@dataclass(frozen=True)
class Withdrawn:
    """An ISO 3166-3 entry; ``withdrawal_date`` is ``YYYY`` or ``YYYY-MM-DD`` or ``None``."""

    alpha_4: str
    name: str
    withdrawal_date: str | None = None


@dataclass(frozen=True)
class M49Row:
    """One row of the M49 table: a country or area and the areas that contain it."""

    code: str
    name: str
    alpha_2: str
    alpha_3: str
    region: tuple[str, str] | None = None
    sub_region: tuple[str, str] | None = None
    intermediate: tuple[str, str] | None = None


@dataclass(frozen=True)
class Upstream:
    """Everything prepare reads from outside the repository."""

    pycountry_version: str
    countries: Sequence[Country]
    subdivisions: Sequence[Subdivision]
    withdrawn: Sequence[Withdrawn]
    m49: Sequence[M49Row]


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def load_upstream(sources: Mapping[str, SourceEntry], provider: str = PROVIDER) -> Upstream:
    """Read the pinned pycountry and the cached M49 table (downloaded on demand)."""
    try:
        pycountry: Any = importlib.import_module("pycountry")
    except ImportError as exc:
        raise PrepareError(
            "pycountry is a maintainer-only dependency; run prepare with "
            f"`uv run --with pycountry=={PYCOUNTRY_VERSION} python ...`"
        ) from exc
    version = str(getattr(pycountry, "__version__", ""))
    if version != PYCOUNTRY_VERSION:
        raise PrepareError(f"pycountry {PYCOUNTRY_VERSION} is pinned, found {version!r}")
    countries = [
        Country(
            c.alpha_2,
            c.alpha_3,
            c.numeric,
            c.name,
            _text(getattr(c, "common_name", None)),
            _text(getattr(c, "official_name", None)),
        )
        for c in pycountry.countries
    ]
    subdivisions = [
        Subdivision(s.code, s.name, s.type, s.country_code, _text(s.parent_code))
        for s in pycountry.subdivisions
    ]
    withdrawn = [
        Withdrawn(h.alpha_4, h.name, _text(getattr(h, "withdrawal_date", None)))
        for h in pycountry.historic_countries
    ]
    path = fetch(sources[M49_SOURCE], provider)
    return Upstream(version, countries, subdivisions, withdrawn, parse_m49(path.read_bytes()))


class _M49Table(html.parser.HTMLParser):
    """Collect the rows of the table ``downloadTableEN`` (comments are skipped)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._inside = False
        self._cell: list[str] | None = None
        self._row: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table" and dict(attrs).get("id") == "downloadTableEN":
            self._inside = True
        elif self._inside and tag == "tr":
            self._row = []
        elif self._inside and tag == "td" and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if not self._inside:
            return
        if tag == "table":
            self._inside = False
        elif tag == "td" and self._cell is not None and self._row is not None:
            self._row.append(unicodedata.normalize("NFC", "".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def parse_m49(page: bytes) -> list[M49Row]:
    """Parse the M49 overview page: the table ``downloadTableEN`` as ``M49Row`` values."""
    parser = _M49Table()
    parser.feed(page.decode("utf-8"))
    if not parser.rows or tuple(parser.rows[0][: len(_M49_HEADER)]) != _M49_HEADER:
        raise PrepareError("the M49 page has no table downloadTableEN with the expected header")
    rows: list[M49Row] = []
    for cells in parser.rows[1:]:
        if len(cells) < len(_M49_HEADER):
            raise PrepareError(f"M49 row has {len(cells)} cells: {cells}")

        def area(code: str, name: str) -> tuple[str, str] | None:
            return (code, name) if code else None

        rows.append(
            M49Row(
                code=cells[9],
                name=cells[8],
                alpha_2=cells[10],
                alpha_3=cells[11],
                region=area(cells[2], cells[3]),
                sub_region=area(cells[4], cells[5]),
                intermediate=area(cells[6], cells[7]),
            )
        )
    return rows


# ---------------------------------------------------------------------------- curated


@dataclass
class Curated:
    """The curated and the hand-edited shipped tables as lists of plain row dicts."""

    tables: dict[str, list[dict[str, Any]]]
    schemas: dict[str, TableSchema]

    def __getitem__(self, name: str) -> list[dict[str, Any]]:
        return self.tables[name]


def _py(value: object) -> Any:
    if value is None or value is pd.NA or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat()
    item = getattr(value, "item", None)
    return item() if callable(item) else value


def read_rows(schema: TableSchema, directory: Path) -> list[dict[str, Any]]:
    frame = codec.read_table(schema, directory)
    return [{k: _py(v) for k, v in row.items()} for row in frame.to_dict("records")]


def load_curated(root: Path) -> Curated:
    """Read ``build/curated/*`` and the hand-edited tables of ``data/``."""
    tables: dict[str, list[dict[str, Any]]] = {}
    schemas: dict[str, TableSchema] = {}
    places = [(name, root / "build" / "curated") for name in CURATED]
    places += [(name, root / "data") for name in SHIPPED_CURATED]
    for name, directory in places:
        schema_dir = directory if directory.name == "curated" else root / "schema"
        schema = load_schema(schema_dir / f"{name}.schema.toml")
        schemas[name] = schema
        tables[name] = read_rows(schema, directory)
    return Curated(tables, schemas)


# ----------------------------------------------------------------------- generation


@dataclass
class _Problems:
    items: list[str] = field(default_factory=list[str])

    def add(self, text: str) -> None:
        self.items.append(text)

    def raise_if_any(self) -> None:
        if self.items:
            shown = "\n".join(f"- {p}" for p in self.items[:50])
            more = len(self.items) - 50
            tail = f"\n... and {more} more" if more > 0 else ""
            raise PrepareError(f"{len(self.items)} problem(s):\n{shown}{tail}")


def _iso_suffix(code: str) -> str:
    return code.split("-", 1)[1]


def _subtype_slug(iso_type: str) -> str:
    """The proposed snake_case subtype of an ISO subdivision type."""
    decomposed = unicodedata.normalize("NFKD", iso_type)
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", ascii_only.lower()).strip("_")


def _depth(code: str, subs: Mapping[str, Subdivision]) -> int:
    depth = 1
    seen = {code}
    parent = subs[code].parent_code
    while parent is not None:
        if parent in seen or parent not in subs:
            raise PrepareError(f"ISO parent chain of {code} is broken at {parent}")
        seen.add(parent)
        depth += 1
        parent = subs[parent].parent_code
    return depth


@dataclass
class _Rows:
    """Generated rows, one dict per row, keyed by committed column names."""

    region: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    relation: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    aliases: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])


def _region(rid: str, name: str, kind: str, prov: int, **fields: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": rid,
        "name": name,
        "type": kind,
        "subtype": None,
        "subdivision_type": None,
        "country_id": None,
        "admin_level": None,
        "short_code": None,
        "long_code": None,
        "numeric_code": None,
        "valid_from": None,
        "valid_to": None,
        "parent_id": None,
        "_prov": prov,
    }
    row.update(fields)
    return row


def _withdrawal(date: str | None) -> str | None:
    if date is None:
        return None
    return f"{date}-01-01" if re.fullmatch(r"\d{4}", date) else date


def generate(up: Upstream, cur: Curated, schemas: Mapping[str, TableSchema]) -> dict[str, Any]:
    """The generated rows and the derived facts, before validation.

    Returns ``{"region": rows, "relation": rows, "aliases": rows}``. Every disagreement
    between upstream and the curated tables is collected and raised together as a
    ``PrepareError``.
    """
    problems = _Problems()
    out = _Rows()
    prov_iso, prov_cur, prov_m49 = 1, 2, 3

    countries = {c.alpha_2: c for c in up.countries}
    subs = {s.code: s for s in up.subdivisions}
    children: dict[str, list[str]] = {}
    for s in up.subdivisions:
        if s.parent_code is not None:
            children.setdefault(s.parent_code, []).append(s.code)

    # ---- curated ids: world, continents, user-assigned codes
    world: list[dict[str, Any]] = []
    continents: dict[str, dict[str, Any]] = {}
    user_assigned: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for row in cur["ids"]:
        rid = row["id"]
        if rid in seen_ids:
            problems.add(f"ids.csv repeats {rid}")
        seen_ids.add(rid)
        match row["system"]:
            case "world" if rid == WORLD:
                world.append(row)
            case "continent" if re.fullmatch(r"X[A-Z]{2}", rid) and rid != WORLD:
                continents[rid] = row
            case "user_assigned" if re.fullmatch(r"[A-Z]{2}", rid) and rid not in countries:
                user_assigned.append(row)
            case system:
                problems.add(f"ids.csv row {rid}: unexpected system {system!r} for this id")
    if len(world) != 1:
        problems.add("ids.csv must hold the world row XX")
    for rid in sorted(continents):
        row = continents[rid]
        out.region.append(_region(rid, row["name"], "continent", prov_cur))
    for row in world:
        out.region.append(_region(WORLD, row["name"], "world", prov_cur))
    user_ids = sorted(r["id"] for r in user_assigned)
    for row in user_assigned:
        rid = row["id"]
        out.region.append(
            _region(
                rid,
                row["name"],
                "country",
                prov_cur,
                country_id=rid,
                admin_level=0,
                short_code=rid,
            )
        )

    # ---- duals and composites (REQ-12, REQ-48)
    dual_pairs: dict[str, str] = {}
    composites: dict[str, str] = {}
    for row in cur["dual_identities"]:
        code, owner, kind = row["iso3166_2"], row["iso3166_1"], row["kind"]
        if code not in subs:
            problems.add(f"dual_identities {code}: not an ISO 3166-2 code of the pinned source")
            continue
        if owner not in countries:
            problems.add(f"dual_identities {code}: {owner} is not an ISO 3166-1 code")
            continue
        if code.split("-")[0] == owner:
            problems.add(f"dual_identities {code}: the prefix equals the ISO 3166-1 code {owner}")
        if kind == "dual":
            if subs[code].parent_code is not None or code in children:
                problems.add(f"dual_identities {code}: a dual has no ISO parent and no children")
            dual_pairs[code] = owner
        else:
            composites[code] = owner
    owners = Counter(dual_pairs.values())
    for owner, count in sorted(owners.items()):
        if count > 1:
            problems.add(f"dual_identities: {owner} is the ISO 3166-1 side of {count} dual rows")

    # ---- countries
    for c in sorted(up.countries, key=lambda c: c.alpha_2):
        if c.alpha_2 == WORLD:
            problems.add("XX is the world and never a country (REQ-3)")
        out.region.append(
            _region(
                c.alpha_2,
                c.name,
                "country",
                prov_iso,
                country_id=c.alpha_2,
                admin_level=0,
                short_code=c.alpha_2,
                long_code=c.alpha_3,
                numeric_code=c.numeric,
            )
        )
    current_countries = sorted([*countries, *user_ids])

    # ---- withdrawn countries (REQ-4)
    for w in sorted(up.withdrawn, key=lambda w: w.alpha_4):
        out.region.append(
            _region(
                w.alpha_4,
                w.name,
                "withdrawn_country",
                prov_iso,
                valid_to=_withdrawal(w.withdrawal_date),
            )
        )

    # ---- M49 areas and the m49 partition (REQ-61)
    areas: dict[str, str] = {}
    area_parent: dict[str, str] = {}
    m49_of: dict[str, str] = {}
    for row in up.m49:
        chain = [a for a in (row.region, row.sub_region, row.intermediate) if a is not None]
        for position, (code, name) in enumerate(chain):
            if areas.setdefault(code, name) != name:
                problems.add(f"M49 area {code} has two names: {areas[code]!r} and {name!r}")
            above = WORLD if position == 0 else f"XX-M49:{chain[position - 1][0]}"
            if area_parent.setdefault(code, above) != above:
                problems.add(f"M49 area {code} has two parents: {area_parent[code]} and {above}")
        if row.alpha_2 not in countries:
            problems.add(f"M49 row {row.code} {row.name!r}: {row.alpha_2!r} is not in pycountry")
            continue
        m49_of[row.alpha_2] = f"XX-M49:{chain[-1][0]}" if chain else WORLD
        c = countries[row.alpha_2]
        if row.code != c.numeric or row.alpha_3 != c.alpha_3:
            problems.add(f"M49 row {row.alpha_2} disagrees with ISO 3166-1 numeric or alpha-3")
    for code in sorted(areas):
        out.region.append(
            _region(
                f"XX-M49:{code}",
                areas[code],
                "m49_area",
                prov_m49,
                short_code=code,
                numeric_code=code,
            )
        )
        out.relation.append(
            {
                "child": f"XX-M49:{code}",
                "parent": area_parent[code],
                "relation": "m49",
                "_prov": prov_m49,
            }
        )
    for alpha_2 in sorted(m49_of):
        out.relation.append(
            {"child": alpha_2, "parent": m49_of[alpha_2], "relation": "m49", "_prov": prov_m49}
        )
    out.aliases.append(
        {
            "alias": "001",
            "kind": "alternate_code",
            "id": WORLD,
            "valid_to": None,
            "source": "UN M49 code 001 (World)",
            "_prov": prov_m49,
        }
    )

    # ---- subtype vocabulary and admin levels (REQ-25, REQ-52, REQ-53)
    vocabulary = {r["iso_type"]: r["subtype"] for r in cur["iso_subdivision_types"]}
    pair_level = {
        (r["country"], r["subdivision_type"]): r["admin_level"] for r in cur["admin_levels"]
    }
    overrides = {r["id"]: r for r in cur["admin_level_overrides"]}
    region_schema = schemas["region"]
    subtype_levels = set(region_schema.column("subtype").levels)
    dual_codes = set(dual_pairs)
    kept = [s for s in up.subdivisions if s.code not in dual_codes]
    kept_by_code = {s.code: s for s in kept}
    missing_types = sorted({s.type for s in kept} - set(vocabulary))
    if missing_types:
        problems.add(f"iso_subdivision_types.csv lacks the ISO types {missing_types} (REQ-53)")
    used_subtypes = {vocabulary[t] for t in {s.type for s in kept} if t in vocabulary}
    unknown_subtypes = sorted(used_subtypes - subtype_levels)
    if unknown_subtypes:
        problems.add(
            f"region.schema.toml lacks the subtype levels {unknown_subtypes} (REQ-27); "
            "add them to the levels of the subtype column"
        )
    missing_pairs = sorted({(s.country_code, s.type) for s in kept} - set(pair_level))
    if missing_pairs:
        problems.add(f"admin_levels.csv lacks the (country, type) pairs {missing_pairs} (REQ-25)")
    for rid, row in sorted(overrides.items()):
        sub = kept_by_code.get(rid)
        if sub is None:
            problems.add(f"admin_level_overrides {rid}: not an ISO 3166-2 region of the spine")
            continue
        if row["expected_type"] != sub.type:
            problems.add(
                f"admin_level_overrides {rid}: expected_type {row['expected_type']!r} but "
                f"upstream type is {sub.type!r}"
            )
        if row["expected_parent"] != sub.parent_code:
            problems.add(
                f"admin_level_overrides {rid}: expected_parent {row['expected_parent']!r} but "
                f"upstream parent is {sub.parent_code!r}"
            )
    level_of: dict[str, int | None] = {}
    for s in kept:
        if s.code in overrides:
            level_of[s.code] = overrides[s.code]["admin_level"]
        else:
            level_of[s.code] = pair_level.get((s.country_code, s.type))
    for s in kept:
        if s.country_code not in countries:
            problems.add(f"subdivision {s.code}: country {s.country_code} is not in pycountry")
        if s.parent_code is not None and s.parent_code not in kept_by_code:
            problems.add(f"subdivision {s.code}: ISO parent {s.parent_code} is not a spine region")
        out.region.append(
            _region(
                s.code,
                s.name,
                "subdivision",
                prov_iso,
                subtype=vocabulary.get(s.type),
                subdivision_type=s.type,
                country_id=s.country_code,
                admin_level=level_of[s.code],
                short_code=_iso_suffix(s.code),
            )
        )
    problems.raise_if_any()

    # ---- default tree and the subdivision overlay (REQ-29)
    default: dict[str, str] = {}
    overlay: set[tuple[str, str]] = set()

    def nearest(code: str) -> str:
        """Nearest ISO ancestor with an admin_level, else the country."""
        parent = kept_by_code[code].parent_code
        while parent is not None and level_of[parent] is None:
            parent = kept_by_code[parent].parent_code
        return parent if parent is not None else kept_by_code[code].country_code

    for s in kept:
        if s.parent_code is not None and level_of[s.parent_code] is None:
            overlay.add((s.code, s.parent_code))
        if level_of[s.code] is None:
            overlay.add((s.code, nearest(s.code)))
        else:
            default[s.code] = nearest(s.code)
    for c in current_countries:
        default[c] = WORLD
    for w in up.withdrawn:
        default[w.alpha_4] = WORLD
    parent_of = dict(default)
    for child in sorted(default):
        out.relation.append(
            {
                "child": child,
                "parent": default[child],
                "relation": "default",
                "_prov": prov_iso if child in kept_by_code or child in countries else prov_cur,
            }
        )
    for child, parent in sorted(overlay):
        out.relation.append(
            {"child": child, "parent": parent, "relation": "subdivision_overlay", "_prov": prov_iso}
        )

    # ---- continents (REQ-31)
    covered: set[str] = set()
    for row in cur["country_continents"]:
        country, continent = row["country"], row["continent"]
        if country not in current_countries:
            problems.add(f"country_continents: {country} is not a current country")
        if continent not in continents:
            problems.add(f"country_continents: {continent} is not a continent id")
        covered.add(country)
        out.relation.append(
            {"child": country, "parent": continent, "relation": "continent", "_prov": prov_cur}
        )
    lacking = sorted(set(current_countries) - covered)
    if lacking:
        problems.add(f"country_continents lacks a continent for {lacking} (REQ-31)")

    # ---- sovereignty and territorial overlaps (REQ-32, REQ-54)
    for code in sorted(dual_pairs):
        out.relation.append(
            {
                "child": dual_pairs[code],
                "parent": code.split("-")[0],
                "relation": "sovereignty",
                "_prov": prov_cur,
            }
        )
        out.aliases.append(
            {
                "alias": code,
                "kind": "iso3166_2_dual",
                "id": dual_pairs[code],
                "valid_to": None,
                "source": None,
                "_prov": prov_cur,
            }
        )
    overlap_rows = cur["territorial_overlaps"]
    ids_now = {r["id"] for r in out.region}
    for row in overlap_rows:
        for side in (row["child"], row["other"]):
            if side not in ids_now:
                problems.add(
                    f"territorial_overlaps {row['child']}/{row['other']}: no region {side}"
                )
        out.relation.append(
            {
                "child": row["child"],
                "parent": row["other"],
                "relation": "territorial_overlap",
                "_prov": prov_cur,
            }
        )
    composite_overlaps = {
        (r["child"], r["other"]) for r in overlap_rows if r["kind"] == "composite"
    }
    composite_rows = {(owner, code) for code, owner in composites.items()}
    if composite_overlaps != composite_rows:
        problems.add(
            "dual_identities (composite) and territorial_overlaps (composite) disagree: "
            f"{sorted(composite_overlaps ^ composite_rows)} (REQ-48)"
        )

    # ---- aliases: former codes (REQ-16), common names (REQ-47)
    for row in cur["former_codes"]:
        old, new = row["old_code"], row["new_id"]
        if not (row["source"] or "").strip():
            problems.add(f"former_codes {old}->{new}: the source is empty (REQ-16)")
        if old in ids_now:
            problems.add(f"former_codes {old}: the old code is a region id")
        if new not in ids_now:
            problems.add(f"former_codes {old}->{new}: new_id is not a region")
        out.aliases.append(
            {
                "alias": old,
                "kind": "former_code",
                "id": new,
                "valid_to": row["changed_on"],
                "source": row["source"],
                "_prov": prov_cur,
            }
        )
    curated_names = {(r["name"], r["id"]) for r in cur["common_names"]}
    for row in cur["common_names"]:
        if not (row["source"] or "").strip():
            problems.add(f"common_names {row['name']}->{row['id']}: the source is empty (REQ-47)")
        if row["id"] not in countries and row["id"] not in user_ids:
            problems.add(f"common_names {row['name']}: {row['id']} is not a country")
        out.aliases.append(
            {
                "alias": row["name"],
                "kind": "common_name",
                "id": row["id"],
                "valid_to": None,
                "source": row["source"],
                "_prov": prov_cur,
            }
        )
    for c in sorted(up.countries, key=lambda c: c.alpha_2):
        for field_name, text in (
            ("common_name", c.common_name),
            ("official_name", c.official_name),
        ):
            if text is None or text == c.name or (text, c.alpha_2) in curated_names:
                continue
            out.aliases.append(
                {
                    "alias": text,
                    "kind": "common_name",
                    "id": c.alpha_2,
                    "valid_to": None,
                    "source": f"pycountry {up.pycountry_version} {field_name}",
                    "_prov": prov_iso,
                }
            )
    problems.raise_if_any()

    for row in out.region:
        row["parent_id"] = parent_of.get(row["id"])
    return {"region": out.region, "relation": out.relation, "aliases": out.aliases}


# ----------------------------------------------------------------------- frames


def _frame(schema: TableSchema, rows: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
    """A frame with the exact schema dtypes (``_prov`` last) from row dicts."""
    listed = list(rows)
    data: dict[str, Any] = {}
    for spec in schema.storage_columns():
        values = [row.get(spec.name) for row in listed]
        if spec.dtype == "date":
            stamps = pd.to_datetime(pd.Series(values, dtype=object))
            data[spec.name] = stamps.astype("datetime64[s]")
        else:
            data[spec.name] = pd.Series(values, dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
    return pd.DataFrame(data)


def _prov_records(
    sources: Mapping[str, SourceEntry], previous: PreviousRelease | None = None
) -> list[ProvRecord]:
    iso, m49, cur = sources[PYCOUNTRY_SOURCE], sources[M49_SOURCE], sources[CURATED_SOURCE]
    records = [
        ProvRecord(1, PYCOUNTRY_SOURCE, iso.retrieved, "observed"),
        ProvRecord(2, CURATED_SOURCE, cur.retrieved, "observed"),
        ProvRecord(3, M49_SOURCE, m49.retrieved, "observed"),
        ProvRecord(4, CURATED_SOURCE, cur.retrieved, "derived:level_coverage"),
    ]
    if previous is not None and previous.source is not None:
        records.append(
            ProvRecord(DIFF_PROV, previous.source, sources[previous.source].retrieved, "observed")
        )
    return records


# --------------------------------------------------------------- the previous release

CONFIG_FILE = "config.toml"
DIFF_PROV = 5
TAG_PREFIX = "mundi-spine/v"
_NULL = "\\N"


@dataclass(frozen=True)
class DiffConfig:
    """``build/config.toml``: what the release diff compares against (REQ-24, REQ-51)."""

    previous_release: str
    baseline_source: str
    baseline_file: Path
    baseline_sha256: str


@dataclass(frozen=True)
class PreviousRelease:
    """The previous release for the diff and the ``sources.toml`` entry its rows come from.

    ``source`` is the provenance of the rows the diff writes (``former_name`` aliases and
    ``edge_changes``): the baseline's pycountry release, or ``None`` when the previous
    release is a tag of this repository (the rows are then curated-derived).
    """

    tables: Previous
    source: str | None


def load_config(root: Path) -> DiffConfig:
    """Read ``build/config.toml`` (``[diff]`` and ``[diff.baseline]``)."""
    path = root / "build" / CONFIG_FILE
    try:
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
        section = raw["diff"]
        baseline = section["baseline"]
        return DiffConfig(
            previous_release=str(section["previous_release"]),
            baseline_source=str(baseline["source"]),
            baseline_file=path.parent / str(baseline["file"]),
            baseline_sha256=str(baseline["sha256"]),
        )
    except (OSError, KeyError, tomllib.TOMLDecodeError) as exc:
        raise PrepareError(f"{path}: cannot read the [diff] configuration: {exc!r}") from exc


def load_baseline(config: DiffConfig) -> list[Subdivision]:
    """The ISO 3166-2 subdivisions of the committed baseline file, after checking its SHA-256."""
    try:
        data = config.baseline_file.read_bytes()
    except OSError as exc:
        raise PrepareError(f"cannot read the baseline {config.baseline_file}: {exc}") from exc
    found = hashlib.sha256(data).hexdigest()
    if found != config.baseline_sha256:
        raise PrepareError(
            f"{config.baseline_file.name}: SHA-256 {found} differs from the pinned "
            f"{config.baseline_sha256} in build/{CONFIG_FILE}"
        )
    reader = csv.DictReader(io.StringIO(data.decode("utf-8"), newline=""))
    if reader.fieldnames != ["code", "name", "parent", "type"]:
        raise PrepareError(f"{config.baseline_file.name}: unexpected header {reader.fieldnames}")
    return [
        Subdivision(
            code=row["code"],
            name=unicodedata.normalize("NFC", row["name"]),
            type=row["type"],
            country_code=row["code"].split("-", 1)[0],
            parent_code=None if row["parent"] == _NULL else row["parent"],
        )
        for row in reader
    ]


def spine_version(root: Path) -> str:
    """The CalVer of the release being built: the project version without its pre-release tag."""
    with (root / "pyproject.toml").open("rb") as handle:
        version = str(tomllib.load(handle)["project"]["version"])
    found = re.match(r"\d+\.\d+\.\d+", version)
    if found is None:
        raise PrepareError(f"pyproject.toml: version {version!r} is not CalVer")
    return found.group(0)


def _git(root: Path, *args: str) -> bytes:
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", b"") or b""
        raise PrepareError(
            f"git {' '.join(args)} failed: {detail.decode().strip() or exc}"
        ) from exc
    return done.stdout


def tag_release(
    root: Path, version: str, schemas: Mapping[str, TableSchema], curated: Curated
) -> Previous:
    """The committed tables of the release at the repository tag ``mundi-spine/v<version>``.

    Read with ``show``, decoded with the current schemas; the working tree is not used.
    """
    tag = f"{TAG_PREFIX}{version}"
    prefix = _git(root, "rev-parse", "--show-prefix").decode().strip()

    def committed(relative: str, schema: TableSchema) -> pd.DataFrame:
        data = _git(root, "show", f"{tag}:{prefix}{relative}")
        try:
            return codec.decode(data, schema)
        except codec.CodecError as exc:
            raise PrepareError(f"{tag}:{prefix}{relative}: {exc}") from exc

    generated = {
        n: committed(f"data/{n}.csv", schemas[n]) for n in GENERATED if n != "level_coverage"
    }
    return Previous(
        generated["region"],
        generated["relation"],
        generated["aliases"],
        committed("build/curated/ids.csv", curated.schemas["ids"]),
        generated["edge_changes"],
        committed("build/curated/changes.csv", curated.schemas["changes"]),
        f"spine {version}",
    )


def baseline_release(
    up: Upstream,
    cur: Curated,
    schemas: Mapping[str, TableSchema],
    config: DiffConfig,
    sources: Mapping[str, SourceEntry],
) -> Previous:
    """The first release's previous release: today's tables with the baseline's subdivisions.

    Countries, withdrawn countries and M49 areas are taken from ``up`` (no country was renamed
    since pycountry 24.6.1, REQ-51); the subdivisions are the baseline's.
    """
    entry = sources[config.baseline_source]
    old = replace(
        up,
        pycountry_version=entry.revision or config.baseline_source,
        subdivisions=load_baseline(config),
    )
    rows = generate(old, cur, schemas)
    return Previous(
        _frame(schemas["region"], rows["region"]),
        _frame(schemas["relation"], rows["relation"]),
        _frame(schemas["aliases"], rows["aliases"]),
        _frame(cur.schemas["ids"], cur["ids"]),
        _frame(schemas["edge_changes"], []),
        None,
        f"pycountry {old.pycountry_version}",
    )


def locate_previous(
    root: Path, up: Upstream, sources: Mapping[str, SourceEntry]
) -> PreviousRelease:
    """The previous release pinned by ``build/config.toml``: a tag, or the baseline (first release)."""
    config = load_config(root)
    cur = load_curated(root)
    schemas = {name: load_schema(root / "schema" / f"{name}.schema.toml") for name in GENERATED}
    if config.previous_release:
        return PreviousRelease(tag_release(root, config.previous_release, schemas, cur), None)
    tables = baseline_release(up, cur, schemas, config, sources)
    return PreviousRelease(tables, config.baseline_source)


def _apply_diff(
    root: Path,
    frames: dict[str, pd.DataFrame],
    cur: Curated,
    previous: PreviousRelease,
    sources: Mapping[str, SourceEntry],
    prov: int,
) -> None:
    """Replace the generated frames by the diff against ``previous``; raise on a failure."""
    result = diff(
        previous.tables,
        Tables(frames["region"], frames["relation"], frames["aliases"]),
        identity=ByCode(),
        ids=_frame(cur.schemas["ids"], cur["ids"]),
        changes=_frame(cur.schemas["changes"], cur["changes"]),
        release_date=dt.date.fromisoformat(sources[PYCOUNTRY_SOURCE].retrieved),
        version=spine_version(root),
    )
    if not result.ok:
        shown = "\n".join(f"- [{f.rule}] {f.message}" for f in result.failures[:50])
        raise PrepareError(f"the release diff failed ({len(result.failures)} problem(s)):\n{shown}")
    frames["region"] = result.region
    frames["relation"] = result.relation
    for name, table in (("aliases", result.aliases), ("edge_changes", result.edge_changes)):
        table["_prov"] = table["_prov"].fillna(prov)  # only the rows the diff wrote are NA
        frames[name] = table


def _findings(findings: Sequence[Finding]) -> str:
    return "\n".join(f"- [{f.rule}] {f.table}: {f.message} (rows: {f.rows[:5]})" for f in findings)


def prepare(
    root: Path,
    up: Upstream,
    sources: Mapping[str, SourceEntry],
    previous: PreviousRelease | None = None,
) -> dict[str, pd.DataFrame]:
    """Generate and validate every generated table of the spine at ``root``.

    With ``previous`` (``locate_previous``) the tables are diffed against that release first
    (REQ-20); without it nothing is compared and ``edge_changes`` is empty. Returns the
    frames by committed name (``_prov`` included). Raises ``PrepareError``.
    """
    cur = load_curated(root)
    schemas = {name: load_schema(root / "schema" / f"{name}.schema.toml") for name in GENERATED}
    rows = generate(up, cur, schemas)
    frames = {name: _frame(schemas[name], rows[name]) for name in rows}
    frames["edge_changes"] = _frame(schemas["edge_changes"], [])
    frames["level_coverage"] = _frame(schemas["level_coverage"], [])
    if previous is not None:
        diff_prov = DIFF_PROV if previous.source is not None else 2
        _apply_diff(root, frames, cur, previous, sources, diff_prov)

    prov = _prov_records(sources, previous)
    namespaces = [
        NamespaceSpec(**{k: _py(v) for k, v in row.items()})
        for row in read_rows(CODE_SYSTEMS_SCHEMA, root / "data")
    ]
    relations = [
        RelationSpec(**{k: _py(v) for k, v in row.items()})
        for row in read_rows(RELATIONS_SCHEMA, root / "data")
    ]
    shipped = [TableInput(cur.schemas[n], _frame(cur.schemas[n], cur[n])) for n in SHIPPED_CURATED]

    def run(extra: Sequence[TableInput]) -> Any:
        tables = [TableInput(schemas[n], frames[n]) for n in sorted(frames)]
        meta = PackageMeta("mundi-spine", PROVIDER, "0", {}, None, None)
        loaded = LoadedTables([*tables, *shipped, *extra], prov, namespaces, relations)
        return validate(loaded, meta=meta, spine=True)

    duals = TableInput(
        cur.schemas["dual_identities"],
        _frame(cur.schemas["dual_identities"], cur["dual_identities"]),
    )
    report = run([duals])
    first = [f for f in report.errors if f.rule != "derived_consistent"]
    if first:
        raise PrepareError("the generated tables fail the spine validators:\n" + _findings(first))
    coverage = report.level_coverage.copy()
    coverage["_prov"] = pd.Series([4] * len(coverage), dtype="Int64")
    frames["level_coverage"] = coverage.astype(schemas["level_coverage"].pandas_dtypes())  # pyright: ignore[reportArgumentType]
    final = run([duals])
    if final.errors:
        raise PrepareError(
            "the generated tables fail the spine validators:\n" + _findings(final.errors)
        )
    frames["_prov"] = _prov_frame(prov)
    return frames


def _prov_frame(prov: Sequence[ProvRecord]) -> pd.DataFrame:
    return _frame(
        PROV_SCHEMA,
        [
            {"prov": p.prov, "source_id": p.source_id, "ref": p.ref, "method": p.method}
            for p in prov
        ],
    )


def write(
    root: Path, frames: Mapping[str, pd.DataFrame], directory: Path | None = None
) -> list[Path]:
    """Write the generated tables with the codec; return the written paths."""
    target = directory if directory is not None else root / "data"
    written: list[Path] = []
    for name in sorted(frames):
        schema = (
            PROV_SCHEMA if name == "_prov" else load_schema(root / "schema" / f"{name}.schema.toml")
        )
        written += codec.write_table(frames[name], schema, target)
    return written


# -------------------------------------------------------------------------- seeding


def seed(root: Path, up: Upstream) -> dict[str, int]:
    """Append proposed rows to ``admin_levels.csv`` and ``iso_subdivision_types.csv``.

    A pair gets the smallest ISO depth of its regions when that is 1 or 2, else NA. An ISO
    type gets its snake_case slug (``Country`` becomes ``constituent_country``). Existing
    rows are never changed; review every proposed row.
    """
    cur = load_curated(root)
    subs = {s.code: s for s in up.subdivisions}
    duals = {r["iso3166_2"] for r in cur["dual_identities"] if r["kind"] == "dual"}
    kept = [s for s in up.subdivisions if s.code not in duals]
    added = {"admin_levels": 0, "iso_subdivision_types": 0}
    vocabulary = {r["iso_type"]: r for r in cur["iso_subdivision_types"]}
    for iso_type in sorted({s.type for s in kept} - set(vocabulary)):
        slug = _SUBTYPE_ISO_COUNTRY if iso_type == "Country" else _subtype_slug(iso_type)
        cur["iso_subdivision_types"].append({"iso_type": iso_type, "subtype": slug, "_prov": 2})
        added["iso_subdivision_types"] += 1
    depth_of: dict[tuple[str, str], int] = {}
    for s in kept:
        key = (s.country_code, s.type)
        depth_of[key] = min(depth_of.get(key, 99), _depth(s.code, subs))
    have = {(r["country"], r["subdivision_type"]) for r in cur["admin_levels"]}
    for key in sorted(set(depth_of) - have):
        depth = depth_of[key]
        cur["admin_levels"].append(
            {
                "country": key[0],
                "subdivision_type": key[1],
                "admin_level": depth if depth <= 2 else None,
                "_prov": 2,
            }
        )
        added["admin_levels"] += 1
    for name, directory in (
        ("iso_subdivision_types", root / "build" / "curated"),
        ("admin_levels", root / "data"),
    ):
        schema = cur.schemas[name]
        codec.write_table(_frame(schema, cur[name]), schema, directory)
    return added


# ---------------------------------------------------------------------------- main


def _sources(root: Path) -> dict[str, SourceEntry]:
    entries = load_sources(root / "build" / "sources.toml")
    return {e.name: e for e in entries}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare the committed spine tables.")
    parser.add_argument("command", nargs="?", choices=["generate", "seed"], default="generate")
    parser.add_argument("--root", type=Path, default=ROOT, help="the mundi-spine package directory")
    parser.add_argument("--check", action="store_true", help="fail if data/ would change")
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    try:
        sources = _sources(root)
        up = load_upstream(sources)
        if args.command == "seed":
            print(seed(root, up))
            return 0
        frames = prepare(root, up, sources, locate_previous(root, up, sources))
        if args.check:
            return _check(root, frames)
        write(root, frames)
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    print(f"edge_hash {edge_hash(frames['relation'])}")
    for name in sorted(frames):
        print(f"{name}: {len(frames[name])} rows")
    return 0


def _check(root: Path, frames: Mapping[str, pd.DataFrame]) -> int:
    with tempfile.TemporaryDirectory(prefix="mundi-spine-check-") as scratch:
        fresh = Path(scratch)
        paths = write(root, frames, fresh)
        stale = [
            p.name
            for p in paths
            if not (root / "data" / p.name).is_file()
            or (root / "data" / p.name).read_bytes() != p.read_bytes()
        ]
        shutil.rmtree(fresh, ignore_errors=True)
    if stale:
        print(f"prepare --check: data/ is out of date: {stale}", file=sys.stderr)
        return 1
    print("prepare --check: data/ is up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
