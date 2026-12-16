"""Prepare the committed ``naturalearth`` tables from Natural Earth 1:50m.

This is the maintainer step (ADR 0004, 0008, 0012); neither the hatch hook nor ``r2 check``
runs it. The raw inputs are the entries of ``naturalearth/sources.toml``, fetched into the
sources cache (``MUNDI_CACHE_DIR``) and never copied into git.

Two layers are read: the map units, for the countries, and the states and provinces, which the
source has for 9 countries only. ``curated/ne_ids.csv`` is edited by hand and gives the region of
each feature, or the reason it has none. Map units of one country (England, Scotland, Wales and
Northern Ireland) are merged into one shape.

Outputs, in ``naturalearth/data/``: ``shapes``, ``_prov`` and ``_dropped``. In ``_dropped`` the row
is the position of the feature in its layer, from 1, because each source file is one line.

Rules, each of which fails the step when broken:

* every feature has a row in ``ne_ids.csv`` and every row has a feature, with the same
  ``ne_id``, name and ISO code;
* the id is the region of the ISO code (the spine resolves the former codes), or the row has a
  note that says why it is another one;
* a map unit belongs to a country and a state to a subdivision, and two states never share an id;
* a shape is a 2D Polygon or MultiPolygon within the bounds of longitude and latitude, and valid.
  Only the features of ``REPAIRED`` are repaired, and the area does not change;
* a merged shape has the area of its parts and no hole that the parts do not have.

The rest is as in the source: the borders are not edited, and shapes that cross the antimeridian
stay split there. The geometry is normalized, so the same inputs give the same bytes. A different
GEOS may order the vertices of the merged and repaired shapes in another way: the committed files
were written by shapely 2.2.0 with GEOS 3.14.1.

Run it from the repository root::

    uv run python packages/mundi-data-naturalearth/naturalearth/prepare.py
    uv run python packages/mundi-data-naturalearth/naturalearth/prepare.py --check

``--check`` regenerates in memory and fails when ``naturalearth/data/`` differs.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import pandas as pd
import shapely
from mundi_build import codec
from mundi_build.schema import DROPPED_SCHEMA, PROV_SCHEMA, TableSchema, load_schema
from mundi_build.sources import SourceError, fetch, load_sources
from shapely.geometry import Polygon, shape
from shapely.geometry.base import BaseGeometry

__all__ = [
    "Feature",
    "Lookup",
    "MundiLookup",
    "PrepareError",
    "main",
    "merge",
    "prepare",
    "read_layer",
    "repair",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "naturalearth"
BOOKKEEPING = {"_prov": PROV_SCHEMA, "_dropped": DROPPED_SCHEMA}

UNITS, STATES = "admin_0_map_units", "admin_1_states_provinces"
SOURCES = {UNITS: "ne-50m-admin-0-map-units", STATES: "ne-50m-admin-1-states-provinces"}
"""The entry of ``sources.toml`` of each layer."""
PROPERTIES = {
    UNITS: ("GU_A3", "NE_ID", "NAME", "ISO_A2_EH"),
    STATES: ("adm1_code", "ne_id", "name", "iso_3166_2"),
}
"""The properties that give the code, ``ne_id``, name and ISO code of a feature."""

REFERENCE_DATE = "2022-05-13"
"""The date of the commit in ``sources.toml``."""
OBSERVED, MERGED, FIXED = "observed", "derived:union", "derived:make_valid"
PROV = {(UNITS, OBSERVED): 1, (STATES, OBSERVED): 2, (UNITS, MERGED): 3, (STATES, FIXED): 4}

REPAIRED = frozenset({(STATES, "BRA-1294")})
"""The invalid features: the ring of Goiás touches itself, at the Distrito Federal."""
AREA_TOLERANCE = 1e-9
"""Largest relative change of area in a repair or a merge: rounding only."""
ISO_CODE = re.compile(r"[A-Z]{2}(-[A-Z0-9]{1,3})?")


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""


class Lookup(Protocol):
    """What prepare needs from the spine."""

    def resolve(self, code: str, /) -> str | None:
        """The region of an ISO code, current or former; ``None`` when there is none."""
        ...

    def is_country(self, rid: str, /) -> bool | None:
        """Whether the region is a country; ``None`` when there is no region ``rid``."""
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
            return mundi.region(rid).type == "country"
        except UnknownRegion:
            return None


@dataclass(frozen=True)
class Feature:
    """A feature of a layer. ``position`` counts from 1."""

    layer: str
    position: int
    code: str
    ne_id: int
    name: str
    iso: str
    geometry: BaseGeometry

    @property
    def key(self) -> tuple[str, str]:
        return self.layer, self.code


@dataclass(frozen=True)
class _Row:
    """A row of ``ne_ids.csv``."""

    layer: str
    code: str
    ne_id: int
    name: str
    iso: str
    id: str | None
    reason: str | None
    note: str | None


#
# READING
#


def read_layer(path: Path, layer: str) -> list[Feature]:
    """The features of a GeoJSON file, in the order of the file."""
    features = json.loads(path.read_text("utf-8"))["features"]
    code, ne_id, name, iso = PROPERTIES[layer]
    return [
        Feature(
            layer=layer,
            position=position,
            code=feature["properties"][code],
            ne_id=feature["properties"][ne_id],
            name=feature["properties"][name],
            iso=feature["properties"][iso],
            geometry=shape(feature["geometry"]),
        )
        for position, feature in enumerate(features, start=1)
    ]


def _read_ids(root: Path) -> dict[tuple[str, str], _Row]:
    folder = root / "curated"
    table = codec.read_table(load_schema(folder / "ne_ids.schema.toml"), folder)
    names = list(_Row.__dataclass_fields__)
    cells: Any = table[names].astype(object)
    rows = [_Row(*row) for row in cells.where(cells.notna(), None).itertuples(index=False)]
    return {(row.layer, row.code): row for row in rows}


#
# CHECKING THE IDS
#


def _check_rows(
    features: Sequence[Feature], rows: Mapping[tuple[str, str], _Row], lookup: Lookup
) -> list[str]:
    """What is wrong between the features and ``ne_ids.csv``."""
    problems: list[str] = []
    by_key = {feature.key: feature for feature in features}
    if len(by_key) != len(features):
        problems.append("two features of one layer have the same code")
    for key in sorted(by_key.keys() - rows.keys()):
        feature = by_key[key]
        problems.append(f"{feature.layer} {feature.code} ({feature.name}) has no row in ne_ids.csv")
    for key in sorted(rows.keys() - by_key.keys()):
        problems.append(f"ne_ids.csv: {key[0]} {key[1]} is not a feature of the source")
    owner: dict[str, _Row] = {}
    for key in sorted(rows.keys() & by_key.keys()):
        row, feature = rows[key], by_key[key]
        where = f"ne_ids.csv: {row.layer} {row.code} ({row.name})"
        for column in ("ne_id", "name", "iso"):
            mine, theirs = getattr(row, column), getattr(feature, column)
            if mine != theirs:
                problems.append(f"{where}: {column} is {mine!r} and the source has {theirs!r}")
        problems += (f"{where}: {problem}" for problem in _check_region(row, lookup))
        if row.id is None:
            continue
        other = owner.setdefault(row.id, row)
        if other is not row and not other.layer == row.layer == UNITS:
            problems.append(f"{where}: {row.id} is also the id of {other.code}")
    return problems


def _check_region(row: _Row, lookup: Lookup) -> Iterable[str]:
    if (row.id is None) == (row.reason is None):
        yield "needs either an id or a reason"
        return
    expected = lookup.resolve(row.iso) if ISO_CODE.fullmatch(row.iso) else None
    if row.id != expected and row.note is None:
        yield f"{row.iso} is {expected}, not {row.id}: a note must say why"
    if row.id is None:
        if row.note is None:
            yield "an excluded feature needs a note"
        return
    country = lookup.is_country(row.id)
    if country is None:
        yield f"{row.id} is not a region of the spine"
    elif country != (row.layer == UNITS):
        yield f"{row.id} is {'a' if country else 'not a'} country"


#
# SHAPES
#


def repair(geometry: BaseGeometry) -> BaseGeometry:
    """An invalid geometry made valid.

    Raises:
        PrepareError: the geometry is already valid, or the repair changes its area.
    """
    if geometry.is_valid:
        raise PrepareError("is listed in REPAIRED and is valid")
    repaired = shapely.make_valid(geometry)
    _check_area(repaired, geometry.area, "the repair")
    return repaired


def merge(parts: Sequence[BaseGeometry], /) -> BaseGeometry:
    """The union of the map units of a country.

    Raises:
        PrepareError: the parts overlap, or leave a hole between them.
    """
    merged = shapely.union_all(parts)
    _check_area(merged, math.fsum(part.area for part in parts), "the merge")
    holes = [hole for part in parts for hole in _holes(part)]
    if any(not any(new.equals(hole) for hole in holes) for new in _holes(merged)):
        raise PrepareError("the merge leaves a hole between the units")
    return merged


def _check_area(result: BaseGeometry, expected: float, what: str) -> None:
    if not math.isclose(result.area, expected, rel_tol=AREA_TOLERANCE):
        raise PrepareError(f"{what} changes the area from {expected} to {result.area}")


def _holes(geometry: BaseGeometry) -> list[BaseGeometry]:
    rings = [ring for part in shapely.get_parts(geometry) for ring in part.interiors]
    return [Polygon(ring) for ring in rings]


def _encode(geometry: BaseGeometry) -> bytes:
    """The committed form of a shape (ADR 0010). Raises ``PrepareError``."""
    if geometry.geom_type not in ("Polygon", "MultiPolygon") or geometry.is_empty:
        raise PrepareError(f"is not a polygon: {geometry.geom_type}")
    if geometry.has_z:
        raise PrepareError("is not 2D")
    if not geometry.is_valid:
        raise PrepareError(f"is invalid: {shapely.is_valid_reason(geometry)}")
    west, south, east, north = geometry.bounds
    if west < -180 or east > 180 or south < -90 or north > 90:
        raise PrepareError(f"is out of bounds: {geometry.bounds}")
    return shapely.to_wkb(shapely.normalize(geometry), byte_order=1)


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


def _shape_row(rid: str, features: Sequence[Feature]) -> dict[str, Any]:
    layer, method = features[0].layer, OBSERVED
    geometries = [feature.geometry for feature in features]
    for position, feature in enumerate(features):
        if feature.key in REPAIRED:
            geometries[position] = repair(feature.geometry)
            method = FIXED
    if len(features) > 1:
        geometries = [merge(geometries)]
        method = MERGED
    return {"id": rid, "shape": _encode(geometries[0]), "_prov": PROV[layer, method]}


def _dropped_row(feature: Feature, reason: str) -> dict[str, Any]:
    names = PROPERTIES[feature.layer]
    values = (feature.code, feature.ne_id, feature.name, feature.iso)
    return {
        "source_id": SOURCES[feature.layer],
        "row": feature.position,
        "reason": reason,
        "raw": "; ".join(f"{name}={value}" for name, value in zip(names, values, strict=True)),
    }


def prepare(root: Path, features: Sequence[Feature], lookup: Lookup) -> dict[str, pd.DataFrame]:
    """The generated tables by committed name, ``_prov`` and ``_dropped`` included.

    Raises:
        PrepareError: one of the rules of the module is broken.
    """
    rows = _read_ids(root)
    problems = _check_rows(features, rows, lookup)
    _raise(problems)

    members: dict[str, list[Feature]] = defaultdict(list)
    dropped: list[dict[str, Any]] = []
    for feature in features:
        row = rows[feature.key]
        if row.id is not None:
            members[row.id].append(feature)
        else:
            dropped.append(_dropped_row(feature, str(row.reason)))
    shapes: list[dict[str, Any]] = []
    for rid in sorted(members):
        try:
            shapes.append(_shape_row(rid, members[rid]))
        except PrepareError as exc:
            problems.append(f"{rid} ({', '.join(f.code for f in members[rid])}): {exc}")
    _raise(problems)

    return {
        "shapes": _frame(load_schema(root / "schema" / "shapes.schema.toml"), shapes),
        "_dropped": _frame(DROPPED_SCHEMA, dropped),
        "_prov": _frame(
            PROV_SCHEMA,
            (
                {"prov": n, "source_id": SOURCES[layer], "ref": REFERENCE_DATE, "method": method}
                for (layer, method), n in PROV.items()
            ),
        ),
    }


def _raise(problems: Sequence[str]) -> None:
    if problems:
        shown = "\n".join(f"- {p}" for p in problems[:30])
        raise PrepareError(f"{len(problems)} problem(s):\n{shown}")


#
# DRIVER
#


def write(root: Path, frames: Mapping[str, pd.DataFrame], target: Path) -> list[Path]:
    """Write the generated tables with the codec; return the written paths."""
    written: list[Path] = []
    for name in sorted(frames):
        path = root / "schema" / f"{name}.schema.toml"
        schema = BOOKKEEPING.get(name) or load_schema(path)
        written += codec.write_table(frames[name], schema, target)
    return written


def _check(root: Path, frames: Mapping[str, pd.DataFrame]) -> int:
    with tempfile.TemporaryDirectory(prefix="mundi-naturalearth-check-") as scratch:
        stale = [
            fresh.name
            for fresh in write(root, frames, Path(scratch))
            if not (root / "data" / fresh.name).is_file()
            or (root / "data" / fresh.name).read_bytes() != fresh.read_bytes()
        ]
    if stale:
        print(f"prepare --check: out of date: {sorted(stale)}", file=sys.stderr)
        return 1
    print("prepare --check: naturalearth/data/ is up to date")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed naturalearth tables.")
    parser.add_argument(
        "--check", action="store_true", help="fail if naturalearth/data/ would change"
    )
    args = parser.parse_args(argv)
    try:
        entries = {entry.name: entry for entry in load_sources(ROOT / "sources.toml")}
        features = [
            feature
            for layer, source in SOURCES.items()
            for feature in read_layer(fetch(entries[source], PROVIDER), layer)
        ]
        frames = prepare(ROOT, features, MundiLookup())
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
