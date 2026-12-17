"""``cldr/prepare.py`` on a small hand-written source; no network."""

import csv
import io
import json
import shutil
import unicodedata
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

NA = r"\N"
VARIANTS = ["pt-PT", "es-419", "zh-Hant", "sr-Latn"]
BASE = ["en", "pt", "es", "zh", "sr", "de"]
TYPES = {
    "XX": "world",
    "XX-M49:002": "m49_area",
    "XX-M49:419": "m49_area",
    "XAF": "continent",
    "DE": "country",
    "BR": "country",
    "PR": "country",
    "CH": "country",
    "FR-CP": "subdivision",
    "BR-SP": "subdivision",
    "GB-ENG": "subdivision",
    "IN-CG": "subdivision",
    "IN-TS": "subdivision",
}
NAMES = {
    "en": {"DE": "Germany", "BR": "Brazil", "CH": "Switzerland", "PR": "Puerto Rico"},
    "pt": {"DE": "Alemanha", "BR": "Brasil", "CH": "Suíça", "PR": "Porto Rico"},
    "de": {"DE": "Deutschland", "BR": "Brasilien", "CH": "Schweiz", "PR": "Puerto Rico"},
}


class Spine:
    def region_type(self, rid: str, /) -> str | None:
        return TYPES.get(rid)


def currency(code: str, **attrs: str) -> dict[str, dict[str, str]]:
    return {code: attrs}


class World:
    """A source with ``modern`` locales ``BASE`` and ``VARIANTS`` and a few regions."""

    def __init__(self, prepare: ModuleType, folder: Path) -> None:
        self.prepare = prepare
        self.folder = folder
        self.root = folder / "cldr"
        shutil.copytree(prepare.ROOT / "curated", self.root / "curated")
        self.coverage: dict[str, str] = dict.fromkeys([*BASE, *VARIANTS, "und", "pt-BR"], "modern")
        self.coverage["af"] = "basic"
        self.territories: dict[str, dict[str, str]] = {}
        for locale in [*BASE, *VARIANTS]:
            known = NAMES.get(locale, {})
            self.territories[locale] = {
                "001": f"world {locale}",
                **{key: known.get(key, f"{key} in {locale}") for key in NAMES["en"]},
            }
        self.territories["en"].update(
            {"BR-alt-short": "Bra", "002": "Africa", "419": "Latin America"}
        )
        self.territories["pt"]["002"] = "África"
        self.subdivisions: dict[str, dict[str, str]] = {
            "en": {"brsp": "São Paulo", "uspr": "Puerto Rico", "gbeng": "England"},
            "pt": {"gbeng": "Inglaterra"},
            "pt-PT": {"gbeng": "Inglaterra"},
        }
        self.draft = "provisional"
        self.currencies: dict[str, list[dict[str, dict[str, str]]]] = {
            "BR": [
                currency("BRL", _from="1994-07-01"),
                currency("BRR", _from="1993-08-01", _to="1994-07-01"),
            ],
        }
        self.languages: dict[str, dict[str, dict[str, str]]] = {
            "BR": {"pt": {"_populationPercent": "98", "_officialStatus": "official"}},
        }
        self.maps: list[list[str]] = [
            ["territory", "002", "XAF", "continent"],
            ["territory", "002", "XX-M49:002", "area"],
        ]
        self.drops: list[list[str]] = [["subdivision", "uspr", "dual identity of PR"]]
        self.language_rows: dict[str, list[str]] = {}
        for locale in [*BASE, *VARIANTS]:
            self.language_rows[locale] = [
                "Portuguese" if locale == "pt" else f"Language {locale}",
                NA,
            ]

    def write_csv(self, name: str, header: list[str], rows: list[list[str]]) -> None:
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow([*header, "_prov"])
        writer.writerows([*row, "1"] for row in rows)
        (self.root / "curated" / f"{name}.csv").write_text(out.getvalue(), "utf-8")

    def zip_path(self) -> Path:
        path = self.folder / "cldr.zip"
        members: dict[str, Any] = {
            "cldr-core/coverageLevels.json": {"effectiveCoverageLevels": self.coverage},
            "cldr-core/supplemental/currencyData.json": {
                "supplemental": {"currencyData": {"region": self.currencies}}
            },
            "cldr-core/supplemental/territoryInfo.json": {
                "supplemental": {
                    "territoryInfo": {
                        key: {"_population": "1", "languagePopulation": value}
                        for key, value in self.languages.items()
                    }
                }
            },
            "cldr-localenames-full/main/en/languages.json": {
                "main": {"en": {"localeDisplayNames": {"languages": {"pt": "Portuguese"}}}}
            },
        }
        for locale, names in self.territories.items():
            members[f"cldr-localenames-full/main/{locale}/territories.json"] = {
                "main": {locale: {"localeDisplayNames": {"territories": names}}}
            }
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in members.items():
                archive.writestr(name, json.dumps(data, ensure_ascii=False))
        return path

    def common_path(self) -> Path:
        """The XML zip; a name that is not English has the status ``self.draft``."""
        path = self.folder / "common.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for locale, names in self.subdivisions.items():
                draft = "" if locale == "en" else f' draft="{self.draft}"'
                items = "".join(
                    f'<subdivision type="{key}"{draft}>{name}</subdivision>'
                    for key, name in names.items()
                )
                archive.writestr(
                    f"common/subdivisions/{locale.replace('-', '_')}.xml",
                    '<?xml version="1.0" encoding="UTF-8" ?>\n'
                    '<!DOCTYPE ldml SYSTEM "../../common/dtd/ldml.dtd">\n'
                    "<ldml><localeDisplayNames><subdivisions>"
                    f"{items}</subdivisions></localeDisplayNames></ldml>",
                )
        return path

    def release(self) -> Any:
        return self.prepare.read_release(self.zip_path(), self.common_path())

    def run(self) -> Any:
        self.write_csv(
            "languages",
            ["locale", "language", "note"],
            [[k, *v] for k, v in sorted(self.language_rows.items())],
        )
        self.write_csv("maps", ["scope", "key", "id", "note"], self.maps)
        self.write_csv("drops", ["scope", "key", "reason"], self.drops)
        return self.prepare.prepare(self.root, self.release(), Spine())

    def tables(self) -> dict[str, pd.DataFrame]:
        return dict(self.run().tables)

    def fails(self, message: str) -> None:
        with pytest.raises(self.prepare.PrepareError, match=message):
            self.run()


