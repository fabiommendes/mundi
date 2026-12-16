"""The committed factbook data, read through the core (ADR 0013 M6)."""

import re
import sqlite3
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

import mundi

ROOT = Path(__file__).resolve().parent.parent
BUDGET = 10_000_000
INSTALLED = 25 * 1024 * 1024
EDITION = "2026-01-22"
FIRST_RECENT = 2016

VALUES = [
    # column, region, value, year of the value (2026 is the edition: the source has no date)
    ("population", "BR", 221359387, 2025),
    ("population", "TV", 11824, 2025),
    ("population", "XX", 8057236243, 2024),
    ("population", "XK", 1977093, 2024),
    ("population", "RS", 6652212, 2024),
    ("population", "BV", 0, 2026),
    ("population", "AQ", 0, 2026),
    ("area", "BR", 8515770.0, 2026),
    ("area", "FR", 643801.0, 2026),
    ("area", "RS", 77474.0, 2026),
    ("area", "XK", 10887.0, 2026),
    ("area", "AG", 443.0, 2026),
    ("area", "FR-CP", 6.0, 2026),
    ("land_area", "FR", 640427.0, 2026),
    ("land_area", "GL", 2166086.0, 2026),
    ("water_area", "FM", 0.0, 2026),
    ("coastline", "HR", 5835.0, 2026),
    ("coastline", "HN", 823.0, 2026),
    ("coastline", "AT", 0.0, 2026),
    ("coastline", "CA", 202080.0, 2026),
    ("latitude", "BR", -10.0, 2026),
    ("longitude", "BR", -55.0, 2026),
    ("latitude", "BL", 17.9, 2026),
    ("longitude", "BL", -62.85, 2026),
    ("latitude", "FR", 46.0, 2026),
    ("latitude", "SH", -15.95, 2026),
    ("longitude", "AU", 133.0, 2026),
    ("mean_elevation", "BR", 320.0, 2026),
    ("highest_elevation", "FR", 4810.0, 2026),
    ("highest_elevation", "IL", 2236.0, 2026),
    ("highest_elevation", "SH", 2060.0, 2026),
    ("highest_elevation", "NP", 8849.0, 2026),
    ("highest_elevation", "US", 6190.0, 2026),
    ("lowest_elevation", "DE", -3.5, 2026),
    ("lowest_elevation", "JO", -431.0, 2026),
    ("lowest_elevation", "NL", -7.0, 2026),
    ("lowest_elevation", "US", -86.0, 2026),
    ("median_age", "JP", 50.2, 2025),
    ("net_migration_rate", "DE", 1.79, 2025),
    ("obesity_prevalence", "US", 36.2, 2016),
    ("alcohol_consumption_per_capita", "FR", 11.44, 2019),
    ("tobacco_use_prevalence", "FR", 28.9, 2025),
    ("agricultural_land_pct", "BR", 28.3, 2023),
    ("arable_land_pct", "BR", 6.7, 2023),
    ("forest_pct", "BR", 58.9, 2023),
    ("military_spending_pct_gdp", "US", 3.2, 2025),
    ("public_debt_pct_gdp", "JP", 215.9, 2022),
    ("electricity_consumption", "CN", 8_894_000_000_000, 2023),
    ("energy_consumption_per_capita", "US", 278_474_000, 2023),
    ("oil_production", "SA", 11_174_000, 2023),
    ("oil_reserves", "VE", 303_806_000_000, 2021),
    ("mobile_subscriptions", "IN", 1_150_000_000, 2024),
    ("airports", "BR", 5297, 2025),
    ("railways_length", "CN", 150000.0, 2021),
    ("railways_length", "DJ", 97.0, 2017),
    ("merchant_ships", "GR", 1215, 2023),
    ("merchant_ships", "MC", 1, 2026),
]
"""Taken from the text of each profile of the edition, read by hand. The GEC code of the profile
is not the region: Germany is `gm`, Austria `au`, Honduras `ho`. The last column is the year of
``mundi.provenance``."""

