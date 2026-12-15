"""Tests for ``Region``, ``RegionSet``, ``region()`` and ``regions()``."""

from __future__ import annotations

import copy
import datetime as dt
import pickle
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from mundi import _providers
from mundi._region import Region, RegionSet, region, regions
from mundi.errors import UnknownRegion
from tests.fixtures.reads import make_popx, make_world_spine

POPX_IDS = ["AR", "BR", "BR-NEW", "BR-OLD", "BR-RJ", "BR-SP"]
POPX_POPULATIONS = [10, 20, 30, 30, 5, None]  # the last row is NA in every column


@pytest.fixture(autouse=True)
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry(
        {
            "mundi": make_world_spine(tmp_path),
            "popx": make_popx(tmp_path, POPX_IDS, populations=POPX_POPULATIONS),
        }
    )
    yield
    _providers._set_registry(None)


# ------------------------------------------------------------------------ Region


def test_parent_of_a_country_is_the_world() -> None:
    """REQ-62: countries are default children of XX."""
    assert region("BR").parent is not None
    assert region("BR").parent.id == "XX"  # type: ignore[union-attr]
    assert region("BR").parent == region("XX")
    assert region("BR-SP").parent == region("BR")
    assert region("XX").parent is None


def test_identity_attributes() -> None:
    br = region("BR")
    assert br.id == "BR"
    assert br.name == "Brazil"
    assert br.type == "country"
    assert br.admin_level == 0
    assert br.long_code == "BRA"
    assert br.numeric_code == "076"
    assert br.parent_id == "XX"
    assert br.subtype is None
    assert region("BR-SP").subtype == "state"
    assert br.valid_to is None
    assert region("CSHH").valid_to == dt.date(1993, 1, 1)


def test_missing_values_are_none() -> None:
    assert region("XX").admin_level is None
    assert region("BR-SP")["popx.population"] is None
    assert region("BR-SP")["popx.label"] is None
    assert region("XSA")["popx.population"] is None  # no popx row at all


def test_getitem_returns_python_values() -> None:
    ar = region("AR")
    assert ar["popx.population"] == 10
    assert type(ar["popx.population"]) is int
    assert ar["popx.density"] == 0.0
    assert type(ar["popx.density"]) is float
    assert ar["popx.label"] == "n0"
    assert ar["popx.flag"] is True
    assert ar["popx.kind"] == "rural"
    assert ar["popx.since"] == dt.date(2000, 1, 1)
    assert ar["name"] == "Argentina"


def test_unknown_attribute_raises_attribute_error_so_hasattr_is_false() -> None:
    """F19: pandas probes attributes with hasattr; it must never raise anything else."""
    br = region("BR")
    assert hasattr(br, "shape") is False
    assert hasattr(br, "__array__") is False
    assert getattr(br, "nonexistent", "default") == "default"
    with pytest.raises(AttributeError):
        br.shape  # noqa: B018
    assert hasattr(br, "name") is True


def test_getitem_errors_follow_select() -> None:
    br = region("BR")
    with pytest.raises(KeyError):
        br["popx.nothing"]
    with pytest.raises(KeyError):
        br["nothing"]
    assert br["population"] == br["popx.population"]
    with pytest.raises(TypeError):
        br[3]  # type: ignore[index]
    with pytest.raises(TypeError):
        br[["name"]]  # type: ignore[index]


def test_unknown_region_and_bad_id_type() -> None:
    with pytest.raises(UnknownRegion, match="ZZ"):
        region("ZZ")
    with pytest.raises(UnknownRegion):
        region("br")
    for bad in (5, None, b"BR"):
        with pytest.raises(TypeError):
            region(bad)  # type: ignore[arg-type]


def test_interned_per_snapshot_and_equal_across_snapshots() -> None:
    first = region("BR")
    assert region("BR") is first
    assert Region("BR") is first
    _providers.close()
    second = region("BR")
    assert second == first
    assert hash(second) == hash(first)
    assert region("BR") is second


def test_regions_are_immutable() -> None:
    br = region("BR")
    with pytest.raises(AttributeError):
        br.id = "AR"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        br.name = "x"
    with pytest.raises(AttributeError):
        br.extra = 1
    with pytest.raises(AttributeError):
        del br.name


def test_pickle_and_copy_keep_equality() -> None:
    br = region("BR")
    assert pickle.loads(pickle.dumps(br)) == br
    assert pickle.loads(pickle.dumps(br)) is br
    assert copy.copy(br) is br
    assert copy.deepcopy(br) is br


def test_region_is_hashable_and_has_a_repr() -> None:
    assert {region("BR"): 1}[region("BR")] == 1
    assert region("BR") != region("AR")
    assert region("BR") != "BR"
    assert repr(region("BR")) == "Region('BR')"
    assert "name" in dir(region("BR"))


