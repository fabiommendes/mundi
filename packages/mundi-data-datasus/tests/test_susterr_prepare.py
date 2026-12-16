"""``susterr/prepare.py`` on small hand-written releases; no network."""

import datetime as dt
import shutil
import zipfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

Link = tuple[str, str]
"""The health region and the macro-region of a municipality."""
Edit = Callable[[dict[str, list[list[str]]]], None]

IDS_HEADER = "id,system,key,name,reason,effective,minted_in,_prov\n"
SOBRAL_2024 = "BR-CIR:23011~2024,BR-CIR,23011,5ª RS Sobral,disambiguation,2024-11-27,2026.12.0,2\n"
OLD, NEW = dt.date(2024, 4, 30), dt.date(2024, 11, 27)
STATES = {"23": "BR-CE", "31": "BR-MG", "53": "BR-DF"}


def mun(number: int, state: str = "31") -> str:
    return f"{state}{number:04d}"


def members(count: int, cir: str, macsus: str, *, start: int = 1) -> dict[str, Link]:
    """``count`` municipalities of one region, numbered from ``start``."""
    return {mun(n, cir[:2]): (cir, macsus) for n in range(start, start + count)}


class Places:
    """A spine and a dtb with the municipalities of ``codes``."""

    def __init__(self, codes: Sequence[str]) -> None:
        self.codes = codes

    def states(self) -> Mapping[str, str]:
        return STATES

    def municipalities(self) -> Mapping[str, str]:
        return {code: f"BR-MUN:{code}0" for code in self.codes}


class World:
    """Builds releases and runs prepare on them, with its own curated tables."""

    def __init__(self, prepare: ModuleType, folder: Path) -> None:
        self.prepare = prepare
        self.root = folder / "susterr"
        shutil.copytree(prepare.ROOT / "schema", self.root / "schema")
        shutil.copytree(prepare.ROOT / "curated", self.root / "curated")
        shutil.copy(prepare.ROOT.parent / "pyproject.toml", folder)
        self.curate()

    def curate(self, ids: str = "", changes: str = "") -> None:
        curated = self.root / "curated"
        (curated / "ids.csv").write_text(IDS_HEADER + ids, "utf-8")
        (curated / "changes.csv").write_text(f"id,change,effective,source,note,_prov\n{changes}")

    def release(
        self,
        links: Mapping[str, Link],
        *,
        label: str = "x",
        date: dt.date = OLD,
        names: Mapping[str, str] | None = None,
        edit: Edit | None = None,
        known: Sequence[str] | None = None,
        **options: Any,
    ) -> Any:
        """A release with these links, after ``edit`` changes its tables."""
        cirs = sorted({cir for cir, _ in links.values()})
        macros = sorted({macsus for _, macsus in links.values()})
        names = names or {}

        def named(codes: Sequence[str]) -> list[list[str]]:
            return [[code, "S", names.get(code, f"Nome {code}")] for code in codes]

        rows = {
            "rl_municip_regsaud": [
                ["CO_MUNICIP", "CO_REGSAUD"],
                *([m, c] for m, (c, _) in links.items()),
            ],
            "rl_municip_macsaud": [
                ["CO_MUNICIP", "CO_MACSAUD"],
                *([m, c] for m, (_, c) in links.items()),
            ],
            "rl_regsaud_macsaud": [
                ["CO_REGSAUD", "CO_MACSAUD"],
                *map(list, sorted(set(links.values()))),
            ],
            "tb_regsaud": [["CO_REGSAUD", "CO_STATUS", "DS_NOME"], *named(cirs)],
            "tb_macsaud": [["CO_MACSAUD", "CO_STATUS", "DS_NOME"], *named(macros)],
        }
        if edit:
            edit(rows)
        archive = self.prepare.Archive(date, rows)
        return self.prepare.parse_release(archive, label, known or list(links), **options)

    def run(self, *releases: Any) -> dict[str, pd.DataFrame]:
        codes = sorted({m for release in releases for m in release.links["sus_cir"]})
        return self.prepare.prepare(self.root, releases, Places(codes))


