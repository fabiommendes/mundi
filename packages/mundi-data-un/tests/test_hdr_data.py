"""The committed hdr data, built against the real spine and read through the core (ADR 0014).

The known values were read off the pinned CSV of the Human Development Report 2026 with a
separate script (the ``csv`` module on the raw text), not copied from the committed tables. The
source is not available here, so these constants are the check. They are compared without any
tolerance: the values are those of the source, not rounded.
"""

import csv
import re
import sqlite3
import tomllib
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

import mundi
from mundi import _providers

ROOT = Path(__file__).resolve().parent.parent
BUDGET = 10_000_000
LAST_YEAR, FIRST_RECENT = 2025, 2016

# column, region, year, value as the source writes it
VALUES = [
    ("hdi", "BR", 2025, "0.798"),
    ("hdi", "PT", 2025, "0.892"),
    ("hdi", "NO", 2025, "0.973"),
    ("hdi", "XX", 2025, "0.764"),
    ("hdi_f", "BR", 2025, "0.797097117"),
    ("hdi_m", "BR", 2025, "0.794896328"),
    ("ihdi", "BR", 2025, "0.642"),
    ("ihdi", "XX", 2025, "0.6"),
    ("gdi", "BR", 2025, "1.003"),
    ("gii", "BR", 2025, "0.376"),
    ("phdi", "BR", 2025, "0.712"),
    ("expected_schooling_years", "BR", 2025, "16.11895943"),
    ("mean_schooling_years", "BR", 2025, "8.743487522"),
    ("life_expectancy", "BR", 2025, "76.2"),
    ("life_expectancy", "PT", 2025, "82.716"),
    ("gni_per_capita_ppp", "BR", 2025, "19226.02899"),
    ("gni_per_capita_ppp", "NO", 2025, "111359.6137"),
    ("hdi", "SS", 2025, "0.41"),
]
HISTORIC = [
    ("hdi", "BR", 1990, "0.654"),
    ("hdi", "PT", 1990, "0.751"),
    ("hdi", "NO", 1990, "0.874"),
    ("life_expectancy", "AD", 1990, "78.961"),
    ("gni_per_capita_ppp", "AD", 1991, "49681.45974"),
    ("hdi", "AF", 2024, "0.501"),
    ("ihdi", "PT", 2010, "0.722"),
    ("ihdi", "SY", 2015, "0.405"),
]
RANKS = [
    ("IS", 1, "very_high"),
    ("NO", 2, "very_high"),
    ("PT", 43, "very_high"),
    ("CN", 74, "very_high"),
    ("BR", 83, "high"),
    ("CO", 83, "high"),
    ("AZ", 83, "high"),
    ("IN", 127, "high"),
    ("AF", 182, "low"),
    ("SS", 193, "low"),
]

COVERAGE = {
    "expected_schooling_years": 195,
    "gdi": 184,
    "gii": 181,
    "gni_per_capita_ppp": 193,
    "hdi": 193,
    "hdi_f": 184,
    "hdi_m": 184,
    "ihdi": 176,
    "life_expectancy": 195,
    "mean_schooling_years": 193,
    "phdi": 156,
}
"""Countries with a most recent value. The World has all of them."""
SERIES_VALUES = {
    "expected_schooling_years": 6741,
    "gdi": 5330,
    "gii": 4998,
    "gni_per_capita_ppp": 6905,
    "hdi": 6401,
    "hdi_f": 5330,
    "hdi_m": 5330,
    "ihdi": 2472,
    "life_expectancy": 7056,
    "mean_schooling_years": 6532,
    "phdi": 5308,
}
"""Non-null values of the table series, the World included."""
NAMES = [f"hdr.{name}" for name in COVERAGE]


