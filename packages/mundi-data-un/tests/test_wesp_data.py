"""The built ``wesp`` file against the real spine (ADR 0008, C0013.4)."""

import tomllib
from pathlib import Path

import pytest
from mundi_build.writer import open_built
from mundi_build.writer import read_meta as read_built_meta

import mundi
from mundi._verify import verify_files  # pyright: ignore[reportPrivateUsage]

pytestmark = pytest.mark.usefixtures("world")

GROUPS = 33
UN_LICENCE = (
    "wesp-2026",
    "Copyright (c) United Nations, 2026. All rights reserved",
    "United Nations, World Economic Situation and Prospects 2026, statistical annex",
    "restricted-risk",
)


def members(group: str) -> set[str]:
    return set(mundi.region(f"XX-WESP:{group}").children("wesp_member").ids)


def test_the_build_passes_validation_without_warnings(
    wesp_file: Path, build_warnings: list[str]
) -> None:
    assert build_warnings == []
    meta = read_built_meta(wesp_file)
    project = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text("utf-8"))
    assert meta["provider"] == "wesp"
    assert meta["data_version"] == project["project"]["version"]
    assert meta["built_against_spine"] == project["tool"]["mundi"]["spine_version"]


def test_verify_is_clean_with_the_spine_and_wesp(spine_file: Path, wesp_file: Path) -> None:
    report = verify_files({"mundi": spine_file, "wesp": wesp_file})
    assert report.ok, str(report)
    assert set(report.findings) == {"mundi", "wesp"}
    assert mundi.verify().ok


def test_providers_show_the_restricted_risk_licence_and_attribution() -> None:
    (info,) = [p for p in mundi.providers() if p.provider == "wesp"]
    assert info.disabled_reason is None
    assert info.licenses == (UN_LICENCE,)
    assert info.distribution is None or info.distribution == "mundi-data-un"


def test_korea_and_hong_kong_are_classified() -> None:
    kr, hk = mundi.region("KR"), mundi.region("HK")
    assert (kr["wesp.development"], kr["wesp.region"], kr["wesp.income"]) == (
        "developed",
        "Developed Asia and the Pacific",
        "high",
    )
    assert (hk["wesp.development"], hk["wesp.region"], hk["wesp.income"]) == (
        "developing",
        "East Asia",
        "high",
    )
    assert "KR" in members("DAPAC") and "HK" in members("EASIA") and "TW" in members("EASIA")


def test_no_group_carries_another_groups_members() -> None:
    """The 2020 copy named eu13 as eu15 and lost the members of one of them."""
    ids = set(mundi.regions(type="country_group").ids)
    assert not {"XX-WESP:EU13", "XX-WESP:EU15"} & ids
    eu = members("EU")
    assert len(eu) == 27
    assert {"AT", "DE", "HR", "BG", "SE", "CY"} <= eu
    assert "GB" not in eu and "GB" in members("OTHEU")
    assert members("EUROPE") == eu | members("OTHEU")
    assert members("MAJDEV") == {"CA", "FR", "DE", "IT", "JP", "GB", "US"}


def test_northern_america_is_the_2026_name() -> None:
    assert mundi.region("US")["wesp.region"] == "Northern America"
    assert mundi.region("XX-WESP:NAMER")["name"] == "Northern America"
    assert members("NAMER") == {"CA", "US"}
    frame = mundi.regions(type="country").to_dataframe(["wesp.region"])
    assert "North America" not in set(frame["wesp.region"].dropna().astype(str))


def test_income_filter_and_the_unclassified_countries() -> None:
    high = mundi.regions(wesp__income="high")
    assert len(high) == 57 and {"KR", "HK", "TW", "US"} <= set(high.ids)
    assert len(mundi.regions(wesp__income="upper_middle")) == 46
    assert len(mundi.regions(wesp__income="lower_middle")) == 49
    assert len(mundi.regions(wesp__income="low")) == 25
    for unclassified in ("ET", "VE"):
        assert mundi.region(unclassified)["wesp.income"] is None
        assert mundi.region(unclassified)["wesp.development"] == "developing"
    assert members("HIC") == set(high.ids)