@pytest.fixture
def make(susterr_prepare: ModuleType, tmp_path: Path) -> World:
    return World(susterr_prepare, tmp_path)


def rows_of(frame: pd.DataFrame, *columns: str) -> list[tuple[Any, ...]]:
    return [tuple(row) for row in frame[list(columns)].itertuples(index=False)]


def validity(frames: Mapping[str, pd.DataFrame]) -> dict[str, tuple[str, str]]:
    """``valid_from`` and ``valid_to`` by region id, an empty string for NA."""
    region = frames["region"]
    return {
        rid: ("" if pd.isna(start) else str(start)[:10], "" if pd.isna(end) else str(end)[:10])
        for rid, start, end in rows_of(region, "id", "valid_from", "valid_to")
    }


#
# THE TABLES OF ONE RELEASE
#


def test_one_release(make: World) -> None:
    links = {mun(1): ("31001", "3101"), mun(2): ("31001", "3102")}
    frames = make.run(make.release(links, names={"31001": "Alfenas - MG"}))
    assert rows_of(frames["region"], "id", "name", "type") == [
        ("BR-CIR:31001", "Alfenas", "health_region"),
        ("BR-MACSUS:3101", "Nome 3101", "health_macro_region"),
        ("BR-MACSUS:3102", "Nome 3102", "health_macro_region"),
    ]
    assert sorted(rows_of(frames["relation"], "child", "relation", "parent")) == [
        ("BR-CIR:31001", "sus_cir", "BR-MG"),
        ("BR-CIR:31001", "sus_cir_macsus", "BR-MACSUS:3101"),
        ("BR-CIR:31001", "sus_cir_macsus", "BR-MACSUS:3102"),
        ("BR-MACSUS:3101", "sus_macsus", "BR-MG"),
        ("BR-MACSUS:3102", "sus_macsus", "BR-MG"),
        ("BR-MUN:3100010", "sus_cir", "BR-CIR:31001"),
        ("BR-MUN:3100010", "sus_macsus", "BR-MACSUS:3101"),
        ("BR-MUN:3100020", "sus_cir", "BR-CIR:31001"),
        ("BR-MUN:3100020", "sus_macsus", "BR-MACSUS:3102"),
    ]
    assert frames["edge_changes"].empty and frames["aliases"].empty


def test_rows_that_are_not_municipalities_are_dropped_with_a_reason(make: World) -> None:
    def edit(rows: dict[str, list[list[str]]]) -> None:
        rows["rl_municip_macsaud"] += [["310000", "3100"], ["530020", "5303"]]
        rows["tb_regsaud"] += [["31000", "S", "Ignorado"], ["31099", "S", "Extinta"]]
        rows["tb_macsaud"].append(["3190", "N", "REGIAO NAO DEFINIDA - MG"])

    frames = make.run(make.release(members(2, "31001", "3101"), edit=edit))
    assert rows_of(frames["_dropped"], "reason", "raw") == [
        ("placeholder", "rl_municip_macsaud: 310000;3100"),
        ("federal_district_area", "rl_municip_macsaud: 530020;5303"),
        ("placeholder", "tb_regsaud: 31000;S;Ignorado"),
        ("region_without_municipality", "tb_regsaud: 31099;S;Extinta"),
        ("placeholder", "tb_macsaud: 3190;N;REGIAO NAO DEFINIDA - MG"),
    ]
    assert set(frames["_dropped"]["source_id"]) == {"base-territorial-x"}
    assert list(frames["_dropped"]["row"]) == [4, 5, 3, 4, 3]
    assert not {"BR-CIR:31099", "BR-MACSUS:3190"} & set(frames["region"]["id"])


def test_the_active_row_gives_the_name_of_a_repeated_code(make: World) -> None:
    def edit(rows: dict[str, list[list[str]]]) -> None:
        rows["tb_regsaud"].insert(1, ["31001", "IGNOR", "Nome antigo"])

    release = make.release(members(1, "31001", "3101"), edit=edit)
    assert release.names["BR-CIR", "31001"] == "Nome 31001"
    assert [d.reason for d in release.dropped] == ["superseded_name"]


#
# THE RULES THAT FAIL
#


