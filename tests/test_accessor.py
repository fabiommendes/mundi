"""Tests for ``DataFrame.mundi`` (``mundi._accessor``; ADR 0010, RFC D5)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import mundi._accessor  # noqa: F401  (registers the accessor)
from mundi import _names, _providers, _resolve, _select
from mundi.errors import (
    AmbiguousColumn,
    ProviderNotInstalled,
    StrictNameError,
    UnknownRegion,
)
from tests.fixtures.names import make_column_provider, make_names_spine

WPP = {"BR": 215, "AR": 46}
IBGE = {"BR": 203, "AR": 0}
AREA = {"BR": 8, "AR": 3}


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    monkeypatch.delenv(_names.ENV_STRICT_NAMES, raising=False)
    _providers._set_registry(None)
    _names._clear_binds()
    yield
    _names._clear_binds()
    _providers._set_registry(None)


def install(tmp_path: Path, **providers: tuple[str, dict[str, int]]) -> None:
    """Spine plus one provider per keyword, each exporting ``(column, values)``."""
    registry = {"mundi": make_names_spine(tmp_path)}
    for provider, (column, values) in providers.items():
        registry[provider] = make_column_provider(tmp_path, provider, column, values)
    _providers._set_registry(registry)


def frame(ids: list[Any], **extra: list[Any]) -> pd.DataFrame:
    return pd.DataFrame({"x": list(range(len(ids))), **extra}, index=pd.Index(ids, name="rid"))


class SelectSpy:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[list[str], list[str]]] = []
        real = _select.select

        def spy(cols: Any, ids: Any, **kw: Any) -> pd.DataFrame:
            self.calls.append((list(cols), list(ids)))
            return real(cols, ids, **kw)

        monkeypatch.setattr(_select, "select", spy)


# ------------------------------------------------------------------------ reading


def test_one_column_is_a_series_aligned_to_the_index(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    df = frame(["AR", "BR"])
    out = df.mundi["population"]
    assert isinstance(out, pd.Series)
    assert out.name == "population"
    assert out.index.equals(df.index)
    assert out.index.name == "rid"
    assert out.tolist() == [46, 215]


def test_a_list_is_a_dataframe(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    out = frame(["AR", "BR"]).mundi[["population", "name"]]
    assert isinstance(out, pd.DataFrame)
    assert out.columns.tolist() == ["population", "name"]
    assert out.to_dict("list") == {"population": [46, 215], "name": ["Argentina", "Brazil"]}


def test_a_repeated_index_and_its_order_are_kept(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    df = frame(["BR", "AR", "BR", "BR"])
    out = df.mundi["population"]
    assert out.index.tolist() == ["BR", "AR", "BR", "BR"]
    assert out.tolist() == [215, 46, 215, 215]
    wide = df.mundi[..., ["population"]]
    assert wide.index.tolist() == ["BR", "AR", "BR", "BR"]
    assert wide["population"].tolist() == [215, 46, 215, 215]


def test_missing_ids_are_na_and_stay_pd_na(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    out = frame(["BR", "ZZ", "AR"]).mundi[["population", "name"]]
    assert out["population"].dtype == "Int64"
    assert out["population"].iloc[1] is pd.NA
    assert out["name"].iloc[1] is pd.NA
    assert out["population"].isna().tolist() == [False, True, False]


def test_columns_from_two_providers_in_one_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(tmp_path, wpp=("population", WPP), geo=("area", AREA))
    spy = SelectSpy(monkeypatch)
    out = frame(["AR", "BR"]).mundi[["wpp.population", "area"]]
    assert out.to_dict("list") == {"wpp.population": [46, 215], "area": [3, 8]}
    assert len(spy.calls) == 1


@pytest.mark.parametrize(
    "call",
    [
        lambda m: m["population"],
        lambda m: m[["population"]],
        lambda m: m[..., "population"],
        lambda m: m["population", ...],
        lambda m: m.select("population"),
        lambda m: m.select(["population"], bind={"population": "wpp.population"}),
    ],
)
def test_one_select_call_per_accessor_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, call: Any
) -> None:
    install(tmp_path, wpp=("population", WPP))
    spy = SelectSpy(monkeypatch)
    call(frame(["AR", "BR", "BR"]).mundi)
    assert spy.calls == [(["population"], ["AR", "BR", "BR"])]


def test_the_frame_itself_is_not_changed(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    df = frame(["BR"])
    df.mundi[..., "population"]
    assert df.columns.tolist() == ["x"]


# ------------------------------------------------------------------ names and bind


def test_an_ambiguous_short_name_raises(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP), ibgepop=("population", IBGE))
    with pytest.raises(AmbiguousColumn) as info:
        frame(["BR"]).mundi["population"]
    assert info.value.candidates == ["ibgepop.population", "wpp.population"]


def test_a_qualified_name_resolves_the_ambiguity(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP), ibgepop=("population", IBGE))
    assert frame(["BR"]).mundi["ibgepop.population"].tolist() == [203]


def test_process_bind_is_used(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP), ibgepop=("population", IBGE))
    _names.bind(population="wpp.population")
    assert frame(["BR"]).mundi["population"].tolist() == [215]


def test_per_call_bind_wins_and_is_only_for_that_call(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP), ibgepop=("population", IBGE))
    df = frame(["BR"])
    _names.bind(population="wpp.population")
    out = df.mundi.select("population", bind={"population": "ibgepop.population"})
    assert isinstance(out, pd.Series)
    assert out.tolist() == [203]
    assert df.mundi["population"].tolist() == [215]
    wide = df.mundi.select(["population"], bind={"population": "ibgepop.population"})
    assert isinstance(wide, pd.DataFrame)
    assert wide["population"].tolist() == [203]


def test_an_uninstalled_provider_raises(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    with pytest.raises(ProviderNotInstalled, match="mundi-data-worldbank") as info:
        frame(["BR"]).mundi["wdi.population"]
    assert info.value.distribution == "mundi-data-worldbank"


def test_strict_mode_refuses_short_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install(tmp_path, wpp=("population", WPP))
    monkeypatch.setenv(_names.ENV_STRICT_NAMES, "1")
    df = frame(["BR"])
    with pytest.raises(StrictNameError, match="wpp.population"):
        df.mundi["population"]
    assert df.mundi["wpp.population"].tolist() == [215]
    assert df.mundi.select("population", bind={"population": "wpp.population"}).tolist() == [215]
    assert df.mundi["name"].tolist() == ["Brazil"]


# --------------------------------------------------------------- appending, tuples


def test_ellipsis_first_appends_on_the_right(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    out = frame(["AR", "BR"]).mundi[..., ["population", "name"]]
    assert out.columns.tolist() == ["x", "population", "name"]
    assert out["x"].tolist() == [0, 1]
    assert out["population"].tolist() == [46, 215]
    assert out.index.name == "rid"


def test_ellipsis_last_prepends_on_the_left(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    out = frame(["AR", "BR"]).mundi[["population", "name"], ...]
    assert out.columns.tolist() == ["population", "name", "x"]
    assert out["population"].tolist() == [46, 215]


def test_a_single_name_with_ellipsis_returns_a_frame(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    out = frame(["BR"]).mundi[..., "population"]
    assert isinstance(out, pd.DataFrame)
    assert out.columns.tolist() == ["x", "population"]


def test_an_existing_column_name_is_refused(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    with pytest.raises(ValueError, match="population"):
        frame(["BR"], population=[1]).mundi[..., "population"]


@pytest.mark.parametrize(
    "key",
    [(), ("a",), ("a", "b"), (..., ...), (..., "a", "b"), ("a", ..., "b"), (["a"], ["b"])],
)
def test_any_other_tuple_is_an_index_error(tmp_path: Path, key: tuple[Any, ...]) -> None:
    install(tmp_path, wpp=("population", WPP))
    with pytest.raises(IndexError):
        frame(["BR"]).mundi[key]


@pytest.mark.parametrize("key", [1, None, {"a"}, ["population", 1]])
def test_bad_column_keys_are_type_errors(tmp_path: Path, key: Any) -> None:
    install(tmp_path, wpp=("population", WPP))
    with pytest.raises(TypeError):
        frame(["BR"]).mundi[key]


# ------------------------------------------------------------------ index and empty


@pytest.mark.parametrize("ids", [[1, 2], ["BR", None], ["BR", pd.NA], ["BR", 1.5]])
def test_non_str_index_values_are_type_errors(tmp_path: Path, ids: list[Any]) -> None:
    install(tmp_path, wpp=("population", WPP))
    with pytest.raises(TypeError):
        frame(ids).mundi["population"]


def test_the_default_range_index_is_a_type_error(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    with pytest.raises(TypeError):
        pd.DataFrame({"x": [1, 2]}).mundi["population"]


def test_an_empty_frame(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    df = pd.DataFrame({"x": []}, index=pd.Index([], dtype=object, name="rid"))
    series = df.mundi["population"]
    assert isinstance(series, pd.Series)
    assert len(series) == 0
    assert series.dtype == "Int64"
    wide = df.mundi[..., ["population", "name"]]
    assert wide.columns.tolist() == ["x", "population", "name"]
    assert len(wide) == 0


# ------------------------------------------------------------------------- code()


def test_code_maps_names_and_codes_to_ids_once_per_unique_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(tmp_path)
    calls: list[Any] = []
    real = _resolve.code

    def spy(query: Any) -> str:
        calls.append(query)
        return real(query)

    monkeypatch.setattr(_resolve, "code", spy)
    df = pd.DataFrame(
        {"country": ["Brazil", "Argentina", "Brazil", "BR", "Brazil"]},
        index=pd.Index(list("abcde"), name="k"),
    )
    out = df.mundi.code("country")
    assert out.tolist() == ["BR", "AR", "BR", "BR", "BR"]
    assert out.index.equals(df.index)
    assert out.name == "country"
    assert calls == ["Brazil", "Argentina", "BR"]


def test_code_keeps_na_and_accepts_numeric_codes(tmp_path: Path) -> None:
    install(tmp_path)
    df = pd.DataFrame({"c": pd.Series(["Brazil", None], dtype="string")})
    out = df.mundi.code("c")
    assert out.iloc[0] == "BR"
    assert out.iloc[1] is pd.NA
    numeric = pd.DataFrame({"n": [76, 32]}).mundi.code("n")
    assert numeric.tolist() == ["BR", "AR"]


def test_code_result_feeds_set_index_and_select(tmp_path: Path) -> None:
    install(tmp_path, wpp=("population", WPP))
    df = pd.DataFrame({"country": ["Argentina", "Brazil"], "v": [1, 2]})
    df = df.set_index(df.mundi.code("country").rename("id"))
    assert df.mundi["population"].tolist() == [46, 215]


def test_code_with_an_unknown_name_raises_the_code_error(tmp_path: Path) -> None:
    install(tmp_path)
    df = pd.DataFrame({"c": ["Brazil", "Atlantis"]})
    with pytest.raises(UnknownRegion, match="Atlantis"):
        df.mundi.code("c")


def test_code_of_an_empty_frame(tmp_path: Path) -> None:
    install(tmp_path)
    out = pd.DataFrame({"c": []}).mundi.code("c")
    assert len(out) == 0
