"""``codps/prepare.py`` on small hand-written sources; no network."""

import shutil
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

NA = r"\N"
COUNTRIES = "id,iso3,year,year_in_file,ref,nature,top_open,name_column,national,evidence,_prov\n"
UNITS = "country,pcode,name,id,spine_name,reason,note,_prov\n"
MISSING = "id,note,_prov\n"
EXCEPTIONS = "country,check,max_gap,reason,_prov\n"


class Spine:
    """Two countries: AA with three units and BB with one."""

    def __init__(self) -> None:
        self.children = {
            "AA": {"AA-1": "Alpha", "AA-2": "Region de Beta", "AA-3": "Third"},
            "BB": {"BB-1": "Gamma"},
        }

    def is_country(self, rid: str, /) -> bool | None:
        return True if rid in self.children else None

    def units(self, country: str, /) -> dict[str, str]:
        return self.children[country]


def groups(top: int) -> list[str]:
    return [*(f"{lo}_{lo + 4}" for lo in range(0, top, 5)), f"{top}+"]


class World:
    """The curated tables and the files of AA (projection, 80+) and BB (census, 65+)."""

    def __init__(self, prepare: ModuleType, folder: Path) -> None:
        self.prepare = prepare
        self.root = folder / "codps"
        shutil.copytree(prepare.ROOT / "curated", self.root / "curated")
        self.countries: dict[str, list[str]] = {
            "AA": [
                "aaa",
                "2020",
                "true",
                "2020-12-31",
                "projection",
                "80",
                "NAME",
                "file",
                "Evidence.",
            ],
            "BB": [
                "bbb",
                "2011",
                "false",
                "2011-10-30",
                "census",
                "65",
                "NAME",
                "units",
                "Evidence.",
            ],
        }
        self.units: dict[tuple[str, str], list[str]] = {
            ("AA", "A1"): ["Alpha", "AA-1", "Alpha", NA, NA],
            ("AA", "A2"): ["Beta", "AA-2", "Region de Beta", NA, NA],
            ("AA", "A9"): ["Zone", NA, NA, "undelimited_zone", "It has no region."],
            ("BB", "B1"): ["Gamma", "BB-1", "Gamma", NA, NA],
        }
        self.missing: dict[str, list[str]] = {"AA-3": ["Counted in Alpha."]}
        self.exceptions: dict[tuple[str, str], list[str]] = {}
        self.spine = Spine()
        self.files = {
            "codps-aaa-adm0": self.file(80, 2020, [("", "", 0)], "AA"),
            "codps-aaa-adm1": self.file(
                80, 2020, [("A1", "Alpha", 1), ("A2", "Beta", 2), ("A9", "Zone", 3)], "AA"
            ),
            "codps-bbb-adm0": self.file(65, None, [("", "", 0)], "BB"),
            "codps-bbb-adm1": self.file(65, None, [("B1", "Gamma", 4)], "BB"),
        }
        self.fix_national()

    def cells(self, top: int, seed: int) -> dict[tuple[str, str], int]:
        """Figures that pass every check: female ``seed + n``, male ``2 * seed + n`` per group."""
        cells: dict[tuple[str, str], int] = {}
        for n, age in enumerate(groups(top)):
            cells["F", age] = seed + n
            cells["M", age] = 2 * seed + n
            cells["T", age] = 3 * seed + 2 * n
        for sex in "FMT":
            cells[sex, "TL"] = sum(v for (s, a), v in cells.items() if s == sex and a != "TL")
        return cells

    def file(self, top: int, year: int | None, units: list[tuple[str, str, int]], cc: str) -> Any:
        rows = [
            self.prepare.SourceRow(i + 2, cc, p, n, year, self.cells(top, seed * 10 + 5))
            for i, (p, n, seed) in enumerate(units)
        ]
        return self.prepare.SourceFile(rows, top, year is not None)

    def fix_national(self) -> None:
        """Make each national file the sum of its units, as the sources are."""
        for iso, top, year, cc in (("aaa", 80, 2020, "AA"), ("bbb", 65, None, "BB")):
            total: dict[tuple[str, str], int] = {}
            for row in self.files[f"codps-{iso}-adm1"].rows:
                for key, value in row.cells.items():
                    total[key] = total.get(key, 0) + value
            row = self.prepare.SourceRow(2, cc, "", "", year, total)
            self.files[f"codps-{iso}-adm0"] = self.prepare.SourceFile([row], top, year is not None)

    def edit(self, name: str, row: int, **changes: Any) -> None:
        """Replace fields of a row of a file (``cells`` by key, others by name)."""
        file = self.files[name]
        rows = list(file.rows)
        old = rows[row]
        cells = dict(old.cells)
        cells.update(changes.pop("cells", {}))
        rows[row] = self.prepare.SourceRow(**{**old.__dict__, **changes, "cells": cells})
        self.files[name] = self.prepare.SourceFile(rows, file.top_open, file.has_year)

    def run(self) -> dict[str, pd.DataFrame]:
        folder = self.root / "curated"
        tables: list[tuple[str, str, dict[Any, list[str]]]] = [
            ("countries", COUNTRIES, {(k,): v for k, v in self.countries.items()}),
            ("units", UNITS, self.units),
            ("missing", MISSING, {(k,): v for k, v in self.missing.items()}),
            ("exceptions", EXCEPTIONS, self.exceptions),
        ]
        for name, header, rows in tables:
            lines = "".join(
                f"{','.join([*key, *(_cell(c) for c in rows[key]), '1'])}\n" for key in sorted(rows)
            )
            (folder / f"{name}.csv").write_text(header + lines, "utf-8")
        release = self.prepare.Release(self.files)
        return self.prepare.prepare(self.root, release, self.spine)

    def fails(self, message: str) -> None:
        with pytest.raises(self.prepare.PrepareError, match=message):
            self.run()


