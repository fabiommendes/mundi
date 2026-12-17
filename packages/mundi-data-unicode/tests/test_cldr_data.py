"""The committed cldr data, read through the core (ADR 0014, M7)."""

import csv
import re
import sqlite3
import tomllib
import unicodedata
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

import mundi

ROOT = Path(__file__).resolve().parent.parent
BUDGET = 10_000_000
INSTALLED = 25 * 1024 * 1024
RELEASE = "2026-10-21"
SOURCE = "cldr-49.0.0"

NAME_VALUES = [
    # column, region, name
    ("name_de", "DE", "Deutschland"),
    ("name_pt", "DE", "Alemanha"),
    ("name_en", "DE", "Germany"),
    ("name_ja", "DE", "ドイツ"),
    ("name_ja", "JP", "日本"),
    ("name_zh", "DE", "德国"),
    ("name_zh_hant", "DE", "德國"),
    ("name_sr", "DE", "Немачка"),
    ("name_sr_latn", "DE", "Nemačka"),
    ("name_ar", "DE", "ألمانيا"),
    ("name_fr", "US", "États-Unis"),
    ("name_pt", "CI", "Costa do Marfim"),
    ("name_pt_pt", "CI", "Côte d’Ivoire (Costa do Marfim)"),
    ("name_pt", "CZ", "Tchéquia"),
    ("name_pt_pt", "CZ", "Chéquia"),
    ("name_es", "CI", "Côte d’Ivoire"),
    ("name_es_419", "CI", "Costa de Marfil"),
    ("name_pt", "XX", "Mundo"),
    ("name_en", "XX", "world"),
    ("name_pt", "XX-M49:419", "América Latina"),
    ("name_de", "XNA", "Nordamerika"),
    ("name_de", "XAF", "Afrika"),
    ("name_de", "XX-M49:002", "Afrika"),
    ("name_de", "FR-CP", "Clipperton-Insel"),
    ("name_en", "PR", "Puerto Rico"),
    ("name_pt", "PR", "Porto Rico"),
    ("name_en", "BR-SP", "São Paulo"),
    ("name_en", "US-NY", "New York"),
    ("name_en", "GB-ENG", "England"),
    ("name_pt", "GB-ENG", "Inglaterra"),
    ("name_ja", "GB-SCT", "スコットランド"),
    ("name_zh_hant", "GB-WLS", "威爾斯"),
    ("name_sr_latn", "GB-WLS", "Vels"),
]
MISSING = [
    # A subdivision that CLDR does not translate into the locale is missing: not English, not
    # the code. pt-PT and es-419 have no subdivision file.
    ("name_pt", "BR-SP"),
    ("name_de", "BR-SP"),
    ("name_ja", "BR-SP"),
    ("name_pt_pt", "GB-ENG"),
    ("name_es_419", "GB-SCT"),
    ("name_ig", "GB-ENG"),
    ("name_pt", "US-NY"),
    ("name_pt", "XAN"),
    ("name_en", "XAN"),
]
FACTS = [
    # column, region, value
    ("currency", "BR", "BRL"),
    ("currency", "US", "USD"),
    ("currency", "DE", "EUR"),
    ("currency", "BG", "EUR"),
    ("currency", "CH", "CHF"),
    ("currency", "CU", "CUP"),
    ("currency", "ZW", "ZWG"),
    ("currency", "PA", "PAB"),
    ("currency", "LS", "ZAR"),
    ("currency", "BV", "NOK"),
    ("currency", "TL", "USD"),
    ("currency", "XK", "EUR"),
    ("other_currencies", "PA", "USD"),
    ("other_currencies", "ZW", "USD"),
    ("other_currencies", "LS", "LSL"),
    ("other_currencies", "PS", "JOD"),
    ("other_currencies", "NA", "ZAR"),
    ("official_languages", "CH", "de,gsw,fr,it"),
    ("regional_languages", "CH", "rm"),
    ("official_languages", "BR", "pt"),
    ("official_languages", "DE", "de"),
    ("regional_languages", "DE", "frr"),
    ("official_languages", "US", "en"),
    ("official_languages", "GB", "en"),
    ("official_languages", "IN", "hi,en"),
    ("official_languages", "BE", "nl,fr,de"),
    ("official_languages", "TW", "zh-Hant,nan-Hant,hak-Hant"),
    ("official_languages", "XK", "sq,sr,sr-Latn"),
    ("official_languages", "CA", "en,fr"),
]
NO_FACT = [
    # funds and codes that are not tender are not the currency
    ("other_currencies", "CH"),
    ("other_currencies", "BO"),
    ("other_currencies", "US"),
    ("currency", "AQ"),
    ("currency", "XX"),
    ("official_languages", "AQ"),
    ("regional_languages", "BR-SP"),
]

