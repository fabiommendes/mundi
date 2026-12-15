"""Tests for ``mundi._select.select``: casts, NA, order, ids, columns, universes."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from mundi_build.schema import ColumnSpec

from mundi import _providers, _select
from mundi.errors import ProviderDisabled, ProviderNotInstalled
from tests.fixtures.providers import make_provider, value_table
from tests.fixtures.reads import (
    SPINE_VERSION,
    make_popx,
    make_world_spine,
    typed_table,
)

IDS = [f"BR-MUN:{1100015 + 17 * i:07d}" for i in range(40)]


@pytest.fixture(autouse=True)
def _clean_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry(None)
    yield
    _providers._set_registry(None)


@pytest.fixture
def world(tmp_path: Path) -> Path:
    """Spine plus ``popx`` over ``IDS`` installed; returns the directory."""
    _providers._set_registry(
        {
            "mundi": make_world_spine(tmp_path),
            "popx": make_popx(tmp_path, IDS),
        }
    )
    return tmp_path


def sel(cols: list[str], ids: Any) -> pd.DataFrame:
    return _select.select(cols, ids)


# ------------------------------------------------------------------------ dtypes


def test_every_dtype_is_cast_to_the_schema_dtype(world: Path) -> None:
    df = sel(
        [
            "popx.population",
            "popx.density",
            "popx.label",
            "popx.flag",
            "popx.kind",
            "popx.since",
        ],
        IDS[:3],
    )
    assert df["popx.population"].dtype == pd.Int64Dtype()
    assert df["popx.density"].dtype == pd.Float64Dtype()
    assert df["popx.label"].dtype == _select.STRING_DTYPE
    assert df["popx.flag"].dtype == pd.BooleanDtype()
    assert df["popx.kind"].dtype == pd.CategoricalDtype(["urban", "rural"], ordered=False)
    assert df["popx.since"].dtype == np.dtype("datetime64[s]")
    assert df.iloc[1].tolist()[0] == 1
    assert df["popx.since"].iloc[0] == pd.Timestamp("2000-01-01")


def test_string_dtype_is_the_python_na_flavour_on_every_pandas() -> None:
    dtype = _select.STRING_DTYPE
    assert isinstance(dtype, pd.StringDtype)
    assert dtype.storage == "python"
    assert dtype.na_value is pd.NA


def test_the_missing_marker_per_dtype(world: Path) -> None:
    """The last popx row is NA in every column; an unknown id is NA too (ADR 0010).

    ``pd.NA`` everywhere except where pandas has no such marker: NaN in a category column
    and ``NaT`` in a date column. ``isna()`` holds for every dtype.
    """
    cols = ["popx.population", "popx.density", "popx.label", "popx.flag"]
    df = sel([*cols, "popx.kind", "popx.since"], [IDS[-1], "BR-MUN:9999999"])
    for col in cols:
        assert df[col].iloc[0] is pd.NA, col
        assert df[col].iloc[1] is pd.NA, col
    for value in df["popx.kind"]:
        assert isinstance(value, float) and np.isnan(value)
        assert value is not pd.NA
    for value in df["popx.since"]:
        assert value is pd.NaT
    assert df.isna().all().all()
    assert df["popx.label"].dtype == _select.STRING_DTYPE


def test_the_missing_marker_of_a_category_identity_column(world: Path) -> None:
    df = sel(["subtype", "valid_to"], ["XX", "BR-SP"])
    assert df["subtype"].iloc[0] is not pd.NA
    assert bool(df["subtype"].isna().iloc[0]) and not bool(df["subtype"].isna().iloc[1])
    assert df["valid_to"].iloc[1] is pd.NaT


def test_string_column_na_is_not_nan_even_when_every_value_is_missing(world: Path) -> None:
    df = sel(["popx.label"], ["nope", "nope2"])
    assert df["popx.label"].dtype == _select.STRING_DTYPE
    assert all(v is pd.NA for v in df["popx.label"])


def test_dtype_map_equals_the_build_schema() -> None:
    for dtype in ("Int64", "Float64", "string", "boolean", "date", "wkb"):
        spec = ColumnSpec("c", dtype)
        assert _select.pandas_dtype(dtype) == spec.pandas_dtype(), dtype
    spec = ColumnSpec("c", "category", levels=("b", "a"))
    assert _select.pandas_dtype("category", ("b", "a")) == spec.pandas_dtype()


def test_identity_columns_cast(world: Path) -> None:
    df = sel(["name", "type", "admin_level", "valid_to", "numeric_code"], ["BR", "CSHH", "XX"])
    assert df["name"].dtype == _select.STRING_DTYPE
    assert str(df["type"].dtype) == "category"
    assert df["admin_level"].dtype == pd.Int64Dtype()
    assert df["valid_to"].dtype == np.dtype("datetime64[s]")
    assert df["name"].tolist() == ["Brazil", "Czechoslovakia", "World"]
    assert df["valid_to"].iloc[1] == pd.Timestamp("1993-01-01")
    assert df["admin_level"].iloc[2] is pd.NA
    assert df["numeric_code"].iloc[0] == "076"


# ------------------------------------------------------------------ order and ids


def test_result_follows_input_order_keeps_duplicates_and_marks_unknown(world: Path) -> None:
    ids = [IDS[5], "BR-MUN:9999999", IDS[5], IDS[0]]
    df = sel(["popx.population"], ids)
    assert list(df.index) == ids
    assert df.index.name == "id"
    assert df.iloc[0, 0] == 5
    assert df.iloc[2, 0] == 5
    assert df.iloc[3, 0] == 0
    assert df.iloc[1, 0] is pd.NA


def test_empty_ids_give_an_empty_frame_with_typed_columns(world: Path) -> None:
    df = sel(["popx.population", "popx.label", "popx.since", "name"], [])
    assert len(df) == 0
    assert df["popx.population"].dtype == pd.Int64Dtype()
    assert df["popx.label"].dtype == _select.STRING_DTYPE
    assert df["popx.since"].dtype == np.dtype("datetime64[s]")
    assert df["name"].dtype == _select.STRING_DTYPE


def test_empty_cols_give_an_index_only_frame(world: Path) -> None:
    df = sel([], ["BR", "AR"])
    assert list(df.index) == ["BR", "AR"]
    assert df.shape == (2, 0)


def test_duplicate_columns_are_kept(world: Path) -> None:
    df = sel(["popx.population", "popx.population"], IDS[:2])
    assert df.shape == (2, 2)


@pytest.mark.parametrize(
    "bad",
    [[5300108], [np.int64(1)], [None], [b"BR"], [float("nan")], ["BR", 1], [("BR",)]],
)
def test_non_str_ids_raise_type_error(world: Path, bad: list[Any]) -> None:
    with pytest.raises(TypeError):
        sel(["popx.population"], bad)


def test_a_bare_str_is_not_a_sequence_of_ids(world: Path) -> None:
    with pytest.raises(TypeError):
        sel(["popx.population"], "BR")
    with pytest.raises(TypeError):
        sel(["popx.population"], b"BR")
    with pytest.raises(TypeError):
        sel(["popx.population"], 5)


def test_numpy_str_and_pandas_index_of_str_are_accepted(world: Path) -> None:
    assert sel(["popx.population"], [np.str_(IDS[1])]).iloc[0, 0] == 1
    assert list(sel(["popx.population"], pd.Index(IDS[:3])).iloc[:, 0]) == [0, 1, 2]
    assert list(sel(["popx.population"], np.array(IDS[:3])).iloc[:, 0]) == [0, 1, 2]
    assert list(sel(["popx.population"], pd.Series(IDS[:3])).iloc[:, 0]) == [0, 1, 2]
    assert list(sel(["popx.population"], tuple(IDS[:2])).iloc[:, 0]) == [0, 1]


@pytest.mark.parametrize(
    "hostile",
    ['x"y', "x'y", "a\\b", "a\x00b", "Z" * 100_000, "BR-MUN:530010̈", "'; DROP TABLE pop;--"],
)
def test_hostile_strings_give_one_na_row(world: Path, hostile: str) -> None:
    df = sel(["popx.population"], [hostile])
    assert len(df) == 1
    assert df.iloc[0, 0] is pd.NA


def test_nul_in_an_id_does_not_match_its_prefix(world: Path) -> None:
    """json_each may cut a string at NUL; the match is made on the id the row returns."""
    df = sel(["popx.population"], [IDS[3] + "\x00tail", IDS[3]])
    assert df.iloc[0, 0] is pd.NA
    assert df.iloc[1, 0] == 3


def test_lower_case_id_is_not_an_id(world: Path) -> None:
    df = sel(["name"], ["br"])
    assert df.iloc[0, 0] is pd.NA


def test_more_ids_than_sqlite_bound_variables(world: Path) -> None:
    big = [IDS[i % len(IDS)] for i in range(100_000)]
    df = sel(["popx.population"], big)
    assert len(df) == 100_000
    assert df.iloc[7, 0] == 7


def test_json_each_with_50k_ids_and_int_ids_raise(world: Path) -> None:
    ids = [f"BR-MUN:{i:07d}" for i in range(50_000)]
    assert len(sel(["popx.population"], ids)) == 50_000
    with pytest.raises(TypeError):
        sel(["popx.population"], [*ids, 3550308])


def test_raw_sqlite_would_match_nothing_for_int_ids(world: Path) -> None:
    """Why the TypeError exists: the same statement silently finds no rows for ints."""
    rows = _providers.query(
        "popx",
        'SELECT "id" FROM "pop" WHERE "id" IN (SELECT value FROM json_each(?))',
        (json.dumps([0, 1]),),
    )
    assert rows == []


# --------------------------------------------------------------------- columns


def test_one_statement_per_provider_table(world: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str]] = []
    real = _providers.query

    def spy(provider: str, sql: str, params: Any = ()) -> Any:
        calls.append((provider, sql))
        return real(provider, sql, params)

    monkeypatch.setattr(_providers, "query", spy)
    sel(["popx.population", "popx.label", "popx.density"], IDS)
    selects = [c for c in calls if "json_each" in c[1]]
    assert len(selects) == 1
    assert selects[0][0] == "popx"
    calls.clear()
    sel(["popx.population", "name", "type"], IDS)
    by_provider = sorted(p for p, sql in calls if "json_each" in sql)
    assert by_provider == ["mundi", "popx"]


def test_unknown_column_of_an_installed_provider(world: Path) -> None:
    with pytest.raises(KeyError, match="popx"):
        sel(["popx.nothing"], ["BR"])


def test_provider_that_is_not_installed(world: Path) -> None:
    with pytest.raises(ProviderNotInstalled, match="wdi"):
        sel(["wdi.population"], ["BR"])


def test_a_unique_short_name_resolves(world: Path) -> None:
    assert sel(["population"], ["BR"]).equals(
        sel(["popx.population"], ["BR"]).set_axis(["population"], axis=1)
    )


def test_column_name_must_be_str(world: Path) -> None:
    with pytest.raises(TypeError):
        sel([3], ["BR"])  # type: ignore[list-item]
    with pytest.raises(TypeError):
        _select.select("popx.population", ["BR"])


def test_disabled_provider_raises_with_the_reason(tmp_path: Path) -> None:
    spine = make_world_spine(tmp_path)
    broken = make_popx(tmp_path, IDS, provider="bad")
    _providers._set_registry({"mundi": spine, "bad": broken})
    _providers._get_snapshot()["bad"].disable("for the test")
    with pytest.raises(ProviderDisabled, match="for the test"):
        sel(["bad.population"], ["BR"])


def test_identity_column_without_the_spine(tmp_path: Path) -> None:
    _providers._set_registry({"popx": make_popx(tmp_path, IDS)})
    with pytest.raises(ProviderNotInstalled):
        sel(["name"], ["BR"])


def test_historic_column_without_year_raises(tmp_path: Path) -> None:
    hist = typed_table(
        "pophist",
        (
            ColumnSpec("id", "string", nullable=False),
            ColumnSpec("year", "Int64", nullable=False),
            ColumnSpec("deaths", "Int64"),
        ),
        {"id": ["BR", "BR"], "year": [2000, 2010], "deaths": [1, 2]},
        universe="historic",
        primary_key=("id", "year"),
    )
    path = make_provider(tmp_path, "histx", data_version=SPINE_VERSION, tables=[hist])
    _providers._set_registry({"histx": path})
    with pytest.raises(ValueError, match="pass year= to read historic column histx.deaths"):
        sel(["histx.deaths"], ["BR"])


def test_same_column_in_region_and_historic_tables_reads_the_region_one(tmp_path: Path) -> None:
    """WPP in M2: a current population plus a wide historic table, both with ``pop``."""
    cols = (ColumnSpec("id", "string", nullable=False), ColumnSpec("pop", "Int64"))
    current = typed_table("popcur", cols, {"id": ["BR", "AR"], "pop": [3, 4]})
    hist = typed_table(
        "pophist",
        (*cols[:1], ColumnSpec("year", "Int64", nullable=False), cols[1]),
        {"id": ["BR", "BR"], "year": [2000, 2010], "pop": [1, 2]},
        universe="historic",
        primary_key=("id", "year"),
    )
    path = make_provider(tmp_path, "wppx", data_version=SPINE_VERSION, tables=[hist, current])
    _providers._set_registry({"wppx": path})
    assert not _providers.providers()[0].disabled_reason
    assert sel(["wppx.pop"], ["AR", "BR"])["wppx.pop"].tolist() == [4, 3]


def test_a_value_table_from_the_shared_fixture_reads(tmp_path: Path) -> None:
    path = make_provider(tmp_path, "vt", data_version=SPINE_VERSION, tables=[value_table("t")])
    _providers._set_registry({"vt": path})
    assert sel(["vt.value"], ["B", "A", "Z"])["vt.value"].tolist()[:2] == [2, 1]


def test_columns_of_several_providers_in_one_call(tmp_path: Path) -> None:
    ids = ["BR", "AR"]
    _providers._set_registry(
        {
            "mundi": make_world_spine(tmp_path),
            "popx": make_popx(tmp_path, ids),
            "popy": make_popx(tmp_path, ids, provider="popy", populations=[10, 20]),
        }
    )
    df = sel(["popx.population", "popy.population", "name"], ["AR", "BR"])
    assert df["popx.population"].iloc[0] is pd.NA  # the last row of each popx is NA
    assert df["popx.population"].iloc[1] == 0
    assert df["popy.population"].iloc[0] is pd.NA
    assert df["popy.population"].iloc[1] == 10
    assert df["name"].tolist() == ["Argentina", "Brazil"]


def test_regions_defined_by_a_package_are_read_by_identity_name(tmp_path: Path) -> None:
    from tests.fixtures.reads import full_region_table

    rows = [
        ("BR-MUN:5300108", "Brasilia", "subdivision", "BR", "BR", 2, None, None, None, None, None)
    ]
    package = make_provider(
        tmp_path, "dtb", data_version=SPINE_VERSION, tables=[full_region_table(rows)]
    )
    _providers._set_registry({"mundi": make_world_spine(tmp_path), "dtb": package})
    df = sel(["name", "admin_level", "type"], ["BR-MUN:5300108", "BR"])
    assert df["name"].tolist() == ["Brasilia", "Brazil"]
    assert df["admin_level"].tolist() == [2, 0]
    assert [str(t) for t in df["type"]] == ["subdivision", "country"]


# ---------------------------------------------------------------- snapshot rules


def test_a_rebuild_under_the_snapshot_keeps_old_values_until_close(tmp_path: Path) -> None:
    _providers._set_registry({"popx": make_popx(tmp_path, IDS)})
    assert sel(["popx.population"], [IDS[7]]).iloc[0, 0] == 7
    make_popx(tmp_path, IDS, populations=[99] * len(IDS))
    assert sel(["popx.population"], [IDS[7]]).iloc[0, 0] == 7
    _providers.close()
    assert sel(["popx.population"], [IDS[7]]).iloc[0, 0] == 99


def test_select_reaches_retired_regions_without_a_validity_filter(world: Path) -> None:
    assert sel(["name"], ["CSHH", "BR-OLD"])["name"].tolist() == ["Czechoslovakia", "Old BR"]


# ------------------------------------------------------------------- validity


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (dt.date(2024, 5, 6), dt.date(2024, 5, 6)),
        (dt.datetime(2024, 5, 6, 10, 30), dt.date(2024, 5, 6)),
        ("2022-12-31", dt.date(2022, 12, 31)),
    ],
)
def test_as_date(given: Any, expected: dt.date) -> None:
    assert _select.as_date(given) == expected


def test_as_date_default_is_today_and_rejects_junk() -> None:
    assert _select.as_date(None) == _select.today()
    with pytest.raises(ValueError, match="valid_at"):
        _select.as_date("31/12/2022")
    with pytest.raises(TypeError):
        _select.as_date(2022)  # type: ignore[arg-type]


def test_validity_is_half_open(world: Path) -> None:
    last_day = dt.date(2022, 12, 31)
    cutoff = dt.date(2023, 1, 1)
    assert "BR-OLD" in _select.valid_ids(None, last_day)
    assert "BR-OLD" not in _select.valid_ids(None, cutoff)
    assert "BR-NEW" not in _select.valid_ids(None, last_day)
    assert "BR-NEW" in _select.valid_ids(None, cutoff)
    assert "CSHH" in _select.valid_ids(None, dt.date(1992, 12, 31))
    assert "CSHH" not in _select.valid_ids(None, dt.date(1993, 1, 1))


def test_default_validity_is_today(world: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_select, "today", lambda: dt.date(2022, 6, 1))
    assert "BR-OLD" in _select.valid_ids(None, _select.as_date(None))
    monkeypatch.setattr(_select, "today", lambda: dt.date(2030, 6, 1))
    assert "BR-OLD" not in _select.valid_ids(None, _select.as_date(None))


def test_region_tables_without_validity_columns_are_always_valid(tmp_path: Path) -> None:
    from tests.fixtures.providers import make_spine

    _providers._set_registry(
        {"mundi": make_spine(tmp_path, version=SPINE_VERSION, region_ids=["XX", "BR"])}
    )
    assert _select.valid_ids(None, dt.date(2000, 1, 1)) == ["BR", "XX"]
