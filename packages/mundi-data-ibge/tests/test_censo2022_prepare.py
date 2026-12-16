"""``censo2022/prepare.py`` on one hand-written state with two municipalities; no network."""

import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent / "censo2022"
SEXES = {"4": "Homens", "5": "Mulheres", "6794": "Total"}
PLACES = {
    ("N1", "1"): ("Brasil", "BR"),
    ("N2", "5"): ("Centro-Oeste", "BR-RGN:5"),
    ("N3", "51"): ("Mato Grosso", "BR-MT"),
    ("N6", "5100102"): ("Acorizal - MT", "BR-MUN:5100102"),
    ("N6", "5107925"): ("Sorriso - MT", "BR-MUN:5107925"),
}
ACORIZAL, SORRISO = ("N6", "5100102"), ("N6", "5107925")
FIRST_BIN, LAST_BIN, ALL_AGES = "93070", "6653", "100362"
VALUES = {ACORIZAL: {"4": (1, 2), "5": (3, 5)}, SORRISO: {"4": (10, 20), "5": (30, None)}}
"""Persons of the first and of the last bin by sex; the other bins are zero, as is ``None``."""


@pytest.fixture(scope="module")
def step() -> ModuleType:
    """``censo2022/prepare.py`` loaded by path (``censo2022/`` is not a package)."""
    spec = importlib.util.spec_from_file_location("censo2022_prepare", ROOT / "prepare.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["censo2022_prepare"] = module
    spec.loader.exec_module(module)
    return module


def _region(rid: str, name: str, kind: str, code: str, valid_from: str | None = None) -> Any:
    return {
        "id": rid,
        "name": name,
        "type": kind,
        "short_code": code,
        "valid_from": pd.Timestamp(valid_from) if valid_from else pd.NaT,
        "valid_to": pd.NaT,
    }


@pytest.fixture(scope="module")
def territory(step: ModuleType) -> Any:
    region = pd.DataFrame(
        [
            _region("BR-RGN:5", "Centro-Oeste", "macro_region", "5"),
            _region("BR-MUN:5100102", "Acorizal", "municipality", "5100102"),
            _region("BR-MUN:5107925", "Sorriso", "municipality", "5107925"),
            _region("BR-MUN:5101837", "Boa Esperança", "municipality", "5101837", "2024-12-31"),
        ]
    )
    relation = pd.DataFrame(
        [
            ("BR-RGN:5", "BR", "ibge_region"),
            ("BR-MT", "BR-RGN:5", "ibge_region"),
            ("BR-MUN:5100102", "BR-MT", "default"),
            ("BR-MUN:5107925", "BR-MT", "default"),
            ("BR-MUN:5101837", "BR-MT", "default"),
        ],
        columns=["child", "parent", "relation"],
    )
    return step.territory_of(region, relation, {"BR-MT": "Mato Grosso"})


def _label(step: ModuleType, age: str) -> str:
    start = step.AGE_CODES[age]
    if age == ALL_AGES:
        return "Total"
    return "100 anos ou mais" if age == LAST_BIN else f"{start} a {start + 4} anos"


def _text(place: tuple[str, str], sex: str, age: str) -> str:
    """The published text of one value; the levels above add up the two municipalities."""
    sexes = ("4", "5") if sex == "6794" else (sex,)
    places = (place,) if place in VALUES else (ACORIZAL, SORRISO)
    pairs = [VALUES[p][s] for p in places for s in sexes]
    first, last = sum(p[0] for p in pairs), sum(p[1] or 0 for p in pairs)
    count = {FIRST_BIN: first, LAST_BIN: last, ALL_AGES: first + last}.get(age, 0)
    return str(count) if count else "-"


Document = list[dict[str, Any]]


@pytest.fixture
def document(step: ModuleType) -> Document:
    """A consistent response with every place, for a test to damage."""
    blocks = [
        {
            "classificacoes": [
                {"id": "2", "nome": "Sexo", "categoria": {sex: SEXES[sex]}},
                {"id": "287", "nome": "Idade", "categoria": {age: _label(step, age)}},
                {"id": "286", "nome": "Forma", "categoria": {"113635": "Total"}},
            ],
            "series": [
                {
                    "localidade": {"id": code, "nivel": {"id": level}, "nome": name},
                    "serie": {"2022": _text((level, code), sex, age)},
                }
                for (level, code), (name, _) in PLACES.items()
            ],
        }
        for sex in SEXES
        for age in step.AGE_CODES
    ]
    return [
        {
            "id": "93",
            "variavel": "População residente",
            "unidade": "Pessoas",
            "resultados": blocks,
        }
    ]


def _series(document: Document, place: tuple[str, str], sex: str, age: str) -> dict[str, Any]:
    (found,) = [
        series
        for block in document[0]["resultados"]
        for series in block["series"]
        if sex in block["classificacoes"][0]["categoria"]
        and age in block["classificacoes"][1]["categoria"]
        and (series["localidade"]["nivel"]["id"], series["localidade"]["id"]) == place
    ]
    return found


def _put(place: tuple[str, str], sex: str, age: str, text: str) -> Callable[[Document], None]:
    def change(document: Document) -> None:
        _series(document, place, sex, age)["serie"]["2022"] = text

    return change


def _recode(old: str, new: str) -> Callable[[Document], None]:
    def change(document: Document) -> None:
        for block in document[0]["resultados"]:
            for series in block["series"]:
                if series["localidade"]["id"] == old:
                    series["localidade"]["id"] = new

    return change


def _rename(old: str, new: str) -> Callable[[Document], None]:
    def change(document: Document) -> None:
        for block in document[0]["resultados"]:
            for series in block["series"]:
                if series["localidade"]["nome"] == old:
                    series["localidade"]["nome"] = new

    return change


def _drop_place(code: str) -> Callable[[Document], None]:
    def change(document: Document) -> None:
        for block in document[0]["resultados"]:
            block["series"] = [s for s in block["series"] if s["localidade"]["id"] != code]

    return change


def _shift_both_levels(document: Document) -> None:
    """One more boy in Acorizal, consistent inside the municipality only."""
    for sex in ("4", "6794"):
        for age in (FIRST_BIN, ALL_AGES):
            serie = _series(document, ACORIZAL, sex, age)["serie"]
            serie["2022"] = str(int(serie["2022"]) + 1)


def _prepare(step: ModuleType, territory: Any, document: Document) -> dict[str, pd.DataFrame]:
    return step.prepare(ROOT, {"one": json.dumps(document).encode()}, territory)


def test_one_row_per_region_with_the_published_figures(
    step: ModuleType, territory: Any, document: Document
) -> None:
    frames = _prepare(step, territory, document)
    census = frames["census"].set_index("id")
    assert list(census.index) == ["BR", "BR-MT", "BR-MUN:5100102", "BR-MUN:5107925", "BR-RGN:5"]
    assert census["population"].tolist() == [71, 71, 11, 60, 71]
    sorriso = census.loc["BR-MUN:5107925"]
    assert (sorriso["pop_m_0_4"], sorriso["pop_m_100"], sorriso["pop_f_0_4"]) == (10, 20, 30)
    assert sorriso["pop_f_100"] == 0  # published as "-"
    assert (census.drop(columns="_prov").dtypes == "Int64").all()
    assert frames["_prov"].to_numpy().tolist() == [[1, "one", "2022-08-01", "observed"]]


def test_each_row_has_the_source_of_its_response(
    step: ModuleType, territory: Any, document: Document
) -> None:
    """The committed data comes from several responses, split by place."""
    upper, municipalities = json.loads(json.dumps(document)), document
    _drop_place("5100102")(upper)
    _drop_place("5107925")(upper)
    for code in ("1", "5", "51"):
        _drop_place(code)(municipalities)
    responses = {
        "upper": json.dumps(upper).encode(),
        "municipalities": json.dumps(municipalities).encode(),
    }
    census = step.prepare(ROOT, responses, territory)["census"].set_index("id")
    assert census["_prov"].to_dict() == {
        "BR": 1,
        "BR-MT": 1,
        "BR-RGN:5": 1,
        "BR-MUN:5100102": 2,
        "BR-MUN:5107925": 2,
    }
    with pytest.raises(step.PrepareError, match="is in upper and again"):
        step.prepare(ROOT, {**responses, "again": responses["upper"]}, territory)


@pytest.mark.parametrize(
    ("marker", "meaning"),
    [
        ("..", "not applicable"),
        ("...", "not available"),
        ("X", "withheld"),
        ("0", "rounding"),
        ("", "unexpected text"),
        ("1.5", "unexpected text"),
        ("-3", "unexpected text"),
    ],
)
def test_a_value_that_is_not_a_count_fails(
    step: ModuleType, territory: Any, document: Document, marker: str, meaning: str
) -> None:
    _put(ACORIZAL, "4", "93084", marker)(document)
    with pytest.raises(step.PrepareError, match=rf"5100102 .*{meaning}"):
        _prepare(step, territory, document)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        pytest.param(
            _put(ACORIZAL, "4", "93084", "7"), "BR-MUN:5100102 Homens: the parts", id="bins"
        ),
        pytest.param(
            _put(ACORIZAL, "6794", "93084", "7"), "5100102 5 a 9 anos, sexes: ", id="sexes"
        ),
        pytest.param(_shift_both_levels, "BR-MT .*children: the parts", id="levels"),
        pytest.param(_recode("5107925", "5107926"), "5107926 .*is no region", id="unknown code"),
        pytest.param(_recode("5107925", "5101837"), "5101837 .*is no region", id="later region"),
        pytest.param(_drop_place("5107925"), "BR-MUN:5107925 has no figures", id="absent place"),
        pytest.param(_rename("Mato Grosso", "Goiás"), "BR-MT: 'Goiás' in SIDRA", id="state name"),
        pytest.param(
            lambda d: _series(d, ACORIZAL, "4", LAST_BIN).update(serie={"2010": "2"}),
            r"periods \['2010'\]",
            id="period",
        ),
        pytest.param(lambda d: d[0]["resultados"].pop(), "lacks 1 values", id="absent block"),
        pytest.param(
            lambda d: d[0]["resultados"].append(d[0]["resultados"][0]), "repeated", id="repeated"
        ),
        pytest.param(
            lambda d: d[0]["resultados"][0]["classificacoes"][1].update(categoria={"6557": "x"}),
            "unexpected categories",
            id="unknown age",
        ),
        pytest.param(
            lambda d: d[0].update(id="1000093", unidade="%"), "unexpected variable", id="variable"
        ),
    ],
)
def test_a_broken_rule_fails_the_step(
    step: ModuleType,
    territory: Any,
    document: Document,
    change: Callable[[Document], None],
    message: str,
) -> None:
    change(document)
    with pytest.raises(step.PrepareError, match=message):
        _prepare(step, territory, document)


def test_the_committed_territory_is_the_one_of_2022(step: ModuleType) -> None:
    territory = step.read_territory()
    levels = [level for level, _ in territory.ids]
    assert [levels.count(level) for level in ("N1", "N2", "N3", "N6")] == [1, 5, 27, 5570]
    assert territory.ids["N3", "53"] == "BR-DF"
    assert ("N6", "5101837") not in territory.ids
