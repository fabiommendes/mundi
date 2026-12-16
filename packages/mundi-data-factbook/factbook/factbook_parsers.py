"""Strict readers of the texts of a World Factbook profile (no input or output).

A profile is a JSON object: section -> field -> ``{"text": ...}``, subfields or a ``note``.
This module says where the text of each column is (`Locator`) and which forms of text a numeric
column accepts (`NUMBER_COLUMNS`). A text that no form accepts raises `ParseError`; nothing is
guessed, and no number is taken from a text that a form does not match in full.

A form is a regular expression that must match the whole cleaned text. The placeholders are
``{NUM}`` and ``{SNUM}`` for an unsigned and a signed number (digits with thousands commas),
``{QTY}`` for a number with an optional scale (million, billion or trillion) and ``{Y}`` for
the date in parentheses. A text with a year outside ``FIRST_YEAR`` to ``EDITION_YEAR`` is
refused as well: the source has typos such as 7172.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

__all__ = [
    "EDITION_YEAR",
    "FIRST_YEAR",
    "NUMBER_COLUMNS",
    "TEXT_COLUMNS",
    "Locator",
    "NumberColumn",
    "ParseError",
    "Raw",
    "Reading",
    "check_reading",
    "clean_text",
    "is_not_available",
    "locate",
    "parse",
]

EDITION_YEAR = 2026
FIRST_YEAR = 1990
"""A year of a text is read only from ``FIRST_YEAR`` to ``EDITION_YEAR``."""


class ParseError(ValueError):
    """A text or a shape that the strict readers do not accept."""


@dataclass(frozen=True)
class Raw:
    """A text found in a profile, as the JSON has it. ``key_year`` is the year in its key."""

    text: str
    where: str
    key_year: int | None = None


@dataclass(frozen=True)
class Reading:
    """What a form read from a text. ``value`` is ``None`` when the source says it has none,
    and ``year`` is ``None`` when the text has no date."""

    value: Decimal | None
    year: int | None


#
# FINDING THE TEXT
#


@dataclass(frozen=True)
class Locator:
    """Where a column is in a profile.

    The node is ``profile[section][field]``. It has at most one of the keys of ``leaves`` and,
    when ``year_key`` is set, any number of keys that match it, each with a year. Every other
    key must be in ``known``, besides ``note``. A key that is in none of them fails, so a new
    shape of the source is never skipped.
    """

    section: str
    field: str
    leaves: tuple[str, ...] = ("text",)
    known: frozenset[str] = frozenset()
    year_key: re.Pattern[str] | None = None

    @property
    def path(self) -> str:
        """The place of the column, as ``curated/columns.csv`` writes it."""
        keys = dict.fromkeys(leaf.strip() for leaf in self.leaves)
        return f"{self.section} / {self.field} / {' or '.join(keys)}"


def _locator(
    section: str,
    field: str,
    *leaves: str,
    known: Iterable[str] = (),
    year_key: str | None = None,
) -> Locator:
    return Locator(
        section,
        field,
        leaves or ("text",),
        frozenset(known),
        re.compile(year_key) if year_key else None,
    )


def _text(node: Any, where: str) -> str:
    """The text of a leaf: a string or ``{"text": string}``."""
    if isinstance(node, dict) and set(node) == {"text"}:  # pyright: ignore[reportUnknownArgumentType]
        node = node["text"]
    if not isinstance(node, str):
        raise ParseError(f"{where}: expected a text, found {type(node).__name__}")
    return node


def locate(profile: Mapping[str, Any], locator: Locator) -> list[Raw]:
    """The texts of ``locator`` in ``profile``; empty when the profile does not have the field.

    Raises:
        ParseError: the field has a key or a shape that the locator does not know.
    """
    node = profile.get(locator.section, {}).get(locator.field)
    if node is None:
        return []
    where = f"{locator.section} / {locator.field}"
    if not isinstance(node, dict):
        raise ParseError(f"{where}: expected an object, found {type(node).__name__}")
    found: list[Raw] = []
    for key, leaf in node.items():  # pyright: ignore[reportUnknownVariableType]
        key = str(key)  # pyright: ignore[reportUnknownArgumentType]
        year = locator.year_key.fullmatch(key) if locator.year_key else None
        if key in locator.leaves:
            found.append(Raw(_text(leaf, f"{where} / {key}"), f"{where} / {key}"))
        elif year:
            found.append(Raw(_text(leaf, f"{where} / {key}"), f"{where} / {key}", int(year["y"])))
        elif key != "note" and key not in locator.known:
            raise ParseError(f"{where}: unknown key {key!r}")
    if sum(raw.key_year is None for raw in found) > 1:
        raise ParseError(f"{where}: more than one of {locator.leaves}")
    return found


#
# CLEANING
#

_BLOCK = re.compile(r"<(?:br|/?(?:p|div|li|ul|ol|tr|td|h[1-6]))\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")


def clean_text(text: str) -> str:
    """The text without HTML: a break or a paragraph becomes a space, any other tag is removed,
    entities are decoded and spaces collapsed, in NFC."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = _TAG.sub("", _BLOCK.sub(" ", text))
    text = html.unescape(text).replace("\xa0", " ")
    return unicodedata.normalize("NFC", re.sub(r"\s+", " ", text)).strip()


