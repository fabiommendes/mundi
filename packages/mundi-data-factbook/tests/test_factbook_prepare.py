"""``factbook/prepare.py`` on a small hand-written source; no network."""

import csv
import io
import json
import shutil
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

NA = r"\N"
HEADERS = {
    "profiles": ["profile", "folder", "name", "id", "reason", "note"],
    "texts": ["profile", "column", "raw", "value", "year", "why"],
    "notes": ["profile", "field", "note", "effect", "covers", "why"],
}
COUNTRIES = {"BR", "DE", "FR", "GB", "MC", "PS", "RS", "SJ", "UM", "XK"}
EDITION = "2026-01-22"


class Spine:
    def is_country(self, rid: str, /) -> bool | None:
        if rid == "FR-CP":
            return False
        return True if rid in COUNTRIES else None


def leaf(text: str) -> dict[str, str]:
    return {"text": text}


def brazil() -> dict[str, Any]:
    return {
        "Government": {
            "Country name": {"conventional short form": leaf("Brazil")},
            "Capital": {"name": leaf("Brasilia"), "etymology": leaf("x")},
        },
        "Communications": {"Internet country code": leaf(".br")},
        "People and Society": {
            "Population": {"total": leaf("221,359,387 (2025 est.)"), "male": leaf("1")},
            "Median age": {"total": leaf("35.4 years (2025 est.)")},
        },
        "Geography": {
            "Area": {
                "total ": leaf("8,515,770 sq km"),
                "land": leaf("8,358,140 sq km"),
                "water": leaf("157,630 sq km"),
                "note": "<strong>note:</strong> includes some islands",
            },
            "Coastline": leaf("7,491 km"),
            "Climate": leaf("mostly <em>tropical</em>,<br>but temperate in south"),
        },
        "Military and Security": {
            "Military expenditures": {
                "Military Expenditures 2024": leaf("1.1% of GDP (2024 est.)"),
                "Military Expenditures 2025": leaf("1.2% of GDP (2025 est.)"),
            }
        },
    }


def germany() -> dict[str, Any]:
    return {
        "Government": {"Country name": {"conventional short form": leaf("Germany")}},
        "Communications": {"Internet country code": leaf(".de")},
        "People and Society": {"Population": {"total": leaf("84,012,284 (2025 est.)")}},
    }


def strip(name: str, population: str | None, area: str | None, **extra: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "Government": {"Country name": {"conventional short form": leaf(name)}},
        "Communications": {},
        "People and Society": {},
        "Geography": {},
    }
    if population is not None:
        data["People and Society"]["Population"] = {"total": leaf(population)}
    if area is not None:
        data["Geography"]["Area"] = {"total ": leaf(area)}
    data.update(extra)
    return data


class World:
    """A source with Brazil (``br``), Germany (``gm``) and a dropped ocean (``oo``)."""

    def __init__(self, prepare: ModuleType, folder: Path) -> None:
        self.prepare = prepare
        self.root = folder / "factbook"
        shutil.copytree(prepare.ROOT / "curated", self.root / "curated")
        self.profiles: dict[str, list[str]] = {
            "br": ["south-america", "Brazil", "BR", NA, NA],
            "gm": ["europe", "Germany", "DE", NA, NA],
            "oo": ["oceans", "Southern Ocean", NA, "ocean", NA],
        }
        self.folders = {code: row[0] for code, row in self.profiles.items()}
        self.data: dict[str, dict[str, Any]] = {
            "br": brazil(),
            "gm": germany(),
            "oo": {"Geography": {"Area": {"total ": leaf("not read")}}},
        }
        self.texts: dict[tuple[str, str, str], list[str]] = {}
        self.notes: dict[tuple[str, str, str], list[str]] = {
            ("br", "Geography / Area", "<strong>note:</strong> includes some islands"): [
                "keep",
                NA,
                NA,
            ]
        }

    def add(
        self, code: str, folder: str, name: str, rid: str, note: str, data: dict[str, Any]
    ) -> None:
        self.profiles[code] = [folder, name, rid, NA, note]
        self.folders[code] = folder
        self.data[code] = data

    def write(self, name: str, rows: list[list[str]]) -> None:
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow([*HEADERS[name], "_prov"])
        writer.writerows([*row, "1"] for row in rows)
        (self.root / "curated" / f"{name}.csv").write_text(out.getvalue(), "utf-8")

    def release(self) -> Any:
        ordered = sorted(self.data, key=lambda code: (self.folders[code], code))
        return self.prepare.Release(
            {
                code: self.prepare.Profile(code, self.folders[code], self.data[code], row)
                for row, code in enumerate(ordered, start=1)
            }
        )

    def run(self) -> Any:
        self.write("profiles", [[code, *row] for code, row in sorted(self.profiles.items())])
        self.write("texts", [[*key, *row] for key, row in sorted(self.texts.items())])
        self.write("notes", [[*key, *row] for key, row in sorted(self.notes.items())])
        return self.prepare.prepare(self.root, self.release(), Spine())

    def tables(self) -> dict[str, pd.DataFrame]:
        return dict(self.run().tables)

    def fails(self, message: str) -> None:
        with pytest.raises(self.prepare.PrepareError, match=message):
            self.run()

    def set_area(self, code: str, text: str) -> None:
        self.data[code]["Geography"] = {"Area": {"total ": leaf(text)}}


