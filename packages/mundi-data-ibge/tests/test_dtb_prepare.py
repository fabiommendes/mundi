"""``dtb/prepare.py`` on small hand-written releases; no network."""

import json
from types import ModuleType
from typing import Any

import pytest

TITLE = [["TÍTULO"], ["RELATÓRIO"], ["UF: 99 - BRASIL"], ["DATA BASE: {date}"], [""], [""]]
HEAD = [
    "UF",
    "Nome_UF",
    "Região Geográfica Intermediária",
    "Nome Região Geográfica Intermediária",
    "Região Geográfica Imediata",
    "Nome Região Geográfica Imediata",
]
LEGACY = [
    "Mesorregião Geográfica",
    "Nome_Mesorregião",
    "Microrregião Geográfica",
    "Nome_Microrregião",
]
MUN = ["Código Município Completo", "Nome_Município"]
DIST = ["Código de Distrito Completo", "Nome_Distrito"]
SUB = ["Código de Subdistrito Completo", "Nome_Subdistrito"]
UF = ["24", "Rio Grande do Norte", "2401", "Natal", "240001", "Natal"]
MICRO = ["01", "Oeste", "007", "Vale"]


def sheets(name: str, *, legacy: bool, date: str, mun: str = "2400208", extra: bool = False) -> Any:
    """One municipality with one district and one subdistrict, as the three spreadsheets."""
    title = [[cell.format(date=date) for cell in row] for row in TITLE]
    head = HEAD + (LEGACY if legacy else []) + MUN
    row = UF + (MICRO if legacy else []) + [mun, name]
    dist = [*row, "240020805", name]
    copies = [DIST[0]] if extra else []  # the leftover columns of the 2024 sheet
    return {
        "MUNICIPIO": [*title, head, row],
        "DISTRITO": [*title, [*head, *DIST, *copies], [*dist, *(["999999999"] if extra else [])]],
        "SUBDISTRITO": [*title, [*head, *DIST, *SUB], [*dist, "24002080505", "Centro"]],
    }


def test_micro_region_code_is_state_plus_three_digits(dtb_prepare: ModuleType) -> None:
    """F1: the 0.x script glued state, meso and micro into a code that does not exist."""
    release = dtb_prepare.parse_release(sheets("Açu", legacy=True, date="21/12/2022"), "x")
    assert release.regions["MICRO", "24007"] == "Vale"
    assert release.edges["MICRO", "24007"] == {"ibge_legacy": ("MESO", "2401")}
    assert release.edges["MUN", "2400208"]["ibge_micro"] == ("MICRO", "24007")
    assert release.date.isoformat() == "2022-12-21"


def test_leftover_columns_are_ignored(dtb_prepare: ModuleType) -> None:
    data = sheets("Açu", legacy=False, date="31/12/2024", extra=True)
    release = dtb_prepare.parse_release(data, "x")
    assert ("DIST", "240020805") in release.regions and ("DIST", "999999999") not in release.regions


@pytest.mark.parametrize(
    ("change", "message"),
    [({"mun": "240020"}, "bad code"), ({"mun": "3500208"}, "does not start with 24")],
)
def test_a_wrong_code_fails(dtb_prepare: ModuleType, change: dict[str, str], message: str) -> None:
    data = sheets("Açu", legacy=False, date="31/12/2024", **change)  # pyright: ignore[reportArgumentType]
    with pytest.raises(dtb_prepare.PrepareError, match=message):
        dtb_prepare.parse_release(data, "x")


def test_the_replay_keeps_legacy_regions_and_former_names(dtb_prepare: ModuleType) -> None:
    """A rename becomes a former name; a typo of one release that was undone does not."""
    parse = dtb_prepare.parse_release
    releases = [
        parse(sheets("Açu", legacy=True, date="21/12/2022"), "a"),
        parse(sheets("Açuu", legacy=False, date="22/11/2024"), "b"),
        parse(sheets("Açu", legacy=False, date="31/12/2024"), "c"),
        parse(sheets("Assú", legacy=False, date="31/12/2025"), "d"),
    ]
    region = {"id": 2, "sigla": "NE", "nome": "Nordeste"}
    state = {"id": 24, "sigla": "RN", "nome": "Rio Grande do Norte", "regiao": region}
    states = dtb_prepare.parse_states(json.dumps([state]).encode())

    class Spine:
        def state_name(self, region_id: str) -> str | None:
            return {"BR-RN": "Rio Grande do Norte"}.get(region_id)

    frames = dtb_prepare.prepare(dtb_prepare.ROOT, states, releases, Spine())
    names = dict(zip(frames["region"]["id"], frames["region"]["name"], strict=True))
    assert names["BR-MUN:2400208"] == "Assú" and "BR-MICRO:24007" in names
    aliases = frames["aliases"]
    former = aliases[(aliases["kind"] == "former_name") & (aliases["id"] == "BR-MUN:2400208")]
    assert sorted(former["alias"]) == ["Açu", "Açuu"]
    assert frames["edge_changes"].empty
    dates = {a: str(d)[:10] for a, d in zip(former["alias"], former["valid_to"], strict=True)}
    assert dates["Açuu"] == "2024-12-31"


def test_a_state_unknown_to_the_spine_fails(dtb_prepare: ModuleType) -> None:
    class Empty:
        def state_name(self, region_id: str) -> str | None:
            return None

    state = dtb_prepare.State("24", "BR-RN", "Rio Grande do Norte", "2", "Nordeste")
    with pytest.raises(dtb_prepare.PrepareError, match="BR-RN"):
        dtb_prepare.check_states([state], [], Empty())
