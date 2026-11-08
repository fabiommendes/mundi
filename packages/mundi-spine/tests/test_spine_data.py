"""The spine ATs that concern data, checked on the built ``data.sqlite`` (not through ``code()``).

Names of tests follow the spec ATs: ``dev/spec/region-id-grammar-and-spine-data-model.md``.
The ``code()``-based parts are checked through the committed alias and region tables.
"""

import csv
import hashlib
import re
import sqlite3
import tomllib
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from mundi_build.hatch import build_package
from mundi_build.writer import open_built, read_meta

ROOT = Path(__file__).resolve().parent.parent
G1 = re.compile(
    r"(?:XX|[A-Z]{2}|[A-Z]{2}-[A-Z0-9]{1,3}|[A-Z]{4}|X[A-Z]{2}"
    r"|[A-Z]{2}-[A-Z][A-Z0-9]{1,7}:[A-Z0-9]+(?:~[0-9]{4})?)\Z"
)
CONTINENTS = {
    "XAF": "Africa",
    "XAN": "Antarctica",
    "XAS": "Asia",
    "XEU": "Europe",
    "XNA": "North America",
    "XOC": "Oceania",
    "XSA": "South America",
}
DUAL_CODES = [
    "US-AS",
    "US-GU",
    "US-MP",
    "US-PR",
    "US-UM",
    "US-VI",
    "CN-HK",
    "CN-MO",
    "CN-TW",
    "NL-AW",
    "NL-CW",
    "NL-SX",
    "FI-01",
    "FR-973",
    "FR-971",
    "FR-972",
    "FR-974",
    "FR-976",
    "FR-BL",
    "FR-MF",
    "FR-PM",
    "FR-WF",
    "FR-PF",
    "FR-NC",
    "FR-TF",
]


def rows(con: sqlite3.Connection, sql: str, *args: Any) -> list[tuple[Any, ...]]:
    return con.execute(sql, args).fetchall()


def one(con: sqlite3.Connection, sql: str, *args: Any) -> Any:
    found = con.execute(sql, args).fetchone()
    assert found is not None, sql
    return found[0]


def region(con: sqlite3.Connection, rid: str) -> dict[str, Any]:
    cursor = con.execute("SELECT * FROM region WHERE id = ?", (rid,))
    found = cursor.fetchone()
    assert found is not None, f"no region {rid}"
    return dict(zip([d[0] for d in cursor.description], found, strict=True))


def edges(con: sqlite3.Connection, relation: str) -> set[tuple[str, str]]:
    return set(rows(con, "SELECT child, parent FROM region_m2m WHERE relation = ?", relation))


def default_parent(con: sqlite3.Connection, rid: str) -> str | None:
    found = rows(con, "SELECT parent FROM region_m2m WHERE child = ? AND relation = 'default'", rid)
    assert len(found) <= 1
    return found[0][0] if found else None


# ------------------------------------------------------------- ids, grammar, counts


def test_every_id_matches_g1_and_names_are_clean(con: sqlite3.Connection) -> None:
    found = rows(con, "SELECT id, name FROM region")
    assert [i for i, _ in found if not G1.match(i)] == []
    assert [
        i
        for i, n in found
        if unicodedata.normalize("NFC", n) != n or ":" in n or n != n.strip() or not n
    ] == []


def test_g1_accepts_and_rejects_the_spec_lists() -> None:
    accept = [
        "XX",
        "BR",
        "XK",
        "BR-DF",
        "JP-13",
        "FR-6AE",
        "GB-ENG",
        "CSHH",
        "XAF",
        "BR-MUN:5300108",
        "BR-SUBDIST:43004060506",
        "XX-M49:419",
        "BR-MUN:1234567~2031",
    ]
    reject = [
        "br",
        "BR-",
        "BR-ABCD",
        "BR-5300108",
        "BR-MUN:",
        "BR-MUN:530~2031x",
        "BR-M:1",
        "BRA-MUN:1",
        "BR-DF~2031",
    ]
    assert [x for x in accept if not G1.match(x)] == []
    assert [x for x in reject if G1.match(x)] == []