_NOT_AVAILABLE = frozenset({"NA", "not available"})


def is_not_available(text: str) -> bool:
    """Whether the source says it has no value."""
    return clean_text(text) in _NOT_AVAILABLE


#
# NUMBERS
#

_N = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_NUM = rf"(?P<num>{_N})"
_QTY = rf"{_NUM}(?: (?P<scale>million|billion|trillion))?"
_MONTH = (
    r"(?:(?:January|February|March|April|May|June|July|August|September|October|November|"
    r"December) )"
)
_YEAR = rf"\((?:\d{{1,2}} )?{_MONTH}?(?P<y>\d{{4}})(?: est\.)?\)"
_SCALES = {"million": 10**6, "billion": 10**9, "trillion": 10**12}

_PLACEHOLDERS = {"{NUM}": _NUM, "{SNUM}": rf"(?P<sign>-)?{_NUM}", "{QTY}": _QTY, "{Y}": _YEAR}


def _form(pattern: str) -> re.Pattern[str]:
    for name, replacement in _PLACEHOLDERS.items():
        pattern = pattern.replace(name, replacement)
    return re.compile(pattern)


@dataclass(frozen=True)
class NumberColumn:
    """The forms a numeric column accepts."""

    locator: Locator
    forms: tuple[re.Pattern[str], ...]
    fixed: tuple[tuple[str, Decimal | None], ...] = ()
    """Texts and their value; ``None`` is a text that says the source has no value."""
    parts: str | None = None
    """The unit of ``"total (label N unit; label N unit)"``, which must add up."""
    reader: Callable[[str], Decimal] | None = None
    """A reader of the whole text, for the coordinates."""
    integer: bool = False
    """The value must be a whole number."""
    bounds: tuple[int, int] | None = None
    """The value must be within these limits (percentages: 0 to 100)."""


def _column(
    locator: Locator,
    *patterns: str,
    fixed: Mapping[str, Decimal | None] | None = None,
    **options: Any,
) -> NumberColumn:
    return NumberColumn(
        locator,
        tuple(_form(pattern) for pattern in patterns),
        tuple((fixed or {}).items()),
        **options,
    )


_NA: dict[str, Decimal | None] = {"NA": None, "not available": None}
_PCT = (0, 100)
_COORDINATES = re.compile(
    r"(?P<lat>\d{1,2}) (?P<lat_min>\d{1,2}) (?P<ns>[NS]), "
    r"(?P<lon>\d{1,3}) (?P<lon_min>\d{1,2}) (?P<ew>[EW])"
)