def _cell(text: str) -> str:
    return f'"{text}"' if "," in text else text


@pytest.fixture
def make(codps_prepare_module: ModuleType, tmp_path: Path) -> World:
    return World(codps_prepare_module, tmp_path)


def table(frames: dict[str, pd.DataFrame]) -> dict[str, dict[str, Any]]:
    """The ``current`` table by id, without the empty cells."""
    cells: Any = frames["current"].astype(object)
    cells = cells.where(cells.notna(), None)
    return {
        row["id"]: {k: v for k, v in row.items() if v is not None}
        for row in cells.to_dict("records")
    }


#
# THE TABLES
#


def test_a_projection_fills_the_plain_columns_and_a_census_the_census_ones(make: World) -> None:
    rows = table(make.run())
    assert set(rows) == {"AA", "AA-1", "AA-2", "BB", "BB-1"}
    alpha = rows["AA-1"]
    assert alpha["population"] == alpha["population_f"] + alpha["population_m"]
    assert not any(key.startswith("census_") for key in alpha)
    gamma = rows["BB-1"]
    assert "census_population" in gamma and "population" not in gamma
    assert not any(key.startswith(("pop_", "population")) for key in gamma)


def test_the_open_columns_add_up_the_published_groups(make: World) -> None:
    alpha = table(make.run())["AA-1"]
    cells = make.files["codps-aaa-adm1"].rows[0].cells
    by_age = {age: v for (s, age), v in cells.items() if s == "F" and age != "TL"}
    assert alpha["pop_f_0_4"] == by_age["0_4"]
    assert alpha["pop_f_65"] == sum(
        v for a, v in by_age.items() if int(a.split("_")[0].rstrip("+")) >= 65
    )
    assert alpha["pop_f_80"] == by_age["80+"]
    assert "pop_f_100" not in alpha and "pop_f_80_84" not in alpha


def test_an_open_column_is_empty_where_the_groups_have_no_boundary(make: World) -> None:
    gamma = table(make.run())["BB-1"]
    assert "census_pop_f_80" not in gamma and "census_pop_f_100" not in gamma
    assert gamma["census_pop_f_65"] == make.files["codps-bbb-adm1"].rows[0].cells["F", "65+"]
    assert "census_pop_f_60_64" in gamma


def test_the_provenance_has_the_method_and_the_date_of_the_country(make: World) -> None:
    frames = make.run()
    prov = frames["_prov"].set_index("source_id")
    assert prov.loc["codps-aaa-adm1", "method"] == "projected"
    assert str(prov.loc["codps-aaa-adm1", "ref"])[:10] == "2020-12-31"
    assert prov.loc["codps-bbb-adm0", "method"] == "observed"
    assert str(prov.loc["codps-bbb-adm0", "ref"])[:10] == "2011-10-30"
    current = frames["current"].set_index("id")
    aa = prov.loc["codps-aaa-adm0", "prov"]
    assert current.loc["AA", "_prov"] == aa and current.loc["AA-1", "_prov"] == aa + 1