def test_the_region_universe(con: sqlite3.Connection) -> None:
    kinds = Counter(t for (t,) in rows(con, "SELECT type FROM region"))
    assert kinds["world"] == 1
    assert kinds["continent"] == 7
    assert kinds["country"] == 250  # 249 ISO 3166-1 entries and XK
    assert kinds["withdrawn_country"] == 31
    assert kinds["m49_area"] == 29
    assert kinds["subdivision"] == 5021  # 5046 ISO 3166-2 codes minus the 25 duals


def test_continents_are_minted_ids(con: sqlite3.Connection) -> None:
    found = dict(rows(con, "SELECT id, name FROM region WHERE type = 'continent'"))
    assert found == CONTINENTS


def test_countries_are_the_iso_entries_plus_xk(con: sqlite3.Connection) -> None:
    countries = rows(con, "SELECT id, long_code, numeric_code FROM region WHERE type = 'country'")
    assert {i for i, _, _ in countries if i != "XK"} == {i for i, _, _ in countries} - {"XK"}
    with_codes = [c for c in countries if c[1] is not None]
    assert len(with_codes) == 249
    assert all(
        re.fullmatch(r"[A-Z]{3}", c[1]) and re.fullmatch(r"[0-9]{3}", c[2]) for c in with_codes
    )
    assert ("XK", None, None) in countries
    assert one(con, "SELECT COUNT(DISTINCT long_code) FROM region") == 249
    assert one(con, "SELECT COUNT(DISTINCT numeric_code) FROM region") == 249 + 29


def test_countries_without_subdivisions(con: sqlite3.Connection) -> None:
    """The Breaker's depth-1 counts: 49 countries have no ISO 3166-2 subdivision."""
    without = rows(
        con,
        "SELECT r.id FROM region r WHERE r.type = 'country' AND NOT EXISTS "
        "(SELECT 1 FROM region s WHERE s.type = 'subdivision' AND s.country_id = r.id)",
    )
    assert len(without) == 49 + 1  # and XK


def test_countries_with_one_iso_level(con: sqlite3.Connection) -> None:
    one_level = rows(
        con,
        "SELECT r.id FROM region r WHERE r.type = 'country' AND EXISTS "
        "(SELECT 1 FROM region s WHERE s.country_id = r.id AND s.type = 'subdivision') "
        "AND NOT EXISTS (SELECT 1 FROM region s WHERE s.country_id = r.id AND "
        "s.type = 'subdivision' AND (s.admin_level IS NULL OR s.admin_level != 1))",
    )
    assert len(one_level) == 171
    assert ("JP",) in one_level and ("BR",) in one_level


# ------------------------------------------------------------------- AT-6, AT-7, AT-12


def test_at6_duals(con: sqlite3.Connection) -> None:
    duals = rows(con, "SELECT alias, id FROM _mundi_aliases WHERE kind = 'iso3166_2_dual'")
    assert sorted(a for a, _ in duals) == sorted(DUAL_CODES)
    ids = {i for (i,) in rows(con, "SELECT id FROM region")}
    assert not ids & set(DUAL_CODES)
    assert ("US-PR", "PR") in duals and ("FI-01", "AX") in duals and ("FR-NC", "NC") in duals
    sovereignty = edges(con, "sovereignty")
    assert sovereignty == {(c, a[:2]) for a, c in duals}
    assert len({c for _, c in duals}) == 25


def test_at7_puerto_rico(con: sqlite3.Connection) -> None:
    assert ("US-PR", "iso3166_2_dual", "PR") in rows(
        con, "SELECT alias, kind, id FROM _mundi_aliases"
    )
    assert ("PR", "US") in edges(con, "sovereignty")
    assert ("PR", "XX") in edges(con, "default")
    assert ("PR", "US") not in edges(con, "default")
    assert ("sovereignty", "overlay") in rows(con, "SELECT relation, kind FROM _mundi_relations")
    assert region(con, "PR")["admin_level"] == 0
    below_us = rows(
        con,
        "WITH RECURSIVE d(id) AS (SELECT child FROM region_m2m WHERE parent = 'US' "
        "AND relation = 'default' UNION SELECT m.child FROM region_m2m m JOIN d ON m.parent = d.id "
        "WHERE m.relation = 'default') SELECT id FROM d",
    )
    assert ("PR",) not in below_us
    assert one(con, "SELECT COUNT(*) FROM region WHERE admin_level = 0 AND id = 'PR'") == 1