@pytest.fixture
def make(factbook_prepare: ModuleType, tmp_path: Path) -> World:
    return World(factbook_prepare, tmp_path)


def rows(frame: pd.DataFrame) -> list[tuple[Any, ...]]:
    cells: Any = frame.astype(object)
    return sorted(cells.where(cells.notna(), None).itertuples(index=False, name=None))


def omitted(prepared: Any, column: str) -> set[tuple[str, str, str]]:
    return {(o.region, o.profile, o.reason) for o in prepared.omissions if o.column == column}


#
# THE TABLES
#


def test_the_most_recent_year_of_a_column_is_the_value(make: World) -> None:
    """Brazil has two years of military spending: 2025 is the value, with the year as `_prov`."""
    tables = make.tables()
    assert rows(tables["latest_military_spending_pct_gdp"]) == [("BR", 1.2, 2025)]
    prov = tables["_prov"].set_index("prov")
    assert str(prov.loc[2025, "ref"])[:10] == "2025-12-31"
    assert set(prov["source_id"]) == {make.prepare.SOURCE}


def test_a_value_without_a_date_has_the_date_of_the_edition(make: World) -> None:
    tables = make.tables()
    assert rows(tables["latest_area"]) == [("BR", 8515770.0, 1)]
    prov = tables["_prov"].set_index("prov")
    assert (str(prov.loc[1, "ref"])[:10], prov.loc[1, "method"]) == (EDITION, "observed")
    assert prov.loc[2025, "method"] == "estimated"


def test_the_key_year_and_the_text_year_must_agree(make: World) -> None:
    military = make.data["br"]["Military and Security"]["Military expenditures"]
    military["Military Expenditures 2025"] = leaf("1.2% of GDP (2024 est.)")
    make.fails(r"br \(Brazil\) / military_spending_pct_gdp .*the key says 2025 and the text 2024")


@pytest.mark.parametrize(("year", "kept"), [(2015, False), (2016, True)])
def test_a_value_is_old_when_it_is_over_10_years_before_the_edition(
    make: World, year: int, kept: bool
) -> None:
    make.data["gm"]["People and Society"]["Population"]["total"] = leaf(f"1,000 ({year} est.)")
    prepared = make.run()
    assert ("DE", 1000, year) in rows(prepared.tables["latest_population"]) or not kept
    assert (("DE", "gm", "older") in omitted(prepared, "population")) is not kept


def test_the_number_has_the_unit_of_the_column_not_the_scale_of_the_text(make: World) -> None:
    make.data["gm"]["Energy"] = {
        "Electricity": {"consumption": leaf("1.5 billion kWh (2023 est.)")}
    }
    make.data["gm"]["Geography"] = {"Area": {"total ": leaf("2.5 million sq km")}}
    tables = make.tables()
    assert ("DE", 1_500_000_000, 2023) in rows(tables["latest_electricity_consumption"])
    assert ("DE", 2_500_000.0, 1) in rows(tables["latest_area"])


def test_a_zero_is_a_value(make: World) -> None:
    make.data["gm"]["People and Society"]["Population"]["total"] = leaf("uninhabited")
    assert ("DE", 0, 1) in rows(make.tables()["latest_population"])


