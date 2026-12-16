"""The committed wdi data, read through the core (ADR 0013 M5)."""

import csv
import re
import sqlite3
import tomllib
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

import mundi

ROOT = Path(__file__).resolve().parent.parent
BUDGET = 10_000_000
LAST_YEAR, FIRST_RECENT = 2025, 2016

API_VALUES = [
    ("life_expectancy", "BR", 2024, 76.023),
    ("life_expectancy", "PT", 2024, 82.3829268292683),
    ("life_expectancy", "XK", 2024, 78.222),
    ("under5_mortality", "BR", 2024, 14.2),
    ("under5_mortality", "NG", 2024, 115.6),
    ("gdp", "BR", 2025, 2279920092492.13),
    ("gdp", "CN", 2025, 19498039388042.6),
    ("gini", "BR", 2024, 50.3),
    ("gini", "AT", 2023, 31.2),
    ("gini", "US", 2024, 41.8),
    ("poverty_rate", "BR", 2024, 3.0),
    ("poverty_rate", "XX", 2024, 10.1),
    ("literacy_rate", "BR", 2024, 94.7399978637695),
    ("literacy_rate", "GN", 2018, 39.6199989318848),
    ("physicians_per_1000", "BR", 2023, 2.357),
    ("physicians_per_1000", "CU", 2021, 9.542),
    ("internet_users_pct", "XK", 2018, 89.4430319735),
    ("co2_per_capita", "BR", 2024, 2.31826466114939),
    ("land_area", "BR", 2024, 8358140.0),
    ("land_area", "RS", 2024, 87588.7),
]
"""Most recent values from https://api.worldbank.org/v2/, taken on 2026-12-16. The API was already
one release ahead of the file, so these are values that did not change between the two."""
API_HISTORIC = [
    ("fertility_rate", "KR", 1960, 5.994),
    ("fertility_rate", "BR", 1960, 6.051),
    ("literacy_rate", "GN", 2010, 25.3099994659424),
    ("gini", "BR", 2020, 48.8),
    ("gdp", "CN", 2024, 18729668435848.0),
]

COVERAGE = {
    "basic_sanitation_access": 213,
    "basic_water_access": 214,
    "birth_rate": 216,
    "co2_per_capita": 203,
    "death_rate": 216,
    "diabetes_prevalence": 209,
    "education_spending_pct_gdp": 190,
    "electricity_access": 214,
    "exports_pct_gdp": 187,
    "fertility_rate": 216,
    "gdp": 211,
    "gdp_constant": 208,
    "gdp_growth": 210,
    "gdp_per_capita": 211,
    "gdp_per_capita_ppp": 199,
    "gdp_ppp": 199,
    "gini": 147,
    "gni_per_capita": 203,
    "health_spending_pct_gdp": 193,
    "health_spending_per_capita": 193,
    "hiv_prevalence": 153,
    "hospital_beds_per_1000": 157,
    "imports_pct_gdp": 187,
    "infant_mortality": 196,
    "inflation": 190,
    "internet_users_pct": 207,
    "labor_force_participation": 186,
    "land_area": 215,
    "life_expectancy": 216,
    "life_expectancy_f": 216,
    "life_expectancy_m": 216,
    "literacy_rate": 119,
    "maternal_mortality": 194,
    "measles_immunization": 193,
    "nurses_per_1000": 196,
    "physicians_per_1000": 187,
    "poverty_rate": 147,
    "tuberculosis_incidence": 208,
    "under5_mortality": 196,
    "unemployment_rate": 186,
    "urban_population_pct": 216,
}
"""Countries with a most recent value."""
NO_DATA = {
    *(
        "AI",
        "AQ",
        "AX",
        "BL",
        "BQ",
        "BV",
        "CC",
        "CK",
        "CX",
        "EH",
        "FK",
        "GF",
        "GG",
        "GP",
        "GS",
        "HM",
    ),
    *(
        "IO",
        "JE",
        "MQ",
        "MS",
        "NF",
        "NU",
        "PM",
        "PN",
        "RE",
        "SH",
        "SJ",
        "TF",
        "TK",
        "TW",
        "UM",
        "VA",
    ),
    *("WF", "YT"),
}
"""Countries that the World Bank has no values for, or not apart (GG and JE)."""
NAMES = [f"wdi.{name}" for name in COVERAGE]


@pytest.fixture(scope="module")
def latest(world: None) -> pd.DataFrame:
    """The most recent values and the income group of every country and the World."""
    return mundi.select([*NAMES, "wdi.income"], [*mundi.countries().ids, "XX"])


@pytest.fixture(scope="module")
def series(world: None) -> pd.DataFrame:
    """Every value, over the countries, the World and the years of the source."""
    return mundi.select(NAMES, [*mundi.countries().ids, "XX"], year=range(1960, LAST_YEAR + 1))


@pytest.mark.parametrize(("column", "rid", "year", "value"), API_VALUES)
def test_most_recent_values(world: None, column: str, rid: str, year: int, value: float) -> None:
    name = f"wdi.{column}"
    assert mundi.select([name], [rid]).loc[rid, name] == pytest.approx(value, rel=1e-12)
    prov: Any = mundi.provenance(name, [rid]).loc[rid]
    assert (prov["ref"].year, prov["source_id"]) == (year, "wdi-2026-11-11")


@pytest.mark.parametrize(("column", "rid", "year", "value"), API_HISTORIC)
def test_values_of_a_year(world: None, column: str, rid: str, year: int, value: float) -> None:
    name = f"wdi.{column}"
    frame = mundi.select([name], [rid], year=year)
    assert frame[name].tolist() == [pytest.approx(value, rel=1e-12)]


