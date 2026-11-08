"""``mundi._text.name_key`` (spec REQ-40)."""

import pytest

from mundi._text import name_key


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Brasília", "brasilia"),
        ("São Paulo", "sao paulo"),
        ("Türkiye", "turkiye"),
        ("Łódź", "lodz"),
        ("Ørsted", "orsted"),
        ("Đakovo", "dakovo"),
        ("Æsir", "aesir"),
        ("Œuvre", "oeuvre"),
        ("Straße", "strasse"),
        ("STRASSE", "strasse"),
        ("Þingvellir", "thingvellir"),
        ("ı", "i"),
        ("İstanbul", "istanbul"),
        ("ǆ", "dz"),
        ("Ａ", "a"),
        ("", ""),
    ],
)
def test_name_key_table(text: str, expected: str) -> None:
    assert name_key(text) == expected


def test_name_key_is_pure_and_idempotent() -> None:
    for text in ("Łódź", "São Tomé and Príncipe", "Côte d'Ivoire"):
        assert name_key(text) == name_key(text)
        assert name_key(name_key(text)) == name_key(text)


def test_eth_is_not_in_the_frozen_table() -> None:
    # The table is part of the core contract and changes only in a major (round 12, D7).
    assert name_key("ð") == "ð"
