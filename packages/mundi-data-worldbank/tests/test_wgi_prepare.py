"""``wgi/prepare.py`` on a small hand-written source; no network."""

import csv
import shutil
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

NA = r"\N"
DIMENSIONS = [
    ["code", "column", "name", "doc", "_prov"],
    ["va", "voice", "Voice", "Say.", "1"],
    ["pv", "stability", "Stability", "Calm.", "1"],
]
REGIONS = {"BRA": "BR", "PRT": "PT", "TWN": "TW"}
COUNTRIES = {*REGIONS.values(), "XK"}


def write(path: Path, table: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file, lineterminator="\n").writerows(table)


class Spine:
    def resolve(self, code: str, /) -> str | None:
        return REGIONS.get(code)

    def is_country(self, rid: str, /) -> bool | None:
        return True if rid in COUNTRIES else None


class World:
    """The curated tables and a source with the dimensions ``va`` and ``pv``.

    Brazil, Portugal and Kosovo are in ``wdi/curated/economies.csv``, Taiwan and the Netherlands
    Antilles are not.
    """

    def __init__(self, prepare: ModuleType, folder: Path) -> None:
        self.prepare = prepare
        self.root = folder / "wgi"
        shutil.copytree(prepare.ROOT / "curated", self.root / "curated")
        self.economies: dict[str, list[str]] = {
            "ANT": ["Netherlands Antilles (former)", NA, "dissolved", "dissolved in 2010"],
            "TWN": ["Taiwan, China", "TW", NA, "wdi has no entity for Taiwan"],
        }
        self.names = {
            "ANT": "Netherlands Antilles (former)",
            "BRA": "Brazil",
            "PRT": "Portugal",
            "TWN": "Taiwan, China",
            "XKX": "Kosovo",
        }
        self.sheets = ["va", "pv"]
        self.values: dict[tuple[str, str], dict[int, tuple[float, float, float]]] = {
            ("ANT", "va"): {2017: (0.5, 0.2, 60.0)},
            ("BRA", "va"): {
                1996: (0.1, 0.3, 55.0),
                2024: (0.2, 0.25, 58.0),
                2025: (0.0, 0.2, 50.0),
            },
            ("BRA", "pv"): {2015: (-0.5, 0.3, 40.0)},
            ("PRT", "va"): {2025: (1.5, 0.1, 80.0)},
            ("TWN", "pv"): {2025: (1 / 3, 0.2, 70.0)},
            ("XKX", "pv"): {2016: (-0.3, 0.3, 45.0)},
        }

    def run(self) -> dict[str, pd.DataFrame]:
        write(self.root / "curated" / "dimensions.csv", DIMENSIONS)
        header = ["code", "name", "id", "reason", "note", "_prov"]
        economies = [[key, *self.economies[key], "1"] for key in sorted(self.economies)]
        write(self.root / "curated" / "economies.csv", [header, *economies])
        entities = [
            self.prepare.Entity(code, name, "va", 2 + 10 * position)
            for position, (code, name) in enumerate(self.names.items())
        ]
        release = self.prepare.Release(entities, self.sheets, self.values)
        return self.prepare.prepare(self.root, release, Spine())

    def fails(self, message: str) -> None:
        with pytest.raises(self.prepare.PrepareError, match=message):
            self.run()


@pytest.fixture
def make(wgi_prepare: ModuleType, tmp_path: Path) -> World:
    return World(wgi_prepare, tmp_path)


def rows(frame: pd.DataFrame) -> list[tuple[Any, ...]]:
    cells: Any = frame.astype(object)
    return sorted(cells.where(cells.notna(), None).itertuples(index=False, name=None))


#
# THE TABLES
#


def test_the_series_has_every_value_and_no_empty_row(make: World) -> None:
    """The columns follow the order of ``dimensions.csv``, which is by code."""
    make.values["BRA", "pv"][1996] = (-0.1, 0.4, 45.0)
    series = make.run()["series"]
    assert list(series.columns) == [
        "id",
        "year",
        "stability",
        "stability_se",
        "stability_score",
        "voice",
        "voice_se",
        "voice_score",
        "_prov",
    ]
    none = (None, None, None)
    assert rows(series) == [
        ("BR", 1996, -0.1, 0.4, 45.0, 0.1, 0.3, 55.0, 1996),
        ("BR", 2015, -0.5, 0.3, 40.0, *none, 2015),
        ("BR", 2024, *none, 0.2, 0.25, 58.0, 2024),
        ("BR", 2025, *none, 0.0, 0.2, 50.0, 2025),
        ("PT", 2025, *none, 1.5, 0.1, 80.0, 2025),
        ("TW", 2025, 1 / 3, 0.2, 70.0, *none, 2025),
        ("XK", 2016, -0.3, 0.3, 45.0, *none, 2016),
    ]


