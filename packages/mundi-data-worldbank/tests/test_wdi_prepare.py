"""``wdi/prepare.py`` on a small hand-written source; no network."""

import shutil
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

NA = r"\N"
INDICATORS = "column,code,indicator,unit,doc,producers,_prov\n"
ECONOMIES = "code,name,id,reason,note,_prov\n"
REGIONS = {"BRA": "BR", "SRB": "RS", "PRT": "PT"}
COUNTRIES = {*REGIONS.values(), "XK"}


class Spine:
    def resolve(self, code: str, /) -> str | None:
        return REGIONS.get(code)

    def is_country(self, rid: str, /) -> bool | None:
        return True if rid in COUNTRIES else None


class World:
    """The curated tables and a source with the indicators ``gdp`` (G.1) and ``gini`` (G.2)."""

    def __init__(self, prepare: ModuleType, folder: Path) -> None:
        self.prepare = prepare
        self.root = folder / "wdi"
        shutil.copytree(prepare.ROOT / "curated", self.root / "curated")
        self.indicators = {
            "gdp": ["G.1", "GDP (US$)", "US$", "Output.", "IMF; World Bank"],
            "gini": ["G.2", "Gini index", "index", "Inequality.", "World Bank"],
        }
        self.economies: dict[str, list[str]] = {
            "AFE": ["Eastern Africa", NA, "aggregate", NA],
            "BRA": ["Brazil", "BR", NA, NA],
            "WLD": ["World", "XX", NA, "the World"],
            "XKX": ["Kosovo", "XK", NA, "no ISO code"],
        }
        self.series = {
            code: {
                "Indicator Name": name,
                "License Type": "CC BY-4.0",
                "Other notes": "",
                "Source": "International: IMF, World Bank",
            }
            for code, name in (("G.1", "GDP (US$)"), ("G.2", "Gini index"))
        }
        self.countries = {
            "AFE": {"Region": "", "Income Group": ""},
            "BRA": {"Region": "Latin America", "Income Group": "Upper middle income"},
            "WLD": {"Region": "", "Income Group": ""},
            "XKX": {"Region": "Europe", "Income Group": ""},
        }
        self.entities = {
            "AFE": "Eastern Africa",
            "BRA": "Brazil",
            "WLD": "World",
            "XKX": "Kosovo",
        }
        self.values: dict[tuple[str, str], dict[int, float]] = {
            ("AFE", "G.1"): {2025: 9.0},
            ("BRA", "G.1"): {1960: 1.5, 2024: 2.25, 2025: 1 / 3},
            ("BRA", "G.2"): {2015: 50.0},
            ("XKX", "G.2"): {2016: 30.0},
            ("WLD", "G.1"): {2025: 100.0},
        }

    def run(self) -> dict[str, pd.DataFrame]:
        for name, header, rows in (
            ("indicators", INDICATORS, self.indicators),
            ("economies", ECONOMIES, self.economies),
        ):
            lines = "".join(f"{','.join([key, *rows[key], '1'])}\n" for key in sorted(rows))
            (self.root / "curated" / f"{name}.csv").write_text(header + lines, "utf-8")
        entities = [
            self.prepare.Entity(code, name, 2 + 10 * position)
            for position, (code, name) in enumerate(self.entities.items())
        ]
        release = self.prepare.Release(entities, self.series, self.countries, self.values)
        return self.prepare.prepare(self.root, release, Spine())

    def fails(self, message: str) -> None:
        with pytest.raises(self.prepare.PrepareError, match=message):
            self.run()


@pytest.fixture
def make(wdi_prepare: ModuleType, tmp_path: Path) -> World:
    return World(wdi_prepare, tmp_path)


def rows(frame: pd.DataFrame) -> list[tuple[Any, ...]]:
    cells: Any = frame.astype(object)
    return sorted(cells.where(cells.notna(), None).itertuples(index=False, name=None))


#
# THE TABLES
#


def test_the_series_has_every_value_and_no_empty_row(make: World) -> None:
    make.values["BRA", "G.2"][1970] = 60.0
    make.values["BRA", "G.1"].pop(2024)
    assert rows(make.run()["series"]) == [
        ("BR", 1960, 1.5, None, 1960),
        ("BR", 1970, None, 60.0, 1970),
        ("BR", 2015, None, 50.0, 2015),
        ("BR", 2025, 1 / 3, None, 2025),
        ("XK", 2016, None, 30.0, 2016),
        ("XX", 2025, 100.0, None, 2025),
    ]


def test_the_most_recent_value_has_the_year_as_provenance(make: World) -> None:
    frames = make.run()
    assert rows(frames["latest_gdp"]) == [("BR", 1 / 3, 2025), ("XX", 100.0, 2025)]
    prov = frames["_prov"].set_index("prov")
    assert str(prov.loc[2016, "ref"])[:10] == "2016-12-31"
    assert set(prov["source_id"]) == {make.prepare.SOURCE}


