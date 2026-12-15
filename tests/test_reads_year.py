"""Tests for historic reads with ``year=`` (RFC reading-historic-id-year-columns)."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from mundi_build.schema import ColumnSpec

import mundi
import mundi._accessor
from mundi import _names, _providers, _select
from mundi._region import RegionSet, region, regions
from mundi.errors import AmbiguousColumn, OverlayAggregationError, StrictNameError, UnknownColumn
from tests.fixtures.providers import make_provider
from tests.fixtures.reads import SPINE_VERSION, make_world_spine, typed_table

STRING = _select.STRING_DTYPE
ID_YEAR = ("id", "year")

# id, year, population, rate
SERIES: list[tuple[str, int, int | None, float | None]] = [
    ("BR", 2000, 10, 0.1),
    ("BR", 2001, 11, 0.2),
    ("BR", 2002, 12, None),
    ("AR", 2000, 20, 0.5),
    ("AR", 2002, 22, 0.7),
    ("BR-SP", 2001, 5, 0.3),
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


def historic_table(name: str, rows: list[tuple[Any, ...]], columns: dict[str, str]) -> Any:
    """A historic table with key ``(id, year)`` and one column per ``columns`` item."""
    specs = (
        ColumnSpec("id", "string", nullable=False),
        ColumnSpec("year", "Int64", nullable=False),
        *(ColumnSpec(c, d) for c, d in columns.items()),
    )
    data = {spec.name: [row[i] for row in rows] for i, spec in enumerate(specs)}
    return typed_table(name, specs, data, universe="historic", primary_key=ID_YEAR)


def region_table(name: str, values: dict[str, dict[str, Any]], dtype: str = "Int64") -> Any:
    """A region-universe table ``name(id, <column>...)``; ``values`` is column to id to value."""
    ids = sorted({i for column in values.values() for i in column})
    specs = (ColumnSpec("id", "string", nullable=False), *(ColumnSpec(c, dtype) for c in values))
    data = {"id": ids} | {c: [values[c].get(i) for i in ids] for c in values}
    return typed_table(name, specs, data)


def install(tmp_path: Path, **providers: Path) -> None:
    _providers._set_registry({"mundi": make_world_spine(tmp_path)} | providers)


@pytest.fixture
def wpp(tmp_path: Path) -> Path:
    """Provider ``wpp``: ``population`` in both universes, ``rate`` and ``area`` once each."""
    series = historic_table("series", list(SERIES), {"population": "Int64", "rate": "Float64"})
    current = region_table(
        "current", {"population": {"BR": 100, "AR": 200}, "area": {"BR": 8, "AR": 3}}
    )
    path = make_provider(tmp_path, "wpp", data_version=SPINE_VERSION, tables=[series, current])
    install(tmp_path, wpp=path)
    return path


# ------------------------------------------------------------------------ shapes


def test_a_scalar_year_gives_one_row_per_id_indexed_by_id(wpp: Path) -> None:
    out = mundi.select(["wpp.population", "wpp.rate"], ["AR", "BR", "XX", "BR"], year=2002)
    assert out.index.names == ["id"]
    assert out.index.dtype == STRING
    assert out.index.tolist() == ["AR", "BR", "XX", "BR"]
    assert out["wpp.population"].tolist() == [22, 12, pd.NA, 12]
    assert out["wpp.population"].dtype == pd.Int64Dtype()
    assert out["wpp.rate"].dtype == pd.Float64Dtype()
    assert out["wpp.rate"].isna().tolist() == [False, True, True, True]


def test_an_iterable_of_years_gives_the_full_grid(wpp: Path) -> None:
    out = mundi.select(["wpp.population"], ["BR", "AR"], year=[2002, 2000, 2002, 2001])
    assert out.index.names == ["id", "year"]
    assert out.index.levels[0].dtype == STRING  # pyright: ignore[reportAttributeAccessIssue]
    assert out.index.levels[1].dtype == np.dtype("int64")  # pyright: ignore[reportAttributeAccessIssue]
    assert out.index.tolist() == [
        ("BR", 2000), ("BR", 2001), ("BR", 2002), ("AR", 2000), ("AR", 2001), ("AR", 2002),
    ]  # fmt: skip
    assert out["wpp.population"].tolist() == [10, 11, 12, 20, pd.NA, 22]


def test_duplicate_ids_are_kept_in_the_grid(wpp: Path) -> None:
    out = mundi.select(["wpp.population"], ["AR", "BR", "AR"], year=[2000, 2001])
    assert out.index.tolist() == [
        ("AR", 2000), ("AR", 2001), ("BR", 2000), ("BR", 2001), ("AR", 2000), ("AR", 2001),
    ]  # fmt: skip
    assert out["wpp.population"].tolist() == [20, pd.NA, 10, 11, 20, pd.NA]
    assert not out.index.is_unique


def test_a_single_year_in_a_list_still_has_the_year_level(wpp: Path) -> None:
    out = mundi.select(["wpp.population"], ["BR"], year=[2000])
    assert out.index.names == ["id", "year"]


def test_identity_columns_are_repeated_on_every_year(wpp: Path) -> None:
    out = mundi.select(["name", "wpp.population", "type"], ["BR", "AR"], year=range(2000, 2002))
    assert out["name"].tolist() == ["Brazil", "Brazil", "Argentina", "Argentina"]
    assert out["type"].tolist() == ["country"] * 4
    assert out["wpp.population"].tolist() == [10, 11, 20, pd.NA]
    scalar = mundi.select(["name", "wpp.population"], ["BR"], year=2001)
    assert scalar.iloc[0].tolist() == ["Brazil", 11]


def test_only_identity_columns_with_year(wpp: Path) -> None:
    out = mundi.select(["name"], ["BR"], year=[2000, 2001])
    assert out["name"].tolist() == ["Brazil", "Brazil"]


@pytest.mark.parametrize("year", [2000, [2000]], ids=["scalar", "list"])
def test_empty_ids_give_an_empty_typed_frame(wpp: Path, year: Any) -> None:
    out = mundi.select(["name", "wpp.population"], [], year=year)
    assert len(out) == 0
    assert out["wpp.population"].dtype == pd.Int64Dtype()
    if year == 2000:
        assert out.index.dtype == STRING
    else:
        assert out.index.names == ["id", "year"]
        assert out.index.levels[0].dtype == STRING  # pyright: ignore[reportAttributeAccessIssue]
        assert out.index.levels[1].dtype == np.dtype("int64")  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.parametrize("year", [[], range(0), np.array([], dtype="int64")])
def test_empty_years_give_an_empty_grid(wpp: Path, year: Any) -> None:
    out = mundi.select(["name", "wpp.population"], ["BR", "AR"], year=year)
    assert len(out) == 0
    assert out.index.names == ["id", "year"]
    assert out.index.levels[0].dtype == STRING  # pyright: ignore[reportAttributeAccessIssue]
    assert out.index.levels[1].dtype == np.dtype("int64")  # pyright: ignore[reportAttributeAccessIssue]
    assert out["wpp.population"].dtype == pd.Int64Dtype()
    assert out["name"].dtype == STRING


def test_no_columns_gives_only_the_index(wpp: Path) -> None:
    assert mundi.select([], ["BR"], year=[2000, 2001]).index.tolist() == [
        ("BR", 2000),
        ("BR", 2001),
    ]


def test_without_year_the_index_has_the_string_dtype(wpp: Path) -> None:
    assert mundi.select(["name"], ["BR"]).index.dtype == STRING
    assert mundi.select(["name"], []).index.dtype == STRING


def test_retired_regions_and_rows_outside_validity_are_read(wpp: Path) -> None:
    out = mundi.select(["wpp.population"], ["BR-SP"], year=2001)
    assert out["wpp.population"].tolist() == [5]


def test_a_row_in_a_year_the_table_lacks_is_na_for_every_id(wpp: Path) -> None:
    out = mundi.select(["wpp.population"], ["BR"], year=1999)
    assert out["wpp.population"].isna().tolist() == [True]


# ------------------------------------------------------------------- year values


@pytest.mark.parametrize(
    "year",
    [
        range(2000, 2003),
        [2002, 2000, 2001],
        (2000, 2001, 2002),
        {2000, 2001, 2002},
        np.array([2000, 2001, 2002]),
        np.array([2000, 2001, 2002], dtype="int32"),
        pd.Index([2000, 2001, 2002]),
        pd.Series([2000, 2001, 2002]),
        pd.array([2000, 2001, 2002], dtype="Int64"),
        pd.Series([2000, 2001, 2002], dtype="Int64"),
        [np.int64(2000), 2001, np.int16(2002)],
    ],
)
def test_accepted_iterables_of_years(wpp: Path, year: Any) -> None:
    out = mundi.select(["wpp.population"], ["BR"], year=year)
    assert out["wpp.population"].tolist() == [10, 11, 12]


def test_numpy_integers_are_scalar_years(wpp: Path) -> None:
    out = mundi.select(["wpp.population"], ["BR"], year=np.int64(2001))
    assert out.index.names == ["id"]
    assert out["wpp.population"].tolist() == [11]


@pytest.mark.parametrize(
    "year",
    [True, np.bool_(True), "2000", b"2000", 2000.0, slice(2000, 2002), [True], ["2000"],
     [2000.5], [2000, "2001"], object()],
    ids=repr,
)  # fmt: skip
def test_wrong_year_types_raise_type_error(wpp: Path, year: Any) -> None:
    with pytest.raises(TypeError):
        mundi.select(["wpp.population"], ["BR"], year=year)


@pytest.mark.parametrize(
    "year",
    [[2000, pd.NA], [None], pd.array([2000, None], dtype="Int64"), pd.NA, [float("nan")]],
    ids=repr,
)
def test_missing_years_raise_value_error(wpp: Path, year: Any) -> None:
    with pytest.raises(ValueError, match="missing"):
        mundi.select(["wpp.population"], ["BR"], year=year)


# --------------------------------------------------------- universes and names


def test_the_same_name_in_both_universes_is_read_by_the_call(wpp: Path) -> None:
    now = mundi.select(["wpp.population"], ["BR"])
    then = mundi.select(["wpp.population"], ["BR"], year=2000)
    assert now["wpp.population"].tolist() == [100]
    assert then["wpp.population"].tolist() == [10]


@pytest.mark.parametrize(
    "years", [(None, 2000), (2000, None)], ids=["region first", "historic first"]
)
def test_the_reference_cache_does_not_mix_the_universes(wpp: Path, years: tuple[Any, ...]) -> None:
    expected = {None: [100], 2000: [10]}
    for year in years:
        out = mundi.select(["wpp.population"], ["BR"], year=year)
        assert out["wpp.population"].tolist() == expected[year]
    for year in reversed(years):  # again, now from the cache
        out = mundi.select(["wpp.population"], ["BR"], year=year)
        assert out["wpp.population"].tolist() == expected[year]


def test_a_historic_column_without_year_raises(wpp: Path) -> None:
    with pytest.raises(ValueError, match=r"pass year= to read historic column wpp\.rate"):
        mundi.select(["wpp.rate"], ["BR"])


def test_a_region_column_with_year_raises(wpp: Path) -> None:
    with pytest.raises(ValueError, match=r"wpp\.area is not a historic column.*second call"):
        mundi.select(["wpp.area"], ["BR"], year=2000)
    with pytest.raises(ValueError, match="not a historic column"):
        mundi.select(["name", "wpp.area"], ["BR"], year=[2000, 2001])


def test_an_unknown_column_is_still_unknown(wpp: Path) -> None:
    with pytest.raises(UnknownColumn):
        mundi.select(["wpp.nothing"], ["BR"], year=2000)
    with pytest.raises(UnknownColumn):
        mundi.select(["nothing"], ["BR"], year=2000)


@pytest.fixture
def two_providers(tmp_path: Path) -> None:
    """``income`` is region in ``ine`` and historic in ``fmi``; ``rate`` is historic in both."""
    ine = make_provider(
        tmp_path,
        "ine",
        data_version=SPINE_VERSION,
        tables=[region_table("t", {"income": {"BR": 1, "AR": 2}})],
    )
    rows = [("BR", 2000, 50, 0.5), ("AR", 2000, 60, 0.6)]
    fmi = make_provider(
        tmp_path,
        "fmi",
        data_version=SPINE_VERSION,
        tables=[historic_table("h", rows, {"income": "Int64", "rate": "Float64"})],
    )
    oecd = make_provider(
        tmp_path,
        "oecd",
        data_version=SPINE_VERSION,
        tables=[historic_table("h", [("BR", 2000, 0.5), ("AR", 2000, 0.6)], {"rate": "Float64"})],
    )
    install(tmp_path, ine=ine, fmi=fmi, oecd=oecd)


def test_short_names_resolve_inside_the_universe_of_the_call(two_providers: None) -> None:
    assert mundi.select(["income"], ["BR"])["income"].tolist() == [1]
    assert mundi.select(["income"], ["BR"], year=2000)["income"].tolist() == [50]


def test_short_name_ambiguity_is_per_universe(two_providers: None) -> None:
    with pytest.raises(AmbiguousColumn, match=r"fmi\.rate.*oecd\.rate"):
        mundi.select(["rate"], ["BR"], year=2000)
    bound = mundi.select(["rate"], ["BR"], year=2000, bind={"rate": "oecd.rate"})
    assert bound["rate"].tolist() == [0.5]


def test_a_short_name_of_the_other_universe_only_raises_value_error(two_providers: None) -> None:
    with pytest.raises(ValueError, match="only in the historic universe.*year="):
        mundi.select(["rate"], ["BR"])


def test_a_region_only_short_name_with_year_names_the_universe(wpp: Path) -> None:
    with pytest.raises(ValueError, match="only in the region universe"):
        mundi.select(["area"], ["BR"], year=2000)


def test_a_bind_target_in_the_other_universe_raises(two_providers: None) -> None:
    with pytest.raises(ValueError, match="historic.*region|region.*historic"):
        mundi.select(["x"], ["BR"], bind={"x": "fmi.rate"})
    with pytest.raises(ValueError, match="historic.*region|region.*historic"):
        mundi.select(["x"], ["BR"], year=2000, bind={"x": "ine.income"})
    _names.bind(x="fmi.rate")  # a process binding naming a historic column is accepted
    with pytest.raises(ValueError, match="historic"):
        mundi.select(["x"], ["BR"])
    assert mundi.select(["x"], ["BR"], year=2000)["x"].tolist() == [0.5]


def test_mundi_bind_accepts_a_target_of_either_universe(two_providers: None) -> None:
    mundi.bind(a="ine.income", b="fmi.rate")
    assert mundi.select(["a"], ["BR"])["a"].tolist() == [1]
    assert mundi.select(["b"], ["BR"], year=2000)["b"].tolist() == [0.5]
    with pytest.raises(UnknownColumn):
        mundi.bind(c="fmi.nothing")


def test_strict_names_apply_inside_the_universe(
    two_providers: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(_names.ENV_STRICT_NAMES, "1")
    with pytest.raises(StrictNameError, match="ine.income"):
        mundi.select(["income"], ["BR"])
    with pytest.raises(StrictNameError, match="fmi.income"):
        mundi.select(["income"], ["BR"], year=2000)
    # no strict error for a name the universe does not export: it is the other universe's
    with pytest.raises(ValueError, match="only in the historic"):
        mundi.select(["rate"], ["BR"])


def test_filters_on_historic_columns_are_refused(wpp: Path) -> None:
    with pytest.raises(ValueError, match="filters on historic columns are not supported"):
        regions(wpp__rate__gt=0.1)
    with pytest.raises(ValueError, match="filters on historic columns are not supported"):
        regions(["BR"], rate__gt=0.1)
    with pytest.raises(ValueError, match="filters on historic columns are not supported"):
        regions(["BR"], x__gt=0.1, bind={"x": "wpp.rate"})


def test_a_filter_on_a_twin_uses_the_region_value(wpp: Path) -> None:
    assert regions(["BR", "AR"], wpp__population__gt=150).ids == ("AR",)


# ----------------------------------------------------------------- Region.get


def test_region_get_with_a_scalar_year(wpp: Path) -> None:
    br = region("BR")
    assert br.get("wpp.population", year=2001) == 11
    assert type(br.get("wpp.population", year=2001)) is int
    assert br.get("wpp.rate", year=2002) is None
    assert br.get("wpp.rate", year=1990) is None
    assert br.get("wpp.rate", year=2000) == 0.1
    assert br.get("name", year=2000) == "Brazil"
    assert br.get("wpp.population") == 100


def test_region_get_with_an_iterable_of_years(wpp: Path) -> None:
    out = region("AR").get("wpp.population", year=range(2000, 2003))
    assert out.index.name == "year"
    assert out.index.dtype == np.dtype("int64")
    assert out.name == "wpp.population"
    assert out.dtype == pd.Int64Dtype()
    assert out.tolist() == [20, pd.NA, 22]


def test_region_get_refuses_a_region_column_with_year(wpp: Path) -> None:
    with pytest.raises(ValueError, match="not a historic column"):
        region("BR").get("wpp.area", year=2000)


# ---------------------------------------------------------------- RegionSet


def test_to_dataframe_with_year(wpp: Path) -> None:
    rs = RegionSet(["AR", "BR"])
    scalar = rs.to_dataframe(["name", "wpp.population"], year=2000)
    assert scalar.index.tolist() == ["AR", "BR"]
    assert scalar["wpp.population"].tolist() == [20, 10]
    grid = rs.to_dataframe(["wpp.population"], year=[2000, 2001])
    assert grid.index.tolist() == [("AR", 2000), ("AR", 2001), ("BR", 2000), ("BR", 2001)]


def test_aggregate_is_missing_when_a_member_lacks_a_value(wpp: Path) -> None:
    rs = RegionSet(["AR", "BR"])
    assert rs.aggregate("wpp.population", year=2000) == 30
    assert type(rs.aggregate("wpp.population", year=2000)) is int
    assert rs.aggregate("wpp.population", year=2001) is None
    assert rs.aggregate("wpp.population", year=2001, skipna=True) == 11
    assert rs.aggregate("wpp.rate", year=2000) == pytest.approx(0.6)
    assert type(rs.aggregate("wpp.rate", year=2000)) is float


def test_aggregate_over_years_is_a_series_indexed_by_year(wpp: Path) -> None:
    rs = RegionSet(["AR", "BR"])
    out = rs.aggregate("wpp.population", year=[2002, 2000, 2001])
    assert out.name == "wpp.population"
    assert out.index.name == "year"
    assert out.index.dtype == np.dtype("int64")
    assert out.dtype == pd.Int64Dtype()
    assert out.tolist() == [30, pd.NA, 34]
    assert rs.aggregate("wpp.population", year=range(2000, 2003), skipna=True).tolist() == [
        30, 11, 34,
    ]  # fmt: skip
    rate = rs.aggregate("wpp.rate", year=range(2000, 2003))
    assert rate.dtype == pd.Float64Dtype()
    assert rate.isna().tolist() == [False, True, True]


def test_aggregate_over_years_with_nothing_to_aggregate_is_na(wpp: Path) -> None:
    rs = RegionSet(["AR", "BR"])
    for skipna in (False, True):
        out = rs.aggregate("wpp.population", year=[1990, 1991], skipna=skipna)
        assert out.isna().tolist() == [True, True]
        assert out.index.tolist() == [1990, 1991]
        assert RegionSet([]).aggregate("wpp.population", year=[2000]).isna().tolist() == [True]
        assert RegionSet([]).aggregate("wpp.population", year=2000, skipna=skipna) is None
        assert rs.aggregate("wpp.population", year=1990, skipna=skipna) is None
        assert rs.aggregate("wpp.population", year=[], skipna=skipna).tolist() == []


def test_weighted_aggregate_over_years(wpp: Path) -> None:
    rs = RegionSet(["AR", "BR"])
    mean = rs.aggregate("wpp.rate", weights="wpp.population", year=2000)
    assert mean == pytest.approx((0.5 * 20 + 0.1 * 10) / 30)
    # BR has no rate in 2002: missing, unless skipna
    assert rs.aggregate("wpp.rate", weights="wpp.population", year=2002) is None
    assert rs.aggregate("wpp.rate", weights="wpp.population", year=2002, skipna=True) == (
        pytest.approx(0.7)
    )
    # AR has no row in 2001: its weight is missing too
    assert rs.aggregate("wpp.rate", weights="wpp.population", year=2001) is None
    series = rs.aggregate("wpp.rate", weights="wpp.population", year=[2000, 2001])
    assert series.dtype == pd.Float64Dtype()
    assert series.isna().tolist() == [False, True]


def test_a_zero_weight_sum_is_missing(tmp_path: Path) -> None:
    rows = [("BR", 2000, 0, 0.5), ("AR", 2000, 0, 0.6)]
    path = make_provider(
        tmp_path,
        "z",
        data_version=SPINE_VERSION,
        tables=[historic_table("h", rows, {"w": "Int64", "v": "Float64"})],
    )
    install(tmp_path, z=path)
    assert RegionSet(["AR", "BR"]).aggregate("z.v", weights="z.w", year=2000) is None


def test_aggregate_without_year_follows_the_same_rule(wpp: Path) -> None:
    both = RegionSet(["AR", "BR"])
    assert both.aggregate("wpp.population") == 300
    mixed = RegionSet(["AR", "BR", "CSHH"])  # CSHH has no value; XX would nest AR and BR
    assert mixed.aggregate("wpp.population") is None
    assert mixed.aggregate("wpp.population", skipna=True) == 300
    assert mixed.aggregate("wpp.area") is None
    assert mixed.aggregate("wpp.area", skipna=True) == 11
    assert RegionSet(["XX"]).aggregate("wpp.population", skipna=True) is None
    assert RegionSet([]).aggregate("wpp.population") is None
    assert both.aggregate("wpp.area", weights="wpp.population") == pytest.approx(
        (8 * 100 + 3 * 200) / 300
    )
    assert mixed.aggregate("wpp.area", weights="wpp.population") is None
    assert mixed.aggregate("wpp.area", weights="wpp.population", skipna=True) == pytest.approx(
        (8 * 100 + 3 * 200) / 300
    )


def test_aggregate_refuses_non_numeric_and_region_columns_with_year(wpp: Path) -> None:
    with pytest.raises(ValueError, match="not a historic column"):
        RegionSet(["BR"]).aggregate("wpp.area", year=2000)
    with pytest.raises(TypeError, match="cannot aggregate"):
        RegionSet(["BR"]).aggregate("name", year=2000)


@pytest.fixture
def big(tmp_path: Path) -> None:
    """Provider ``big``: values whose products or sums do not fit in 64 bits."""
    columns = {"gdp": "Int64", "pop": "Int64", "huge": "Int64"}
    rows = [
        ("BR", 2000, 20 * 10**12, 300 * 10**6, 6 * 10**18),
        ("AR", 2000, 10 * 10**12, 1400 * 10**6, 6 * 10**18),
    ]
    current = region_table(
        "current",
        {name: {row[0]: row[2 + k] for row in rows} for k, name in enumerate(columns)},
    )
    tables = [historic_table("h", rows, columns), current]
    install(tmp_path, big=make_provider(tmp_path, "big", data_version=SPINE_VERSION, tables=tables))


@pytest.mark.parametrize("year", [None, 2000])
def test_aggregate_does_not_wrap_around_at_64_bits(big: None, year: int | None) -> None:
    rs = RegionSet(["AR", "BR"])
    mean = rs.aggregate("big.gdp", weights="big.pop", year=year)
    assert mean == pytest.approx(20e12 * 3 / 17 + 10e12 * 14 / 17)
    assert rs.aggregate("big.huge", year=year) == 12 * 10**18


def test_a_yearly_sum_that_does_not_fit_in_int64_raises(big: None) -> None:
    with pytest.raises(OverflowError, match="big.huge"):
        RegionSet(["AR", "BR"]).aggregate("big.huge", year=[2000])
    assert RegionSet(["AR"]).aggregate("big.huge", year=[2000]).tolist() == [6 * 10**18]


def test_every_method_accepts_a_one_shot_iterator_of_years(wpp: Path) -> None:
    rs = RegionSet(["AR", "BR"])
    out = rs.aggregate("wpp.population", year=(y for y in (2000, 2001)))
    assert out.tolist() == [30, pd.NA]
    empty = RegionSet([]).aggregate("wpp.population", year=iter([2000, 2001]))
    assert empty.index.tolist() == [2000, 2001]
    assert empty.isna().all()
    assert len(rs.to_dataframe(["wpp.population"], year=iter([2000, 2001]))) == 4
    assert region("BR").get("wpp.population", year=iter([2000, 2001])).tolist() == [10, 11]


def test_a_member_without_a_weight_makes_the_mean_missing(tmp_path: Path) -> None:
    rows = [("BR", 2000, 5, 10.0), ("AR", 2000, None, 30.0)]
    table = historic_table("h", rows, {"w": "Int64", "v": "Float64"})
    install(tmp_path, z=make_provider(tmp_path, "z", data_version=SPINE_VERSION, tables=[table]))
    rs = RegionSet(["AR", "BR"])
    assert rs.aggregate("z.v", weights="z.w", year=2000) is None
    assert rs.aggregate("z.v", weights="z.w", year=[2000]).isna().tolist() == [True]
    assert rs.aggregate("z.v", weights="z.w", year=2000, skipna=True) == 10.0


@pytest.mark.parametrize("year", [2000, [2000, 2001]], ids=["scalar", "list"])
def test_a_yearly_sum_over_an_overlay_is_refused(wpp: Path, year: Any) -> None:
    overlay = region("XSA").children("continent")
    with pytest.raises(OverlayAggregationError):
        overlay.aggregate("wpp.population", year=year)


# ------------------------------------------------------------------ alignment


def test_a_skipped_year_does_not_leak_into_the_requested_ones(wpp: Path) -> None:
    out = mundi.select(["wpp.population"], ["BR-SP", "BR"], year=[2000, 2002])
    assert out["wpp.population"].tolist() == [pd.NA, pd.NA, 10, 12]  # BR-SP has only 2001


def test_equal_names_in_several_providers_and_tables_keep_their_values(tmp_path: Path) -> None:
    def provider(name: str, offset: int) -> Path:
        tables = [
            historic_table("h", [("BR", 2000, offset + 1)], {"a": "Int64"}),
            historic_table("k", [("BR", 2000, offset + 2)], {"b": "Int64"}),
        ]
        return make_provider(tmp_path, name, data_version=SPINE_VERSION, tables=tables)

    install(tmp_path, p=provider("p", 10), q=provider("q", 20))
    out = mundi.select(["p.a", "q.b", "q.a", "p.b"], ["BR"], year=[2000])
    assert out.iloc[0].tolist() == [11, 22, 21, 12]


# ------------------------------------------------------------------ accessor


def frame(ids: list[str]) -> pd.DataFrame:
    return pd.DataFrame({"x": range(len(ids))}, index=pd.Index(ids, name="rid"))


def test_accessor_scalar_year_aligns_to_the_frame(wpp: Path) -> None:
    df = frame(["BR", "AR", "BR", "ZZ-unknown"])
    out = df.mundi.select(["wpp.population", "name"], year=2000)
    assert out.index.equals(df.index)
    assert out["wpp.population"].tolist() == [10, 20, 10, pd.NA]
    single = df.mundi.select("wpp.population", year=2001)
    assert single.tolist() == [11, pd.NA, 11, pd.NA]


def test_accessor_refuses_several_years(wpp: Path) -> None:
    with pytest.raises(ValueError, match=r"mundi\.select"):
        frame(["BR"]).mundi.select("wpp.population", year=[2000, 2001])
    with pytest.raises(ValueError, match=r"mundi\.select"):
        frame(["BR"]).mundi.select("wpp.population", year=[2000])


def test_accessor_reads_the_id_level_of_a_multi_index(wpp: Path) -> None:
    grid = mundi.select(["wpp.population"], ["BR", "AR"], year=[2000, 2001])
    named = grid.mundi["name"]
    assert named.index.equals(grid.index)
    assert named.tolist() == ["Brazil", "Brazil", "Argentina", "Argentina"]
    both = grid.mundi[..., ["name", "type"]]
    assert both.columns.tolist() == ["wpp.population", "name", "type"]
    assert both["type"].tolist() == ["country"] * 4


def test_accessor_year_level_rejects_provider_columns_without_year(wpp: Path) -> None:
    grid = mundi.select(["wpp.population"], ["BR", "AR"], year=[2000, 2001])
    with pytest.raises(ValueError, match=r"mundi\.select"):
        grid.mundi["wpp.area"]
    with pytest.raises(ValueError, match=r"mundi\.select"):
        grid.mundi[..., ["name", "wpp.area"]]
    one_year = grid.xs(2000, level="year", drop_level=False)
    with pytest.raises(ValueError, match=r"mundi\.select"):
        one_year.mundi["wpp.area"]


def test_accessor_multi_index_with_id_and_scalar_year(wpp: Path) -> None:
    grid = mundi.select(["name"], ["BR", "AR"], year=[2000, 2001])
    out = grid.mundi.select("wpp.population", year=2001)
    assert out.index.equals(grid.index)
    assert out.tolist() == [11, 11, pd.NA, pd.NA]


def test_accessor_other_non_string_indexes_still_raise(wpp: Path) -> None:
    df = pd.DataFrame({"x": [1]}, index=pd.MultiIndex.from_tuples([("BR", 2000)], names=["a", "b"]))
    with pytest.raises(TypeError, match="ids must be str"):
        df.mundi["name"]


# ----------------------------------------------------------------- import check


def rekey(path: Path, table: str, ddl: str) -> None:
    """Replace ``table`` in a built provider by ``ddl`` (a key the writer would not produce)."""
    con = sqlite3.connect(path)
    try:
        con.execute(f'DROP TABLE "{table}"')
        con.execute(ddl)
        con.commit()
    finally:
        con.close()


def reason_of(name: str) -> str | None:
    return next(p.disabled_reason for p in _providers.providers() if p.provider == name)


def series_ddl(key: str, *, id_null: str = "NOT NULL", year_null: str = "NOT NULL") -> str:
    return (
        f'CREATE TABLE "series" (id TEXT {id_null}, year INTEGER {year_null}, variant TEXT, '
        f"population INTEGER, rate REAL, _prov INTEGER, PRIMARY KEY ({key}))"
    )


@pytest.mark.parametrize(
    ("ddl", "message"),
    [
        (series_ddl("id, year, variant"), r"primary key \(id, year\), found \(id, year, variant\)"),
        (series_ddl("id, year", id_null=""), r"key column 'id' must be TEXT NOT NULL"),
        (series_ddl("id, year", year_null=""), r"key column 'year' must be INTEGER NOT NULL"),
        (series_ddl("year, id"), r"found \(year, id\)"),
    ],
    ids=["extra axis", "nullable id", "nullable year", "reversed"],
)
def test_a_historic_table_with_a_wrong_key_disables_the_provider(
    tmp_path: Path, ddl: str, message: str
) -> None:
    series = historic_table("series", list(SERIES), {"population": "Int64", "rate": "Float64"})
    path = make_provider(tmp_path, "wpp", data_version=SPINE_VERSION, tables=[series])
    rekey(path, "series", ddl)
    install(tmp_path, wpp=path)
    reason = reason_of("wpp")
    assert reason is not None
    assert re.search(message, reason), reason


def test_a_region_table_keyed_by_id_and_year_disables_the_provider(tmp_path: Path) -> None:
    """The implicit latest year: a series table that omits ``universe``."""
    specs = (
        ColumnSpec("id", "string", nullable=False),
        ColumnSpec("year", "Int64", nullable=False),
        ColumnSpec("pop", "Int64"),
    )
    table = typed_table(
        "series",
        specs,
        {"id": ["BR", "BR"], "year": [2000, 2001], "pop": [1, 2]},
        primary_key=ID_YEAR,
    )
    path = make_provider(tmp_path, "wpp", data_version=SPINE_VERSION, tables=[table])
    install(tmp_path, wpp=path)
    reason = reason_of("wpp")
    assert reason is not None
    assert "region universe must have the primary key (id), found (id, year)" in reason


def test_a_region_table_with_a_nullable_id_disables_the_provider(tmp_path: Path) -> None:
    specs = (ColumnSpec("id", "string"), ColumnSpec("pop", "Int64"))
    table = typed_table("t", specs, {"id": ["BR"], "pop": [1]})
    path = make_provider(tmp_path, "wpp", data_version=SPINE_VERSION, tables=[table])
    install(tmp_path, wpp=path)
    reason = reason_of("wpp")
    assert reason is not None
    assert "key column 'id' must be TEXT NOT NULL" in reason


def test_well_formed_tables_and_the_spine_pass_the_check(wpp: Path) -> None:
    assert [p.disabled_reason for p in _providers.providers()] == [None, None]
