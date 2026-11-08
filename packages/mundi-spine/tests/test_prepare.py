"""``build/prepare.py`` on a fixture upstream: a tiny world with the interesting cases.

The fixture has France (a European collectivity between regions and departments), a dual
(``US-PR``), a composite (``NO-21`` and ``SJ``), Serbia with Kosovo-Metohija and overrides,
Antarctica, M49 areas, withdrawn countries and a former code. The real upstream is
exercised by ``test_real_upstream_is_up_to_date`` when pycountry and the cached M49 table
are available (it never downloads).
"""

import shutil
import subprocess
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest
from mundi_build import codec
from mundi_build.schema import load_schema

SPINE = Path(__file__).resolve().parent.parent
ONE = {"_prov": 2}
VOCAB = {
    "Metropolitan region": "metropolitan_region",
    "European collectivity": "european_collectivity",
    "Metropolitan department": "metropolitan_department",
    "Outlying area": "outlying_area",
    "State": "state",
    "City": "city",
    "Autonomous province": "autonomous_province",
    "District": "district",
    "Arctic region": "arctic_region",
}
CONTINENT_NAMES = {
    "XAF": "Africa",
    "XAN": "Antarctica",
    "XAS": "Asia",
    "XEU": "Europe",
    "XNA": "North America",
    "XOC": "Oceania",
    "XSA": "South America",
}


