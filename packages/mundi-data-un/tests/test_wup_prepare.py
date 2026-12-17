"""``wup/prepare.py`` on a small hand-written source; no network."""

import csv
import gzip
import io
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

HEADER = [
    "LocID",
    "Location",
    "Notes",
    "ISO3_Code",
    "ISO2_Code",
    "City_Code",
    "City_Name",
    "Capital",
    "Year",
    "PWCent_Latitude",
    "PWCent_Longitude",
    "Pop_plausibility",
    "Pop_1Jan",
    "AREA_km2_1Jan",
    "BU_km2_1Jan",
    "BU_m2_per_capita_1Jan",
    "percPop_1Jan",
    "percAREA_km2_1Jan",
    "percBU_km2_1Jan",
    "TimeMid",
    "Pop",
    "AREA_km2",
    "Pop_density",
    "BU_km2",
    "BU_m2_per_capita",
    "percPop",
    "percAREA_km2",
    "percBU_km2",
    "Pop_rate",
    "AREA_km2_rate",
    "BU_km2_rate",
    "percPop_rate",
    "percAREA_km2_rate",
    "percBU_km2_rate",
]
COUNTRIES = {
    "BR": ("76", "Brazil", "BRA"),
    "JP": ("392", "Japan", "JPN"),
    "XK": ("412", "Kosovo (under UNSC res. 1244)", "XKX"),
}
IN_THE_SPINE = {"BR", "JP", "XK"}
CODES = {"BRA": "BR", "JPN": "JP", "76": "BR", "392": "JP"}


class Spine:
    def resolve(self, code: str, /) -> str | None:
        return CODES.get(code)

    def is_country(self, rid: str, /) -> bool | None:
        return True if rid in IN_THE_SPINE else None


def line(
    code: int,
    year: int,
    *,
    country: str = "BR",
    name: str = "Alfa",
    pop: str = "100.5",
    **extra: str,
) -> dict[str, str]:
    loc, location, iso3 = COUNTRIES[country]
    row = dict.fromkeys(HEADER, "0")
    row.update(
        LocID=loc, Location=location, Notes="", ISO3_Code=iso3, ISO2_Code=country,
        City_Code=str(code), City_Name=name, Capital="0", Year=str(year),
        PWCent_Latitude="-1.5", PWCent_Longitude="2.5", Pop_plausibility="High",
        TimeMid=f"{year}.5", Pop=pop, AREA_km2="10", Pop_density="10050", BU_km2="3.25",
    )  # fmt: skip
    row.update(extra)
    return row


def years(code: int, first: int, last: int, **kwargs: Any) -> list[dict[str, str]]:
    return [line(code, year, **kwargs) for year in range(first, last + 1)]


@pytest.fixture
def prepare(wup_prepare_module: ModuleType) -> ModuleType:
    return wup_prepare_module


