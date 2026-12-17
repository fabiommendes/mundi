"""The committed wup data, built against the real spine and read through the core (RFC on the cities).

The known values were read off the pinned gzip of the World Urbanization Prospects 2025 with a
separate script (pandas on the raw text), not copied from the committed tables. The source is
not available here, so these constants are the check. They are compared exactly: population is
the ``Pop`` of the source, in thousands, times 1000.
"""

import sqlite3
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import mundi
from mundi import _providers, _select
from mundi.errors import OverlayAggregationError

ROOT = Path(__file__).resolve().parent.parent
BUDGET = 10_000_000
JAKARTA, SAO_PAULO, TOKYO = "XX-WUP:5590", "XX-WUP:7303", "XX-WUP:6030"

# id, year, population in persons, area in km2
VALUES = [
    (JAKARTA, 2025, 41_913_860, 4883.0),
    (JAKARTA, 1975, 11_696_369, 2114.0),
    (JAKARTA, 2050, 51_784_216, 5860.0),
    (SAO_PAULO, 2025, 18_949_790, 2044.0),
    (SAO_PAULO, 2050, 18_217_300, 2069.0),
    (TOKYO, 2025, 33_412_512, 5148.0),
    (TOKYO, 1975, 24_281_618, 4594.0),
    ("XX-WUP:5439", 2025, 17_734_212, None),
    ("XX-WUP:165", 2025, 4_963_998, None),
    ("XX-WUP:59", 2025, 156_021, None),
    ("XX-WUP:5833", 2025, 1_521_148, None),
]
CURRENT = {
    JAKARTA: (8583.63, 1162.152, -6.32413937217468, 106.818948660662, True, "high"),
    SAO_PAULO: (9270.93, 678.019, -23.5760930543988, -46.5991373067535, False, "high"),
    TOKYO: (6490.39, 1521.187, 35.6669541662186, 139.654304189319, True, "high"),
}
PER_YEAR = {
    1975: 5713, 1980: 6297, 1985: 6878, 1990: 7483, 1995: 8306, 2000: 9054, 2005: 9726,
    2010: 10421, 2015: 11048, 2020: 11431, 2025: 12138, 2030: 12849, 2035: 13553, 2040: 14226,
    2045: 14838, 2050: 15445,
}  # fmt: skip
"""Cities with a row, by year of the steps of five."""
CITIES = {
    "BR": 384, "US": 444, "CN": 2460, "IN": 2748, "RS": 20, "LU": 2, "SG": 2,
    "GF": 2, "GP": 1, "MQ": 1, "RE": 4, "YT": 3, "HK": 6, "MO": 1, "TW": 27, "XK": 8,
}  # fmt: skip
"""Cities of a country, from the source."""
FIRST_ONLY_AFTER_2025 = "XX-WUP:12141"
"""Ewa Beach, US: its first year is 2030."""