class Fixture:
    """A mini spine project in ``root`` and the matching upstream."""

    def __init__(self, prepare: ModuleType, root: Path) -> None:
        self.p = prepare
        self.root = root
        for name in ("schema", "build/curated"):
            shutil.copytree(SPINE / name, root / name)
        (root / "data").mkdir()
        for name in ("relations", "code_systems", "reserved_tags"):
            shutil.copy(SPINE / "data" / f"{name}.csv", root / "data")
        shutil.copy(SPINE / "build" / "sources.toml", root / "build" / "sources.toml")
        for name in ("build/curated/*.csv",):
            for path in root.glob(name):
                path.unlink()
        self.upstream = self.make_upstream()
        self.tables: dict[str, list[dict[str, Any]]] = self.make_tables()
        self.write()

    # ---- upstream

    def make_upstream(self) -> Any:
        p = self.p
        countries = [
            p.Country("FR", "FRA", "250", "France"),
            p.Country("US", "USA", "840", "United States", None, "United States of America"),
            p.Country("PR", "PRI", "630", "Puerto Rico"),
            p.Country("RS", "SRB", "688", "Serbia"),
            p.Country("NO", "NOR", "578", "Norway"),
            p.Country("SJ", "SJM", "744", "Svalbard and Jan Mayen"),
            p.Country("IN", "IND", "356", "India"),
            p.Country("AQ", "ATA", "010", "Antarctica"),
        ]
        sub = p.Subdivision
        subdivisions = [
            sub("FR-GES", "Grand Est", "Metropolitan region", "FR"),
            sub("FR-6AE", "Alsace", "European collectivity", "FR", "FR-GES"),
            sub("FR-67", "Bas-Rhin", "Metropolitan department", "FR", "FR-6AE"),
            sub("US-PR", "Puerto Rico", "Outlying area", "US"),
            sub("US-GA", "Georgia", "State", "US"),
            sub("RS-00", "Beograd", "City", "RS"),
            sub("RS-KM", "Kosovo-Metohija", "Autonomous province", "RS"),
            sub("RS-25", "Kosovski", "District", "RS", "RS-KM"),
            sub("RS-14", "Borski", "District", "RS"),
            sub("NO-21", "Svalbard", "Arctic region", "NO"),
            sub("IN-OD", "Odisha", "State", "IN"),
        ]
        withdrawn = [
            p.Withdrawn("CSHH", "Czechoslovakia", "1993-06-15"),
            p.Withdrawn("DYBJ", "Dahomey", "1977"),
        ]

        def row(code: str, name: str, alpha_2: str, alpha_3: str, *areas: tuple[str, str]) -> Any:
            a = list(areas) + [None] * (3 - len(areas))
            return p.M49Row(code, name, alpha_2, alpha_3, a[0], a[1], a[2])

        europe, americas = ("150", "Europe"), ("019", "Americas")
        m49 = [
            row("250", "France", "FR", "FRA", europe, ("155", "Western Europe")),
            row("840", "United States", "US", "USA", americas, ("021", "Northern America")),
            row(
                "630",
                "Puerto Rico",
                "PR",
                "PRI",
                americas,
                ("419", "Latin America and the Caribbean"),
                ("029", "Caribbean"),
            ),
            row("688", "Serbia", "RS", "SRB", europe, ("039", "Southern Europe")),
            row("578", "Norway", "NO", "NOR", europe, ("154", "Northern Europe")),
            row("744", "Svalbard", "SJ", "SJM", europe, ("154", "Northern Europe")),
            row("356", "India", "IN", "IND", ("142", "Asia"), ("034", "Southern Asia")),
            row("010", "Antarctica", "AQ", "ATA"),
        ]
        return p.Upstream("26.2.16", countries, subdivisions, withdrawn, m49)

    # ---- curated

    def make_tables(self) -> dict[str, list[dict[str, Any]]]:
        ids = [
            {"id": "XX", "system": "world", "key": None, "name": "World", "reason": "minted"},
            {"id": "XK", "system": "user_assigned", "key": "XK", "name": "Kosovo",
             "reason": "user_assigned"},
        ]  # fmt: skip
        ids += [
            {"id": i, "system": "continent", "key": None, "name": n, "reason": "minted"}
            for i, n in CONTINENT_NAMES.items()
        ]
        ids = [{**r, "effective": None, "minted_in": "2026.11.0", **ONE} for r in ids]
        pairs = {
            ("FR", "Metropolitan region"): 1,
            ("FR", "European collectivity"): None,
            ("FR", "Metropolitan department"): 2,
            ("US", "State"): 1,
            ("RS", "City"): 1,
            ("RS", "Autonomous province"): 1,
            ("RS", "District"): 1,
            ("NO", "Arctic region"): 1,
            ("IN", "State"): 1,
        }
        continents = {
            "FR": "XEU", "US": "XNA", "PR": "XNA", "RS": "XEU", "NO": "XEU", "SJ": "XEU",
            "IN": "XAS", "AQ": "XAN", "XK": "XEU",
        }  # fmt: skip
        return {
            "ids": ids,
            "former_codes": [
                {
                    "old_code": "IN-OR",
                    "new_id": "IN-OD",
                    "changed_on": "2023-11-23",
                    "source": "ISO 3166-2 change history",
                    "note": None,
                    **ONE,
                },
            ],
            "dual_identities": [
                {"iso3166_2": "US-PR", "iso3166_1": "PR", "kind": "dual", "note": None, **ONE},
                {"iso3166_2": "NO-21", "iso3166_1": "SJ", "kind": "composite", "note": None, **ONE},
            ],
            "common_names": [
                {"name": "USA", "id": "US", "source": "curated fixture", "note": None, **ONE},
            ],
            "changes": [],
            "admin_level_overrides": [
                {
                    "id": "RS-25",
                    "admin_level": 2,
                    "expected_type": "District",
                    "expected_parent": "RS-KM",
                    "reason": "second order",
                    **ONE,
                },
            ],
            "partial_levels": [],
            "iso_subdivision_types": [
                {"iso_type": k, "subtype": v, **ONE} for k, v in VOCAB.items()
            ],
            "country_continents": [
                {"country": c, "continent": k, "source": "fixture", "note": None, **ONE}
                for c, k in continents.items()
            ],
            "admin_levels": [
                {"country": c, "subdivision_type": t, "admin_level": v, **ONE}
                for (c, t), v in pairs.items()
            ],
            "territorial_overlaps": [
                {
                    "child": "SJ",
                    "other": "NO-21",
                    "kind": "composite",
                    "source": "fixture",
                    "note": None,
                    **ONE,
                },
                {
                    "child": "XK",
                    "other": "RS-KM",
                    "kind": "disputed",
                    "source": "fixture",
                    "note": None,
                    **ONE,
                },
            ],
            "reserved_tags": [{"tag": "SUS", "reason": "The 0.x ids are not portable.", **ONE}],
        }

    def write(self) -> None:
        for name, rows in self.tables.items():
            shipped = name in self.p.SHIPPED_CURATED
            directory = self.root / ("data" if shipped else "build/curated")
            schema = load_schema(
                self.root / ("schema" if shipped else "build/curated") / f"{name}.schema.toml"
            )
            codec.write_table(self.p._frame(schema, rows), schema, directory)

    # ---- running

    def sources(self) -> Any:
        return self.p._sources(self.root)

    def run(self) -> dict[str, pd.DataFrame]:
        return self.p.prepare(self.root, self.upstream, self.sources())

    def edit(self, name: str, change: Callable[[list[dict[str, Any]]], object]) -> None:
        change(self.tables[name])
        self.write()


