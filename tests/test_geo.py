"""Tests for ``RegionSet.to_geodataframe`` and ``df.mundi.geometry`` (ADR 0010, last comment)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import geopandas
import pandas as pd
import pytest
import shapely
from mundi_build.schema import ColumnSpec

import mundi
from mundi import _names, _providers, _select
from mundi.errors import (
    AmbiguousColumn,
    ProviderDisabled,
    ProviderNotInstalled,
    StrictNameError,
    UnknownColumn,
)
from tests.fixtures.names import make_column_provider, make_names_spine
from tests.fixtures.providers import make_provider
from tests.fixtures.reads import SPINE_VERSION, typed_table

BRAZIL = shapely.box(-74, -34, -34, 5)
ARGENTINA = shapely.MultiPolygon([shapely.box(-73, -55, -53, -22), shapely.box(-50, -54, -48, -52)])
SQUARE = shapely.box(0, 0, 1, 1)
SHAPES = {"BR": BRAZIL, "AR": ARGENTINA}
"""The shapes of the provider ``ne``; ``BE`` has a row with no shape and ``ZA`` has no row."""

Call = Callable[..., Any]
CALLS = [
    pytest.param(
        lambda column=None, **kw: mundi.regions(["BR"]).to_geodataframe(geometry=column, **kw),
        id="to_geodataframe",
    ),
    pytest.param(
        lambda column=None, **kw: pd.DataFrame(index=["BR"]).mundi.geometry(column, **kw),
        id="accessor",
    ),
]


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    monkeypatch.delenv(_names.ENV_STRICT_NAMES, raising=False)
    _providers._set_registry(None)
    _names._clear_binds()
    yield
    _names._clear_binds()
    _providers._set_registry(None)


def make_shapes(
    tmp_path: Path, provider: str, column: str, shapes: dict[str, Any], *, historic: bool = False
) -> Path:
    """A provider with one ``wkb`` column; a ``None`` shape is a row without a value."""
    ids = sorted(shapes)
    wkb = [None if shapes[i] is None else shapely.to_wkb(shapes[i], byte_order=1) for i in ids]
    columns = [ColumnSpec("id", "string", nullable=False), ColumnSpec(column, "wkb")]
    data: dict[str, list[Any]] = {"id": ids, column: wkb}
    if not historic:
        table = typed_table("shapes", columns, data)
    else:
        columns.insert(1, ColumnSpec("year", "Int64", nullable=False))
        data["year"] = [2000] * len(ids)
        table = typed_table(
            "shapes", columns, data, universe="historic", primary_key=("id", "year")
        )
    return make_provider(tmp_path, provider, data_version=SPINE_VERSION, tables=[table])


def world(tmp_path: Path) -> dict[str, Path]:
    """The spine, ``wpp.population`` and ``ne.shape``."""
    return {
        "mundi": make_names_spine(tmp_path),
        "wpp": make_column_provider(tmp_path, "wpp", "population", {"BR": 215, "AR": 46}),
        "ne": make_shapes(tmp_path, "ne", "shape", {**SHAPES, "BE": None}),
    }


@pytest.fixture
def one(tmp_path: Path) -> None:
    """One geometry column installed."""
    _providers._set_registry(world(tmp_path))


@pytest.fixture
def two(tmp_path: Path) -> None:
    """Two geometry columns installed: ``ne.shape`` and ``other.outline`` (a square)."""
    other = make_shapes(tmp_path, "other", "outline", {"BR": SQUARE})
    _providers._set_registry({**world(tmp_path), "other": other})


@pytest.fixture
def none(tmp_path: Path) -> None:
    """No geometry column installed."""
    registry = world(tmp_path)
    del registry["ne"]
    _providers._set_registry(registry)


def shape_of(result: Any) -> Any:
    """The first shape of a ``GeoDataFrame`` or of a ``GeoSeries``."""
    assert result.geometry.name == "geometry"
    return result.geometry.iloc[0]


# ---------------------------------------------------------------- to_geodataframe


@pytest.mark.usefixtures("one")
def test_to_geodataframe_adds_the_shapes_to_the_columns_of_to_dataframe() -> None:
    members = mundi.regions(["BR", "AR", "BE", "ZA"])
    gdf = members.to_geodataframe(["name", "population"])
    assert isinstance(gdf, geopandas.GeoDataFrame)
    assert gdf.columns.tolist() == ["name", "population", "geometry"]
    assert gdf.active_geometry_name == "geometry"
    assert gdf.crs == "EPSG:4326"
    plain = members.to_dataframe(["name", "population"])
    pd.testing.assert_frame_equal(pd.DataFrame(gdf.drop(columns="geometry")), plain)
    assert gdf.index.tolist() == ["AR", "BE", "BR", "ZA"]
    assert gdf.geometry.isna().tolist() == [False, True, False, True]
    assert gdf.geometry.iloc[0].equals(ARGENTINA)
    assert gdf.geometry.iloc[2].equals(BRAZIL)


@pytest.mark.usefixtures("one")
def test_to_geodataframe_without_columns_has_only_the_shapes() -> None:
    assert mundi.regions(["BR"]).to_geodataframe().columns.tolist() == ["geometry"]


@pytest.mark.usefixtures("one")
@pytest.mark.parametrize("ids", [[], ["BE", "ZA"]], ids=["empty", "no shapes"])
def test_to_geodataframe_with_no_shape_at_all(ids: list[str]) -> None:
    gdf = mundi.regions(ids).to_geodataframe(["name"])
    assert isinstance(gdf, geopandas.GeoDataFrame)
    assert gdf.columns.tolist() == ["name", "geometry"]
    assert gdf.crs == "EPSG:4326"
    assert gdf.index.tolist() == ids
    assert gdf.index.name == "id"
    assert gdf.geometry.isna().all()


@pytest.mark.usefixtures("one")
def test_the_wkb_column_can_be_asked_for_as_well() -> None:
    gdf = mundi.regions(["BR"]).to_geodataframe(["ne.shape", "shape", "ne.shape"])
    assert gdf.columns.tolist() == ["ne.shape", "shape", "ne.shape", "geometry"]
    assert gdf["shape"].iloc[0] == shapely.to_wkb(BRAZIL, byte_order=1)
    assert shape_of(gdf).equals(BRAZIL)


@pytest.mark.usefixtures("one")
def test_geometry_is_not_a_column_name() -> None:
    _names.bind(geometry="ne.shape")
    with pytest.raises(UnknownColumn, match="reserved"):
        mundi.regions(["BR"]).to_geodataframe(["geometry"])
    with pytest.raises(UnknownColumn, match="reserved"):
        mundi.regions(["BR"]).to_dataframe(["geometry"])


@pytest.mark.usefixtures("one")
def test_to_geodataframe_refuses_a_single_str() -> None:
    with pytest.raises(TypeError, match="cols must be a sequence"):
        mundi.regions(["BR"]).to_geodataframe("name")


@pytest.mark.usefixtures("two")
def test_bind_serves_the_columns_and_the_geometry_of_the_call() -> None:
    gdf = mundi.regions(["BR"]).to_geodataframe(
        ["people"], bind={"people": "wpp.population", "geometry": "other.outline"}
    )
    assert gdf["people"].tolist() == [215]
    assert shape_of(gdf).equals(SQUARE)


# ------------------------------------------------------------- df.mundi.geometry


@pytest.mark.usefixtures("one")
def test_the_accessor_aligns_to_repeated_unknown_and_shapeless_ids() -> None:
    df = pd.DataFrame(index=pd.Index(["BR", "AR", "ZZ", "BR", "BE", "ZA"], name="rid"))
    out = df.mundi.geometry()
    assert isinstance(out, geopandas.GeoSeries)
    assert out.name == "geometry"
    assert out.crs == "EPSG:4326"
    assert out.index.equals(df.index)
    assert out.index.name == "rid"
    assert out.isna().tolist() == [False, False, True, False, True, True]
    assert out.iloc[0].equals(BRAZIL)
    assert out.iloc[1].equals(ARGENTINA)
    assert out.iloc[3].equals(BRAZIL)
    assert df.columns.tolist() == []


@pytest.mark.usefixtures("one")
def test_the_result_builds_a_geodataframe_over_a_repeated_index() -> None:
    df = pd.DataFrame({"cases": [1, 2, 3]}, index=["BR", "AR", "BR"])
    gdf = geopandas.GeoDataFrame(df, geometry=df.mundi.geometry())
    assert gdf.geometry.iloc[2].equals(BRAZIL)
    assert gdf["cases"].tolist() == [1, 2, 3]


@pytest.mark.usefixtures("one")
@pytest.mark.parametrize("ids", [[], ["ZZ", "ZA"]], ids=["empty", "no shapes"])
def test_the_accessor_with_no_shape_at_all(ids: list[str]) -> None:
    out = pd.DataFrame(index=ids).mundi.geometry()
    assert isinstance(out, geopandas.GeoSeries)
    assert out.crs == "EPSG:4326"
    assert out.index.tolist() == ids
    assert out.isna().all()


@pytest.mark.usefixtures("one")
@pytest.mark.parametrize("missing", [None, float("nan"), 3])
def test_an_index_value_that_is_not_a_str_raises_as_in_select(missing: object) -> None:
    df = pd.DataFrame(index=pd.Index(["BR", missing], dtype=object))
    with pytest.raises(TypeError, match="ids must be str"):
        df.mundi.select("shape")
    with pytest.raises(TypeError, match="ids must be str"):
        df.mundi.geometry()


@pytest.mark.usefixtures("one")
def test_a_multiindex_gives_the_ids_of_its_id_level() -> None:
    index = pd.MultiIndex.from_tuples([("a", "AR"), ("b", "BR")], names=["group", "id"])
    out = pd.DataFrame(index=index).mundi.geometry()
    assert out.index.equals(index)
    assert out.iloc[0].equals(ARGENTINA)
    assert out.iloc[1].equals(BRAZIL)


@pytest.mark.usefixtures("one")
def test_a_frame_with_a_year_level_is_refused_as_in_select() -> None:
    index = pd.MultiIndex.from_product([["BR"], [2000, 2001]], names=["id", "year"])
    df = pd.DataFrame(index=index)
    with pytest.raises(ValueError, match="droplevel"):
        df.mundi.geometry()
    assert df.droplevel("year").mundi.geometry().index.tolist() == ["BR", "BR"]


# ------------------------------------------------------------ which column is read


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.usefixtures("two")
def test_several_geometry_columns_need_a_choice(call: Call) -> None:
    with pytest.raises(AmbiguousColumn, match="bind") as info:
        call()
    assert info.value.candidates == ["ne.shape", "other.outline"]
    assert shape_of(call("other.outline")).equals(SQUARE)
    assert shape_of(call("outline")).equals(SQUARE)
    assert shape_of(call("drawing", bind={"drawing": "other.outline"})).equals(SQUARE)


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.usefixtures("two")
def test_the_argument_wins_over_the_call_binding_which_wins_over_the_process(call: Call) -> None:
    mundi.bind(geometry="other.outline")
    assert shape_of(call()).equals(SQUARE)
    assert shape_of(call(bind={"geometry": "ne.shape"})).equals(BRAZIL)
    assert shape_of(call("other.outline", bind={"geometry": "ne.shape"})).equals(SQUARE)


@pytest.mark.parametrize("call", CALLS)
def test_a_disabled_provider_is_not_a_choice(call: Call, two: None) -> None:
    _providers._get_snapshot()["other"].disable("for the test")
    assert shape_of(call()).equals(BRAZIL)
    with pytest.raises(ProviderDisabled):
        call("other.outline")


@pytest.mark.parametrize("call", CALLS)
def test_a_historic_wkb_column_is_not_a_choice(call: Call, tmp_path: Path) -> None:
    past = make_shapes(tmp_path, "past", "border", {"BR": SQUARE}, historic=True)
    _providers._set_registry({**world(tmp_path), "past": past})
    assert shape_of(call()).equals(BRAZIL)
    with pytest.raises(ValueError, match="past.border"):
        call("past.border")


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.usefixtures("none")
def test_no_geometry_column_names_the_distribution(call: Call) -> None:
    with pytest.raises(ProviderNotInstalled, match="mundi-data-naturalearth") as info:
        call()
    assert info.value.distribution == "mundi-data-naturalearth"


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.usefixtures("two")
def test_strict_mode_refuses_the_automatic_choice(
    call: Call, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(_names.ENV_STRICT_NAMES, "1")
    with pytest.raises(StrictNameError) as info:
        call()
    assert info.value.candidates == ["ne.shape", "other.outline"]
    assert shape_of(call("ne.shape")).equals(BRAZIL)
    assert shape_of(call(bind={"geometry": "ne.shape"})).equals(BRAZIL)
    with pytest.raises(StrictNameError):
        call("shape")


@pytest.mark.parametrize("call", CALLS)
def test_strict_mode_refuses_the_only_geometry_column(
    call: Call, one: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(_names.ENV_STRICT_NAMES, "1")
    with pytest.raises(StrictNameError, match="'ne.shape'"):
        call()


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.usefixtures("one")
def test_a_column_that_is_not_wkb_raises(call: Call) -> None:
    with pytest.raises(ValueError, match="wpp.population is not a geometry column"):
        call("wpp.population")
    with pytest.raises(ValueError, match="not a geometry column"):
        call("name")
    with pytest.raises(ValueError, match="wpp.population is not a geometry column"):
        call(bind={"geometry": "wpp.population"})
    with pytest.raises(UnknownColumn):
        call("ne.nothing")


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.usefixtures("one")
def test_one_select_call_reads_everything(call: Call, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []
    real = _select.select

    def spy(cols: Any, ids: Any, **kw: Any) -> pd.DataFrame:
        calls.append(cols)
        return real(cols, ids, **kw)

    monkeypatch.setattr(_select, "select", spy)
    call()
    assert len(calls) == 1


# ------------------------------------------------------------- optional dependency


def run(code: str, registry: dict[str, Path]) -> str:
    """The output of ``code`` in a new process that reads the providers of ``registry``."""
    paths = ":".join(f"{provider}={path}" for provider, path in registry.items())
    out = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, _providers.ENV_PROVIDERS_PATH: paths},
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_geopandas_and_shapely_are_loaded_by_the_call_only(tmp_path: Path) -> None:
    code = (
        "import sys, mundi\n"
        "loaded = lambda: sorted({'geopandas', 'shapely'} & sys.modules.keys())\n"
        "before = loaded()\n"
        "brazil = mundi.regions(['BR'])\n"
        "brazil.to_dataframe(['ne.shape'])\n"
        "print(before, loaded())\n"
        "brazil.to_geodataframe()\n"
        "print(loaded())\n"
    )
    assert run(code, world(tmp_path)) == "[] []\n['geopandas', 'shapely']"


@pytest.mark.parametrize("blocked", ["geopandas", "shapely"])
def test_without_the_extra_the_calls_say_what_to_install(tmp_path: Path, blocked: str) -> None:
    code = (
        "import sys\n"
        f"sys.modules[{blocked!r}] = None\n"
        "import mundi\n"
        "brazil = mundi.regions(['BR'])\n"
        "for call in (brazil.to_geodataframe, brazil.to_dataframe().mundi.geometry):\n"
        "    try:\n"
        "        call()\n"
        "    except ImportError as exc:\n"
        "        print(\"pip install 'mundi[geo]'\" in str(exc))\n"
    )
    assert run(code, world(tmp_path)) == "True\nTrue"
