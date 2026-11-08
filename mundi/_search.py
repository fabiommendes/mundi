"""``search()``: fuzzy candidates for a text (ADR 0010).

``search`` is the only fuzzy entry point; ``code()`` never calls it. Its results depend on the
installed providers: it reads the ``region`` tables of every enabled provider, and each row
carries the ``provider`` that owns the region. Only regions valid today are returned.

Scoring, on the accent- and case-insensitive ``name_key`` of the text and of each name (a
declared ``common_name`` or ``former_name`` alias scores 0.98 of its name):

* 1.0: the same name up to case, accents kept (``casefold(NFC)`` equality);
* 0.95: the same ``name_key``;
* 0.80 to 0.90: the key of the name starts with the key of the text;
* 0.70 to 0.80: a word of the name starts with the key of the text;
* 0.60 to 0.70: the text is inside the name;
* up to 0.60: a similar spelling (``difflib`` ratio of at least 0.7), at 0.6 times the ratio.

The result is ordered by score descending, then ``admin_level`` ascending (NA last), then id.
"""

from __future__ import annotations

from collections.abc import Iterable
from difflib import SequenceMatcher

import pandas as pd

from mundi import _select
from mundi._resolve import Entry, fold, index
from mundi._text import name_key

__all__ = ["search"]

_ALIAS_WEIGHT = 0.98
_MIN_RATIO = 0.7
_COLUMNS = ("id", "name", "type", "admin_level", "country_id", "provider", "score")


def search(
    text: str,
    *,
    country: str | None = None,
    types: str | Iterable[str] | None = None,
    providers: str | Iterable[str] | None = None,
) -> pd.DataFrame:
    """Candidate regions for ``text``, best first.

    Columns: ``id``, ``name``, ``type``, ``admin_level``, ``country_id``, ``provider`` (the
    provider that owns the region) and ``score`` (0 to 1). Rows are ordered by ``score``
    descending, then ``admin_level`` ascending (NA last), then ``id`` ascending. Only regions
    valid today appear, and a region appears once, with the score of its best name or alias.

    ``country`` keeps the regions of that country (an id, case-insensitive); ``types`` the
    regions of those ``type`` values (a string or an iterable); ``providers`` the regions
    owned by those provider ids. The result depends on the installed providers; use
    ``code()`` for an exact, provider-independent answer.
    """
    wanted_types = _as_set(types)
    wanted_providers = _as_set(providers)
    country_id = None if country is None else country.upper()
    idx = index()
    day = _select.today().isoformat()
    query_fold, query_key = fold(text), name_key(text)
    if not query_key.strip():
        return _frame([])

    def allowed(entry: Entry) -> bool:
        return (
            entry.current(day)
            and (country_id is None or entry.country_id == country_id)
            and (wanted_types is None or entry.type in wanted_types)
            and (wanted_providers is None or entry.provider in wanted_providers)
        )

    best: dict[str, float] = {}
    for rid in idx.exact.get(query_fold, []):
        _keep(best, rid, 1.0)
    for rid in idx.aliased.get(query_fold, []):
        _keep(best, rid, _ALIAS_WEIGHT)
    matcher = SequenceMatcher(autojunk=False)
    matcher.set_seq2(query_key)
    for rid, key, is_alias in idx.search_keys:
        entry = idx.entries.get(rid)
        if entry is None or not allowed(entry):
            continue
        score = _score(matcher, query_key, key)
        if score:
            _keep(best, rid, score * (_ALIAS_WEIGHT if is_alias else 1.0))
    rows = [
        (rid, round(score, 4), idx.entries[rid])
        for rid, score in best.items()
        if rid in idx.entries and allowed(idx.entries[rid])
    ]
    rows.sort(
        key=lambda r: (
            -r[1],
            r[2].admin_level is None,
            r[2].admin_level if r[2].admin_level is not None else 0,
            r[0],
        )
    )
    return _frame(rows)


def _as_set(value: str | Iterable[str] | None) -> frozenset[str] | None:
    if value is None:
        return None
    return frozenset([value] if isinstance(value, str) else value)


def _keep(best: dict[str, float], rid: str, score: float) -> None:
    if score > best.get(rid, 0.0):
        best[rid] = score


def _score(matcher: SequenceMatcher[str], query: str, key: str) -> float:
    """The score of one name key against the query key; 0 when they are unrelated."""
    if key == query:
        return 0.95
    ratio = len(query) / len(key) if key else 0.0
    if key.startswith(query):
        return 0.8 + 0.1 * ratio
    if any(word.startswith(query) for word in key.split()):
        return 0.7 + 0.1 * ratio
    if query in key:
        return 0.6 + 0.1 * ratio
    matcher.set_seq1(key)
    if (
        matcher.real_quick_ratio() < _MIN_RATIO
        or matcher.quick_ratio() < _MIN_RATIO
        or (similarity := matcher.ratio()) < _MIN_RATIO
    ):
        return 0.0
    return 0.6 * similarity


def _frame(rows: list[tuple[str, float, Entry]]) -> pd.DataFrame:
    string = _select.STRING_DTYPE
    return pd.DataFrame(
        {
            "id": pd.Series([r[0] for r in rows], dtype=string),
            "name": pd.Series([r[2].name for r in rows], dtype=string),
            "type": pd.Series([r[2].type for r in rows], dtype=string),
            "admin_level": pd.Series([r[2].admin_level for r in rows], dtype="Int64"),
            "country_id": pd.Series([r[2].country_id for r in rows], dtype=string),
            "provider": pd.Series([r[2].provider for r in rows], dtype=string),
            "score": pd.Series([r[1] for r in rows], dtype="float64"),
        },
        columns=list(_COLUMNS),
    )
