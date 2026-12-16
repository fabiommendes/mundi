"""The committed ibgepop data, read through the core.

The known values were read off the raw responses with a separate script, and compared with the
spreadsheets that IBGE publishes at https://ftp.ibge.gov.br/Estimativas_de_Populacao/.
"""

# pandas-stubs types most frame operations as unions (Series | DataFrame | scalar), which no
# annotation here can narrow.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false, reportOperatorIssue=false
# pyright: reportIndexIssue=false

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

import mundi

pytestmark = pytest.mark.usefixtures("world")

POPULATION = "ibgepop.population"
YEARS = [y for y in range(2001, 2027) if y not in (2007, 2010, 2022, 2023)]
MUNICIPALITIES = {
    **dict.fromkeys((2001, 2002, 2003), 5560),
    **dict.fromkeys((2004, 2005, 2006), 5564),
    **dict.fromkeys((2008, 2009, 2011), 5565),
    **dict.fromkeys((*range(2012, 2022), 2024), 5570),
    **dict.fromkeys((2025, 2026), 5571),
}
FIRST_YEAR = {
    "BR-MUN:2200954": 2004,  # Aroeiras do Itaim
    "BR-MUN:5003900": 2004,  # Figueirão
    "BR-MUN:5104526": 2004,  # Ipiranga do Norte
    "BR-MUN:5104542": 2004,  # Itanhangá
    "BR-MUN:2206720": 2008,  # Nazária
    "BR-MUN:1504752": 2012,  # Mojuí dos Campos
    "BR-MUN:4212650": 2012,  # Pescaria Brava
    "BR-MUN:4220000": 2012,  # Balneário Rincão
    "BR-MUN:4314548": 2012,  # Pinto Bandeira
    "BR-MUN:5006275": 2012,  # Paraíso das Águas
    "BR-MUN:5101837": 2025,  # Boa Esperança do Norte
}
GAPS = {2004: 11_968, 2008: 7_817, 2012: 42_871}
"""Municipalities minus Brazil: the published upper levels miss the new municipalities."""


@pytest.fixture
def municipalities() -> pd.Series:
    """Every municipality and year of 2001-2026, missing values included."""
    ids = mundi.regions(country="BR", admin_level=2).ids
    return mundi.select([POPULATION], ids, year=range(2001, 2027))[POPULATION]


@pytest.mark.parametrize(
    ("region", "year", "expected"),
    [
        ("BR", 2001, 172_385_826),
        ("BR-MUN:3550308", 2001, 10_499_133),
        ("BR", 2012, 193_904_015),  # as SIDRA has it; IBGE's spreadsheet says 193,946,886
        ("BR-PA", 2012, 7_777_543),
        ("BR-MUN:1506807", 2012, 284_401),
        ("BR-MUN:1504752", 2012, 15_018),
        ("BR", 2021, 213_317_639),
        ("BR-MUN:5107925", 2024, 120_985),
        ("BR-MUN:5101837", 2025, 5_877),
        ("BR", 2026, 214_211_951),
        ("BR-RGN:2", 2026, 57_366_981),
    ],
)
def test_known_values(region: str, year: int, expected: int) -> None:
    assert mundi.select([POPULATION], [region], year=year)[POPULATION].tolist() == [expected]


def test_without_a_year_the_value_is_the_one_of_2026() -> None:
    ids = ["BR", "BR-RGN:2", "BR-SP", "BR-MUN:3550308", "BR-MUN:5101837"]
    current = mundi.regions(ids).to_dataframe([POPULATION])[POPULATION]
    latest = mundi.select([POPULATION], ids, year=2026)[POPULATION]
    assert current.to_dict() == latest.to_dict() and len(current) == len(ids)
    assert current["BR"] == 214_211_951
    assert str(current.dtype) == "Int64"


def test_years_without_an_estimate_are_missing() -> None:
    brazil = mundi.select([POPULATION], ["BR", "BR-SP", "BR-RGN:1"], year=range(2000, 2028))
    by_year = brazil[POPULATION].notna().groupby("year").agg(["all", "any"])
    assert by_year.index[by_year["all"]].tolist() == YEARS
    assert (by_year["all"] == by_year["any"]).all()


def test_number_of_municipalities_by_year(municipalities: pd.Series) -> None:
    counts = municipalities.notna().groupby("year").sum()
    assert counts[counts > 0].to_dict() == MUNICIPALITIES
    assert municipalities.min() > 0


def test_first_year_of_the_municipalities_created_after_2001(municipalities: pd.Series) -> None:
    known = municipalities.dropna().reset_index()
    first = known.groupby("id")["year"].min()
    assert first[first > 2001].to_dict() == FIRST_YEAR


def test_the_levels_add_up_except_in_the_three_documented_years(municipalities: pd.Series) -> None:
    states = mundi.regions(country="BR", admin_level=1).ids
    regions = [f"BR-RGN:{n}" for n in range(1, 6)]
    brazil = mundi.select([POPULATION], ["BR"], year=YEARS)[POPULATION].groupby("year").sum()

    def gaps(ids: list[str]) -> dict[int, int]:
        sums = mundi.select([POPULATION], ids, year=YEARS)[POPULATION].groupby("year").sum()
        return {year: gap for year, gap in (sums - brazil).to_dict().items() if gap}

    assert len(states) == 27
    assert gaps(regions) == {} and gaps(list(states)) == {}
    assert gaps(municipalities.index.get_level_values("id").unique().tolist()) == GAPS


def test_the_column_doc_warns_about_the_sums(built: dict[str, Path]) -> None:
    connection = sqlite3.connect(built["ibgepop"])
    (doc,) = connection.execute(
        "SELECT doc FROM _mundi_columns WHERE table_name = 'series' AND column_name = 'population'"
    ).fetchone()
    connection.close()
    for year, gap in GAPS.items():
        assert str(year) in doc and f"{gap:,}" in doc


def test_provenance_is_an_estimate_on_the_first_of_july() -> None:
    frame = mundi.provenance(POPULATION, ["BR", "BR-MUN:3550308"], year=[2001, 2026])
    assert frame["source_id"].tolist() == ["sidra-6579-2001", "sidra-6579-2026"] * 2
    assert frame["ref"].tolist() == [pd.Timestamp("2001-07-01"), pd.Timestamp("2026-07-01")] * 2
    assert set(frame["method"]) == {"estimated"}
    assert set(frame["provider"]) == {"ibgepop"}
    assert set(frame["license_status"]) == {"restricted-risk"}
    current = mundi.provenance(POPULATION, ["BR"])
    assert current["source_id"].tolist() == ["sidra-6579-2026"]


def test_verify() -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "ibgepop"]
    assert row.disabled_reason is None
