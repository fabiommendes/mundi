"""Prepare the committed ``cldr`` schemas and tables from CLDR 49.

This is the maintainer step (ADR 0004, 0012, 0014); neither the hatch hook nor ``r2 check`` runs
it. The raw inputs are the two entries of ``cldr/sources.toml``, both of the same release:

* ``cldr-49.0.0-json-full.zip``: territories, currencies and languages;
* ``cldr-common-49.zip``, the XML: the names of the subdivisions. The JSON leaves out the names
  that CLDR marks ``draft="provisional"``, which are almost all the names of subdivisions that are
  not English.

They are fetched into the sources cache (``MUNDI_CACHE_DIR``), read without extracting them, and
never copied into git.

Three tables are edited by hand, in ``curated/``:

* ``languages.csv``: the locales that become a column ``name_<locale>``, with the English name
  of the language (which must be the one of CLDR, when CLDR has it) and a note for the ones whose
  default is not obvious. The rule is in ``shipped_locales``: the base languages with
  ``modern`` coverage plus the four variants of ADR 0014. A locale that appears or disappears from
  CLDR fails this step until the table is changed;
* ``maps.csv``: a key of CLDR (a territory such as ``002`` or ``CP``, or a subdivision such as
  ``brsp``) that goes to another region than the one its code says, or to several;
* ``drops.csv``: a key of CLDR that has no region, with the reason.

The key of a territory is ``001`` (the World, ``XX``), a number (``XX-M49:<number>``) or an ISO
3166-1 alpha-2 code (the country of that id). The key of a subdivision is the ISO 3166-2 code in
lower case without the hyphen (``brsp`` is ``BR-SP``). Any other key must be in ``maps.csv`` or in
``drops.csv``, and a key that is in none of them fails this step. A code that is an ISO 3166-2
subdivision of a country but a country itself in mundi (``US-PR`` is ``PR``) is dropped, so the
name of the territory is the only value.

Outputs, in ``cldr/schema/`` and ``cldr/data/``:

* ``names``: ``name_<locale>`` for every region, as the source writes it (NFC), without the mark
  ``²`` or ``³`` that CLDR puts after a name that it has twice (``Île-de-France²``). Territory names
  are the standard form, never the ``-alt-short`` or ``-alt-variant`` ones. A name that the
  locale file does not have, or that is empty or only the code, is missing;
* ``currency_languages``: ``currency``, ``other_currencies``, ``official_languages`` and
  ``regional_languages`` of the regions that CLDR has them for;
* ``_prov``, with the release date of CLDR 49 for every value and one record per source, and ``_dropped``, with one row per
  key without a region.

Rules, each of which fails the step when broken:

* every key of CLDR is mapped or dropped; every row of ``maps.csv`` and ``drops.csv`` has a key in
  the source, and a key is not in both;
* a region receives the names of one key only;
* the draft status of a name of a subdivision is one of ``DRAFTS``;
* a currency is the first code of the region that is legal tender (not ``_tender = "false"``,
  which is how CLDR marks funds and the like) and in use at ``RELEASE_DATE``; the others are in
  ``other_currencies``, in the order of CLDR;
* a language with the status ``official`` or ``de_facto_official`` is in ``official_languages``,
  and ``official_regional`` in ``regional_languages``; a status that is not one of these fails.

Run it from the repository root::

    uv run python packages/mundi-data-unicode/cldr/prepare.py
    uv run python packages/mundi-data-unicode/cldr/prepare.py --check

``--check`` regenerates everything apart and fails when ``cldr/schema/`` or ``cldr/data/``
differs.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tempfile
import unicodedata
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol
from xml.etree import ElementTree

import pandas as pd
from mundi_build import codec
from mundi_build.schema import (
    DROPPED_SCHEMA,
    PROV_SCHEMA,
    TableSchema,
    find_control_character,
    load_schema,
)
from mundi_build.sources import SourceError, fetch, load_sources

__all__ = [
    "CurrencyEntry",
    "Language",
    "LanguageEntry",
    "Lookup",
    "MundiLookup",
    "Omission",
    "PrepareError",
    "Prepared",
    "Release",
    "column_of",
    "main",
    "prepare",
    "read_languages",
    "read_release",
    "render_schemas",
    "shipped_locales",
]

ROOT = Path(__file__).resolve().parent
PROVIDER = "cldr"
BOOKKEEPING = {"_prov": PROV_SCHEMA, "_dropped": DROPPED_SCHEMA}

SOURCE = "cldr-49.0.0"
"""The entry of ``sources.toml`` with the JSON."""
COMMON = "cldr-common-49"
"""The entry of ``sources.toml`` with the XML, which has the provisional names."""
RELEASE_DATE = "2026-10-21"
"""Release date of CLDR 49: the date of every value and the day a currency must be in use."""
PROV = 1
"""The ``_prov`` record of the values that come from the JSON."""
PROV_COMMON = 2
"""The ``_prov`` record of the names that come from the XML, the ones of the subdivisions."""
DRAFTS = frozenset({"approved", "contributed", "provisional"})
"""The draft statuses that are shipped; a name without the attribute is ``approved``."""
VARIANTS = ("pt-PT", "es-419", "zh-Hant", "sr-Latn")
"""The locales with a region or a script that are shipped besides the base languages (ADR 0014)."""

NAMES = "names"
CURRENCY_LANGUAGES = "currency_languages"
WORLD = "XX"
OFFICIAL = frozenset({"official", "de_facto_official"})
REGIONAL = "official_regional"
MISSING_MARKERS = frozenset({"↑↑↑", "∅∅∅"})
"""How the XML of CLDR writes "inherited" and "removed". They are not names."""
_REPEATED = re.compile(r"[²³]$")
"""The mark of a subdivision whose name CLDR gives to another subdivision too."""
_CURRENCY_KEYS = frozenset({"_from", "_to", "_tender", "_tz", "_to-tz"})
_LANGUAGE_KEYS = frozenset(
    {"_populationPercent", "_officialStatus", "_writingPercent", "_literacyPercent"}
)
_TERRITORY_KEYS = frozenset({"_gdp", "_literacyPercent", "_population", "languagePopulation"})
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_LOCALE = re.compile(r"[a-z]{2,3}(-([A-Z]{2}|[0-9]{3}|[A-Z][a-z]{3}))?")
_SUBDIVISION = re.compile(r"[a-z]{2}[a-z0-9]{1,3}")
_ALPHA2 = re.compile(r"[A-Z]{2}")
_M49 = re.compile(r"\d{3}")
_CURRENCY = re.compile(r"[A-Z]{3}")

TERRITORY = "territory"
SUBDIVISION = "subdivision"
SCOPES = (TERRITORY, SUBDIVISION)
_SOURCE_OF = {TERRITORY: SOURCE, SUBDIVISION: COMMON}
_PROV_OF = {TERRITORY: PROV, SUBDIVISION: PROV_COMMON}

_COVERAGE = "cldr-core/coverageLevels.json"
_CURRENCY_DATA = "cldr-core/supplemental/currencyData.json"
_TERRITORY_INFO = "cldr-core/supplemental/territoryInfo.json"
_LANGUAGE_NAMES = "cldr-localenames-full/main/en/languages.json"


class PrepareError(Exception):
    """An input is wrong; the message lists the problems found."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        shown = "\n".join(f"- {p}" for p in self.problems[:30])
        more = f"\n- ... and {len(self.problems) - 30} more" if len(self.problems) > 30 else ""
        super().__init__(f"{len(self.problems)} problem(s):\n{shown}{more}")