# ---------------------------------------------------------------------------- AT-8


def test_at8_alsace_levels(con: sqlite3.Connection) -> None:
    levels = {
        i: region(con, i)["admin_level"]
        for i in ("FR-67", "FR-68", "FR-75C", "FR-69M", "FR-GES", "FR-20R", "FR-CP", "FR-6AE")
    }
    assert levels == {
        "FR-67": 2, "FR-68": 2, "FR-75C": 2, "FR-69M": 2,
        "FR-GES": 1, "FR-20R": 1, "FR-CP": 1, "FR-6AE": None,
    }  # fmt: skip
    alsace = region(con, "FR-6AE")
    assert (alsace["type"], alsace["subtype"]) == ("subdivision", "european_collectivity")
    assert region(con, "FR-CP")["subtype"] == "dependency"
    parents = {i: default_parent(con, i) for i in ("FR-67", "FR-75C", "FR-69M", "FR-2A", "FR-CP")}
    assert parents == {
        "FR-67": "FR-GES", "FR-75C": "FR-IDF", "FR-69M": "FR-ARA", "FR-2A": "FR-20R",
        "FR-CP": "FR",
    }  # fmt: skip
    assert default_parent(con, "FR-6AE") is None
    overlay = edges(con, "subdivision_overlay")
    assert {("FR-67", "FR-6AE"), ("FR-68", "FR-6AE"), ("FR-6AE", "FR-GES")} <= overlay
    in_level_2 = {
        i for (i,) in rows(con, "SELECT id FROM region WHERE country_id = 'FR' AND admin_level = 2")
    }
    assert "FR-67" in in_level_2 and "FR-6AE" not in in_level_2
    french_duals = {"GF", "GP", "MQ", "RE", "YT", "BL", "MF", "PM", "WF", "PF", "NC", "TF"}
    for dual in french_duals:
        assert (dual, "FR") in edges(con, "sovereignty")
        assert (dual, "FR") not in edges(con, "default")
        assert region(con, dual)["country_id"] == dual


# ---------------------------------------------------------------------- AT-10, REQ-16


def test_at10_former_codes(con: sqlite3.Connection) -> None:
    found = {
        (a, i): s
        for a, i, s in rows(
            con, "SELECT alias, id, source FROM _mundi_aliases WHERE kind = 'former_code'"
        )
    }
    assert set(found) == {
        ("IN-OR", "IN-OD"), ("IN-UT", "IN-UK"), ("IN-CT", "IN-CG"),
        ("IN-TG", "IN-TS"), ("ZA-GT", "ZA-GP"), ("ZA-NL", "ZA-KZN"),
    }  # fmt: skip
    assert all(s and s.strip() for s in found.values())
    ids = {i for (i,) in rows(con, "SELECT id FROM region")}
    assert not {a for a, _ in found} & ids
    assert {i for _, i in found} <= ids


# --------------------------------------------------------------------- AT-18, AT-19


def test_at18_kosovo(con: sqlite3.Connection) -> None:
    xk = region(con, "XK")
    assert (xk["type"], xk["admin_level"], xk["country_id"]) == ("country", 0, "XK")
    assert default_parent(con, "XK") == "XX"


def test_at19_and_req31_continents(con: sqlite3.Connection) -> None:
    continent = edges(con, "continent")
    assert {("RU", "XEU"), ("RU", "XAS"), ("XK", "XEU"), ("EH", "XAF"), ("TW", "XAS")} <= continent
    current = {i for (i,) in rows(con, "SELECT id FROM region WHERE type = 'country'")}
    assert current - {c for c, _ in continent} == set()
    assert {p for _, p in continent} <= set(CONTINENTS)
    assert ("continent", "overlay") in rows(con, "SELECT relation, kind FROM _mundi_relations")