@pytest.fixture
def make(cldr_prepare: ModuleType, tmp_path: Path) -> World:
    return World(cldr_prepare, tmp_path)


def cell(tables: dict[str, pd.DataFrame], table: str, rid: str, column: str) -> Any:
    frame: Any = tables[table].set_index("id")
    value = frame.loc[rid, column] if rid in frame.index else None
    return None if value is None or pd.isna(value) else value


#
# THE LOCALES
#


def test_the_locales_are_the_base_languages_and_the_four_variants(make: World) -> None:
    release = make.release()
    assert release.locales == (
        "de", "en", "es", "es-419", "pt", "pt-PT", "sr", "sr-Latn", "zh", "zh-Hant",
    )  # fmt: skip
    assert set(release.territories) == set(release.locales)
    assert make.prepare.column_of("pt-PT") == "name_pt_pt"
    assert make.prepare.column_of("zh-Hant") == "name_zh_hant"
    assert make.prepare.column_of("es-419") == "name_es_419"
    assert make.prepare.column_of("sr-Latn") == "name_sr_latn"


def test_the_subdivisions_are_read_from_the_file_named_with_an_underscore(make: World) -> None:
    make.subdivisions["zh-Hant"] = {"gbeng": "英格蘭"}
    release = make.release()
    assert release.subdivisions["zh-Hant"] == {"gbeng": "英格蘭"}
    assert set(release.subdivisions) == {"en", "pt", "pt-PT", "zh-Hant"}


def test_a_variant_that_is_not_modern_fails(make: World) -> None:
    make.coverage["pt-PT"] = "moderate"
    with pytest.raises(make.prepare.PrepareError, match="pt-PT is not modern"):
        make.release()


def test_a_missing_file_fails(make: World) -> None:
    del make.territories["de"]
    with pytest.raises(make.prepare.PrepareError, match="territories.json: not in the source"):
        make.release()


def test_a_locale_that_appears_in_cldr_fails_until_it_has_a_row(make: World) -> None:
    make.coverage["fr"] = "modern"
    make.territories["fr"] = {"DE": "Allemagne"}
    make.fails("fr is a shipped locale and has no row in languages.csv")


