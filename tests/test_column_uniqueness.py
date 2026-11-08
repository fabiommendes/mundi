"""Discovery check: column names are unique per (provider, universe) (ADR 0009, F6)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from mundi_build.schema import ColumnSpec
from mundi_build.writer import TableInput

from mundi import _providers, _select
from mundi.errors import ProviderDisabled
from tests.fixtures.providers import make_provider
from tests.fixtures.reads import SPINE_VERSION, make_world_spine, typed_table

KEY = ColumnSpec("id", "string", nullable=False)
YEAR = ColumnSpec("year", "Int64", nullable=False)


@pytest.fixture(autouse=True)
def _clean_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry(None)
    yield
    _providers._set_registry(None)


def region_table(name: str, column: str = "pop") -> TableInput:
    return typed_table(name, (KEY, ColumnSpec(column, "Int64")), {"id": ["BR"], column: [1]})


def historic_table(name: str, column: str = "pop") -> TableInput:
    return typed_table(
        name,
        (KEY, YEAR, ColumnSpec(column, "Int64")),
        {"id": ["BR"], "year": [2000], column: [1]},
        universe="historic",
        primary_key=("id", "year"),
    )


def reasons() -> dict[str, str | None]:
    return {p.provider: p.disabled_reason for p in _providers.providers()}


def test_two_tables_of_one_universe_with_the_same_column_disable_the_provider(
    tmp_path: Path,
) -> None:
    path = make_provider(
        tmp_path,
        "dup",
        data_version=SPINE_VERSION,
        tables=[region_table("a"), region_table("b")],
    )
    ok = make_provider(tmp_path, "fine", data_version=SPINE_VERSION, tables=[region_table("a")])
    _providers._set_registry({"dup": path, "fine": ok})
    found = reasons()
    assert found["fine"] is None
    reason = found["dup"]
    assert reason is not None
    assert "'pop'" in reason
    assert "a, b" in reason
    assert "region universe" in reason
    with pytest.raises(ProviderDisabled, match="'pop'"):
        _select.select(["dup.pop"], ["BR"])
    assert _select.select(["fine.pop"], ["BR"]).iloc[0, 0] == 1


def test_a_region_table_and_a_historic_table_may_share_a_column(tmp_path: Path) -> None:
    """WPP in M2 ships a current population and a wide historic table (ADR 0013)."""
    path = make_provider(
        tmp_path,
        "wppx",
        data_version=SPINE_VERSION,
        tables=[region_table("popcur"), historic_table("pophist")],
    )
    _providers._set_registry({"wppx": path})
    assert reasons() == {"wppx": None}


def test_two_historic_tables_with_the_same_column_disable_the_provider(tmp_path: Path) -> None:
    path = make_provider(
        tmp_path,
        "hh",
        data_version=SPINE_VERSION,
        tables=[historic_table("h1"), historic_table("h2")],
    )
    _providers._set_registry({"hh": path})
    reason = reasons()["hh"]
    assert reason is not None
    assert "historic universe" in reason


def test_key_columns_are_not_data_columns(tmp_path: Path) -> None:
    path = make_provider(
        tmp_path,
        "keys",
        data_version=SPINE_VERSION,
        tables=[
            region_table("a", "x"),
            region_table("b", "y"),
            historic_table("c", "z"),
            historic_table("d", "w"),
        ],
    )
    _providers._set_registry({"keys": path})
    assert reasons() == {"keys": None}


def test_the_spine_is_never_disabled_by_this_check(tmp_path: Path) -> None:
    spine = make_provider(
        tmp_path,
        "mundi",
        data_version=SPINE_VERSION,
        tables=[region_table("a"), region_table("b")],
    )
    _providers._set_registry({"mundi": spine})
    assert reasons() == {"mundi": None}


def test_region_and_relation_tables_are_not_data_tables(tmp_path: Path) -> None:
    _providers._set_registry({"mundi": make_world_spine(tmp_path)})
    assert reasons() == {"mundi": None}
    assert _providers.is_data_table("pop")
    assert not _providers.is_data_table("region")
    assert not _providers.is_data_table("region_m2m")
    assert not _providers.is_data_table("_mundi_aliases")