def test_every_continent_and_m49_area_has_children(con: sqlite3.Connection) -> None:
    continents = {p for _, p in edges(con, "continent")}
    assert continents == set(CONTINENTS)
    areas = {i for (i,) in rows(con, "SELECT id FROM region WHERE type = 'm49_area'")}
    assert areas <= {p for _, p in edges(con, "m49")}


# ---------------------------------------------------------------------- AT-20, REQ-4


def test_at20_withdrawn_countries(con: sqlite3.Connection) -> None:
    cshh = region(con, "CSHH")
    assert cshh["type"] == "withdrawn_country"
    assert cshh["valid_to"] == "1993-06-15"
    assert default_parent(con, "CSHH") == "XX"
    assert region(con, "CSXX")["valid_to"] == "2006-09-26"
    ids = {i for (i,) in rows(con, "SELECT id FROM region")}
    assert "CS" not in ids
    assert "CS" not in {a for (a,) in rows(con, "SELECT alias FROM _mundi_aliases")}
    assert region(con, "AQ")["numeric_code"] == "010"
    assert region(con, "BR")["long_code"] == "BRA" and region(con, "BR")["numeric_code"] == "076"
    withdrawn = rows(con, "SELECT valid_to FROM region WHERE type = 'withdrawn_country'")
    assert len(withdrawn) == 31 and all(v is not None for (v,) in withdrawn)


# ---------------------------------------------------------------------------- AT-22


def test_at22_level_coverage(con: sqlite3.Connection) -> None:
    covered = set(rows(con, "SELECT country, admin_level, leaf_id FROM level_coverage"))
    assert {("BE", 2, "BE-BRU"), ("IT", 2, "IT-23"), ("AQ", 1, "AQ"), ("AQ", 2, "AQ")} <= covered
    assert {
        ("CZ", 2, "CZ-10"),
        ("ES", 2, "ES-CE"),
        ("ES", 2, "ES-ML"),
        ("PH", 2, "PH-00"),
    } <= covered
    japan = {leaf for c, k, leaf in covered if (c, k) == ("JP", 2)}
    assert len(japan) == 47 and all(leaf.startswith("JP-") for leaf in japan)
    assert not {leaf for c, k, leaf in covered if (c, k) == ("JP", 1)}
    belgium = {
        i for (i,) in rows(con, "SELECT id FROM region WHERE country_id = 'BE' AND admin_level = 2")
    }
    assert "BE-BRU" not in belgium and len(belgium) == 10


def test_at22_no_partial_levels_row_is_needed(prepare_module: Any) -> None:
    root = Path(__file__).resolve().parent.parent
    text = (root / "build" / "curated" / "partial_levels.csv").read_text(encoding="utf-8")
    assert text.splitlines() == ["country,admin_level,reason,_prov"]


# ---------------------------------------------------------------------------- AT-23


def test_at23_overrides(con: sqlite3.Connection) -> None:
    want = {
        "AZ-BAB": 2, "AZ-NV": 2, "IQ-AR": 2, "RS-01": 2, "RS-25": 2,
        "AZ-NX": 1, "AZ-ABS": 1, "AZ-BA": 1, "IQ-KR": 1, "IQ-BG": 1,
        "RS-VO": 1, "RS-KM": 1, "RS-08": 1, "RS-00": 1,
    }  # fmt: skip
    assert {i: region(con, i)["admin_level"] for i in want} == want
    twos = rows(con, "SELECT COUNT(*) FROM region WHERE id LIKE 'RS-%' AND admin_level = 2")
    assert twos == [(12,)]


# ---------------------------------------------------------------------------- AT-24


def test_at24_territorial_overlaps(con: sqlite3.Connection) -> None:
    found = set(rows(con, "SELECT child, other, kind FROM _mundi_territorial_overlaps"))
    assert {
        ("XK", "RS-KM", "disputed"),
        ("EH", "MA-11", "disputed"),
        ("EH", "MA-12", "disputed"),
    } <= found
    assert ("territorial_overlap", "overlay") in rows(
        con, "SELECT relation, kind FROM _mundi_relations"
    )
    assert {default_parent(con, i) for i in ("XK", "EH")} == {"XX"}
    assert default_parent(con, "RS-KM") == "RS"
    assert {default_parent(con, i) for i in ("MA-11", "MA-12")} == {"MA"}
    assert ("XK", "RS-KM") not in {
        (i, a) for a, i in rows(con, "SELECT alias, id FROM _mundi_aliases")
    }
    assert edges(con, "territorial_overlap") == {(c, o) for c, o, _ in found}
    assert all(s for (s,) in rows(con, "SELECT source FROM _mundi_territorial_overlaps"))