def test_children_default_sees_regions_valid_today() -> None:
    kids = region("BR").children()
    assert kids.ids == ("BR-NEW", "BR-RJ", "BR-SP")
    assert kids.relation == "default"


def test_children_valid_at_is_half_open() -> None:
    br = region("BR")
    assert br.children(valid_at=dt.date(2022, 12, 31)).ids == ("BR-OLD", "BR-RJ", "BR-SP")
    assert br.children(valid_at="2023-01-01").ids == ("BR-NEW", "BR-RJ", "BR-SP")
    assert region("XX").children(valid_at="1992-12-31").ids == ("AR", "BR", "CSHH", "XSA")
    assert region("XX").children(valid_at="1993-01-01").ids == ("AR", "BR", "XSA")


def test_children_of_a_leaf_and_of_an_unrelated_relation_are_empty() -> None:
    assert len(region("BR-SP").children()) == 0
    assert len(region("BR").children("continent")) == 0


def test_children_unknown_relation() -> None:
    with pytest.raises(ValueError, match="unknown relation"):
        region("BR").children("sovereignty")


# --------------------------------------------------------------------- RegionSet


def test_region_set_is_hashable_and_a_dict_key() -> None:
    a = RegionSet([region("AR"), region("BR")])
    b = RegionSet(["BR", "AR", "AR"])
    assert a == b
    assert hash(a) == hash(b)
    assert len(b) == 2
    table = {a: "south"}
    assert table[b] == "south"
    assert a != RegionSet(["AR"])
    assert a != {"AR", "BR"}


def test_region_set_key_survives_a_new_snapshot() -> None:
    key = RegionSet([region("AR")])
    table = {key: 1}
    _providers.close()
    assert table.get(RegionSet([region("AR")])) == 1


def test_region_set_iterates_regions_in_id_order() -> None:
    rs = RegionSet(["BR-SP", "AR", "BR"])
    assert [r.id for r in rs] == ["AR", "BR", "BR-SP"]
    assert all(isinstance(r, Region) for r in rs)
    assert rs.ids == ("AR", "BR", "BR-SP")


def test_region_set_rejects_unknown_ids_and_non_str() -> None:
    with pytest.raises(UnknownRegion, match="ZZ"):
        RegionSet(["BR", "ZZ"])
    with pytest.raises(TypeError):
        RegionSet([5])  # type: ignore[list-item]
    with pytest.raises(TypeError):
        RegionSet("BR")


def test_set_operations() -> None:
    a = RegionSet(["AR", "BR"])
    b = RegionSet(["BR", "BR-SP"])
    assert (a | b).ids == ("AR", "BR", "BR-SP")
    assert (a & b).ids == ("BR",)
    assert (a - b).ids == ("AR",)
    assert (a ^ b).ids == ("AR", "BR-SP")
    assert RegionSet(["AR"]) <= a
    assert RegionSet(["AR"]) < a
    assert not a < RegionSet(a.ids)
    assert a >= RegionSet(["AR"])
    assert a > RegionSet(["AR"])
    assert a.isdisjoint(RegionSet(["XX"]))
    assert region("AR") in a
    assert "AR" in a
    assert "XX" not in a
    assert 5 not in a
    with pytest.raises(TypeError):
        a | {"AR"}  # type: ignore[operator]


def test_region_set_is_immutable() -> None:
    rs = RegionSet(["AR"])
    with pytest.raises(AttributeError):
        rs.extra = 1
    with pytest.raises(AttributeError):
        rs._ids = ()
    assert not hasattr(rs, "add")


def test_empty_region_set() -> None:
    empty = RegionSet()
    assert len(empty) == 0
    assert not empty
    assert list(empty) == []
    assert empty.max("popx.population") is None
    assert empty.aggregate("popx.population") is None
    assert len(empty.to_dataframe(["popx.population"])) == 0


def test_to_dataframe_is_indexed_by_id_with_casts() -> None:
    rs = region("BR").children()
    df = rs.to_dataframe(["name", "popx.population"])
    assert list(df.index) == ["BR-NEW", "BR-RJ", "BR-SP"]
    assert df.index.name == "id"
    assert df["name"].tolist() == ["New BR", "Rio de Janeiro", "Sao Paulo"]
    assert df["popx.population"].dtype == pd.Int64Dtype()
    assert df["popx.population"].iloc[2] is pd.NA
    with pytest.raises(TypeError):
        rs.to_dataframe("name")  # type: ignore[arg-type]