def _axis(axis: str) -> Callable[[str], Decimal]:
    """The reader of one axis of ``10 00 S, 55 00 W``: degrees and minutes as decimal degrees,
    with 4 decimals (the source has minutes, 1 minute is 0.0167 degrees)."""

    def read(text: str) -> Decimal:
        match = _COORDINATES.fullmatch(text)
        if not match:
            raise ParseError(f"not a pair of coordinates in degrees and minutes: {text!r}")
        degrees, minutes = int(match[axis]), int(match[f"{axis}_min"])
        if minutes >= 60 or degrees * 60 + minutes > (90 if axis == "lat" else 180) * 60:
            raise ParseError(f"the coordinates are out of range: {text!r}")
        value = (Decimal(degrees) + Decimal(minutes) / 60).quantize(
            Decimal("0.0001"), ROUND_HALF_EVEN
        )
        return -value if match["ns" if axis == "lat" else "ew"] in "SW" else value

    return read


_AREA_KEYS = ("total ", "total", "land", "water", "text")
_LAND_USE = (
    "agricultural land",
    "agricultural land: arable land",
    "agricultural land: permanent crops",
    "agricultural land: permanent pasture",
    "arable land / permanent crops / permanent pasture",
    "forest",
    "other",
)
_ELEVATION = ("highest point", "lowest point", "mean elevation", "mean depth", "ocean zones")
_PLACE = r"(?P<place>[^;<>]+?)"