# ---------------------------------------------------------------------------- AT-25


def test_at25_constituent_countries(con: sqlite3.Connection) -> None:
    for rid in ("GB-ENG", "GB-SCT", "GB-WLS"):
        found = region(con, rid)
        assert (found["type"], found["subtype"], found["admin_level"]) == (
            "subdivision",
            "constituent_country",
            1,
        )
    assert one(con, "SELECT COUNT(*) FROM region WHERE subtype = 'constituent_country'") == 3


def test_subtype_is_set_exactly_for_iso_subdivisions(con: sqlite3.Connection) -> None:
    bad = rows(
        con,
        "SELECT id FROM region WHERE (type = 'subdivision') != (subtype IS NOT NULL) "
        "OR (type = 'subdivision') != (subdivision_type IS NOT NULL)",
    )
    assert bad == []


# ---------------------------------------------------------------------------- AT-34


def test_at34_composites(con: sqlite3.Connection) -> None:
    default = {
        i: default_parent(con, i)
        for i in ("NO-21", "NO-22", "NL-BQ1", "NL-BQ2", "NL-BQ3", "SJ", "BQ")
    }
    assert default == {
        "NO-21": "NO", "NO-22": "NO", "NL-BQ1": "NL", "NL-BQ2": "NL", "NL-BQ3": "NL",
        "SJ": "XX", "BQ": "XX",
    }  # fmt: skip
    overlaps = set(rows(con, "SELECT child, other, kind FROM _mundi_territorial_overlaps"))
    assert {("SJ", "NO-21", "composite"), ("BQ", "NL-BQ1", "composite")} <= overlaps
    aliases = {
        a for (a,) in rows(con, "SELECT alias FROM _mundi_aliases WHERE kind = 'iso3166_2_dual'")
    }
    assert not aliases & {"NO-21", "NO-22", "NL-BQ1", "NL-BQ2", "NL-BQ3"}
    assert not {c for c, _ in edges(con, "sovereignty")} & {"SJ", "BQ"}
    assert region(con, "NO-21")["id"] == "NO-21"


# ---------------------------------------------------------------------- AT-37, AT-38


def test_at37_code_systems(con: sqlite3.Connection) -> None:
    found = rows(
        con, "SELECT scope, system, head_only, typed_head, alias_only FROM _mundi_namespaces"
    )
    assert sorted(found) == [("XX", "CONTINENT", 1, 1, 0), ("XX", "M49", 0, 1, 0)]


def test_at38_every_alias_targets_a_spine_region(con: sqlite3.Connection) -> None:
    orphans = rows(
        con, "SELECT alias, id FROM _mundi_aliases WHERE id NOT IN (SELECT id FROM region)"
    )
    assert orphans == []


def test_req14_code_aliases_never_equal_a_region_id(con: sqlite3.Connection) -> None:
    clash = rows(
        con,
        "SELECT alias FROM _mundi_aliases WHERE kind IN "
        "('former_code', 'iso3166_2_dual', 'legacy_0x', 'alternate_code') "
        "AND alias IN (SELECT id FROM region)",
    )
    assert clash == []
    fan = Counter(
        a
        for a, _ in rows(
            con,
            "SELECT alias, id FROM _mundi_aliases WHERE kind IN "
            "('iso3166_2_dual', 'legacy_0x', 'alternate_code')",
        )
    )
    assert max(fan.values()) == 1