def test_a_row_of_a_locale_that_is_not_shipped_fails(make: World) -> None:
    make.language_rows["fr"] = ["French", NA]
    make.fails("languages.csv: fr is not a shipped locale")


def test_a_variant_is_not_a_row_for_a_region_or_a_script_that_is_not_listed(make: World) -> None:
    make.coverage["pt-BR"] = "modern"
    assert "pt-BR" not in make.release().locales


def test_the_name_of_a_language_must_be_the_one_of_cldr(make: World) -> None:
    make.language_rows["pt"] = ["Brazilian", NA]
    make.fails("languages.csv: pt is 'Portuguese' in CLDR, not 'Brazilian'")


#
# THE NAMES
#


def test_the_names_are_those_of_the_locale_files(make: World) -> None:
    tables = make.tables()
    assert cell(tables, "names", "DE", "name_pt") == "Alemanha"
    assert cell(tables, "names", "DE", "name_de") == "Deutschland"
    assert cell(tables, "names", "DE", "name_pt_pt") == "DE in pt-PT"
    assert cell(tables, "names", "XX", "name_en") == "world en"
    assert tables["names"]["id"].is_unique


def test_the_alternative_forms_are_not_names(make: World) -> None:
    tables = make.tables()
    assert cell(tables, "names", "BR", "name_en") == "Brazil"
    assert "BR-alt-short" not in set(tables["names"]["id"])


def test_a_subdivision_has_a_name_only_in_the_locales_that_translate_it(make: World) -> None:
    tables = make.tables()
    assert cell(tables, "names", "BR-SP", "name_en") == "São Paulo"
    assert cell(tables, "names", "BR-SP", "name_pt") is None
    assert cell(tables, "names", "GB-ENG", "name_pt") == "Inglaterra"
    assert cell(tables, "names", "GB-ENG", "name_pt_pt") == "Inglaterra"
    assert cell(tables, "names", "GB-ENG", "name_es") is None


def test_a_provisional_name_is_kept_with_the_source_of_the_xml(make: World) -> None:
    make.subdivisions["pt"]["brsp"] = "São Paulo"
    tables = make.tables()
    assert cell(tables, "names", "BR-SP", "name_pt") == "São Paulo"
    source = dict(zip(tables["_prov"]["prov"], tables["_prov"]["source_id"], strict=True))
    prov = dict(zip(tables["names"]["id"], tables["names"]["_prov"], strict=True))
    assert source[prov["BR-SP"]] == "cldr-common-49"
    assert source[prov["BR"]] == "cldr-49.0.0"


def test_an_unknown_draft_status_fails(make: World) -> None:
    make.draft = "unconfirmed"
    make.fails("pt.xml: gbeng: the draft status 'unconfirmed' is not known")


def test_the_mark_of_a_repeated_name_is_taken_out(make: World) -> None:
    make.subdivisions["en"]["brsp"] = "São Paulo²"
    assert cell(make.tables(), "names", "BR-SP", "name_en") == "São Paulo"


def test_a_source_without_the_english_subdivisions_fails(make: World) -> None:
    del make.subdivisions["en"]
    make.fails("common/subdivisions/en.xml: not in the source")


def test_a_name_that_is_the_code_is_missing(make: World) -> None:
    make.territories["pt"]["BR"] = "BR"
    make.subdivisions["pt"]["brsp"] = "BR-SP"
    make.subdivisions["pt"]["gbeng"] = "gbeng"
    make.subdivisions["pt-PT"]["gbeng"] = "↑↑↑"
    prepared = make.run()
    tables = prepared.tables
    assert cell(tables, "names", "BR", "name_pt") is None
    assert cell(tables, "names", "BR", "name_en") == "Brazil"
    assert cell(tables, "names", "BR-SP", "name_pt") is None
    assert cell(tables, "names", "GB-ENG", "name_pt") is None
    assert cell(tables, "names", "GB-ENG", "name_pt_pt") is None
    omitted = {(o.scope, o.key, o.locale, o.reason) for o in prepared.omissions}
    assert omitted == {
        ("territory", "BR", "pt", "code"),
        ("subdivision", "brsp", "pt", "code"),
        ("subdivision", "gbeng", "pt", "code"),
        ("subdivision", "gbeng", "pt-PT", "empty"),
    }


def test_an_empty_name_is_missing(make: World) -> None:
    make.territories["de"]["CH"] = "  "
    tables = make.tables()
    assert cell(tables, "names", "CH", "name_de") is None


