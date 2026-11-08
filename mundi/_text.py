"""Text normalization shared by the resolver and the spine build (spec REQ-40)."""

from __future__ import annotations

import unicodedata

__all__ = ["name_key"]

_TRANSLITERATION = str.maketrans(
    {
        "ł": "l",
        "ø": "o",
        "đ": "d",
        "æ": "ae",
        "œ": "oe",
        "ß": "ss",
        "þ": "th",
        "ı": "i",
        "Ł": "L",
        "Ø": "O",
        "Đ": "D",
        "Æ": "AE",
        "Œ": "OE",
        "ẞ": "SS",
        "Þ": "TH",
    }
)


def name_key(text: str) -> str:
    """The accent- and case-insensitive key of a name.

    NFKD, combining marks removed, the transliteration table ``ł→l ø→o đ→d æ→ae
    œ→oe ß→ss þ→th ı→i`` (and the same for the upper-case letters), then ``casefold``.
    The function is pure and never stored in a data file: the installed core computes
    the key of both sides of a comparison. The table is part of the core's contract and
    changes only in a core major (spec REQ-40, round 12 D7).
    """
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.translate(_TRANSLITERATION).casefold()