def test_the_most_recent_year_has_the_three_numbers_and_the_year_as_provenance(make: World) -> None:
    frames = make.run()
    assert rows(frames["latest_voice"]) == [
        ("BR", 0.0, 0.2, 50.0, 2025),
        ("PT", 1.5, 0.1, 80.0, 2025),
    ]
    prov = frames["_prov"].set_index("prov")
    assert str(prov.loc[2016, "ref"])[:10] == "2016-12-31"
    assert set(prov["method"]) == {"estimated"}
    assert set(prov["source_id"]) == {make.prepare.SOURCE}


def test_a_value_over_the_age_limit_stays_in_the_series_only(make: World) -> None:
    """Brazil has 2015 in ``pv``, out by one year, and Kosovo 2016."""
    frames = make.run()
    assert rows(frames["latest_stability"]) == [
        ("TW", 1 / 3, 0.2, 70.0, 2025),
        ("XK", -0.3, 0.3, 45.0, 2016),
    ]
    assert ("BR", 2015, -0.5, 0.3, 40.0, None, None, None, 2015) in rows(frames["series"])


def test_a_zero_is_a_value(make: World) -> None:
    make.values["PRT", "va"][2025] = (0.0, 0.1, 0.0)
    assert ("PT", 0.0, 0.1, 0.0, 2025) in rows(make.run()["latest_voice"])


def test_an_excluded_entity_is_one_dropped_row(make: World) -> None:
    (row,) = rows(make.run()["_dropped"])
    assert row == (
        make.prepare.SOURCE,
        2,
        "dissolved",
        "Sheet=va; Economy (code)=ANT; Economy (name)=Netherlands Antilles (former)",
    )


def test_the_schemas_say_what_the_numbers_are(make: World) -> None:
    dimensions = make.prepare.read_dimensions(make.prepare.ROOT)
    text = make.prepare.render_schemas(dimensions)
    assert set(text) == {"series", *(f"latest_{row.column}" for row in dimensions)}
    latest = text["latest_voice_and_accountability"]
    assert "mixed_ref = true" in latest and 'unit = "index, 0 to 100"' in latest
    assert "difference smaller than the errors" in text["series"]


#
# THE ECONOMIES
#


def test_an_entity_takes_the_row_of_wdi(make: World) -> None:
    """Brazil, Portugal and Kosovo are not in ``economies.csv`` and get the region of wdi."""
    frames = make.run()
    assert {row[0] for row in rows(frames["latest_voice"])} == {"BR", "PT"}
    assert "XK" in {row[0] for row in rows(frames["latest_stability"])}


def test_unknown_economy(make: World) -> None:
    make.names["ZZZ"] = "Zedland"
    make.fails(r"ZZZ \(Zedland\) has no row in economies.csv or in wdi")


def test_an_economy_that_wdi_leaves_out(make: World) -> None:
    make.names["AFE"] = "Africa Eastern and Southern"
    make.fails(r"AFE .*wdi leaves it out as aggregate, so economies.csv needs a row")


def test_a_row_that_repeats_wdi(make: World) -> None:
    make.economies["BRA"] = ["Brazil", "BR", NA, "same"]
    make.fails(r"BRA \(Brazil\): wdi says the same, so the row is redundant")


def test_a_row_that_wdi_does_not_have_needs_a_note(make: World) -> None:
    make.economies["TWN"][3] = NA
    make.fails(r"TWN \(Taiwan, China\): a note must say why wdi does not have it")


def test_stale_row(make: World) -> None:
    make.economies["PRI"] = ["Puerto Rico", "PR", NA, "x"]
    make.fails("PRI is not an entity of the source")


def test_changed_name(make: World) -> None:
    make.names["TWN"] = "Taiwan"
    make.fails(r"TWN \(Taiwan, China\): the source has 'Taiwan'")


def test_another_region_needs_a_note(make: World) -> None:
    make.economies["TWN"] = ["Taiwan, China", "XK", NA, NA]
    make.fails("TWN is TW, not XK: a note must say why")


def test_two_entities_of_one_region(make: World) -> None:
    make.economies["TWN"] = ["Taiwan, China", "BR", NA, "wrong"]
    make.fails("BR is also the id of BRA")


