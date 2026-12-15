"""Tests for ``mundi.provenance``: where each value came from (ADR 0010, ADR 0007)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from mundi_build.schema import ColumnSpec
from mundi_build.writer import ProvRecord

import mundi
from mundi import _providers, _select
from tests.fixtures.providers import default_source, make_provider
from tests.fixtures.reads import (
    SPINE_VERSION,
    full_region_table,
    make_world_spine,
    relation_table,
    typed_table,
)

OBSERVED, ESTIMATED, DERIVED = 1, 2, 3
SOURCES = [
    {**default_source("pv"), "source_id": "src-a", "license": "CC BY 4.0", "attribution": "A"},
    {
        **default_source("pv"),
        "source_id": "src-b",
        "publisher": "Other publisher",
        "license": "CC BY 3.0 IGO",
        "attribution": "B, the second source",
        "license_status": "restricted-risk",
    },
]
PROV = [
    ProvRecord(OBSERVED, "src-a", "2020-01-01", "observed"),
    ProvRecord(ESTIMATED, "src-b", "2021-06-30", "estimated"),
    ProvRecord(DERIVED, "src-a", "2020-01-01", "derived:sum_children"),
]
ID_COLUMN = ColumnSpec("id", "string", nullable=False)


@pytest.fixture(autouse=True)
def world(tmp_path: Path) -> Iterator[None]:
    """A provider ``pv`` with two sources in one table, and ``dtb`` with one municipality."""
    population = typed_table(
        "pop",
        (ID_COLUMN, ColumnSpec("population", "Int64")),
        {
            "id": ["BR", "AR", "XX", "CSHH"],
            "population": [10, 20, 30, None],
        },
        prov=[OBSERVED, ESTIMATED, DERIVED, OBSERVED],
    )
    series = typed_table(
        "series",
        (ID_COLUMN, ColumnSpec("year", "Int64", nullable=False), ColumnSpec("total", "Int64")),
        {
            "id": ["BR", "BR", "BR", "AR"],
            "year": [2000, 2001, 2002, 2001],
            "total": [1, 2, None, 5],
        },
        universe="historic",
        primary_key=("id", "year"),
        prov=[OBSERVED, ESTIMATED, OBSERVED, DERIVED],
    )
    pv = make_provider(
        tmp_path,
        "pv",
        data_version=SPINE_VERSION,
        tables=[population, series],
        sources=SOURCES,
        prov=PROV,
    )
    municipality = [("BR-MUN:1", "Mun", "subdivision", "BR", "BR", 2, None, None, None, None, None)]
    dtb = make_provider(
        tmp_path,
        "dtb",
        data_version=SPINE_VERSION,
        tables=[full_region_table(municipality), relation_table([("BR-MUN:1", "BR", "default")])],
    )
    _providers._set_registry({"mundi": make_world_spine(tmp_path), "pv": pv, "dtb": dtb})
    yield
    _providers._set_registry(None)


def records(frame: pd.DataFrame) -> list[tuple[Any, ...]]:
    return list(
        frame[["provider", "source_id", "ref", "method"]].itertuples(index=False, name=None)
    )


def test_provenance_is_public() -> None:
    assert mundi.provenance is _select.provenance
    assert "provenance" in mundi.__all__


def test_each_cell_points_to_its_source_ref_and_method() -> None:
    frame = mundi.provenance("pv.population", ["BR", "AR", "XX"])
    assert list(frame.columns) == list(_select.PROVENANCE_COLUMNS)
    assert records(frame) == [
        ("pv", "src-a", pd.Timestamp("2020-01-01"), "observed"),
        ("pv", "src-b", pd.Timestamp("2021-06-30"), "estimated"),
        ("pv", "src-a", pd.Timestamp("2020-01-01"), "derived:sum_children"),
    ]


def test_the_source_fields_are_joined_per_cell() -> None:
    frame = mundi.provenance("pv.population", ["AR", "BR"])
    assert frame["publisher"].tolist() == ["Other publisher", "Test publisher"]
    assert frame["license"].tolist() == ["CC BY 3.0 IGO", "CC BY 4.0"]
    assert frame["license_status"].tolist() == ["restricted-risk", "attribution-required"]
    assert frame["attribution"].tolist() == ["B, the second source", "A"]
    assert frame["revision"].tolist() == ["r1", "r1"]
    assert frame["url"].tolist() == ["https://example.org/pv.csv"] * 2
    assert frame["dataset"].tolist() == ["pv dataset"] * 2


def test_the_dtypes_and_the_index_are_those_of_select() -> None:
    ids = ["AR", "BR", "AR"]
    frame = mundi.provenance("pv.population", ids)
    expected = mundi.select(["pv.population"], ids)
    assert frame.index.equals(expected.index)
    assert frame.index.name == "id" and frame.index.dtype == _select.STRING_DTYPE
    assert frame["ref"].dtype == np.dtype("datetime64[s]")
    assert all(frame[c].dtype == _select.STRING_DTYPE for c in frame.columns if c != "ref")


def test_missing_values_give_na_rows_with_the_marker_of_each_dtype() -> None:
    """CSHH has a row without a value; ZZ has no row; an id of no table is missing too."""
    frame = mundi.provenance("pv.population", ["CSHH", "ZZ", "BR-SP", "BR"])
    for i in range(3):
        row = frame.iloc[i]
        assert row["ref"] is pd.NaT
        assert all(row[c] is pd.NA for c in frame.columns if c != "ref"), i
    assert frame["source_id"].iloc[3] == "src-a"


def test_duplicates_and_order_are_kept() -> None:
    frame = mundi.provenance("pv.population", ["AR", "BR", "AR"])
    assert frame.index.tolist() == ["AR", "BR", "AR"]
    assert frame["source_id"].tolist() == ["src-b", "src-a", "src-b"]


def test_no_ids_gives_an_empty_typed_frame() -> None:
    frame = mundi.provenance("pv.population", [])
    assert frame.empty and list(frame.columns) == list(_select.PROVENANCE_COLUMNS)
    assert frame["ref"].dtype == np.dtype("datetime64[s]")


def test_an_identity_column_reports_the_provider_that_holds_the_row() -> None:
    frame = mundi.provenance("name", ["BR", "BR-MUN:1", "ZZ"])
    assert frame["provider"].tolist()[:2] == ["mundi", "dtb"]
    assert frame["provider"].isna().tolist() == [False, False, True]


def test_bind_resolves_a_short_name() -> None:
    frame = mundi.provenance("population", ["AR"], bind={"population": "pv.population"})
    assert frame["source_id"].tolist() == ["src-b"]


@pytest.mark.parametrize("ids", ["BR", [1], [b"BR"], [None]])
def test_non_str_ids_raise_type_error(ids: Any) -> None:
    with pytest.raises(TypeError):
        mundi.provenance("pv.population", ids)


@pytest.mark.parametrize("col", [["pv.population"], ("pv.population",), None, 3])
def test_one_column_per_call(col: Any) -> None:
    with pytest.raises(TypeError, match="one column per call"):
        mundi.provenance(col, ["BR"])


def test_a_historic_column_without_year_and_a_region_column_with_it_raise() -> None:
    with pytest.raises(ValueError, match="year"):
        mundi.provenance("pv.total", ["BR"])
    with pytest.raises(ValueError):
        mundi.provenance("pv.population", ["BR"], year=2000)


def test_year_accepts_historic_columns_only() -> None:
    with pytest.raises(ValueError, match="historic columns only"):
        mundi.provenance("name", ["BR"], year=2000)


def test_a_scalar_year_gives_one_row_per_id() -> None:
    frame = mundi.provenance("pv.total", ["BR", "AR", "ZZ"], year=2001)
    assert frame.index.tolist() == ["BR", "AR", "ZZ"]
    assert frame.index.equals(mundi.select(["pv.total"], ["BR", "AR", "ZZ"], year=2001).index)
    assert frame["source_id"].tolist()[:2] == ["src-b", "src-a"]
    assert frame["method"].tolist() == ["estimated", "derived:sum_children", pd.NA]


def test_an_iterable_of_years_gives_the_grid_of_select() -> None:
    ids = ["AR", "BR", "AR"]
    frame = mundi.provenance("pv.total", ids, year=range(2000, 2003))
    expected = mundi.select(["pv.total"], ids, year=range(2000, 2003))
    assert frame.index.equals(expected.index)
    assert list(frame.index.names) == ["id", "year"]
    #                 AR: 2000 (no row), 2001 (derived), 2002 (no row)
    #                 BR: 2000 observed, 2001 estimated, 2002 (value is NULL)
    assert frame["method"].isna().tolist() == [
        True, False, True, False, False, True, True, False, True,
    ]  # fmt: skip
    assert frame["source_id"].iloc[4] == "src-b"
    assert frame["ref"].iloc[3] == pd.Timestamp("2020-01-01")
    assert frame["ref"].isna().tolist() == frame["method"].isna().tolist()
    # The value is missing exactly where the provenance is.
    assert expected["pv.total"].isna().tolist() == frame["method"].isna().tolist()


def test_a_one_shot_iterator_of_years_is_read_once() -> None:
    frame = mundi.provenance("pv.total", ["BR"], year=iter([2002, 2000, 2000]))
    assert frame.index.tolist() == [("BR", 2000), ("BR", 2002)]


def test_a_year_error_is_the_error_of_select() -> None:
    with pytest.raises(TypeError):
        mundi.provenance("pv.total", ["BR"], year="2000")  # pyright: ignore[reportArgumentType]
    with pytest.raises(ValueError):
        mundi.provenance("pv.total", ["BR"], year=[2000, None])  # pyright: ignore[reportArgumentType]


def test_no_years_gives_an_empty_grid() -> None:
    frame = mundi.provenance("pv.total", ["BR"], year=[])
    assert frame.empty and list(frame.columns) == list(_select.PROVENANCE_COLUMNS)