def unknown_municipality(rows: dict[str, list[list[str]]]) -> None:
    rows["rl_municip_regsaud"].append(["319999", "31001"])


def two_regions(rows: dict[str, list[list[str]]]) -> None:
    rows["rl_municip_regsaud"].append([mun(1), "31002"])


def other_state(rows: dict[str, list[list[str]]]) -> None:
    rows["rl_municip_macsaud"][1][1] = "2301"


def placeholder_region(rows: dict[str, list[list[str]]]) -> None:
    rows["rl_municip_regsaud"][1][1] = ""


def no_region(rows: dict[str, list[list[str]]]) -> None:
    del rows["rl_municip_regsaud"][1]


def no_name(rows: dict[str, list[list[str]]]) -> None:
    del rows["tb_regsaud"][1]


def broken_name(rows: dict[str, list[list[str]]]) -> None:
    rows["tb_regsaud"][1][2] = "Caf�"


def not_utf8(rows: dict[str, list[list[str]]]) -> None:
    rows["tb_regsaud"][1][2] = b"Caf\x82".decode("utf-8", "surrogateescape")


def new_header(rows: dict[str, list[list[str]]]) -> None:
    rows["tb_macsaud"][0][2] = "NOME"


def union_release(rows: dict[str, list[list[str]]]) -> None:
    rows["rl_regsaud_macsaud"].append(["31001", "3199"])


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (unknown_municipality, r"1 code\(s\) that are not a municipality of dtb: \['319999'\]"),
        (two_regions, "has the regions 31001 and 31002"),
        (other_state, "310001 in the region '2301'"),
        (placeholder_region, "310001 in the region ''"),
        (no_region, r"without a region: \['310001'\]"),
        (no_name, "31001 is in use and has 0 names"),
        (broken_name, "31001 has the name"),
        (not_utf8, "is not UTF-8"),
        (new_header, "tb_macsaud: unexpected header"),
        (union_release, "partition_single_parent: 1 health region"),
    ],
)
def test_a_broken_release_fails(
    make: World, susterr_prepare: ModuleType, edit: Edit, message: str
) -> None:
    with pytest.raises(susterr_prepare.PrepareError, match=message):
        make.release(members(3, "31001", "3101"), edit=edit)


def test_a_late_municipality_may_be_missing_only_in_an_old_release(
    make: World, susterr_prepare: ModuleType
) -> None:
    links = members(2, "51001", "5101")
    known = [*links, "510183"]
    make.release(links, known=known)
    with pytest.raises(susterr_prepare.PrepareError, match="510183"):
        make.release(links, known=known, current=True)


#
# CHANGES BETWEEN RELEASES
#


def test_a_transfer_between_two_regions_is_one_edge_change(make: World) -> None:
    """Both regions keep 7 of 8 and 9 of 10 municipalities, as 31002 and 31092 did in 2026."""
    before = members(8, "31002", "3116") | members(9, "31092", "3116", start=9)
    after = before | {mun(1): ("31092", "3116")}
    frames = make.run(make.release(before), make.release(after, date=NEW))
    columns = ("child", "relation", "old_parent", "new_parent", "date_precision")
    assert rows_of(frames["edge_changes"], *columns) == [
        ("BR-MUN:3100010", "sus_cir", "BR-CIR:31002", "BR-CIR:31092", "release")
    ]
    assert str(frames["edge_changes"]["effective"][0])[:10] == "2024-11-27"
    assert set(validity(frames).values()) == {("", "")}


def test_a_regrouping_is_a_reuse_that_needs_an_ids_row(
    make: World, susterr_prepare: ModuleType
) -> None:
    """``23011`` had 24 municipalities and got 31 of the region 23012, which retired."""
    before = members(24, "23011", "2309") | members(31, "23012", "2309", start=25)
    after = members(55, "23011", "2309")
    releases = (
        make.release(before, names={"23011": "11ª Região Sobral"}),
        make.release(after, date=NEW, names={"23011": "5ª RS Sobral - CE"}),
    )
    with pytest.raises(susterr_prepare.PrepareError, match="BR-CIR:23011 now names a different"):
        make.run(*releases)

    make.curate(ids=SOBRAL_2024)
    frames = make.run(*releases)
    assert validity(frames) == {
        "BR-CIR:23011": ("", "2024-11-27"),
        "BR-CIR:23011~2024": ("2024-11-27", ""),
        "BR-CIR:23012": ("", "2024-11-27"),
        "BR-MACSUS:2309": ("", ""),
    }
    assert frames["aliases"].empty
    moved = rows_of(frames["edge_changes"], "old_parent", "new_parent")
    assert len(moved) == 55 and {new for _, new in moved} == {"BR-CIR:23011~2024"}