def test_a_value_over_the_age_limit_stays_in_the_series_only(make: World) -> None:
    """Brazil has 2015, out by one year, and Kosovo 2016."""
    frames = make.run()
    assert rows(frames["latest_gini"]) == [("XK", 30.0, 2016)]
    assert ("BR", 2015, None, 50.0, 2015) in rows(frames["series"])


def test_a_zero_is_a_value(make: World) -> None:
    make.values["BRA", "G.1"][2025] = 0.0
    assert ("BR", 0.0, 2025) in rows(make.run()["latest_gdp"])


def test_an_economy_without_an_income_group_has_no_row(make: World) -> None:
    assert rows(make.run()["income"]) == [("BR", "upper_middle", 1)]


def test_an_excluded_entity_is_one_dropped_row(make: World) -> None:
    (row,) = rows(make.run()["_dropped"])
    assert row == (
        make.prepare.SOURCE,
        2,
        "aggregate",
        "Country Code=AFE; Country Name=Eastern Africa",
    )


#
# THE INDICATORS
#


def test_missing_code(make: World) -> None:
    del make.series["G.2"]
    make.fails(r"gini \(G.2\) is not a series of the source")


def test_changed_name(make: World) -> None:
    make.series["G.2"]["Indicator Name"] = "Gini index (new method)"
    make.fails("the source has 'Gini index \\(new method\\)'")


@pytest.mark.parametrize("licence", ["SIPRI terms and conditions", "CC BY-NC 4.0", ""])
def test_other_licence(make: World, licence: str) -> None:
    make.series["G.1"]["License Type"] = licence
    make.fails(f"gdp .*the licence is '{licence}'")


def test_both_spellings_of_the_licence(make: World) -> None:
    make.series["G.1"]["License Type"] = "CC BY 4.0"
    make.run()


def test_restriction_in_the_notes(make: World) -> None:
    """The licence column says CC BY 4.0 for three such series of the 2026-11-11 release."""
    make.series["G.1"]["Other notes"] = "Restricted use: Please contact the producer."
    make.fails("the notes restrict its use")


def test_producer_that_the_source_does_not_credit(make: World) -> None:
    make.series["G.1"]["Source"] = "World Bank"
    make.fails("the source does not credit 'IMF'")


def test_two_columns_of_one_code(make: World) -> None:
    make.indicators["gini"] = ["G.1", "GDP (US$)", "index", "Inequality.", "World Bank"]
    make.fails("G.1 is the code of two columns")


def test_an_indicator_that_stopped(make: World) -> None:
    make.values["XKX", "G.2"] = {2014: 30.0}
    make.fails(r"gini \(G.2\) has no value since 2016")


@pytest.mark.parametrize("year", [2024, 2026])
def test_another_last_year(make: World, year: int) -> None:
    make.values = {key: {min(y, year): v for y, v in c.items()} for key, c in make.values.items()}
    make.values["BRA", "G.1"][year] = 1.0
    make.fails(f"the values go from 1960 to {year}")


def test_a_value_that_is_not_a_number(make: World) -> None:
    make.values["BRA", "G.1"][2025] = float("nan")
    make.fails("BRA G.1 has a value that is not a number")


#
# THE ECONOMIES
#


def test_unknown_economy(make: World) -> None:
    make.entities["PRT"] = "Portugal"
    make.fails(r"PRT \(Portugal\) has no row in economies.csv")


def test_stale_row(make: World) -> None:
    make.economies["PRT"] = ["Portugal", "PT", NA, NA]
    make.fails("PRT is not an entity of the source")


def test_changed_country_name(make: World) -> None:
    make.entities["BRA"] = "Brasil"
    make.fails(r"BRA \(Brazil\): the source has 'Brasil'")


def test_another_region_needs_a_note(make: World) -> None:
    make.economies["BRA"] = ["Brazil", "PT", NA, NA]
    make.fails("BRA is BR, not PT: a note must say why")


def test_two_entities_of_one_region(make: World) -> None:
    make.economies["XKX"] = ["Kosovo", "BR", NA, "wrong"]
    make.fails("BR is also the id of BRA")


def test_unknown_region(make: World) -> None:
    make.economies["XKX"] = ["Kosovo", "KO", NA, "wrong"]
    make.fails("KO is not a country of the spine")


def test_neither_an_id_nor_a_reason(make: World) -> None:
    make.economies["XKX"] = ["Kosovo", NA, NA, "no ISO code"]
    make.fails("needs either an id or a reason")


def test_an_economy_is_not_an_aggregate(make: World) -> None:
    make.economies["BRA"] = ["Brazil", NA, "aggregate", NA]
    make.fails("is an economy in the source, not an aggregate")


def test_another_reason_needs_a_note(make: World) -> None:
    make.economies["XKX"] = ["Kosovo", NA, "two_countries", NA]
    make.fails("an entity excluded for this reason needs a note")