def test_common_names_have_sources_and_cover_the_spec_list(con: sqlite3.Connection) -> None:
    found = {
        (a, i): s
        for a, i, s in rows(
            con, "SELECT alias, id, source FROM _mundi_aliases WHERE kind = 'common_name'"
        )
    }
    want = {
        "Russia": "RU", "Vietnam": "VN", "Turkey": "TR", "South Korea": "KR", "Iran": "IR",
        "Bolivia": "BO", "Syria": "SY", "Tanzania": "TZ", "Venezuela": "VE", "North Korea": "KP",
        "Laos": "LA", "Moldova": "MD", "Czech Republic": "CZ", "DR Congo": "CD",
        "Democratic Republic of the Congo": "CD", "Palestine": "PS", "Taiwan": "TW",
        "Micronesia": "FM",
    }  # fmt: skip
    assert all((name, rid) in found for name, rid in want.items())
    assert all(s and s.strip() for s in found.values())
    assert found[("Vietnam", "VN")].startswith("mundi") or "pycountry" in found[("Vietnam", "VN")]


# ---------------------------------------------------------------------------- AT-39


def test_at39_m49(con: sqlite3.Connection) -> None:
    m49 = dict(edges(con, "m49"))
    assert m49["XX-M49:015"] == "XX-M49:002"
    assert m49["BR"] == "XX-M49:005"
    assert m49["CY"] == "XX-M49:145"
    assert m49["AQ"] == "XX"
    assert ("001", "alternate_code", "XX") in rows(
        con, "SELECT alias, kind, id FROM _mundi_aliases"
    )
    areas = {i for (i,) in rows(con, "SELECT id FROM region WHERE type = 'm49_area'")}
    assert areas <= {p for p in m49.values()}
    assert all(m49[a] for a in areas)
    assert ("m49", "partition") in rows(con, "SELECT relation, kind FROM _mundi_relations")


def test_req61_every_listed_country_has_one_m49_parent(con: sqlite3.Connection) -> None:
    """M49 does not list TW and XK: they get no m49 parent."""
    countries = {i for (i,) in rows(con, "SELECT id FROM region WHERE type = 'country'")}
    parents = Counter(c for c, _ in edges(con, "m49") if c in countries)
    assert set(parents.values()) == {1}
    assert countries - set(parents) == {"TW", "XK"}


# ----------------------------------------------------------------------- default tree


def test_default_is_a_tree_rooted_at_xx(con: sqlite3.Connection) -> None:
    children = Counter(c for c, _ in edges(con, "default"))
    assert max(children.values()) == 1
    no_parent = {
        i
        for (i,) in rows(
            con,
            "SELECT id FROM region WHERE id NOT IN (SELECT child FROM region_m2m "
            "WHERE relation = 'default')",
        )
    }
    na_level = {
        i
        for (i,) in rows(
            con, "SELECT id FROM region WHERE type = 'subdivision' AND admin_level IS NULL"
        )
    }
    kinds = {
        i for (i,) in rows(con, "SELECT id FROM region WHERE type IN ('continent', 'm49_area')")
    }
    assert no_parent == {"XX"} | kinds | na_level
    for rid, countries in rows(con, "SELECT id, country_id FROM region WHERE type = 'country'"):
        assert default_parent(con, rid) == "XX", countries


def test_parent_id_equals_the_default_parent(con: sqlite3.Connection) -> None:
    found = {i: p for i, p in rows(con, "SELECT id, parent_id FROM region")}
    parents = dict(edges(con, "default"))
    assert all(found[i] == parents.get(i) for i in found)
    assert "name_key" not in {c[1] for c in rows(con, "PRAGMA table_info(region)")}


def test_the_default_children_index_exists(con: sqlite3.Connection) -> None:
    found = rows(
        con,
        "SELECT name, tbl_name FROM sqlite_master WHERE type = 'index' AND name NOT LIKE 'sqlite_%'",
    )
    assert found == [("ix_region_m2m_parent_relation", "region_m2m")]
    plan = rows(
        con,
        "EXPLAIN QUERY PLAN SELECT child FROM region_m2m WHERE parent = 'FR' AND relation = 'default'",
    )
    assert any("ix_region_m2m_parent_relation" in str(p) for p in plan)


def test_reserved_tags(con: sqlite3.Connection) -> None:
    found = dict(rows(con, "SELECT tag, reason FROM _mundi_reserved_tags"))
    assert set(found) == {"SUS"} and "0.x" in found["SUS"]


