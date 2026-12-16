"""The committed naturalearth data, read through the core (ADR 0013 M4).

Nothing here recomputes a union or a repair: another GEOS may give other bytes.
"""

import sqlite3
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest
import shapely
from shapely.geometry.base import BaseGeometry

import mundi

NO_SHAPE = {"BV", "GI", "UM"}
STATES = {"AU": 8, "BR": 27, "CA": 13, "CN": 31, "ID": 33, "IN": 36, "RU": 83, "US": 51, "ZA": 9}
"""Current subdivisions with a shape. UA has the 2 that Natural Earth draws in Russia."""
NEW_IN_INDONESIA = {"ID-KU", "ID-PD", "ID-PE", "ID-PS", "ID-PT"}
BUDGET = 10_000_000

Shapes = dict[str, BaseGeometry]


def read(ids: list[str]) -> pd.Series:
    frame = mundi.select(["naturalearth.shape"], ids)
    return frame["naturalearth.shape"]  # pyright: ignore[reportReturnType]


@pytest.fixture(scope="module")
def shapes(world: None) -> Shapes:
    """Every region of the spine that has a shape, countries included."""
    ids = [rid for c in mundi.countries().ids for rid in (c, *mundi.regions(country=c).ids)]
    column = read(list(dict.fromkeys(ids))).dropna()
    return {str(rid): shapely.from_wkb(value) for rid, value in column.items()}


def layers(shapes: Shapes) -> tuple[Shapes, Shapes]:
    """The countries and the subdivisions."""
    return (
        {rid: s for rid, s in shapes.items() if "-" not in rid},
        {rid: s for rid, s in shapes.items() if "-" in rid},
    )


def test_every_country_has_a_shape_except_three(shapes: Shapes) -> None:
    countries, _ = layers(shapes)
    assert set(mundi.countries().ids) - countries.keys() == NO_SHAPE
    assert len(countries) == 247 and "XK" in countries


def test_the_subdivisions_of_nine_countries(shapes: Shapes) -> None:
    _, states = layers(shapes)
    assert Counter(rid.split("-")[0] for rid in states) == {**STATES, "UA": 2}
    assert {rid for rid in states if rid.startswith("UA")} == {"UA-40", "UA-43"}


def test_no_subdivision_is_missing_in_silence(shapes: Shapes) -> None:
    """The level is complete in the 9 countries, except the new provinces of Indonesia."""
    for country in STATES:
        level = 2 if country == "ID" else 1
        expected = set(mundi.regions(country=country, admin_level=level).ids)
        missing = NEW_IN_INDONESIA if country == "ID" else set[str]()
        assert expected - shapes.keys() == missing


def test_every_row_of_the_table_is_a_region_of_the_spine(
    shapes: Shapes, built: dict[str, Path]
) -> None:
    with sqlite3.connect(built["naturalearth"]) as db:
        assert {rid for (rid,) in db.execute("SELECT id FROM shapes")} == shapes.keys()


def test_a_region_without_a_shape_is_missing(world: None) -> None:
    assert read(["GI", "FR-75C", "BR"]).isna().tolist() == [True, True, False]


def test_format(world: None, shapes: Shapes) -> None:
    """Little-endian 2D WKB of valid polygons, within the bounds of longitude and latitude."""
    raw = read(list(shapes))
    assert all(isinstance(value, bytes) and value[0] == 1 for value in raw)
    wrong = [
        rid
        for rid, s in shapes.items()
        if s.geom_type not in ("Polygon", "MultiPolygon") or s.is_empty or s.has_z or not s.is_valid
    ]
    assert wrong == []
    west, south, east, north = shapely.total_bounds(list(shapes.values()))
    assert -180 <= west and east <= 180 and -90 <= south and north <= 90


def test_no_area_is_covered_twice_in_a_layer(shapes: Shapes) -> None:
    for layer in layers(shapes):
        ids, geometries = list(layer), list(layer.values())
        tree = shapely.STRtree(geometries)
        left, right = tree.query(geometries, predicate="intersects")
        double = [
            (ids[i], ids[j])
            for i, j in zip(left, right, strict=True)
            if i < j and geometries[i].intersection(geometries[j]).area > 1e-9
        ]
        assert double == []


def test_the_states_add_up_to_the_country(shapes: Shapes) -> None:
    """Up to 0.2% of the area: the layers are generalized apart."""
    countries, states = layers(shapes)
    for country in STATES:
        members = [s for rid, s in states.items() if rid.startswith(f"{country}-")]
        if country == "RU":
            members += [states["UA-40"], states["UA-43"]]
        union, whole = shapely.union_all(members), countries[country]
        assert union.symmetric_difference(whole).area < 0.002 * whole.area, country