def test_a_unit_without_a_region_is_dropped_with_its_reason(make: World) -> None:
    dropped = make.run()["_dropped"]
    (row,) = dropped.to_dict("records")
    assert (row["source_id"], row["row"], row["reason"]) == (
        "codps-aaa-adm1",
        4,
        "undelimited_zone",
    )
    assert "A9" in row["raw"]


def test_a_wrong_national_file_is_replaced_by_the_sum_of_the_units(make: World) -> None:
    make.countries["BB"][-2] = "units"
    units = make.files["codps-bbb-adm1"].rows[0].cells
    small = make.cells(65, 1)
    make.edit("codps-bbb-adm0", 0, cells=small)
    gap = max(abs(units[key] - small[key]) for key in units)
    make.exceptions["BB", "units_national"] = [str(gap), "The national file is wrong."]
    rows = table(make.run())
    assert rows["BB"]["census_population"] == rows["BB-1"]["census_population"]


#
# THE CHECKS OF THE FIGURES
#


@pytest.mark.parametrize(
    ("check", "change", "gap"),
    [
        ("sex_total", {("T", "TL"): 1}, 1),
        ("sex_bins", {("T", "10_14"): 1}, 1),
        ("bins_total", {("F", "TL"): -2, ("T", "TL"): -2}, 2),
    ],
)
def test_each_check_of_a_row_fails_without_an_exception(
    make: World, check: str, change: dict[tuple[str, str], int], gap: int
) -> None:
    old = make.files["codps-aaa-adm1"].rows[0].cells
    cells = {key: old[key] + delta for key, delta in change.items()}
    make.edit("codps-aaa-adm1", 0, cells=cells)
    make.fix_national()
    make.fails(f"AA: {check} fails by")


def test_the_units_must_add_up_to_the_national_file(make: World) -> None:
    old = make.files["codps-aaa-adm0"].rows[0].cells
    make.edit(
        "codps-aaa-adm0",
        0,
        cells={
            ("F", "5_9"): old["F", "5_9"] + 7,
            ("F", "TL"): old["F", "TL"] + 7,
            ("T", "TL"): old["T", "TL"] + 7,
        },
    )
    make.fails("AA: units_national fails by 7")


def test_an_exception_with_the_exact_gap_excuses_the_check(make: World) -> None:
    make.edit(
        "codps-aaa-adm1",
        0,
        cells={("T", "TL"): make.files["codps-aaa-adm1"].rows[0].cells["T", "TL"] + 3},
    )
    make.fix_national()
    make.exceptions["AA", "sex_total"] = ["3", "Truncated cells."]
    make.exceptions["AA", "bins_total"] = ["3", "Truncated cells."]
    make.run()


def test_an_exception_with_another_gap_fails(make: World) -> None:
    make.edit(
        "codps-aaa-adm1",
        0,
        cells={("T", "TL"): make.files["codps-aaa-adm1"].rows[0].cells["T", "TL"] + 3},
    )
    make.fix_national()
    make.exceptions["AA", "sex_total"] = ["4", "Truncated cells."]
    make.fails("AA sex_total has max_gap 4, the source has 3")


def test_an_exception_for_a_check_that_passes_fails(make: World) -> None:
    make.exceptions["AA", "bins_total"] = ["1", "Not needed."]
    make.fails("AA bins_total has max_gap 1, the source has 0")


def test_an_exception_for_an_unknown_country_fails(make: World) -> None:
    make.exceptions["ZZ", "bins_total"] = ["1", "Not needed."]
    make.fails("ZZ is not a country")


#
# THE FILES
#


def test_the_year_of_the_file_must_be_the_one_of_the_country(make: World) -> None:
    make.edit("codps-aaa-adm1", 1, year=2021)
    make.fails("year 2021, countries.csv has 2020")


def test_the_open_age_must_be_the_one_of_the_country(make: World) -> None:
    make.countries["AA"][5] = "85"
    make.fails("the open group is 80\\+, countries.csv has 85")


def test_the_year_column_must_be_where_the_country_says(make: World) -> None:
    make.countries["BB"][2] = "true"
    make.fails("year column is False, countries.csv has True")


def test_a_row_of_another_country_fails(make: World) -> None:
    make.edit("codps-aaa-adm1", 0, country="XX")
    make.fails("ADM0_PCODE is 'XX', not AA")


