"""The committed susterr data, read through the core (ADR 0013 M3)."""

import sqlite3
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

import mundi

REUSED = {
    "BR-CIR:22009~2024": "2024-04-30",
    "BR-CIR:23001~2024": "2024-11-27",
    "BR-CIR:23011~2024": "2024-11-27",
    "BR-CIR:35032~2024": "2024-04-30",
    "BR-CIR:35033~2024": "2024-04-30",
    "BR-MACSUS:3101~2024": "2024-04-30",
    "BR-MACSUS:3530~2024": "2024-04-30",
    "BR-MACSUS:3531~2025": "2025-09-30",
}
"""Every reuse and the date of the release that shows it."""


@pytest.fixture
def db(built: dict[str, Path]) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(built["susterr"])
    yield connection
    connection.close()


def test_counts(db: sqlite3.Connection) -> None:
    """439 health regions and 121 macro-regions have municipalities in the 2026-06 release."""
    current = Counter(k for (k,) in db.execute("SELECT type FROM region WHERE valid_to IS NULL"))
    retired = Counter(
        k for (k,) in db.execute("SELECT type FROM region WHERE valid_to IS NOT NULL")
    )
    assert current == {"health_region": 439, "health_macro_region": 121}
    assert retired == {"health_region": 34, "health_macro_region": 8}


def test_every_municipality_has_one_region_of_each_kind(
    world: None, db: sqlite3.Connection
) -> None:
    """No orphans and no gaps, Boa Esperança do Norte (BR-MUN:5101837) included."""
    municipalities = set(mundi.regions(country="BR", admin_level=2).ids)
    assert len(municipalities) == 5571
    current = {rid for (rid,) in db.execute("SELECT id FROM region WHERE valid_to IS NULL")}
    for relation, prefix in (("sus_cir", "BR-CIR:"), ("sus_macsus", "BR-MACSUS:")):
        edges = db.execute(
            "SELECT child, parent FROM region_m2m WHERE relation = ? AND child LIKE 'BR-MUN:%'",
            (relation,),
        ).fetchall()
        assert len(edges) == 5571 and {child for child, _ in edges} == municipalities
        assert {parent for _, parent in edges} == {r for r in current if r.startswith(prefix)}


def test_every_region_is_below_its_state(db: sqlite3.Connection) -> None:
    rows = db.execute(
        "SELECT r.id, count(m.parent) FROM region r LEFT JOIN region_m2m m ON m.child = r.id "
        "AND m.relation IN ('sus_cir', 'sus_macsus') AND length(m.parent) = 5 GROUP BY r.id"
    ).fetchall()
    assert [rid for rid, states in rows if states != 1] == []


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Brazil/MG/CIR:Passos", "BR-CIR:31092"),
        ("Brazil/CIR:Passos", "BR-CIR:31092"),
        ("Brazil/CE/CIR:5ª RS Sobral", "BR-CIR:23011~2024"),
        ("Brazil/CE/MACSUS:Sobral", "BR-MACSUS:2309"),
        ("Brazil/MG/MACSUS:Extremo Sul", "BR-MACSUS:3115"),
        ("Brazil/MG/MACSUS:Sul", "BR-MACSUS:3101~2024"),
        ("Brazil/MG/CIR:Mantena", "BR-CIR:31038"),  # Mantena/Itabirinha since 2026-04
        ("Brazil/CE/CIR:5ª RS Sobral/MUN:Sobral", "BR-MUN:2312908"),
        ("BR-CIR:23011", "BR-CIR:23011"),
        ("br-macsus:3101~2024", "BR-MACSUS:3101~2024"),
    ],
)
def test_code(world: None, query: str, expected: str) -> None:
    assert mundi.code(query) == expected


def test_reused_codes(world: None, db: sqlite3.Connection) -> None:
    found = {rid for (rid,) in db.execute("SELECT id FROM region WHERE id LIKE '%~%'")}
    assert found == REUSED.keys()
    for rid, date in REUSED.items():
        old, new = mundi.region(rid.split("~")[0]), mundi.region(rid)
        assert (str(old["valid_to"])[:10], str(new["valid_from"])[:10]) == (date, date)
        assert old["short_code"] == new["short_code"] and new["valid_to"] is None


def test_the_old_name_of_a_reused_code_is_not_a_former_name(db: sqlite3.Connection) -> None:
    """The 11ª Região Sobral is another region, not an old name of the 5ª RS Sobral."""
    names = dict(db.execute("SELECT id, name FROM region WHERE id LIKE 'BR-CIR:23011%'"))
    assert names == {
        "BR-CIR:23011": "11ª Região Sobral",
        "BR-CIR:23011~2024": "5ª RS Sobral",
    }
    assert db.execute("SELECT * FROM _mundi_aliases WHERE id LIKE 'BR-CIR:23011%'").fetchall() == []