def test_prefetch_serves_a_loop_without_queries(monkeypatch: pytest.MonkeyPatch) -> None:
    rs = region("BR").children().prefetch(["popx.population", "name"])
    calls: list[str] = []
    real = _providers.query

    def spy(provider: str, sql: str, params: Any = ()) -> Any:
        calls.append(sql)
        return real(provider, sql, params)

    monkeypatch.setattr(_providers, "query", spy)
    seen = {r.id: (r["popx.population"], r["name"]) for r in rs}
    assert seen == {
        "BR-NEW": (30, "New BR"),
        "BR-RJ": (5, "Rio de Janeiro"),
        "BR-SP": (None, "Sao Paulo"),
    }
    assert calls == []


def test_prefetch_returns_the_set_and_checks_columns() -> None:
    rs = RegionSet(["AR"])
    assert rs.prefetch([]) is rs
    with pytest.raises(KeyError):
        rs.prefetch(["popx.nothing"])
    with pytest.raises(TypeError):
        rs.prefetch("name")  # type: ignore[arg-type]


def test_max_and_min_return_regions() -> None:
    kids = region("XX").children().prefetch([])  # AR, BR, XSA
    assert kids.max("popx.population") == region("BR")
    assert kids.min("popx.population") == region("AR")
    assert RegionSet(["AR", "BR"]).max("name") == region("BR")


def test_max_and_min_break_ties_by_lowest_id_and_skip_na() -> None:
    tie = regions(["BR-OLD", "BR-NEW"])  # both 30
    assert tie.max("popx.population") == region("BR-NEW")
    assert tie.min("popx.population") == region("BR-NEW")
    with_na = regions(["BR-SP", "BR-RJ"])
    assert with_na.max("popx.population") == region("BR-RJ")
    assert with_na.min("popx.population") == region("BR-RJ")


def test_max_and_min_of_an_all_na_column_are_none() -> None:
    only_na = RegionSet(["BR-SP", "XX"])
    assert only_na.max("popx.population") is None
    assert only_na.min("popx.population") is None


def test_aggregate_sum() -> None:
    both = RegionSet(["AR", "BR"])
    assert both.aggregate("popx.population") == 30
    assert type(both.aggregate("popx.population")) is int
    assert both.aggregate("popx.density") == 0.5
    assert RegionSet(["BR-SP"]).aggregate("popx.population") is None
    assert region("BR").children().aggregate("popx.population") is None  # a member lacks a value
    assert region("BR").children().aggregate("popx.population", skipna=True) == 35


def test_aggregate_refuses_a_non_numeric_column() -> None:
    with pytest.raises(TypeError, match="string"):
        RegionSet(["AR"]).aggregate("popx.label")


def test_sum_over_an_overlay_raises() -> None:
    continent = region("XSA").children("continent")
    assert continent.ids == ("AR", "BR")
    assert continent.relation == "continent"
    with pytest.raises(ValueError, match="overlay"):
        continent.aggregate("popx.population")


def test_weighted_mean_over_an_overlay_works() -> None:
    continent = region("XSA").children("continent")
    mean = continent.aggregate("popx.density", weights="popx.population")
    assert mean == pytest.approx((0.0 * 10 + 0.5 * 20) / 30)
    assert RegionSet(["BR-SP"]).aggregate("popx.density", weights="popx.population") is None


def test_sum_over_a_partition_works_and_overlay_flag_survives_set_operations() -> None:
    assert region("BR").children().aggregate("popx.population", skipna=True) == 35
    continent = region("XSA").children("continent")
    mixed = continent | region("BR").children()
    assert mixed.relation is None
    with pytest.raises(ValueError, match="overlay"):
        mixed.aggregate("popx.population")
    assert (continent & continent).relation == "continent"


# ------------------------------------------------------------------- regions()


def test_regions_with_explicit_ids() -> None:
    rs = regions(["BR", "CSHH", "AR"])
    assert rs.ids == ("AR", "BR", "CSHH")  # an explicit id reaches a retired region (REQ-19)
    assert regions([]) == RegionSet()
    with pytest.raises(UnknownRegion, match="ZZ"):
        regions(["BR", "ZZ"])
    with pytest.raises(TypeError):
        regions([5])  # type: ignore[list-item]
    with pytest.raises(TypeError):
        regions("BR")


def test_regions_without_ids_lists_regions_valid_at_a_date() -> None:
    today = regions()
    assert "BR-NEW" in today.ids
    assert "BR-OLD" not in today.ids
    assert "CSHH" not in today.ids
    past = regions(valid_at="2022-12-31")
    assert "BR-OLD" in past.ids
    assert "BR-NEW" not in past.ids
    assert "CSHH" not in past.ids
    assert "CSHH" in regions(valid_at=dt.date(1992, 12, 31)).ids


def test_regions_with_ids_and_valid_at_is_refused() -> None:
    with pytest.raises(ValueError, match="valid_at"):
        regions(["BR"], valid_at="2022-12-31")
