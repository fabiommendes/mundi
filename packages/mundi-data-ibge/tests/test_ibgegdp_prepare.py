"""``ibgegdp/prepare.py`` on small hand-written responses; no network."""

import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
VARIABLE_IDS = ["37", "543", "498", "513", "517", "6575", "525"]
NAMES = [
    "gdp",
    "taxes_on_products",
    "gva",
    "gva_agriculture",
    "gva_industry",
    "gva_services",
    "gva_public_administration",
]
Cells = dict[tuple[str, str], tuple[str, ...]]
"""Place to the seven figures in thousands of reais: gdp, taxes, gva and its four parts."""

NONE = ("...",) * 7

# Two macro-regions with one state each. 1100002 is created between the first two years; in the
# third year the source holds the GDP only.
FIRST: Cells = {
    ("N1", "1"): ("300", "30", "270", "30", "60", "90", "90"),
    ("N2", "1"): ("100", "10", "90", "10", "20", "30", "30"),
    ("N2", "5"): ("200", "20", "180", "20", "40", "60", "60"),
    ("N3", "11"): ("100", "10", "90", "10", "20", "30", "30"),
    ("N3", "53"): ("200", "20", "180", "20", "40", "60", "60"),
    ("N6", "1100001"): ("100", "10", "90", "10", "20", "30", "30"),
    ("N6", "1100002"): NONE,
    ("N6", "5300001"): ("200", "20", "180", "20", "40", "60", "60"),
}
SECOND: Cells = {
    **FIRST,
    ("N1", "1"): ("307", "31", "276", "31", "61", "92", "92"),
    ("N2", "1"): ("107", "11", "96", "11", "21", "32", "32"),
    ("N3", "11"): ("107", "11", "96", "11", "21", "32", "32"),
    ("N6", "1100002"): ("7", "1", "6", "1", "1", "2", "2"),
}
THIRD: Cells = {
    place: (gdp, *("...",) * 6)
    for place, gdp in {
        ("N1", "1"): "328",
        ("N2", "1"): "118",
        ("N2", "5"): "210",
        ("N3", "11"): "118",
        ("N3", "53"): "210",
        ("N6", "1100001"): "110",
        ("N6", "1100002"): "8",
        ("N6", "5300001"): "210",
    }.items()
}


def response(cells: Cells, year: int, *, units: dict[str, str] | None = None) -> bytes:
    """A response of the aggregates API with the seven variables."""
    variables = []
    for index, variable_id in enumerate(VARIABLE_IDS):
        series = [
            {
                "localidade": {"id": code, "nivel": {"id": level, "nome": level}, "nome": code},
                "serie": {str(year): figures[index]},
            }
            for (level, code), figures in cells.items()
        ]
        blank = all(figures[index] == "..." for figures in cells.values())
        unit = (units or {}).get(variable_id, "" if blank else "Mil Reais")
        result = {"classificacoes": [], "series": series}
        variables.append(
            {"id": variable_id, "variavel": variable_id, "unidade": unit, "resultados": [result]}
        )
    return json.dumps(variables).encode()


def run(module: ModuleType, years: dict[int, Cells] | None = None, **changes: Any) -> Any:
    """``prepare`` over three years, with the expectations that the cells above meet."""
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
    expected = {
        "municipalities": {2002: 2, 2003: 3, 2004: 3},
        "blank": {2004: frozenset(module.COMPONENTS)},
        "tolerance": dict.fromkeys(
            ("state", "macro_region", "country", "gdp_identity", "gva_parts"), 0
        ),
        **changes,
    }
    years = years or {2002: FIRST, 2003: SECOND, 2004: THIRD}
    figures = {
        year: module.parse_year(response(cells, year), year) for year, cells in years.items()
    }
    return module.prepare(module.ROOT, figures, regions, module.Expected(**expected))


def replace(cells: Cells, place: tuple[str, str], **by_name: str) -> Cells:
    """The cells with some figures of one place changed, by column name."""
    figures = list(cells[place])
    for name, text in by_name.items():
        figures[NAMES.index(name)] = text
    return {**cells, place: tuple(figures)}


