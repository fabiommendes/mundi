"""``hdr/prepare.py`` on a small hand-written source; no network."""

import shutil
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

NA = r"\N"
INDICATORS = "column,code,indicator,unit,doc,_prov\n"
ENTITIES = "code,name,id,reason,note,_prov\n"
REGIONS = {"BRA": "BR", "SRB": "RS", "PRT": "PT"}
COUNTRIES = {*REGIONS.values(), "XK"}
COLUMNS = [
    *("iso3", "country", "hdicode", "region", "hdi_rank_2025", "hdi_2024", "hdi_2025"),
    *(f"le_{year}" for year in range(2015, 2026)),
    "pop_total_2025",
]


class Spine:
    def resolve(self, code: str, /) -> str | None:
        return REGIONS.get(code)

    def is_country(self, rid: str, /) -> bool | None:
        return True if rid in COUNTRIES else None


class World:
    """The curated tables and a source with the indicators ``hdi`` and ``le``."""

    def __init__(self, prepare: ModuleType, folder: Path) -> None:
        self.prepare = prepare
        self.root = folder / "hdr"
        shutil.copytree(prepare.ROOT / "curated", self.root / "curated")
        self.indicators = {
            "hdi": ["hdi", "Human Development Index (value)", "index", "The index."],
            "life_expectancy": ["le", "Life Expectancy at Birth (years)", "years", "Years."],
        }
        self.entities: dict[str, list[str]] = {
            "BRA": ["Brazil", "BR", NA, NA],
            "PRT": ["Portugal", "PT", NA, NA],
            "ZZA.VHHD": ["Very high human development", NA, "aggregate", NA],
            "ZZK.WORLD": ["World", "XX", NA, "The World group."],
        }
        self.columns = list(COLUMNS)
        e = self.prepare.Entity
        self.found = [
            e("BRA", "Brazil", 2, "High", 2),
            e("PRT", "Portugal", 3, "Very High", 1),
            e("ZZA.VHHD", "Very high human development", 4),
            e("ZZK.WORLD", "World", 5),
        ]
        self.values: dict[tuple[str, str], dict[int, float]] = {
            ("BRA", "hdi"): {2024: 0.796, 2025: 0.798},
            ("BRA", "le"): {2015: 1 / 3, 2024: 76.0},
            ("PRT", "hdi"): {2024: 0.891, 2025: 0.892},
            ("PRT", "le"): {2024: 82.5, 2025: 0.0},
            ("ZZK.WORLD", "hdi"): {2025: 0.764},
        }
        self.codebook = {
            "iso3": ("ISO3", "-"),
            "country": ("HDR Country Name", "-"),
            "hdicode": ("Human Development Groups", "-"),
            "region": ("UNDP Developeing Regions", "-"),
            "hdi_rank": ("HDI Rank", "2025"),
            "hdi": ("Human Development Index (value)", "2024-2025"),
            "le": ("Life Expectancy at Birth (years)", "2015-2025"),
            "pop_total": ("Population, total (millions)", "2025-2025"),
        }

    def run(self) -> dict[str, pd.DataFrame]:
        for name, header, rows in (
            ("indicators", INDICATORS, self.indicators),
            ("entities", ENTITIES, self.entities),
        ):
            lines = "".join(f"{','.join([key, *rows[key], '1'])}\n" for key in sorted(rows))
            (self.root / "curated" / f"{name}.csv").write_text(header + lines, "utf-8")
        release = self.prepare.Release(self.columns, self.found, self.values)
        book = {k: self.prepare._Definition(*v) for k, v in self.codebook.items()}  # pyright: ignore[reportPrivateUsage]
        return self.prepare.prepare(self.root, release, book, Spine())

    def fails(self, message: str) -> None:
        with pytest.raises(self.prepare.PrepareError, match=message):
            self.run()


