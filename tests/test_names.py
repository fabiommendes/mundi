"""Tests for column-name resolution: qualified and short names, ``bind``, strict mode (ADR 0009)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from mundi_build.schema import ColumnSpec

from mundi import _firstparty, _names, _providers, _select
from mundi._region import region, regions
from mundi.errors import (
    AmbiguousColumn,
    OverlayAggregationError,
    ProviderDisabled,
    ProviderNotInstalled,
    StrictNameError,
    UnknownColumn,
)
from tests.fixtures.names import make_column_provider, make_names_spine
from tests.fixtures.providers import make_provider
from tests.fixtures.reads import SPINE_VERSION, typed_table

BR = {"BR": 10, "AR": 20}
WPP = {"BR": 215, "AR": 46}
IBGE = {"BR": 203, "AR": 0}


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    monkeypatch.delenv(_names.ENV_STRICT_NAMES, raising=False)
    _providers._set_registry(None)
    _names._clear_binds()
    yield
    _names._clear_binds()
    _providers._set_registry(None)


def install(tmp_path: Path, **columns: dict[str, int]) -> None:
    """Spine plus one provider per keyword; the column is always ``population``."""
    registry = {"mundi": make_names_spine(tmp_path)}
    for provider, values in columns.items():
        registry[provider] = make_column_provider(tmp_path, provider, "population", values)
    _providers._set_registry(registry)


def pop(cols: list[str], **kw: object) -> list[int]:
    return _select.select(cols, ["BR"], **kw).iloc[0].tolist()  # type: ignore[arg-type]


# ------------------------------------------------------------- first-party table


def test_first_party_table_rows() -> None:
    expected = {
        "wpp": "mundi-data-un",
        "wesp": "mundi-data-un",
        "hdr": "mundi-data-un",
        "wup": "mundi-data-un",
        "codps": "mundi-data-un",
        "dtb": "mundi-data-ibge",
        "ibgepop": "mundi-data-ibge",
        "ibgegdp": "mundi-data-ibge",
        "censo2022": "mundi-data-ibge",
        "susterr": "mundi-data-datasus",
        "cnes": "mundi-data-datasus",
        "naturalearth": "mundi-data-naturalearth",
        "wdi": "mundi-data-worldbank",
        "wgi": "mundi-data-worldbank",
        "factbook": "mundi-data-factbook",
        "cldr": "mundi-data-unicode",
    }
    for provider, distribution in expected.items():
        assert _firstparty.distribution_of(provider) == distribution
    assert _firstparty.distribution_of("nobody") is None
    assert _firstparty.owner_of_system("XX-WESP") == "wesp"
    assert _firstparty.owner_of_system("XX-WUP") == "wup"
    assert _firstparty.FIRST_PARTY["wup"].systems == ("XX-WUP",)
    assert _firstparty.owner_of_system("BR-MUN") == "dtb"
    assert _firstparty.owner_of_system("BR-MACSUS") == "susterr"
    assert _firstparty.FIRST_PARTY["dtb"].systems == (
        "BR-RGN",
        "BR-MESO",
        "BR-MICRO",
        "BR-RGINT",
        "BR-RGI",
        "BR-MUN",
        "BR-MUN6",
        "BR-DIST",
        "BR-SUBDIST",
    )
    assert _firstparty.FIRST_PARTY["susterr"].systems == ("BR-CIR", "BR-MACSUS")
    assert not _firstparty.FIRST_PARTY["cnes"].systems


def test_provider_ids_are_not_operators_nor_contain_dunder() -> None:
    for provider in _firstparty.FIRST_PARTY:
        assert provider not in _names.OPERATORS
        assert "__" not in provider


# ---------------------------------------------------------- not installed errors


def test_qualified_name_of_a_missing_first_party_provider_names_the_distribution(
    tmp_path: Path,
) -> None:
    install(tmp_path, wpp=WPP)
    with pytest.raises(ProviderNotInstalled, match="mundi-data-worldbank") as info:
        _select.select(["wdi.population"], ["BR"])
    assert info.value.distribution == "mundi-data-worldbank"


def test_qualified_name_of_an_unknown_provider(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP)
    with pytest.raises(ProviderNotInstalled, match="no provider 'zzz' installed") as info:
        _select.select(["zzz.population"], ["BR"])
    assert info.value.distribution is None


def test_provider_query_fills_the_distribution(tmp_path: Path) -> None:
    install(tmp_path)
    with pytest.raises(ProviderNotInstalled) as info:
        _providers.query("wesp", "SELECT 1")
    assert info.value.distribution == "mundi-data-un"


def test_missing_column_of_an_installed_provider(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP)
    with pytest.raises(UnknownColumn, match="wpp"):
        _select.select(["wpp.nothing"], ["BR"])
    with pytest.raises(KeyError):
        _select.select(["wpp.nothing"], ["BR"])


# ------------------------------------------------------------------ short names


def test_unique_short_name_resolves(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP)
    assert pop(["population"]) == [215]
    assert region("BR")["population"] == 215


def test_unknown_short_name(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP)
    with pytest.raises(UnknownColumn, match="nothing"):
        pop(["nothing"])


def test_reserved_names_that_are_not_columns(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP)
    for name in ("geometry", "name_key", "eq"):
        with pytest.raises(UnknownColumn):
            pop([name])


def test_identity_names_resolve_to_the_spine(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP)
    df = _select.select(["name", "type", "admin_level"], ["BR"])
    assert df.iloc[0].tolist() == ["Brazil", "country", 0]


def test_f6_two_providers_exporting_population_are_ambiguous_at_use(tmp_path: Path) -> None:
    """Breaker F6: ambiguity is an error at use, never at import or at start-up."""
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    assert all(p.disabled_reason is None for p in _providers.providers())
    with pytest.raises(AmbiguousColumn) as info:
        pop(["population"])
    assert info.value.candidates == ["ibgepop.population", "wpp.population"]
    assert "ibgepop.population" in str(info.value)
    assert "bind" in str(info.value)
    assert pop(["wpp.population", "ibgepop.population"]) == [215, 203]
    with pytest.raises(AmbiguousColumn):
        region("BR")["population"]


def test_f6_importing_mundi_with_clashing_providers_does_not_raise(tmp_path: Path) -> None:
    spine = make_names_spine(tmp_path)
    one = make_column_provider(tmp_path, "wpp", "population", WPP)
    two = make_column_provider(tmp_path, "ibgepop", "population", IBGE)
    env = {
        "PATH": "",
        _providers.ENV_PROVIDERS_PATH: f"mundi={spine}:wpp={one}:ibgepop={two}",
    }
    code = (
        "import mundi\n"
        "assert all(p.disabled_reason is None for p in mundi.providers())\n"
        "try:\n"
        "    mundi.region('BR')['population']\n"
        "except mundi.errors.AmbiguousColumn:\n"
        "    print('ambiguous at use')\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=False
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ambiguous at use"


def test_a_disabled_provider_is_not_a_candidate(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    _providers._get_snapshot()["ibgepop"].disable("for the test")
    assert pop(["population"]) == [215]
    with pytest.raises(ProviderDisabled):
        pop(["ibgepop.population"])


def test_a_short_name_only_in_the_historic_universe_needs_year(tmp_path: Path) -> None:
    cols = (
        ColumnSpec("id", "string", nullable=False),
        ColumnSpec("year", "Int64", nullable=False),
        ColumnSpec("deaths", "Int64"),
    )
    hist = typed_table(
        "h",
        cols,
        {"id": ["BR"], "year": [2000], "deaths": [1]},
        universe="historic",
        primary_key=("id", "year"),
    )
    path = make_provider(tmp_path, "histx", data_version=SPINE_VERSION, tables=[hist])
    _providers._set_registry({"mundi": make_names_spine(tmp_path), "histx": path})
    with pytest.raises(ValueError, match="historic universe.*histx.deaths.*year="):
        _select.select(["deaths"], ["BR"])
    assert _select.select(["deaths"], ["BR"], year=2000)["deaths"].tolist() == [1]
    assert [r.column for r in _names.resolve(["name"], universe="historic")] == ["name"]
    with pytest.raises(ValueError, match="universe"):
        _names.resolve(["name"], universe="other")


def test_a_clash_across_universes_is_not_ambiguous(tmp_path: Path) -> None:
    """D8: names are unique per (provider, universe); the region one is the candidate."""
    cols = (ColumnSpec("id", "string", nullable=False), ColumnSpec("pop", "Int64"))
    hcols = (*cols[:1], ColumnSpec("year", "Int64", nullable=False), cols[1])
    cur = typed_table("cur", cols, {"id": ["BR"], "pop": [3]})
    hist = typed_table(
        "hist",
        hcols,
        {"id": ["BR"], "year": [1950], "pop": [1]},
        universe="historic",
        primary_key=("id", "year"),
    )
    path = make_provider(tmp_path, "wpp", data_version=SPINE_VERSION, tables=[cur, hist])
    _providers._set_registry({"mundi": make_names_spine(tmp_path), "wpp": path})
    assert pop(["pop"]) == [3]


# ------------------------------------------------------------------------- bind


def test_per_call_bind_resolves_the_ambiguity(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    assert pop(["population"], bind={"population": "ibgepop.population"}) == [203]
    assert pop(["population"], bind={"population": "wpp.population"}) == [215]
    with pytest.raises(AmbiguousColumn):  # the binding was for that call only
        pop(["population"])


def test_per_call_bind_on_the_object_api(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    rs = regions(["BR", "AR"])
    assert rs.to_dataframe(["population"], bind={"population": "wpp.population"}).iloc[
        :, 0
    ].tolist() == [46, 215]
    assert rs.aggregate("population", bind={"population": "ibgepop.population"}) == 203
    assert rs.max("population", bind={"population": "wpp.population"}) == region("BR")  # pyright: ignore[reportUnknownMemberType]
    assert rs.min("population", bind={"population": "wpp.population"}) == region("AR")  # pyright: ignore[reportUnknownMemberType]
    assert regions(["BR", "AR"], population__gt=100, bind={"population": "wpp.population"}).ids == (
        "BR",
    )


def test_process_bind_resolves_the_ambiguity(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    _names.bind(population="ibgepop.population")
    assert pop(["population"]) == [203]
    assert region("BR")["population"] == 203
    assert regions(population__gt=100).ids == ("BR",)


def test_per_call_bind_wins_over_the_process_bind(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    _names.bind(population="ibgepop.population")
    assert pop(["population"], bind={"population": "wpp.population"}) == [215]
    assert pop(["population"]) == [203]


def test_bind_can_rename_a_short_name(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP)
    _names.bind(inhabitants="wpp.population")
    assert pop(["inhabitants"]) == [215]


def test_bind_to_a_missing_column_of_an_enabled_provider_raises_at_bind_time(
    tmp_path: Path,
) -> None:
    install(tmp_path, wpp=WPP)
    with pytest.raises(UnknownColumn):
        _names.bind(population="wpp.nothing")
    assert pop(["population"]) == [215]  # nothing was bound


def test_bind_to_a_provider_that_is_not_installed_fails_at_use(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP)
    _names.bind(income="wesp.income_group")
    with pytest.raises(ProviderNotInstalled) as info:
        pop(["income"])
    assert info.value.distribution == "mundi-data-un"


def test_bind_to_a_disabled_provider_fails_at_use(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    _providers._get_snapshot()["ibgepop"].disable("for the test")
    _names.bind(population="ibgepop.nothing")
    with pytest.raises(ProviderDisabled):
        pop(["population"])


def test_per_call_bind_to_a_missing_column_raises_at_use(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP)
    with pytest.raises(UnknownColumn):
        pop(["population"], bind={"population": "wpp.nothing"})
    assert pop(["wpp.population"], bind={"population": "wpp.nothing"}) == [215]  # unused: fine


@pytest.mark.parametrize(
    "short",
    [
        "name",
        "type",
        "parent_id",
        "valid_to",
        "name_key",
        "eq",
        "isnull",
        "a__b",
        "a.b",
    ],
)
def test_reserved_and_malformed_names_cannot_be_bound(short: str) -> None:
    with pytest.raises(ValueError, match="cannot bind"):
        _names.bind(**{short: "wpp.population"})
    with pytest.raises(ValueError, match="cannot bind"):
        _names.resolve(["name"], bind={short: "wpp.population"})


@pytest.mark.parametrize("target", ["population", "a.b.c", ".x", "x."])
def test_bind_targets_must_be_qualified(target: str) -> None:
    with pytest.raises(ValueError, match=r"provider\.column"):
        _names.bind(pop=target)
    with pytest.raises(TypeError):
        _names.bind(pop=3)  # type: ignore[arg-type]


def test_a_rejected_bind_binds_nothing(tmp_path: Path) -> None:
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    with pytest.raises(ValueError):
        _names.bind(population="wpp.population", name="wpp.population")
    with pytest.raises(AmbiguousColumn):
        pop(["population"])


# ----------------------------------------------------------------------- strict


def test_strict_names_make_short_names_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(tmp_path, wpp=WPP)
    monkeypatch.setenv(_names.ENV_STRICT_NAMES, "1")
    with pytest.raises(StrictNameError, match="wpp.population") as info:
        pop(["population"])
    assert info.value.candidates == ["wpp.population"]
    assert pop(["wpp.population"]) == [215]
    assert _select.select(["name"], ["BR"]).iloc[0, 0] == "Brazil"  # identity names stay
    with pytest.raises(UnknownColumn):  # a name nobody exports is still just unknown
        pop(["nothing"])


def test_strict_names_list_every_candidate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    monkeypatch.setenv(_names.ENV_STRICT_NAMES, "1")
    with pytest.raises(StrictNameError) as info:
        pop(["population"])
    assert info.value.candidates == ["ibgepop.population", "wpp.population"]


def test_strict_names_allow_explicit_binds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install(tmp_path, wpp=WPP, ibgepop=IBGE)
    monkeypatch.setenv(_names.ENV_STRICT_NAMES, "1")
    assert pop(["population"], bind={"population": "wpp.population"}) == [215]


@pytest.mark.parametrize("value", ["", "0", "false", "no"])
def test_strict_names_off_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    install(tmp_path, wpp=WPP)
    monkeypatch.setenv(_names.ENV_STRICT_NAMES, value)
    assert pop(["population"]) == [215]


# ------------------------------------------------------------------- aggregation


def test_aggregating_an_overlay_raises_overlay_aggregation_error(tmp_path: Path) -> None:
    install(tmp_path, wpp={"BR": 1, "AR": 2})
    members = region("XSA").children("continent")
    with pytest.raises(OverlayAggregationError, match="overlay") as info:
        members.aggregate("wpp.population")
    assert isinstance(info.value, ValueError)
    assert region("XX").children("default").aggregate("wpp.population", skipna=True) == 3