def test_a_file_that_no_country_uses_fails(make: World) -> None:
    make.files["codps-ccc-adm1"] = make.files["codps-aaa-adm1"]
    make.fails("codps-ccc-adm1 is not the file of a country")


def test_a_missing_file_fails(make: World) -> None:
    del make.files["codps-aaa-adm0"]
    make.fails("codps-aaa-adm0 is not in the release")


def test_a_national_file_has_one_row(make: World) -> None:
    rows = make.files["codps-aaa-adm1"]
    make.files["codps-aaa-adm0"] = rows
    make.fails("has 3 rows, not one")


#
# THE UNITS
#


def test_a_unit_without_a_row_fails(make: World) -> None:
    del make.units["AA", "A2"]
    make.fails("AA A2 \\(Beta\\) has no row in units.csv")


def test_a_row_without_a_unit_fails(make: World) -> None:
    make.units["AA", "A5"] = ["Delta", "AA-3", "Third", NA, NA]
    make.fails("AA A5 is not a unit of the source")


def test_a_name_that_differs_from_the_source_fails(make: World) -> None:
    make.units["AA", "A1"][0] = "Alfa"
    make.fails("the source has 'Alpha'")


def test_a_region_cannot_belong_to_two_units(make: World) -> None:
    make.units["AA", "A2"][1] = "AA-1"
    make.units["AA", "A2"][2] = "Alpha"
    make.fails("AA-1 is the region of another unit")


def test_a_region_must_be_a_first_level_child_of_the_country(make: World) -> None:
    make.units["BB", "B1"][1] = "AA-1"
    make.fails("AA-1 is not a first-level region of the country")


def test_a_unit_needs_a_region_or_a_reason(make: World) -> None:
    make.units["AA", "A1"][3] = "undelimited_zone"
    make.fails("needs either an id or a reason")


def test_a_name_that_differs_from_the_spine_needs_a_note(make: World) -> None:
    make.units["AA", "A1"][2] = "Alpha Prime"
    make.fails("the name differs from the spine \\('Alpha Prime'\\): a note must say why")
    make.units["AA", "A1"][4] = "The usual name."
    make.run()


def test_a_region_of_the_spine_without_a_unit_must_be_listed(make: World) -> None:
    del make.missing["AA-3"]
    make.fails("AA-3 has no unit in the files and is not in missing.csv")


def test_a_listed_region_cannot_have_a_unit(make: World) -> None:
    make.missing["AA-1"] = ["Wrong."]
    make.fails("missing.csv: AA-1 has a unit")


#
# READING A FILE
#

BOM = "\ufeff"


def write(folder: Path, text: str) -> Path:
    path = folder / "file.csv"
    path.write_bytes(text.encode("utf-8"))
    return path


def header(*columns: str) -> str:
    return ",".join(["ADM0_PCODE", "ADM1_NAME", "ADM1_PCODE", "Year", *columns])


SMALL = ["TL", *(f"{lo:02d}_{lo + 4:02d}" for lo in range(0, 65, 5)), "65Plus"]
SMALL_COLUMNS = [f"{sex}_{age}" for sex in "FMT" for age in SMALL]


def small_row(first: str, value: int = 1) -> str:
    cells = [str(value * (14 if "TL" in c else 1)) for c in SMALL_COLUMNS]
    return ",".join([first, *cells])


def test_a_file_is_read_with_its_bom_blank_rows_and_empty_columns(
    codps_prepare_module: ModuleType, tmp_path: Path
) -> None:
    text = BOM + header(*SMALL_COLUMNS, "") + "\n"
    text += small_row("AA,Alpha,A1,2020") + ",\n" + ",,,,,\n\n"
    file = codps_prepare_module.read_source(write(tmp_path, text), "codps-aaa-adm1", "ADM1_NAME")
    assert file.top_open == 65 and file.has_year
    (row,) = file.rows
    assert (row.country, row.pcode, row.name, row.year, row.line) == ("AA", "A1", "Alpha", 2020, 2)
    assert row.cells["F", "65+"] == 1 and row.cells["T", "TL"] == 14


def test_a_value_under_a_column_without_a_name_fails(
    codps_prepare_module: ModuleType, tmp_path: Path
) -> None:
    text = header(*SMALL_COLUMNS, "") + "\n" + small_row("AA,Alpha,A1,2020") + ",5\n"
    with pytest.raises(codps_prepare_module.PrepareError, match="a value under a column without"):
        codps_prepare_module.read_source(write(tmp_path, text), "codps-aaa-adm1", "ADM1_NAME")