@pytest.fixture
def world(prepare_module: ModuleType, tmp_path: Path) -> Fixture:
    return Fixture(prepare_module, tmp_path / "spine")


def table(frames: dict[str, pd.DataFrame], name: str) -> list[dict[str, Any]]:
    return [
        {k: (None if pd.isna(v) else v) for k, v in r.items()}
        for r in frames[name].to_dict("records")
    ]


def regions(frames: dict[str, pd.DataFrame]) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in table(frames, "region")}


def edge_set(frames: dict[str, pd.DataFrame], relation: str) -> set[tuple[str, str]]:
    return {
        (r["child"], r["parent"]) for r in table(frames, "relation") if r["relation"] == relation
    }


# ------------------------------------------------------------------------ happy path


def test_the_fixture_world_is_prepared(world: Fixture) -> None:
    frames = world.run()
    found = regions(frames)
    assert set(found) == {
        "XX", "XEU", "XAF", "XAN", "XAS", "XNA", "XOC", "XSA", "XK",
        "FR", "US", "PR", "RS", "NO", "SJ", "IN", "AQ", "CSHH", "DYBJ",
        "FR-GES", "FR-6AE", "FR-67", "US-GA", "RS-00", "RS-KM", "RS-25", "RS-14", "NO-21", "IN-OD",
        "XX-M49:150", "XX-M49:155", "XX-M49:019", "XX-M49:021", "XX-M49:419", "XX-M49:029",
        "XX-M49:039", "XX-M49:154", "XX-M49:142", "XX-M49:034",
    }  # fmt: skip
    assert "US-PR" not in found  # a dual is an alias, never a region
    assert found["FR-6AE"]["admin_level"] is None
    assert found["FR-67"]["admin_level"] == 2 and found["RS-25"]["admin_level"] == 2
    assert found["FR-67"]["subtype"] == "metropolitan_department"
    assert found["FR-67"]["short_code"] == "67" and found["FR-67"]["country_id"] == "FR"
    assert found["FR"]["long_code"] == "FRA" and found["FR"]["numeric_code"] == "250"
    assert found["XK"]["type"] == "country" and found["XK"]["long_code"] is None
    assert (
        found["XX-M49:029"]["numeric_code"] == "029" and found["XX-M49:029"]["type"] == "m49_area"
    )
    assert found["CSHH"]["valid_to"] == pd.Timestamp("1993-06-15")
    assert found["DYBJ"]["valid_to"] == pd.Timestamp("1977-01-01")  # a bare year
    assert found["FR"]["valid_to"] is None


def test_default_overlay_and_parent_id(world: Fixture) -> None:
    frames = world.run()
    default = dict(edge_set(frames, "default"))
    assert default["FR-67"] == "FR-GES" and default["FR-GES"] == "FR"
    assert default["RS-KM"] == "RS" and default["RS-25"] == "RS-KM"
    assert default["NO-21"] == "NO" and default["SJ"] == "XX" and default["PR"] == "XX"
    assert default["XK"] == "XX" and default["CSHH"] == "XX"
    assert "FR-6AE" not in default and "XEU" not in default and "XX-M49:150" not in default
    assert edge_set(frames, "subdivision_overlay") == {
        ("FR-67", "FR-6AE"),
        ("FR-6AE", "FR-GES"),
    }
    found = regions(frames)
    assert {i: r["parent_id"] for i, r in found.items() if r["parent_id"] is not None} == default


def test_dual_composite_and_overlap_edges(world: Fixture) -> None:
    frames = world.run()
    assert edge_set(frames, "sovereignty") == {("PR", "US")}
    assert edge_set(frames, "territorial_overlap") == {("SJ", "NO-21"), ("XK", "RS-KM")}
    aliases = {(r["alias"], r["kind"], r["id"]): r for r in table(frames, "aliases")}
    assert ("US-PR", "iso3166_2_dual", "PR") in aliases
    assert not [a for a in aliases if a[0] == "NO-21"]