def test_a_name_is_kept_in_nfc(make: World) -> None:
    make.territories["pt"]["CH"] = unicodedata.normalize("NFD", "Suíça")
    value = cell(make.tables(), "names", "CH", "name_pt")
    assert value == "Suíça" and unicodedata.is_normalized("NFC", value)


def test_a_name_with_a_control_character_fails(make: World) -> None:
    make.territories["pt"]["CH"] = "Su\u0007ça"
    make.fails("pt territory CH: .* has a control character U\\+0007")


def test_a_name_with_spaces_at_the_ends_fails(make: World) -> None:
    make.territories["pt"]["CH"] = " Suíça"
    make.fails("pt territory CH: .* has spaces at the ends")


#
# THE KEYS
#


def test_the_keys_of_a_territory(make: World) -> None:
    tables = make.tables()
    ids = set(tables["names"]["id"])
    assert {"XX", "DE", "BR", "XAF", "XX-M49:002", "BR-SP", "GB-ENG"} <= ids
    assert cell(tables, "names", "XAF", "name_pt") == "África"
    assert cell(tables, "names", "XX-M49:002", "name_pt") == "África"


def test_a_key_without_a_region_fails_with_its_name(make: World) -> None:
    make.territories["en"]["EU"] = "European Union"
    make.fails(
        "territory EU \\(European Union\\) has no region \\(its code says EU\\): add it to maps.csv"
    )


def test_a_subdivision_without_a_region_fails_with_the_region_of_its_code(make: World) -> None:
    make.subdivisions["en"]["lv001"] = "Aglona"
    make.fails("subdivision lv001 \\(Aglona\\) has no region \\(its code says LV-001\\)")


def test_a_dual_code_must_be_dropped(make: World) -> None:
    """US-PR is not a region: PR is, so uspr needs a row, or it would be a second name."""
    make.drops.clear()
    make.fails("subdivision uspr \\(Puerto Rico\\) has no region \\(its code says US-PR\\)")
    make.drops.append(["subdivision", "uspr", "dual identity of PR"])
    tables = make.tables()
    assert cell(tables, "names", "PR", "name_en") == "Puerto Rico"
    assert len(tables["_dropped"]) == 1


def test_a_key_in_the_two_tables_fails(make: World) -> None:
    make.drops.append(["territory", "002", "wrong"])
    make.fails("territory 002 is in maps.csv and in drops.csv")


def test_a_row_of_a_key_that_the_source_lacks_fails(make: World) -> None:
    make.drops.append(["territory", "EU", "grouping"])
    make.maps.append(["territory", "XZ", "DE", "x"])
    with pytest.raises(make.prepare.PrepareError) as info:
        make.run()
    assert "drops.csv: territory EU is not a key of the source" in str(info.value)
    assert "maps.csv: territory XZ is not a key of the source" in str(info.value)


def test_a_map_to_a_region_that_does_not_exist_fails(make: World) -> None:
    make.maps.append(["territory", "BR", "ZZ-9", "x"])
    make.fails("maps.csv: territory BR: ZZ-9 is not a region")


def test_a_key_of_the_wrong_type_has_no_region(make: World) -> None:
    """CH-... is a subdivision id; a territory key that says a subdivision is not a country."""
    make.territories["en"]["BR-SP"] = "x"
    make.fails("territory BR-SP")


def test_two_keys_for_one_region_fail(make: World) -> None:
    """CP is FR-CP, and frcp is FR-CP too: one of them must be dropped."""
    make.territories["en"]["CP"] = "Clipperton Island"
    make.subdivisions["en"]["frcp"] = "Clipperton"
    make.maps.append(["territory", "CP", "FR-CP", "ISO has no code for it"])
    make.fails("FR-CP has several keys: subdivision frcp, territory CP; drop all but one")
    make.drops.append(["subdivision", "frcp", "same as CP"])
    assert cell(make.tables(), "names", "FR-CP", "name_en") == "Clipperton Island"