def source(tmp_path: Path, rows: list[dict[str, str]], header: list[str] = HEADER) -> Path:
    out = io.StringIO()
    writer = csv.DictWriter(out, header, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    path = tmp_path / "cities.csv.gz"
    path.write_bytes(gzip.compress(("\ufeff" + out.getvalue()).encode("utf-8")))
    return path


def run(prepare: ModuleType, tmp_path: Path, rows: list[dict[str, str]]) -> dict[str, pd.DataFrame]:
    release = prepare.read_release(source(tmp_path, rows))
    return prepare.prepare(prepare.ROOT, release, Spine())


def cells(frame: pd.DataFrame) -> list[tuple[Any, ...]]:
    values: Any = frame.astype(object)
    return sorted(values.where(values.notna(), None).itertuples(index=False, name=None))


def fails(prepare: ModuleType, tmp_path: Path, rows: list[dict[str, str]], message: str) -> None:
    with pytest.raises(prepare.PrepareError, match=message):
        run(prepare, tmp_path, rows)


GOOD = [
    *years(7, 1999, 2027, name="Tōkyō (Tokyo)", country="JP", Capital="1"),
    *years(12141, 2030, 2033, name="Beta", pop="50.861"),
]


def test_the_series_has_the_years_of_the_steps_only(prepare: ModuleType, tmp_path: Path) -> None:
    series = run(prepare, tmp_path, GOOD)["series"]
    assert [(r[0], r[1]) for r in cells(series)] == [
        ("XX-WUP:12141", 2030),
        *(("XX-WUP:7", y) for y in (2000, 2005, 2010, 2015, 2020, 2025)),
    ]


def test_the_population_is_the_pop_times_1000_as_an_integer(
    prepare: ModuleType, tmp_path: Path
) -> None:
    rows = [*years(1, 2024, 2026, pop="41913.86"), *years(2, 2024, 2026, pop="0.05")]
    rows += years(3, 2024, 2026, pop="1234567.891")
    got = {r[0]: r[1] for r in cells(run(prepare, tmp_path, rows)["current"])}
    assert got == {"XX-WUP:1": 41_913_860, "XX-WUP:2": 50, "XX-WUP:3": 1_234_567_891}
    series = run(prepare, tmp_path, rows)["series"]
    assert str(series["population"].dtype) == "Int64"


def test_a_population_with_a_fourth_decimal_fails(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, years(1, 2024, 2026, pop="1.0001"), "whole number of persons")


def test_current_has_the_cities_with_2025_and_their_columns(
    prepare: ModuleType, tmp_path: Path
) -> None:
    (row,) = cells(run(prepare, tmp_path, GOOD)["current"])
    assert row == ("XX-WUP:7", 100_500, 10.0, 10050.0, 3.25, -1.5, 2.5, True, "high", 2025)


def test_the_region_has_every_city_with_its_country(prepare: ModuleType, tmp_path: Path) -> None:
    frames = run(prepare, tmp_path, GOOD)
    assert cells(frames["region"]) == [
        ("XX-WUP:12141", "Beta", "city", "BR", None, "12141", None, None, 2025),
        ("XX-WUP:7", "Tōkyō", "city", "JP", None, "7", None, None, 2025),
    ]
    assert cells(frames["relation"]) == [
        ("XX-WUP:12141", "BR", "wup_country", 2025),
        ("XX-WUP:7", "JP", "wup_country", 2025),
    ]


@pytest.mark.parametrize(
    ("text", "capital", "expected"),
    [
        ("Tōkyō (Tokyo)", True, ("Tōkyō", "Tokyo")),
        ("Tōkyō (Tokyo)", False, ("Tōkyō (Tokyo)", None)),
        ("Frankfurt (Oder)", False, ("Frankfurt (Oder)", None)),
        ("Shīr Khān (3)", False, ("Shīr Khān (3)", None)),
        ("Wien (Vienna)", True, ("Wien", "Vienna")),
        ("Berne (Bern)", True, ("Berne", "Bern")),
        ("Paris", True, ("Paris", None)),
        ("A (B) (C)", True, ("A (B)", "C")),
        ("东京", True, ("东京", None)),
        ("Donostia / San Sebastián", True, ("Donostia / San Sebastián", None)),
    ],
)
def test_the_rule_of_the_names(
    prepare: ModuleType, text: str, capital: bool, expected: tuple[str, str | None]
) -> None:
    assert prepare.split_name(text, capital=capital) == expected


def test_the_alias_of_a_capital_is_a_common_name(prepare: ModuleType, tmp_path: Path) -> None:
    assert cells(run(prepare, tmp_path, GOOD)["aliases"]) == [
        ("Tokyo", "common_name", "XX-WUP:7", None, "wup-2025", 2025)
    ]


def test_a_city_flagged_as_capital_in_one_year_only_is_split(
    prepare: ModuleType, tmp_path: Path
) -> None:
    rows = years(7, 2000, 2030, name="Roma (Rome)")
    rows[3]["Capital"] = "1"
    assert cells(run(prepare, tmp_path, rows)["aliases"])[0][0] == "Rome"


def test_names_are_normalized_to_nfc(prepare: ModuleType, tmp_path: Path) -> None:
    rows = years(1, 2025, 2025, name="Sa\u0303o Paulo")
    (row,) = cells(run(prepare, tmp_path, rows)["region"])
    assert row[1] == "São Paulo"


def test_two_cities_with_one_name_keep_two_ids(prepare: ModuleType, tmp_path: Path) -> None:
    rows = [*years(1, 2025, 2025, name="Campo Grande"), *years(2, 2025, 2025, name="Campo Grande")]
    assert [r[1] for r in cells(run(prepare, tmp_path, rows)["region"])] == ["Campo Grande"] * 2


def test_the_provenance_is_estimated_up_to_2025_and_projected_after(
    prepare: ModuleType, tmp_path: Path
) -> None:
    prov = run(prepare, tmp_path, GOOD)["_prov"]
    assert [(r[0], r[2], r[3]) for r in cells(prov)][:3] == [
        (1975, "1975-07-01", "estimated"),
        (1980, "1980-07-01", "estimated"),
        (1985, "1985-07-01", "estimated"),
    ]
    methods = {r[0]: r[3] for r in cells(prov)}
    assert methods[2025] == "estimated" and methods[2030] == "projected"
    assert methods[2050] == "projected" and len(methods) == 16
    series = run(prepare, tmp_path, GOOD)["series"]
    assert series["_prov"].tolist() == series["year"].tolist()


def test_a_city_in_one_country_only(prepare: ModuleType, tmp_path: Path) -> None:
    rows = [line(1, 2000), line(1, 2001, country="JP")]
    fails(prepare, tmp_path, rows, "city 1 is 'Alfa' in JP")


def test_a_city_with_two_names(prepare: ModuleType, tmp_path: Path) -> None:
    rows = [line(1, 2000), line(1, 2001, name="Beta")]
    fails(prepare, tmp_path, rows, "city 1 is 'Beta' in BR, not 'Alfa'")


def test_a_gap_in_the_years(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000), line(1, 2002)], "have a gap")