@pytest.fixture
def make(hdr_prepare_module: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    monkeypatch.setattr(
        hdr_prepare_module,
        "NOT_SHIPPED",
        {"region": "of UNDP", "pop_total": "copied from elsewhere"},
    )
    return World(hdr_prepare_module, tmp_path)


def rows(frame: pd.DataFrame) -> list[tuple[Any, ...]]:
    cells: Any = frame.astype(object)
    return sorted(cells.where(cells.notna(), None).itertuples(index=False, name=None))


#
# THE TABLES
#


def test_the_series_has_every_value_and_no_empty_row(make: World) -> None:
    assert rows(make.run()["series"]) == [
        ("BR", 2015, None, 1 / 3, 2015),
        ("BR", 2024, 0.796, 76.0, 2024),
        ("BR", 2025, 0.798, None, 2025),
        ("PT", 2024, 0.891, 82.5, 2024),
        ("PT", 2025, 0.892, 0.0, 2025),
        ("XX", 2025, 0.764, None, 2025),
    ]


def test_the_most_recent_value_has_the_year_as_provenance(make: World) -> None:
    frames = make.run()
    assert rows(frames["latest_hdi"]) == [
        ("BR", 0.798, 2025),
        ("PT", 0.892, 2025),
        ("XX", 0.764, 2025),
    ]
    assert rows(frames["latest_life_expectancy"]) == [("BR", 76.0, 2024), ("PT", 0.0, 2025)]
    prov = frames["_prov"].set_index("prov")
    assert str(prov.loc[2024, "ref"])[:10] == "2024-12-31"
    assert set(prov["source_id"]) == {make.prepare.SOURCE}


def test_a_value_over_the_age_limit_stays_in_the_series_only(make: World) -> None:
    """Brazil has a life expectancy of 2015 and of 2024; leave only 2015."""
    del make.values["BRA", "le"][2024]
    frames = make.run()
    assert rows(frames["latest_life_expectancy"]) == [("PT", 0.0, 2025)]
    assert ("BR", 2015, None, 1 / 3, 2015) in rows(frames["series"])


def test_a_zero_is_a_value(make: World) -> None:
    assert ("PT", 0.0, 2025) in rows(make.run()["latest_life_expectancy"])


def test_the_ranking_has_the_rank_and_the_group_of_2025(make: World) -> None:
    assert rows(make.run()["ranking"]) == [("BR", 2, "high", 2025), ("PT", 1, "very_high", 2025)]


def test_the_levels_of_the_group_run_from_the_highest(make: World) -> None:
    dtype: Any = make.run()["ranking"]["hdi_group"].dtype
    assert list(dtype.categories) == ["very_high", "high", "medium", "low"]


def test_the_groups_of_the_report_are_dropped_with_their_line(make: World) -> None:
    (row,) = rows(make.run()["_dropped"])
    assert row == (
        make.prepare.SOURCE,
        4,
        "aggregate",
        "iso3=ZZA.VHHD; country=Very high human development",
    )


def test_a_tie_shares_the_rank(make: World) -> None:
    make.entities["PRT"] = ["Portugal", "PT", NA, NA]
    make.found[1] = make.prepare.Entity("PRT", "Portugal", 3, "High", 2)
    make.values["PRT", "hdi"][2025] = 0.798
    assert rows(make.run()["ranking"]) == [("BR", 2, "high", 2025), ("PT", 2, "high", 2025)]


#
# THE COLUMNS AND THE CODEBOOK
#


def test_a_new_column_of_the_source_fails(make: World) -> None:
    make.columns.append("gnipc_2025")
    make.fails("the column 'gnipc_2025', which is not shipped nor excused")


def test_a_new_year_fails(make: World) -> None:
    make.columns.append("hdi_2026")
    make.fails("the years of hdi are 2024 to 2026, not up to 2025")


def test_a_gap_in_the_years_fails(make: World) -> None:
    make.columns.remove("le_2020")
    make.fails("the years of le are 2015 to 2025")


def test_a_column_that_is_not_in_the_codebook(make: World) -> None:
    del make.codebook["pop_total"]
    make.fails("pop_total_2025'?, which is not in the codebook")


def test_a_changed_definition(make: World) -> None:
    make.codebook["hdi"] = ("Human Development Index (value, new method)", "2024-2025")
    make.fails("the indicator is 'Human Development Index \\(value\\)' and the codebook has")


def test_other_years_in_the_codebook(make: World) -> None:
    make.codebook["hdi"] = ("Human Development Index (value)", "1990-2025")
    make.fails("the codebook has the years '1990-2025'")


def test_a_shipped_indicator_that_is_not_a_column(make: World) -> None:
    make.indicators["gni"] = ["gnipc", "GNI", "2021 PPP$", "Income."]
    make.fails(r"gni \(gnipc\) is not a column of the source")


def test_two_columns_of_one_code(make: World) -> None:
    make.indicators["hdi_again"] = ["hdi", "Human Development Index (value)", "index", "Again."]
    make.fails("hdi is the code of two columns")


def test_a_column_shipped_and_excused(make: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(make.prepare.NOT_SHIPPED, "hdi", "by mistake")
    make.fails("hdi is both shipped and in NOT_SHIPPED")


def test_an_excuse_for_a_column_that_is_gone(make: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(make.prepare.NOT_SHIPPED, "mf", "the footprint")
    make.fails("NOT_SHIPPED: mf is not a column of the source")


def test_an_indicator_that_stopped(make: World) -> None:
    make.values["PRT", "le"] = {2024: 82.5}
    make.fails(r"life_expectancy \(le\) has no value in 2025")


def test_a_value_that_is_not_a_number(make: World) -> None:
    make.values["BRA", "hdi"][2025] = float("nan")
    make.fails("BRA hdi has a value that is not a number")


def test_a_value_out_of_the_years(make: World) -> None:
    make.values["BRA", "hdi"][1980] = 0.5
    make.fails("BRA hdi has a value outside 1990 to 2025")


#
# THE ENTITIES
#


def test_unknown_entity(make: World) -> None:
    make.found.append(make.prepare.Entity("SRB", "Serbia", 6))
    make.fails(r"SRB \(Serbia\) has no row in entities.csv")


def test_stale_row(make: World) -> None:
    make.entities["SRB"] = ["Serbia", "RS", NA, NA]
    make.fails("SRB is not an entity of the source")


def test_changed_country_name(make: World) -> None:
    make.found[0] = make.prepare.Entity("BRA", "Brasil", 2, "High", 2)
    make.fails(r"BRA \(Brazil\): the source has 'Brasil'")


def test_another_region_needs_a_note(make: World) -> None:
    make.entities["BRA"] = ["Brazil", "PT", NA, NA]
    make.fails("BRA is BR, not PT: a note must say why")


def test_two_entities_of_one_region(make: World) -> None:
    make.entities["PRT"] = ["Portugal", "BR", NA, "wrong"]
    make.fails("BR is also the id of BRA")


def test_unknown_region(make: World) -> None:
    make.entities["PRT"] = ["Portugal", "KO", NA, "wrong"]
    make.fails("KO is not a country of the spine")


def test_neither_an_id_nor_a_reason(make: World) -> None:
    make.entities["PRT"] = ["Portugal", NA, NA, "no id"]
    make.fails("needs either an id or a reason")


def test_a_country_is_not_an_aggregate(make: World) -> None:
    make.entities["BRA"] = ["Brazil", NA, "aggregate", NA]
    make.fails("is a country code, not a group of the report")


def test_only_the_world_is_a_group_with_an_id(make: World) -> None:
    make.entities["ZZA.VHHD"] = ["Very high human development", "BR", NA, "wrong"]
    make.fails("is a group of the report: only the World can have an id")


def test_the_world_needs_a_note(make: World) -> None:
    make.entities["ZZK.WORLD"] = ["World", "XX", NA, NA]
    make.fails("only the World can have an id \\(XX\\), with a note")


#
# THE RANK AND THE GROUP
#


def test_a_rank_without_a_group(make: World) -> None:
    make.found[0] = make.prepare.Entity("BRA", "Brazil", 2, None, 2)
    make.fails(r"BRA \(Brazil\) has only one of hdicode and hdi_rank_2025")


def test_an_unknown_group(make: World) -> None:
    make.found[0] = make.prepare.Entity("BRA", "Brazil", 2, "Very Low", 2)
    make.fails("unknown hdicode 'Very Low'")


def test_a_group_that_the_hdi_does_not_give(make: World) -> None:
    make.found[0] = make.prepare.Entity("BRA", "Brazil", 2, "Very High", 2)
    make.fails("HDI 0.798 is high, the source says very_high")


@pytest.mark.parametrize(("hdi", "group"), [(0.8, "Very High"), (0.7, "High"), (0.55, "Medium")])
def test_the_limits_belong_to_the_group_above(make: World, hdi: float, group: str) -> None:
    make.values["BRA", "hdi"][2025] = hdi
    make.found[0] = make.prepare.Entity("BRA", "Brazil", 2, group, 2)
    make.values["PRT", "hdi"][2025] = 0.9
    make.run()


def test_a_rank_without_an_hdi_of_2025(make: World) -> None:
    del make.values["BRA", "hdi"][2025]
    make.fails("has a rank and no HDI in 2025")


def test_a_rank_that_does_not_follow_the_hdi(make: World) -> None:
    make.found[0] = make.prepare.Entity("BRA", "Brazil", 2, "High", 1)
    make.found[1] = make.prepare.Entity("PRT", "Portugal", 3, "Very High", 2)
    make.fails("hdi_rank_2025 1 has a lower HDI than a country with rank 2")


def test_a_dropped_entity_with_a_rank(make: World) -> None:
    make.found[2] = make.prepare.Entity("ZZA.VHHD", "Very high human development", 4, "High", 3)
    make.fails("is dropped and has a rank")


#
# THE FILES
#


def test_stale_finds_changed_missing_and_unexpected_files(make: World) -> None:
    frames = make.run()
    make.prepare.write(make.root, frames, make.root)
    assert make.prepare.stale(make.root, frames) == []
    (make.root / "data" / "ranking.csv").write_text("id,hdi_rank,hdi_group,_prov\n", "utf-8")
    (make.root / "data" / "latest_old.csv").write_text("id,old,_prov\n", "utf-8")
    (make.root / "schema" / "series.schema.toml").unlink()
    assert make.prepare.stale(make.root, frames) == [
        "data/latest_old.csv",
        "data/ranking.csv",
        "schema/series.schema.toml",
    ]


#
# READING THE SOURCE
#

HEADER = "iso3,country,hdicode,region,hdi_rank_2025,hdi_2024,hdi_2025,mf_2025\r\n"


def csv_file(path: Path, text: str, encoding: str = "cp1252") -> Path:
    path.write_bytes(text.encode(encoding))
    return path


def test_read_release(hdr_prepare_module: ModuleType, tmp_path: Path) -> None:
    text = (
        HEADER + "CIV,Côte d'Ivoire,Medium,SSA,158,,0.5,1.5\r\nZZK.WORLD,World,,,,0.763,0.764,\r\n"
    )
    release = hdr_prepare_module.read_release(csv_file(tmp_path / "a.csv", text), ["hdi"], "cp1252")
    e = hdr_prepare_module.Entity
    assert release.entities == [
        e("CIV", "Côte d'Ivoire", 2, "Medium", 158),
        e("ZZK.WORLD", "World", 3),
    ]
    assert release.values == {
        ("ZZK.WORLD", "hdi"): {2024: 0.763, 2025: 0.764},
        ("CIV", "hdi"): {2025: 0.5},
    }
    assert release.columns == HEADER.strip().split(",")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            HEADER + "BRA,Brazil,High,LAC,83,0.7,0.8,1\r\nBRA,Brazil,High,LAC,83,0.7,0.8,1\r\n",
            "empty or repeated",
        ),
        (HEADER + ",Brazil,High,LAC,83,0.7,0.8,1\r\n", "empty or repeated"),
        (HEADER + "BRA,Brazil,High,LAC,83,0.7\r\n", "6 fields, not 8"),
        (HEADER + "BRA,Brazil,High,LAC,83,0.7,x,1\r\n", "BRA hdi has a value that is not a number"),
        (HEADER + "BRA,Brazil,High,LAC,8x,0.7,0.8,1\r\n", "not a whole number"),
        ("iso3,country,hdicode,region,hdi_rank_2025,hdi_2025,hdi_2025\r\n", "repeats a column"),
        ("iso3,country,hdicode\r\n", "no column"),
    ],
)
def test_read_release_of_another_layout(
    hdr_prepare_module: ModuleType, tmp_path: Path, text: str, message: str
) -> None:
    with pytest.raises(hdr_prepare_module.PrepareError, match=message):
        hdr_prepare_module.read_release(csv_file(tmp_path / "a.csv", text), ["hdi"], "cp1252")