def test_the_dropped_keys_are_rows_with_the_reason_and_the_name(make: World) -> None:
    make.territories["en"]["EU"] = "European Union"
    make.drops.append(["territory", "EU", "grouping"])
    make.currencies["BU"] = [currency("BUK", _from="1952-07-01", _to="1989-06-18")]
    make.drops.append(["territory", "BU", "withdrawn"])
    rows = make.tables()["_dropped"].sort_values("row").to_dict("records")
    assert [(r["source_id"], r["row"], r["reason"], r["raw"]) for r in rows] == [
        (
            "cldr-common-49",
            1,
            "dual identity of PR",
            "scope=subdivision; key=uspr; name_en=Puerto Rico",
        ),
        ("cldr-49.0.0", 2, "withdrawn", "scope=territory; key=BU"),
        ("cldr-49.0.0", 3, "grouping", "scope=territory; key=EU; name_en=European Union"),
    ]


def test_the_provenance_is_the_release_date(make: World) -> None:
    prov = make.tables()["_prov"]
    assert prov.to_dict("records") == [
        {"prov": 1, "source_id": "cldr-49.0.0", "ref": "2026-10-21", "method": "observed"},
        {"prov": 2, "source_id": "cldr-common-49", "ref": "2026-10-21", "method": "observed"},
    ]
    assert set(make.tables()["names"]["_prov"]) == {1, 2}


#
# CURRENCIES AND LANGUAGES
#


def test_the_currency_in_use_is_the_first_that_is_tender(make: World) -> None:
    make.currencies["BR"] = [
        currency("BRL", _from="1994-07-01"),
        currency("BRR", _from="1993-08-01", _to="1994-07-01"),
    ]
    make.currencies["CH"] = [
        currency("CHF", _from="1799-03-17"),
        currency("CHE", _tender="false"),
        currency("CHW", _tender="false"),
    ]
    tables = make.tables()
    assert cell(tables, "currency_languages", "BR", "currency") == "BRL"
    assert cell(tables, "currency_languages", "CH", "currency") == "CHF"
    assert cell(tables, "currency_languages", "CH", "other_currencies") is None


def test_the_other_currencies_keep_the_order_of_cldr(make: World) -> None:
    make.currencies["CH"] = [
        currency("ZAR", _from="1961-02-14"),
        currency("CHF", _from="1980-01-22"),
        currency("EUR", _from="2002-01-01"),
        currency("EUR", _from="2003-01-01"),
    ]
    tables = make.tables()
    assert cell(tables, "currency_languages", "CH", "currency") == "ZAR"
    assert cell(tables, "currency_languages", "CH", "other_currencies") == "CHF,EUR"


def test_a_currency_that_ends_on_the_release_date_is_not_in_use(make: World) -> None:
    make.currencies["DE"] = [
        currency("EUR", _from="2002-01-01"),
        currency("DEM", _from="1948-06-20", _to="2002-03-09"),
    ]
    make.currencies["CH"] = [
        currency("EUR", _from="2026-01-01", _to="2026-10-21"),
        currency("CHF", _from="1799-03-17"),
        currency("USD", _from="2026-10-22"),
    ]
    tables = make.tables()
    assert cell(tables, "currency_languages", "DE", "currency") == "EUR"
    assert cell(tables, "currency_languages", "CH", "currency") == "CHF"
    assert cell(tables, "currency_languages", "CH", "other_currencies") is None


def test_a_region_without_a_current_currency_has_none(make: World) -> None:
    make.currencies["DE"] = [currency("DEM", _from="1948-06-20", _to="2002-03-09")]
    make.currencies["CH"] = [currency("XXX", _tender="false")]
    tables = make.tables()
    assert cell(tables, "currency_languages", "DE", "currency") is None
    assert "CH" not in set(tables["currency_languages"]["id"])


def test_a_currency_with_an_attribute_that_is_not_known_fails(make: World) -> None:
    make.currencies["BR"] = [currency("BRL", _from="1994-07-01", _color="blue")]
    with pytest.raises(make.prepare.PrepareError, match="BRL: the attribute _color is not known"):
        make.release()


def test_a_date_that_is_not_a_day_fails(make: World) -> None:
    make.currencies["BR"] = [currency("BRL", _from="1994-07")]
    with pytest.raises(make.prepare.PrepareError, match="'1994-07' is not a date YYYY-MM-DD"):
        make.release()


