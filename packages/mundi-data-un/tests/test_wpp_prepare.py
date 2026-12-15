"""``wpp/prepare.py`` on small synthetic sources: every check bites and the output is right.

The real files are 30 MB and are not available here; the synthetic ones have the shape of the
real ones (BOM, an ISO2 code ``NA``, thousands with three decimals, a stale Togo, a World row).
"""

import gzip
import io
import shutil
import zipfile
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pandas as pd
import pytest

from mundi import _providers

ROOT = Path(__file__).resolve().parent.parent
COLUMNS = [
    "LocID", "ISO3_code", "ISO2_code", "LocTypeName", "Location", "Variant", "Time",
    "AgeGrpStart", "PopMale", "PopFemale", "PopTotal",
]  # fmt: skip
# (LocID, ISO3, ISO2, name): Namibia has the ISO2 code "NA", Kosovo has no M49 code in the spine.
PLACES = [("4", "AFG", "AF", "Afghanistan"), ("516", "NAM", "NA", "Namibia"),
          ("768", "TGO", "TG", "Togo"), ("412", "XKX", "XK", "Kosovo")]  # fmt: skip
YEARS = range(1950, 2101)
STARTS = range(0, 101, 5)
Rows = list[list[str]]


def thousands(loc: str, year: int, start: int, sex: int, shift: int) -> Decimal:
    return Decimal(int(loc) * 100 + start + sex + shift) + Decimal(year % 1000) / 1000


def country_rows(shift: Callable[[str], int]) -> Rows:
    out: Rows = []
    for loc, iso3, iso2, name in PLACES:
        for year in YEARS:
            for start in STARTS:
                m, f = (thousands(loc, year, start, s, shift(loc)) for s in (0, 1))
                out.append([loc, iso3, iso2, "Country/Area", name, "Medium", str(year),
                            str(start), str(m), str(f), str(m + f)])  # fmt: skip
    return out


def world_rows(rows: Rows) -> Rows:
    sums: dict[tuple[str, str], list[Decimal]] = {}
    for r in rows:
        acc = sums.setdefault((r[6], r[7]), [Decimal(0)] * 3)
        for i in range(3):
            acc[i] += Decimal(r[8 + i])
    return [["900", "", "", "World", "World", "Medium", y, s, *map(str, v)]
            for (y, s), v in sums.items()]  # fmt: skip


def csv_text(rows: Rows) -> str:
    return "\n".join(",".join(r) for r in [COLUMNS, *rows]) + "\n"