class Lookup(Protocol):
    """What prepare needs from the spine."""

    def region_type(self, rid: str, /) -> str | None:
        """The ``type`` of the region, or ``None`` when there is no region ``rid``."""
        ...


class MundiLookup:
    """The installed spine, through the public core."""

    def region_type(self, rid: str, /) -> str | None:
        import mundi
        from mundi.errors import UnknownRegion

        try:
            return mundi.region(rid).type
        except UnknownRegion:
            return None


@dataclass(frozen=True)
class CurrencyEntry:
    """One currency of a territory in ``currencyData``, in the order of CLDR."""

    code: str
    start: str | None
    end: str | None
    tender: bool


@dataclass(frozen=True)
class LanguageEntry:
    """One language of a territory in ``territoryInfo``; ``percent`` is of the population."""

    language: str
    percent: Decimal
    status: str | None


@dataclass(frozen=True)
class Release:
    """What prepare reads from the source.

    ``territories`` and ``subdivisions`` hold the locales that are shipped (``shipped_locales``),
    and ``subdivisions`` only the ones that have a file.
    """

    modern: tuple[str, ...]
    language_names: Mapping[str, str]
    territories: Mapping[str, Mapping[str, str]]
    subdivisions: Mapping[str, Mapping[str, str]]
    currencies: Mapping[str, tuple[CurrencyEntry, ...]]
    languages: Mapping[str, tuple[LanguageEntry, ...]]

    @property
    def locales(self) -> tuple[str, ...]:
        """The locales that become a column."""
        return shipped_locales(self.modern)


@dataclass(frozen=True)
class Omission:
    """A value of the source that is not in the tables, and why.

    ``reason`` is ``code`` (the locale gives the code as the name) or ``empty``.
    """

    scope: str
    key: str
    locale: str
    reason: str


