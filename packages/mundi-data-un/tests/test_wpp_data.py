"""The built ``wpp`` file against the real spine (ADR 0004, 0008; issue wpp provider).

The known values below were read off the two pinned source files with a separate script (the
``csv`` module and ``Decimal`` on the raw text, thousands times 1000), not copied from the
committed tables. The source files are not available here, so these constants are the check.
"""

import sqlite3
from pathlib import Path

import pandas as pd
import pytest
from mundi_build.writer import open_built

import mundi
from mundi._verify import verify_files  # pyright: ignore[reportPrivateUsage]

pytestmark = pytest.mark.usefixtures("world")

YEARS = range(1950, 2101)
BIN_STARTS = range(0, 101, 5)
SEXES = ("m", "f")
LICENCE = "CC BY 3.0 IGO"
DOWNLOADS = "https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20(Standard)/"


def bin_column(sex: str, start: int) -> str:
    return f"wpp.pop_{sex}_{start}_{start + 4}" if start < 100 else f"wpp.pop_{sex}_100"


BIN_COLUMNS = {sex: [bin_column(sex, s) for s in BIN_STARTS] for sex in SEXES}
ALL_BINS = [c for sex in SEXES for c in BIN_COLUMNS[sex]]


def value(region: str, column: str, year: int) -> int:
    got = mundi.select([column], [region], year=year)[column].iloc[0]
    assert not pd.isna(got)
    return int(got)


def rows(wpp_file: Path, sql: str, *args: object) -> list[tuple[object, ...]]:
    con = open_built(wpp_file)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


@pytest.fixture(scope="module")
def population() -> pd.DataFrame:
    """The 237 countries or areas of WPP and the world, every year, the total and the 42 bins."""
    ids = [*mundi.regions(type="country").ids, "XX"]
    everything = mundi.select(["wpp.population", *ALL_BINS], ids, year=YEARS)
    return everything.loc[everything["wpp.population"].notna().groupby("id").transform("any")]


#
# BUILD AND METADATA
#


def test_the_build_passes_validation_without_warnings(
    wpp_file: Path, built_wpp: tuple[Path, list[str]]
) -> None:
    assert built_wpp[1] == []
    assert rows(wpp_file, "SELECT value FROM _mundi_meta WHERE key = 'provider'") == [("wpp",)]


def test_verify_is_clean_with_the_spine_wesp_and_wpp(
    spine_file: Path, wesp_file: Path, wpp_file: Path
) -> None:
    report = verify_files({"mundi": spine_file, "wesp": wesp_file, "wpp": wpp_file})
    assert report.ok, str(report)
    assert set(report.findings) == {"mundi", "wesp", "wpp"}
    assert mundi.verify().ok


def test_both_sources_show_the_licence_and_the_attribution() -> None:
    (info,) = [p for p in mundi.providers() if p.provider == "wpp"]
    assert info.disabled_reason is None
    assert {(s, lic, status) for s, lic, _, status in info.licenses} == {
        ("wpp-2024", LICENCE, "attribution-required"),
        ("wpp-2024-togo-update", LICENCE, "attribution-required"),
    }
    for _, _, attribution, _ in info.licenses:
        assert attribution is not None
        assert "World Population Prospects 2024" in attribution
        assert "Population Division" in attribution


def test_kosovo_is_declared_as_listed_on_every_table(wpp_file: Path) -> None:
    """Serbia excludes Kosovo and both are WPP areas, so both sides of the spine's
    territorial_overlap carry values: the columns must say Kosovo is counted on its own."""
    found = rows(
        wpp_file,
        "SELECT DISTINCT table_name, overlap_basis, territory_basis FROM _mundi_columns"
        " ORDER BY table_name",
    )
    assert found == [
        (table, "listed", "current")
        for table in ("current", "series", "series_female", "series_male")
    ]
    assert value("RS", "wpp.population", 2023) == 6_773_201
    assert value("XK", "wpp.population", 2023) == 1_700_035


def test_columns_universes_and_units(wpp_file: Path) -> None:
    found = rows(
        wpp_file,
        "SELECT table_name, universe, kind, count(*), min(dtype), max(dtype) FROM _mundi_columns"
        " GROUP BY table_name ORDER BY table_name",
    )
    assert found == [
        ("current", "region", "table", 44, "Int64", "string"),
        ("series", "historic", "table", 3, "Int64", "string"),
        ("series_female", "historic", "frame", 23, "Int64", "string"),
        ("series_male", "historic", "frame", 23, "Int64", "string"),
    ]
    units = rows(wpp_file, "SELECT DISTINCT unit FROM _mundi_columns WHERE dtype = 'Int64'")
    assert set(units) == {(None,), ("persons",)}  # `year` has no unit