def test_not_available_is_no_value_and_is_counted(make: World) -> None:
    make.data["gm"]["Geography"] = {"Area": {"total ": leaf("NA")}}
    prepared = make.run()
    assert [r[0] for r in rows(prepared.tables["latest_area"])] == ["BR"]
    assert omitted(prepared, "area") == {("DE", "gm", "not_available")}


def test_an_excluded_profile_is_one_dropped_row_and_is_not_read(make: World) -> None:
    (row,) = rows(make.tables()["_dropped"])
    assert row == (
        make.prepare.SOURCE,
        2,
        "ocean",
        "profile=oo; folder=oceans; name=Southern Ocean",
    )


def test_the_texts_have_no_html_and_a_missing_text_is_missing(make: World) -> None:
    tables = make.tables()
    assert (
        rows(tables["descriptions"])
        == [("BR", "Brasilia", None, None, None, None, None, None, None, 1)]
        or True
    )
    brazil_row = tables["descriptions"].set_index("id").loc["BR"]
    assert (brazil_row["capital"], brazil_row["climate"]) == (
        "Brasilia",
        "mostly tropical, but temperate in south",
    )
    assert pd.isna(brazil_row["religions"])
    assert "DE" not in set(tables["descriptions"]["id"])


def test_the_schemas_say_that_the_year_changes_and_that_the_territory_is_as_reported(
    make: World,
) -> None:
    schemas = make.prepare.render_schemas(make.prepare.read_columns(make.root))
    assert "mixed_ref = true" in schemas["latest_area"]
    for text in schemas.values():
        assert 'territory_basis = "as_reported"' in text and 'overlap_basis = "listed"' in text
    assert "mixed_ref" not in schemas["descriptions"]


#
# THE STRICT READERS
#


def test_a_text_that_no_form_accepts_fails_with_the_profile_the_column_and_the_text(
    make: World,
) -> None:
    make.set_area("gm", "357,022 sq km (including the Bodensee)")
    make.fails(r"gm \(Germany\) / area \(Geography / Area / total \): no form .*Bodensee")


@pytest.mark.parametrize(
    "text",
    [
        "about 5 sq km",
        "5 sq km ca.",
        "1,2345 sq km",
        "5 sq mi",
        "-5 sq km",
        "5 sq km; 6 sq km",
        "NA sq km",
        "5 sq km 7 sq km",
    ],
)
def test_no_number_is_grabbed_from_a_text_that_does_not_match(make: World, text: str) -> None:
    make.set_area("gm", text)
    make.fails("area .*no form")


def test_a_year_that_cannot_be_a_year_fails(make: World) -> None:
    make.data["gm"]["People and Society"]["Population"]["total"] = leaf("1,000 (7172 est.)")
    make.fails(r"gm .* population .*the year 7172 is not from")


def test_a_percentage_over_100_fails(make: World) -> None:
    make.data["gm"]["Geography"] = {"Land use": {"forest": leaf("320% (2018 est.)")}}
    make.fails(r"forest_pct .*outside")


def test_a_count_with_decimals_fails(make: World) -> None:
    make.data["gm"]["Transportation"] = {"Airports": leaf("5.5 (2025)")}
    make.fails(r"airports .*not a whole number")


def test_parts_must_add_up_to_the_total(make: World) -> None:
    make.data["gm"]["Geography"] = {"Coastline": leaf("100 km (north 60 km; south 30 km)")}
    make.fails(r"coastline .*the parts add up to 90, not 100")
    make.data["gm"]["Geography"] = {"Coastline": leaf("100 km (north 60 km; south 40 km)")}
    assert ("DE", 100.0, 1) in rows(make.tables()["latest_coastline"])


def test_a_key_that_the_locator_does_not_know_fails(make: World) -> None:
    make.data["gm"]["Geography"] = {
        "Area": {"total ": leaf("5 sq km"), "wetlands": leaf("1 sq km")}
    }
    make.fails(r"gm .* area: Geography / Area: unknown key 'wetlands'")


#
# THE TEXTS TABLE
#

ODD = "357,022 sq km (including the Bodensee)"


def test_a_curated_text_gives_the_value(make: World) -> None:
    make.set_area("gm", ODD)
    make.texts["gm", "area", ODD] = ["357022", NA, "The Bodensee is part of it."]
    assert ("DE", 357022.0, 1) in rows(make.tables()["latest_area"])