def test_a_repeated_year(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000), line(1, 2000)], "repeats the year 2000")


def test_a_year_out_of_the_range(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2051)], "not in 1975 to 2050")
    fails(prepare, tmp_path, [line(1, 1974)], "not in 1975 to 2050")


def test_a_code_of_six_digits_or_zero(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(100_000, 2000)], "City_Code 100000 is not of 1 to 99999")
    fails(prepare, tmp_path, [line(0, 2000)], "City_Code 0 is not of 1 to 99999")


def test_a_code_that_is_not_a_number(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000, City_Code="1a")], "City_Code is not a whole number")


def test_the_time_is_the_middle_of_the_year(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000, TimeMid="2000.0")], "TimeMid is '2000.0'")


def test_a_capital_flag_that_is_not_0_or_1(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000, Capital="2")], "Capital is '2'")


def test_an_unknown_plausibility(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000, Pop_plausibility="Zero")], "Pop_plausibility 'Zero'")


def test_a_population_or_area_that_is_not_positive(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000, pop="0")], "must be positive")
    fails(prepare, tmp_path, [line(1, 2000, AREA_km2="0")], "must be positive")


def test_a_value_that_is_not_a_number(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000, AREA_km2="x")], "AREA_km2 is not a number")
    fails(prepare, tmp_path, [line(1, 2000, PWCent_Latitude="nan")], "not finite")


def test_a_country_with_two_spellings(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000), line(2, 2000, Location="Brasil")], "the country BR")


