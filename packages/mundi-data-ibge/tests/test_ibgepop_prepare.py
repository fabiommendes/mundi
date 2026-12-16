"""``ibgepop/prepare.py`` on small hand-written responses; no network."""

import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
# Two macro-regions with one state each. 1100002 is created between the two years.
FIRST = {
    ("N1", "1"): "60",
    ("N2", "1"): "40",
    ("N2", "5"): "20",
    ("N3", "11"): "40",
    ("N3", "53"): "20",
    ("N6", "1100001"): "40",
    ("N6", "1100002"): "...",
    ("N6", "5300001"): "20",
}
SECOND = {**FIRST, ("N6", "1100001"): "35", ("N6", "1100002"): "7"}
"""The published state, 40, misses 2 people of the new municipality."""
Cells = dict[tuple[str, str], str]


def response(cells: Cells, year: int, **variable: Any) -> bytes:
    """A response of the aggregates API with one figure per place."""
    series = [
        {
            "localidade": {"id": code, "nivel": {"id": level, "nome": level}, "nome": code},
            "serie": {str(year): text},
        }
        for (level, code), text in cells.items()
    ]
    result = {"classificacoes": [], "series": series}
    return json.dumps(
        [{"id": "9324", "unidade": "Pessoas", "resultados": [result], **variable}]
    ).encode()


def run(module: ModuleType, first: Cells = FIRST, second: Cells = SECOND, **changes: Any) -> Any:
    """``prepare`` over the two years, with the expectations that the cells above meet."""
    regions = module.Regions(
        ids={
            ("N1", "1"): "BR",
            ("N2", "1"): "BR-RGN:1",
            ("N2", "5"): "BR-RGN:5",
            ("N3", "11"): "BR-RO",
            ("N3", "53"): "BR-DF",
            **{("N6", c): f"BR-MUN:{c}" for c in ("1100001", "1100002", "5300001")},
        },
        macro_of_state={"11": "1", "53": "5"},
    )
    expected = {"municipalities": {2001: 2, 2004: 3}, "state_gaps": {(2004, "11"): 2}, **changes}
    estimates = {
        2001: module.parse_year(response(first, 2001), 2001),
        2004: module.parse_year(response(second, 2004), 2004),
    }
    return module.prepare(module.ROOT, estimates, regions, module.Expected(**expected))


def test_the_tables_hold_the_published_figures(ibgepop_prepare: ModuleType) -> None:
    tables = run(ibgepop_prepare)
    series = tables["series"]
    values = {
        (rid, year): value
        for rid, year, value in zip(series["id"], series["year"], series["population"], strict=True)
    }
    assert len(values) == 15
    assert values["BR-RO", 2004] == 40  # not the 42 of its municipalities
    assert values["BR", 2001] == 60 and values["BR-RGN:1", 2001] == 40
    assert ("BR-MUN:1100002", 2001) not in values  # unknown, so absent and never 0
    assert values["BR-MUN:1100002", 2004] == 7
    assert str(series["population"].dtype) == "Int64"


def test_current_is_the_latest_year_and_each_year_has_its_provenance(
    ibgepop_prepare: ModuleType,
) -> None:
    tables = run(ibgepop_prepare)
    current = tables["current"]
    assert dict(zip(current["id"], current["population"], strict=True))["BR-MUN:1100001"] == 35
    assert set(current["_prov"]) == {2}
    assert tables["_prov"].to_numpy().tolist() == [
        [1, "sidra-6579-2001", "2001-07-01", "estimated"],
        [2, "sidra-6579-2004", "2004-07-01", "estimated"],
    ]


@pytest.mark.parametrize("text", ["-", "..", "X", "0", "", "1.5", "-3", "1e3", "007", "٣"])
def test_text_that_is_not_a_figure_fails(ibgepop_prepare: ModuleType, text: str) -> None:
    """The other markers of SIDRA, and 0: no municipality has nobody."""
    with pytest.raises(ibgepop_prepare.PrepareError, match=r"N6 1100001: .* is not a figure"):
        run(ibgepop_prepare, first={**FIRST, ("N6", "1100001"): text})


@pytest.mark.parametrize("place", [("N1", "1"), ("N2", "5"), ("N3", "53")])
def test_an_unavailable_figure_above_the_municipalities_fails(
    ibgepop_prepare: ModuleType, place: tuple[str, str]
) -> None:
    with pytest.raises(ibgepop_prepare.PrepareError, match="is not a figure"):
        run(ibgepop_prepare, first={**FIRST, place: "..."})