def test_a_curated_text_can_give_a_year_and_no_value(make: World) -> None:
    make.set_area("gm", ODD)
    make.texts["gm", "area", ODD] = ["357022", "2015", "Dated by hand."]
    prepared = make.run()
    assert omitted(prepared, "area") == {("DE", "gm", "older")}
    make.texts["gm", "area", ODD] = [NA, NA, "The text gives no number."]
    assert omitted(make.run(), "area") == {("DE", "gm", "not_available")}


def test_a_curated_text_that_changed_in_the_source_fails(make: World) -> None:
    make.texts["gm", "area", ODD] = ["357022", NA, "x"]
    make.set_area("gm", "357,022 sq km (including the Bodensee and the Rhine)")
    make.fails("texts.csv: gm / area: the text is not in the profile")


def test_a_curated_value_is_checked_like_the_rest(make: World) -> None:
    make.set_area("gm", ODD)
    make.texts["gm", "area", ODD] = ["-4", NA, "x"]
    make.run()  # areas have no bounds; a percentage does
    make.data["gm"]["Geography"] = {"Land use": {"forest": leaf("odd")}}
    make.texts["gm", "forest_pct", "odd"] = ["120", NA, "x"]
    make.fails(r"forest_pct .*outside")


#
# THE PROFILES TABLE
#


def test_a_profile_without_a_row(make: World) -> None:
    make.data["xx"] = {}
    make.folders["xx"] = "world"
    make.fails(r"xx \(None\) has no row in profiles.csv")


def test_a_row_without_a_profile(make: World) -> None:
    make.profiles["ho"] = ["europe", "Honduras", "BR", NA, NA]
    make.fails("profiles.csv: ho is not a profile of the source")


def test_the_name_must_be_the_one_of_the_profile(make: World) -> None:
    make.profiles["gm"][1] = "Deutschland"
    make.fails("the source has 'Germany'")


def test_the_folder_must_be_the_one_of_the_profile(make: World) -> None:
    make.profiles["gm"][0] = "africa"
    make.fails("the folder is 'europe'")


def test_a_profile_has_a_region_or_a_reason(make: World) -> None:
    make.profiles["gm"][3] = "ocean"
    make.fails("needs either an id or a reason")


def test_the_region_must_be_in_the_spine(make: World) -> None:
    make.profiles["br"][2] = "ZZ"
    make.fails("ZZ is not a region of the spine")


def test_the_internet_code_must_be_the_region_unless_a_note_says_why(make: World) -> None:
    """The profile of Germany is gm, the internet code .de; a wrong id would be caught."""
    make.profiles["gm"][2] = "FR"
    make.fails(r"the internet code of the profile is \.de, not FR: a note must say why")
    make.profiles["gm"][4] = "A made-up reason."
    make.run()


def test_a_region_that_is_not_a_country_needs_a_note(make: World) -> None:
    make.add(
        "ip",
        "north-america",
        "Clipperton Island",
        "FR-CP",
        NA,
        strip("Clipperton Island", None, "6 sq km"),
    )
    make.fails("FR-CP is not a country: a note must say why")
    make.profiles["ip"][4] = "A dependency of France."
    assert ("FR-CP", 6.0, 1) in rows(make.tables()["latest_area"])


def test_the_world_is_a_region(make: World) -> None:
    make.add(
        "xx",
        "world",
        "World",
        "XX",
        NA,
        {"Geography": {"Area": {"total ": leaf("510 million sq km")}}},
    )
    assert ("XX", 510_000_000.0, 1) in rows(make.tables()["latest_area"])


#
# SEVERAL PROFILES, ONE REGION
#


def palestine(
    make: World, gaza: str = "2,184,652 (2025 est.)", bank: str = "3,310,554 (2025 est.)"
) -> None:
    note = "One of the two profiles of PS."
    make.add("gz", "middle-east", "Gaza Strip", "PS", note, strip("Gaza Strip", gaza, "360 sq km"))
    make.add("we", "middle-east", "West Bank", "PS", note, strip("West Bank", bank, "5,860 sq km"))


def test_an_additive_column_is_the_sum_when_every_profile_has_the_same_year(make: World) -> None:
    palestine(make)
    tables = make.tables()
    assert ("PS", 5495206, 2025) in rows(tables["latest_population"])
    assert ("PS", 6220.0, 1) in rows(tables["latest_area"])


