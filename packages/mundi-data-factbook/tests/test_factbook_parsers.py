"""The strict readers of ``factbook/factbook_parsers.py``, one form at a time."""

from decimal import Decimal
from types import ModuleType
from typing import Any

import pytest

D = Decimal
Case = tuple[str, str, str | None, int | None]

ACCEPTED: list[Case] = [
    # column, text, value, year
    ("population", "221,359,387 (2025 est.)", "221359387", 2025),
    ("population", "9,999 (2021)", "9999", 2021),
    ("population", "999,999 (July 2024 est.)", "999999", 2024),
    ("population", "no permanent inhabitants", "0", None),
    ("population", "uninhabited", "0", None),
    ("population", "NA", None, None),
    ("area", "151 sq km", "151", None),
    ("area", "2.345 million sq km", "2345000", None),
    ("area", "5,835 sq km (mainland 1,777 sq km; islands 4,058 sq km)", "5835", None),
    ("area", "443 sq km (Antigua 280 sq km; Barbuda 163 sq km)", "443", None),
    ("water_area", "not available", None, None),
    ("coastline", "7,491 km", "7491", None),
    ("coastline", "0 km (landlocked)", "0", None),
    ("coastline", "0 km (doubly landlocked)", "0", None),
    ("coastline", "5,835 km (mainland 1,777 km; islands 4,058 km)", "5835", None),
    ("coastline", "4,000 km (Caribbean Sea 1,760 km, North Pacific Ocean 2,240 km)", "4000", None),
    ("latitude", "10 00 S, 55 00 W", "-10.0000", None),
    ("longitude", "10 00 S, 55 00 W", "-55.0000", None),
    ("latitude", "47 20 N, 13 20 E", "47.3333", None),
    ("longitude", "47 20 N, 13 20 E", "13.3333", None),
    ("mean_elevation", "320 m", "320", None),
    ("highest_elevation", "Pico da Neblina 2,994 m", "2994", None),
    ("highest_elevation", "unnamed elevation on Mukike Range 2,670 m", "2670", None),
    ("highest_elevation", "9 km SW of The Bluff on Cayman Brac 43 m", "43", None),
    ("lowest_elevation", "Dead Sea -431 m", "-431", None),
    ("lowest_elevation", "Atlantic Ocean 0 m", "0", None),
    ("lowest_elevation", "Neuendorf bei Wilster -3.5 m", "-3.5", None),
    ("irrigated_land", "36,500 sq km (2012)", "36500", 2012),
    ("irrigated_land", "NA", None, None),
    ("agricultural_land_pct", "33.9% (2018 est.)", "33.9", 2018),
    ("arable_land_pct", "arable land: 8.7% (2018 est.)", "8.7", 2018),
    ("forest_pct", "0% (2018 est.)", "0", 2018),
    ("median_age", "30.7 years (2026 est.)", "30.7", 2026),
    ("median_age", "30.7 years", "30.7", None),
    ("net_migration_rate", "-9.99 migrant(s)/1,000 population (2025 est.)", "-9.99", 2025),
    ("net_migration_rate", "1.79 migrant(s)/1,000 population (2025 est.)", "1.79", 2025),
    ("obesity_prevalence", "22.1% (2016)", "22.1", 2016),
    ("alcohol_consumption_per_capita", "7.2 liters of pure alcohol (2019 est.)", "7.2", 2019),
    ("tobacco_use_prevalence", "19% (2020 est.)", "19", 2020),
    ("military_spending_pct_gdp", "1.2% of GDP (2025 est.)", "1.2", 2025),
    ("military_spending_pct_gdp", "not available", None, None),
    ("public_debt_pct_gdp", "215.9% of GDP (2022 est.)", "215.9", 2022),
    ("electricity_consumption", "127.1 billion kWh (2022 est.)", "127100000000", 2022),
    ("electricity_consumption", "8.894 trillion kWh (2023 est.)", "8894000000000", 2023),
    ("electricity_consumption", "999 million kWh (2022 est.)", "999000000", 2022),
    ("energy_consumption_per_capita", "99.999 million Btu/person (2023 est.)", "99999000", 2023),
    ("energy_consumption_per_capita", "999,999 Btu/person (2023 est.)", "999999", 2023),
    ("oil_production", "11.174 million bbl/day (2023 est.)", "11174000", 2023),
    ("oil_production", "999 bbl/day (2023 est.)", "999", 2023),
    ("oil_reserves", "303.806 billion barrels (2021 est.)", "303806000000", 2021),
    ("mobile_subscriptions", "1.15 billion (2024 est.)", "1150000000", 2024),
    ("mobile_subscriptions", "99,999 (2022)", "99999", 2022),
    ("airports", "5,297 (2025)", "5297", 2025),
    ("railways_length", "29,850 km (2023)", "29850", 2023),
    ("railways_length", "9,999 km (2020) 999 km electrified", "9999", 2020),
    ("merchant_ships", "1,215 (2023)", "1215", 2023),
    ("merchant_ships", "1", "1", None),
]