@dataclass(frozen=True)
class Prepared:
    """The tables by committed name, ``_prov`` and ``_dropped`` included, and what was left out."""

    tables: Mapping[str, pd.DataFrame]
    omissions: Sequence[Omission]


@dataclass(frozen=True)
class Language:
    """A row of ``languages.csv``."""

    locale: str
    language: str
    note: str | None


@dataclass(frozen=True)
class _Map:
    """A row of ``maps.csv``."""

    scope: str
    key: str
    id: str
    note: str | None


@dataclass(frozen=True)
class _Drop:
    """A row of ``drops.csv``."""

    scope: str
    key: str
    reason: str


def shipped_locales(modern: Iterable[str]) -> tuple[str, ...]:
    """The locales of a column: the base languages with ``modern`` coverage plus ``VARIANTS``.

    A base language has no region, script or variant (``pt``, not ``pt-PT``), and ``und`` is the
    undetermined language, not a language. The order is by lower-case tag.
    """
    base = {tag for tag in modern if "-" not in tag and tag != "und"}
    return tuple(sorted(base | set(VARIANTS), key=str.lower))


def column_of(locale: str) -> str:
    """The column of a locale: ``pt-PT`` is ``name_pt_pt``."""
    return "name_" + locale.lower().replace("-", "_")


#
# READING THE SOURCE
#


def _json(archive: zipfile.ZipFile, name: str, problems: list[str]) -> Any:
    """The JSON of a member, or ``None`` with the problem."""
    try:
        return json.loads(io.TextIOWrapper(archive.open(name), "utf-8").read())
    except KeyError:
        problems.append(f"{name}: not in the source")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        problems.append(f"{name}: {exc}")
    return None


def _dig(data: Any, path: Sequence[str], where: str, problems: list[str]) -> Mapping[str, Any]:
    if data is None:
        return {}
    for part in path:
        if not isinstance(data, dict) or part not in data:
            problems.append(f"{where}: no {'/'.join(path)}")
            return {}
        data = data[part]  # pyright: ignore[reportUnknownVariableType]
    if not isinstance(data, dict):
        problems.append(f"{where}: {'/'.join(path)} is not an object")
        return {}
    return data  # pyright: ignore[reportUnknownVariableType]