def test_a_split_macro_region_is_a_reuse(make: World, susterr_prepare: ModuleType) -> None:
    """``3101`` kept 50 of 154 municipalities in 2024; its name did not change."""
    before = members(154, "31001", "3101")
    after = {m: ("31001", "3101" if n < 50 else "3115") for n, m in enumerate(before)}
    releases = make.release(before), make.release(after, date=NEW)
    with pytest.raises(susterr_prepare.PrepareError, match="BR-MACSUS:3101 now names a different"):
        make.run(*releases)

    make.curate(
        ids="BR-MACSUS:3101~2024,BR-MACSUS,3101,SUL,disambiguation,2024-11-27,2026.12.0,2\n"
    )
    assert validity(make.run(*releases)) == {
        "BR-CIR:31001": ("", ""),
        "BR-MACSUS:3101": ("", "2024-11-27"),
        "BR-MACSUS:3101~2024": ("2024-11-27", ""),
        "BR-MACSUS:3115": ("2024-11-27", ""),
    }


def test_a_later_release_keeps_the_reused_id(make: World) -> None:
    before = members(4, "23011", "2309") | members(16, "23012", "2309", start=5)
    after = members(20, "23011", "2309")
    make.curate(ids=SOBRAL_2024)
    frames = make.run(
        make.release(before),
        make.release(after, date=NEW),
        make.release(after, date=dt.date(2025, 4, 3), names={"23011": "Sobral"}),
    )
    names = dict(rows_of(frames["region"], "id", "name"))
    assert names["BR-CIR:23011"] == "Nome 23011" and names["BR-CIR:23011~2024"] == "Sobral"
    assert rows_of(frames["aliases"], "alias", "kind", "id") == [
        ("Nome 23011", "former_name", "BR-CIR:23011~2024")
    ]


@pytest.mark.parametrize(
    ("ids", "message"),
    [
        (SOBRAL_2024, "resolves no reuse"),
        (SOBRAL_2024.replace("2024", "2023"), "ids.csv:.*not after 2024-04-30"),
        (SOBRAL_2024.replace("2024", "2027"), "ids.csv:.*not after 2024-04-30"),
    ],
)
def test_an_ids_row_that_matches_no_change_fails(
    make: World, susterr_prepare: ModuleType, ids: str, message: str
) -> None:
    make.curate(ids=ids)
    links = members(4, "23011", "2309")
    with pytest.raises(susterr_prepare.PrepareError, match=message):
        make.run(make.release(links), make.release(links, date=NEW))


def test_a_code_without_municipalities_retires_whatever_its_status(make: World) -> None:
    """DATASUS keeps ``CO_STATUS`` active for the codes it stops using."""

    def still_active(rows: dict[str, list[list[str]]]) -> None:
        rows["tb_regsaud"].append(["31002", "S", "Nome 31002"])

    before = members(9, "31001", "3101") | members(1, "31002", "3101", start=10)
    frames = make.run(
        make.release(before),
        make.release(members(10, "31001", "3101"), date=NEW, edit=still_active),
    )
    assert validity(frames)["BR-CIR:31002"] == ("", "2024-11-27")
    assert validity(frames)["BR-CIR:31001"] == ("", "")