REJECTED: list[tuple[str, str]] = [
    ("population", "approximately 15,500 on the Sovereign Base Areas"),
    ("population", "1,000 (7172 est.)"),
    ("population", "1,000 (2027 est.)"),
    ("population", "1,000 (1850 est.)"),
    ("population", "1000,000 (2025 est.)"),
    ("population", "1,000.5 (2025 est.)"),
    ("population", "-1,000 (2025 est.)"),
    ("area", "2 sq km less than"),
    ("area", "NEGL"),
    ("area", "643,801 sq km ; 551,500 sq km (metropolitan France)"),
    ("area", "443 sq km (Antigua 280 sq km; Barbuda 161 sq km)"),
    ("area", "9,251 sq km (of which 3,355 sq km are in north Cyprus)"),
    ("coastline", "58.9 km (for entire island)"),
    ("coastline", "196.8 km (excludes 56 km for the island of Gozo)"),
    ("coastline", "3 km (landlocked)"),
    ("latitude", "17 90 N, 62 85 W"),
    ("latitude", "91 00 N, 62 00 W"),
    ("latitude", "10 00 S"),
    ("latitude", "60 00 S, 90 00 E (nominally), but the ocean"),
    ("highest_elevation", "Mont Blanc 4,810"),
    ("highest_elevation", "Mitspe Shlagim 2,224 m; note - the highest named point"),
    ("highest_elevation", "Denman Glacier more than 3,500 m"),
    ("highest_elevation", "sea level"),
    ("lowest_elevation", "Denman Glacier more than -3,500 m (-11,500 ft) below sea level"),
    ("lowest_elevation", "Java Trench -7,192 m unnamed deep"),
    ("irrigated_land", "(2013) 151 sq km; note - includes the West Bank"),
    ("irrigated_land", "36,500 sq km"),
    ("forest_pct", "120% (2018 est.)"),
    ("forest_pct", "33.9% (2018 est.) 4%"),
    ("median_age", "130.7 years (2026 est.)"),
    ("net_migration_rate", "1.79 migrants/1,000 population (2025 est.)"),
    ("military_spending_pct_gdp", "defense spending is a regime priority"),
    ("electricity_consumption", "127.1 billion kWh"),
    ("electricity_consumption", "127.0000005 million kWh (2022 est.)"),
    ("electricity_consumption", "127.1 thousand kWh (2022 est.)"),
    ("oil_reserves", "1.5 barrels (2021 est.)"),
    ("mobile_subscriptions", "No traditional public cellular network."),
    ("airports", "5.5 (2025)"),
    ("railways_length", "1,497 km (2021) (2019)"),
    ("railways_length", "49,422 km (2021) note: 129 km electrified (2021)"),
    ("railways_length", "5,296 km (2020) 5,296 km electrified; Switzerland remains the only"),
    ("merchant_ships", "total: 12"),
]


def raw(parsers: ModuleType, text: str, key_year: int | None = None) -> Any:
    return parsers.Raw(text, "test", key_year)


@pytest.mark.parametrize(("column", "text", "value", "year"), ACCEPTED)
def test_accepted_forms(
    parsers: ModuleType, column: str, text: str, value: str | None, year: int | None
) -> None:
    reading = parsers.parse(column, raw(parsers, text))
    assert reading.value == (D(value) if value is not None else None)
    assert reading.year == year


@pytest.mark.parametrize(("column", "text"), REJECTED)
def test_rejected_texts(parsers: ModuleType, column: str, text: str) -> None:
    with pytest.raises(parsers.ParseError):
        parsers.parse(column, raw(parsers, text))


def test_html_is_removed_before_a_text_is_read(parsers: ModuleType) -> None:
    reading = parsers.parse("area", raw(parsers, "<p>5 sq km&nbsp;</p>"))
    assert reading.value == D(5)
    assert parsers.clean_text("<strong>note:</strong> a &lt;1% share<br><br>of <em>it</em>") == (
        "note: a <1% share of it"
    )
    assert parsers.clean_text("a<!--EndFragment -->b &eacute;") == "ab é"