def test_group_membership_matches_the_columns() -> None:
    ldc = members("LDC")
    assert len(ldc) == 44 and ldc == set(mundi.regions(wesp__ldc=True).ids)
    assert len(members("SIDS")) == 57 == len(mundi.regions(wesp__sids=True))
    assert len(members("LLDC")) == 32 == len(mundi.regions(wesp__lldc=True))
    assert len(ldc & members("LLDC")) == 16  # "among which ... 16 LDCs" (annex, page 148)
    assert members("FUEL") == set(mundi.regions(wesp__fuel_exporter=True).ids)
    assert len(members("FUEL")) == 37  # the 37 rows of table D
    assert {"TV", "AI", "PR"} <= set(mundi.regions(wesp__sids=True).ids)


def test_development_and_region_partition_the_monitored_countries() -> None:
    assert len(members("DEVED")) == 37
    assert len(members("TRANS")) == 17
    assert len(members("DEVING")) == 125
    assert members("DEVED").isdisjoint(members("TRANS"))
    assert members("DEVED").isdisjoint(members("DEVING"))
    assert members("TRANS").isdisjoint(members("DEVING"))
    monitored = set(mundi.regions(wesp__development__isnull=False).ids)
    assert monitored == members("DEVED") | members("TRANS") | members("DEVING")
    subregions = [
        "NAMER", "DAPAC", "EU", "OTHEU", "SEE", "CIS", "EAFR", "NAFR", "CAFR", "WAFR",
        "SAFR", "EASIA", "SASIA", "WASIA", "CARIB", "MCAM", "SAMER",
    ]  # fmt: skip
    seen: set[str] = set()
    for key in subregions:
        found = members(key)
        assert seen.isdisjoint(found), key
        seen |= found
    assert seen == monitored


def test_not_monitored_countries_have_no_development_or_fuel_flag() -> None:
    tuvalu = mundi.region("TV")
    assert tuvalu["wesp.development"] is None and tuvalu["wesp.region"] is None
    assert tuvalu["wesp.fuel_exporter"] is None
    assert tuvalu["wesp.ldc"] is True and tuvalu["wesp.sids"] is True
    assert mundi.region("CA")["wesp.fuel_exporter"] is True
    assert mundi.region("US")["wesp.fuel_exporter"] is False


def test_groups_are_country_groups_without_a_parent() -> None:
    groups = mundi.regions(type="country_group")
    assert len(groups) == GROUPS
    ldc = mundi.region("XX-WESP:LDC")
    assert (ldc["name"], ldc["type"], ldc["short_code"]) == (
        "Least developed countries",
        "country_group",
        "LDC",
    )
    assert ldc["country_id"] is None and ldc["admin_level"] is None and ldc.parent is None
    assert mundi.code("XX-WESP:LDC") == "XX-WESP:LDC"
    assert mundi.region("KR") in mundi.region("XX-WESP:DAPAC").children("wesp_member")


def test_group_sets_are_overlays_that_cannot_be_summed() -> None:
    with pytest.raises(mundi.errors.OverlayAggregationError):
        mundi.region("XX-WESP:LDC").children("wesp_member").aggregate("wesp.ldc")


def test_every_member_is_a_current_country_of_the_spine(wesp_file: Path) -> None:
    con = open_built(wesp_file)
    try:
        rows = con.execute("SELECT DISTINCT child FROM region_m2m").fetchall()
    finally:
        con.close()
    ids = [r[0] for r in rows]
    assert len(ids) == 212
    assert set(mundi.regions(ids).ids) == set(ids)
    assert {mundi.region(i)["type"] for i in ids} == {"country"}
    assert all(mundi.region(i)["valid_to"] is None for i in ids)