@pytest.fixture(scope="module")
def world(built: tuple[Path, Path, list[str]], built_wup: tuple[Path, list[str]]) -> Iterator[None]:
    """The core sees the real spine and the built wup file, and nothing else."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
        _providers._set_registry({"mundi": built[0], "wup": built_wup[0]})  # pyright: ignore[reportPrivateUsage]
        yield
        _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


@pytest.fixture(scope="module")
def cities(world: None) -> mundi.RegionSet:
    return mundi.regions(type="city")


@pytest.mark.parametrize(("rid", "year", "population", "area"), VALUES)
def test_known_values(
    world: None, rid: str, year: int, population: int, area: float | None
) -> None:
    got: Any = mundi.select(["wup.population", "wup.area"], [rid], year=year)
    assert got["wup.population"].tolist() == [population]
    if area is not None:
        assert got["wup.area"].tolist() == [area]


def test_the_population_is_an_exact_integer_of_persons(world: None) -> None:
    got = mundi.select(["wup.population"], [JAKARTA])
    assert got["wup.population"].dtype == "Int64"
    assert got.loc[JAKARTA, "wup.population"] == 41_913_860


@pytest.mark.parametrize(("rid", "values"), CURRENT.items())
def test_the_region_universe_of_2025(world: None, rid: str, values: tuple[Any, ...]) -> None:
    names = ["density", "built_up_area", "latitude", "longitude", "is_capital"]
    got: Any = mundi.select([f"wup.{n}" for n in (*names, "population_plausibility")], [rid])
    assert got.iloc[0].tolist() == list(values)


def test_identity(cities: mundi.RegionSet) -> None:
    assert len(cities) == 16_828
    sao_paulo = mundi.region(SAO_PAULO)
    assert (sao_paulo.name, sao_paulo.type, sao_paulo.country_id) == ("São Paulo", "city", "BR")
    assert sao_paulo.admin_level is None and sao_paulo.parent is None
    assert mundi.code(SAO_PAULO) == SAO_PAULO


def test_every_city_has_a_current_country(world: None, wup_file: Path) -> None:
    with sqlite3.connect(wup_file) as db:
        countries = {c for (c,) in db.execute("SELECT DISTINCT country_id FROM region")}
        edges = db.execute("SELECT count(*), count(DISTINCT child) FROM region_m2m").fetchone()
    assert len(countries) == 194
    assert edges == (16_828, 16_828)
    for country in countries:
        found = mundi.region(country)
        assert found.type == "country" and found.valid_to is None, country


@pytest.mark.parametrize(("country", "count"), CITIES.items())
def test_cities_by_country(world: None, country: str, count: int) -> None:
    assert len(mundi.regions(country=country, type="city")) == count


def test_the_territories_the_source_lists_apart(world: None) -> None:
    """Hong Kong, Macao, Taiwan, Kosovo and the French overseas departments have their own rows."""
    for country in ("HK", "MO", "TW", "XK", "GF", "GP", "MQ", "RE", "YT"):
        cities = mundi.regions(country=country, type="city")
        assert len(cities) > 0
        assert {mundi.region(i).country_id for i in cities.ids} == {country}
    assert not mundi.regions(country="CN", type="city") & mundi.regions(country="TW", type="city")


def test_names_that_repeat_stay_apart(world: None) -> None:
    found = mundi.regions(country="BR", type="city")
    names = [mundi.region(i).name for i in found.ids]
    assert names.count("Campo Grande") == 2


def test_the_alias_of_a_capital_is_not_in_the_name(world: None) -> None:
    assert mundi.region(TOKYO).name == "Tōkyō"
    assert mundi.region("XX-WUP:5439").name == "Ciudad de México"
    assert mundi.region("XX-WUP:21275").name == "Frankfurt (Oder)"
    assert mundi.region("XX-WUP:5309").name == "Halle (Saale)"
    assert mundi.search("Tokyo", types="city")["id"].tolist()[0] == TOKYO
    assert mundi.search("Mexico City", types="city")["id"].tolist()[0] == "XX-WUP:5439"


def test_a_city_is_found_by_country_and_name(world: None) -> None:
    found = mundi.search("São Paulo", country="BR", types="city")
    assert found["id"].tolist()[0] == SAO_PAULO and found["score"].tolist()[0] == 1.0


def test_coverage_by_year(world: None, wup_file: Path) -> None:
    with sqlite3.connect(wup_file) as db:
        years = dict(db.execute("SELECT year, count(*) FROM series GROUP BY year"))
        (rows,) = db.execute("SELECT count(*) FROM series").fetchone()
        (current,) = db.execute("SELECT count(*) FROM current").fetchone()
        (cities,) = db.execute("SELECT count(DISTINCT id) FROM series").fetchone()
    assert years == PER_YEAR
    assert rows == 169_406 and current == 12_138 and cities == 16_828


def test_a_city_that_only_exists_in_a_projection(world: None) -> None:
    rid = FIRST_ONLY_AFTER_2025
    assert mundi.select(["wup.population"], [rid])["wup.population"].isna().tolist() == [True]
    got = mundi.select(["wup.population"], [rid], year=[2025, 2030, 2050])["wup.population"]
    assert got.isna().tolist() == [True, False, False]
    assert got.loc[(rid, 2030)] == 50_861


def test_every_city_has_at_least_50000_people(world: None, wup_file: Path) -> None:
    with sqlite3.connect(wup_file) as db:
        assert db.execute("SELECT min(population), min(area) FROM series").fetchone()[0] >= 50_000
        assert db.execute("SELECT count(*) FROM series WHERE population IS NULL").fetchone() == (0,)


def test_the_series_follows_the_current_table(world: None, wup_file: Path) -> None:
    with sqlite3.connect(wup_file) as db:
        different = db.execute(
            "SELECT count(*) FROM current c JOIN series s ON s.id = c.id AND s.year = 2025 "
            "WHERE c.population != s.population OR c.area != s.area"
        ).fetchone()
        (capitals,) = db.execute("SELECT count(*) FROM current WHERE is_capital").fetchone()
        levels = dict(
            db.execute("SELECT population_plausibility, count(*) FROM current GROUP BY 1")
        )
    assert different == (0,)
    assert capitals == 199
    assert levels == {"high": 5051, "moderate": 5500, "low": 1587}


def test_estimates_up_to_2025_and_projections_after(world: None) -> None:
    years = list(range(1975, 2051, 5))
    prov: Any = mundi.provenance("wup.population", [JAKARTA], year=years)
    assert prov["method"].tolist() == ["estimated"] * 11 + ["projected"] * 5
    assert prov["source_id"].unique().tolist() == ["wup-2025"]
    assert [ref.strftime("%Y-%m-%d") for ref in prov["ref"]] == [f"{y}-07-01" for y in years]
    area: Any = mundi.provenance("wup.area", [JAKARTA], year=[2025, 2030])
    assert area["method"].tolist() == ["estimated", "projected"]


def test_the_most_recent_values_are_of_2025(world: None) -> None:
    prov: Any = mundi.provenance("wup.density", [JAKARTA])
    assert (prov.loc[JAKARTA, "method"], str(prov.loc[JAKARTA, "ref"])[:10]) == (
        "estimated",
        "2025-07-01",
    )


def test_the_license_is_in_the_provenance(world: None) -> None:
    prov: Any = mundi.provenance("wup.population", [JAKARTA])
    assert prov.loc[JAKARTA, "license"] == "CC BY 3.0 IGO"
    assert "World Urbanization Prospects 2025" in prov.loc[JAKARTA, "attribution"]


#
# AGGREGATE
#


def test_the_cities_of_a_country_are_not_summed_as_the_country(world: None) -> None:
    """Over the overlay, a sum is refused: the cities are not the country."""
    children = mundi.region("BR").children(relation="wup_country")
    assert len(children) == 384
    with pytest.raises(OverlayAggregationError):
        children.aggregate("wup.population")
    with pytest.raises(OverlayAggregationError):
        children.aggregate("wup.population", skipna=True)


def test_a_sum_over_the_cities_of_a_country_is_not_complete_without_asking(world: None) -> None:
    """Some cities have no value in 2025, so the sum is missing unless ``skipna=True``."""
    brazil = mundi.regions(country="BR", type="city")
    assert brazil.aggregate("wup.population") is None
    assert brazil.aggregate("wup.population", skipna=True) == 115_234_495


def test_the_country_and_its_cities_have_no_common_sum(world: None) -> None:
    """The country has no value in ``wup``, so it adds nothing to the cities."""
    both = mundi.regions(["BR", JAKARTA, SAO_PAULO])
    assert both.aggregate("wup.population") is None
    assert both.aggregate("wup.population", skipna=True) == 18_949_790 + 41_913_860


def test_the_set_of_a_country_holds_its_cities_and_cannot_be_summed(world: None) -> None:
    everything = mundi.regions(country="BR")
    assert len(everything) == 1 + 27 + 384
    with pytest.raises(OverlayAggregationError):
        everything.aggregate("wup.population", skipna=True)


#
# THE FILES
#


def test_the_relation_is_an_overlay(world: None) -> None:
    assert _select.relation_kind("wup_country") == "overlay"
    assert mundi.region(JAKARTA).country_id == "ID"


def test_the_code_system_is_declared(wup_file: Path) -> None:
    with sqlite3.connect(wup_file) as db:
        row = db.execute(
            "SELECT scope, system, shape_class, min_len, max_len, region_type, admin_level "
            "FROM _mundi_namespaces"
        ).fetchone()
    assert row == ("XX", "WUP", "digits", 1, 5, "city", None)


def test_every_csv_is_under_the_budget() -> None:
    sizes = {p.name: p.stat().st_size for p in (ROOT / "wup" / "data").glob("*.csv")}
    assert max(sizes.values()) < BUDGET, sizes


def test_the_source_is_pinned() -> None:
    entries = tomllib.loads((ROOT / "wup" / "sources.toml").read_text("utf-8"))["source"]
    (entry,) = entries
    assert entry["sha256"] == "e9c9b41e374d776a9983e39bab54755405cecc263134db68ee706049294cd114"
    assert entry["license"] == "CC BY 3.0 IGO" and entry["kind"] == "http"
    assert entry["url"].startswith("https://population.un.org/wup/")


def test_the_attribution_names_the_edition() -> None:
    notice = " ".join((ROOT / "NOTICE").read_text("utf-8").split())
    assert "World Urbanization Prospects 2025" in notice and "CC BY 3.0 IGO" in notice
    assert "Modified by mundi" in notice


def test_verify(world: None) -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "wup"]
    assert row.disabled_reason is None


def test_the_build_has_no_warning(built_wup: tuple[Path, list[str]]) -> None:
    assert built_wup[1] == []