def test_coverage(latest: pd.DataFrame) -> None:
    countries: Any = latest.drop(index="XX")
    assert {name: int(countries[f"wdi.{name}"].notna().sum()) for name in COVERAGE} == COVERAGE
    assert set(countries.index[countries.isna().all(axis=1)]) == NO_DATA
    world = latest.loc["XX"]
    assert set(world.index[world.isna()]) == {"wdi.gini", "wdi.income"}


def test_every_value_is_of_a_country_or_the_world(
    latest: pd.DataFrame, series: pd.DataFrame, built: dict[str, Path]
) -> None:
    """``select`` reaches every row of the file."""
    with sqlite3.connect(built["wdi"]) as db:
        for name in COVERAGE:
            (rows,) = db.execute(f"SELECT count(*) FROM latest_{name}").fetchone()
            (values,) = db.execute(f"SELECT count({name}) FROM series").fetchone()
            assert rows == latest[f"wdi.{name}"].notna().sum(), name
            assert values == series[f"wdi.{name}"].notna().sum(), name
        empty = " AND ".join(f"{name} IS NULL" for name in COVERAGE)
        assert db.execute(f"SELECT count(*) FROM series WHERE {empty}").fetchone() == (0,)


def test_the_most_recent_value_is_the_last_of_the_series(
    latest: pd.DataFrame, series: pd.DataFrame
) -> None:
    for name in NAMES:
        known: Any = series[name].dropna().reset_index()
        last = known.sort_values("year").groupby("id").tail(1).set_index("id")
        recent = last[last["year"] >= FIRST_RECENT].sort_index()
        mine: Any = latest[name].dropna().sort_index()
        assert mine.index.tolist() == recent.index.tolist(), name
        assert mine.tolist() == recent[name].tolist(), name
        refs: Any = mundi.provenance(name, mine.index.tolist())["ref"]
        assert refs.dt.year.tolist() == recent["year"].tolist(), name


def test_a_value_over_the_age_limit_is_only_in_the_series(world: None) -> None:
    """The last survey of Algeria is from 2011."""
    old: Any = mundi.select(["wdi.gini"], ["DZ"], year=[2011, *range(FIRST_RECENT, 2026)])
    assert old["wdi.gini"].dropna().index.tolist() == [("DZ", 2011)]
    assert mundi.select(["wdi.gini"], ["DZ"])["wdi.gini"].isna().tolist() == [True]


def test_income(latest: pd.DataFrame) -> None:
    """The counts are those of the World Bank for the fiscal year 2027, without CHI (high)."""
    income: Any = latest["wdi.income"]
    assert income.value_counts().to_dict() == {
        "high": 85,
        "upper_middle": 59,
        "lower_middle": 47,
        "low": 25,
    }
    assert income[["BR", "ET", "IN", "PT", "VE", "XK"]].tolist() == [
        "upper_middle",
        "low",
        "lower_middle",
        "high",
        "lower_middle",
        "upper_middle",
    ]
    assert str(mundi.provenance("wdi.income", ["BR"]).loc["BR", "ref"])[:10] == "2026-07-01"


def test_percentages_go_from_0_to_100(series: pd.DataFrame) -> None:
    for name in NAMES:
        values: Any = series[name].dropna()
        if name.endswith(("_access", "_prevalence", "poverty_rate", "literacy_rate", "users_pct")):
            assert 0 <= values.min() and 1 < values.max() <= 100, name


def test_the_committed_files_follow_the_curated_tables(wdi_prepare: ModuleType) -> None:
    """The schema files are the ones that ``prepare.py`` writes; this needs no source."""
    schemas = wdi_prepare.render_schemas(wdi_prepare.read_indicators(wdi_prepare.ROOT))
    files = {path: path.read_text("utf-8") for path in (ROOT / "wdi" / "schema").iterdir()}
    assert {path.name.removesuffix(".schema.toml"): text for path, text in files.items()} == schemas


def test_the_readme_lists_the_columns(wdi_prepare: ModuleType) -> None:
    table = re.findall(r"^\| `.*", (ROOT / "README.md").read_text("utf-8"), re.MULTILINE)
    assert table == [
        f"| `{row.column}` | {row.unit} | `{row.code}` | {COVERAGE[row.column]} | {row.producers} |"
        for row in wdi_prepare.read_indicators(wdi_prepare.ROOT)
    ]


def test_every_producer_is_credited(wdi_prepare: ModuleType) -> None:
    (source,) = tomllib.loads((ROOT / "wdi" / "sources.toml").read_text("utf-8"))["source"]
    notice = " ".join((ROOT / "NOTICE").read_text("utf-8").split())
    for row in wdi_prepare.read_indicators(wdi_prepare.ROOT):
        for producer in row.producers.split("; "):
            assert producer in source["attribution"] and producer in notice, producer


def test_dropped_entities(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["wdi"]) as db:
        rows = db.execute("SELECT reason, raw FROM _mundi_dropped").fetchall()
    assert len(rows) == 49
    assert {raw.split(";")[0] for reason, raw in rows if reason != "aggregate"} == {
        "Country Code=CHI",
        "Country Code=INX",
    }


def test_the_notes_of_economies(wdi_prepare: ModuleType) -> None:
    """Only Kosovo and the World have an id that the ISO code does not give."""
    with (ROOT / "wdi" / "curated" / "economies.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert {r["code"] for r in rows if r["id"] != r"\N" and r["note"] != r"\N"} == {"WLD", "XKX"}


def test_budget() -> None:
    assert (ROOT / "wdi" / "data" / "series.csv").stat().st_size < BUDGET


def test_verify(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "wdi"]
    assert row.disabled_reason is None
