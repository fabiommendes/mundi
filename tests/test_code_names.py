"""Name normalization of ``code()``, ``search()`` and ``df.mundi.code`` (ADR 0010, spec REQ-40).

Both sides of a name comparison lose the white space around them (NBSP included) and the
quotes U+2018, U+2019 and U+02BC become ``'``. Run against the real spine.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from mundi import _providers, _resolve, _text
from mundi._resolve import code
from mundi._search import search
from mundi.errors import RegionLookupError, UnknownRegion
from tests.fixtures.dtb import build_spine

NBSP = " "


@pytest.fixture(scope="module")
def spine_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_spine(tmp_path_factory.mktemp("spine"))


@pytest.fixture(autouse=True)
def spine(spine_file: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry({"mundi": spine_file})
    yield
    _providers._set_registry(None)


def outcome(query: str) -> tuple[str, Any]:
    try:
        return ("ok", code(query))
    except RegionLookupError as exc:
        return ("error", type(exc).__name__)


@pytest.mark.parametrize("quote", ["’", "‘", "ʼ", "'"])
def test_typographic_apostrophes_match_the_ascii_one(quote: str) -> None:
    assert code(f"Côte d{quote}Ivoire") == "CI"
    assert code(f"Cote d{quote}Ivoire") == "CI"


@pytest.mark.parametrize("pad", [" ", "\t", "\n", NBSP, f" {NBSP}\t"])
def test_white_space_around_names_codes_and_ids_is_ignored(pad: str) -> None:
    assert code(f"{pad}Brazil{pad}") == "BR"
    assert code(f"{pad}br{pad}") == "BR"
    assert code(f"{pad}BRA{pad}") == "BR"
    assert code(f"{pad}076{pad}") == "BR"
    assert code(f"{pad}BR-PA{pad}") == "BR-PA"
    assert code(f"{pad}Côte d’Ivoire{pad}") == "CI"


@pytest.mark.parametrize(
    "path", ["Brazil / Pará", f"Brazil{NBSP}/{NBSP}Pará", " Brazil/Pará ", "BR/ PA"]
)
def test_white_space_around_path_segments_is_ignored(path: str) -> None:
    assert code(path) == "BR-PA"


def test_white_space_around_typed_heads_and_segments_is_ignored() -> None:
    assert code(" CONTINENT : Africa ") == "XAF"
    assert code("M49: Africa") == "XX-M49:002"


def test_white_space_inside_a_name_is_kept() -> None:
    with pytest.raises(UnknownRegion):
        code("United  States")


@pytest.mark.parametrize("text", ["", " ", "\t\n", NBSP, f" {NBSP} "])
def test_a_string_of_white_space_is_an_error(text: str) -> None:
    with pytest.raises(UnknownRegion):
        code(text)


@pytest.mark.parametrize("path", ["Brazil/ ", f" /{NBSP}", "/Pará", "Brazil/ /PA"])
def test_a_white_space_segment_is_an_error(path: str) -> None:
    with pytest.raises(UnknownRegion):
        code(path)


def test_holy_see_is_a_common_name_of_the_vatican() -> None:
    assert code("Holy See") == "VA"
    assert code("holy see") == "VA"


def test_macau_stays_out_without_a_citation() -> None:
    with pytest.raises(UnknownRegion):
        code("Macau")


def test_name_key_and_tidy() -> None:
    assert _text.tidy(f"{NBSP} d’Ivoireʼ ") == "d'Ivoire'"
    assert _text.name_key(f"{NBSP}Côte d’Ivoire ") == _text.name_key("Cote d'Ivoire")
    assert _text.name_key(" ") == ""


def test_search_finds_the_typographic_apostrophe_with_a_full_score() -> None:
    found = search("Côte d’Ivoire")
    assert found.iloc[0]["id"] == "CI"
    assert found.iloc[0]["score"] == 1.0
    padded = search(f"{NBSP}Brazil ")
    assert padded.iloc[0]["id"] == "BR"
    assert padded.iloc[0]["score"] == 1.0


def test_search_of_white_space_is_empty() -> None:
    assert search(f" {NBSP} ").empty


def test_accessor_resolves_padded_and_typographic_names() -> None:
    import mundi  # noqa: F401  (registers the accessor)

    frame = pd.DataFrame({"country": ["Côte d’Ivoire", " Brazil", f"Holy See{NBSP}"]})
    assert frame.mundi.code("country").tolist() == ["CI", "BR", "VA"]


#
# No name of the real spine changes its answer
#


def _spine_strings() -> list[str]:
    kinds = ",".join(f"'{k}'" for k in _resolve._NAME_ALIAS_KINDS)  # pyright: ignore[reportPrivateUsage]
    names = _providers.query("mundi", 'SELECT name FROM "region"')
    aliases = _providers.query("mundi", f"SELECT alias FROM _mundi_aliases WHERE kind IN ({kinds})")
    return sorted({row[0] for row in (*names, *aliases) if row[0]})


def test_no_spine_name_or_alias_changes_its_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    strings = _spine_strings()
    assert len(strings) > 5000
    # A bare name never gives a subdivision, so each one is also read below its country.
    strings += [
        f"{country}/{name}"
        for country, name in _providers.query(
            "mundi", "SELECT country_id, name FROM region WHERE type = 'subdivision'"
        )
        if "/" not in name
    ]
    assert all(s == s.strip() for s in strings)

    def outcomes() -> dict[str, tuple[str, Any]]:
        monkeypatch.setattr(_resolve, "_index_cache", None)
        return {s: outcome(s) for s in strings}

    after = outcomes()
    # The behaviour before: no tidying of the stored names or of the query.
    monkeypatch.setattr(_text, "tidy", lambda text: text)
    monkeypatch.setattr(_resolve, "tidy", lambda text: text)
    before = outcomes()
    monkeypatch.undo()
    changed = {s: (before[s], after[s]) for s in strings if before[s] != after[s]}
    assert changed == {}