def test_the_official_languages_are_ordered_by_the_share_of_the_population(make: World) -> None:
    make.languages["CH"] = {
        "de": {"_populationPercent": "76", "_officialStatus": "official"},
        "en": {"_populationPercent": "45"},
        "fr": {"_populationPercent": "39", "_officialStatus": "official"},
        "gsw": {"_populationPercent": "66", "_officialStatus": "de_facto_official"},
        "it": {"_populationPercent": "15", "_officialStatus": "official"},
        "rm": {"_populationPercent": "0.5", "_officialStatus": "official_regional"},
        "wae": {"_populationPercent": "0.11", "_officialStatus": "official_regional"},
    }
    tables = make.tables()
    assert cell(tables, "currency_languages", "CH", "official_languages") == "de,gsw,fr,it"
    assert cell(tables, "currency_languages", "CH", "regional_languages") == "rm,wae"


def test_a_language_with_a_script_has_a_hyphen(make: World) -> None:
    make.languages["CH"] = {"zh_Hant": {"_populationPercent": "1", "_officialStatus": "official"}}
    assert cell(make.tables(), "currency_languages", "CH", "official_languages") == "zh-Hant"


def test_languages_with_the_same_share_are_ordered_by_code(make: World) -> None:
    make.languages["CH"] = {
        "it": {"_populationPercent": "10", "_officialStatus": "official"},
        "de": {"_populationPercent": "10", "_officialStatus": "official"},
    }
    assert cell(make.tables(), "currency_languages", "CH", "official_languages") == "de,it"


def test_a_region_with_only_regional_languages_has_no_official_ones(make: World) -> None:
    make.languages["CH"] = {
        "rm": {"_populationPercent": "1", "_officialStatus": "official_regional"}
    }
    tables = make.tables()
    assert cell(tables, "currency_languages", "CH", "official_languages") is None
    assert cell(tables, "currency_languages", "CH", "regional_languages") == "rm"


def test_a_status_that_is_not_known_fails(make: World) -> None:
    make.languages["CH"] = {"de": {"_populationPercent": "1", "_officialStatus": "co_official"}}
    with pytest.raises(make.prepare.PrepareError, match="the status 'co_official' is not known"):
        make.release()


def test_a_share_that_is_not_a_number_fails(make: World) -> None:
    make.languages["CH"] = {"de": {"_populationPercent": "many"}}
    with pytest.raises(make.prepare.PrepareError, match="_populationPercent is not a number"):
        make.release()


def test_a_territory_with_a_key_that_is_not_known_fails(make: World) -> None:
    make.languages["CH"] = {}
    path = make.zip_path()
    with zipfile.ZipFile(path) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    info = json.loads(members["cldr-core/supplemental/territoryInfo.json"])
    info["supplemental"]["territoryInfo"]["CH"]["_color"] = "blue"
    members["cldr-core/supplemental/territoryInfo.json"] = json.dumps(info).encode()
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    with pytest.raises(make.prepare.PrepareError, match="territoryInfo CH: the key _color"):
        make.prepare.read_release(path, make.common_path())


def test_the_currency_and_language_keys_are_mapped_like_the_names(make: World) -> None:
    make.currencies["EU"] = [currency("EUR", _from="1999-01-01")]
    make.fails("territory EU has no region \\(its code says EU\\)")
    make.drops.append(["territory", "EU", "grouping"])
    make.run()


#
# THE FILES
#


def test_the_files_written_are_the_ones_the_check_accepts(
    make: World, cldr_prepare: ModuleType
) -> None:
    prepared = make.run()
    written = cldr_prepare.write(make.root, prepared.tables, make.root)
    assert sorted(path.name for path in written) == [
        "_dropped.csv",
        "_prov.csv",
        "currency_languages.csv",
        "currency_languages.schema.toml",
        "names.csv",
        "names.schema.toml",
    ]
    assert cldr_prepare.stale(make.root, prepared.tables) == []
    (make.root / "data" / "names.csv").write_text("changed\n", "utf-8")
    assert cldr_prepare.stale(make.root, prepared.tables) == ["data/names.csv"]


def test_the_schema_has_a_doc_for_every_column(cldr_prepare: ModuleType) -> None:
    schemas = cldr_prepare.render_schemas(cldr_prepare.read_languages(cldr_prepare.ROOT))
    for name, text in schemas.items():
        columns = text.split("[[columns]]")[1:]
        assert columns and all('doc = "' in column for column in columns), name
    assert 'name = "name_pt_pt"' in schemas["names"]
    assert "Name of the region in European Portuguese (pt-PT)." in schemas["names"]
    assert "de_facto_official counts as official" in schemas["currency_languages"]
