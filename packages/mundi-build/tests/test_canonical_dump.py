"""Tests for ``writer.canonical_dump``: content identity across builds and environments."""

import sqlite3
from pathlib import Path

import pytest
from mundi_build.hatch import build_package
from mundi_build.writer import canonical_dump

TESTS_DIR = Path(__file__).parent
FIXTURE = TESTS_DIR / "fixtures" / "pkg_minimal"


@pytest.fixture(autouse=True)
def epoch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")


def built(tmp_path: Path, name: str = "a") -> Path:
    return build_package(FIXTURE, output=tmp_path / name / "data.sqlite")


def copy_with(path: Path, target: Path, *statements: str) -> Path:
    """A copy of ``path`` (``VACUUM INTO``) with ``statements`` run on it."""
    con = sqlite3.connect(path)
    con.execute("VACUUM INTO ?", (str(target),))
    con.close()
    con = sqlite3.connect(target)
    for statement in statements:
        con.execute(statement)
    con.commit()
    con.close()
    return target


def test_two_builds_have_the_same_dump(tmp_path: Path) -> None:
    assert canonical_dump(built(tmp_path, "a")) == canonical_dump(built(tmp_path, "b"))


def test_the_dump_lists_every_table_sorted_and_no_stat_table(tmp_path: Path) -> None:
    path = built(tmp_path)
    con = sqlite3.connect(path)
    stats = con.execute("SELECT name FROM sqlite_master WHERE name LIKE 'sqlite_stat%'").fetchall()
    con.close()
    assert stats, "the writer runs ANALYZE, so there is a sqlite_stat1 to leave out"
    names = [
        line.removeprefix("#table ")
        for line in canonical_dump(path).decode().splitlines()
        if line.startswith("#table ")
    ]
    assert names == sorted(names)
    assert "_mundi_meta" in names and "items" in names
    assert not any(n.startswith("sqlite_") for n in names)


def test_the_dump_ignores_page_layout_and_statistics(tmp_path: Path) -> None:
    path = built(tmp_path)
    other = copy_with(
        path,
        tmp_path / "other.sqlite",
        "PRAGMA page_size = 16384",
        "VACUUM",
        "DROP TABLE sqlite_stat1",
    )
    assert other.read_bytes() != path.read_bytes()
    assert canonical_dump(other) == canonical_dump(path)


def test_the_dump_sees_a_changed_value(tmp_path: Path) -> None:
    path = built(tmp_path)
    changed = copy_with(
        path, tmp_path / "changed.sqlite", "UPDATE items SET n = n + 1 WHERE id = 'XX-ITEM:A01'"
    )
    assert canonical_dump(changed) != canonical_dump(path)


def test_rows_are_sorted_by_primary_key_or_by_all_columns(tmp_path: Path) -> None:
    def make(name: str, rows: list[tuple[int, str | None]]) -> Path:
        path = tmp_path / name
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE keyed (k INTEGER PRIMARY KEY, v TEXT)")
        con.execute("CREATE TABLE keyless (a INTEGER, b TEXT, c BLOB)")
        con.executemany("INSERT INTO keyed VALUES (?, ?)", rows)
        con.executemany("INSERT INTO keyless VALUES (?, ?, ?)", [(*r, b"\x00\xff") for r in rows])
        con.commit()
        con.close()
        return path

    rows: list[tuple[int, str | None]] = [(2, "b"), (1, "é"), (3, None)]
    dump = canonical_dump(make("one.sqlite", rows))
    assert dump == canonical_dump(make("two.sqlite", rows[::-1]))
    text = dump.decode()
    assert text.index('[1, "é"]') < text.index('[2, "b"]') < text.index("[3, null]")
    assert '{"blob": "00ff"}' in text