NUMBER_COLUMNS: dict[str, NumberColumn] = {
    "population": _column(
        _locator("People and Society", "Population", "total", "text", known=("male", "female")),
        r"{NUM}(?: {Y})?",
        fixed={"uninhabited": Decimal(0), "no permanent inhabitants": Decimal(0), **_NA},
        integer=True,
    ),
    "area": _column(
        _locator("Geography", "Area", "total ", "total", "text", known=_AREA_KEYS),
        r"{QTY} sq km",
        fixed=_NA,
        parts="sq km",
    ),
    "land_area": _column(
        _locator("Geography", "Area", "land", known=_AREA_KEYS),
        r"{QTY} sq km",
        fixed=_NA,
        parts="sq km",
    ),
    "water_area": _column(
        _locator("Geography", "Area", "water", known=_AREA_KEYS),
        r"{QTY} sq km",
        fixed=_NA,
    ),
    "coastline": _column(
        _locator("Geography", "Coastline"),
        r"{QTY} km",
        r"(?P<num>0) km \((?:doubly )?landlocked\)",
        fixed=_NA,
        parts="km",
    ),
    "latitude": _column(_locator("Geography", "Geographic coordinates"), reader=_axis("lat")),
    "longitude": _column(_locator("Geography", "Geographic coordinates"), reader=_axis("lon")),
    "mean_elevation": _column(
        _locator("Geography", "Elevation", "mean elevation", known=_ELEVATION),
        r"{NUM} m",
    ),
    "highest_elevation": _column(
        _locator("Geography", "Elevation", "highest point", known=_ELEVATION),
        rf"{_PLACE} {{NUM}} m",
    ),
    "lowest_elevation": _column(
        _locator("Geography", "Elevation", "lowest point", known=_ELEVATION),
        rf"{_PLACE} {{SNUM}} m",
    ),
    "irrigated_land": _column(
        _locator("Geography", "Irrigated land"),
        r"{QTY} sq km {Y}",
        fixed=_NA,
    ),
    "agricultural_land_pct": _column(
        _locator("Geography", "Land use", "agricultural land", known=_LAND_USE),
        r"{NUM}% {Y}",
        bounds=_PCT,
    ),
    "arable_land_pct": _column(
        _locator("Geography", "Land use", "agricultural land: arable land", known=_LAND_USE),
        r"arable land: {NUM}% {Y}",
        bounds=_PCT,
    ),
    "forest_pct": _column(
        _locator("Geography", "Land use", "forest", known=_LAND_USE),
        r"{NUM}% {Y}",
        bounds=_PCT,
    ),
    "median_age": _column(
        _locator("People and Society", "Median age", "total", known=("male", "female")),
        r"{NUM} years(?: {Y})?",
        bounds=(0, 100),
    ),
    "net_migration_rate": _column(
        _locator("People and Society", "Net migration rate"),
        r"{SNUM} migrant\(s\)/1,000 population(?: {Y})?",
    ),
    "obesity_prevalence": _column(
        _locator("People and Society", "Obesity - adult prevalence rate"),
        r"{NUM}% {Y}",
        bounds=_PCT,
    ),
    "alcohol_consumption_per_capita": _column(
        _locator(
            "People and Society",
            "Alcohol consumption per capita",
            "total",
            known=("beer", "wine", "spirits", "other alcohols"),
        ),
        r"{NUM} liters of pure alcohol {Y}",
    ),
    "tobacco_use_prevalence": _column(
        _locator("People and Society", "Tobacco use", "total", known=("male", "female")),
        r"{NUM}% {Y}",
        bounds=_PCT,
    ),
    "military_spending_pct_gdp": _column(
        _locator(
            "Military and Security",
            "Military expenditures",
            year_key=r"Military Expenditures (?P<y>\d{4})",
        ),
        r"{NUM}% of GDP {Y}",
        fixed=_NA,
    ),
    "public_debt_pct_gdp": _column(
        _locator("Economy", "Public debt", year_key=r"Public debt (?P<y>\d{4})"),
        r"{NUM}% of GDP {Y}",
        fixed=_NA,
    ),
    "electricity_consumption": _column(
        _locator(
            "Energy",
            "Electricity",
            "consumption",
            known=(
                "exports",
                "imports",
                "installed generating capacity",
                "transmission/distribution losses",
            ),
        ),
        r"{QTY} kWh {Y}",
        integer=True,
    ),
    "energy_consumption_per_capita": _column(
        _locator(
            "Energy",
            "Energy consumption per capita",
            year_key=r"Total energy consumption per capita (?P<y>\d{4})",
        ),
        r"{QTY} Btu/person {Y}",
        integer=True,
    ),
    "oil_production": _column(
        _locator(
            "Energy",
            "Petroleum",
            "total petroleum production",
            known=("crude oil estimated reserves", "refined petroleum consumption"),
        ),
        r"{QTY} bbl/day {Y}",
        integer=True,
    ),
    "oil_reserves": _column(
        _locator(
            "Energy",
            "Petroleum",
            "crude oil estimated reserves",
            known=("total petroleum production", "refined petroleum consumption"),
        ),
        r"{QTY} barrels {Y}",
        integer=True,
    ),
    "mobile_subscriptions": _column(
        _locator(
            "Communications",
            "Telephones - mobile cellular",
            "total subscriptions",
            "text",
            known=("subscriptions per 100 inhabitants",),
        ),
        r"{QTY}(?: {Y})?",
        integer=True,
    ),
    "airports": _column(
        _locator("Transportation", "Airports"),
        r"{NUM} {Y}",
        integer=True,
    ),
    "railways_length": _column(
        _locator(
            "Transportation",
            "Railways",
            "total",
            "text",
            known=("standard gauge", "narrow gauge", "broad gauge", "dual gauge"),
        ),
        rf"{{NUM}} km {{Y}}(?: {_N} km electrified)?",
    ),
    "merchant_ships": _column(
        _locator("Transportation", "Merchant marine", "total", known=("by type",)),
        r"{NUM}(?: {Y})?",
        integer=True,
    ),
}
"""The numeric columns by name, in the order of ``curated/columns.csv``."""