def test_read_release_of_the_wrong_encoding(hdr_prepare_module: ModuleType, tmp_path: Path) -> None:
    path = csv_file(
        tmp_path / "a.csv", HEADER + "BRA,Brazil\x81,High,LAC,83,0.7,0.8,1\r\n", "latin-1"
    )
    with pytest.raises(hdr_prepare_module.PrepareError, match="is not cp1252"):
        hdr_prepare_module.read_release(path, ["hdi"], "cp1252")


NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
STRINGS = ["Full name", "Short name", "Time series", "HDI", "hdi", "1990-2025", "Group", "HDI_f"]


def workbook(path: Path, sheets: dict[str, str]) -> Path:
    """An Excel file with shared strings; a cell is ``s`` for a string or a number."""
    with zipfile.ZipFile(path, "w") as book:
        items = "".join(f"<si><t>{text}</t></si>" for text in STRINGS)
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
            book.writestr(
                f"xl/worksheets/sheet{n}.xml",
                f'<worksheet xmlns="{NS}"><sheetData>{body}</sheetData></worksheet>',
            )
    return path


def row(number: int, *cells: tuple[str, int]) -> str:
    body = "".join(f'<c r="{col}{number}" t="s"><v>{n}</v></c>' for col, n in cells)
    return f'<row r="{number}">{body}</row>'


