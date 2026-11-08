"""The committed transcription of tables A-H against the totals the annex prints."""

import csv
import hashlib
from collections import Counter
from pathlib import Path

import pytest
from mundi_build.sources import load_sources

ROOT = Path(__file__).resolve().parent.parent
TRANSCRIPTION = ROOT / "build" / "transcription" / "wesp2026.csv"


@pytest.fixture(scope="module")
def rows() -> list[dict[str, str]]:
    with TRANSCRIPTION.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def count(rows: list[dict[str, str]], table: str, group: str | None = None) -> int:
    return sum(1 for r in rows if r["table"] == table and group in (None, r["group"]))


def test_the_file_is_lf_utf8_with_the_agreed_header() -> None:
    data = TRANSCRIPTION.read_bytes()
    assert b"\r" not in data
    assert data.decode("utf-8").splitlines()[0] == "table,group,name,iso3,page"


def test_row_counts_per_table(rows: list[dict[str, str]]) -> None:
    assert len(rows) == 533
    assert {t: count(rows, t) for t in "ABCDEFGH"} == {
        "A": 44, "B": 17, "C": 125, "D": 37, "E": 177, "F": 44, "G": 57, "H": 32,
    }  # fmt: skip


def test_totals_printed_in_the_annex(rows: list[dict[str, str]]) -> None:
    assert count(rows, "F") == 44  # "there were 44 LDCs (see table F)", page 148
    assert count(rows, "G", "United Nations members") == 37  # "37 States", page 148
    assert count(rows, "G") - 37 == 20  # "and 20 Associate Members", page 148
    assert count(rows, "H") == 32  # "There are 32 landlocked developing countries", page 148
    assert count(rows, "A", "Europe > European Union") == 27  # the EU is listed as 27
    income = [count(rows, "E", g) for g in ("High-income", "Upper-middle-income")]
    assert income == [57, 46]


def test_every_name_has_one_iso_code_or_none_and_a_printed_page(
    rows: list[dict[str, str]],
) -> None:
    pages = {"A": "149", "B": "149", "C": "150", "D": "151", "E": "151"}
    pages |= {"F": "152", "G": "152", "H": "152"}
    assert all(r["page"] == pages[r["table"]] for r in rows)
    codes: dict[str, set[str]] = {}
    for r in rows:
        codes.setdefault(r["name"], set()).add(r["iso3"])
    assert all(len(found) == 1 for found in codes.values())
    assert codes["Republic of Korea"] == {"KOR"}
    blank = sorted(n for n, found in codes.items() if found == {""})
    assert blank == sorted(
        [
            "American Samoa", "Aruba", "Bermuda", "British Virgin Islands", "Cayman Islands",
            "Commonwealth of Northern Marianas", "Cook Islands", "Curaçao", "French Polynesia",
            "Guadeloupe", "Guam", "Hong Kong SAR", "Martinique", "New Caledonia", "Niue",
            "Puerto Rico", "Sint Maarten", "Taiwan Province of China", "Turks and Caicos Islands",
            "U.S. Virgin Islands",
        ]
    )  # fmt: skip


def test_korea_and_hong_kong_are_in_the_transcription(rows: list[dict[str, str]]) -> None:
    where = Counter((r["name"], r["table"], r["group"]) for r in rows)
    assert where[("Republic of Korea", "A", "Developed Asia and the Pacific")] == 1
    assert where[("Hong Kong SAR", "C", "Asia > East Asia")] == 1
    assert where[("Hong Kong SAR", "E", "High-income")] == 1


def test_the_annex_typo_is_kept_verbatim(rows: list[dict[str, str]]) -> None:
    assert [r["iso3"] for r in rows if r["name"] == "Syrian Arab Repuplic"] == ["SYR"]


def test_the_source_entry_pins_the_pdf_as_a_restricted_risk_manual_source() -> None:
    (entry,) = load_sources(ROOT / "build" / "sources.toml")
    assert entry.kind == "manual" and entry.license_status == "restricted-risk"
    assert entry.url == "https://desapublications.un.org/file/21554/download"
    assert entry.license == "Copyright (c) United Nations, 2026. All rights reserved"
    assert entry.attribution == (
        "United Nations, World Economic Situation and Prospects 2026, statistical annex"
    )
    assert entry.sha256 is not None and len(entry.sha256) == 64
    assert entry.retrieved == "2026-11-08"


def test_the_cached_pdf_matches_the_pin_when_present() -> None:
    """The PDF never enters git; when the cache has it, its hash is the pinned one."""
    from mundi_build.sources import cache_dir

    (entry,) = load_sources(ROOT / "build" / "sources.toml")
    assert entry.sha256 is not None
    path = cache_dir() / "wesp" / f"{entry.sha256[:12]}-download"
    if not path.is_file():
        pytest.skip("the WESP 2026 PDF is not in the sources cache")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == entry.sha256
