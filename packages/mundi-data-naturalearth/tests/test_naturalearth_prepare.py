"""``naturalearth/prepare.py`` on small hand-written layers; no network."""

import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest
import shapely
from shapely.geometry import MultiPolygon, Point, Polygon, box
from shapely.geometry.base import BaseGeometry

UNITS, STATES = "admin_0_map_units", "admin_1_states_provinces"
HEADER = "layer,code,ne_id,name,iso,id,reason,note,_prov\n"
NA = r"\N"
COUNTRIES = {"BR", "GB", "NO", "SJ"}
SUBDIVISIONS = {"BR-GO", "BR-DF", "IN-TS"}
FORMER = {"IN-TG": "IN-TS"}
BOWTIE = Polygon([(0, 0), (4, 0), (4, 4), (2, 0), (0, 4)])
"""Invalid: the vertex (2, 0) touches the base."""


class Spine:
    def resolve(self, code: str, /) -> str | None:
        rid = FORMER.get(code, code)
        return rid if rid in COUNTRIES | SUBDIVISIONS else None

    def is_country(self, rid: str, /) -> bool | None:
        return rid in COUNTRIES if rid in COUNTRIES | SUBDIVISIONS else None


class World:
    """A curated table and the features of a source, with one ``ne_id`` per feature."""

    def __init__(self, prepare: ModuleType, folder: Path) -> None:
        self.prepare = prepare
        self.root = folder / "naturalearth"
        shutil.copytree(prepare.ROOT / "schema", self.root / "schema")
        shutil.copytree(prepare.ROOT / "curated", self.root / "curated")
        self.features: list[Any] = []
        self.rows: list[tuple[str, ...]] = []

    def feature(
        self, layer: str, code: str, iso: str, geometry: BaseGeometry | None = None
    ) -> None:
        n = len(self.features) + 1
        if geometry is None:
            geometry = box(n, 0, n + 1, 1)
        self.features.append(self.prepare.Feature(layer, n, code, n, f"Name {code}", iso, geometry))

    def row(
        self, code: str, rid: str = NA, *, reason: str = NA, note: str = NA, **changes: str
    ) -> None:
        """The row of a feature already added, or of nothing when no feature has the code."""
        values = {"layer": UNITS, "code": code, "ne_id": "99", "name": "X", "iso": "BR"}
        for f in self.features:
            if f.code == code:
                values = {
                    "layer": f.layer,
                    "code": code,
                    "ne_id": str(f.ne_id),
                    "name": f.name,
                    "iso": f.iso,
                }
        values |= changes
        self.rows.append((*values.values(), rid, reason, note, "1"))

    def add(
        self, layer: str, code: str, iso: str, rid: str, geometry: BaseGeometry | None = None
    ) -> None:
        self.feature(layer, code, iso, geometry)
        self.row(code, rid)

    def run(self) -> dict[str, pd.DataFrame]:
        lines = "".join(f"{','.join(row)}\n" for row in sorted(self.rows))
        (self.root / "curated" / "ne_ids.csv").write_text(HEADER + lines, "utf-8")
        return self.prepare.prepare(self.root, self.features, Spine())

    def fails(self, message: str) -> None:
        with pytest.raises(self.prepare.PrepareError, match=message):
            self.run()


@pytest.fixture
def make(naturalearth_prepare: ModuleType, tmp_path: Path) -> World:
    return World(naturalearth_prepare, tmp_path)


def shape_of(frames: dict[str, pd.DataFrame], rid: str) -> BaseGeometry:
    table = frames["shapes"].set_index("id")
    return shapely.from_wkb(table.loc[rid, "shape"])


#
# THE TABLES
#


def test_one_shape_per_region(make: World) -> None:
    make.add(UNITS, "BRA", "BR", "BR", box(0, 0, 2, 1))
    make.add(STATES, "BRA-1", "BR-DF", "BR-DF", box(0, 0, 1, 1))
    frames = make.run()
    assert frames["shapes"]["id"].tolist() == ["BR", "BR-DF"]
    assert frames["shapes"]["_prov"].tolist() == [1, 2]
    assert shape_of(frames, "BR").equals(box(0, 0, 2, 1))
    assert frames["_dropped"].empty