COVERAGE = {
    "population": 243,
    "area": 243,
    "land_area": 242,
    "water_area": 237,
    "coastline": 237,
    "latitude": 240,
    "longitude": 240,
    "mean_elevation": 169,
    "highest_elevation": 241,
    "lowest_elevation": 240,
    "irrigated_land": 110,
    "agricultural_land_pct": 238,
    "arable_land_pct": 227,
    "forest_pct": 236,
    "median_age": 229,
    "net_migration_rate": 227,
    "obesity_prevalence": 190,
    "alcohol_consumption_per_capita": 189,
    "tobacco_use_prevalence": 168,
    "military_spending_pct_gdp": 167,
    "public_debt_pct_gdp": 195,
    "electricity_consumption": 210,
    "energy_consumption_per_capita": 194,
    "oil_production": 119,
    "oil_reserves": 100,
    "mobile_subscriptions": 219,
    "airports": 231,
    "railways_length": 82,
    "merchant_ships": 187,
}
"""Regions with a value."""
TEXTS = {
    "capital": 231,
    "government_type": 235,
    "languages": 235,
    "religions": 233,
    "ethnic_groups": 234,
    "climate": 242,
    "terrain": 241,
    "natural_resources": 241,
}
NAMES = [f"factbook.{name}" for name in COVERAGE]
TEXT_NAMES = [f"factbook.{name}" for name in TEXTS]
DROPPED = {"at", "ax", "cr", "dx", "ee", "oo", "pf", "pg", "xo", "xq", "zh", "zn"}


@pytest.fixture(scope="module")
def latest(world: None) -> pd.DataFrame:
    """The numbers and the texts of every region that has a value."""
    ids = [*mundi.countries().ids, "XX", "FR-CP"]
    return mundi.select([*NAMES, *TEXT_NAMES], ids)


@pytest.mark.parametrize(("column", "rid", "value", "year"), VALUES)
def test_most_recent_values(world: None, column: str, rid: str, value: float, year: int) -> None:
    name = f"factbook.{column}"
    assert mundi.select([name], [rid]).loc[rid, name] == pytest.approx(value, rel=1e-12)
    prov: Any = mundi.provenance(name, [rid]).loc[rid]
    assert (prov["ref"].year, prov["source_id"]) == (year, "factbook-2026-01-22")
    assert (str(prov["ref"])[:10] == EDITION) == (year == 2026)


def test_whole_numbers_stay_whole(world: None) -> None:
    """Counts and energy use the plain unit: the source writes 1.15 billion."""
    frame: Any = mundi.select(["factbook.population", "factbook.mobile_subscriptions"], ["IN"])
    assert frame.dtypes.astype(str).tolist() == ["Int64", "Int64"]
    assert frame.loc["IN", "factbook.mobile_subscriptions"] == 1_150_000_000


def test_coverage(latest: pd.DataFrame) -> None:
    frame: Any = latest
    assert {name: int(frame[f"factbook.{name}"].notna().sum()) for name in COVERAGE} == COVERAGE
    assert {name: int(frame[f"factbook.{name}"].notna().sum()) for name in TEXTS} == TEXTS


def test_every_value_is_in_the_select(latest: pd.DataFrame, built: dict[str, Path]) -> None:
    """``select`` reaches every row of the file."""
    with sqlite3.connect(built["factbook"]) as db:
        for name in COVERAGE:
            (rows,) = db.execute(f"SELECT count(*) FROM latest_{name}").fetchone()
            assert rows == latest[f"factbook.{name}"].notna().sum(), name
        (rows,) = db.execute("SELECT count(*) FROM descriptions").fetchone()
        assert rows == 242


def test_regions_with_several_profiles(world: None) -> None:
    """PS is gz and we, SJ is sv and jn, UM is um, wq and bq (ADR 0013)."""
    names = ["factbook.population", "factbook.area", "factbook.land_area", "factbook.coastline"]
    frame: Any = mundi.select(names, ["PS", "SJ", "UM"])
    # PS: both profiles have a value of 2025. SJ: Jan Mayen has no permanent inhabitants, with no
    # date, so there is no sum of a year. UM: the profile of the seven islands has no population.
    assert frame.loc["PS"].tolist() == [3310554 + 2184652, 5860 + 360, 5640 + 360, 40.0]
    assert frame.loc["SJ"].isna().tolist() == [True, False, False, False]
    assert frame.loc["SJ", names[1:]].tolist() == [62045 + 377, 62045 + 377, 3587 + 124.1]
    # UM: no total area in the profile of the islands; emergent land 22.41 + 6.5 + 5.4, and
    # coastlines 85.7 (the seven islands) + 19.3 + 8.
    assert frame.loc["UM"].isna().tolist() == [True, True, False, False]
    assert frame.loc["UM", names[2:]].tolist() == [pytest.approx(34.31), pytest.approx(113.0)]