class Files:
    """Synthetic source files in a scratch copy of the ``wpp`` directory."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.old = country_rows(lambda loc: 7 if loc == "768" else 0)  # stale Togo
        self.new = country_rows(lambda loc: 0)
        self.main_rows = self.old + world_rows(self.old)
        self.update_rows = [r for r in self.new if r[0] == "768"]
        self.members = {"WPP2024_PopulationByAge5GroupSex_Medium_Update.csv": self.update_rows}

    def write(self) -> dict[str, Path]:
        main = self.root / "main.csv.gz"
        main.write_bytes(gzip.compress(("﻿" + csv_text(self.main_rows)).encode()))
        update = self.root / "update.zip"
        with zipfile.ZipFile(update, "w") as archive:
            for name, rows in self.members.items():
                archive.writestr(name, ("﻿" + csv_text(rows)).encode())
        return {"wpp-2024": main, "wpp-2024-togo-update": update}


@pytest.fixture
def files(
    tmp_path: Path,
    spine_file: Path,
    wpp_prepare_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Files]:
    """A scratch copy of ``wpp/`` (sources and schemas), the core on the real spine, and a
    ``fetch`` that serves the synthetic files."""
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry({"mundi": spine_file})  # pyright: ignore[reportPrivateUsage]
    root = tmp_path / "wpp"
    shutil.copy(ROOT / "wpp" / "sources.toml", tmp_path / "sources.toml")
    (root).mkdir()
    shutil.copy(tmp_path / "sources.toml", root / "sources.toml")
    shutil.copytree(ROOT / "wpp" / "schema", root / "schema")
    made = Files(root)
    monkeypatch.setattr(
        wpp_prepare_module, "fetch", lambda entry, provider: made.write()[entry.name]
    )
    yield made
    _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


def run(module: ModuleType, files: Files, **kwargs: int) -> dict[str, pd.DataFrame]:
    result: dict[str, pd.DataFrame] = module.prepare(files.root, module.MundiLookup(), **kwargs)
    return result


def test_the_tables_hold_the_corrected_togo_and_the_sum_for_the_world(
    files: Files, wpp_prepare_module: ModuleType
) -> None:
    tables = run(wpp_prepare_module, files)
    series = tables["series"].set_index(["id", "year"])
    assert sorted(set(series.index.get_level_values("id"))) == ["AF", "NA", "TG", "XK", "XX"]
    assert len(series) == 5 * 151
    expected = sum(
        int(Decimal(r[10]) * 1000) for r in files.new if r[0] == "768" and r[6] == "2022"
    )
    assert series.loc[("TG", 2022), "population"] == expected
    total = sum(int(Decimal(r[10]) * 1000) for r in files.new if r[6] == "2022")
    assert series.loc[("XX", 2022), "population"] == total
    assert series.loc[("NA", 2022), "population"] > 0  # the ISO2 code "NA" is not missing
    male = tables["series_male"].set_index(["id", "year"])
    assert male.loc[("AF", 1950), "pop_m_0_4"] == int(thousands("4", 1950, 0, 0, 0) * 1000)
    assert male.loc[("AF", 1950), "pop_m_100"] == int(thousands("4", 1950, 100, 0, 0) * 1000)
    prov = tables["_prov"].set_index("prov")
    assert set(prov["source_id"]) == {"wpp-2024", "wpp-2024-togo-update"}
    assert {"derived:sum_children", "estimated", "projected"} == set(prov["method"])


def test_the_current_table_is_the_reference_year(
    files: Files, wpp_prepare_module: ModuleType
) -> None:
    tables = run(wpp_prepare_module, files, reference_year=2026)
    current = tables["current"].set_index("id")
    series = tables["series"].set_index(["id", "year"])
    assert list(current.index) == ["AF", "NA", "TG", "XK", "XX"]
    assert current.loc["AF", "population"] == series.loc[("AF", 2026), "population"]
    assert tables["current"]["_prov"].equals(
        series.loc[(slice(None), 2026), "_prov"].reset_index(drop=True)
    )
    with pytest.raises(wpp_prepare_module.PrepareError, match="reference year 1900"):
        run(wpp_prepare_module, files, reference_year=1900)


def test_a_value_that_is_not_a_whole_number_of_persons_fails(
    files: Files, wpp_prepare_module: ModuleType
) -> None:
    files.main_rows[5][8] = "12.3456"
    with pytest.raises(wpp_prepare_module.PrepareError, match="not a whole number of persons"):
        run(wpp_prepare_module, files)


@pytest.mark.parametrize("text", ["1e3", "-1", "", "1,5", "abc", "1."])
def test_text_that_is_not_a_plain_decimal_fails(wpp_prepare_module: ModuleType, text: str) -> None:
    with pytest.raises(wpp_prepare_module.PrepareError, match="not a decimal"):
        wpp_prepare_module.thousands_to_persons(pd.Series([text]), "x")


def test_scaling_is_exact_where_a_float_is_not(wpp_prepare_module: ModuleType) -> None:
    values = pd.Series(["1422584.932", "0.001", "9007199254.740", "5", "0.500", "1.2000"])
    got = wpp_prepare_module.thousands_to_persons(values, "x").tolist()
    assert got == [1_422_584_932, 1, 9_007_199_254_740, 5000, 500, 1200]


def test_a_location_without_a_code_of_the_spine_fails(
    files: Files, wpp_prepare_module: ModuleType
) -> None:
    for r in files.main_rows:
        if r[0] == "4":
            r[:3] = ["999", "ZZZ", "ZZ"]
    with pytest.raises(wpp_prepare_module.PrepareError, match=r"999 \(Afghanistan\): no code"):
        run(wpp_prepare_module, files)


def test_codes_that_disagree_fail_and_names_are_never_used(
    files: Files, wpp_prepare_module: ModuleType
) -> None:
    for r in files.main_rows:
        if r[0] == "516":
            r[2] = "AF"
    with pytest.raises(wpp_prepare_module.PrepareError, match="the codes disagree"):
        run(wpp_prepare_module, files)


def test_a_missing_year_fails(files: Files, wpp_prepare_module: ModuleType) -> None:
    files.old = [r for r in files.old if not (r[0] == "4" and r[6] == "2000")]
    files.main_rows = files.old + world_rows(files.old)
    with pytest.raises(wpp_prepare_module.PrepareError, match="lacks a year"):
        run(wpp_prepare_module, files)


def test_an_update_for_another_location_fails(files: Files, wpp_prepare_module: ModuleType) -> None:
    files.members = {
        "WPP2024_PopulationByAge5GroupSex_Medium_Update.csv": [
            r for r in files.new if r[0] in ("768", "4")
        ]
    }
    with pytest.raises(wpp_prepare_module.PrepareError, match="not Togo"):
        run(wpp_prepare_module, files)


def test_an_update_without_its_member_fails(files: Files, wpp_prepare_module: ModuleType) -> None:
    files.members = {"other.csv": files.update_rows}
    with pytest.raises(wpp_prepare_module.PrepareError, match="has no member"):
        run(wpp_prepare_module, files)


def test_a_world_row_far_from_its_countries_fails(
    files: Files, wpp_prepare_module: ModuleType
) -> None:
    next(r for r in files.main_rows if r[0] == "900")[10] = "99999999.000"
    with pytest.raises(wpp_prepare_module.PrepareError, match="World differs"):
        run(wpp_prepare_module, files)


def test_the_bom_is_dropped_and_na_stays_a_string(
    tmp_path: Path, wpp_prepare_module: ModuleType
) -> None:
    path = tmp_path / "x.csv"
    path.write_bytes(("﻿" + csv_text(country_rows(lambda loc: 0)[:21])).encode())
    frame = wpp_prepare_module._read_csv(path, None)  # pyright: ignore[reportPrivateUsage]
    assert frame.columns[0] == "LocID"
    frame = wpp_prepare_module._read_csv(  # pyright: ignore[reportPrivateUsage]
        io.BytesIO(
            ("﻿" + csv_text([r for r in country_rows(lambda loc: 0) if r[0] == "516"][:21])).encode()
        ),
        None,
    )
    assert set(frame["ISO2_code"]) == {"NA"}