def test_unknown_income_group(make: World) -> None:
    make.countries["BRA"]["Income Group"] = "Middle income"
    make.fails("unknown income group 'Middle income'")


#
# THE FILES
#


def test_stale_finds_changed_missing_and_unexpected_files(make: World) -> None:
    frames = make.run()
    make.prepare.write(make.root, frames, make.root)
    assert make.prepare.stale(make.root, frames) == []
    (make.root / "data" / "income.csv").write_text("id,income,_prov\n", "utf-8")
    (make.root / "data" / "latest_old.csv").write_text("id,old,_prov\n", "utf-8")
    (make.root / "schema" / "series.schema.toml").unlink()
    assert make.prepare.stale(make.root, frames) == [
        "data/income.csv",
        "data/latest_old.csv",
        "schema/series.schema.toml",
    ]


SHEET = '<worksheet xmlns="{ns}"><sheetData>{rows}</sheetData></worksheet>'
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def workbook(path: Path, sheets: dict[str, str]) -> Path:
    """A zip with one Excel file. The cells are inline numbers or ``s`` for shared strings."""
    strings = ["Country Code", "Country Name", "Indicator Code", "BRA", "Brazil", "G.1"]
    strings += ["2024", "2025", "Series Code", "Region", "Latin America", "X.9"]
    inner = path.with_name("WDIEXCEL.xlsx")
    with zipfile.ZipFile(inner, "w") as book:
        items = "".join(f"<si><t>{text}</t></si>" for text in strings)
        book.writestr("xl/sharedStrings.xml", f'<sst xmlns="{NS}">{items}</sst>')
        names = "".join(
            f'<sheet name="{name}" sheetId="{n}" r:id="rId{n}"/>' for n, name in enumerate(sheets)
        )
        book.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{NS}" xmlns:r="{OFFICE}"><sheets>{names}</sheets></workbook>',
        )
        rels = "".join(
            f'<Relationship Id="rId{n}" Target="worksheets/sheet{n}.xml"/>'
            for n in range(len(sheets))
        )
        book.writestr("xl/_rels/workbook.xml.rels", f"<Relationships>{rels}</Relationships>")
        for n, body in enumerate(sheets.values()):
            book.writestr(f"xl/worksheets/sheet{n}.xml", SHEET.format(ns=NS, rows=body))
    with zipfile.ZipFile(path, "w") as outer:
        outer.write(inner, inner.name)
    return path


def s(*numbers: int) -> str:
    return "".join(f'<c t="s"><v>{n}</v></c>' for n in numbers)


DATA = (
    f"<row>{s(1, 0, 2, 6, 7)}</row>"
    f"<row>{s(4, 3, 11)}<c><v>7</v></c></row>"
    # 2024 is blank: the next cell has a reference, and no cell stands for the blank one.
    f'<row>{s(4, 3, 5)}<c r="E3"><v>0.1</v></c></row>'
)
SHEETS = {
    "Data": DATA,
    "Country": f"<row>{s(0, 9)}</row><row>{s(3, 10)}</row>",
    "Series": f"<row>{s(8)}</row><row>{s(5)}</row>",
}


def test_read_release(wdi_prepare: ModuleType, tmp_path: Path) -> None:
    release = wdi_prepare.read_release(workbook(tmp_path / "wdi.zip", SHEETS), {"G.1"})
    assert release.entities == [wdi_prepare.Entity("BRA", "Brazil", 2)]
    assert release.values == {("BRA", "G.1"): {2025: 0.1}}
    assert release.countries == {"BRA": {"Country Code": "BRA", "Region": "Latin America"}}
    assert release.series == {"G.1": {"Series Code": "G.1"}}


@pytest.mark.parametrize(
    ("sheets", "message"),
    [
        ({"Data": DATA}, "no sheet 'Series'"),
        ({**SHEETS, "Data": DATA + f"<row>{s(4, 3, 5)}</row>"}, "repeats BRA G.1"),
        ({**SHEETS, "Series": f"<row>{s(8)}</row>" + f"<row>{s(5)}</row>" * 2}, "repeated: 'G.1'"),
        ({**SHEETS, "Data": f"<row>{s(1, 2)}</row><row>{s(4, 5)}</row>"}, "no column"),
    ],
)
def test_read_release_of_another_layout(
    wdi_prepare: ModuleType, tmp_path: Path, sheets: dict[str, str], message: str
) -> None:
    with pytest.raises(wdi_prepare.PrepareError, match=message):
        wdi_prepare.read_release(workbook(tmp_path / "wdi.zip", sheets), {"G.1"})


@pytest.mark.parametrize(
    ("reference", "position"), [("A1", 0), ("Z9", 25), ("AA10", 26), ("BR2", 69)]
)
def test_column(wdi_prepare: ModuleType, reference: str, position: int) -> None:
    assert wdi_prepare._column(reference) == position