LOCALES = [
    "af",
    "ak",
    "am",
    "ar",
    "as",
    "az",
    "be",
    "bg",
    "bn",
    "bs",
    "ca",
    "chr",
    "cs",
    "cv",
    "cy",
    "da",
    "de",
    "dsb",
    "el",
    "en",
    "es",
    "es-419",
    "et",
    "eu",
    "fa",
    "fi",
    "fil",
    "fr",
    "ga",
    "gd",
    "gl",
    "gu",
    "ha",
    "he",
    "hi",
    "hr",
    "hsb",
    "hu",
    "hy",
    "id",
    "ig",
    "is",
    "it",
    "ja",
    "jv",
    "ka",
    "kk",
    "km",
    "kn",
    "ko",
    "kok",
    "ky",
    "lo",
    "lt",
    "lv",
    "mk",
    "ml",
    "mn",
    "mr",
    "ms",
    "my",
    "ne",
    "nl",
    "nn",
    "no",
    "or",
    "pa",
    "pcm",
    "pl",
    "ps",
    "pt",
    "pt-PT",
    "qu",
    "ro",
    "ru",
    "sd",
    "si",
    "sk",
    "sl",
    "so",
    "sq",
    "sr",
    "sr-Latn",
    "sv",
    "sw",
    "ta",
    "te",
    "th",
    "tk",
    "tr",
    "uk",
    "ur",
    "uz",
    "vi",
    "yo",
    "yue",
    "zh",
    "zh-Hant",
    "zu",
]
"""The base languages with modern coverage, plus the four variants."""
SUBDIVISIONS = {
    "en": 5020,
    "ky": 3,
    "ha": 2,
    "ps": 2,
    **dict.fromkeys(
        ["ak", "chr", "cv", "dsb", "es-419", "hsb", "ig", "kok", "nn", "pcm", "pt-PT", "qu"],
        1,
    ),
}
"""Subdivisions with a name, by locale; any other has the three nations of the United Kingdom
and FR-CP (the territory CP)."""
NATIONS = 4


def column(locale: str) -> str:
    return "name_" + locale.lower().replace("-", "_")


NAMES = [f"cldr.{column(locale)}" for locale in LOCALES]
FACT_NAMES = [
    f"cldr.{name}"
    for name in ("currency", "other_currencies", "official_languages", "regional_languages")
]


@pytest.fixture(scope="module")
def names(world: None) -> pd.DataFrame:
    """Every name of the regions that have one."""
    frame: Any = mundi.select(NAMES, [*mundi.countries().ids, "XX", "FR-CP", "GB-ENG", "BR-SP"])
    return frame


@pytest.mark.parametrize(("column_", "rid", "value"), NAME_VALUES)
def test_names(world: None, column_: str, rid: str, value: str) -> None:
    name = f"cldr.{column_}"
    assert mundi.select([name], [rid]).loc[rid, name] == value
    prov: Any = mundi.provenance(name, [rid]).loc[rid]
    assert (str(prov["ref"])[:10], prov["source_id"], prov["method"]) == (
        RELEASE,
        SOURCE,
        "observed",
    )


@pytest.mark.parametrize(("column_", "rid"), MISSING)
def test_a_missing_name_is_missing(world: None, column_: str, rid: str) -> None:
    name = f"cldr.{column_}"
    assert pd.isna(mundi.select([name], [rid]).loc[rid, name])


@pytest.mark.parametrize(("column_", "rid", "value"), FACTS)
def test_currencies_and_languages(world: None, column_: str, rid: str, value: str) -> None:
    name = f"cldr.{column_}"
    assert mundi.select([name], [rid]).loc[rid, name] == value


@pytest.mark.parametrize(("column_", "rid"), NO_FACT)
def test_no_currency_or_language(world: None, column_: str, rid: str) -> None:
    name = f"cldr.{column_}"
    assert pd.isna(mundi.select([name], [rid]).loc[rid, name])


def test_the_columns(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["cldr"]) as db:
        columns = [row[1] for row in db.execute("PRAGMA table_info(names)")]
        facts = [row[1] for row in db.execute("PRAGMA table_info(currency_languages)")]
    assert columns == ["id", *map(column, LOCALES), "_prov"]
    assert facts == [
        "id",
        "currency",
        "other_currencies",
        "official_languages",
        "regional_languages",
        "_prov",
    ]
    assert len(LOCALES) == 99