def test_continents_and_m49(world: Fixture) -> None:
    frames = world.run()
    assert edge_set(frames, "continent") >= {("FR", "XEU"), ("XK", "XEU"), ("AQ", "XAN")}
    m49 = dict(edge_set(frames, "m49"))
    assert m49["PR"] == "XX-M49:029" and m49["XX-M49:029"] == "XX-M49:419"
    assert m49["XX-M49:419"] == "XX-M49:019" and m49["XX-M49:019"] == "XX"
    assert m49["FR"] == "XX-M49:155" and m49["AQ"] == "XX"
    assert "XK" not in m49  # M49 does not list it
    aliases = {(r["alias"], r["kind"], r["id"]) for r in table(frames, "aliases")}
    assert ("001", "alternate_code", "XX") in aliases


def test_aliases_former_codes_and_names(world: Fixture) -> None:
    frames = world.run()
    aliases = {(r["alias"], r["kind"], r["id"]): r for r in table(frames, "aliases")}
    former = aliases[("IN-OR", "former_code", "IN-OD")]
    assert former["source"] == "ISO 3166-2 change history"
    assert former["valid_to"] == pd.Timestamp("2023-11-23")
    official = aliases[("United States of America", "common_name", "US")]
    assert official["source"] == "pycountry 26.2.16 official_name"
    assert aliases[("USA", "common_name", "US")]["source"] == "curated fixture"
    assert frames["edge_changes"].empty


def test_level_coverage_is_derived(world: Fixture) -> None:
    frames = world.run()
    covered = {
        (r["country"], r["admin_level"], r["leaf_id"]) for r in table(frames, "level_coverage")
    }
    assert ("AQ", 1, "AQ") in covered and ("AQ", 2, "AQ") in covered
    assert ("NO", 2, "NO-21") in covered
    assert ("RS", 2, "RS-00") in covered and ("RS", 2, "RS-25") not in covered


def test_prepare_twice_gives_identical_bytes(world: Fixture, tmp_path: Path) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    world.p.write(world.root, world.run(), one)
    shuffled = replace(
        world.upstream,
        countries=world.upstream.countries[::-1],
        subdivisions=world.upstream.subdivisions[::-1],
        withdrawn=world.upstream.withdrawn[::-1],
        m49=world.upstream.m49[::-1],
    )
    world.upstream = shuffled
    world.p.write(world.root, world.run(), two)
    names = sorted(p.name for p in one.iterdir())
    assert names == sorted(p.name for p in two.iterdir())
    assert "region.csv" in names and "level_coverage.csv" in names and "_prov.csv" in names
    for name in names:
        assert (one / name).read_bytes() == (two / name).read_bytes(), name