# ------------------------------------------------------------------------ first release


def test_first_release_has_no_edge_changes(con: sqlite3.Connection) -> None:
    assert one(con, "SELECT COUNT(*) FROM _mundi_edge_changes") == 0
    assert one(con, "SELECT COUNT(*) FROM region WHERE valid_from IS NOT NULL") == 0


def test_first_release_seeds_121_former_names_and_retires_nothing(con: sqlite3.Connection) -> None:
    """AT-36: the diff against the pycountry 24.6.1 baseline."""
    assert one(con, "SELECT COUNT(*) FROM _mundi_aliases WHERE kind = 'former_name'") == 121
    found = rows(
        con,
        "SELECT id, valid_to FROM _mundi_aliases WHERE kind = 'former_name' "
        "AND alias IN (\"Tjumenskaja oblast'\", 'Baf') ORDER BY id",
    )
    assert [r[0] for r in found] == ["CY-05", "RU-TYU"]
    assert one(con, "SELECT name FROM region WHERE id = 'CY-05'") == "Pafos"
    # only the ISO 3166-3 countries are retired, and they were already
    assert (
        one(
            con,
            "SELECT COUNT(*) FROM region WHERE valid_to IS NOT NULL AND type != 'withdrawn_country'",
        )
        == 0
    )


def test_meta_edge_hash_and_spine_version(spine_file: Path) -> None:
    meta = read_meta(spine_file)
    assert meta["provider"] == "mundi" and meta["package"] == "mundi-spine"
    assert meta["spine_version"] == meta["data_version"]
    assert meta["built_against_spine"] is None
    lines = sorted(f"{c}\t{p}\n" for c, p in edges(open_built(spine_file), "default"))
    assert meta["edge_hash"] == hashlib.sha256("".join(lines).encode()).hexdigest()
    assert len(str(meta["edge_hash"])) == 64


def test_sources_are_recorded(con: sqlite3.Connection) -> None:
    ids = {s for (s,) in rows(con, "SELECT source_id FROM _mundi_sources")}
    assert ids == {"pycountry-26.2.16", "pycountry-24.6.1", "un-m49", "mundi-curated"}
    assert one(con, "SELECT COUNT(*) FROM _mundi_prov") == 5


def test_curated_source_has_no_url_and_no_hash(con: sqlite3.Connection) -> None:
    """The curated tables live in the repository: no false provenance (ADR 0012, kind curated)."""
    ((url, sha256, status),) = rows(
        con,
        "SELECT url, sha256, license_status FROM _mundi_sources WHERE source_id = 'mundi-curated'",
    )
    assert url is None and sha256 is None and status == "open"


def test_no_placeholder_citations_or_hashes_in_the_sources_and_curated_tables() -> None:
    files = [ROOT / "build" / "sources.toml", *sorted((ROOT / "build" / "curated").glob("*.csv"))]
    forbidden = ("wikipedia.org", "to be confirmed", "0" * 64)
    found = [
        (f.name, bad)
        for f in files
        for bad in forbidden
        if bad in f.read_text(encoding="utf-8").lower()
    ]
    assert found == []


def test_minted_in_is_the_package_version() -> None:
    """``minted_in`` is the version of the release that adds the row; the first release is it."""
    with (ROOT / "pyproject.toml").open("rb") as handle:
        version = tomllib.load(handle)["project"]["version"]
    assert version == "2026.11.0"
    with (ROOT / "build" / "curated" / "ids.csv").open(newline="", encoding="utf-8") as handle:
        minted = {row["minted_in"] for row in csv.DictReader(handle)}
    assert minted == {version}


# ----------------------------------------------------------------- build properties


def test_two_builds_are_byte_identical(
    spine_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1767225600")
    root = Path(__file__).resolve().parent.parent
    again = build_package(root, output=tmp_path / "again.sqlite")
    assert again.read_bytes() == spine_file.read_bytes()


def test_the_file_is_small(spine_file: Path) -> None:
    assert spine_file.stat().st_size < 25 * 1024 * 1024