def test_a_column_that_does_not_add_up_is_missing_for_regions_with_several_profiles(
    world: None,
) -> None:
    names = [f"factbook.{name}" for name in ("latitude", "highest_elevation", "median_age")]
    names += ["factbook.capital", "factbook.climate", "factbook.irrigated_land"]
    frame: Any = mundi.select(names, ["PS", "SJ", "UM"])
    assert frame.isna().all().all()


def test_a_note_that_covers_another_region_with_a_value_leaves_the_value_out(world: None) -> None:
    """Gaza Strip and West Bank say their numbers include both; France includes Monaco."""
    names = ["factbook.electricity_consumption", "factbook.mobile_subscriptions"]
    assert mundi.select(names, ["PS"]).isna().all().all()
    frame: Any = mundi.select(["factbook.merchant_ships"], ["FR", "MC", "GB"])
    assert frame["factbook.merchant_ships"].isna().tolist() == [True, False, False]
    assert frame.loc["GB", "factbook.merchant_ships"] == 868, "the Channel Islands have no value"


def test_the_same_figure_for_two_regions_is_left_out_of_both(world: None) -> None:
    """Saint Martin is one island with two regions, and both profiles give its coastline."""
    assert mundi.select(["factbook.coastline"], ["SX", "MF"]).isna().all().all()
    assert mundi.select(["factbook.irrigated_land"], ["PS"]).isna().all().all()


def test_a_value_over_the_age_limit_is_left_out(world: None) -> None:
    """The irrigated land of Egypt is from 2012, and the lava dome of Montserrat from 2015. The
    obesity of the United States is from 2016, which is 10 years before the edition."""
    assert mundi.select(["factbook.irrigated_land"], ["EG"]).isna().all().all()
    assert mundi.select(["factbook.highest_elevation"], ["MS"]).isna().all().all()
    assert mundi.select(["factbook.obesity_prevalence"], ["US"]).iloc[0, 0] == 36.2


def test_no_value_is_older_than_the_limit(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["factbook"]) as db:
        years = [int(ref[:4]) for (ref,) in db.execute("SELECT ref FROM _mundi_prov")]
    assert min(years) == FIRST_RECENT and max(years) == 2026


def test_the_methods_of_provenance(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["factbook"]) as db:
        rows = dict(db.execute("SELECT ref, method FROM _mundi_prov").fetchall())
    assert rows.pop(EDITION) == "observed"
    assert set(rows.values()) == {"estimated"}


def test_texts_have_no_html(latest: pd.DataFrame) -> None:
    for name in TEXT_NAMES:
        for text in latest[name].dropna():
            assert not re.search(r"</?[A-Za-z!]|&[A-Za-z#0-9]+;|\s{2}|\xa0", text), text
            assert text == text.strip()
    names = ["factbook.capital", "factbook.government_type"]
    assert latest.loc["BR", names].tolist() == ["Brasília", "federal presidential republic"]
    assert latest.loc["SH", "factbook.capital"] == "Jamestown"
    assert latest.loc["FR", "factbook.climate"].startswith("metropolitan France: generally cool")
    assert "French Guiana: gold deposits" in latest.loc["FR", "factbook.natural_resources"]
    assert latest.loc["JE", "factbook.languages"].startswith("English (official) 94.5%")


def test_a_percentage_goes_from_0_to_100(latest: pd.DataFrame) -> None:
    for name in NAMES:
        if name.endswith(("_pct", "_prevalence", "_pct_gdp")):
            values: Any = latest[name].dropna()
            assert 0 <= values.min() and values.max() <= 250, name  # public debt can pass 100
            if name.endswith(("_land_pct", "_prevalence")):
                assert values.max() <= 100, name