def test_unknown_region(make: World) -> None:
    make.economies["TWN"] = ["Taiwan, China", "TT", NA, "wrong"]
    make.fails("TT is not a country of the spine")


def test_the_world_is_not_an_economy(make: World) -> None:
    make.economies["TWN"] = ["Taiwan, China", "XX", NA, "wrong"]
    make.fails("XX is not a country of the spine")


def test_neither_an_id_nor_a_reason(make: World) -> None:
    make.economies["TWN"] = ["Taiwan, China", NA, NA, "x"]
    make.fails("needs either an id or a reason")


def test_an_exclusion_needs_a_note(make: World) -> None:
    make.economies["ANT"][3] = NA
    make.fails("an entity excluded needs a note")


#
# THE DIMENSIONS AND THE YEARS
#


def test_a_sheet_that_dimensions_csv_does_not_have(make: World) -> None:
    make.sheets.append("xx")
    make.fails("the source has a sheet 'xx' that dimensions.csv does not")


def test_a_dimension_that_is_not_a_sheet(make: World) -> None:
    make.sheets.remove("pv")
    make.fails("dimensions.csv: pv is not a sheet of the source")


@pytest.mark.parametrize("year", [2024, 2026])
def test_another_last_year(make: World, year: int) -> None:
    make.values = {key: {min(y, year): v for y, v in c.items()} for key, c in make.values.items()}
    make.values["BRA", "va"][year] = (1.0, 0.1, 70.0)
    make.fails(f"the values go from 1996 to {year}")


#
# THE FILES
#


def test_stale_finds_changed_missing_and_unexpected_files(make: World) -> None:
    frames = make.run()
    make.prepare.write(make.root, frames, make.root)
    assert make.prepare.stale(make.root, frames) == []
    (make.root / "data" / "latest_voice.csv").write_text("id,voice,_prov\n", "utf-8")
    (make.root / "data" / "latest_old.csv").write_text("id,old,_prov\n", "utf-8")
    (make.root / "schema" / "series.schema.toml").unlink()
    assert make.prepare.stale(make.root, frames) == [
        "data/latest_old.csv",
        "data/latest_voice.csv",
        "schema/series.schema.toml",
    ]


#
# READING THE EXCEL FILE
#

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
KEY, NAME, YEAR, DIMENSION = 0, 1, 5, 6
ERROR = object()
"""A cell with the error ``#N/A``."""


