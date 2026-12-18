"""The committed codps data, built against the real spine and read through the core (ADR 0015).

The known values were read off the pinned CSV files with a separate script (the ``csv`` module
on the raw text), not copied from the committed tables. The sources are not available here, so
these constants are the check. They are compared without any tolerance.
"""

import csv
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import mundi
from mundi import _providers

ROOT = Path(__file__).resolve().parent.parent
CODPS = ROOT / "codps"
BUDGET = 1_000_000
THRESHOLD_WARNING = (
    "[dropped_threshold] _mundi_dropped: source 'codps-ecu-adm1': 1 dropped of 25 (0.0400), "
    "threshold 0.04"
)

COUNTRIES = [
    "AR",
    "BO",
    "CL",
    "CO",
    "CR",
    "CU",
    "DO",
    "EC",
    "SV",
    "GT",
    "HN",
    "HT",
    "MX",
    "NI",
    "PA",
    "PY",
    "PE",
    "UY",
    "VE",
]
CENSUS = {"PA", "VE"}
YEARS = {
    **dict.fromkeys(["AR", "CR"], 2021),
    **dict.fromkeys(["BO", "CL"], 2022),
    **dict.fromkeys(["DO", "PY", "UY"], 2023),
    **dict.fromkeys(["EC", "NI"], 2020),
    **dict.fromkeys(["CU", "SV", "GT", "HN", "HT", "MX", "PE"], 2024),
    "CO": 2025,
    "PA": 2023,
    "VE": 2011,
}
# the units of the spine that no file has
NO_UNIT = {"PA-NT", "PE-LMA", "VE-W"}

# column, region, value as the source writes it (the sum of two groups where the text says so)
VALUES = [
    ("population", "AR", 45808747),
    ("pop_f_0_4", "AR", 1795495),
    ("pop_m_0_4", "AR", 1903318),
    ("pop_f_100", "AR", 8835),
    ("population", "AR-B", 17709598),
    ("pop_f_65_69", "AR-B", 363531),
    ("census_population", "VE", 27225775),
    ("census_pop_f_65", "VE", 894002),
    ("census_pop_m_0_4", "VE", 1254093),
    ("census_population", "PA", 4064445),
    ("census_population", "PA-1", 159228),
    ("census_population_f", "PA-1", 79290),
    ("census_population_m", "PA-1", 79938),
    ("census_pop_f_0_4", "PA-1", 10260),
    ("population", "PE-LIM", 11304993),
    ("population", "DO-40", 4116946),
    ("pop_f_80", "DO-40", 31278),
    ("population", "EC", 17510643),
    ("pop_f_0_4", "EC", 161825 + 648654),
    ("population", "MX-CMX", 9204018),
    ("pop_f_80", "MX-CMX", 77643 + 73607),
    ("population", "UY", 3566539),
    ("population_f", "UY", 1835590),
    ("population", "GT-01", 3679326),
    ("population", "CR-SJ", 1673683),
    ("pop_f_80", "CR-SJ", None),
]