def test_the_tables_hold_the_published_figures_in_reais(ibgegdp_prepare: ModuleType) -> None:
    series = run(ibgegdp_prepare)["series"]
    rows = {(row.id, row.year): row for row in series.itertuples(index=False)}
    assert len(rows) == 7 + 8 + 8
    assert rows["BR", 2002].gdp == 300_000 and rows["BR", 2002].gva_public_administration == 90_000
    assert (
        rows["BR-RO", 2003].gdp == 107_000
        and rows["BR-MUN:1100002", 2003].taxes_on_products == 1_000
    )
    assert ("BR-MUN:1100002", 2002) not in rows  # unknown, so absent and never 0
    last = rows["BR", 2004]
    assert last.gdp == 328_000 and pd.isna(last.gva)
    assert str(series["gdp"].dtype) == "Int64" and str(series["gva"].dtype) == "Int64"
    assert series["gdp"].notna().all() and series["gva"].isna().sum() == 8


def test_current_tables_take_each_latest_year_that_has_the_columns(
    ibgegdp_prepare: ModuleType,
) -> None:
    tables = run(ibgegdp_prepare)
    current, components = tables["current"], tables["current_components"]
    assert dict(zip(current["id"], current["gdp"], strict=True))["BR"] == 328_000
    assert set(current["_prov"]) == {3}
    assert dict(zip(components["id"], components["gva"], strict=True))["BR-RO"] == 96_000
    assert set(components["_prov"]) == {2}
    assert list(components.columns) == ["id", *NAMES[1:], "_prov"]
    assert tables["_prov"].to_numpy().tolist() == [
        [1, "sidra-5938-2002", "2002-12-31", "estimated"],
        [2, "sidra-5938-2003", "2003-12-31", "estimated"],
        [3, "sidra-5938-2004", "2004-12-31", "estimated"],
    ]


def test_marks_are_read_by_their_meaning(ibgegdp_prepare: ModuleType) -> None:
    cells = replace(FIRST, ("N6", "1100001"), gva_agriculture="-", gva_industry="0")
    cells = replace(cells, ("N6", "5300001"), taxes_on_products="-5")
    found = ibgegdp_prepare.parse_year(response(cells, 2002), 2002)
    assert found.figures["N6", "1100001"]["gva_agriculture"] == 0
    assert found.figures["N6", "1100001"]["gva_industry"] == 0
    assert found.figures["N6", "5300001"]["taxes_on_products"] == -5_000
    assert found.unavailable == {"1100002"} and found.blank == frozenset()


@pytest.mark.parametrize(
    ("mark", "meaning"),
    [("..", "not applicable"), ("X", "withheld")],
)
def test_the_marks_that_leave_a_hole_fail_with_their_meaning(
    ibgegdp_prepare: ModuleType, mark: str, meaning: str
) -> None:
    cells = replace(FIRST, ("N6", "1100001"), gva_services=mark)
    with pytest.raises(
        ibgegdp_prepare.PrepareError, match=rf"N6 1100001 gva_services: .*{meaning}"
    ):
        ibgegdp_prepare.parse_year(response(cells, 2002), 2002)


@pytest.mark.parametrize("text", ["", "1.5", "-0", "007", "1e3", "٣", "1,5", " 1", "--1", "n"])
def test_text_that_is_not_a_figure_fails(ibgegdp_prepare: ModuleType, text: str) -> None:
    cells = replace(FIRST, ("N6", "1100001"), gdp=text)
    with pytest.raises(ibgegdp_prepare.PrepareError, match=r"N6 1100001 gdp: .* is not a figure"):
        ibgegdp_prepare.parse_year(response(cells, 2002), 2002)


@pytest.mark.parametrize("place", [("N1", "1"), ("N2", "5"), ("N3", "53")])
def test_unavailable_figures_above_the_municipalities_fail(
    ibgegdp_prepare: ModuleType, place: tuple[str, str]
) -> None:
    with pytest.raises(ibgegdp_prepare.PrepareError, match=r"are not available"):
        ibgegdp_prepare.parse_year(response({**FIRST, place: NONE}, 2002), 2002)