def letters(position: int) -> str:
    """The column of a cell, from 0: ``A`` to ``Z``, then ``AA``."""
    first = chr(ord("A") + position // 26 - 1) if position >= 26 else ""
    return first + chr(ord("A") + position % 26)


def workbook(path: Path, sheets: dict[str, list[list[Any]]]) -> Path:
    """An Excel file. Text goes to the shared strings, ``None`` is an empty cell."""
    strings: list[str] = []

    def cell(position: int, row: int, value: Any) -> str:
        ref = f"{letters(position)}{row}"
        if value is None:
            return ""
        if value is ERROR:
            return f'<c r="{ref}" t="e"><v>#N/A</v></c>'
        if isinstance(value, str):
            strings.append(value)
            return f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'
        return f'<c r="{ref}"><v>{value!r}</v></c>'

    with zipfile.ZipFile(path, "w") as book:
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
        for n, table in enumerate(sheets.values()):
            body = "".join(
                f"<row>{''.join(cell(p, r, v) for p, v in enumerate(values))}</row>"
                for r, values in enumerate(table, start=1)
            )
            book.writestr(
                f"xl/worksheets/sheet{n}.xml",
                f'<worksheet xmlns="{NS}"><sheetData>{body}</sheetData></worksheet>',
            )
        items = "".join(f"<si><t>{text}</t></si>" for text in strings)
        book.writestr("xl/sharedStrings.xml", f'<sst xmlns="{NS}">{items}</sst>')
    return path


class Book:
    """A source with the sheet ``va`` and the data source ``ADB`` that ``read_release`` accepts."""

    def __init__(self, prepare: ModuleType, folder: Path) -> None:
        self.prepare = prepare
        self.path = folder / "wgi.xlsx"
        self.header: list[Any] = [*prepare.HEADER, "ADB mean"]
        self.rows = [self.row("BRA", 1996), self.row("BRA", 1998, 0.5, 0.25, 70.0)]

    def row(
        self,
        code: str,
        year: int,
        est: Any = 0.25,
        se: Any = 0.5,
        score: Any = 60.0,
        at: dict[int, Any] | None = None,
    ) -> list[Any]:
        """A row of ``va``. ``at`` replaces cells by position, from 0."""
        row: list[Any] = [f"{code}va{year}", "Brazil", code, "", "High income", str(year), "va", 4]
        row += [est, se, -1.0, 1.0, score, 4.5, 50.0, 70.0, ".."]
        for position, value in (at or {}).items():
            row[position] = value
        return row

    def read(self) -> Any:
        sheets = {"va": [self.header, *self.rows]}
        return self.prepare.read_release(workbook(self.path, sheets))

    def fails(self, message: str) -> None:
        with pytest.raises(self.prepare.PrepareError, match=message):
            self.read()


@pytest.fixture
def book(wgi_prepare: ModuleType, tmp_path: Path) -> Book:
    return Book(wgi_prepare, tmp_path)


def test_read_release(book: Book) -> None:
    release = book.read()
    assert release.entities == [book.prepare.Entity("BRA", "Brazil", "va", 2)]
    assert release.sheets == ["va"]
    assert release.values == {("BRA", "va"): {1996: (0.25, 0.5, 60.0), 1998: (0.5, 0.25, 70.0)}}


def test_the_marks_of_a_missing_number(book: Book) -> None:
    """A row without the three numbers has no values, whichever the mark."""
    book.rows += [
        book.row("PRT", 1996, "..", "..", ".."),
        book.row("PRT", 1998, ERROR, ERROR, ERROR),
        book.row("PRT", 2000, None, None, None),
        book.row("PRT", 2002, "", "", ""),
    ]
    assert set(book.read().values) == {("BRA", "va")}


def test_the_text_of_a_number_is_kept_to_the_last_digit(book: Book) -> None:
    book.rows = [book.row("BRA", 1996, "0.17778729999999998")]
    assert book.read().values["BRA", "va"][1996][0] == 0.17778729999999998


@pytest.mark.parametrize("mark", ["n/a", "NA", "-", "nan", "inf", "1,5"])
def test_an_unknown_mark(book: Book, mark: str) -> None:
    book.rows[0] = book.row("BRA", 1996, mark)
    book.fails(f"Governance estimate .* is '{mark}', not a number or a mark of a missing one")


def test_some_numbers_of_a_row(book: Book) -> None:
    book.rows[0] = book.row("BRA", 1996, 0.25, "..", 60.0)
    book.fails("BRA 1996 has only some of the estimate, error and score")


def test_a_repeated_row(book: Book) -> None:
    book.rows.append(book.row("BRA", 1996))
    book.fails("BRA va 1996 is repeated")


def test_a_key_that_does_not_match_the_row(book: Book) -> None:
    book.rows[0] = book.row("BRA", 1996, at={KEY: "BRAva1997"})
    book.fails("the key is 'BRAva1997'")


def test_the_dimension_of_a_row_is_its_sheet(book: Book) -> None:
    book.rows[0] = book.row("BRA", 1996, at={DIMENSION: "pv"})
    book.fails("the dimension is 'pv'")


def test_a_code_with_two_names(book: Book) -> None:
    book.rows[1] = book.row("BRA", 1998, at={NAME: "Brasil"})
    book.fails(r"BRA is 'Brasil' and was 'Brazil'")


@pytest.mark.parametrize("year", ["1995", "2026", "1996.5", ""])
def test_a_year_out_of_range(book: Book, year: str) -> None:
    book.rows[0] = book.row("BRA", 1996, at={YEAR: year})
    book.fails("the year")


def test_a_changed_header(book: Book) -> None:
    book.header[8] = "Governance estimate (-3 to +3)"
    book.fails("column 9 is 'Governance estimate .-3 to \\+3.', not 'Governance estimate")


def test_an_unknown_column(book: Book) -> None:
    book.header.append("Score of the experts")
    book.fails("unknown column 'Score of the experts'")


def test_a_sheet_with_other_data_sources(book: Book) -> None:
    sheets = {"va": [book.header, *book.rows], "pv": [[*book.prepare.HEADER, "AFR mean"]]}
    with pytest.raises(book.prepare.PrepareError, match="do not have the same data sources"):
        book.prepare.read_release(workbook(book.path, sheets))


def test_an_empty_cell_in_the_header(book: Book) -> None:
    book.header[16] = None
    book.header.append("AFR mean")
    book.fails("the header has an empty cell")