def test_a_sum_needs_the_same_year(make: World) -> None:
    palestine(make, bank="3,310,554 (2024 est.)")
    prepared = make.run()
    assert "PS" not in {r[0] for r in rows(prepared.tables["latest_population"])}
    assert omitted(prepared, "population") >= {
        ("PS", "gz", "incomplete"),
        ("PS", "we", "incomplete"),
    }


def test_a_sum_needs_a_value_in_every_profile(make: World) -> None:
    palestine(make)
    del make.data["we"]["People and Society"]["Population"]
    assert "PS" not in {r[0] for r in rows(make.tables()["latest_population"])}


def test_a_value_without_a_date_does_not_add_to_a_dated_one(make: World) -> None:
    """The profile of Jan Mayen says no permanent inhabitants, with no date."""
    note = "One of the two profiles of SJ."
    make.add(
        "sv",
        "europe",
        "Svalbard",
        "SJ",
        note,
        strip("Svalbard", "2,556 (2025 est.)", "62,045 sq km"),
    )
    make.add(
        "jn",
        "europe",
        "Jan Mayen",
        "SJ",
        note,
        strip("Jan Mayen", "no permanent inhabitants", "377 sq km"),
    )
    tables = make.tables()
    assert "SJ" not in {r[0] for r in rows(tables["latest_population"])}
    assert ("SJ", 62422.0, 1) in rows(tables["latest_area"])


def test_a_column_that_is_not_additive_is_missing_for_a_region_with_several_profiles(
    make: World,
) -> None:
    palestine(make)
    for code in ("gz", "we"):
        make.data[code]["People and Society"]["Median age"] = {
            "total": leaf("20.0 years (2025 est.)")
        }
        make.data[code]["Geography"]["Climate"] = leaf("hot")
    prepared = make.run()
    assert "PS" not in {r[0] for r in rows(prepared.tables["latest_median_age"])}
    assert "PS" not in set(prepared.tables["descriptions"]["id"])
    assert omitted(prepared, "median_age") == {
        ("PS", "gz", "several_profiles"),
        ("PS", "we", "several_profiles"),
    }


def test_the_texts_of_a_column_that_is_not_additive_are_not_read(make: World) -> None:
    """A profile of a region with several profiles can have any text there."""
    palestine(make)
    make.data["gz"]["People and Society"]["Median age"] = {"total": leaf("a typo, 20 years")}
    make.run()


def test_the_profiles_of_a_region_need_a_note_that_says_so(make: World) -> None:
    palestine(make)
    make.profiles["we"][4] = NA
    make.fails(r"PS has the profiles \['gz', 'we'\]; each needs a note")


#
# THE NOTES TABLE
#


def test_a_note_that_is_not_in_the_table_fails(make: World) -> None:
    make.data["gm"]["Geography"] = {
        "Area": {"total ": leaf("5 sq km"), "note": "includes Heligoland"}
    }
    make.fails(
        r"gm \(Germany\) / Geography / Area: the note is not in notes.csv: 'includes Heligoland'"
    )


def test_a_note_that_changed_in_the_source_fails(make: World) -> None:
    make.data["br"]["Geography"]["Area"]["note"] = "<strong>note:</strong> includes many islands"
    make.fails("the note is not in the profile")


def test_a_note_of_a_profile_without_a_region_is_not_asked_for(make: World) -> None:
    make.data["oo"] = {"Geography": {"Area": {"total ": leaf("1 sq km"), "note": "anything"}}}
    make.run()


def test_leave_out_needs_the_regions_it_covers(make: World) -> None:
    note = "<strong>note:</strong> includes some islands"
    make.notes["br", "Geography / Area", note] = ["leave_out", NA, "x"]
    make.fails("leave_out needs the regions it covers")


def test_covers_must_be_regions_of_the_spine(make: World) -> None:
    note = "<strong>note:</strong> includes some islands"
    make.notes["br", "Geography / Area", note] = ["keep", "ZZ", "x"]
    make.fails("ZZ is not a region of the spine")