def test_the_fixture_builds_a_valid_data_file(
    world: Fixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The prepared tables pass the hatch pipeline: validate, then write the SQLite file."""
    from mundi_build.hatch import build_package
    from mundi_build.writer import open_built

    world.p.write(world.root, world.run())
    (world.root / "mundi_spine").mkdir()
    shutil.copy(SPINE / "pyproject.toml", world.root / "pyproject.toml")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1767225600")
    built = build_package(world.root, output=tmp_path / "data.sqlite")
    with open_built(built) as con:
        assert con.execute("SELECT COUNT(*) FROM region").fetchone() == (len(regions(world.run())),)
        assert con.execute("SELECT parent_id FROM region WHERE id = 'FR-67'").fetchone() == (
            "FR-GES",
        )


# ------------------------------------------------------------------------- failures


def fails(world: Fixture, *needles: str) -> str:
    with pytest.raises(world.p.PrepareError) as raised:
        world.run()
    message = str(raised.value)
    for needle in needles:
        assert needle in message, message
    return message


def test_at10_an_empty_former_code_source_fails(world: Fixture) -> None:
    world.edit("former_codes", lambda rows: rows[0].update(source=" "))
    fails(world, "IN-OR", "source")


def test_at23_a_missing_override_fails_and_names_the_id(world: Fixture) -> None:
    world.edit("admin_level_overrides", lambda rows: rows.clear())
    fails(world, "RS-25")


def test_at23_an_override_of_a_non_region_fails(world: Fixture) -> None:
    def add(rows: list[dict[str, Any]]) -> None:
        rows.append(
            {"id": "ZZ-99", "admin_level": 2, "expected_type": "District",
             "expected_parent": None, "reason": "x", **ONE}
        )  # fmt: skip

    world.edit("admin_level_overrides", add)
    fails(world, "ZZ-99", "not an ISO 3166-2 region")


def test_at25_an_unknown_iso_type_fails_and_names_it(world: Fixture) -> None:
    subs = list(world.upstream.subdivisions)
    subs.append(world.p.Subdivision("IN-XX", "Xland", "Moon colony", "IN"))
    world.upstream = replace(world.upstream, subdivisions=subs)
    fails(world, "Moon colony")


def test_a_missing_level_pair_fails(world: Fixture) -> None:
    world.edit("admin_levels", lambda rows: rows.pop())
    fails(world, "admin_levels.csv lacks")


def test_at34_a_composite_without_an_overlap_row_fails(world: Fixture) -> None:
    world.edit("territorial_overlaps", lambda rows: rows.pop(0))
    fails(world, "composite")


def test_at40_a_changed_upstream_parent_fails(world: Fixture) -> None:
    subs = [
        replace(s, parent_code=None) if s.code == "RS-25" else s
        for s in world.upstream.subdivisions
    ]
    world.upstream = replace(world.upstream, subdivisions=subs)
    fails(world, "RS-25", "expected_parent", "None")


def test_at40_a_changed_upstream_type_fails(world: Fixture) -> None:
    subs = [
        replace(s, type="City") if s.code == "RS-25" else s for s in world.upstream.subdivisions
    ]
    world.upstream = replace(world.upstream, subdivisions=subs)
    fails(world, "RS-25", "expected_type")


def test_a_country_without_a_continent_fails(world: Fixture) -> None:
    world.edit("country_continents", lambda rows: rows.pop(0))
    fails(world, "continent")


def test_a_dual_code_missing_upstream_fails(world: Fixture) -> None:
    subs = [s for s in world.upstream.subdivisions if s.code != "US-PR"]
    world.upstream = replace(world.upstream, subdivisions=subs)
    fails(world, "US-PR")


def test_an_m49_area_with_two_parents_fails(world: Fixture) -> None:
    rows = list(world.upstream.m49)
    rows.append(
        world.p.M49Row("999", "Nowhere", "XX", "XXX", ("142", "Asia"), ("039", "Southern Europe"))
    )
    world.upstream = replace(world.upstream, m49=rows)
    fails(world, "039")


def test_an_unexpected_ids_row_fails(world: Fixture) -> None:
    def add(rows: list[dict[str, Any]]) -> None:
        rows.append(
            {"id": "QZ", "system": "continent", "key": None, "name": "Qz", "reason": "minted",
             "effective": None, "minted_in": "2026.11.0", **ONE}
        )  # fmt: skip

    world.edit("ids", add)
    fails(world, "QZ")


def test_a_dual_with_an_iso_parent_fails(world: Fixture) -> None:
    subs = [
        replace(s, parent_code="US-GA") if s.code == "US-PR" else s
        for s in world.upstream.subdivisions
    ]
    world.upstream = replace(world.upstream, subdivisions=subs)
    fails(world, "US-PR", "no ISO parent")


# ---------------------------------------------------------------------- seed and m49


def test_seed_appends_proposals_and_keeps_existing_rows(world: Fixture) -> None:
    def trim(rows: list[dict[str, Any]]) -> None:
        del rows[1:]

    world.edit("iso_subdivision_types", trim)
    world.edit(
        "admin_levels",
        lambda rows: rows.__setitem__(
            slice(None), [r for r in rows if r["subdivision_type"] == "European collectivity"]
        ),
    )
    added = world.p.seed(world.root, world.upstream)
    assert added["iso_subdivision_types"] == len(VOCAB) - 2  # the dual type is not used
    assert added["admin_levels"] == 8
    cur = world.p.load_curated(world.root)
    kept = {r["iso_type"]: r["subtype"] for r in cur["iso_subdivision_types"]}
    assert kept == {k: v for k, v in VOCAB.items() if k != "Outlying area"}
    levels = {(r["country"], r["subdivision_type"]): r["admin_level"] for r in cur["admin_levels"]}
    assert levels[("FR", "European collectivity")] is None  # the kept row, not the depth rule
    assert levels[("FR", "Metropolitan department")] is None  # ISO depth 3 is not an admin level
    assert levels[("FR", "Metropolitan region")] == 1
    assert levels[("RS", "District")] == 1  # the smallest depth of the pair


M49_PAGE = """<html><body><table id="other"><tr><td>x</td></tr></table>
<table id = "downloadTableEN"><thead><tr>
{header}
</tr></thead><tbody>
<tr><td>001</td><td>World</td><td>002</td><td>Africa</td><td>015</td><td>Northern Africa</td>
<td></td><td></td><td>Algeria</td><td>012</td><td>DZ</td><td>DZA</td>
<td> </td><td> </td><td> </td><!--<td>Developing</td>--></tr>
<tr><td>001</td><td>World</td><td></td><td></td><td></td><td></td><td></td><td></td>
<td>C&ocirc;te d&#39;Ivoire</td><td>384</td><td>CI</td><td>CIV</td><td></td><td></td><td></td></tr>
</tbody></table></body></html>"""


def test_parse_m49(prepare_module: ModuleType) -> None:
    header = "".join(f"<td>{h}</td>" for h in prepare_module._M49_HEADER)
    rows = prepare_module.parse_m49(M49_PAGE.format(header=header).encode())
    assert [r.alpha_2 for r in rows] == ["DZ", "CI"]
    assert rows[0].region == ("002", "Africa") and rows[0].sub_region == ("015", "Northern Africa")
    assert rows[0].intermediate is None
    assert rows[1].name == "Côte d'Ivoire" and rows[1].region is None


def test_parse_m49_refuses_a_page_without_the_table(prepare_module: ModuleType) -> None:
    with pytest.raises(prepare_module.PrepareError, match="downloadTableEN"):
        prepare_module.parse_m49(b"<html><table><tr><td>x</td></tr></table></html>")
    with pytest.raises(prepare_module.PrepareError, match="header"):
        prepare_module.parse_m49(M49_PAGE.format(header="<td>Wrong</td>").encode())


# ------------------------------------------------------------------- the real upstream


def test_real_upstream_is_up_to_date(prepare_module: ModuleType, tmp_path: Path) -> None:
    """With pycountry and the cached M49 table, regenerating gives the committed bytes."""
    pytest.importorskip("pycountry")
    from mundi_build.sources import cache_dir

    sources = prepare_module._sources(SPINE)
    entry = sources[prepare_module.M49_SOURCE]
    if not (cache_dir() / "mundi" / f"{entry.sha256[:12]}-overview").is_file():
        pytest.skip("the M49 table is not in the sources cache (tests never download)")
    up = prepare_module.load_upstream(sources)
    previous = prepare_module.locate_previous(SPINE, up, sources)
    frames = prepare_module.prepare(SPINE, up, sources, previous)
    written = prepare_module.write(SPINE, frames, tmp_path)
    for path in written:
        assert path.read_bytes() == (SPINE / "data" / path.name).read_bytes(), path.name


# ------------------------------------------------------------------- the release diff


def with_baseline(world: Fixture, subdivisions: list[Any]) -> None:
    """Write ``build/baseline/fixture.csv`` and a ``config.toml`` that pins it."""
    import csv
    import hashlib

    baseline = world.root / "build" / "baseline"
    baseline.mkdir()
    path = baseline / "fixture.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["code", "name", "parent", "type"])
        for s in sorted(subdivisions, key=lambda s: s.code):
            writer.writerow([s.code, s.name, s.parent_code or "\\N", s.type])
    (world.root / "build" / "config.toml").write_text(
        '[diff]\nprevious_release = ""\n[diff.baseline]\nsource = "pycountry-24.6.1"\n'
        f'file = "baseline/fixture.csv"\nsha256 = "{hashlib.sha256(path.read_bytes()).hexdigest()}"\n'
    )


def run_diffed(world: Fixture) -> dict[str, pd.DataFrame]:
    sources = world.sources()
    previous = world.p.locate_previous(world.root, world.upstream, sources)
    (world.root / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "2026.11.0a0"\n')
    return world.p.prepare(world.root, world.upstream, sources, previous)


def test_the_first_release_diffs_against_the_baseline(
    world: Fixture, prepare_module: ModuleType
) -> None:
    """AT-36 on the fixture world: renamed subdivisions become former_name aliases."""
    old = [
        replace(s, name="Alsace-Old") if s.code == "FR-6AE" else s
        for s in world.upstream.subdivisions
    ]
    with_baseline(world, old)
    frames = run_diffed(world)
    aliases = {(r["alias"], r["kind"], r["id"]): r for r in table(frames, "aliases")}
    row = aliases[("Alsace-Old", "former_name", "FR-6AE")]
    assert row["valid_to"] == pd.Timestamp("2026-02-17") and row["_prov"] == 5
    assert row["source"] == "pycountry 24.6.1 name"
    assert sum(1 for k in aliases if k[1] == "former_name") == 1
    assert regions(frames)["FR-6AE"]["name"] == "Alsace" and frames["edge_changes"].empty
    assert {r["valid_to"] for r in table(frames, "region") if r["type"] != "withdrawn_country"} == {
        None
    }
    prov = {r["prov"]: r["source_id"] for r in table(frames, "_prov")}
    assert prov[5] == "pycountry-24.6.1"


def test_the_baseline_reparent_is_an_edge_change(world: Fixture) -> None:
    old = [
        replace(s, parent_code="RS-KM") if s.code == "RS-14" else s
        for s in world.upstream.subdivisions
    ]
    with_baseline(world, old)
    frames = run_diffed(world)
    (edge,) = table(frames, "edge_changes")
    assert (edge["child"], edge["relation"], edge["old_parent"], edge["new_parent"]) == (
        "RS-14",
        "default",
        "RS-KM",
        "RS",
    )
    assert edge["effective"] == pd.Timestamp("2026-02-17") and edge["date_precision"] == "release"
    assert edge["spine_version"] == "2026.11.0" and edge["_prov"] == 5


def test_a_reused_iso_code_in_the_baseline_fails_the_build(
    world: Fixture, prepare_module: ModuleType
) -> None:
    old = [
        replace(s, name="Other", parent_code="RS-KM") if s.code == "RS-14" else s
        for s in world.upstream.subdivisions
    ]
    with_baseline(world, old)
    with pytest.raises(prepare_module.PrepareError, match="RS-14"):
        run_diffed(world)


def test_a_tampered_baseline_fails(world: Fixture, prepare_module: ModuleType) -> None:
    with_baseline(world, list(world.upstream.subdivisions))
    (world.root / "build" / "baseline" / "fixture.csv").write_text("code,name,parent,type\n")
    with pytest.raises(prepare_module.PrepareError, match="SHA-256"):
        world.p.locate_previous(world.root, world.upstream, world.sources())


def test_a_removed_ids_row_fails_the_build(world: Fixture, prepare_module: ModuleType) -> None:
    with_baseline(world, list(world.upstream.subdivisions))
    sources = world.sources()
    previous = world.p.locate_previous(world.root, world.upstream, sources)
    world.edit("ids", lambda rows: rows.pop())
    (world.root / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "2026.11.0"\n')
    with pytest.raises(prepare_module.PrepareError, match="ids_removed"):
        world.p.prepare(world.root, world.upstream, sources, previous)


def test_the_previous_release_is_read_from_a_repository_tag(
    prepare_module: ModuleType, tmp_path: Path
) -> None:
    """``previous_release`` pins a tag; its committed tables are the previous release."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    repo = tmp_path / "repo"
    spine = repo / "packages" / "mundi-spine"
    world = Fixture(prepare_module, spine)
    with_baseline(world, list(world.upstream.subdivisions))
    (spine / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "2026.11.0a0"\n')
    first = world.run()
    prepare_module.write(spine, first)

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t",
             "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
            check=True, capture_output=True,
        )  # fmt: skip

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "release")
    git("tag", "mundi-spine/v2026.1.0")
    config = spine / "build" / "config.toml"
    config.write_text(
        config.read_text().replace('previous_release = ""', 'previous_release = "2026.1.0"')
    )
    world.upstream = replace(
        world.upstream,
        subdivisions=[
            replace(s, name="Grand Est 2") if s.code == "FR-GES" else s
            for s in world.upstream.subdivisions
        ],
    )
    previous = prepare_module.locate_previous(spine, world.upstream, world.sources())
    assert previous.source is None
    (spine / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "2026.11.1"\n')
    frames = prepare_module.prepare(spine, world.upstream, world.sources(), previous)
    (alias,) = [r for r in table(frames, "aliases") if r["kind"] == "former_name"]
    assert (alias["alias"], alias["id"], alias["source"]) == (
        "Grand Est",
        "FR-GES",
        "spine 2026.1.0 name",
    )
    assert alias["_prov"] == 2
    assert 5 not in {r["prov"] for r in table(frames, "_prov")}

    config.write_text(config.read_text().replace("2026.1.0", "2099.1.0"))
    with pytest.raises(prepare_module.PrepareError, match="2099.1.0"):
        prepare_module.locate_previous(spine, world.upstream, world.sources())
