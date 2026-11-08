"""Tests for ``mundi._search.search`` (ADR 0010): order, ``provider`` column, filters.

Run against the real spine and the tiny ``dtb`` fixture provider. ``search`` is fuzzy and
depends on the installed providers; ``code`` never calls it.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from mundi import _providers
from mundi._search import search
from tests.fixtures.dtb import build_spine, make_dtb

COLUMNS = ["id", "name", "type", "admin_level", "country_id", "provider", "score"]


@pytest.fixture(scope="module")
def spine_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_spine(tmp_path_factory.mktemp("spine"))


@pytest.fixture(scope="module")
def dtb_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    aliases = (("Bom Jesus do Piauí", "former_name", "BR-MUN:2201903"),)
    return make_dtb(tmp_path_factory.mktemp("dtb"), extra_aliases=aliases)


@pytest.fixture(autouse=True)
def _no_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    yield
    _providers._set_registry(None)


@pytest.fixture
def spine(spine_file: Path) -> None:
    _providers._set_registry({"mundi": spine_file})


@pytest.fixture
def with_dtb(spine_file: Path, dtb_file: Path) -> None:
    _providers._set_registry({"mundi": spine_file, "dtb": dtb_file})


def test_columns_and_dtypes(spine: None) -> None:
    result = search("Niger")
    assert list(result.columns) == COLUMNS
    assert [str(t) for t in result.dtypes] == [
        "string",
        "string",
        "string",
        "Int64",
        "string",
        "string",
        "float64",
    ]


def test_order_is_score_then_admin_level_then_id(spine: None) -> None:
    result = search("Niger")
    assert result["id"].tolist() == ["NE", "NG-NI", "NG", "TR-51", "FR-58"]
    assert result["score"].tolist() == [1.0, 1.0, 0.8714, 0.48, 0.4364]
    assert result["admin_level"].tolist() == [0, 1, 0, 1, 2]
    assert result["provider"].tolist() == ["mundi"] * 5
    assert result["name"].tolist() == ["Niger", "Niger", "Nigeria", "Niğde", "Nièvre"]


def test_exact_beats_accent_blind_and_prefix(spine: None) -> None:
    result = search("Ira")
    assert result["id"].tolist()[:2] == ["IQ", "IR"]
    assert result["score"].tolist()[:2] == [0.875, 0.8575]
    assert result["name"].tolist()[1] == "Iran, Islamic Republic of"
    assert search("Paraná")["id"].tolist()[0] == "BR-PR"
    assert search("Paraná")["score"].tolist()[0] == 1.0


def test_aliases_are_searched(spine: None) -> None:
    result = search("Russia")
    assert result["id"].tolist()[0] == "RU"
    assert result["score"].tolist()[0] == 0.98
    assert result["name"].tolist()[0] == "Russian Federation"


def test_transliteration(spine: None) -> None:
    result = search("Lodz")
    assert result["id"].tolist() == ["PL-10", "IT-LO"]
    assert result["score"].tolist() == [0.8571, 0.45]


def test_no_match_and_empty_text(spine: None) -> None:
    for text in ("xyz", "", "  "):
        result = search(text)
        assert result.empty
        assert list(result.columns) == COLUMNS


def test_filters_on_the_spine(spine: None) -> None:
    assert search("Georgia", country="us", types=["subdivision"])["id"].tolist() == ["US-GA"]
    assert search("Georgia", country="US")["id"].tolist() == ["US-GA"]
    assert search("Georgia", types="country")["id"].tolist() == ["GE", "GS", "DZ", "NG"]
    assert search("Georgia", types=("country", "subdivision"))["id"].tolist() == [
        "GE",
        "US-GA",
        "GS",
        "DZ",
        "NG",
        "IT-GO",
        "IT-PG",
    ]
    assert search("Georgia", providers="mundi")["score"].tolist() == [
        1.0,
        1.0,
        0.7159,
        0.4286,
        0.4286,
        0.4286,
        0.4286,
    ]
    assert search("Georgia", providers="dtb").empty


def test_provider_column_and_filter_with_dtb(with_dtb: None) -> None:
    result = search("Bom Jesus")
    assert result["id"].tolist() == [
        "BR-MUN:2201903",
        "BR-MUN:2401701",
        "BR-MUN:2502201",
        "BR-MUN:4202537",
        "BR-MUN:4302303",
        "BR-DIST:220190305",
    ]
    assert result["provider"].tolist() == ["dtb"] * 6
    assert result["score"].tolist() == [1.0] * 6
    assert result["admin_level"].isna().tolist() == [False] * 5 + [True]
    assert search("Bom Jesus", providers="mundi").empty
    assert search("Bom Jesus", providers=["dtb", "mundi"])["id"].tolist() == result["id"].tolist()
    assert search("Bom Jesus", providers=("dtb",))["id"].tolist() == result["id"].tolist()


def test_mixed_providers_are_ordered_together(with_dtb: None) -> None:
    result = search("Brasília")
    assert result["id"].tolist()[:3] == ["BR-MUN:5300108", "BR-DIST:530010805", "RO-BR"]
    assert result["provider"].tolist()[:3] == ["dtb", "dtb", "mundi"]
    assert result["score"].tolist()[:3] == [1.0, 1.0, 0.5143]


def test_retired_regions_are_not_returned(with_dtb: None) -> None:
    ids = search("Brasília", providers="dtb")["id"].tolist()
    assert ids == ["BR-MUN:5300108", "BR-DIST:530010805"]
    assert "BR-MICRO:53001" not in search("Brasília")["id"].tolist()


def test_ties_break_by_id_and_accent_keys_score_lower(with_dtb: None) -> None:
    result = search("Parana", providers="dtb")
    assert result["id"].tolist() == ["BR-MUN:1716208", "BR-MUN:2408607"]
    assert result["score"].tolist() == [0.95, 0.95]
    assert search("Paraná", providers="dtb")["id"].tolist() == ["BR-MUN:2408607", "BR-MUN:1716208"]


def test_country_and_type_filters_with_dtb(with_dtb: None) -> None:
    result = search("Campo Grande", country="br", types="district")
    assert result["id"].tolist() == ["BR-DIST:350950235", "BR-DIST:355030816"]
    assert search("Campo Grande", country="PY", types="district").empty


def test_former_name_aliases_score_below_the_name(with_dtb: None) -> None:
    result = search("Bom Jesus do Piaui")
    assert result["id"].tolist() == ["BR-MUN:2201903"]
    assert result["score"].tolist() == [0.931]


def test_search_results_follow_the_installed_providers(spine_file: Path, dtb_file: Path) -> None:
    _providers._set_registry({"mundi": spine_file})
    assert search("Campo Grande", types="district").empty
    _providers._set_registry({"mundi": spine_file, "dtb": dtb_file})
    assert search("Campo Grande", types="district")["id"].tolist() == [
        "BR-DIST:350950235",
        "BR-DIST:355030816",
    ]