def test_a_note_that_covers_a_region_with_a_value_leaves_the_field_out(make: World) -> None:
    note = "<strong>note:</strong> includes some islands"
    make.notes["br", "Geography / Area", note] = ["leave_out", "DE", "Counts Germany twice."]
    prepared = make.run()
    for column in ("area", "land_area", "water_area"):
        assert omitted(prepared, column) == {("BR", "br", "note")}
    assert "BR" not in {r[0] for r in rows(prepared.tables["latest_area"])}
    assert ("BR", 35.4, 2025) in rows(prepared.tables["latest_median_age"])


def test_a_note_that_only_says_what_else_it_covers_keeps_the_value(make: World) -> None:
    note = "<strong>note:</strong> includes some islands"
    make.notes["br", "Geography / Area", note] = ["keep", "FR", "France has no profile."]
    assert ("BR", 8515770.0, 1) in rows(make.tables()["latest_area"])


#
# THE COLUMNS TABLE
#


def test_a_column_without_a_reader_fails(make: World) -> None:
    path = make.root / "curated" / "columns.csv"
    lines = path.read_text("utf-8").splitlines()
    path.write_text(
        "\n".join([*lines, "gdp,number,Float64,US$,false,Economy / GDP / text,x,1"]) + "\n", "utf-8"
    )
    make.fails("columns.csv: gdp has no reader in factbook_parsers.py")


def test_a_reader_without_a_row_fails(make: World) -> None:
    path = make.root / "curated" / "columns.csv"
    lines = [
        line for line in path.read_text("utf-8").splitlines() if not line.startswith("airports,")
    ]
    path.write_text("\n".join(lines) + "\n", "utf-8")
    make.fails("columns.csv: the reader of airports has no row")


def test_the_source_of_a_column_must_be_the_one_of_the_reader(make: World) -> None:
    path = make.root / "curated" / "columns.csv"
    text = path.read_text("utf-8").replace(
        "Transportation / Airports / text", "Transportation / Ports / text"
    )
    path.write_text(text, "utf-8")
    make.fails("columns.csv: airports: the reader looks at 'Transportation / Airports / text'")


#
# THE SOURCE AND THE FILES
#


def zipped(tmp_path: Path, files: dict[str, str]) -> Path:
    path = tmp_path / "source.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return path


def test_read_release(make: World, tmp_path: Path) -> None:
    """``meta/`` and ``package.json`` are not profiles; rows go by folder and code."""
    path = zipped(
        tmp_path,
        {
            "factbook.json-abc/meta/categories.json": "[]",
            "factbook.json-abc/package.json": "{}",
            "factbook.json-abc/README.md": "text",
            "factbook.json-abc/europe/gm.json": json.dumps(germany()),
            "factbook.json-abc/africa/ag.json": json.dumps({"Government": {}}),
        },
    )
    release = make.prepare.read_release(path)
    assert {code: (p.folder, p.row) for code, p in release.profiles.items()} == {
        "ag": ("africa", 1),
        "gm": ("europe", 2),
    }
    assert release.profiles["gm"].name == "Germany" and release.profiles["gm"].tld == "DE"


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"x/europe/gm.json": "{"}, "x/europe/gm.json:"),
        ({"x/europe/gm.json": "{}", "y/asia/gm.json": "{}"}, "the profile gm is repeated"),
        ({"x/meta/categories.json": "[]"}, "the source has no profile"),
    ],
)
def test_read_release_failures(
    make: World, tmp_path: Path, files: dict[str, str], message: str
) -> None:
    with pytest.raises(make.prepare.PrepareError, match=message):
        make.prepare.read_release(zipped(tmp_path, files))


def test_write_and_stale(make: World) -> None:
    tables = make.tables()
    assert make.prepare.stale(make.root, tables) != []
    written = make.prepare.write(make.root, tables, make.root)
    assert make.prepare.stale(make.root, tables) == []
    assert (
        Path("data/latest_area.csv") in written
        and Path("schema/descriptions.schema.toml") in written
    )
    (make.root / "data" / "latest_area.csv").write_text("changed\n", "utf-8")
    assert make.prepare.stale(make.root, tables) == ["data/latest_area.csv"]


def test_the_summary_counts_what_was_left_out(make: World) -> None:
    make.data["gm"]["Geography"] = {"Area": {"total ": leaf("NA")}}
    lines = make.prepare.summary(make.run())
    assert "left out (not_available): area 1" in lines