def test_a_municipality_with_some_figures_unavailable_fails(ibgegdp_prepare: ModuleType) -> None:
    cells = replace(FIRST, ("N6", "1100001"), gva_industry="...")
    with pytest.raises(ibgegdp_prepare.PrepareError, match=r"N6 1100001: \['gva_industry'\]"):
        ibgegdp_prepare.parse_year(response(cells, 2002), 2002)


def test_a_municipality_that_loses_its_figures_fails(ibgegdp_prepare: ModuleType) -> None:
    second = {**SECOND, ("N6", "5300001"): NONE}
    with pytest.raises(ibgegdp_prepare.PrepareError, match=r"have none: \['5300001'\]"):
        run(ibgegdp_prepare, {2002: FIRST, 2003: second, 2004: THIRD})


def test_the_unit_must_be_thousands_of_reais(ibgegdp_prepare: ModuleType) -> None:
    with pytest.raises(ibgegdp_prepare.PrepareError, match=r"498: the unit is 'Reais'"):
        ibgegdp_prepare.parse_year(response(FIRST, 2002, units={"498": "Reais"}), 2002)
    with pytest.raises(ibgegdp_prepare.PrepareError, match=r"37: the unit is ''"):
        ibgegdp_prepare.parse_year(response(FIRST, 2002, units={"37": ""}), 2002)
    blank = ibgegdp_prepare.parse_year(response(THIRD, 2004), 2004)  # empty unit, all "..."
    assert blank.blank == frozenset(ibgegdp_prepare.COMPONENTS)


@pytest.mark.parametrize("text", ["9", "..."])
def test_a_municipality_without_a_region_id_fails(ibgegdp_prepare: ModuleType, text: str) -> None:
    extra = (text,) * 7
    with pytest.raises(ibgegdp_prepare.PrepareError, match=r"'1199999'\) has no region id"):
        run(ibgegdp_prepare, {2002: {**FIRST, ("N6", "1199999"): extra}, 2003: SECOND, 2004: THIRD})


def test_a_missing_state_fails(ibgegdp_prepare: ModuleType) -> None:
    first = {place: text for place, text in FIRST.items() if place != ("N3", "53")}
    with pytest.raises(ibgegdp_prepare.PrepareError, match=r"N3 has no figure for \['53'\]"):
        run(ibgegdp_prepare, {2002: first, 2003: SECOND, 2004: THIRD})