def test_a_municipality_that_loses_its_figure_fails(ibgepop_prepare: ModuleType) -> None:
    with pytest.raises(ibgepop_prepare.PrepareError, match=r"have none: \['5300001'\]"):
        run(ibgepop_prepare, second={**SECOND, ("N6", "5300001"): "..."})


@pytest.mark.parametrize("text", ["9", "..."])
def test_a_municipality_without_a_region_id_fails(ibgepop_prepare: ModuleType, text: str) -> None:
    with pytest.raises(ibgepop_prepare.PrepareError, match=r"'1199999'\) has no region id"):
        run(ibgepop_prepare, first={**FIRST, ("N6", "1199999"): text})


def test_a_missing_state_fails(ibgepop_prepare: ModuleType) -> None:
    first = {place: text for place, text in FIRST.items() if place != ("N3", "53")}
    with pytest.raises(ibgepop_prepare.PrepareError, match=r"N3 has no figure for \['53'\]"):
        run(ibgepop_prepare, first=first)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"municipalities": {2001: 3, 2004: 3}}, "2001: 2 municipalities, expected 3"),
        ({"municipalities": {2001: 2, 2004: 3, 2005: 3}}, r"years differ .*\[2005\]"),
        ({"state_gaps": {}}, "2004: N3 11 has 40, its parts 42"),
        ({"state_gaps": {(2004, "11"): 2, (2001, "53"): 1}}, "2001: N3 53 has 20, its parts 20"),
    ],
)
def test_an_unexpected_count_year_or_sum_fails(
    ibgepop_prepare: ModuleType, changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(ibgepop_prepare.PrepareError, match=message):
        run(ibgepop_prepare, **changes)


@pytest.mark.parametrize(
    ("place", "message"),
    [(("N1", "1"), "N1 1 has 61"), (("N2", "5"), "N2 5 has 61")],
)
def test_upper_levels_that_do_not_add_up_fail(
    ibgepop_prepare: ModuleType, place: tuple[str, str], message: str
) -> None:
    with pytest.raises(ibgepop_prepare.PrepareError, match=message):
        run(ibgepop_prepare, first={**FIRST, place: "61"})


@pytest.mark.parametrize(
    "payload",
    [
        b"[]",  # what the API answers for a year without an estimate
        b'{"statusCode":500,"message":"Internal server error"}',
        b"<html>",
        response(FIRST, 2001, unidade="Mil pessoas"),
        response(FIRST, 2001, id="93"),
        response(FIRST, 2002),
        response({("N7", "1"): "1"}, 2001),
    ],
)
def test_a_response_that_is_not_the_one_asked_for_fails(
    ibgepop_prepare: ModuleType, payload: bytes
) -> None:
    with pytest.raises(ibgepop_prepare.PrepareError, match="2001"):
        ibgepop_prepare.parse_year(payload, 2001)


def test_a_repeated_place_fails(ibgepop_prepare: ModuleType) -> None:
    (variable,) = json.loads(response(FIRST, 2001))
    series = variable["resultados"][0]["series"]
    series.append(series[0])
    with pytest.raises(ibgepop_prepare.PrepareError, match="repeated"):
        ibgepop_prepare.parse_year(json.dumps([variable]).encode(), 2001)


def test_the_regions_come_from_the_committed_dtb(ibgepop_prepare: ModuleType) -> None:
    regions = ibgepop_prepare.load_regions(ROOT / "dtb")
    assert regions.ids["N3", "53"] == "BR-DF" and regions.ids["N2", "5"] == "BR-RGN:5"
    assert regions.ids["N6", "5101837"] == "BR-MUN:5101837"
    counts = {level: len(regions.codes(level)) for level in ibgepop_prepare.LEVELS}
    assert counts == {"N1": 1, "N2": 5, "N3": 27, "N6": 5571}
    assert len(regions.macro_of_state) == 27 and regions.macro_of_state["53"] == "5"


def test_the_sources_are_one_pinned_response_per_year(ibgepop_prepare: ModuleType) -> None:
    entries = ibgepop_prepare.load_sources(ROOT / "ibgepop" / "sources.toml")
    years = sorted(ibgepop_prepare.EXPECTED.municipalities)
    assert years == [y for y in range(2001, 2027) if y not in (2007, 2010, 2022, 2023)]
    assert [e.name for e in entries] == [f"sidra-6579-{y}" for y in years]
    for entry, year in zip(entries, years, strict=True):
        assert f"/periodos/{year}/variaveis/9324?" in entry.url
        assert entry.license_status == "restricted-risk" and str(year) in entry.attribution
