"""The committed dtb data, read through the core (ADR 0013 M3, spec ATs that need dtb)."""

import sqlite3
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

import mundi
from mundi.errors import AmbiguousRegion

CHECK_DIGIT_EXCEPTIONS = (
    "2201919",
    "2201988",
    "2202251",
    "2611533",
    "3117836",
    "3152131",
    "4305871",
    "5203939",
    "5203962",
)
COUNTS = {
    "macro_region": 5,
    "meso_region": 137,
    "micro_region": 558,
    "intermediate_region": 133,
    "immediate_region": 510,
    "municipality": 5571,
    "district": 10751,
    "subdistrict": 646,
}


@pytest.fixture
def db(built: dict[str, Path]) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(built["dtb"])
    yield connection
    connection.close()


def test_counts_per_type(db: sqlite3.Connection) -> None:
    """The counts of the IBGE localities API on 2026-12-15, plus the retired districts."""
    current = Counter(
        kind
        for (kind,) in db.execute(
            "SELECT type FROM region WHERE valid_to IS NULL OR type IN ('meso_region', 'micro_region')"
        )
    )
    assert dict(current) == COUNTS
    retired = [
        row[0]
        for row in db.execute(
            "SELECT id FROM region WHERE valid_to IS NOT NULL AND type = 'district' ORDER BY id"
        )
    ]
    assert "BR-DIST:510792510" in retired  # Boa Esperança, now a municipality of its own


def test_no_orphans_and_every_municipality_has_its_parents(db: sqlite3.Connection) -> None:
    """F1: the 0.x data built micro-region codes IBGE never issued and lost their children."""
    ids = {row[0] for row in db.execute("SELECT id FROM region")}
    edges = db.execute("SELECT child, parent, relation FROM region_m2m").fetchall()
    spine = {p for _, p, _ in edges if p not in ids}
    assert len(spine) == 28 and all(p == "BR" or len(p) == 5 for p in spine)
    parents: dict[str, set[str]] = {}
    for child, _, relation in edges:
        parents.setdefault(child, set()).add(relation)
    assert ids <= parents.keys()
    without_micro = []
    for rid in ids:
        if rid.startswith("BR-MUN:"):
            assert {"default", "ibge_immediate"} <= parents[rid]
            if "ibge_micro" not in parents[rid]:
                without_micro.append(rid)
    assert without_micro == ["BR-MUN:5101837"]


def test_boa_esperanca_do_norte(world: None, db: sqlite3.Connection) -> None:
    found = mundi.region("BR-MUN:5101837")
    assert found["name"] == "Boa Esperança do Norte"
    assert str(found["valid_from"])[:10] == "2024-12-31"
    assert db.execute(
        "SELECT parent FROM region_m2m WHERE child = 'BR-MUN:5101837' ORDER BY parent"
    ).fetchall() == [("BR-MT",), ("BR-RGI:510008",)]


@pytest.mark.parametrize("code", CHECK_DIGIT_EXCEPTIONS)
def test_six_digit_code_of_the_check_digit_exceptions(world: None, code: str) -> None:
    assert mundi.code(f"BR-MUN6:{code[:6]}") == f"BR-MUN:{code}"


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Brazil/MUN:Brasília", "BR-MUN:5300108"),
        ("Brazil/DF/MUN:Brasília", "BR-MUN:5300108"),
        ("br-mun:5300108", "BR-MUN:5300108"),
        ("BR-5300108", "BR-MUN:5300108"),
        ("BR-MICRO:53001", "BR-MICRO:53001"),
        ("BR-MESO:5301", "BR-MESO:5301"),
        ("BR-RGINT:5301", "BR-RGINT:5301"),
        ("BR-RGI:110001", "BR-RGI:110001"),
        ("BR-MUN6:110001", "BR-MUN:1100015"),
        ("Brazil/RGN:Sul", "BR-RGN:4"),
        ("Brazil/PI/MUN:Bom Jesus/DIST:Bom Jesus", "BR-DIST:220190305"),
        ("Brazil/SP/MUN:Campinas/DIST:Campo Grande", "BR-DIST:350950235"),
        ("Brazil/RN/MUN:Açu", "BR-MUN:2400208"),
        ("Brazil/RN/MUN:Assú", "BR-MUN:2400208"),
        ("Brazil/BA/MUN:Una", "BR-MUN:2932507"),
    ],
)
def test_code(world: None, query: str, expected: str) -> None:
    assert mundi.code(query) == expected


def test_ambiguous_municipality(world: None) -> None:
    with pytest.raises(AmbiguousRegion) as info:
        mundi.code("Brazil/MUN:Bom Jesus")
    assert list(info.value.candidates) == [
        "BR-MUN:2201903",
        "BR-MUN:2401701",
        "BR-MUN:2502201",
        "BR-MUN:4202537",
        "BR-MUN:4302303",
    ]


def test_legacy_regions_are_retired_on_2023_01_01(world: None) -> None:
    assert str(mundi.region("BR-MESO:5301")["valid_to"])[:10] == "2023-01-01"
    before = set(mundi.regions(country="BR", valid_at="2022-12-31").ids)
    after = set(mundi.regions(country="BR", valid_at="2023-01-01").ids)
    assert {"BR-MESO:5301", "BR-MICRO:53001"} <= before
    assert not {"BR-MESO:5301", "BR-MICRO:53001"} & after


def test_admin_level_2_is_the_municipalities(world: None) -> None:
    found = set(mundi.regions(country="BR", admin_level=2).ids)
    assert len(found) == 5571 and all(i.startswith("BR-MUN:") for i in found)


def test_the_parent_is_the_default_parent(world: None) -> None:
    """``parent_id`` is there for every region, or ``parent`` and ``parent_id=`` miss them."""
    assert mundi.region("BR-MUN:3550308").parent == mundi.region("BR-SP")
    assert mundi.region("BR-DIST:110001505").parent == mundi.region("BR-MUN:1100015")
    assert mundi.region("BR-RGN:1").parent is None
    found = mundi.regions(parent_id="BR-SP")
    assert len(found) == 645 and found == mundi.region("BR-SP").children()


def test_verify_and_licence(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "dtb"]
    assert row.disabled_reason is None
