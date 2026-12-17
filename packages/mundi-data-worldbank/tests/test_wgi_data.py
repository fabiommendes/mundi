"""The committed wgi data, read through the core (ADR 0014)."""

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
DIMENSIONS = [
    "voice_and_accountability",
    "political_stability",
    "government_effectiveness",
    "regulatory_quality",
    "rule_of_law",
    "control_of_corruption",
]
COLUMNS = [f"{name}{suffix}" for name in DIMENSIONS for suffix in ("", "_se", "_score")]
NAMES = [f"wgi.{name}" for name in COLUMNS]

API_VALUES = [
    ("control_of_corruption", "BR", 2025, -0.3810545),
    ("control_of_corruption_se", "BR", 2025, 0.1620348),
    ("control_of_corruption_score", "BR", 2025, 40.356213),
    ("rule_of_law", "PT", 2025, 1.0464717),
    ("rule_of_law_score", "PT", 2025, 75.8750524),
    ("control_of_corruption", "DK", 2025, 2.2593721),
    ("government_effectiveness", "SO", 2025, -1.9067175),
    ("voice_and_accountability", "XK", 2025, 0.0778094),
    ("political_stability", "TW", 2025, 0.9986707),
    ("regulatory_quality", "GF", 2025, 1.0913219),
    ("political_stability", "AF", 2025, -2.0427057),
    ("voice_and_accountability", "AI", 2017, 1.0267723),
    ("voice_and_accountability_score", "MQ", 2017, 68.5838997),
]
"""Most recent values from the databank CSV (WGI_CSV.zip, built 2026-09-25), taken on 2026-12-17.
The databank has the same data as the Excel file of the source, in the shortest text for each
number; the values here are the ones that it has."""
API_HISTORIC = [
    ("voice_and_accountability", "BR", 1996, 0.1485905),
    ("voice_and_accountability_se", "BR", 1998, 0.1864656),
    ("political_stability", "BR", 2003, 0.1189511),
    ("government_effectiveness_score", "US", 2024, 78.9949802),
    ("rule_of_law", "RS", 2010, -0.4090473),
]

LATEST = {
    "voice_and_accountability": 215,
    "political_stability": 215,
    "government_effectiveness": 213,
    "regulatory_quality": 213,
    "rule_of_law": 215,
    "control_of_corruption": 215,
}
"""Countries with a most recent value. The estimate, the error and the score always come together."""
SERIES = {
    "voice_and_accountability": 5638,
    "political_stability": 5630,
    "government_effectiveness": 5539,
    "regulatory_quality": 5540,
    "rule_of_law": 5677,
    "control_of_corruption": 5574,
}
"""Economies and years with a value, for each column of the dimension."""
NO_DATA = {
    *("AQ", "AX", "BL", "BQ", "BV", "CC", "CW", "CX", "EH", "FK", "FO", "GG"),
    *("GI", "GP", "GS", "HM", "IM", "IO", "MF", "MP", "MS", "NF", "PM", "PN"),
    *("SH", "SJ", "SX", "TC", "TF", "TK", "UM", "VA", "VG", "WF", "YT"),
}
"""Countries without a value in any dimension. New Caledonia and French Polynesia have no
government effectiveness and no regulatory quality, and the World is not in the source."""
NOT_IN_ALL = {"NC", "PF"}
OLDER = {"AI": 2017, "AS": 2024, "BM": 2017, "GU": 2024, "MQ": 2017, "RE": 2017, "VI": 2017}
"""The economies whose most recent voice and accountability is not from 2025."""


@pytest.fixture(scope="module")
def latest(world: None) -> pd.DataFrame:
    """The most recent values of every country and the World."""
    return mundi.select(NAMES, [*mundi.countries().ids, "XX"])


@pytest.fixture(scope="module")
def series(world: None) -> pd.DataFrame:
    """Every value, over the countries and the years of the source."""
    return mundi.select(NAMES, mundi.countries().ids, year=range(1996, LAST_YEAR + 1))


@pytest.mark.parametrize(("column", "rid", "year", "value"), API_VALUES)
def test_most_recent_values(world: None, column: str, rid: str, year: int, value: float) -> None:
    name = f"wgi.{column}"
    assert mundi.select([name], [rid]).loc[rid, name] == pytest.approx(value, rel=1e-12)
    prov: Any = mundi.provenance(name, [rid]).loc[rid]
    assert (prov["ref"].year, prov["source_id"]) == (year, "wgi-2026")


@pytest.mark.parametrize(("column", "rid", "year", "value"), API_HISTORIC)
def test_values_of_a_year(world: None, column: str, rid: str, year: int, value: float) -> None:
    name = f"wgi.{column}"
    assert mundi.select([name], [rid], year=year)[name].tolist() == [
        pytest.approx(value, rel=1e-12)
    ]


def test_the_values_are_not_rounded(world: None) -> None:
    """The Excel file stores 17 digits: this is the value of the file, not of the databank."""
    frame = mundi.select(["wgi.regulatory_quality_se"], ["AD"], year=1996)
    assert frame["wgi.regulatory_quality_se"].tolist() == [0.49780549999999996]


def test_coverage_of_the_most_recent_values(latest: pd.DataFrame) -> None:
    countries: Any = latest.drop(index="XX")
    assert {name: int(countries[f"wgi.{name}"].notna().sum()) for name in COLUMNS} == {
        f"{name}{suffix}": n for name, n in LATEST.items() for suffix in ("", "_se", "_score")
    }
    assert set(countries.index[countries.isna().all(axis=1)]) == NO_DATA
    assert set(countries.index[countries.isna().any(axis=1)]) == NO_DATA | NOT_IN_ALL
    assert latest.loc["XX"].isna().all()