def test_the_year_of_the_key_must_be_the_year_of_the_text(parsers: ModuleType) -> None:
    reading = parsers.parse(
        "military_spending_pct_gdp", raw(parsers, "1.2% of GDP (2020 est.)", 2020)
    )
    assert reading.year == 2020
    with pytest.raises(parsers.ParseError, match="the key says 2021 and the text 2020"):
        parsers.parse("public_debt_pct_gdp", raw(parsers, "5% of GDP (2020 est.)", 2021))


def test_the_odd_place_of_a_height_is_refused(parsers: ModuleType) -> None:
    """A name of a place can hold digits, but not a bound, a second height or a note."""
    parsers.parse("highest_elevation", raw(parsers, "2.5 km southeast of Sabi 63 m"))
    for text in ("about 63 m", "more than 63 m", "Sabi 63 m; Gozo 40 m", "note 63 m"):
        with pytest.raises(parsers.ParseError):
            parsers.parse("highest_elevation", raw(parsers, text))


def test_the_columns_have_integers_where_the_source_counts(parsers: ModuleType) -> None:
    for name, spec in parsers.NUMBER_COLUMNS.items():
        if name in {"population", "airports", "merchant_ships", "mobile_subscriptions"}:
            assert spec.integer, name


#
# FINDING THE TEXT
#


def locate(
    parsers: ModuleType, column: str, profile: dict[str, Any]
) -> list[tuple[str, int | None]]:
    return [
        (r.text, r.key_year)
        for r in parsers.locate(profile, parsers.NUMBER_COLUMNS[column].locator)
    ]


def test_the_key_with_a_trailing_space(parsers: ModuleType) -> None:
    area = {"Geography": {"Area": {"total ": {"text": "5 sq km"}, "land": {"text": "4 sq km"}}}}
    assert locate(parsers, "area", area) == [("5 sq km", None)]
    assert locate(parsers, "land_area", area) == [("4 sq km", None)]
    other = {"Geography": {"Area": {"total": {"text": "5 sq km"}}}}
    assert locate(parsers, "area", other) == [("5 sq km", None)]


def test_a_field_that_a_profile_does_not_have_is_empty(parsers: ModuleType) -> None:
    assert locate(parsers, "area", {}) == []
    assert locate(parsers, "area", {"Geography": {}}) == []
    assert (
        locate(parsers, "land_area", {"Geography": {"Area": {"total ": {"text": "1 sq km"}}}}) == []
    )


def test_the_years_of_the_keys(parsers: ModuleType) -> None:
    military = {
        "Military and Security": {
            "Military expenditures": {
                "Military Expenditures 2024": {"text": "1% of GDP (2024 est.)"},
                "Military Expenditures 2025": {"text": "2% of GDP (2025 est.)"},
                "note": "ignored",
            }
        }
    }
    assert locate(parsers, "military_spending_pct_gdp", military) == [
        ("1% of GDP (2024 est.)", 2024),
        ("2% of GDP (2025 est.)", 2025),
    ]


@pytest.mark.parametrize(
    "node",
    [
        {"total ": {"text": "5 sq km"}, "total": {"text": "5 sq km"}},
        {"total ": {"text": "5 sq km"}, "wetlands": {"text": "1 sq km"}},
        {"total ": {"text": "5 sq km", "year": "2020"}},
        {"total ": 5},
        [],
    ],
)
def test_a_shape_that_the_locator_does_not_know_fails(parsers: ModuleType, node: Any) -> None:
    with pytest.raises(parsers.ParseError):
        locate(parsers, "area", {"Geography": {"Area": node}})


def test_every_text_column_finds_its_text(parsers: ModuleType) -> None:
    profile = {
        "Government": {"Capital": {"name": {"text": "Brasilia"}, "etymology": {"text": "x"}}},
        "People and Society": {
            "Languages": {
                "Languages": {"text": "Portuguese"},
                "major-language sample(s)": {"text": "y"},
            }
        },
        "Geography": {"Climate": {"text": "tropical", "note": "z"}},
    }
    found = {
        name: [r.text for r in parsers.locate(profile, locator)]
        for name, locator in parsers.TEXT_COLUMNS.items()
    }
    assert found["capital"] == ["Brasilia"] and found["languages"] == ["Portuguese"]
    assert found["climate"] == ["tropical"] and found["religions"] == []


def test_the_paths_are_the_ones_of_the_curated_table(parsers: ModuleType) -> None:
    assert parsers.NUMBER_COLUMNS["area"].locator.path == "Geography / Area / total or text"
    assert parsers.TEXT_COLUMNS["capital"].path == "Government / Capital / name"