def test_a_municipality_of_dtb_must_be_in_the_table_or_listed(ibgegdp_prepare: ModuleType) -> None:
    years = {2002: FIRST, 2003: SECOND, 2004: THIRD}
    gone = {
        y: {p: c for p, c in cells.items() if p != ("N6", "5300001")} for y, cells in years.items()
    }
    with pytest.raises(
        ibgegdp_prepare.PrepareError, match="municipality 5300001: not in the table"
    ):
        run(ibgegdp_prepare, gone)
    with pytest.raises(ibgegdp_prepare.PrepareError, match="5300001: listed as absent but in"):
        run(ibgegdp_prepare, absent={"5300001": "a reason"})


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"municipalities": {2002: 3, 2003: 3, 2004: 3}}, "2002: 2 municipalities, expected 3"),
        ({"municipalities": {2002: 2, 2003: 3, 2004: 3, 2005: 3}}, r"years differ .*\[2005\]"),
        ({"blank": {}}, "2004: blank columns"),
        ({"blank": {2004: frozenset(), 2003: frozenset({"gva"})}}, "2003: blank columns"),
        ({"tolerance": {"state": 0}}, "macro_region: differs by .* the limit is None"),
    ],
)
def test_an_unexpected_count_year_blank_column_or_tolerance_fails(
    ibgegdp_prepare: ModuleType, changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(ibgegdp_prepare.PrepareError, match=message):
        run(ibgegdp_prepare, **changes)


def test_the_differences_are_measured_and_must_stay_within_the_tolerance(
    ibgegdp_prepare: ModuleType,
) -> None:
    """A state that is 1 thousand off passes with that tolerance, and fails without it."""
    off = {**SECOND, ("N3", "11"): ("108", "11", "96", "11", "21", "32", "32")}
    off = {
        **off,
        ("N2", "1"): off[("N3", "11")],
        ("N1", "1"): ("308", "31", "276", "31", "61", "92", "92"),
    }
    years = {2002: FIRST, 2003: off, 2004: THIRD}
    with pytest.raises(ibgegdp_prepare.PrepareError, match=r"gdp_identity: differs by 1000 at"):
        run(ibgegdp_prepare, years)
    tolerance = dict.fromkeys(
        ("state", "macro_region", "country", "gdp_identity", "gva_parts"), 1_000
    )
    tables = run(ibgegdp_prepare, years, tolerance=tolerance)
    assert len(tables["series"]) == 23


@pytest.mark.parametrize(
    ("place", "name", "text", "message"),
    [
        (("N1", "1"), "gdp", "301", "country: differs by 1000"),
        (("N2", "5"), "gva_industry", "41", "macro_region: differs by 1000"),
        (("N3", "53"), "taxes_on_products", "21", "state: differs by 1000"),
        (("N6", "5300001"), "gva_services", "61", "gva_parts: differs by 1000"),
        (("N6", "5300001"), "gdp", "201", "gdp_identity: differs by 1000"),
    ],
)
def test_a_sum_or_identity_that_does_not_hold_fails(
    ibgegdp_prepare: ModuleType, place: tuple[str, str], name: str, text: str, message: str
) -> None:
    years = {2002: replace(FIRST, place, **{name: text}), 2003: SECOND, 2004: THIRD}
    with pytest.raises(ibgegdp_prepare.PrepareError, match=message):
        run(ibgegdp_prepare, years)


@pytest.mark.parametrize(
    "payload",
    [
        b"[]",
        b'{"statusCode":500,"message":"Internal server error"}',
        b"<html>",
        response(FIRST, 2003),  # another year
        response({("N7", "1"): NONE}, 2002),
    ],
)
def test_a_response_that_is_not_the_one_asked_for_fails(
    ibgegdp_prepare: ModuleType, payload: bytes
) -> None:
    with pytest.raises(ibgegdp_prepare.PrepareError, match="2002"):
        ibgegdp_prepare.parse_year(payload, 2002)


def test_a_missing_variable_or_repeated_place_fails(ibgegdp_prepare: ModuleType) -> None:
    variables = json.loads(response(FIRST, 2002))
    with pytest.raises(ibgegdp_prepare.PrepareError, match="the variables are"):
        ibgegdp_prepare.parse_year(json.dumps(variables[:-1]).encode(), 2002)
    series = variables[0]["resultados"][0]["series"]
    series.append(series[0])
    with pytest.raises(ibgegdp_prepare.PrepareError, match="repeated"):
        ibgegdp_prepare.parse_year(json.dumps(variables).encode(), 2002)


def test_the_regions_come_from_the_committed_dtb(ibgegdp_prepare: ModuleType) -> None:
    regions = ibgegdp_prepare.load_regions(ROOT / "dtb")
    assert regions.ids["N3", "53"] == "BR-DF" and regions.ids["N2", "5"] == "BR-RGN:5"
    assert regions.ids["N6", "5101837"] == "BR-MUN:5101837"
    counts = {level: len(regions.codes(level)) for level in ibgegdp_prepare.LEVELS}
    assert counts == {"N1": 1, "N2": 5, "N3": 27, "N6": 5571}
    assert len(regions.macro_of_state) == 27 and regions.macro_of_state["53"] == "5"


def test_the_sources_are_one_pinned_response_per_year(ibgegdp_prepare: ModuleType) -> None:
    entries = ibgegdp_prepare.load_sources(ROOT / "ibgegdp" / "sources.toml")
    years = sorted(ibgegdp_prepare.EXPECTED.municipalities)
    assert years == list(range(2002, 2024))
    assert [e.name for e in entries] == [f"sidra-5938-{y}" for y in years]
    variables = "%7C".join(ibgegdp_prepare.VARIABLES)
    for entry, year in zip(entries, years, strict=True):
        assert f"/5938/periodos/{year}/variaveis/{variables}?" in entry.url
        assert entry.license_status == "restricted-risk" and str(year) in entry.attribution
        assert entry.sha256 and len(entry.sha256) == 64
        assert entry.revision >= "2016-12-14"