TEXT_COLUMNS: dict[str, Locator] = {
    "capital": _locator(
        "Government",
        "Capital",
        "name",
        known=(
            "geographic coordinates",
            "time difference",
            "daylight saving time",
            "etymology",
            "time zone note",
        ),
    ),
    "government_type": _locator("Government", "Government type"),
    "languages": _locator(
        "People and Society",
        "Languages",
        "text",
        "Languages",
        known=("major-language sample(s)",),
    ),
    "religions": _locator("People and Society", "Religions"),
    "ethnic_groups": _locator("People and Society", "Ethnic groups"),
    "climate": _locator(
        "Geography",
        "Climate",
        "text",
        "Climate",
        known=(
            "ten coldest places on Earth (lowest average monthly temperature)",
            "ten driest places on Earth (average annual precipitation)",
            "ten hottest places on Earth (highest average monthly temperature)",
            "ten wettest places on Earth (average annual precipitation)",
        ),
    ),
    "terrain": _locator("Geography", "Terrain", "text", "terrain", known=("top ten world caves",)),
    "natural_resources": _locator("Geography", "Natural resources"),
}
"""The text columns by name: the text of the source, without HTML."""


#
# READING A TEXT
#

_BAD_PLACE = re.compile(r"\b(?:more than|less than|about|approximately|note)$|\bnote\b")


def parse(column: str, raw: Raw) -> Reading:
    """What the column accepts in ``raw``.

    Raises:
        ParseError: no form of the column accepts the text, or the year of the text and the
            year of its key differ.
    """
    text = clean_text(raw.text)
    value, year = _read(NUMBER_COLUMNS[column], text)
    if raw.key_year is not None and year is not None and raw.key_year != year:
        raise ParseError(f"the key says {raw.key_year} and the text {year}: {text!r}")
    reading = Reading(value, year if year is not None else raw.key_year)
    check_reading(column, reading, text)
    return reading


def check_reading(column: str, reading: Reading, text: str) -> None:
    """Fail when a value or a year is out of what the column can have, whoever read it."""
    spec = NUMBER_COLUMNS[column]
    value, year = reading.value, reading.year
    if year is not None and not FIRST_YEAR <= year <= EDITION_YEAR:
        raise ParseError(f"the year {year} is not from {FIRST_YEAR} to {EDITION_YEAR}: {text!r}")
    if value is None:
        return
    if spec.integer and value != value.to_integral_value():
        raise ParseError(f"not a whole number: {text!r}")
    if spec.bounds and not spec.bounds[0] <= value <= spec.bounds[1]:
        raise ParseError(f"outside {spec.bounds}: {text!r}")


def _read(spec: NumberColumn, text: str) -> tuple[Decimal | None, int | None]:
    if spec.reader is not None:
        return spec.reader(text), None
    for known, value in spec.fixed:
        if text == known:
            return value, None
    for form in spec.forms:
        match = form.fullmatch(text)
        if match:
            groups = match.groupdict()
            if "place" in groups and _BAD_PLACE.search(groups["place"]):
                continue
            return _number(match), int(groups["y"]) if groups.get("y") else None
    if spec.parts:
        total = _sum_of_parts(spec.parts, text)
        if total is not None:
            return total, None
    raise ParseError(f"no form of the column accepts {text!r}")


def _number(match: re.Match[str]) -> Decimal:
    groups = match.groupdict()
    value = Decimal(groups["num"].replace(",", "")) * _SCALES.get(groups.get("scale") or "", 1)
    return -value if groups.get("sign") else value


def _sum_of_parts(unit: str, text: str) -> Decimal | None:
    """The total of ``"600 km (mainland 100 km; islands 500 km)"`` when the parts add up."""
    whole = re.fullmatch(rf"{_QTY} {unit} \((?P<parts>.+)\)", text)
    if not whole:
        return None
    part = re.compile(rf"[A-Za-z][A-Za-z ]*? {_QTY} {unit}")
    items = re.split(r"; |, ", whole["parts"])
    if not all(part.fullmatch(item) for item in items):
        return None
    total = _number(whole)
    added = sum((_number(part.fullmatch(item)) for item in items), Decimal(0))  # pyright: ignore[reportArgumentType]
    if added != total:
        raise ParseError(f"the parts add up to {added}, not {total}: {text!r}")
    return total