def test_a_former_code_resolves_without_a_note(make: World) -> None:
    make.add(STATES, "IND-1", "IN-TG", "IN-TS")
    assert make.run()["shapes"]["id"].tolist() == ["IN-TS"]


def test_map_units_of_a_country_are_merged(make: World) -> None:
    make.add(UNITS, "ENG", "GB", "GB", box(0, 0, 1, 1))
    make.add(UNITS, "SCT", "GB", "GB", box(0, 1, 1, 2))
    make.add(UNITS, "NIR", "GB", "GB", box(5, 5, 6, 6))
    frames = make.run()
    merged = shape_of(frames, "GB")
    assert merged.equals(MultiPolygon([box(0, 0, 1, 2), box(5, 5, 6, 6)]))
    assert frames["_prov"].set_index("prov").loc[3, "method"] == "derived:union"
    assert frames["shapes"]["_prov"].tolist() == [3]


def test_the_vertex_order_of_the_source_does_not_matter(naturalearth_prepare: ModuleType) -> None:
    forward, backward = [(0, 0), (1, 0), (1, 1)], [(1, 1), (1, 0), (0, 0)]
    encode = naturalearth_prepare._encode
    assert encode(Polygon(forward)) == encode(Polygon(backward))


def test_an_excluded_feature_goes_to_dropped(make: World) -> None:
    make.add(UNITS, "BRA", "BR", "BR")
    make.feature(UNITS, "SOL", "-99")
    make.row("SOL", reason="no_iso_code", note="drawn apart")
    frames = make.run()
    assert frames["shapes"]["id"].tolist() == ["BR"]
    ((source, position, reason, raw),) = frames["_dropped"].itertuples(index=False)
    assert (source, position, reason) == ("ne-50m-admin-0-map-units", 2, "no_iso_code")
    assert raw == "GU_A3=SOL; NE_ID=2; NAME=Name SOL; ISO_A2_EH=-99"


#
# THE CURATED IDS
#


def test_a_feature_without_a_row_fails(make: World) -> None:
    make.feature(UNITS, "BRA", "BR")
    make.fails(r"admin_0_map_units BRA \(Name BRA\) has no row")


def test_a_row_without_a_feature_fails(make: World) -> None:
    make.row("BRA", "BR")
    make.fails("admin_0_map_units BRA is not a feature of the source")


def test_two_features_with_one_code_fail(make: World) -> None:
    make.add(UNITS, "BRA", "BR", "BR")
    make.feature(UNITS, "BRA", "BR")
    make.fails("two features of one layer have the same code")


@pytest.mark.parametrize(("column", "value"), [("ne_id", "7"), ("name", "Old"), ("iso", "NO")])
def test_a_row_that_differs_from_the_source_fails(make: World, column: str, value: str) -> None:
    make.feature(UNITS, "BRA", "BR")
    make.row("BRA", "BR", **{column: value})
    make.fails(f"{column} is '?{value}'? and the source has")


def test_another_region_than_the_iso_code_needs_a_note(make: World) -> None:
    make.feature(UNITS, "NJM", "NO")
    make.row("NJM", "SJ")
    make.fails("NO is NO, not SJ: a note must say why")


def test_another_region_than_the_iso_code_with_a_note(make: World) -> None:
    make.feature(UNITS, "NJM", "NO")
    make.row("NJM", "SJ", note="SJ is Svalbard and Jan Mayen")
    assert make.run()["shapes"]["id"].tolist() == ["SJ"]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({}, "needs either an id or a reason"),
        ({"rid": "BR", "reason": "no_iso_code"}, "needs either an id or a reason"),
        ({"reason": "no_iso_code"}, "a note must say why"),
        ({"rid": "ZZ", "note": "x"}, "ZZ is not a region of the spine"),
        ({"rid": "BR-DF", "note": "x"}, "BR-DF is not a country"),
    ],
)
def test_bad_rows_fail(make: World, row: dict[str, str], message: str) -> None:
    make.feature(UNITS, "BRA", "BR")
    make.row("BRA", **row)
    make.fails(message)