def _names(data: Mapping[str, Any], where: str, problems: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in data.items():
        if not isinstance(value, str):
            problems.append(f"{where}: {key} is not a text")
        else:
            result[key] = value
    return result


def _date(value: Any, where: str, problems: list[str]) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        problems.append(f"{where}: {value!r} is not a date YYYY-MM-DD")
        return None
    return value


def _currencies(
    data: Mapping[str, Any], problems: list[str]
) -> dict[str, tuple[CurrencyEntry, ...]]:
    result: dict[str, tuple[CurrencyEntry, ...]] = {}
    for region, items in data.items():
        entries: list[CurrencyEntry] = []
        for item in items if isinstance(items, list) else []:  # pyright: ignore[reportUnknownVariableType]
            if not isinstance(item, dict) or len(item) != 1:  # pyright: ignore[reportUnknownArgumentType]
                problems.append(f"currencyData {region}: an item is not one currency")
                continue
            ((code, attrs),) = item.items()  # pyright: ignore[reportUnknownVariableType]
            where = f"currencyData {region} {code}"
            if not _CURRENCY.fullmatch(code) or not isinstance(attrs, dict):
                problems.append(f"{where}: not a currency")
                continue
            for extra in sorted(set(attrs) - _CURRENCY_KEYS):  # pyright: ignore[reportUnknownArgumentType]
                problems.append(f"{where}: the attribute {extra} is not known")
            tender = attrs.get("_tender")  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            if tender not in (None, "false", "true"):
                problems.append(f"{where}: _tender is {tender!r}")
            entries.append(
                CurrencyEntry(
                    code,
                    _date(attrs.get("_from"), where, problems),  # pyright: ignore[reportUnknownMemberType]
                    _date(attrs.get("_to"), where, problems),  # pyright: ignore[reportUnknownMemberType]
                    tender != "false",
                )
            )
        result[region] = tuple(entries)
    return result


def _languages(
    data: Mapping[str, Any], problems: list[str]
) -> dict[str, tuple[LanguageEntry, ...]]:
    result: dict[str, tuple[LanguageEntry, ...]] = {}
    for region, info in data.items():
        if not isinstance(info, dict):
            problems.append(f"territoryInfo {region}: not an object")
            continue
        for extra in sorted(set(info) - _TERRITORY_KEYS):  # pyright: ignore[reportUnknownArgumentType]
            problems.append(f"territoryInfo {region}: the key {extra} is not known")
        entries: list[LanguageEntry] = []
        population: Any = info.get("languagePopulation", {})  # pyright: ignore[reportUnknownMemberType]
        for language, attrs in (population if isinstance(population, dict) else {}).items():  # pyright: ignore[reportUnknownVariableType]
            where = f"territoryInfo {region} {language}"
            if not isinstance(attrs, dict):
                problems.append(f"{where}: not an object")
                continue
            for extra in sorted(set(attrs) - _LANGUAGE_KEYS):  # pyright: ignore[reportUnknownArgumentType]
                problems.append(f"{where}: the key {extra} is not known")
            try:
                percent = Decimal(attrs["_populationPercent"])  # pyright: ignore[reportUnknownArgumentType]
            except (KeyError, InvalidOperation, TypeError):
                problems.append(f"{where}: _populationPercent is not a number")
                continue
            status = attrs.get("_officialStatus")  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            if status is not None and status not in {*OFFICIAL, REGIONAL}:
                problems.append(f"{where}: the status {status!r} is not known")
                continue
            entries.append(LanguageEntry(language.replace("_", "-"), percent, status))  # pyright: ignore[reportUnknownArgumentType]
        result[region] = tuple(entries)
    return result


def _subdivisions(data: bytes, where: str, problems: list[str]) -> dict[str, str]:
    """The names of an XML file of ``common/subdivisions``, the provisional ones included."""
    result: dict[str, str] = {}
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as exc:
        problems.append(f"{where}: {exc}")
        return result
    for item in root.iterfind("localeDisplayNames/subdivisions/subdivision"):
        key = item.get("type", "")
        for extra in sorted(set(item.attrib) - {"type", "draft"}):
            problems.append(f"{where}: {key}: the attribute {extra} is not known")
        draft = item.get("draft", "approved")
        if draft not in DRAFTS:
            problems.append(f"{where}: {key}: the draft status {draft!r} is not known")
        if key in result:
            problems.append(f"{where}: {key} is there twice")
        result[key] = item.text or ""
    if not result:
        problems.append(f"{where}: no subdivisions")
    return result


def _read_subdivisions(
    path: Path, locales: Iterable[str], problems: list[str]
) -> dict[str, Mapping[str, str]]:
    """The names of the subdivisions by locale; a locale without a file is not a key."""
    result: dict[str, Mapping[str, str]] = {}
    with zipfile.ZipFile(path) as archive:
        members = set(archive.namelist())
        for locale in locales:
            member = f"common/subdivisions/{locale.replace('-', '_')}.xml"
            if member in members:
                result[locale] = _subdivisions(archive.read(member), member, problems)
    if "en" not in result:
        problems.append("common/subdivisions/en.xml: not in the source")
    return result


def read_release(path: Path, common: Path) -> Release:
    """Read what the provider uses of the JSON zip at ``path`` and of the XML zip at ``common``.

    Raises:
        PrepareError: a file is missing or cannot be parsed, a variant is not ``modern``, or a
            currency, a language or a subdivision has an attribute that is not known.
    """
    problems: list[str] = []
    with zipfile.ZipFile(path) as archive:
        coverage = _dig(
            _json(archive, _COVERAGE, problems), ["effectiveCoverageLevels"], _COVERAGE, problems
        )
        modern = tuple(sorted(tag for tag, level in coverage.items() if level == "modern"))
        for tag in VARIANTS:
            if tag not in modern:
                problems.append(f"{_COVERAGE}: {tag} is not modern")
        territories: dict[str, Mapping[str, str]] = {}
        for locale in shipped_locales(modern):
            if not _LOCALE.fullmatch(locale):
                problems.append(f"{locale}: not a locale of the form this step reads")
            member = f"cldr-localenames-full/main/{locale}/territories.json"
            data = _dig(
                _json(archive, member, problems),
                ["main", locale, "localeDisplayNames", "territories"],
                member,
                problems,
            )
            territories[locale] = _names(data, member, problems)
        language_names = _names(
            _dig(
                _json(archive, _LANGUAGE_NAMES, problems),
                ["main", "en", "localeDisplayNames", "languages"],
                _LANGUAGE_NAMES,
                problems,
            ),
            _LANGUAGE_NAMES,
            problems,
        )
        currencies = _currencies(
            _dig(
                _json(archive, _CURRENCY_DATA, problems),
                ["supplemental", "currencyData", "region"],
                _CURRENCY_DATA,
                problems,
            ),
            problems,
        )
        languages = _languages(
            _dig(
                _json(archive, _TERRITORY_INFO, problems),
                ["supplemental", "territoryInfo"],
                _TERRITORY_INFO,
                problems,
            ),
            problems,
        )
    subdivisions = _read_subdivisions(common, shipped_locales(modern), problems)
    if problems:
        raise PrepareError(problems)
    return Release(modern, language_names, territories, subdivisions, currencies, languages)


#
# THE CURATED TABLES
#


def _read_curated(root: Path, name: str, columns: Iterable[str]) -> Iterator[tuple[Any, ...]]:
    folder = root / "curated"
    table = codec.read_table(load_schema(folder / f"{name}.schema.toml"), folder)
    cells: Any = table[list(columns)].astype(object)
    return cells.where(cells.notna(), None).itertuples(index=False, name=None)


def read_languages(root: Path) -> dict[str, Language]:
    rows = _read_curated(root, "languages", Language.__dataclass_fields__)
    return {row[0]: Language(*row) for row in rows}


def _read_maps(root: Path) -> list[_Map]:
    return [_Map(*row) for row in _read_curated(root, "maps", _Map.__dataclass_fields__)]


def _read_drops(root: Path) -> dict[tuple[str, str], _Drop]:
    rows = _read_curated(root, "drops", _Drop.__dataclass_fields__)
    return {(row[0], row[1]): _Drop(*row) for row in rows}


#
# MAPPING THE KEYS
#


def _universe(release: Release) -> dict[str, set[str]]:
    """Every key of the source that the tables read, by scope; the ``-alt-`` forms are not keys."""
    territory: set[str] = set(release.currencies) | set(release.languages)
    for names in release.territories.values():
        territory |= {key for key in names if "-alt-" not in key}
    subdivision: set[str] = set()
    for names in release.subdivisions.values():
        subdivision |= set(names)
    return {TERRITORY: territory, SUBDIVISION: subdivision}


def _candidate(scope: str, key: str) -> tuple[str, str] | None:
    """The region that the code of ``key`` says, and its type; ``None`` if the code says none."""
    if scope == TERRITORY:
        if key == "001":
            return WORLD, "world"
        if _M49.fullmatch(key):
            return f"XX-M49:{key}", "m49_area"
        if _ALPHA2.fullmatch(key):
            return key, "country"
        return None
    if _SUBDIVISION.fullmatch(key):
        return f"{key[:2].upper()}-{key[2:].upper()}", "subdivision"
    return None


def _check_languages(release: Release, rows: Mapping[str, Language]) -> Iterator[str]:
    wanted = set(release.locales)
    for locale in sorted(wanted - rows.keys()):
        yield f"{locale} is a shipped locale and has no row in languages.csv"
    for locale in sorted(rows.keys() - wanted):
        yield f"languages.csv: {locale} is not a shipped locale"
    for locale in sorted(wanted & rows.keys()):
        known = release.language_names.get(locale)
        if known is not None and known != rows[locale].language:
            yield f"languages.csv: {locale} is {known!r} in CLDR, not {rows[locale].language!r}"
    columns = Counter(column_of(locale) for locale in wanted)
    for column, count in sorted(columns.items()):
        if count > 1:
            yield f"two locales give the column {column}"


def _resolve(
    release: Release,
    maps: Sequence[_Map],
    drops: Mapping[tuple[str, str], _Drop],
    lookup: Lookup,
    problems: list[str],
) -> dict[tuple[str, str], tuple[str, ...]]:
    """The regions of every key of the source; the empty tuple is a key without a region."""
    universe = _universe(release)
    english = release.territories.get("en", {})
    english_sub = release.subdivisions.get("en", {})
    mapped: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in maps:
        if row.scope not in SCOPES:
            problems.append(f"maps.csv: {row.scope} is not a scope")
        elif row.key not in universe[row.scope]:
            problems.append(f"maps.csv: {row.scope} {row.key} is not a key of the source")
        elif lookup.region_type(row.id) is None:
            problems.append(f"maps.csv: {row.scope} {row.key}: {row.id} is not a region")
        else:
            mapped[row.scope, row.key].append(row.id)
    for scope, key in sorted(drops):
        if scope not in SCOPES:
            problems.append(f"drops.csv: {scope} is not a scope")
        elif key not in universe[scope]:
            problems.append(f"drops.csv: {scope} {key} is not a key of the source")
        elif (scope, key) in mapped:
            problems.append(f"{scope} {key} is in maps.csv and in drops.csv")
    resolved: dict[tuple[str, str], tuple[str, ...]] = {}
    for scope in SCOPES:
        for key in sorted(universe[scope]):
            if (scope, key) in mapped:
                resolved[scope, key] = tuple(mapped[scope, key])
            elif (scope, key) in drops:
                resolved[scope, key] = ()
            else:
                found = _candidate(scope, key)
                if found is not None and lookup.region_type(found[0]) == found[1]:
                    resolved[scope, key] = (found[0],)
                    continue
                name = (english if scope == TERRITORY else english_sub).get(key)
                shown = f" ({name})" if name else ""
                code = f" (its code says {found[0]})" if found else ""
                problems.append(
                    f"{scope} {key}{shown} has no region{code}: add it to maps.csv or drops.csv"
                )
    owners: dict[str, list[str]] = defaultdict(list)
    for (scope, key), ids in resolved.items():
        for rid in ids:
            owners[rid].append(f"{scope} {key}")
    for rid, keys in sorted(owners.items()):
        if len(keys) > 1:
            problems.append(f"{rid} has several keys: {', '.join(sorted(keys))}; drop all but one")
    return resolved


#
# THE SCHEMAS
#

_ID = {
    "name": "id",
    "dtype": "string",
    "nullable": False,
    "doc": ("A country, XX for the World, an M49 area, a continent or an ISO 3166-2 subdivision."),
}
_TERRITORY = ('overlap_basis = "listed"',)


def _render(comment: str, options: Sequence[str], columns: Iterable[Mapping[str, Any]]) -> str:
    """The text of a schema file. A JSON string is also a TOML basic string."""
    lines = ["# Generated by cldr/prepare.py from curated/languages.csv and CLDR: do not edit."]
    lines += [f"# {line}" for line in comment.splitlines()]
    lines += options
    for column in columns:
        lines += ["", "[[columns]]"]
        lines += (
            f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in column.items()
        )
    return "\n".join(lines) + "\n"


def _name_doc(locale: str, language: str, note: str | None) -> str:
    text = f"Name of the region in {language} ({locale})."
    if note:
        text += f" {note}"
    if locale != "en":
        text += " Most names of subdivisions are provisional in CLDR: not reviewed."
    return (
        text
        + " Missing where CLDR has no name in this locale. Source: CLDR territories, or subdivisions."
    )


def render_schemas(languages: Mapping[str, Language]) -> dict[str, str]:
    """The text of each schema file, by table; the columns are the rows of ``languages.csv``."""
    columns: list[Mapping[str, Any]] = [_ID]
    for locale in sorted(languages, key=str.lower):
        doc = _name_doc(locale, languages[locale].language, languages[locale].note)
        columns.append({"name": column_of(locale), "dtype": "string", "doc": doc})
    schemas = {
        NAMES: _render(
            "The name of each region in the locales of languages.csv, as the source writes it.\n"
            "The names of the subdivisions in languages other than English are provisional in CLDR,\n"
            "except the ones of England, Scotland and Wales. Date: the release of CLDR 49.",
            ('primary_key = ["id"]', *_TERRITORY),
            columns,
        )
    }
    status = (
        "the status official or de_facto_official in CLDR territoryInfo ({what}), as CLDR language"
        " codes (zh-Hant, not zh_Hant) separated by commas, the one with the largest share of the"
        " population first."
    )
    schemas[CURRENCY_LANGUAGES] = _render(
        "Currency and languages by region, from CLDR 49 as of its release date, 2026-10-21.",
        ('primary_key = ["id"]', *_TERRITORY),
        [
            _ID,
            {
                "name": "currency",
                "dtype": "string",
                "doc": (
                    "ISO 4217 code of the legal tender in use on 2026-10-21. With several, the"
                    " first in the order of CLDR; the others are in other_currencies. Funds and"
                    " the codes that CLDR marks as not tender (_tender false) are not a currency."
                    " Source: currencyData / region."
                ),
            },
            {
                "name": "other_currencies",
                "dtype": "string",
                "doc": (
                    "ISO 4217 codes of the other legal tenders in use on 2026-10-21, separated by"
                    " commas, in the order of CLDR. Source: currencyData / region."
                ),
            },
            {
                "name": "official_languages",
                "dtype": "string",
                "doc": (
                    "Languages with "
                    + status.format(what="whole country")
                    + " de_facto_official counts as official, so the United States and the"
                    " United Kingdom have English. Source: territoryInfo / languagePopulation."
                ),
            },
            {
                "name": "regional_languages",
                "dtype": "string",
                "doc": (
                    "Languages with the status official_regional in CLDR territoryInfo (official"
                    " in some regions only, such as rm in CH), as CLDR language codes separated"
                    " by commas, the one with the largest share of the population first."
                    " Source: territoryInfo / languagePopulation."
                ),
            },
        ],
    )
    return schemas


def _load_schemas(texts: Mapping[str, str]) -> dict[str, TableSchema]:
    with tempfile.TemporaryDirectory(prefix="mundi-cldr-schema-") as scratch:
        return {name: load_schema(path) for name, path in _write_texts(texts, Path(scratch))}


def _write_texts(texts: Mapping[str, str], folder: Path) -> list[tuple[str, Path]]:
    paths = [(name, folder / f"{name}.schema.toml") for name in sorted(texts)]
    for name, path in paths:
        path.write_text(texts[name], "utf-8")
    return paths


#
# DERIVING THE TABLES
#


def _frame(schema: TableSchema, rows: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
    """A frame with the exact schema dtypes (``_prov`` last) from row dicts."""
    listed = list(rows)
    return pd.DataFrame(
        {
            spec.name: pd.Series([row.get(spec.name) for row in listed], dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
            for spec in schema.storage_columns()
        }
    )


def _name(value: str, key: str) -> tuple[str | None, str | None]:
    """The name to ship and, when there is none, why: ``code`` or ``empty``.

    The source is NFC already; this makes it so. A name equal to the key (``BR``, ``brsp``,
    ``BR-SP``) is the code that CLDR falls back to, and is not a name. The mark of a repeated name
    is taken out.
    """
    text = _REPEATED.sub("", unicodedata.normalize("NFC", value))
    if not text.strip() or text in MISSING_MARKERS:
        return None, "empty"
    lower = key.casefold()
    if text.casefold() in (lower, f"{lower[:2]}-{lower[2:]}"):
        return None, "code"
    return text, None


def _names_rows(
    release: Release,
    resolved: Mapping[tuple[str, str], tuple[str, ...]],
    problems: list[str],
) -> tuple[dict[str, dict[str, Any]], list[Omission]]:
    rows: dict[str, dict[str, Any]] = {}
    omissions: list[Omission] = []
    sources = ((TERRITORY, release.territories), (SUBDIVISION, release.subdivisions))
    for scope, by_locale in sources:
        for locale in release.locales:
            for key, value in sorted(by_locale.get(locale, {}).items()):
                if "-alt-" in key:
                    continue
                name, why = _name(value, key)
                if name is None:
                    assert why is not None
                    omissions.append(Omission(scope, key, locale, why))
                    continue
                control = find_control_character(name)
                if control is not None:
                    problems.append(f"{locale} {scope} {key}: {name!r} has a {control}")
                    continue
                if name != name.strip():
                    problems.append(f"{locale} {scope} {key}: {name!r} has spaces at the ends")
                    continue
                for rid in resolved[scope, key]:
                    row = rows.setdefault(rid, {"id": rid, "_prov": _PROV_OF[scope]})
                    row[column_of(locale)] = name
    return rows, omissions


def _in_use(entry: CurrencyEntry) -> bool:
    """Legal tender on ``RELEASE_DATE``: ``_to`` is the first day it is not."""
    if not entry.tender:
        return False
    if entry.start is not None and entry.start > RELEASE_DATE:
        return False
    return entry.end is None or entry.end > RELEASE_DATE


def _facts_rows(
    release: Release, resolved: Mapping[tuple[str, str], tuple[str, ...]]
) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for key, entries in release.currencies.items():
        codes: list[str] = []
        for entry in entries:
            if _in_use(entry) and entry.code not in codes:
                codes.append(entry.code)
        if not codes:
            continue
        for rid in resolved[TERRITORY, key]:
            row = rows.setdefault(rid, {"id": rid, "_prov": PROV})
            row["currency"] = codes[0]
            if codes[1:]:
                row["other_currencies"] = ",".join(codes[1:])
    for key, entries in release.languages.items():
        ranked = sorted(entries, key=lambda entry: (-entry.percent, entry.language))
        official = [e.language for e in ranked if e.status in OFFICIAL]
        regional = [e.language for e in ranked if e.status == REGIONAL]
        for rid in resolved[TERRITORY, key]:
            if official or regional:
                row = rows.setdefault(rid, {"id": rid, "_prov": PROV})
                if official:
                    row["official_languages"] = ",".join(official)
                if regional:
                    row["regional_languages"] = ",".join(regional)
    return [rows[rid] for rid in sorted(rows)]


def _dropped_rows(
    release: Release,
    resolved: Mapping[tuple[str, str], tuple[str, ...]],
    drops: Mapping[tuple[str, str], _Drop],
) -> list[dict[str, Any]]:
    english = {
        TERRITORY: release.territories.get("en", {}),
        SUBDIVISION: release.subdivisions.get("en", {}),
    }
    rows: list[dict[str, Any]] = []
    for row, (scope, key) in enumerate(sorted(k for k, ids in resolved.items() if not ids), 1):
        name = english[scope].get(key)
        raw = f"scope={scope}; key={key}" + (f"; name_en={name}" if name else "")
        rows.append(
            {
                "source_id": _SOURCE_OF[scope],
                "row": row,
                "reason": drops[scope, key].reason,
                "raw": raw,
            }
        )
    return rows


def prepare(root: Path, release: Release, lookup: Lookup) -> Prepared:
    """The generated tables by committed name, ``_prov`` and ``_dropped`` included.

    Raises:
        PrepareError: one of the rules of the module is broken.
    """
    languages = read_languages(root)
    maps, drops = _read_maps(root), _read_drops(root)
    problems = list(_check_languages(release, languages))
    resolved = _resolve(release, maps, drops, lookup, problems)
    if problems:
        raise PrepareError(problems)
    names, omissions = _names_rows(release, resolved, problems)
    if problems:
        raise PrepareError(problems)

    schemas = _load_schemas(render_schemas(languages))
    tables = {
        NAMES: _frame(schemas[NAMES], (names[rid] for rid in sorted(names))),
        CURRENCY_LANGUAGES: _frame(schemas[CURRENCY_LANGUAGES], _facts_rows(release, resolved)),
        "_prov": _frame(
            PROV_SCHEMA,
            [
                {"prov": prov, "source_id": source, "ref": RELEASE_DATE, "method": "observed"}
                for prov, source in ((PROV, SOURCE), (PROV_COMMON, COMMON))
            ],
        ),
        "_dropped": _frame(DROPPED_SCHEMA, _dropped_rows(release, resolved, drops)),
    }
    return Prepared(tables, omissions)


#
# DRIVER
#


def write(root: Path, tables: Mapping[str, pd.DataFrame], target: Path) -> list[Path]:
    """Write ``schema/`` and ``data/`` in ``target``; return the paths, relative to it."""
    for folder in ("schema", "data"):
        (target / folder).mkdir(exist_ok=True)
    texts = render_schemas(read_languages(root))
    paths = dict(_write_texts(texts, target / "schema"))
    written = list(paths.values())
    for name in sorted(tables):
        schema = BOOKKEEPING.get(name) or load_schema(paths[name])
        written += codec.write_table(tables[name], schema, target / "data")
    return [path.relative_to(target) for path in written]


def stale(root: Path, tables: Mapping[str, pd.DataFrame]) -> list[str]:
    """The committed files that differ from a fresh write, are missing or are unexpected."""
    committed = {
        path.relative_to(root): path.read_bytes()
        for pattern in ("schema/*.schema.toml", "data/*.csv")
        for path in root.glob(pattern)
    }
    with tempfile.TemporaryDirectory(prefix="mundi-cldr-check-") as scratch:
        target = Path(scratch)
        fresh = {path: (target / path).read_bytes() for path in write(root, tables, target)}
    return sorted(
        path.as_posix()
        for path in committed.keys() | fresh.keys()
        if committed.get(path) != fresh.get(path)
    )


def coverage(release: Release, names: pd.DataFrame, lookup: Lookup) -> list[str]:
    """Lines with the regions that have a name, by locale: countries and subdivisions."""
    types = {rid: lookup.region_type(rid) for rid in names["id"]}
    countries = [rid for rid, kind in types.items() if kind == "country"]
    subdivisions = [rid for rid, kind in types.items() if kind == "subdivision"]
    indexed: Any = names.set_index("id")
    lines = [f"locale: countries (of {len(countries)}), subdivisions (of {len(subdivisions)})"]
    for locale in release.locales:
        column = indexed[column_of(locale)]
        lines.append(
            f"{locale}: {int(column.loc[countries].notna().sum())},"
            f" {int(column.loc[subdivisions].notna().sum())}"
        )
    return lines


def summary(prepared: Prepared) -> list[str]:
    """Lines that say what was left out, by reason and scope."""
    count = Counter((o.reason, o.scope) for o in prepared.omissions)
    lines = [f"left out ({reason}): {scope} {n}" for (reason, scope), n in sorted(count.items())]
    return lines or ["left out: nothing"]


def main(argv: Sequence[str] | None = None) -> int:
    """Run the step; the exit code is 0 when it succeeds (and, with ``--check``, is in sync)."""
    parser = argparse.ArgumentParser(description="Prepare the committed cldr schemas and tables.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if cldr/schema/ or cldr/data/ would change",
    )
    parser.add_argument("--coverage", action="store_true", help="print the coverage by locale")
    args = parser.parse_args(argv)
    try:
        entries = {entry.name: entry for entry in load_sources(ROOT / "sources.toml")}
        release = read_release(fetch(entries[SOURCE], PROVIDER), fetch(entries[COMMON], PROVIDER))
        lookup = MundiLookup()
        prepared = prepare(ROOT, release, lookup)
        if not args.check:
            write(ROOT, prepared.tables, ROOT)
        # After a write, only a file of a table that no longer exists is out of date.
        different = stale(ROOT, prepared.tables)
    except (PrepareError, SourceError, codec.CodecError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    if different:
        print(f"prepare: out of date: {different}", file=sys.stderr)
        return 1
    if args.check:
        print("prepare --check: cldr/schema/ and cldr/data/ are up to date")
        return 0
    for name in sorted(prepared.tables):
        print(f"{name}: {len(prepared.tables[name])} rows")
    print(*summary(prepared), sep="\n")
    if args.coverage:
        print(*coverage(release, prepared.tables[NAMES], lookup), sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