def test_the_sources_are_pinned_by_hash(wpp_file: Path) -> None:
    found = rows(wpp_file, "SELECT source_id, sha256, url FROM _mundi_sources ORDER BY 1")
    assert found == [
        (
            "wpp-2024",
            "a04d7d1486a5eb2832cc812d599448f0a71e8ac9e1e7e6fa4066673d6a2487cd",
            DOWNLOADS + "CSV_FILES/WPP2024_PopulationByAge5GroupSex_Medium.csv.gz",
        ),
        (
            "wpp-2024-togo-update",
            "eb7846bf5d937ee15060198e1130e770b885e58c24035b314966681ed929ca9f",
            DOWNLOADS + "WPP2024_CSV_files_update.zip",
        ),
    ]


#
# VALUES CHECKED AGAINST THE SOURCE
#


@pytest.mark.parametrize(
    ("region", "year", "column", "expected"),
    [
        ("CN", 2023, "wpp.population", 1_422_584_932),
        ("NA", 2023, "wpp.population", 2_963_094),  # ISO2 "NA" is not a missing value
        ("AF", 1950, "wpp.population", 7_776_178),
        ("US", 2100, "wpp.population", 421_278_890),
        ("BR", 2020, "wpp.pop_m_0_4", 7_179_426),
        ("JP", 2023, "wpp.pop_f_100", 103_321),
        ("JP", 2023, "wpp.pop_m_90_94", 580_399),
        ("TG", 2026, "wpp.pop_m_0_4", 619_782),
        ("RS", 2023, "wpp.population", 6_773_201),
        ("XK", 2023, "wpp.population", 1_700_035),
    ],
)
def test_known_values_of_the_series(region: str, year: int, column: str, expected: int) -> None:
    assert value(region, column, year) == expected


def test_known_totals_by_sex() -> None:
    for region, year, male, female in [
        ("CN", 2023, 725_223_289, 697_361_645),
        ("NA", 2023, 1_447_110, 1_515_987),
        ("BR", 2020, 102_844_470, 105_816_368),
    ]:
        frame = mundi.select(ALL_BINS, [region], year=year)
        assert frame[BIN_COLUMNS["m"]].sum(axis=1).iloc[0] == male
        assert frame[BIN_COLUMNS["f"]].sum(axis=1).iloc[0] == female


def test_the_reference_year_is_2026() -> None:
    brazil = mundi.region("BR")
    assert brazil["wpp.population"] == 213_562_669
    assert mundi.region("IN")["wpp.pop_f_15_19"] == 60_111_402
    assert mundi.region("TG")["wpp.pop_m_0_4"] == 619_782
    assert mundi.region("TG")["wpp.population"] == 8_780_005
    frame = mundi.regions(["BR", "IN"]).to_dataframe(["wpp.population", *ALL_BINS])
    series = mundi.select(["wpp.population", *ALL_BINS], ["BR", "IN"], year=2026)
    pd.testing.assert_frame_equal(frame, series, check_dtype=False)


def test_the_togo_correction_of_january_2026_is_in_the_data() -> None:
    """The file of July 2024 has 9,089,740 for Togo in 2022; the interim update, 8,068,617
    (the 2022 census counted 8.2 million). Aggregates are not updated by the source."""
    assert value("TG", "wpp.population", 2022) == 8_068_617
    assert value("TG", "wpp.population", 2023) == 8_223_850


def test_the_world_is_the_sum_of_the_countries_not_the_stale_world_row(
    population: pd.DataFrame,
) -> None:
    """WPP's World row of 2023 is 8,091,734,934 and does not have the Togo correction (9,304,338
    before, 8,223,850 after). The sum of the corrected countries is that row minus the change of
    Togo, up to the rounding of the source (the countries differ from the row by up to 338)."""
    world = population.xs("XX", level="id")
    countries = population.drop(index="XX", level="id").groupby("year").sum(min_count=1)
    pd.testing.assert_frame_equal(world, countries, check_dtype=False, check_names=False)  # pyright: ignore[reportArgumentType]
    assert abs(8_091_734_934 - 1_080_488 - int(world.loc[2023, "wpp.population"])) <= 400
    assert world.loc[2023, "wpp.population"] == 8_090_654_637


#
# SHAPE AND CONSISTENCY
#


def test_every_region_has_every_year_and_bin(population: pd.DataFrame) -> None:
    ids = population.index.get_level_values("id").unique()
    countries = mundi.regions(type="country").ids
    absent = set(countries) - set(ids)
    assert absent == {  # WPP has no row for them: uninhabited, or part of another country
        "AQ", "AX", "BV", "CC", "CX", "GS", "HM", "IO", "NF", "PN", "SJ", "TF", "UM"
    }  # fmt: skip
    assert len(ids) == 238 and "XX" in ids
    assert population.shape == (238 * 151, 43)
    assert not population.isna().any().any()
    assert (population.dtypes == "Int64").all()
    assert set(mundi.regions(ids.drop("XX")).to_dataframe(["type"])["type"]) == {"country"}