@pytest.mark.parametrize(
    ("longitude", "latitude", "expected"),
    [
        (-47.9, -15.8, {"BR", "BR-DF"}),
        (-49.3, -16.7, {"BR", "BR-GO"}),  # the repaired shape
        (-52.3, 4.9, {"GF"}),  # not FR
        (2.35, 48.85, {"FR"}),
        (-0.1, 51.5, {"GB"}),
        (-3.2, 55.9, {"GB"}),
        (-8.3, 71.0, {"SJ"}),  # Jan Mayen
        (15.6, 78.2, {"SJ"}),
        (5.3, 60.6, {"NO"}),
        (37.62, 55.75, {"RU", "RU-MOW"}),
        (38.67, 55.15, {"RU", "RU-MOS"}),
        (28.05, -26.2, {"ZA", "ZA-GP"}),
        (30.5, -29.5, {"ZA", "ZA-KZN"}),
        (78.5, 17.4, {"IN", "IN-TS"}),
        (85.0, 20.5, {"IN", "IN-OD"}),
        (79.0, 30.2, {"IN", "IN-UK"}),
        (81.6, 21.2, {"IN", "IN-CG"}),
        (149.1, -35.3, {"AU", "AU-ACT"}),
        (150.7, -35.15, {"AU"}),  # Jervis Bay
        (178.0, -17.8, {"FJ"}),
        (179.5, 67.5, {"RU", "RU-CHU"}),
        (-179.0, 67.5, {"RU", "RU-CHU"}),  # across the antimeridian
        (173.1, 52.9, {"US"}),  # Attu, which the layer of the states leaves out
        # The provinces of Indonesia before the splits of 2012 and 2022.
        (116.5, 3.0, {"ID", "ID-KI"}),
        (140.0, -7.5, {"ID", "ID-PA"}),
        (131.7, -1.2, {"ID", "ID-PB"}),
        # Disputed areas, as Natural Earth draws them.
        (34.1, 45.0, {"RU", "UA-43"}),
        (33.6, 44.6, {"RU", "UA-40"}),
        (21.16, 42.66, {"XK"}),
        (121.4, 24.9, {"TW"}),
        (35.24, 31.79, {"PS"}),
        (35.8, 33.0, {"IL"}),
        (-12.5, 26.5, {"MA"}),
        (44.06, 9.56, set[str]()),  # Somaliland
        (33.3, 35.25, set[str]()),  # Northern Cyprus
        (77.1, 35.4, set[str]()),  # Siachen Glacier
        (79.3, 32.9, {"CN", "IN-LA"}),
    ],
)
def test_points(shapes: Shapes, longitude: float, latitude: float, expected: set[str]) -> None:
    point = shapely.Point(longitude, latitude)
    assert {rid for rid, s in shapes.items() if s.covers(point)} == expected


def test_shapes_stay_split_at_the_antimeridian(shapes: Shapes) -> None:
    for rid in ("RU", "FJ", "US", "NZ", "RU-CHU"):
        parts = shapely.get_parts(shapes[rid])
        widths = [east - west for west, _, east, _ in shapely.bounds(parts)]
        assert min(shapely.bounds(parts)[:, 0]) < -170 and max(shapely.bounds(parts)[:, 2]) > 170
        assert max(widths) < 180, rid


def test_merged_shapes_have_no_seams(shapes: Shapes) -> None:
    """Brussels, Vojvodina and the Republika Srpska leave neither a hole nor a second part."""
    for rid in ("BE", "RS", "BA"):
        shape = shapes[rid]
        assert shape.geom_type == "Polygon" and shapely.get_num_interior_rings(shape) == 0


def test_provenance(world: None) -> None:
    rows = mundi.provenance("naturalearth.shape", ["BR", "GB", "BR-SP", "BR-GO", "GI"])
    assert rows["method"].tolist()[:4] == [
        "observed",
        "derived:union",
        "observed",
        "derived:make_valid",
    ]
    assert rows["source_id"].isna().tolist() == [False] * 4 + [True]
    assert set(rows["license_status"].dropna()) == {"open"}
    assert set(rows["license"].dropna()) == {"Public domain"}


def test_dropped_features(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["naturalearth"]) as db:
        rows = db.execute("SELECT raw, reason FROM _mundi_dropped").fetchall()
    assert {raw.split(";")[0] for raw, _ in rows} == {
        "GU_A3=SOL",
        "GU_A3=CYN",
        "GU_A3=KAS",
        "adm1_code=AUS-1932",
    }
    assert {reason for _, reason in rows} == {"no_iso_code"}


def test_budget() -> None:
    folder = Path(__file__).parent.parent / "naturalearth" / "data"
    assert (folder / "shapes.csv").stat().st_size < BUDGET


def test_verify(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "naturalearth"]
    assert row.disabled_reason is None