@pytest.fixture(scope="module")
def world(
    built: tuple[Path, Path, list[str]], built_codps: tuple[Path, list[str]]
) -> Iterator[None]:
    """The core sees the real spine and the built codps file, and nothing else."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
        _providers._set_registry({"mundi": built[0], "codps": built_codps[0]})  # pyright: ignore[reportPrivateUsage]
        yield
        _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


@pytest.fixture(scope="module")
def frame(world: None) -> pd.DataFrame:
    path = CODPS / "data" / "current.csv"
    return pd.read_csv(path, index_col="id", dtype=str, na_values=[r"\N"], keep_default_na=False)


def curated(name: str) -> list[dict[str, str]]:
    with (CODPS / "curated" / f"{name}.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.mark.parametrize(("column", "rid", "value"), VALUES)
def test_known_values(world: None, column: str, rid: str, value: int | None) -> None:
    got = mundi.select([f"codps.{column}"], [rid])[f"codps.{column}"].iloc[0]
    if value is None:
        assert pd.isna(got)
    else:
        assert got == value


def test_the_table_has_the_countries_and_their_units(frame: pd.DataFrame) -> None:
    assert len(frame) == 370
    assert [i for i in frame.index if "-" not in i] == sorted(COUNTRIES)
    assert len(frame.columns) == 1 + 2 * (3 + 2 * 23) - 1 + 1  # id is the index; _prov stays
    assert frame.index.is_unique


def test_a_region_has_projections_or_census_counts_never_both(frame: pd.DataFrame) -> None:
    plain = [c for c in frame.columns if c.startswith(("pop_", "population"))]
    census = [c for c in frame.columns if c.startswith("census_")]
    assert plain and len(plain) == len(census)
    cells: Any = frame
    for rid, row in cells.iterrows():
        country = str(rid).split("-")[0]
        has_plain, has_census = row[plain].notna().any(), row[census].notna().any()
        assert has_plain != has_census, rid
        assert has_census == (country in CENSUS), rid


def test_the_nature_of_each_country_is_curated_with_its_evidence() -> None:
    rows = {row["id"]: row for row in curated("countries")}
    assert sorted(rows) == sorted(COUNTRIES)
    assert {i for i, r in rows.items() if r["nature"] == "census"} == CENSUS
    assert all(len(r["evidence"]) > 80 for r in rows.values())
    assert {i: int(r["year"]) for i, r in rows.items()} == YEARS


def test_every_unit_of_the_spine_has_a_value_or_is_listed(world: None, frame: pd.DataFrame) -> None:
    listed = {row["id"] for row in curated("missing")}
    assert listed == NO_UNIT
    for country in COUNTRIES:
        kids = {r.id for r in mundi.region(country).children() if r.admin_level == 1}
        assert kids - listed <= set(frame.index), country
        assert not kids & listed - NO_UNIT
    assert not NO_UNIT & set(frame.index)


def test_the_curated_names_are_the_ones_of_the_spine(world: None) -> None:
    units = curated("units")
    for row in units:
        if row["id"] != r"\N":
            region = mundi.region(row["id"])
            assert region.name == row["spine_name"], (row["pcode"], row["name"])
            assert region.parent_id == row["country"], row["id"]
    assert len(units) == 352 and sum(r["id"] == r"\N" for r in units) == 1


def test_the_units_add_up_to_the_country_but_for_the_dropped_zone(frame: pd.DataFrame) -> None:
    columns = [c for c in frame.columns if c != "_prov"]
    numbers: Any = frame[columns].astype("Int64")
    for country in COUNTRIES:
        units = numbers[numbers.index.str.startswith(f"{country}-")]
        total = units.sum(min_count=1)
        mine = numbers.loc[country]
        gap = (mine - total).dropna()
        # EC: the undelimited zone is in the country and in no unit. NI: no gap.
        if country == "EC":
            assert gap["population"] == 41907
        else:
            assert (gap == 0).all(), (country, gap[gap != 0])


def test_female_plus_male_is_the_total_but_for_the_listed_exceptions(frame: pd.DataFrame) -> None:
    excused = {row["country"] for row in curated("exceptions") if row["check"] == "sex_total"}
    assert excused == {"PY", "UY"}
    cells: Any = frame
    for rid, row in cells.iterrows():
        country = str(rid).split("-")[0]
        prefix = "census_" if country in CENSUS else ""
        total, female, male = (int(row[f"{prefix}population{s}"]) for s in ("", "_f", "_m"))
        assert total == female + male or country in excused, rid


def test_the_open_columns_are_the_sum_of_the_published_groups(frame: pd.DataFrame) -> None:
    """Argentina has the groups to 95_99 and 100+; Venezuela only 65+."""
    ar = frame.loc["AR"].astype("Int64")
    ages = [f"pop_f_{lo}_{lo + 4}" for lo in range(65, 100, 5)]
    assert ar[ages].sum() + ar["pop_f_100"] == ar["pop_f_65"]
    assert ar["pop_f_80"] == ar[ages[3:]].sum() + ar["pop_f_100"]
    assert frame.loc["GT", ["pop_f_80", "pop_f_100"]].isna().all()
    assert frame.loc["VE", ["census_pop_f_80", "census_pop_f_100"]].isna().all()


def test_provenance_gives_the_method_and_the_reference_date(world: None) -> None:
    p = mundi.provenance("codps.population", ["AR", "EC"])
    assert p["method"].tolist() == ["projected", "projected"]
    assert [str(d)[:10] for d in p["ref"]] == ["2021-12-31", "2020-12-31"]
    v = mundi.provenance("codps.census_population", ["VE", "PA"])
    assert v["method"].tolist() == ["observed", "observed"]
    assert [str(d)[:10] for d in v["ref"]] == ["2011-10-30", "2023-01-08"]
    assert p["license"].iloc[0] == "CC BY 3.0 IGO"
    assert "Humanitarian Data Exchange" in p["attribution"].iloc[0]


def test_the_dropped_unit_has_its_reason() -> None:
    (row,) = curated_dropped()
    assert row["source_id"] == "codps-ecu-adm1" and row["reason"] == "undelimited_zone"
    assert "EC90" in row["raw"] and "41907" in row["raw"]


def curated_dropped() -> list[dict[str, str]]:
    with (CODPS / "data" / "_dropped.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_every_file_is_pinned_with_its_licence_and_year() -> None:
    entries = tomllib.loads((CODPS / "sources.toml").read_text("utf-8"))["source"]
    countries = {row["iso3"]: row for row in curated("countries")}
    assert sorted(e["name"] for e in entries) == sorted(
        f"codps-{iso}-{level}" for iso in countries for level in ("adm0", "adm1")
    )
    for entry in entries:
        assert len(entry["sha256"]) == 64 and entry["kind"] == "http"
        assert entry["url"].startswith("https://data.humdata.org/dataset/")
        assert entry["license"] == "CC BY 3.0 IGO"
        assert entry["license_status"] == "attribution-required"
        assert "Humanitarian Data Exchange" in entry["attribution"]
        assert entry["retrieved"] == "2026-12-17"
        assert entry["revision"] == countries[entry["name"].split("-")[1]]["year"]
    assert len({e["sha256"] for e in entries}) == len(entries)


def test_the_attribution_is_in_the_notice() -> None:
    notice = " ".join((ROOT / "NOTICE").read_text("utf-8").split())
    assert "COD-PS" in notice and "CC BY-IGO" in notice and "Modified by mundi" in notice


def test_every_csv_is_under_the_budget() -> None:
    sizes = {p.name: p.stat().st_size for p in (CODPS / "data").glob("*.csv")}
    assert max(sizes.values()) < BUDGET, sizes


def test_verify(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "codps"]
    assert row.disabled_reason is None


def test_the_only_build_warning_is_the_dropped_zone_at_its_limit(
    built_codps: tuple[Path, list[str]],
) -> None:
    assert built_codps[1] == [THRESHOLD_WARNING]
