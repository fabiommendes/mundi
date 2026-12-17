"""The data packages ship the licence texts of the sources they redistribute."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

PACKAGES = Path(__file__).parent.parent / "packages"


@pytest.mark.parametrize(
    ("package", "licence", "credited"),
    [
        ("mundi-spine", "LGPL-2.1-only", ["pycountry", "iso-codes", "M49"]),
        (
            "mundi-data-un",
            "CC-BY-3.0-IGO",
            ["World Population Prospects", "Human Development Report", "All rights reserved"],
        ),
        ("mundi-data-ibge", "LicenseRef-IBGE", ["Divisão Territorial Brasileira", "CC BY-ND 3.0"]),
        ("mundi-data-datasus", "LicenseRef-DATASUS", ["Base Territorial", "CC BY-ND 3.0"]),
        ("mundi-data-naturalearth", "LicenseRef-NaturalEarth", ["Natural Earth", "public domain"]),
        (
            "mundi-data-worldbank",
            "CC-BY-4.0",
            ["World Development Indicators", "Worldwide Governance Indicators", "CC BY 4.0"],
        ),
        ("mundi-data-factbook", "CC0-1.0", ["World Factbook", "CC0 1.0"]),
        (
            "mundi-data-unicode",
            "Unicode-3.0",
            ["Common Locale Data Repository", "Unicode License v3"],
        ),
    ],
)
def test_a_data_package_declares_and_credits_its_sources(
    package: str, licence: str, credited: list[str]
) -> None:
    folder = PACKAGES / package
    project = tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert licence in project["license"].split(" AND ")
    assert project["license-files"] == ["LICENSE*", "NOTICE"]
    notice = (folder / "NOTICE").read_text(encoding="utf-8")
    assert all(text in notice for text in credited)


def test_the_spine_ships_the_full_lgpl_text() -> None:
    text = (PACKAGES / "mundi-spine" / "LICENSE.LGPL-2.1.txt").read_text(encoding="utf-8")
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in text and "END OF TERMS AND CONDITIONS" in text