def test_coverage_of_the_countries_by_locale(names: pd.DataFrame) -> None:
    """Every locale has the name of every country."""
    countries = mundi.countries().ids
    assert len(countries) == 250
    for locale in LOCALES:
        values: Any = names[f"cldr.{column(locale)}"].reindex(list(countries))
        assert bool(values.notna().all()), locale


def test_coverage_of_the_subdivisions_by_locale(built: dict[str, Path]) -> None:
    """CLDR translates the subdivisions into English and, for the nations of the United
    Kingdom, into a few more locales; the other locales have only these."""
    with sqlite3.connect(built["cldr"]) as db:
        for locale in LOCALES:
            name = column(locale)
            (count,) = db.execute(
                f"SELECT count({name}) FROM names WHERE id LIKE '__-%' AND id NOT LIKE 'XX-%'"
            ).fetchone()
            assert count == SUBDIVISIONS.get(locale, NATIONS), locale


def test_the_size_of_the_tables(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["cldr"]) as db:
        rows = {
            table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("names", "currency_languages", "_mundi_dropped", "_mundi_prov")
        }
        counts = {
            name: db.execute(f"SELECT count({name}) FROM currency_languages").fetchone()[0]
            for name in ("currency", "other_currencies", "official_languages", "regional_languages")
        }
    assert rows == {
        "names": 5306,
        "currency_languages": 249,
        "_mundi_dropped": 427,
        "_mundi_prov": 1,
    }
    assert counts == {
        "currency": 249,
        "other_currencies": 7,
        "official_languages": 246,
        "regional_languages": 31,
    }


def test_no_name_is_a_code_or_an_alternative(built: dict[str, Path]) -> None:
    """The value is never the code of the region or its key (CLDR falls back to the code)."""
    with sqlite3.connect(built["cldr"]) as db:
        names = [row[1] for row in db.execute("PRAGMA table_info(names)")][1:-1]
        for row in db.execute("SELECT * FROM names"):
            rid = row[0]
            code = rid.rsplit(":", 1)[-1]
            for name, value in zip(names, row[1:-1], strict=True):
                if value is not None:
                    assert value.casefold() not in (rid.casefold(), code.casefold()), (rid, name)
                    assert value.casefold().replace("-", "") != rid.casefold().replace("-", "")
    with sqlite3.connect(built["cldr"]) as db:
        ((short,),) = db.execute("SELECT name_en FROM names WHERE id = 'GB'")
        ((hk,),) = db.execute("SELECT name_en FROM names WHERE id = 'HK'")
    assert (short, hk) == ("United Kingdom", "Hong Kong SAR China")


def test_the_strings_are_nfc_and_clean(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["cldr"]) as db:
        for table in ("names", "currency_languages"):
            for row in db.execute(f"SELECT * FROM {table}"):
                for value in row[1:-1]:
                    if value is not None:
                        assert unicodedata.normalize("NFC", value) == value
                        assert value == value.strip() and "\n" not in value


def test_the_source_form_is_kept(world: None) -> None:
    """The apostrophe of Côte d’Ivoire is the typographic one of CLDR, not an ASCII quote."""
    frame: Any = mundi.select(["cldr.name_fr", "cldr.name_ml"], ["CI", "GB-ENG"])
    assert frame.loc["CI", "cldr.name_fr"] == "Côte d’Ivoire"
    assert frame.loc["GB-ENG", "cldr.name_ml"] == "ഇംഗ്ലണ്ട്"


def test_a_subdivision_that_is_a_country_has_one_name(built: dict[str, Path]) -> None:
    """US-PR is PR: CLDR names both, and only the name of the territory is shipped."""
    with sqlite3.connect(built["cldr"]) as db:
        ids = {row[0] for row in db.execute("SELECT id FROM names")}
        dropped = {row[0]: row[1] for row in db.execute("SELECT raw, reason FROM _mundi_dropped")}
    for key, country in [("uspr", "PR"), ("nlaw", "AW"), ("fr971", "GP"), ("fi01", "AX")]:
        assert country in ids
        (reason,) = [r for raw, r in dropped.items() if f"key={key};" in raw]
        assert f"ISO 3166-2 code of {country}," in reason
    assert not [i for i in ids if i in {"US-PR", "NL-AW", "FR-971", "FI-01"}]


