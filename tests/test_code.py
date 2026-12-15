"""Tests for ``mundi._resolve.code`` (ADR 0010; spec REQ-36..REQ-47, REQ-57..REQ-60).

Three kinds of fixture: the real spine (built from ``packages/mundi-spine``), the real spine plus
a tiny ``dtb`` provider (``tests/fixtures/dtb_subset.csv``), and small synthetic spines for the
cases the real spine cannot show (a split former code, two countries with one name, a former
name). Every assertion is an equality on an exact output.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from mundi_build.schema import ColumnSpec
from mundi_build.writer import RelationSpec

from mundi import _providers, errors
from mundi._resolve import code
from mundi.errors import (
    AmbiguousRegion,
    LegacyIdError,
    ProviderNotInstalled,
    RegionLookupError,
    UnknownRegion,
    UntypedSegmentError,
)
from tests.fixtures.dtb import MUN6_EXCEPTIONS, build_spine, make_dtb, municipality_codes
from tests.fixtures.providers import make_provider
from tests.fixtures.reads import (
    RELATIONS,
    SPINE_VERSION,
    full_region_table,
    relation_table,
    typed_table,
)

DUAL = {
    "CN-HK": "HK",
    "CN-MO": "MO",
    "CN-TW": "TW",
    "FI-01": "AX",
    "FR-971": "GP",
    "FR-972": "MQ",
    "FR-973": "GF",
    "FR-974": "RE",
    "FR-976": "YT",
    "FR-BL": "BL",
    "FR-MF": "MF",
    "FR-NC": "NC",
    "FR-PF": "PF",
    "FR-PM": "PM",
    "FR-TF": "TF",
    "FR-WF": "WF",
    "NL-AW": "AW",
    "NL-CW": "CW",
    "NL-SX": "SX",
    "US-AS": "AS",
    "US-GU": "GU",
    "US-MP": "MP",
    "US-PR": "PR",
    "US-UM": "UM",
    "US-VI": "VI",
}
COMMON_NAMES = {
    "Russia": "RU",
    "Vietnam": "VN",
    "Turkey": "TR",
    "South Korea": "KR",
    "Iran": "IR",
    "Bolivia": "BO",
    "Syria": "SY",
    "Tanzania": "TZ",
    "Venezuela": "VE",
    "North Korea": "KP",
    "Laos": "LA",
    "Moldova": "MD",
    "Czech Republic": "CZ",
    "DR Congo": "CD",
    "Democratic Republic of the Congo": "CD",
    "Palestine": "PS",
    "Taiwan": "TW",
}


# --------------------------------------------------------------------- fixtures


@pytest.fixture(scope="session")
def spine_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_spine(tmp_path_factory.mktemp("spine"))


@pytest.fixture(scope="session")
def dtb_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    aliases = (("Bom Jesus do Piauí", "former_name", "BR-MUN:2201903"),)
    return make_dtb(tmp_path_factory.mktemp("dtb"), extra_aliases=aliases)


@pytest.fixture(autouse=True)
def _no_registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    yield
    _providers._set_registry(None)


@pytest.fixture
def spine(spine_file: Path) -> None:
    _providers._set_registry({"mundi": spine_file})


@pytest.fixture
def with_dtb(spine_file: Path, dtb_file: Path) -> None:
    _providers._set_registry({"mundi": spine_file, "dtb": dtb_file})


def outcome(query: str | int) -> tuple[str, Any]:
    """``("ok", id)`` or ``("error", class name)``, to compare two registries."""
    try:
        return ("ok", code(query))
    except RegionLookupError as exc:
        return ("error", type(exc).__name__)


# ------------------------------------------------------------------ error classes


def test_error_classes_are_lookup_errors() -> None:
    assert issubclass(RegionLookupError, LookupError)
    for cls in (
        UnknownRegion,
        AmbiguousRegion,
        UntypedSegmentError,
        ProviderNotInstalled,
        LegacyIdError,
    ):
        assert issubclass(cls, RegionLookupError)
    assert errors.RegionLookupError is RegionLookupError


def test_non_query_types_raise_type_error(spine: None) -> None:
    with pytest.raises(TypeError):
        code(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        code(True)
    with pytest.raises(TypeError):
        code(7.5)  # type: ignore[arg-type]


# ----------------------------------------------------------- AT-20, AT-21, AT-32


def test_codes_and_numeric_forms(spine: None) -> None:
    assert code("BR") == "BR"
    assert code("BRA") == "BR"
    assert code("076") == "BR"
    assert code("76") == "BR"
    assert code(76) == "BR"
    assert code("010") == "AQ"
    assert code(10) == "AQ"
    assert code("CSHH") == "CSHH"
    assert code("XK") == "XK"
    assert code("XX") == "XX"
    assert code("XAF") == "XAF"
    assert code("FR-ARA") == "FR-ARA"


def test_unknown_codes(spine: None) -> None:
    for query in ("CS", "EU", "AN", "an", "XYZ", "999", 999):
        with pytest.raises(UnknownRegion):
            code(query)
    with pytest.raises(UnknownRegion):
        code(1000)
    with pytest.raises(UnknownRegion):
        code(-1)
    with pytest.raises(UnknownRegion):
        code("")


def test_codes_are_case_insensitive(spine: None) -> None:
    assert code("br") == "BR"
    assert code("bra") == "BR"
    assert code("us-pr") == "PR"
    assert code("xx-m49:002") == "XX-M49:002"
    assert code("xeu") == "XEU"
    assert code("france/6ae") == "FR-6AE"
    assert code("chad") == "TD"


def test_bare_name_precedence_and_m49(spine: None) -> None:
    assert code("Africa") == "XAF"
    assert code("Antarctica") == "AQ"
    assert code("XAN") == "XAN"
    assert code("CONTINENT:Antarctica") == "XAN"
    assert code("continent:antarctica") == "XAN"
    assert code("M49:Africa") == "XX-M49:002"
    assert code("002") == "XX-M49:002"
    assert code(2) == "XX-M49:002"
    assert code("XX-M49:002") == "XX-M49:002"
    assert code("Micronesia") == "FM"
    assert code("M49:Micronesia") == "XX-M49:057"
    assert code("World") == "XX"
    assert code("001") == "XX"


def test_typed_head_errors(spine: None) -> None:
    with pytest.raises(UnknownRegion, match="needs a country first"):
        code("MUN:Brasília")
    with pytest.raises(UnknownRegion):
        code("Foo: Bar")
    with pytest.raises(UnknownRegion):
        code("M49:Narnia")


# --------------------------------------------------------------- names and aliases


def test_exact_names_and_ambiguity_with_subdivisions(spine: None) -> None:
    assert code("Niger") == "NE"
    assert code("Nigeria/Niger") == "NG-NI"
    assert code("Georgia") == "GE"
    assert code("United States/Georgia") == "US-GA"
    assert code("Luxembourg") == "LU"
    assert code("Belgium/Luxembourg") == "BE-WLX"
    with pytest.raises(UnknownRegion):
        code("Distrito Federal")


def test_common_names(spine: None) -> None:
    for name, expected in COMMON_NAMES.items():
        assert code(name) == expected, name


def test_name_matching_never_uses_substrings(spine: None) -> None:
    for query in ("Korea", "United", "Ira", "Republic", "Atlantis"):
        with pytest.raises(UnknownRegion):
            code(query)


def test_accent_blind_name_key_step(spine: None) -> None:
    assert code("Turkiye") == "TR"
    assert code("Brazil/Parana") == "BR-PR"
    assert code("Brazil/Paraná") == "BR-PR"
    assert code("Poland/Lodzkie") == "PL-10"


def test_former_codes(spine: None) -> None:
    assert code("IN-OR") == "IN-OD"
    assert code("IN-UT") == "IN-UK"
    assert code("IN-CT") == "IN-CG"
    assert code("IN-TG") == "IN-TS"
    assert code("ZA-GT") == "ZA-GP"
    assert code("ZA-NL") == "ZA-KZN"
    assert code("in-or") == "IN-OD"


def test_former_name_resolves_on_the_real_spine(spine: None) -> None:
    """AT-13: a pycountry 24.6.1 name that 26.2.16 renamed still resolves."""
    assert code("Russian Federation/Tjumenskaja oblast'") == "RU-TYU"


def test_real_spine_has_121_former_name_aliases(spine: None) -> None:
    """AT-36: the 121 subdivision renames between pycountry 24.6.1 and 26.2.16 (REQ-51)."""
    rows = _providers.query(
        "mundi", "SELECT COUNT(*) FROM _mundi_aliases WHERE kind = ?", ("former_name",)
    )
    assert rows == [(121,)]


def test_dual_entities(spine: None) -> None:
    for alias, canonical in DUAL.items():
        assert code(alias) == canonical, alias
        assert code(alias[:2] + "/" + alias[3:]) == canonical, alias
    assert code("PR") == "PR"
    assert code("US-PR") == "PR"
    assert code("US/PR") == "PR"
    assert code("United States/Puerto Rico") == "PR"
    assert code("PRI") == "PR"
    assert code("630") == "PR"
    assert code("CN/HK") == "HK"
    assert code("FI/01") == "AX"
    assert code("FR/971") == "GP"
    assert code("FR/NC") == "NC"
    assert code("France/New Caledonia") == "NC"


# ------------------------------------------------------------------------- paths


def test_untyped_segments_among_iso_descendants(spine: None) -> None:
    assert code("France/Ain") == "FR-01"
    assert code("France/Bas-Rhin") == "FR-67"
    assert code("France/6AE") == "FR-6AE"
    assert code("Brazil/PI") == "BR-PI"
    assert code("Brazil/são paulo") == "BR-SP"
    assert code("BRAZIL/SÃO PAULO") == "BR-SP"
    assert code("Japan/13") == "JP-13"
    assert code("Russian Federation/Moskva") == "RU-MOW"
    assert code("Russia/Moskva") == "RU-MOW"


def test_path_heads_are_restricted(spine: None) -> None:
    with pytest.raises(UnknownRegion, match="cannot start a path"):
        code("BR-SP/Campinas")
    with pytest.raises(UnknownRegion, match="cannot start a path"):
        code("CSHH/Foo")
    with pytest.raises(UnknownRegion):
        code("France//Ain")
    with pytest.raises(UnknownRegion):
        code("France/")


def test_legacy_f2_inputs(spine: None) -> None:
    """The 0.x inputs of the legacy breaker script, each with its pinned 1.0 answer."""
    with pytest.raises(UnknownRegion):
        code("Brazil/Brasilia")
    with pytest.raises(UnknownRegion):
        code("Brazil/Brasília")
    assert code("BRAZIL/SÃO PAULO") == "BR-SP"
    assert code("Brazil/São Paulo") == "BR-SP"
    for query in ("Brazil/35", "Brazil/3550308", "BR-355030", "Brazil/355030", "Brazil/5"):
        with pytest.raises(UnknownRegion):
            code(query)
    assert code("Japan/13") == "JP-13"
    for query in ("Korea", "United", "Ira", "an", "EU", "Russia/Mosk"):
        with pytest.raises(UnknownRegion):
            code(query)
    assert code("XK") == "XK"
    assert code("xeu") == "XEU"
    assert code("Democratic Republic of the Congo") == "CD"
    with pytest.raises(LegacyIdError):
        code("BR-SUS:3101")
    with pytest.raises(LegacyIdError):
        code("br-sus:3101")


def test_legacy_id_error_message_and_typed_segment(spine: None) -> None:
    with pytest.raises(LegacyIdError) as info:
        code("BR-SUS:3101")
    assert "0.x" in str(info.value)
    assert "SUS" in str(info.value)
    with pytest.raises(LegacyIdError):
        code("Brazil/SUS:Fixture")
    with pytest.raises(LookupError):
        code("BR-SUS:3101")


# ------------------------------------------------------------- spine-only providers


def test_spine_only_errors(spine: None) -> None:
    with pytest.raises(UnknownRegion):
        code("Atlantis")
    with pytest.raises(ProviderNotInstalled) as info:
        code("Brazil/MUN:Brasília")
    assert info.value.distribution == "mundi-data-ibge"
    assert "mundi-data-ibge" in str(info.value)
    with pytest.raises(ProviderNotInstalled) as info:
        code("BR-MUN:5300108")
    assert info.value.distribution == "mundi-data-ibge"
    with pytest.raises(ProviderNotInstalled) as info:
        code("Brazil/CIR:Fixture")
    assert info.value.distribution == "mundi-data-datasus"
    with pytest.raises(UnknownRegion, match="FOO is not registered"):
        code("Brazil/FOO:Bar")
    with pytest.raises(UnknownRegion, match="BR-ZZZ is not registered"):
        code("BR-ZZZ:1")


def test_untyped_segment_without_provider_is_unknown(spine: None) -> None:
    with pytest.raises(UnknownRegion) as info:
        code("Brazil/Brasília")
    assert type(info.value) is UnknownRegion
    message = str(info.value)
    assert "typed segment" in message
    assert "SYSTEM:name" in message
    assert "mundi-data-ibge" in message
    assert "MUN" in message


def test_untyped_segment_hint_names_no_package_of_a_country_without_systems(spine: None) -> None:
    with pytest.raises(UnknownRegion, match="typed segment") as info:
        code("France/Atlantis")
    assert "mundi-data" not in str(info.value)


# --------------------------------------------------------------------- with dtb


def test_dtb_typed_segments(with_dtb: None) -> None:
    """AT-1."""
    assert code("Brazil/MUN:Brasília") == "BR-MUN:5300108"
    assert code("Brazil/DF/MUN:Brasília") == "BR-MUN:5300108"
    assert code("Brazil/df/mun:Brasília") == "BR-MUN:5300108"
    assert code("br-mun:5300108") == "BR-MUN:5300108"
    assert code("Brazil/DIST:Brasília") == "BR-DIST:530010805"
    assert code("Brazil/DF/MUN:Brasília/DIST:Brasília") == "BR-DIST:530010805"


def test_dtb_untyped_segment_hint(with_dtb: None) -> None:
    """AT-2: the hint lists the systems with a region valid today, not the retired ``MICRO``."""
    with pytest.raises(UntypedSegmentError) as info:
        code("Brazil/Brasília")
    assert type(info.value) is UntypedSegmentError
    assert info.value.systems == ["DIST", "MUN"]
    assert "MUN" in str(info.value)
    assert "DIST" in str(info.value)
    assert "MICRO" not in str(info.value)
    with pytest.raises(UntypedSegmentError) as info:
        code("Brazil/Brasilia")
    assert info.value.systems == ["DIST", "MUN"]
    with pytest.raises(UnknownRegion) as unknown:
        code("Brazil/Atlantis")
    assert type(unknown.value) is UnknownRegion


def test_dtb_ambiguous_names(with_dtb: None) -> None:
    """AT-3."""
    with pytest.raises(AmbiguousRegion) as info:
        code("Brazil/MUN:Bom Jesus")
    assert info.value.candidates == [
        "BR-MUN:2201903",
        "BR-MUN:2401701",
        "BR-MUN:2502201",
        "BR-MUN:4202537",
        "BR-MUN:4302303",
    ]
    assert code("Brazil/PI/MUN:Bom Jesus") == "BR-MUN:2201903"
    assert code("Brazil/PI/MUN:Bom Jesus/DIST:Bom Jesus") == "BR-DIST:220190305"


def test_dtb_districts(with_dtb: None) -> None:
    """AT-4."""
    with pytest.raises(AmbiguousRegion) as info:
        code("Brazil/SP/DIST:Campo Grande")
    assert info.value.candidates == ["BR-DIST:350950235", "BR-DIST:355030816"]
    assert code("Brazil/SP/MUN:São Paulo/DIST:Campo Grande") == "BR-DIST:355030816"
    assert code("Brazil/SP/MUN:Campinas/DIST:Campo Grande") == "BR-DIST:350950235"


def test_dtb_untyped_segment_below_a_typed_one(with_dtb: None) -> None:
    """AT-5."""
    for query in ("Brazil/SP/São Paulo/DIST:Campo Grande", "Brazil/PI/Bom Jesus"):
        with pytest.raises(UntypedSegmentError) as info:
            code(query)
        assert "MUN" in info.value.systems
    with pytest.raises(UntypedSegmentError) as info:
        code("Brazil/SP/São Paulo/DIST:Campo Grande")
    assert info.value.systems == ["MUN"]
    with pytest.raises(UntypedSegmentError) as info:
        code("Brazil/PI/Bom Jesus")
    assert info.value.systems == ["DIST", "MUN"]


def test_dtb_ids_and_alternate_codes(with_dtb: None) -> None:
    """AT-15 and AT-38."""
    assert code("BR-MICRO:53001") == "BR-MICRO:53001"
    assert code("BR-RGI:530001") == "BR-RGI:530001"
    assert code("BR-MUN6:530010") == "BR-MUN:5300108"
    assert code("BR-RGI:110001") == "BR-RGI:110001"
    assert code("BR-MUN6:110001") == "BR-MUN:1100015"
    assert code("BR-MESO:5301") == "BR-MESO:5301"
    assert code("BR-RGINT:5301") == "BR-RGINT:5301"
    for query in ("BR-110001", "BR-5300108"):
        with pytest.raises(UnknownRegion):
            code(query)
    for municipality in MUN6_EXCEPTIONS:
        assert municipality in municipality_codes()
        assert code("BR-MUN6:" + municipality[:6]) == "BR-MUN:" + municipality
    assert len(municipality_codes()) == 20


def test_dtb_registered_system_without_the_region(with_dtb: None) -> None:
    with pytest.raises(UnknownRegion, match="BR-MUN is registered"):
        code("BR-MUN:9999999")
    with pytest.raises(UnknownRegion):
        code("Brazil/MUN:Atlantis")


def test_dtb_partitions_other_than_default(with_dtb: None) -> None:
    """A typed segment resolves through any partition in which its system is a child (REQ-39)."""
    assert code("Brazil/DF/RGI:Distrito Federal") == "BR-RGI:530001"
    assert code("Brazil/RGINT:Porto Velho") == "BR-RGINT:1101"
    assert code("Brazil/RO/RGINT:Porto Velho/RGI:Porto Velho") == "BR-RGI:110001"
    assert code("Brazil/RGI:Porto Velho") == "BR-RGI:110001"
    # retired regions are reachable by id, never by name
    assert code("BR-MICRO:53001") == "BR-MICRO:53001"
    with pytest.raises(UnknownRegion):
        code("Brazil/MICRO:Brasília")
    with pytest.raises(UnknownRegion):
        code("Brazil/DF/MESO:Distrito Federal")


def test_dtb_name_clashes(with_dtb: None) -> None:
    """Exact beats the accent-blind key; the key finds the rest (ported from the 0.x scripts)."""
    assert code("Brazil/MUN:Paraná") == "BR-MUN:2408607"
    assert code("Brazil/MUN:Paranã") == "BR-MUN:1716208"
    assert code("Brazil/MUN:paraná") == "BR-MUN:2408607"
    with pytest.raises(AmbiguousRegion) as info:
        code("Brazil/MUN:Parana")
    assert info.value.candidates == ["BR-MUN:1716208", "BR-MUN:2408607"]
    assert code("Brazil/TO/MUN:Parana") == "BR-MUN:1716208"
    assert code("Brazil/MUN:Sao Paulo") == "BR-MUN:3550308"


def test_dtb_former_name_alias(with_dtb: None) -> None:
    assert code("Brazil/MUN:Bom Jesus do Piauí") == "BR-MUN:2201903"
    assert code("Brazil/PI/MUN:bom jesus do piauí") == "BR-MUN:2201903"


def test_installing_dtb_changes_no_untyped_answer(spine_file: Path, dtb_file: Path) -> None:
    queries: Sequence[str | int] = [
        "Africa",
        "Antarctica",
        "Niger",
        "Georgia",
        "Luxembourg",
        "Russia",
        "Micronesia",
        "M49:Africa",
        "CONTINENT:Antarctica",
        "Brazil",
        "Brazil/SP",
        "Brazil/São Paulo",
        "Brazil/Paraná",
        "Brazil/Parana",
        "Brazil/DF",
        "Brazil/Distrito Federal",
        "Brazil/Brasília",
        "Brazil/Bom Jesus",
        "Brazil/Campinas",
        "Brazil/MUN6:530010",
        "France/Ain",
        "Nigeria/Niger",
        "United States/Georgia",
        "Belgium/Luxembourg",
        "US/PR",
        "BR-MUN6:530010",
        "BR-SP",
        "br",
        76,
        "Atlantis",
    ]
    _providers._set_registry({"mundi": spine_file})
    alone = {q: outcome(q) for q in queries}
    _providers._set_registry({"mundi": spine_file, "dtb": dtb_file})
    both = {q: outcome(q) for q in queries}
    changed = {q: (alone[q], both[q]) for q in queries if alone[q] != both[q]}
    assert changed == {
        "Brazil/Brasília": (("error", "UnknownRegion"), ("error", "UntypedSegmentError")),
        "Brazil/Bom Jesus": (("error", "UnknownRegion"), ("error", "UntypedSegmentError")),
        "Brazil/Campinas": (("error", "UnknownRegion"), ("error", "UntypedSegmentError")),
        "Brazil/MUN6:530010": (("error", "ProviderNotInstalled"), ("error", "UnknownRegion")),
        "BR-MUN6:530010": (("error", "ProviderNotInstalled"), ("ok", "BR-MUN:5300108")),
    }
    assert both["Brazil/Paraná"] == ("ok", "BR-PR")
    assert both["Brazil/São Paulo"] == ("ok", "BR-SP")
    assert both["Brazil/Distrito Federal"] == ("ok", "BR-DF")
    assert both["Brazil/Parana"] == ("ok", "BR-PR")
    assert all(alone[q] == both[q] for q in queries if alone[q][0] == "ok" and "MUN6" not in str(q))


def test_name_index_follows_the_snapshot(spine_file: Path, dtb_file: Path) -> None:
    _providers._set_registry({"mundi": spine_file, "dtb": dtb_file})
    assert code("Brazil/MUN:Brasília") == "BR-MUN:5300108"
    _providers._set_registry({"mundi": spine_file})
    with pytest.raises(ProviderNotInstalled):
        code("Brazil/MUN:Brasília")
    _providers._set_registry({"mundi": spine_file, "dtb": dtb_file})
    assert code("Brazil/MUN:Brasília") == "BR-MUN:5300108"
    _providers.close()
    assert code("Brazil/MUN:Brasília") == "BR-MUN:5300108"


def test_disabled_provider_is_reported_as_not_usable(
    tmp_path: Path, spine_file: Path, dtb_file: Path
) -> None:
    clash = make_provider(
        tmp_path,
        "dtbclone",
        data_version=SPINE_VERSION,
        namespaces=("BR-MUN",),
    )
    _providers._set_registry({"mundi": spine_file, "dtb": dtb_file, "dtbclone": clash})
    with pytest.raises(ProviderNotInstalled) as info:
        code("Brazil/MUN:Brasília")
    assert info.value.distribution == "mundi-data-ibge"
    assert "disabled" in str(info.value)


# ------------------------------------------------------------ synthetic spines

# id, name, type, parent, country, admin_level, short, long, numeric, valid_from, valid_to
SYNTHETIC: Sequence[tuple[Any, ...]] = (
    ("XX", "World", "world", None, None, None, None, None, "001", None, None),
    ("XEU", "Europe", "continent", "XX", None, None, None, None, None, None, None),
    ("BR", "Brazil", "country", "XX", "BR", 0, "BR", "BRA", "076", None, None),
    ("PL", "Poland", "country", "XX", "PL", 0, "PL", "POL", "616", None, None),
    ("RU", "Russian Federation", "country", "XX", "RU", 0, "RU", "RUS", "643", None, None),
    ("ZA", "South Africa", "country", "XX", "ZA", 0, "ZA", "ZAF", "710", None, None),
    ("FR", "France", "country", "XX", "FR", 0, "FR", "FRA", "250", None, None),
    ("FA", "Fixtureland", "country", "XX", "FA", 0, "FA", "FXA", "901", None, None),
    ("FB", "Fixtureland", "country", "XX", "FB", 0, "FB", "FXB", "902", None, None),
    ("FC", "Europe", "country", "XX", "FC", 0, "FC", "FXC", "903", None, None),
    ("BR-PX", "Paraná", "subdivision", "BR", "BR", 1, "PX", None, None, None, None),
    ("BR-PY", "Paranã", "subdivision", "BR", "BR", 1, "PY", None, None, None, None),
    ("PL-LD", "Łódź", "subdivision", "PL", "PL", 1, "LD", None, None, None, None),
    ("RU-TYU", "Tyumenskaya oblast'", "subdivision", "RU", "RU", 1, "TYU", None, None, None, None),
    ("ZA-GP", "Gauteng", "subdivision", "ZA", "ZA", 1, "GP", None, None, None, None),
    ("ZA-NW", "North-West", "subdivision", "ZA", "ZA", 1, "NW", None, None, None, None),
    ("FR-ZZ", "Retired", "subdivision", "FR", "FR", 1, "ZZ", None, None, None, "2020-01-01"),
    ("FR-GES", "Grand Est", "subdivision", "FR", "FR", 1, "GES", None, None, None, None),
    ("FR-IDF", "Ile-de-France", "subdivision", "FR", "FR", 1, "IDF", None, None, None, None),
)  # fmt: skip
SYNTHETIC_ALIASES = (
    ("ZA-ZZ", "former_code", "ZA-GP"),
    ("ZA-ZZ", "former_code", "ZA-NW"),
    ("FR-ZZ", "successor", "FR-GES"),
    ("FR-ZZ", "successor", "FR-IDF"),
    ("Tjumenskaja oblast'", "former_name", "RU-TYU"),
    ("Russia", "common_name", "RU"),
    ("Fixture", "common_name", "FA"),
    ("Fixture", "common_name", "FB"),
    ("Old Poland", "former_name", "PL"),
)


@pytest.fixture
def synthetic(tmp_path: Path) -> None:
    rows = [(*r[:10], dt.date.fromisoformat(r[10]) if r[10] else None) for r in SYNTHETIC]
    edges = [(r[0], r[3], "default") for r in SYNTHETIC if r[3] is not None]
    path = make_provider(
        tmp_path,
        "mundi",
        data_version=SPINE_VERSION,
        namespaces=("XX-M49",),
        tables=[full_region_table(rows), relation_table(edges)],
        relations=RELATIONS,
        aliases=SYNTHETIC_ALIASES,
        reserved_tags=("SUS",),
    )
    _providers._set_registry({"mundi": path})


def test_two_countries_with_one_name_raise(synthetic: None) -> None:
    with pytest.raises(AmbiguousRegion) as info:
        code("Fixtureland")
    assert info.value.candidates == ["FA", "FB"]


def test_two_countries_with_one_common_name_raise(synthetic: None) -> None:
    with pytest.raises(AmbiguousRegion) as info:
        code("Fixture")
    assert info.value.candidates == ["FA", "FB"]


def test_country_beats_continent_of_the_same_name(synthetic: None) -> None:
    assert code("Europe") == "FC"
    assert code("CONTINENT:Europe") == "XEU"
    assert code("XEU") == "XEU"


def test_split_former_code_raises_with_the_candidates(synthetic: None) -> None:
    with pytest.raises(AmbiguousRegion) as info:
        code("ZA-ZZ")
    assert info.value.candidates == ["ZA-GP", "ZA-NW"]
    with pytest.raises(AmbiguousRegion):
        code("za-zz")


def test_successor_is_never_followed(synthetic: None) -> None:
    assert code("FR-ZZ") == "FR-ZZ"
    with pytest.raises(UnknownRegion):
        code("France/Retired")  # names and untyped paths never return a retired region


def test_former_name_alias_resolves_as_a_name(synthetic: None) -> None:
    assert code("Russian Federation/Tjumenskaja oblast'") == "RU-TYU"
    assert code("Russia/Tjumenskaja oblast'") == "RU-TYU"
    assert code("Russian Federation/Tyumenskaya oblast'") == "RU-TYU"
    assert code("Old Poland") == "PL"


def test_exact_name_beats_the_accent_blind_key(synthetic: None) -> None:
    assert code("Brazil/Paraná") == "BR-PX"
    assert code("Brazil/Paranã") == "BR-PY"
    assert code("brazil/PARANÃ") == "BR-PY"
    with pytest.raises(AmbiguousRegion) as info:
        code("Brazil/Parana")
    assert info.value.candidates == ["BR-PX", "BR-PY"]


def test_transliteration_table(synthetic: None) -> None:
    assert code("Poland/Łódź") == "PL-LD"
    assert code("Poland/Lodz") == "PL-LD"
    assert code("poland/lodz") == "PL-LD"
    with pytest.raises(UnknownRegion):
        code("Brazil/Lodz")


def test_reserved_tags_come_from_the_spine(synthetic: None) -> None:
    with pytest.raises(LegacyIdError):
        code("BR-SUS:1")
    with pytest.raises(LegacyIdError):
        code("Brazil/sus:Fixture")


def test_typed_segment_through_the_cir_partition(tmp_path: Path, spine_file: Path) -> None:
    """AT-27: a CIR is a child of its state in a partition of its own."""
    region = typed_table(
        "region",
        (ColumnSpec("id", "string", nullable=False), ColumnSpec("name", "string", nullable=False)),
        {"id": ["BR-CIR:23001"], "name": ["Fixture Norte"]},
    )
    susterr = make_provider(
        tmp_path,
        "susterr",
        data_version=SPINE_VERSION,
        namespaces=("BR-CIR",),
        refs=["BR-CE"],
        tables=[region, relation_table([("BR-CIR:23001", "BR-CE", "cir")])],
        relations=[RelationSpec("cir", "partition", "susterr", "CIR under its state.")],
    )
    _providers._set_registry({"mundi": spine_file, "susterr": susterr})
    assert code("Brazil/CE/CIR:Fixture Norte") == "BR-CIR:23001"
    assert code("Brazil/CIR:Fixture Norte") == "BR-CIR:23001"
    assert code("BR-CIR:23001") == "BR-CIR:23001"
    with pytest.raises(UnknownRegion):
        code("Brazil/SP/CIR:Fixture Norte")
    with pytest.raises(ProviderNotInstalled) as info:
        code("Brazil/MACSUS:Fixture")
    assert info.value.distribution == "mundi-data-datasus"