def test_coverage_of_the_series(series: pd.DataFrame) -> None:
    assert series.index.get_level_values("year").min() == 1996
    for name in DIMENSIONS:
        known: Any = series[[f"wgi.{name}{suffix}" for suffix in ("", "_se", "_score")]].notna()
        counts = set(known.sum().astype(int))
        assert counts == {SERIES[name]}, name


def test_the_years_of_the_source(series: pd.DataFrame) -> None:
    """Every two years until 2002, then every year."""
    years: Any = series.dropna(how="all").index.get_level_values("year")
    assert sorted(set(years)) == [1996, 1998, 2000, *range(2002, LAST_YEAR + 1)]


def test_every_value_is_of_a_country(
    latest: pd.DataFrame, series: pd.DataFrame, built: dict[str, Path]
) -> None:
    """``select`` reaches every row of the file."""
    with sqlite3.connect(built["wgi"]) as db:
        for name in DIMENSIONS:
            (rows,) = db.execute(f"SELECT count(*) FROM latest_{name}").fetchone()
            (values,) = db.execute(f"SELECT count({name}) FROM series").fetchone()
            assert rows == latest[f"wgi.{name}"].notna().sum(), name
            assert values == series[f"wgi.{name}"].notna().sum(), name
        empty = " AND ".join(f"{name} IS NULL" for name in DIMENSIONS)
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


def test_the_year_changes_with_the_country(world: None) -> None:
    refs: Any = mundi.provenance("wgi.voice_and_accountability", [*OLDER, "BR"])["ref"]
    assert refs.dt.year.to_dict() == {**OLDER, "BR": 2025}
    rule: Any = mundi.provenance("wgi.rule_of_law", ["AI"])["ref"]
    assert rule.dt.year.tolist() == [2025]


def test_the_error_and_the_score_share_the_year_of_the_estimate(world: None) -> None:
    for suffix in ("_se", "_score"):
        refs: Any = mundi.provenance(f"wgi.voice_and_accountability{suffix}", list(OLDER))["ref"]
        assert refs.dt.year.to_dict() == OLDER


def test_the_scales(series: pd.DataFrame) -> None:
    for name in DIMENSIONS:
        estimate: Any = series[f"wgi.{name}"].dropna()
        error: Any = series[f"wgi.{name}_se"].dropna()
        score: Any = series[f"wgi.{name}_score"].dropna()
        # The scale is about -2.5 to 2.5 and has no hard limit: the lowest value is -3.05.
        assert -3.1 < estimate.min() < -1 < 1 < estimate.max() < 3, name
        assert 0 < error.min() and error.max() < 1.5, name
        assert 0 <= score.min() < 20 and 80 < score.max() <= 100, name


def test_the_score_rises_with_the_estimate(series: pd.DataFrame) -> None:
    """The score is a linear map of the estimate in a year, so the order is the same."""
    for name in DIMENSIONS:
        year: Any = series.xs(2025, level="year")[[f"wgi.{name}", f"wgi.{name}_score"]].dropna()
        assert year[f"wgi.{name}"].rank().equals(year[f"wgi.{name}_score"].rank()), name


def test_the_committed_files_follow_the_curated_tables(wgi_prepare: ModuleType) -> None:
    """The schema files are the ones that ``prepare.py`` writes; this needs no source."""
    schemas = wgi_prepare.render_schemas(wgi_prepare.read_dimensions(wgi_prepare.ROOT))
    files = {path: path.read_text("utf-8") for path in (ROOT / "wgi" / "schema").iterdir()}
    assert {path.name.removesuffix(".schema.toml"): text for path, text in files.items()} == schemas


def test_the_readme_lists_the_dimensions(wgi_prepare: ModuleType) -> None:
    pattern = r"^\| [^|`]+ \| `[a-z_]+` \| `[a-z]{2}` \| \d+ \|$"
    table = re.findall(pattern, (ROOT / "README.md").read_text("utf-8"), re.MULTILINE)
    dimensions = wgi_prepare.read_dimensions(wgi_prepare.ROOT)
    assert sorted(table) == sorted(
        f"| {row.name} | `{row.column}` | `{row.code}` | {LATEST[row.column]} |"
        for row in dimensions
    )


def test_the_source_is_credited() -> None:
    (source,) = tomllib.loads((ROOT / "wgi" / "sources.toml").read_text("utf-8"))["source"]
    notice = " ".join((ROOT / "NOTICE").read_text("utf-8").split())
    assert source["attribution"].removesuffix(".") in notice
    assert "CC BY 4.0" in notice
    assert source["name"] == "wgi-2026" and len(source["sha256"]) == 64


def test_dropped_entities(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["wgi"]) as db:
        rows = db.execute("SELECT source_id, reason, raw FROM _mundi_dropped").fetchall()
    assert rows == [
        (
            "wgi-2026",
            "dissolved",
            "Sheet=va; Economy (code)=ANT; Economy (name)=Netherlands Antilles (former)",
        )
    ]


def test_the_economies_that_wdi_does_not_settle(wgi_prepare: ModuleType) -> None:
    """The rows of ``economies.csv`` are the whole difference between the lists of wdi and wgi."""
    rows = wgi_prepare.wdi.read_curated(wgi_prepare.ROOT, "economies", ("code", "id", "reason"))
    assert sorted(rows) == [
        ("AIA", "AI", None),
        ("ANT", None, "dissolved"),
        ("COK", "CK", None),
        ("GUF", "GF", None),
        ("JEY", "JE", None),
        ("MTQ", "MQ", None),
        ("NIU", "NU", None),
        ("REU", "RE", None),
        ("TWN", "TW", None),
    ]


def test_budget() -> None:
    assert (ROOT / "wgi" / "data" / "series.csv").stat().st_size < BUDGET


def test_verify(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "wgi"]
    assert row.disabled_reason is None