def test_a_country_that_is_not_in_the_spine(prepare: ModuleType, tmp_path: Path) -> None:
    COUNTRIES["ZZ"] = ("999", "Zedland", "ZZZ")
    try:
        fails(prepare, tmp_path, [line(1, 2000, country="ZZ")], "ZZ .Zedland.: ZZ is not a current")
    finally:
        del COUNTRIES["ZZ"]


def test_a_country_whose_codes_disagree(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, [line(1, 2000, ISO3_Code="JPN")], "ISO3_Code JPN is JP, not BR")
    fails(prepare, tmp_path, [line(1, 2000, LocID="392")], "LocID 392 is JP, not BR")


def test_kosovo_is_excused_from_the_numeric_codes(prepare: ModuleType, tmp_path: Path) -> None:
    (row,) = cells(run(prepare, tmp_path, [line(1, 2025, country="XK")])["region"])
    assert row[3] == "XK"


def test_a_new_column_fails(prepare: ModuleType, tmp_path: Path) -> None:
    header = [*HEADER, "Extra"]
    path = source(tmp_path, [], header)
    with pytest.raises(prepare.PrepareError, match="column 'Extra', which is not read"):
        prepare.read_release(path)


def test_a_missing_column_fails(prepare: ModuleType, tmp_path: Path) -> None:
    path = source(tmp_path, [], [c for c in HEADER if c != "Pop"])
    with pytest.raises(prepare.PrepareError, match="no column 'Pop'"):
        prepare.read_release(path)


def test_an_excuse_for_a_column_that_is_gone(prepare: ModuleType, tmp_path: Path) -> None:
    path = source(tmp_path, [], [c for c in HEADER if c != "Notes"])
    with pytest.raises(prepare.PrepareError, match="NOT_SHIPPED: Notes is not a column"):
        prepare.read_release(path)


def test_a_row_with_the_wrong_number_of_fields(prepare: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "cities.csv.gz"
    path.write_bytes(gzip.compress((",".join(HEADER) + "\n1,2\n").encode()))
    with pytest.raises(prepare.PrepareError, match="2 fields, not 34"):
        prepare.read_release(path)


def test_a_file_that_is_not_a_gzip(prepare: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "cities.csv.gz"
    path.write_text("not a gzip")
    with pytest.raises(prepare.PrepareError, match="not a gzip"):
        prepare.read_release(path)


def test_a_source_without_2025_fails(prepare: ModuleType, tmp_path: Path) -> None:
    fails(prepare, tmp_path, years(1, 2000, 2004), "no city has a row in 2025")


def test_the_problems_are_listed_together(prepare: ModuleType, tmp_path: Path) -> None:
    rows = [line(1, 2000, Capital="7"), line(2, 2000, pop="x")]
    with pytest.raises(prepare.PrepareError, match=r"2 problem\(s\)"):
        run(prepare, tmp_path, rows)


def test_the_same_source_gives_the_same_files(prepare: ModuleType, tmp_path: Path) -> None:
    frames = run(prepare, tmp_path, GOOD)
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    first = prepare.write(prepare.ROOT, frames, tmp_path / "one")
    again = prepare.write(prepare.ROOT, run(prepare, tmp_path, GOOD), tmp_path / "two")
    assert first == again
    for path in first:
        assert (tmp_path / "one" / path).read_bytes() == (tmp_path / "two" / path).read_bytes()
    assert {p.name for p in first} == {
        "_prov.csv", "aliases.csv", "current.csv", "region.csv", "relation.csv", "series.csv",
    }  # fmt: skip


def test_the_committed_files_are_in_sync_with_the_hand_edited_ones(prepare: ModuleType) -> None:
    """``code_systems.csv`` and ``relations.csv`` are not generated and not compared."""
    data = prepare.ROOT / "data"
    assert {p.name for p in data.glob("*.csv")} - set(prepare.HAND_EDITED) == {
        "_prov.csv", "aliases.csv", "current.csv", "region.csv", "relation.csv", "series.csv",
    }  # fmt: skip