HEAD = row(1, ("A", 0), ("B", 1), ("C", 2))
CODEBOOK = {"codebook": HEAD + row(2, ("A", 3), ("B", 4), ("C", 5)) + row(3, ("A", 6))}


def test_read_codebook(hdr_prepare_module: ModuleType, tmp_path: Path) -> None:
    sheets = {"other": "", **CODEBOOK}
    sheets["codebook"] += row(4, ("A", 3), ("B", 7))
    book = hdr_prepare_module.read_codebook(workbook(tmp_path / "meta.xlsx", sheets))
    assert {k: (v.name, v.years) for k, v in book.items()} == {
        "hdi": ("HDI", "1990-2025"),
        "hdi_f": ("HDI", ""),
    }


@pytest.mark.parametrize(
    ("sheets", "message"),
    [
        ({"other": HEAD}, "no sheet 'codebook'"),
        ({"codebook": row(1, ("A", 3), ("B", 4))}, "does not start with"),
        ({"codebook": CODEBOOK["codebook"] + row(4, ("B", 4))}, "repeats 'hdi'"),
    ],
)
def test_read_codebook_of_another_layout(
    hdr_prepare_module: ModuleType, tmp_path: Path, sheets: dict[str, str], message: str
) -> None:
    with pytest.raises(hdr_prepare_module.PrepareError, match=message):
        hdr_prepare_module.read_codebook(workbook(tmp_path / "meta.xlsx", sheets))


@pytest.mark.parametrize(
    ("reference", "position"), [("A1", 0), ("Z9", 25), ("AA10", 26), ("BR2", 69)]
)
def test_column(hdr_prepare_module: ModuleType, reference: str, position: int) -> None:
    assert hdr_prepare_module._column(reference) == position  # pyright: ignore[reportPrivateUsage]
