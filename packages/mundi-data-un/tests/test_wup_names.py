"""Installing ``wup`` does not change the answer of ``mundi.code`` for any name that exists today.

``code()`` reads only the spine for a bare name or an untyped segment, so the cities, which are
not in the spine, cannot take a name from a country, a state or a municipality. The test makes
that a fact: it asks every name and alias of the spine and of ``dtb`` with and without ``wup``
and compares the answers (the id, or the error and its message).
"""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from mundi_build.hatch import build_package

import mundi
from mundi import _providers
from mundi.errors import RegionLookupError

EPOCH = 1_767_225_600

ROOT = Path(__file__).resolve().parent.parent
DTB_ROOT = ROOT.parent / "mundi-data-ibge"
ASKED = [
    "São Paulo", "Luxembourg", "Singapore", "Brasília", "Mexico City", "Tokyo", "Tōkyō",
    "Washington", "Kyiv", "Campo Grande", "Rio de Janeiro", "Santos", "Monaco", "Kuwait",
    "Hong Kong", "Macao", "Djibouti", "Vatican City", "Guatemala City", "Panama City",
    "Brazil/São Paulo", "Brazil/SP", "Brazil/MUN:São Paulo", "wup", "7303",
]  # fmt: skip


@pytest.fixture(scope="module")
def dtb_file(built: tuple[Path, Path, list[str]], tmp_path_factory: pytest.TempPathFactory) -> Path:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
        return build_package(
            DTB_ROOT, provider="dtb", output=tmp_path_factory.mktemp("dtb") / "dtb.sqlite"
        )


def names(files: list[Path]) -> list[str]:
    """Every name and alias of the files, sorted and without repeats."""
    found: set[str] = set()
    for file in files:
        with sqlite3.connect(file) as db:
            found.update(n for (n,) in db.execute("SELECT name FROM region"))
            found.update(a for (a,) in db.execute("SELECT alias FROM _mundi_aliases"))
    return sorted(found)


def answers(registry: dict[str, Path], queries: list[str]) -> dict[str, str]:
    _providers._set_registry(registry)  # pyright: ignore[reportPrivateUsage]
    try:
        result: dict[str, str] = {}
        for query in queries:
            try:
                result[query] = mundi.code(query)
            except RegionLookupError as exc:
                result[query] = f"{type(exc).__name__}: {exc}"
        return result
    finally:
        _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    yield


def test_the_names_of_the_spine_and_of_dtb_have_the_same_answer(
    built: tuple[Path, Path, list[str]], built_wup: tuple[Path, list[str]], dtb_file: Path
) -> None:
    spine, wup = built[0], built_wup[0]
    queries = sorted({*names([spine, dtb_file]), *ASKED})
    assert len(queries) > 20_000
    before = answers({"mundi": spine, "dtb": dtb_file}, queries)
    after = answers({"mundi": spine, "dtb": dtb_file, "wup": wup}, queries)
    changed = {q: (before[q], after[q]) for q in queries if before[q] != after[q]}
    assert not changed, list(changed.items())[:5]


def test_the_names_of_the_cities_themselves_do_not_resolve_to_a_city(
    built: tuple[Path, Path, list[str]], built_wup: tuple[Path, list[str]]
) -> None:
    spine, wup = built[0], built_wup[0]
    queries = names([wup])
    after = answers({"mundi": spine, "wup": wup}, queries)
    assert not [q for q, found in after.items() if found.startswith("XX-WUP:")]
    assert answers({"mundi": spine, "wup": wup}, ["Luxembourg", "Singapore"]) == {
        "Luxembourg": "LU",
        "Singapore": "SG",
    }


def test_a_system_id_of_a_city_resolves_with_wup_and_says_install_without_it(
    built: tuple[Path, Path, list[str]], built_wup: tuple[Path, list[str]]
) -> None:
    spine, wup = built[0], built_wup[0]
    assert answers({"mundi": spine, "wup": wup}, ["XX-WUP:7303"]) == {"XX-WUP:7303": "XX-WUP:7303"}
    alone = answers({"mundi": spine}, ["XX-WUP:7303"])["XX-WUP:7303"]
    assert alone.startswith("ProviderNotInstalled") and "mundi-data-un" in alone