@pytest.fixture(scope="module")
def world(built: tuple[Path, Path, list[str]], built_hdr: tuple[Path, list[str]]) -> Iterator[None]:
    """The core sees the real spine and the built hdr file, and nothing else."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
        _providers._set_registry({"mundi": built[0], "hdr": built_hdr[0]})  # pyright: ignore[reportPrivateUsage]
        yield
        _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


@pytest.fixture(scope="module")
def latest(world: None) -> pd.DataFrame:
    """The most recent values, the rank and the group of every country and the World."""
    return mundi.select([*NAMES, "hdr.hdi_rank", "hdr.hdi_group"], [*mundi.countries().ids, "XX"])


@pytest.fixture(scope="module")
def series(world: None) -> pd.DataFrame:
    """Every value, over the countries, the World and the years of the source."""
    return mundi.select(NAMES, [*mundi.countries().ids, "XX"], year=range(1990, LAST_YEAR + 1))


@pytest.mark.parametrize(("column", "rid", "year", "text"), VALUES)
def test_most_recent_values(world: None, column: str, rid: str, year: int, text: str) -> None:
    name = f"hdr.{column}"
    assert mundi.select([name], [rid]).loc[rid, name] == float(text)
    prov: Any = mundi.provenance(name, [rid]).loc[rid]
    assert (prov["ref"].year, prov["source_id"]) == (year, "hdr-2026")


@pytest.mark.parametrize(("column", "rid", "year", "text"), HISTORIC)
def test_values_of_a_year(world: None, column: str, rid: str, year: int, text: str) -> None:
    name = f"hdr.{column}"
    assert mundi.select([name], [rid], year=year)[name].tolist() == [float(text)]


@pytest.mark.parametrize(("rid", "rank", "group"), RANKS)
def test_rank_and_group(world: None, rid: str, rank: int, group: str) -> None:
    got: Any = mundi.select(["hdr.hdi_rank", "hdr.hdi_group"], [rid])
    assert got.loc[rid, "hdr.hdi_rank"] == rank
    assert got.loc[rid, "hdr.hdi_group"] == group
    for name in ("hdr.hdi_rank", "hdr.hdi_group"):
        ref: Any = mundi.provenance(name, [rid]).loc[rid, "ref"]
        assert str(ref)[:10] == "2025-12-31"


def test_coverage(latest: pd.DataFrame) -> None:
    countries: Any = latest.drop(index="XX")
    assert {n: int(countries[f"hdr.{n}"].notna().sum()) for n in COVERAGE} == COVERAGE
    world = latest.loc["XX"]
    assert world[NAMES].notna().all()
    assert world[["hdr.hdi_rank", "hdr.hdi_group"]].isna().all()
    assert int(countries[NAMES].notna().any(axis=1).sum()) == 195


def test_every_value_is_of_a_country_or_the_world(
    latest: pd.DataFrame, series: pd.DataFrame, hdr_file: Path
) -> None:
    """``select`` reaches every row of the file."""
    with sqlite3.connect(hdr_file) as db:
        for name in COVERAGE:
            (rows,) = db.execute(f"SELECT count(*) FROM latest_{name}").fetchone()
            (values,) = db.execute(f"SELECT count({name}) FROM series").fetchone()
            assert rows == latest[f"hdr.{name}"].notna().sum(), name
            assert values == series[f"hdr.{name}"].notna().sum() == SERIES_VALUES[name], name
        empty = " AND ".join(f"{name} IS NULL" for name in COVERAGE)
        assert db.execute(f"SELECT count(*) FROM series WHERE {empty}").fetchone() == (0,)
        (ranked,) = db.execute("SELECT count(*) FROM ranking").fetchone()
        assert ranked == latest["hdr.hdi_rank"].notna().sum() == 193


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
    """The last value of the inequality-adjusted HDI of Syria is of 2015."""
    old: Any = mundi.select(["hdr.ihdi"], ["SY"], year=[2015, *range(FIRST_RECENT, 2026)])
    assert old["hdr.ihdi"].dropna().index.tolist() == [("SY", 2015)]
    assert mundi.select(["hdr.ihdi"], ["SY"])["hdr.ihdi"].isna().tolist() == [True]


def test_the_rank_follows_the_hdi_and_the_group_follows_the_limits(latest: pd.DataFrame) -> None:
    ranked: Any = latest.dropna(subset=["hdr.hdi_rank"]).sort_values(["hdr.hdi_rank", "hdr.hdi"])
    assert ranked["hdr.hdi_rank"].is_monotonic_increasing
    assert (ranked.groupby("hdr.hdi_rank")["hdr.hdi"].nunique() == 1).all()
    assert ranked.sort_values("hdr.hdi_rank")["hdr.hdi"].is_monotonic_decreasing
    limits = {"very_high": 0.8, "high": 0.7, "medium": 0.55, "low": 0.0}
    for group, limit in limits.items():
        members: Any = ranked.loc[ranked["hdr.hdi_group"] == group, "hdr.hdi"]
        assert (members >= limit).all(), group
    assert ranked["hdr.hdi_group"].value_counts().to_dict() == {
        "very_high": 82,
        "high": 45,
        "medium": 41,
        "low": 25,
    }
    assert list(latest["hdr.hdi_group"].cat.categories) == ["very_high", "high", "medium", "low"]


def test_ranks_start_at_1_and_end_at_the_number_of_countries(latest: pd.DataFrame) -> None:
    ranks: Any = latest["hdr.hdi_rank"].dropna()
    assert (ranks.min(), ranks.max(), len(ranks)) == (1, 193, 193)


def test_the_values_have_the_range_of_their_unit(series: pd.DataFrame) -> None:
    for name in ("hdi", "hdi_f", "hdi_m", "ihdi", "gii", "phdi"):
        values: Any = series[f"hdr.{name}"].dropna()
        assert 0 < values.min() and values.max() < 1, name
    life: Any = series["hdr.life_expectancy"].dropna()
    assert (life.min(), life.idxmin()) == (12.158, ("RW", 1994))
    assert life.max() < 90
    income: Any = series["hdr.gni_per_capita_ppp"].dropna()
    assert income.min() > 100


def test_the_committed_files_follow_the_curated_tables(hdr_prepare_module: ModuleType) -> None:
    """The schema files are the ones that ``prepare.py`` writes; this needs no source."""
    prepare = hdr_prepare_module
    schemas = prepare.render_schemas(prepare.read_indicators(prepare.ROOT))
    files = {path: path.read_text("utf-8") for path in (ROOT / "hdr" / "schema").iterdir()}
    assert {path.name.removesuffix(".schema.toml"): text for path, text in files.items()} == schemas


def test_the_price_base_of_the_income_is_in_the_unit_and_the_doc(
    hdr_prepare_module: ModuleType,
) -> None:
    (row,) = [r for r in hdr_prepare_module.read_indicators(ROOT / "hdr") if r.code == "gnipc"]
    assert row.unit == "2021 PPP$" and "2021" in row.indicator and "2021" in row.doc


def test_the_readme_lists_the_columns(hdr_prepare_module: ModuleType) -> None:
    text = (ROOT / "README.md").read_text("utf-8").split("\n## hdr\n")[1].split("\n## ")[0]
    table = re.findall(r"^\| `.*", text, re.MULTILINE)
    assert table == [
        f"| `{row.column}` | {row.unit} | `{row.code}` | {COVERAGE[row.column]} |"
        for row in hdr_prepare_module.read_indicators(ROOT / "hdr")
    ]


def test_the_attribution_names_the_report() -> None:
    entries = tomllib.loads((ROOT / "hdr" / "sources.toml").read_text("utf-8"))["source"]
    notice = " ".join((ROOT / "NOTICE").read_text("utf-8").split())
    for entry in entries:
        assert entry["license"] == "CC BY 3.0 IGO"
        assert "Human Development Report 2026" in entry["attribution"]
    assert "Human Development Report 2026" in notice and "CC BY 3.0 IGO" in notice
    assert "Modified by mundi" in notice


def test_dropped_entities(hdr_file: Path) -> None:
    with sqlite3.connect(hdr_file) as db:
        rows = db.execute("SELECT reason, raw FROM _mundi_dropped ORDER BY row").fetchall()
    assert len(rows) == 10
    assert {reason for reason, _ in rows} == {"aggregate"}
    assert [raw.split(";")[0] for _, raw in rows] == [
        f"iso3=ZZ{letter}.{code}"
        for letter, code in zip(
            "ABCDEFGHIJ",
            ["VHHD", "HHD", "MHD", "LHD", "AS", "EAP", "ECA", "LAC", "SA", "SSA"],
            strict=True,
        )
    ]


def test_the_notes_of_entities() -> None:
    """Only the World has an id that the ISO code does not give."""
    with (ROOT / "hdr" / "curated" / "entities.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 206
    assert {r["code"] for r in rows if r["id"] != r"\N" and r["note"] != r"\N"} == {"ZZK.WORLD"}


def test_the_territory_is_declared() -> None:
    for path in (ROOT / "hdr" / "schema").glob("*.schema.toml"):
        if path.name.startswith(("series", "latest_", "ranking")):
            table = tomllib.loads(path.read_text("utf-8"))
            assert table["territory_basis"] == "as_reported", path.name
            assert table["overlap_basis"] == "listed", path.name


def test_budget() -> None:
    assert (ROOT / "hdr" / "data" / "series.csv").stat().st_size < BUDGET


def test_verify(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "hdr"]
    assert row.disabled_reason is None