def test_the_split_of_the_south_macro_region_of_minas_gerais(world: None) -> None:
    """``3101`` had 154 municipalities and kept 50; ``3115`` and ``3116`` are new."""
    sizes = {
        rid: len(mundi.region(rid).children("sus_macsus"))
        for rid in ("BR-MACSUS:3101~2024", "BR-MACSUS:3115", "BR-MACSUS:3116")
    }
    assert sizes["BR-MACSUS:3101~2024"] == 50 and sum(sizes.values()) == 154
    for rid in sizes:
        assert str(mundi.region(rid)["valid_from"])[:10] == "2024-04-30"


def test_the_transfer_of_sao_pedro_da_uniao(db: sqlite3.Connection) -> None:
    """From 31002 (Guaxupé) to 31092 (Passos) between the releases 2025-10 and 2026-02."""
    rows = db.execute(
        "SELECT old_parent, new_parent, substr(effective, 1, 10), date_precision "
        "FROM _mundi_edge_changes WHERE child = 'BR-MUN:3163904' AND relation = 'sus_cir'"
    ).fetchall()
    assert rows == [("BR-CIR:31002", "BR-CIR:31092", "2026-02-20", "release")]
    moves = "SELECT relation, count(*) FROM _mundi_edge_changes WHERE substr(effective, 1, 10) = ? GROUP BY 1"
    assert dict(db.execute(moves, ("2026-02-20",))) == {"sus_cir": 6, "sus_macsus": 2}


def test_boa_esperanca_do_norte(db: sqlite3.Connection) -> None:
    """A municipality since 2025, in the releases since 2024-12, moved to another region in 2025-03."""
    rows = db.execute(
        "SELECT relation, old_parent, new_parent, substr(effective, 1, 10) "
        "FROM _mundi_edge_changes WHERE child = 'BR-MUN:5101837' ORDER BY relation"
    ).fetchall()
    assert rows == [
        ("sus_cir", "BR-CIR:51013", "BR-CIR:51014", "2025-04-03"),
        ("sus_macsus", "BR-MACSUS:5104", "BR-MACSUS:5103", "2025-04-03"),
    ]


def test_regions_at_the_identity_threshold_keep_their_ids(db: sqlite3.Connection) -> None:
    """31030 (1 of 8 municipalities swapped) and 31087 (Jaccard index of exactly 0.8)."""
    rows = db.execute(
        "SELECT id, valid_from, valid_to FROM region WHERE short_code IN ('31030', '31087')"
    ).fetchall()
    assert sorted(rows) == [("BR-CIR:31030", None, None), ("BR-CIR:31087", None, None)]


def test_the_macro_regions_of_a_health_region(world: None, db: sqlite3.Connection) -> None:
    """An overlay with every current health region; only 11003 is in two macro-regions."""
    kind = db.execute("SELECT kind FROM _mundi_relations WHERE relation = 'sus_cir_macsus'")
    assert kind.fetchone() == ("overlay",)
    double = db.execute(
        "SELECT m.child FROM region_m2m m JOIN region r ON r.id = m.child AND r.valid_to IS NULL "
        "WHERE m.relation = 'sus_cir_macsus' GROUP BY m.child HAVING count(*) > 1"
    ).fetchall()
    assert double == [("BR-CIR:11003",)]
    assert len(mundi.region("BR-MACSUS:3116").children("sus_cir_macsus")) > 0


def test_retired_codes_that_datasus_still_lists_as_active(
    world: None, db: sqlite3.Connection
) -> None:
    """``CO_STATUS`` of 23002 is still "S" in 2026-06, with no municipality in it."""
    assert str(mundi.region("BR-CIR:23002")["valid_to"])[:10] == "2024-11-27"
    (raw,) = db.execute("SELECT raw FROM _mundi_dropped WHERE raw LIKE 'tb_regsaud: 23002;%'")
    assert raw[0].startswith("tb_regsaud: 23002;S;")


def test_dropped_rows(db: sqlite3.Connection) -> None:
    rows = db.execute("SELECT source_id, reason, raw FROM _mundi_dropped").fetchall()
    assert {source for source, _, _ in rows} == {"base-territorial-2026-06"}
    assert Counter(reason for _, reason, _ in rows) == {
        "placeholder": 73,
        "region_without_municipality": 28,
    }
    placeholders = {raw.split(": ")[1].split(";")[0] for _, r, raw in rows if r == "placeholder"}
    assert {"110000", "1100", "1190", "530000"} <= placeholders


def test_the_licence_risk_is_recorded(db: sqlite3.Connection) -> None:
    rows = db.execute("SELECT DISTINCT license, license_status FROM _mundi_sources").fetchall()
    ((licence, status),) = rows
    assert status == "restricted-risk" and "CC BY-ND 3.0" in licence


def test_names_carry_neither_the_state_nor_broken_characters(db: sqlite3.Connection) -> None:
    names = [
        n for (n,) in db.execute("SELECT name FROM region UNION SELECT alias FROM _mundi_aliases")
    ]
    assert [n for n in names if n != " ".join(n.split()) or set(n) & set("¬�")] == []
    assert [n for n in names if n[-5:-2] == " - "] == []


def test_verify(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "susterr"]
    assert row.disabled_reason is None
