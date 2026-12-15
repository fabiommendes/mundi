"""Text normalization shared by the resolver and the spine build (spec REQ-40)."""

from __future__ import annotations

import unicodedata

__all__ = ["name_key", "tidy"]

_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u02bc": "'"})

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


def tidy(text: str) -> str:
    """``text`` without the white space around it, the typographic quotes mapped to ``'``.

    Unicode white space counts, so the no-break space (U+00A0) goes too. The quotes U+2018,
    U+2019 and U+02BC become the ASCII apostrophe, the way the UN sources write ``Côte
    d’Ivoire``. Every name comparison applies it to both sides (spec REQ-40).

    >>> tidy("\u00a0Côte d\u2019Ivoire ")
    "Côte d'Ivoire"
    """
    return text.strip().translate(_QUOTES)


def name_key(text: str) -> str:
    """The accent- and case-insensitive key of a name.

    ``tidy``, NFKD, combining marks removed, the transliteration table ``ł→l ø→o đ→d æ→ae
    œ→oe ß→ss þ→th ı→i`` (and the same for the upper-case letters), then ``casefold``.
    The function is pure and never stored in a data file: the installed core computes
    the key of both sides of a comparison. The table is part of the core's contract and
    changes only in a core major (spec REQ-40, round 12 D7).
    """
    decomposed = unicodedata.normalize("NFKD", tidy(text))
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.translate(_TRANSLITERATION).casefold()
