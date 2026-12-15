"""``RegionSet.aggregate`` refuses a sum over members where one lies inside another (REQ-33)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from mundi_build.schema import ColumnSpec

from mundi import _providers, _select
from mundi._region import RegionSet, region, regions
from mundi.errors import OverlayAggregationError
from tests.fixtures.providers import make_provider
from tests.fixtures.reads import (
    SPINE_VERSION,
    full_region_table,
    make_world_spine,
    relation_table,
    typed_table,
)

MUNICIPALITIES = ["BR-MUN:1000001", "BR-MUN:1000002"]
ALL_IDS = ["XX", "XSA", "BR", "AR", "BR-SP", "BR-RJ", "BR-NEW", *MUNICIPALITIES]


@pytest.fixture(autouse=True)
def _world(tmp_path: Path) -> Iterator[None]:
    """The spine, a provider ``dtb`` with two municipalities of ``BR-SP``, and ``popx``."""
    mun_rows = [
        (i, f"M{i}", "subdivision", "BR", "BR", 2, None, None, None, None, None)
        for i in MUNICIPALITIES
    ]
    dtb = make_provider(
        tmp_path,
        "dtb",
        data_version=SPINE_VERSION,
        tables=[
            full_region_table(mun_rows),
            relation_table([(m, "BR-SP", "default") for m in MUNICIPALITIES]),
        ],
    )
    population = typed_table(
        "pop",
        (ColumnSpec("id", "string", nullable=False), ColumnSpec("population", "Int64")),
        {"id": ALL_IDS, "population": list(range(1, len(ALL_IDS) + 1))},
    )
    series = typed_table(
        "series",
        (
            ColumnSpec("id", "string", nullable=False),
            ColumnSpec("year", "Int64", nullable=False),
            ColumnSpec("total", "Int64"),
        ),
        {"id": ["BR", "BR-SP", "AR"], "year": [2000, 2000, 2000], "total": [10, 4, 5]},
        universe="historic",
        primary_key=("id", "year"),
    )
    popx = make_provider(tmp_path, "popx", data_version=SPINE_VERSION, tables=[population, series])
    _providers._set_registry({"mundi": make_world_spine(tmp_path), "dtb": dtb, "popx": popx})
    yield
    _providers._set_registry(None)


def test_a_parent_and_its_child_cannot_be_summed() -> None:
    with pytest.raises(OverlayAggregationError, match=r"'BR-RJ' lies inside 'BR'") as raised:
        RegionSet(["BR", "BR-SP", "BR-RJ"]).aggregate("popx.population")
    assert "admin_level=" in str(raised.value)


def test_the_world_and_a_state_cannot_be_summed() -> None:
    """XX is not the direct parent of a state: the check follows ancestors at any depth."""
    with pytest.raises(OverlayAggregationError, match=r"'BR-SP' lies inside 'XX'"):
        RegionSet(["XX", "BR-SP"]).aggregate("popx.population")


def test_a_municipality_of_another_provider_inside_a_country_cannot_be_summed() -> None:
    with pytest.raises(OverlayAggregationError, match=r"'BR-MUN:1000001' lies inside 'BR'"):
        RegionSet(["BR", MUNICIPALITIES[0]]).aggregate("popx.population")


def test_a_country_with_its_states_is_refused() -> None:
    with pytest.raises(OverlayAggregationError):
        regions(country="BR").aggregate("popx.population")


def test_the_pair_shown_is_the_same_on_every_run() -> None:
    members = RegionSet(["BR", "BR-SP", "BR-RJ", "XX"])
    messages = {_message(members) for _ in range(3)}
    assert len(messages) == 1


def _message(members: RegionSet) -> str:
    with pytest.raises(OverlayAggregationError) as raised:
        members.aggregate("popx.population")
    return str(raised.value)


def test_it_refuses_with_year_and_does_not_consume_a_one_shot_iterator() -> None:
    years = iter([2000])
    with pytest.raises(OverlayAggregationError):
        RegionSet(["BR", "BR-SP"]).aggregate("popx.total", year=years)
    assert list(years) == [2000]
    with pytest.raises(OverlayAggregationError):
        RegionSet(["BR", "BR-SP"]).aggregate("popx.total", year=range(2000, 2002))


def test_a_set_of_one_level_is_summed_with_and_without_year() -> None:
    assert RegionSet(["BR-SP", "BR-RJ", "AR"]).aggregate("popx.population") == 5 + 6 + 4
    assert RegionSet(["BR-SP", "AR"]).aggregate("popx.total", year=2000) == 9
    assert RegionSet(["BR-SP", "AR"]).aggregate("popx.total", year=iter([2000])).tolist() == [9]


def test_a_subset_of_a_partition_and_a_sibling_branch_are_summed() -> None:
    assert (region("BR").children() - RegionSet(["BR-SP"])).aggregate("popx.population") == 13
    assert RegionSet(["AR", "BR-SP"]).aggregate("popx.population") == 4 + 5


def test_overlay_relations_do_not_count_as_nesting() -> None:
    """BR is in the continent XSA through an overlay: that is not a nested member."""
    assert RegionSet(["BR", "XSA"]).aggregate("popx.population") == 3 + 2


def test_a_weighted_mean_stays_allowed_over_nested_members() -> None:
    mean = RegionSet(["BR", "BR-SP"]).aggregate("popx.population", weights="popx.population")
    assert mean is not None


def test_the_overlay_check_still_comes_first() -> None:
    with pytest.raises(OverlayAggregationError, match="overlay relation 'continent'"):
        region("XSA").children("continent").aggregate("popx.population")


def test_find_nested_ignores_sets_of_fewer_than_two_regions() -> None:
    assert _select.find_nested([]) is None
    assert _select.find_nested(["BR"]) is None
    assert _select.find_nested(["BR", "BR"]) is None