def test_the_countries_that_the_profiles_do_not_cover(latest: pd.DataFrame) -> None:
    """Åland, Bonaire and the overseas regions of France are not profiles of the source."""
    missing = {"AX", "BQ", "GF", "GP", "MQ", "RE", "YT"}
    countries: Any = latest.drop(index=["XX", "FR-CP"])
    assert set(countries.index[countries.isna().all(axis=1)]) == missing


def test_the_committed_files_follow_the_curated_tables(factbook_prepare: ModuleType) -> None:
    """The schema files are the ones that ``prepare.py`` writes; this needs no source."""
    schemas = factbook_prepare.render_schemas(factbook_prepare.read_columns(factbook_prepare.ROOT))
    files = {path: path.read_text("utf-8") for path in (ROOT / "factbook" / "schema").iterdir()}
    assert {path.name.removesuffix(".schema.toml"): text for path, text in files.items()} == schemas


def test_the_readme_lists_the_columns(factbook_prepare: ModuleType) -> None:
    text = (ROOT / "README.md").read_text("utf-8")
    table = re.findall(r"^\| `.*", text, re.MULTILINE)
    columns = factbook_prepare.read_columns(factbook_prepare.ROOT)
    assert table == [
        (
            f"| `{row.column}` | {row.unit} | {row.source} | {COVERAGE[row.column]} |"
            if row.kind == "number"
            else f"| `{row.column}` | {row.source} | {TEXTS[row.column]} |"
        )
        for row in sorted(columns, key=lambda row: row.kind != "number")
    ]


def test_the_readme_counts_the_curated_texts(factbook_prepare: ModuleType) -> None:
    rows = list(factbook_prepare._read_texts(factbook_prepare.ROOT).values())  # pyright: ignore[reportPrivateUsage]
    assert (len(rows), sum(row.value is not None for row in rows)) == (65, 44)
    text = " ".join((ROOT / "README.md").read_text("utf-8").split())
    assert "That table has 65 rows: 44 give a value and 21 say why there is none." in text
    notes = factbook_prepare._read_notes(factbook_prepare.ROOT)  # pyright: ignore[reportPrivateUsage]
    assert f"every note of the fields that feed a number, {len(notes)} in all" in text


def test_dropped_profiles(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["factbook"]) as db:
        rows = db.execute("SELECT reason, raw FROM _mundi_dropped").fetchall()
    assert {raw.split(";")[0] for _, raw in rows} == {f"profile={code}" for code in DROPPED}
    reasons = {reason.split(":")[0] for reason, _ in rows}
    assert reasons == {
        "ocean",
        "supranational union",
        "no region",
        "military base",
        "disputed islands",
    }


def test_gec_codes_are_not_iso(factbook_prepare: ModuleType) -> None:
    profiles = factbook_prepare._read_profiles(factbook_prepare.ROOT)  # pyright: ignore[reportPrivateUsage]
    assert {code: profiles[code].id for code in ("gm", "au", "sf", "ho", "ez")} == {
        "gm": "DE",
        "au": "AT",
        "sf": "ZA",
        "ho": "HN",
        "ez": "CZ",
    }
    assert len(profiles) == 261


def test_the_source_is_pinned(factbook_prepare: ModuleType) -> None:
    import tomllib

    (source,) = tomllib.loads((ROOT / "factbook" / "sources.toml").read_text("utf-8"))["source"]
    assert source["sha256"] == "97130321cdc123d81c9f83940b22f6d3e10d12290a01a295240a704cfa35d175"
    assert source["url"].endswith("/783ed27f7a1116663c10e7b39d162d0c4500505d")
    assert source["revision"] == EDITION and source["license"] == "CC0 1.0"


def test_budget(built: dict[str, Path]) -> None:
    sizes = [path.stat().st_size for path in (ROOT / "factbook" / "data").glob("*.csv")]
    assert max(sizes) < BUDGET
    assert built["factbook"].stat().st_size < INSTALLED


def test_verify(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "factbook"]
    assert row.disabled_reason is None