def test_every_dual_identity_of_the_spine_is_dropped(built: dict[str, Path]) -> None:
    """Whatever ISO 3166-2 code of the spine is also a country has no value of its own."""
    spine = ROOT.parent / "mundi-spine" / "data" / "aliases.csv"
    with spine.open(encoding="utf-8", newline="") as file:
        duals = {row["alias"] for row in csv.DictReader(file) if row["kind"] == "iso3166_2_dual"}
    with sqlite3.connect(built["cldr"]) as db:
        ids = {row[0] for row in db.execute("SELECT id FROM names")}
    assert len(duals) == 25
    assert not duals & ids


def test_dropped_keys(built: dict[str, Path]) -> None:
    with sqlite3.connect(built["cldr"]) as db:
        rows = db.execute("SELECT reason, raw FROM _mundi_dropped").fetchall()
    keys = {raw.split(";")[0] + ";" + raw.split(";")[1] for _, raw in rows}
    territories = sorted(key.split("key=")[1] for key in keys if "scope=territory" in key)
    assert territories == sorted(
        [
            "AC",
            "BU",
            "CQ",
            "CS",
            "DD",
            "DG",
            "EA",
            "EU",
            "EZ",
            "IC",
            "QO",
            "SU",
            "TA",
            "TP",
            "UN",
            "XA",
            "XB",
            "YD",
            "YU",
            "ZR",
            "ZZ",
        ]
    )
    assert len(rows) - len(territories) == 427 - 21
    reasons = {reason for reason, _ in rows}
    assert all(reason == reason.strip() and len(reason) > 20 for reason in reasons)
    by_key = {raw.split(";")[1].strip(): reason for reason, raw in rows}
    assert "grouping" in by_key["key=EU"] and "Canary" in by_key["key=IC"]
    assert "ES-CE and ES-ML" in by_key["key=EA"]
    assert "same region as the territory CP" in by_key["key=frcp"]
    assert "old ISO 3166-2 code of IN-CG" in by_key["key=inct"]
    assert by_key["key=lv001"].startswith("no region of the spine")


def test_the_continents_and_areas_share_a_name(world: None) -> None:
    ids = ["XAF", "XX-M49:002", "XAS", "XX-M49:142", "XEU", "XX-M49:150", "XOC", "XX-M49:009"]
    frame: Any = mundi.select(["cldr.name_en"], ids)["cldr.name_en"]
    assert frame.tolist() == ["Africa"] * 2 + ["Asia"] * 2 + ["Europe"] * 2 + ["Oceania"] * 2


def test_the_committed_files_follow_the_curated_tables(cldr_prepare: ModuleType) -> None:
    """The schema files are the ones that ``prepare.py`` writes; this needs no source."""
    languages = cldr_prepare.read_languages(cldr_prepare.ROOT)
    schemas = cldr_prepare.render_schemas(languages)
    files = {path: path.read_text("utf-8") for path in (ROOT / "cldr" / "schema").iterdir()}
    assert {path.name.removesuffix(".schema.toml"): text for path, text in files.items()} == schemas
    assert sorted(languages) == sorted(LOCALES)


def test_the_readme_lists_the_columns(cldr_prepare: ModuleType) -> None:
    text = (ROOT / "README.md").read_text("utf-8")
    table = re.findall(r"^\| `name_.*", text, re.MULTILINE)
    languages = cldr_prepare.read_languages(cldr_prepare.ROOT)
    assert table == [
        f"| `{cldr_prepare.column_of(locale)}` | {locale} | {languages[locale].language} |"
        for locale in sorted(languages, key=str.lower)
    ]


def test_the_source_is_pinned() -> None:
    (source,) = tomllib.loads((ROOT / "cldr" / "sources.toml").read_text("utf-8"))["source"]
    assert source["sha256"] == "3b1f5d684d29c541d3acf91fe834b3fe36ae0f34775e3ee50e93558bf14ca174"
    assert source["url"].endswith("/49.0.0/cldr-49.0.0-json-full.zip")
    assert (source["revision"], source["license"]) == ("49.0.0", "Unicode-3.0")


def test_the_licence_text_is_in_the_package() -> None:
    text = (ROOT / "LICENSE.Unicode-3.0.txt").read_text("utf-8")
    assert "UNICODE LICENSE V3" in text and "SPDX-License-Identifier: Unicode-3.0" in text
    assert "Unicode Technical Standard #35" in text


def test_budget(built: dict[str, Path]) -> None:
    sizes = [path.stat().st_size for path in (ROOT / "cldr" / "data").glob("*.csv")]
    assert max(sizes) < BUDGET and sum(sizes) < 50_000_000
    assert built["cldr"].stat().st_size < INSTALLED


def test_verify(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "cldr"]
    assert row.disabled_reason is None