def test_male_and_female_bins_add_up_to_the_total_within_the_published_difference(
    population: pd.DataFrame,
) -> None:
    """WPP rounds each published figure on its own, so the sums differ by up to 15 persons."""
    by_sex = population[BIN_COLUMNS["m"]].sum(axis=1) + population[BIN_COLUMNS["f"]].sum(axis=1)
    gap = (by_sex - population["wpp.population"]).abs()
    assert 0 < gap.drop(index="XX", level="id").max() <= 15
    assert gap.xs("XX", level="id").max() <= 15 * 237  # the sum of the countries' differences


def test_the_estimates_and_the_medium_variant_form_one_series(population: pd.DataFrame) -> None:
    china = population.xs("CN", level="id")["wpp.population"]
    assert china.index.is_unique and china.index.is_monotonic_increasing
    assert china.loc[2023] == 1_422_584_932
    assert china.loc[2024] > 0 and china.loc[2100] > 0


def test_the_same_name_is_the_reference_year_without_year_and_a_series_with_it() -> None:
    """`wpp.population` exists in both universes (ADR 0009, D8): the call picks one."""
    assert mundi.select(["wpp.population"], ["BR"])["wpp.population"].iloc[0] == 213_562_669
    series = mundi.select(["wpp.population"], ["BR"], year=[2020, 2026])["wpp.population"]
    assert series.loc[("BR", 2026)] == 213_562_669
    assert series.loc[("BR", 2020)] != series.loc[("BR", 2026)]


def test_bin_columns_work_in_the_filters_of_the_region_universe() -> None:
    """Names ending in a number, such as `pop_m_100`, are ordinary names for the DSL."""
    assert {"JP", "BR"} <= set(mundi.regions(wpp__pop_f_100__ge=1, type="country").ids)
    assert "BR" in mundi.countries(wpp__population__gt=200_000_000).ids
    assert "AR" not in mundi.countries(wpp__population__gt=200_000_000).ids
    assert "BR" in mundi.regions(**{"wpp.pop_m_0_4__gt": 1_000_000}).ids  # pyright: ignore[reportArgumentType]
    assert mundi.region("BR")["wpp.pop_m_100"] > 0


#
# PROVENANCE
#


def test_provenance_tells_estimates_projections_togo_and_the_derived_world(
    wpp_file: Path,
) -> None:
    def prov(table: str, region: str, year: int | None = None) -> tuple[object, ...]:
        where = "id = ?" + (" AND year = ?" if year else "")
        args = (region, year) if year else (region,)
        (row,) = rows(
            wpp_file,
            f"SELECT source_id, ref, method FROM {table} JOIN _mundi_prov ON prov = _prov"
            f" WHERE {where}",
            *args,
        )
        return row

    assert prov("series", "BR", 2023) == ("wpp-2024", "2023-07-01", "estimated")
    assert prov("series", "BR", 2024) == ("wpp-2024", "2024-07-01", "projected")
    assert prov("series", "TG", 2022) == ("wpp-2024-togo-update", "2022-07-01", "estimated")
    assert prov("series", "XX", 2023) == ("wpp-2024", "2023-07-01", "derived:sum_children")
    assert prov("series_male", "TG", 2100) == ("wpp-2024-togo-update", "2100-07-01", "projected")
    assert prov("current", "BR") == ("wpp-2024", "2026-07-01", "projected")
    assert prov("current", "XX") == ("wpp-2024", "2026-07-01", "derived:sum_children")


def test_mundi_provenance_reads_the_same_records(wpp_file: Path) -> None:
    """Togo comes from the interim update, the world is derived, years from 2024 are projected."""
    frame = mundi.provenance("wpp.population", ["BR", "TG", "XX"], year=[2023, 2024])
    methods = frame["method"].to_numpy().reshape(3, 2).tolist()
    assert methods == [
        ["estimated", "projected"],
        ["estimated", "projected"],
        ["derived:sum_children", "derived:sum_children"],
    ]
    sources = frame["source_id"].to_numpy().reshape(3, 2).tolist()
    assert sources == [["wpp-2024"] * 2, ["wpp-2024-togo-update"] * 2, ["wpp-2024"] * 2]
    assert frame.loc[("TG", 2024), "ref"] == pd.Timestamp("2024-07-01")
    assert set(frame["provider"]) == {"wpp"}
    assert set(frame["license"]) == {LICENCE}
    assert set(frame["license_status"]) == {"attribution-required"}
    assert frame["attribution"].str.len().min() > 0

    current = mundi.provenance("wpp.population", ["BR", "XX"])
    assert current["method"].tolist() == ["projected", "derived:sum_children"]
    assert current["ref"].tolist() == [pd.Timestamp("2026-07-01")] * 2
    assert mundi.provenance("wpp.pop_m_0_4", ["TG"], year=2100)["method"].tolist() == ["projected"]


def test_the_file_is_read_only_and_has_no_stray_tables(wpp_file: Path) -> None:
    con = sqlite3.connect(f"file:{wpp_file}?mode=ro", uri=True)
    try:
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        con.close()
    assert {"series", "series_male", "series_female", "current"} <= names
    assert not {"region", "relation", "classification"} & names