def test_a_value_that_is_not_a_whole_number_fails(
    codps_prepare_module: ModuleType, tmp_path: Path
) -> None:
    text = header(*SMALL_COLUMNS) + "\n" + small_row("AA,Alpha,A1,2020").replace(",1,", ",1.5,", 1)
    with pytest.raises(codps_prepare_module.PrepareError, match="is not a whole number"):
        codps_prepare_module.read_source(write(tmp_path, text), "codps-aaa-adm1", "ADM1_NAME")


def test_an_unknown_column_fails(codps_prepare_module: ModuleType, tmp_path: Path) -> None:
    text = header(*SMALL_COLUMNS, "Extra") + "\n" + small_row("AA,Alpha,A1,2020") + ",1\n"
    with pytest.raises(codps_prepare_module.PrepareError, match="'Extra' is not a key"):
        codps_prepare_module.read_source(write(tmp_path, text), "codps-aaa-adm1", "ADM1_NAME")


def test_groups_that_do_not_cover_the_ages_fail(
    codps_prepare_module: ModuleType, tmp_path: Path
) -> None:
    columns = [c for c in SMALL_COLUMNS if not c.endswith("_30_34") and c != "x"]
    text = header(*columns) + "\n"
    cells = ",".join("1" for _ in columns)
    text += f"AA,Alpha,A1,2020,{cells}\n"
    with pytest.raises(codps_prepare_module.PrepareError, match="not of five years from 0 to 65"):
        codps_prepare_module.read_source(write(tmp_path, text), "codps-aaa-adm1", "ADM1_NAME")


def test_the_groups_must_be_the_same_for_the_three_sexes(
    codps_prepare_module: ModuleType, tmp_path: Path
) -> None:
    columns = [c for c in SMALL_COLUMNS if c != "M_15_19"]
    cells = ",".join("1" for _ in columns)
    text = header(*columns) + f"\nAA,Alpha,A1,2020,{cells}\n"
    with pytest.raises(codps_prepare_module.PrepareError, match="do not have the same groups"):
        codps_prepare_module.read_source(write(tmp_path, text), "codps-aaa-adm1", "ADM1_NAME")


def test_the_pair_00_00_and_01_04_is_added_up_as_0_4(
    codps_prepare_module: ModuleType, tmp_path: Path
) -> None:
    columns = [c.replace("_00_04", "_00_00") if "_00_04" in c else c for c in SMALL_COLUMNS]
    at = [i for i, c in enumerate(columns) if c.endswith("_00_00")]
    for i in reversed(at):
        columns.insert(i + 1, columns[i].replace("_00_00", "_01_04"))
    cells = ",".join("3" if "_0" in c and c[2:] in ("00_00", "01_04") else "1" for c in columns)
    text = header(*columns) + f"\nAA,Alpha,A1,2020,{cells}\n"
    file = codps_prepare_module.read_source(write(tmp_path, text), "codps-aaa-adm1", "ADM1_NAME")
    assert file.rows[0].cells["F", "0_4"] == 6 and ("F", "0_0") not in file.rows[0].cells


def test_a_known_misspelled_column_is_fixed_by_name_and_only_there(
    codps_prepare_module: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    columns = ["M_00Plus" if c == "M_65Plus" else c for c in SMALL_COLUMNS]
    text = header(*columns) + "\n" + "AA,Alpha,A1,2020," + ",".join("1" for _ in columns) + "\n"
    monkeypatch.setattr(
        codps_prepare_module, "HEADER_FIXES", {"codps-aaa-adm1": {"M_00Plus": "M_65Plus"}}
    )
    file = codps_prepare_module.read_source(write(tmp_path, text), "codps-aaa-adm1", "ADM1_NAME")
    assert file.rows[0].cells["M", "65+"] == 1
    with pytest.raises(codps_prepare_module.PrepareError, match="do not have the same groups"):
        codps_prepare_module.read_source(write(tmp_path, text), "codps-aaa-adm0", "ADM1_NAME")
    with pytest.raises(codps_prepare_module.PrepareError, match="which is not in the header"):
        codps_prepare_module.read_source(
            write(tmp_path, text.replace("M_00Plus", "M_65Plus")), "codps-aaa-adm1", "ADM1_NAME"
        )