def test_small_regions_and_the_threshold(make: World) -> None:
    """31030 swaps 1 of 8 municipalities (Jaccard 0.778); 31087 keeps 4 of 5 (0.800)."""
    before = members(8, "31030", "3103") | members(5, "31087", "3103", start=9)
    before |= members(20, "31028", "3103", start=14)
    after = before | {
        mun(1): ("31028", "3103"),
        mun(13): ("31030", "3103"),
    }
    frames = make.run(make.release(before), make.release(after, date=NEW))
    assert set(validity(frames).values()) == {("", "")}
    assert len(frames["edge_changes"]) == 2


def test_a_new_name_is_an_alias_only_when_the_words_change(make: World) -> None:
    links = members(3, "31001", "3101")
    frames = make.run(
        make.release(links, names={"31001": "Guaxupe", "3101": "SUL"}),
        make.release(links, date=NEW, names={"31001": "Guaxupé - MG", "3101": "EXTREMO SUL"}),
    )
    assert rows_of(frames["aliases"], "alias", "kind", "id") == [
        ("SUL", "former_name", "BR-MACSUS:3101")
    ]


def test_a_dated_change_uses_the_day_of_the_legal_act(make: World) -> None:
    make.curate(changes="BR-MUN:3100010,reparented,2024-08-01,Deliberação CIB,\\N,2\n")
    before = members(8, "31002", "3116") | members(9, "31092", "3116", start=9)
    after = before | {mun(1): ("31092", "3116")}
    frames = make.run(make.release(before), make.release(after, date=NEW))
    (row,) = rows_of(frames["edge_changes"], "effective", "date_precision")
    assert (str(row[0])[:10], row[1]) == ("2024-08-01", "day")


#
# READING THE ZIP
#


def test_read_archive_handles_the_formats_of_the_releases(
    susterr_prepare: ModuleType, tmp_path: Path
) -> None:
    """A subfolder, both separators, quotes, a line break in a cell and the 2024-04 file name."""
    files = {
        "rl_municip_regsaud.csv": '"CO_MUNICIP","CO_REGSAUD"\r\n"310001","31001"\r\n',
        "rl_municip_macsaud.csv": "﻿CO_MUNINIP;CO_MACSAUDE\n310001;3101\n",
        "rl_regsaud_macsaud.csv": "CO_REGSAUD;CO_MACRORREGIONAL\n31001;3101\n",
        "tb_regsaud.csv": '"REGSAUD","CO_STATUS","DS_NOME","X"\n"31001","S","Alfenas","A\nB"\n',
        "tb_macsaude.csv": "CO_MACSAUD;CO_STATUS;DS_NOME\n3101;S;SUL \n",
        "tb_municip.csv": "ignored",
    }
    path = tmp_path / "base.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for day, (name, text) in enumerate(files.items(), start=1):
            info = zipfile.ZipInfo(f"base/{name}", (2025, 9, day, 0, 0, 0))
            archive.writestr(info, text.encode())
    found = susterr_prepare.read_archive(path)
    assert found.date == dt.date(2025, 9, 5)
    release = susterr_prepare.parse_release(found, "2025-09", ["310001"], current=True)
    assert release.names == {("BR-CIR", "31001"): "Alfenas", ("BR-MACSUS", "3101"): "SUL"}


def test_a_zip_without_one_of_the_tables_fails(susterr_prepare: ModuleType, tmp_path: Path) -> None:
    """As the release of 2025-02, which has no ``tb_regsaud.csv``."""
    with zipfile.ZipFile(tmp_path / "base.zip", "w") as archive:
        archive.writestr("tb_macsaud.csv", "CO_MACSAUD;CO_STATUS;DS_NOME\n")
    with pytest.raises(susterr_prepare.PrepareError, match="tb_regsaud"):
        susterr_prepare.read_archive(tmp_path / "base.zip")


def test_names_of_old_encodings_are_repaired(make: World) -> None:
    def garbled(rows: dict[str, list[list[str]]]) -> None:
        rows["tb_regsaud"][1][2] = b"Itapoc\xfa".decode("utf-8", "surrogateescape")
        rows["tb_macsaud"][1][2] = "5¬ MACRO"

    release = make.release(members(1, "42017", "4210"), label="2023-08", edit=garbled)
    assert release.names == {("BR-CIR", "42017"): "Itapocú", ("BR-MACSUS", "4210"): "5ª MACRO"}
