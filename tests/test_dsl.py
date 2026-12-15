"""Tests for the filter DSL, ``regions()`` and ``countries()`` (ADR 0009, ADR 0010, REQ-62)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from mundi import _dsl, _names, _providers, _select
from mundi._region import countries, region, regions
from mundi.errors import (
    AmbiguousColumn,
    ProviderNotInstalled,
    UnknownColumn,
    UnknownRegion,
)
from tests.fixtures.names import COUNTRIES, make_column_provider, make_names_spine
from tests.fixtures.reads import make_popx

POP = {"BR": 215, "AR": 46, "BE": 11, "ZA": 60}
ALL_COUNTRIES = sorted(COUNTRIES)


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    monkeypatch.delenv(_names.ENV_STRICT_NAMES, raising=False)
    _providers._set_registry(None)
    _names._clear_binds()
    yield
    _names._clear_binds()
    _providers._set_registry(None)


@pytest.fixture
def world(tmp_path: Path) -> Path:
    """Spine, ``wpp`` (population of four countries) and ``popx`` (every dtype)."""
    _providers._set_registry(
        {
            "mundi": make_names_spine(tmp_path),
            "wpp": make_column_provider(tmp_path, "wpp", "population", POP),
            "popx": make_popx(tmp_path, ["AR", "BE", "BR", "ZA"]),
        }
    )
    return tmp_path


def ids(**kw: Any) -> list[str]:
    return list(regions(**kw).ids)


# --------------------------------------------------------------------- parse_key


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("wpp__population", ("wpp.population", "eq")),
        ("wpp__population__gt", ("wpp.population", "gt")),
        ("wpp__population__isnull", ("wpp.population", "isnull")),
        ("wpp.population", ("wpp.population", "eq")),
        ("wpp.population__in", ("wpp.population", "in")),
        ("population", ("population", "eq")),
        ("population__le", ("population", "le")),
        ("type", ("type", "eq")),
        ("name__in", ("name", "in")),
        ("eq", ("eq", "eq")),
        ("dtb__ne", ("dtb", "ne")),
    ],
)
def test_parse_key(key: str, expected: tuple[str, str]) -> None:
    assert _dsl.parse_key(key) == expected


@pytest.mark.parametrize(
    "key",
    ["", "__", "a__b__c", "a__b__gt__lt", "a.b.c", "a.b__c__gt", ".x", "x.", "x.__gt", "a____b"],
)
def test_parse_key_rejects_malformed_keys(key: str) -> None:
    with pytest.raises(ValueError, match="malformed"):
        _dsl.parse_key(key)


def test_chaining_operators_is_an_error(world: Path) -> None:
    with pytest.raises(ValueError, match="malformed"):
        regions(wpp__population__gt__lt=1)


# ------------------------------------------------------------------- operators


def test_operators_on_a_numeric_column(world: Path) -> None:
    assert ids(wpp__population=46) == ["AR"]
    assert ids(wpp__population__eq=46) == ["AR"]
    assert ids(wpp__population__ne=46) == ["BE", "BR", "ZA"]
    assert ids(wpp__population__gt=60) == ["BR"]
    assert ids(wpp__population__ge=60) == ["BR", "ZA"]
    assert ids(wpp__population__lt=46) == ["BE"]
    assert ids(wpp__population__le=46) == ["AR", "BE"]
    assert ids(wpp__population__in=[11, 215, 999]) == ["BE", "BR"]
    assert ids(wpp__population__in=()) == []
    assert ids(wpp__population__in={11}) == ["BE"]
    assert ids(wpp__population__gt=45.5, wpp__population__lt=60.5) == ["AR", "ZA"]


def test_the_dict_form_is_equivalent(world: Path) -> None:
    assert ids(**{"wpp.population__gt": 50}) == ["BR", "ZA"]
    assert ids(**{"wpp.population": 46}) == ["AR"]
    assert ids(**{"wpp.population__in": [11, 46]}) == ["AR", "BE"]


def test_numpy_scalars_are_accepted(world: Path) -> None:
    assert ids(wpp__population__gt=np.int64(100)) == ["BR"]
    assert ids(wpp__population__in=np.array([11, 46])) == ["AR", "BE"]


def test_missing_values_match_only_isnull(world: Path) -> None:
    # popx rows are 0..3 for AR, BE, BR, ZA and every column is NA on the last row (ZA)
    assert ids(popx__population__ne=0) == ["BE", "BR"]
    assert ids(popx__population__lt=100) == ["AR", "BE", "BR"]
    assert ids(popx__population__isnull=True) == sorted(set(ids()) - {"AR", "BE", "BR"})
    assert ids(popx__population__isnull=False) == ["AR", "BE", "BR"]


def test_isnull_includes_the_regions_a_provider_has_no_row_for(world: Path) -> None:
    missing = ids(wpp__population__isnull=True)
    assert "XX" in missing
    assert "BR" not in missing
    assert ids(wpp__population__isnull=True, type="country") == []
    assert ids(wpp__population__isnull=False, type="country") == ALL_COUNTRIES


def test_every_dtype_can_be_filtered(world: Path) -> None:
    assert ids(popx__density__gt=0.4) == ["BE", "BR"]
    assert ids(popx__label="n1") == ["BE"]
    assert ids(popx__label__in=["n0", "n2"]) == ["AR", "BR"]
    assert ids(popx__flag=True) == ["AR", "BR"]
    assert ids(popx__flag=False) == ["BE"]
    assert ids(popx__kind="urban") == ["BE"]
    assert ids(popx__since__ge=dt.date(2000, 1, 2)) == ["BE", "BR"]
    assert ids(popx__since="2000-01-01") == ["AR"]
    assert ids(popx__since__in=["2000-01-03", dt.date(2000, 1, 1)]) == ["AR", "BR"]
    assert ids(popx__since__lt=dt.datetime(2000, 1, 2, 5)) == ["AR"]


@pytest.mark.parametrize(
    ("kw", "error"),
    [
        ({"popx__population": "10"}, TypeError),
        ({"popx__population": True}, TypeError),
        ({"popx__population": None}, TypeError),
        ({"popx__population": float("nan")}, ValueError),
        ({"popx__population__in": 5}, TypeError),
        ({"popx__population__in": "12"}, TypeError),
        ({"popx__population__in": [1, None]}, TypeError),
        ({"popx__label": 3}, TypeError),
        ({"popx__flag": 1}, TypeError),
        ({"popx__since": "yesterday"}, TypeError),
        ({"popx__since": 5}, TypeError),
        ({"popx__population__isnull": 1}, TypeError),
        ({"popx__population__isnull": None}, TypeError),
    ],
)
def test_values_are_checked_against_the_column_dtype(
    world: Path, kw: dict[str, Any], error: type[Exception]
) -> None:
    with pytest.raises(error):
        regions(**kw)


def test_values_are_bound_not_interpolated(world: Path) -> None:
    nasty = "x'); DROP TABLE pop; --"
    assert ids(popx__label=nasty) == []
    assert ids(popx__label__in=[nasty, "n1"]) == ["BE"]
    assert ids(popx__label__ne=nasty) == ["AR", "BE", "BR"]
    assert ids(popx__label="n1") == ["BE"]  # the table is still there


def test_filters_combine_with_and(world: Path) -> None:
    assert ids(wpp__population__gt=40, popx__flag=True) == ["AR", "BR"]
    assert ids(wpp__population__gt=50, popx__flag=True, popx__density__gt=0.4) == ["BR"]
    assert ids(wpp__population__gt=500, popx__flag=True) == []


# -------------------------------------------------------------- identity filters


def test_identity_filters(world: Path) -> None:
    assert ids(type="country") == ALL_COUNTRIES
    assert ids(type__in=["country", "continent"]) == sorted([*COUNTRIES, "XEU", "XSA"])
    assert ids(name="Brazil") == ["BR"]
    assert ids(country_id="BE", admin_level__ge=2) == ["BE-VAN", "BE-WBR"]
    assert ids(admin_level__isnull=False, country_id="BR") == ["BR", "BR-NEW", "BR-RJ", "BR-SP"]
    assert ids(subtype="state") == ["BR-NEW", "BR-RJ", "BR-SP"]
    assert ids(type="country", wpp__population__gt=50) == ["BR", "ZA"]


def test_ambiguous_short_name_filter(tmp_path: Path) -> None:
    _providers._set_registry(
        {
            "mundi": make_names_spine(tmp_path),
            "wpp": make_column_provider(tmp_path, "wpp", "population", POP),
            "ibgepop": make_column_provider(tmp_path, "ibgepop", "population", {"BR": 203}),
        }
    )
    with pytest.raises(AmbiguousColumn):
        regions(population__gt=1)
    assert ids(population__gt=100, bind={"population": "ibgepop.population"}) == ["BR"]
    _names.bind(population="wpp.population")
    assert ids(population__gt=100) == ["BR"]
    assert ids(population__lt=50) == ["AR", "BE"]


def test_unknown_columns_and_providers(world: Path) -> None:
    with pytest.raises(UnknownColumn):
        regions(wpp__nothing=1)
    with pytest.raises(UnknownColumn):
        regions(nothing__gt=1)
    with pytest.raises(ProviderNotInstalled, match="no provider 'zzz' installed"):
        regions(zzz__population=1)


def test_a_first_party_provider_that_is_not_installed(world: Path) -> None:
    with pytest.raises(ProviderNotInstalled) as info:
        regions(wdi__population__gt=1)
    assert info.value.distribution == "mundi-data-worldbank"
    with pytest.raises(ProviderNotInstalled) as info:
        ids(**{"wesp.income_group__in": ["high"]})
    assert info.value.distribution == "mundi-data-un"


def test_filters_that_fail_do_not_hide_behind_empty_results(world: Path) -> None:
    """The names are resolved before any query, so an early empty set cannot skip a typo."""
    with pytest.raises(ProviderNotInstalled):
        regions(wpp__population__gt=10**9, wdi__population=1)


# ----------------------------------------------------------------- validity, ids


def test_valid_at_reaches_retired_regions(world: Path) -> None:
    assert ids(admin_level=1, country="BR") == ["BR-NEW", "BR-RJ", "BR-SP"]
    assert ids(admin_level=1, country="BR", valid_at="2022-12-31") == ["BR-OLD", "BR-RJ", "BR-SP"]
    assert ids(type="withdrawn_country", valid_at=dt.date(1992, 1, 1)) == ["CSHH"]
    assert ids(type="withdrawn_country") == []


def test_filters_over_explicit_ids(world: Path) -> None:
    assert ids(ids=["BR", "AR", "CSHH"], type="country") == ["AR", "BR"]
    assert ids(ids=["BR", "CSHH"], type="withdrawn_country") == ["CSHH"]  # retired ids reached
    assert ids(ids=["BR", "AR"], wpp__population__gt=100) == ["BR"]
    assert ids(ids=[], type="country") == []
    with pytest.raises(UnknownRegion):
        regions(["ZZ"], type="country")
    with pytest.raises(ValueError, match="valid_at"):
        regions(["BR"], valid_at="2022-12-31", type="country")


def test_regions_without_arguments_is_unchanged(world: Path) -> None:
    assert "BR" in ids() and "CSHH" not in ids()
    assert regions(["BR"]).ids == ("BR",)


# --------------------------------------------------------------------- hierarchy


def test_parent_id(world: Path) -> None:
    assert ids(parent_id="BR") == ["BR-NEW", "BR-RJ", "BR-SP"]
    assert ids(parent_id="BR", valid_at="2022-12-31") == ["BR-OLD", "BR-RJ", "BR-SP"]
    assert ids(parent_id="XX", type="country") == ALL_COUNTRIES


@pytest.mark.parametrize("argument", ["country", "parent_id", "continent", "m49"])
@pytest.mark.parametrize("wrong", ["br", "Brazil", "ZZ", "xaf"])
def test_an_id_argument_that_names_no_region_raises(world: Path, argument: str, wrong: str) -> None:
    with pytest.raises(UnknownRegion, match=r"code\(\)"):
        regions(**{argument: wrong})  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    ("argument", "wrong"),
    [
        ("country", "BR-SP"),
        ("country", "XSA"),
        ("country", "XX"),
        ("continent", "BR"),
        ("continent", "XX-M49:002"),
        ("m49", "BR"),
        ("m49", "XSA"),
    ],
)
def test_an_id_argument_of_the_wrong_type_raises(world: Path, argument: str, wrong: str) -> None:
    with pytest.raises(ValueError, match=f"{argument}: {wrong!r} is a region of type"):
        regions(**{argument: wrong})  # pyright: ignore[reportArgumentType]


def test_an_unknown_id_argument_raises_with_explicit_ids_too(world: Path) -> None:
    with pytest.raises(UnknownRegion):
        regions(["BR"], country="ZZ")


def test_parent_id_of_a_continent_points_to_continent(world: Path) -> None:
    with pytest.raises(ValueError, match=r"continent="):
        regions(parent_id="XSA")
    with pytest.raises(ValueError, match=r"continent="):
        regions(parent_id="XEU", type="country")


def test_parent_id_of_an_m49_area_points_to_m49(world: Path) -> None:
    with pytest.raises(ValueError, match=r"m49="):
        regions(parent_id="XX-M49:002")


def test_continent_filter(world: Path) -> None:
    assert ids(continent="XSA") == ["AR", "BR"]
    assert ids(continent="XEU") == ["BE"]
    assert ids(continent="XSA", wpp__population__gt=100) == ["BR"]
    with pytest.raises(UnknownRegion):
        regions(continent="XZZ")


def test_m49_filter_is_transitive(world: Path) -> None:
    assert ids(m49="XX-M49:018") == ["ZA"]
    assert ids(m49="XX-M49:002") == ["XX-M49:018", "ZA"]
    assert ids(m49="XX-M49:002", type="country") == ["ZA"]
    with pytest.raises(UnknownRegion):
        regions(m49="XX-M49:999")


def test_admin_level_and_country(world: Path) -> None:
    assert ids(admin_level=0) == ALL_COUNTRIES
    assert ids(admin_level=2, country="BE") == ["BE-VAN", "BE-WBR"]
    assert ids(country="BE") == ["BE", "BE-BRU", "BE-VAN", "BE-VLG", "BE-WAL", "BE-WBR"]
    for bad in (True, "2", 1.5):
        with pytest.raises(TypeError):
            regions(admin_level=bad)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        regions(country=5)  # type: ignore[arg-type]


def test_cover_adds_the_level_coverage_leaves(world: Path) -> None:
    """AT-22: L(BE, 2) plus the exempted leaf, a partition of BE."""
    assert ids(admin_level=2, country="BE", cover=True) == ["BE-BRU", "BE-VAN", "BE-WBR"]
    assert ids(admin_level=2, country="BE") == ["BE-VAN", "BE-WBR"]
    assert ids(admin_level=1, country="BE", cover=True) == ["BE-BRU", "BE-VLG", "BE-WAL"]
    assert ids(admin_level=2, country="BR", cover=True) == []  # no coverage row: nothing to add
    assert ids(admin_level=2, country="BE", cover=True, wpp__population__isnull=True) == [
        "BE-BRU",
        "BE-VAN",
        "BE-WBR",
    ]


def test_cover_needs_both_level_and_country(world: Path) -> None:
    with pytest.raises(ValueError, match="cover=True"):
        regions(cover=True)
    with pytest.raises(ValueError, match="cover=True"):
        regions(admin_level=2, cover=True)
    with pytest.raises(ValueError, match="cover=True"):
        regions(country="BE", cover=True)


def test_cover_works_without_a_level_coverage_table(tmp_path: Path) -> None:
    from tests.fixtures.reads import make_world_spine

    _providers._set_registry({"mundi": make_world_spine(tmp_path)})
    assert ids(admin_level=1, country="BR", cover=True) == ["BR-NEW", "BR-RJ", "BR-SP"]


def test_level_coverage_columns_are_not_user_columns(world: Path) -> None:
    with pytest.raises(UnknownColumn):
        regions(mundi__leaf_id="BE-BRU")
    with pytest.raises(UnknownColumn):
        _select.select(["mundi.leaf_id"], ["BE"])


# --------------------------------------------------------------------- countries


def test_countries(world: Path) -> None:
    assert list(countries().ids) == ALL_COUNTRIES
    assert list(countries(wpp__population__gt=50).ids) == ["BR", "ZA"]
    assert list(countries(valid_at="1992-01-01").ids) == ALL_COUNTRIES  # CSHH is withdrawn_country
    assert list(countries(continent="XSA").ids) == ["AR", "BR"]
    assert list(countries(m49="XX-M49:002").ids) == ["ZA"]
    assert countries(popx__population__isnull=True) == regions(
        type="country", popx__population__isnull=True
    )
    with pytest.raises(ValueError, match="type"):
        countries(type="subdivision")


@pytest.mark.parametrize("argument", [{"admin_level": 1}, {"country": "BR"}, {"cover": True}])
def test_countries_refuses_the_level_arguments(world: Path, argument: dict[str, Any]) -> None:
    with pytest.raises(TypeError, match=next(iter(argument))):
        countries(**argument)


@pytest.mark.parametrize(
    "key", ["name__contains", "wpp.population__contains", "population__contains"]
)
def test_an_unknown_operator_lists_the_closed_set(world: Path, key: str) -> None:
    with pytest.raises(ValueError, match=r"eq ne gt ge lt le in isnull"):
        regions(**{key: "Bra"})  # pyright: ignore[reportArgumentType]


def test_an_unknown_operator_on_a_bound_name_lists_the_closed_set(world: Path) -> None:
    with pytest.raises(ValueError, match=r"eq ne gt ge lt le in isnull"):
        regions(people__contains=1, bind={"people": "wpp.population"})


def test_countries_with_bind(tmp_path: Path) -> None:
    _providers._set_registry(
        {
            "mundi": make_names_spine(tmp_path),
            "wpp": make_column_provider(tmp_path, "wpp", "population", POP),
            "ibgepop": make_column_provider(tmp_path, "ibgepop", "population", {"BR": 203}),
        }
    )
    assert list(countries(population__gt=100, bind={"population": "ibgepop.population"}).ids) == [
        "BR"
    ]
    with pytest.raises(AmbiguousColumn):
        countries(population__gt=100)


def test_regions_result_reads_like_any_set(world: Path) -> None:
    rs = regions(type="country", wpp__population__gt=50)
    assert rs.to_dataframe(["wpp.population"])["wpp.population"].tolist() == [215, 60]
    assert region("BR") in rs
    assert rs.relation is None


# ------------------------------------------------------- the ATTACH limit (R5)

N_PROVIDERS = 12


def providers_world(tmp_path: Path) -> dict[str, dict[str, int]]:
    """Spine plus 12 providers; provider ``pK`` exports ``cK`` with values over a few ids."""
    registry = {"mundi": make_names_spine(tmp_path)}
    data: dict[str, dict[str, int]] = {}
    base = ["AR", "BE", "BR", "ZA"]
    for k in range(N_PROVIDERS):
        # p0, p4 and p8 have every country; pK (K % 4 != 0) lacks base[K % 4]
        values = {i: 10 * k + n for n, i in enumerate(base) if n != k % 4 or k % 4 == 0}
        data[f"p{k}"] = values
        registry[f"p{k}"] = make_column_provider(tmp_path, f"p{k}", f"c{k}", values)
    _providers._set_registry(registry)
    return data


def attached_files() -> list[tuple[str, int]]:
    """``(provider, number of databases on its connection)`` for the live connections."""
    found: list[tuple[str, int]] = []
    for name, p in _providers._get_snapshot().items():  # pyright: ignore[reportPrivateUsage]
        if p.con is not None:
            found.append((name, len(p.con.execute("PRAGMA database_list").fetchall())))
    return found


def test_a_filter_over_11_providers_works_and_attaches_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = providers_world(tmp_path)
    statements: list[str] = []
    real = _providers.query

    def spy(provider: str, sql: str, params: Any = ()) -> list[tuple[Any, ...]]:
        statements.append(sql)
        return real(provider, sql, params)

    monkeypatch.setattr(_providers, "query", spy)
    filters = {f"p{k}__c{k}__ge": 0 for k in range(11)}
    assert ids(**filters) == ["AR"]  # the intersection of the 11 id sets, done in Python
    assert set.intersection(*(set(data[f"p{k}"]) for k in range(11))) == {"AR"}
    assert statements
    assert not [s for s in statements if "ATTACH" in s.upper()]
    assert {n for _, n in attached_files()} == {1}  # only `main` on every connection


def test_the_intersection_is_the_ids_every_provider_has(tmp_path: Path) -> None:
    data = providers_world(tmp_path)
    some = [f"p{k}__c{k}__ge" for k in (0, 1, 2, 3)]
    expected = sorted(set(data["p0"]) & set(data["p1"]) & set(data["p2"]) & set(data["p3"]))
    assert expected != sorted(data["p0"])  # the fixture makes the providers differ
    assert ids(**dict.fromkeys(some, 0)) == expected
    assert ids(**dict.fromkeys(some, 25)) == sorted(
        i for i in expected if all(data[f"p{k}"][i] >= 25 for k in (0, 1, 2, 3))
    )


def test_enriching_12_columns_from_12_providers_works(tmp_path: Path) -> None:
    data = providers_world(tmp_path)
    cols = [f"p{k}.c{k}" for k in range(N_PROVIDERS)]
    df = _select.select(cols, ["AR", "BE", "BR", "ZA"])
    assert list(df.columns) == cols
    for k in range(N_PROVIDERS):
        for i in ("AR", "BE", "BR", "ZA"):
            want = data[f"p{k}"].get(i)
            got = df.loc[i, f"p{k}.c{k}"]
            assert pd.isna(got) if want is None else got == want
    assert {n for _, n in attached_files()} == {1}