def test_an_excluded_feature_without_a_code_needs_a_note(make: World) -> None:
    make.feature(UNITS, "SOL", "-99")
    make.row("SOL", reason="no_iso_code")
    make.fails("an excluded feature needs a note")


def test_two_states_with_one_id_fail(make: World) -> None:
    make.add(STATES, "IND-1", "IN-TG", "IN-TS")
    make.add(STATES, "IND-2", "IN-TS", "IN-TS")
    make.fails("IN-TS is also the id of IND-1")


#
# SHAPES
#


def test_an_invalid_shape_fails(make: World) -> None:
    make.add(STATES, "BRA-2", "BR-DF", "BR-DF", BOWTIE)
    make.fails("BR-DF .BRA-2.: is invalid")


def test_the_listed_shape_is_repaired(make: World) -> None:
    make.add(STATES, "BRA-1294", "BR-GO", "BR-GO", BOWTIE)
    frames = make.run()
    repaired = shape_of(frames, "BR-GO")
    assert repaired.is_valid and repaired.area == pytest.approx(BOWTIE.area)
    assert frames["shapes"]["_prov"].tolist() == [4]


def test_a_listed_shape_that_is_valid_fails(make: World) -> None:
    make.add(STATES, "BRA-1294", "BR-GO", "BR-GO")
    make.fails("is listed in REPAIRED and is valid")


def test_a_repair_that_changes_the_area_fails(naturalearth_prepare: ModuleType) -> None:
    crossed = Polygon([(0, 0), (2, 2), (2, 0), (0, 1)])
    with pytest.raises(naturalearth_prepare.PrepareError, match="the repair changes the area"):
        naturalearth_prepare.repair(crossed)


@pytest.mark.parametrize(
    ("parts", "message"),
    [
        ([box(0, 0, 2, 1), box(1, 0, 3, 1)], "the merge changes the area"),
        (
            [
                Polygon([(0, 0), (4, 0), (4, 4), (3, 4), (2, 1), (1, 4), (0, 4)]),
                box(0, 4, 4, 5),
            ],
            "the merge leaves a hole",
        ),
    ],
    ids=["overlap", "gap"],
)
def test_units_that_do_not_fit_fail(
    naturalearth_prepare: ModuleType, parts: Sequence[BaseGeometry], message: str
) -> None:
    with pytest.raises(naturalearth_prepare.PrepareError, match=message):
        naturalearth_prepare.merge(parts)


def test_a_hole_of_one_unit_survives_the_merge(naturalearth_prepare: ModuleType) -> None:
    ring = box(0, 0, 3, 3).difference(box(1, 1, 2, 2))
    merged = naturalearth_prepare.merge([ring, box(3, 0, 4, 3)])
    assert merged.area == 11 and shapely.get_num_interior_rings(merged) == 1


@pytest.mark.parametrize(
    ("geometry", "message"),
    [
        (Point(0, 0), "is not a polygon: Point"),
        (Polygon(), "is not a polygon"),
        (Polygon([(0, 0, 1), (1, 0, 1), (1, 1, 1)]), "is not 2D"),
        (box(179, 0, 181, 1), "is out of bounds"),
    ],
)
def test_shapes_out_of_the_format_fail(make: World, geometry: BaseGeometry, message: str) -> None:
    make.add(UNITS, "BRA", "BR", "BR", geometry)
    make.fails(message)


def test_read_layer(naturalearth_prepare: ModuleType, tmp_path: Path) -> None:
    properties = {"adm1_code": "BRA-1", "ne_id": 5, "name": "Goiás", "iso_3166_2": "BR-GO"}
    geometry = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
    source = {"features": [{"properties": properties, "geometry": geometry}]}
    path = tmp_path / "layer.geojson"
    path.write_text(json.dumps(source, ensure_ascii=False), "utf-8")
    (feature,) = naturalearth_prepare.read_layer(path, STATES)
    assert (feature.position, feature.code, feature.ne_id) == (1, "BRA-1", 5)
    assert (feature.name, feature.iso, feature.geometry.area) == ("Goiás", "BR-GO", 0.5)
