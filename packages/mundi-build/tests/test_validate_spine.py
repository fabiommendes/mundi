"""Spine-only validator rules (REQ-14, 29, 30, 32, 48, 61, derived columns) and column names."""

from dataclasses import dataclass, field
from typing import Any

import pandas as pd
import pytest
from mundi_build.schema import ColumnSpec, TableSchema, string_dtype
from mundi_build.validate import Finding, Report, validate
from mundi_build.writer import (
    LoadedTables,
    NamespaceSpec,
    PackageMeta,
    ProvRecord,
    RelationSpec,
    TableInput,
)

META = PackageMeta(
    package="mundi-spine",
    provider="mundi",
    data_version="2026.11.0",
    built_against={},
    built_against_spine=None,
    edge_hash=None,
)
PROV = [ProvRecord(1, "src-a", "2020-01-01", "observed")]
TYPES = ("world", "continent", "m49_area", "country", "withdrawn_country", "subdivision")


def schema(name: str, key: tuple[str, ...], *columns: ColumnSpec, **options: Any) -> TableSchema:
    return TableSchema(name, key, columns, **options)


def text(name: str, nullable: bool = True) -> ColumnSpec:
    return ColumnSpec(name, "string", nullable=nullable)


REGION = schema(
    "region",
    ("id",),
    text("id", False),
    text("name"),
    ColumnSpec("type", "category", nullable=False, levels=TYPES),
    text("country_id"),
    ColumnSpec("admin_level", "Int64"),
    ColumnSpec("valid_to", "date"),
    text("parent_id"),
)
RELATION = schema(
    "relation", ("child", "parent", "relation"), *map(text, ("child", "parent", "relation"))
)
ALIASES = schema("aliases", ("alias", "kind", "id"), *map(text, ("alias", "kind", "id")))
OVERLAPS = schema(
    "territorial_overlaps",
    ("child", "other"),
    text("child", False),
    text("other", False),
    ColumnSpec("kind", "category", nullable=False, levels=("disputed", "composite")),
)
DUALS = schema(
    "dual_identities",
    ("iso3166_2",),
    text("iso3166_2", False),
    text("iso3166_1", False),
    ColumnSpec("kind", "category", nullable=False, levels=("dual", "composite")),
)
COVERAGE = schema(
    "level_coverage",
    ("country", "admin_level", "leaf_id"),
    text("country", False),
    ColumnSpec("admin_level", "Int64", nullable=False),
    text("leaf_id", False),
)
M49 = NamespaceSpec(
    scope="XX",
    system="M49",
    shape_class="digits",
    min_len=3,
    max_len=3,
    typed_head=True,
    region_type="m49_area",
    authority="UN Statistics Division",
    owner="mundi",
    doc="M49 areas.",
)
RELATIONS = [
    RelationSpec("default", "partition", "mundi", "Administrative tree."),
    RelationSpec("m49", "partition", "mundi", "M49 tree."),
    RelationSpec("continent", "overlay", "mundi", "Continents."),
    RelationSpec("sovereignty", "overlay", "mundi", "Dual identities."),
    RelationSpec("subdivision_overlay", "overlay", "mundi", "NA-level subdivisions."),
    RelationSpec("territorial_overlap", "overlay", "mundi", "Overlapping claims."),
]


def frame(table: TableSchema, rows: list[tuple[Any, ...]]) -> pd.DataFrame:
    data: dict[str, Any] = {}
    for position, spec in enumerate(table.columns):
        values = [row[position] for row in rows]
        if spec.dtype == "date":
            data[spec.name] = pd.to_datetime(pd.Series(values, dtype=object)).astype(
                "datetime64[s]"
            )
        else:
            data[spec.name] = pd.Series(values, dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
    data["_prov"] = pd.Series([1] * len(rows), dtype="Int64")
    return pd.DataFrame(data)


@dataclass
class Spine:
    """A tiny spine: France with a European collectivity, dual PR, composite SJ and NO-21."""

    regions: list[tuple[Any, ...]] = field(default_factory=list[tuple[Any, ...]])
    edges: list[tuple[str, str, str]] = field(default_factory=list[tuple[str, str, str]])
    aliases: list[tuple[str, str, str]] = field(default_factory=list[tuple[str, str, str]])
    overlaps: list[tuple[str, str, str]] = field(default_factory=list[tuple[str, str, str]])
    duals: list[tuple[str, str, str]] | None = None
    coverage: list[tuple[str, int, str]] | None = None

    def tables(self) -> list[TableInput]:
        out = [
            TableInput(REGION, frame(REGION, self.regions)),
            TableInput(RELATION, frame(RELATION, self.edges)),
            TableInput(ALIASES, frame(ALIASES, self.aliases)),
            TableInput(OVERLAPS, frame(OVERLAPS, self.overlaps)),
        ]
        if self.duals is not None:
            out.append(TableInput(DUALS, frame(DUALS, self.duals)))
        if self.coverage is not None:
            out.append(TableInput(COVERAGE, frame(COVERAGE, self.coverage)))
        return out

    def check(self) -> Report:
        data = LoadedTables(self.tables(), PROV, [M49], RELATIONS)
        return validate(data, meta=META, spine=True)


def good() -> Spine:
    regions = [
        ("XX", "World", "world", None, None, None, None),
        ("XEU", "Europe", "continent", None, None, None, None),
        ("XX-M49:150", "Europe", "m49_area", None, None, None, None),
        ("FR", "France", "country", "FR", 0, None, "XX"),
        ("FR-6AE", "Alsace", "subdivision", "FR", None, None, None),
        ("FR-67", "Bas-Rhin", "subdivision", "FR", 2, None, "FR-GES"),
        ("FR-GES", "Grand-Est", "subdivision", "FR", 1, None, "FR"),
        ("NO", "Norway", "country", "NO", 0, None, "XX"),
        ("NO-21", "Svalbard", "subdivision", "NO", 1, None, "NO"),
        ("PR", "Puerto Rico", "country", "PR", 0, None, "XX"),
        ("SJ", "Svalbard and Jan Mayen", "country", "SJ", 0, None, "XX"),
        ("US", "United States", "country", "US", 0, None, "XX"),
        ("CSHH", "Czechoslovakia", "withdrawn_country", None, None, "1993-01-01", "XX"),
    ]
    edges = [(c, "XX", "default") for c in ("FR", "NO", "PR", "SJ", "US", "CSHH")]
    edges += [
        ("FR-GES", "FR", "default"),
        ("FR-67", "FR-GES", "default"),
        ("NO-21", "NO", "default"),
    ]
    edges += [(c, "XEU", "continent") for c in ("FR", "NO", "SJ")]
    edges += [("PR", "XEU", "continent"), ("US", "XEU", "continent")]
    edges += [("FR", "XX-M49:150", "m49"), ("XX-M49:150", "XX", "m49")]
    edges += [("PR", "US", "sovereignty")]
    edges += [
        ("FR-67", "FR-6AE", "subdivision_overlay"),
        ("FR-6AE", "FR-GES", "subdivision_overlay"),
    ]
    edges += [("SJ", "NO-21", "territorial_overlap")]
    return Spine(
        regions,
        edges,
        aliases=[("US-PR", "iso3166_2_dual", "PR")],
        overlaps=[("SJ", "NO-21", "composite")],
        duals=[("US-PR", "PR", "dual"), ("NO-21", "SJ", "composite")],
    )


def find(report: Report, rule: str) -> Finding | None:
    return next((f for f in report.errors if f.rule == rule), None)


def rules(report: Report) -> set[str]:
    return {f.rule for f in report.errors}


def test_the_good_spine_passes_and_derives_its_coverage() -> None:
    spine = good()
    report = spine.check()
    assert report.errors == []
    spine.coverage = [
        (c, int(k), leaf)
        for c, k, leaf in zip(
            report.level_coverage["country"].tolist(),
            report.level_coverage["admin_level"].tolist(),
            report.level_coverage["leaf_id"].tolist(),
            strict=True,
        )
    ]
    assert ("NO", 2, "NO-21") in spine.coverage
    assert spine.check().errors == []


# ------------------------------------------------------------------- REQ-29, REQ-30


def test_default_has_xx_as_its_only_root() -> None:
    spine = good()
    spine.regions.append(("ZZ", "Zedland", "country", "ZZ", 0, None, "AA"))
    spine.regions.append(("AA", "Aland", "country", "AA", 0, None, None))
    spine.edges.append(("ZZ", "AA", "default"))
    report = spine.check()
    assert "default_root" in rules(report)
    assert find(report, "default_root") is not None


def test_a_country_under_another_country_fails() -> None:
    spine = good()
    spine.edges = [e for e in spine.edges if e[:2] != ("PR", "XX")] + [("PR", "US", "default")]
    finding = find(spine.check(), "default_root")
    assert finding is not None and finding.rows == ("PR",)


def test_withdrawn_country_must_sit_under_xx() -> None:
    spine = good()
    spine.edges = [e for e in spine.edges if e[0] != "CSHH"]
    assert "default_one_parent" in rules(spine.check())


def test_xx_cannot_have_a_parent() -> None:
    spine = good()
    spine.edges.append(("XX", "FR", "default"))
    assert "default_root" in rules(spine.check())


@pytest.mark.parametrize("child", ["XEU", "XX-M49:150", "FR-6AE"])
def test_continents_areas_and_na_level_subdivisions_have_no_default_edge(child: str) -> None:
    spine = good()
    spine.edges.append((child, "XX", "default"))
    finding = find(spine.check(), "default_root")
    assert finding is not None and child in finding.rows


def test_an_iso_subdivision_with_a_level_hangs_from_its_country_or_a_leveled_sibling() -> None:
    spine = good()
    spine.edges = [e for e in spine.edges if e[0] != "FR-67"] + [("FR-67", "NO", "default")]
    finding = find(spine.check(), "default_root")
    assert finding is not None and finding.rows == ("FR-67",)


def test_every_region_needs_exactly_one_default_parent() -> None:
    spine = good()
    spine.edges = [e for e in spine.edges if e[0] != "NO-21"]
    finding = find(spine.check(), "default_one_parent")
    assert finding is not None and finding.rows == ("NO-21",)


def test_two_default_parents_fail() -> None:
    spine = good()
    spine.edges.append(("FR-67", "FR", "default"))
    report = spine.check()
    assert "partition_single_parent" in rules(report)
    assert "default_one_parent" in rules(report)


# ------------------------------------------------------------------------ REQ-61


def test_every_m49_area_has_an_m49_child() -> None:
    spine = good()
    spine.regions.append(("XX-M49:009", "Oceania", "m49_area", None, None, None, None))
    spine.edges.append(("XX-M49:009", "XX", "m49"))
    finding = find(spine.check(), "m49_tree")
    assert finding is not None and finding.rows == ("XX-M49:009",)


def test_m49_joins_areas_and_countries_only() -> None:
    spine = good()
    spine.edges.append(("FR-GES", "XX-M49:150", "m49"))
    finding = find(spine.check(), "m49_tree")
    assert finding is not None and finding.rows == (("FR-GES", "XX-M49:150"),)


# ------------------------------------------------------------------ REQ-32 and REQ-48


def test_sovereignty_has_one_row_per_dual_alias() -> None:
    spine = good()
    spine.edges = [e for e in spine.edges if e[2] != "sovereignty"]
    finding = find(spine.check(), "sovereignty_dual")
    assert finding is not None and finding.rows == (("PR", "US"),)


def test_a_sovereignty_row_without_an_alias_fails() -> None:
    spine = good()
    spine.edges.append(("SJ", "NO", "sovereignty"))
    assert find(spine.check(), "sovereignty_dual") is not None


def test_a_composite_yields_no_alias() -> None:
    spine = good()
    spine.aliases.append(("NO-21", "iso3166_2_dual", "SJ"))
    spine.edges.append(("SJ", "NO", "sovereignty"))
    report = spine.check()
    assert find(report, "composite_overlap") is not None
    assert find(report, "sovereignty_dual") is not None


def test_a_composite_subdivision_keeps_its_iso_parent() -> None:
    spine = good()
    spine.edges = [e for e in spine.edges if e[0] != "NO-21"] + [("NO-21", "SJ", "default")]
    assert find(spine.check(), "composite_overlap") is not None


def test_a_composite_country_sits_under_xx() -> None:
    spine = good()
    spine.edges = [e for e in spine.edges if e[:2] != ("SJ", "XX")] + [("SJ", "NO", "default")]
    assert find(spine.check(), "composite_overlap") is not None


def test_overlap_rows_and_edges_agree() -> None:
    spine = good()
    spine.overlaps.append(("PR", "FR-GES", "disputed"))
    finding = find(spine.check(), "composite_overlap")
    assert finding is not None and finding.rows == (("PR", "FR-GES"),)


def test_dual_identities_must_agree_with_overlaps_and_aliases() -> None:
    spine = good()
    spine.duals = [("US-PR", "PR", "dual")]
    finding = find(spine.check(), "composite_overlap")
    assert finding is not None and finding.table == "dual_identities"
    spine.duals = [("NO-21", "SJ", "composite")]
    finding = find(spine.check(), "sovereignty_dual")
    assert finding is not None and finding.table == "dual_identities"


# ------------------------------------------------------------------------ REQ-14


def test_a_code_alias_never_equals_a_region_id() -> None:
    spine = good()
    spine.aliases.append(("NO-21", "former_code", "FR-67"))
    finding = find(spine.check(), "alias_code")
    assert finding is not None and finding.rows == ("NO-21",)


def test_only_former_code_repeats_a_string() -> None:
    spine = good()
    spine.aliases += [("ZA-ZZ", "former_code", "FR-67"), ("ZA-ZZ", "former_code", "FR-GES")]
    assert find(spine.check(), "alias_code") is None
    spine.aliases += [("ZA-YY", "iso3166_2_dual", "FR"), ("ZA-YY", "iso3166_2_dual", "NO")]
    finding = find(spine.check(), "alias_code")
    assert finding is not None and finding.rows == ("ZA-YY",)


def test_a_code_alias_has_one_kind() -> None:
    spine = good()
    spine.aliases += [("ZA-XX", "former_code", "FR-67"), ("ZA-XX", "legacy_0x", "FR-67")]
    finding = find(spine.check(), "alias_code")
    assert finding is not None and finding.rows == ("ZA-XX",)


def test_name_aliases_may_repeat() -> None:
    spine = good()
    spine.aliases += [("Georgia", "common_name", "FR"), ("Georgia", "common_name", "NO")]
    assert find(spine.check(), "alias_code") is None


# --------------------------------------------------------------- derived_consistent


def test_parent_id_must_equal_the_default_parent() -> None:
    spine = good()
    spine.regions = [(*r[:6], "XX") if r[0] == "FR-67" else r for r in spine.regions]
    finding = find(spine.check(), "derived_consistent")
    assert finding is not None and finding.rows == ("FR-67",)


def test_parent_id_is_null_without_a_default_parent() -> None:
    spine = good()
    spine.regions = [(*r[:6], "XX") if r[0] == "XEU" else r for r in spine.regions]
    finding = find(spine.check(), "derived_consistent")
    assert finding is not None and finding.rows == ("XEU",)


def test_parent_id_is_checked_in_a_package_too() -> None:
    spine = good()
    spine.regions = [(*r[:6], "XX") if r[0] == "FR-67" else r for r in spine.regions]
    data = LoadedTables(spine.tables(), PROV, [], RELATIONS)
    meta = PackageMeta("p", "test", "1", {}, "2026.11.0", None)
    found = find(validate(data, meta=meta, spine=False, known_ids={"XX"}), "derived_consistent")
    assert found is not None and found.rows == ("FR-67",)


def test_level_coverage_must_equal_the_derived_leaves() -> None:
    spine = good()
    derived = spine.check().level_coverage
    spine.coverage = [
        (str(c), int(k), str(leaf))
        for c, k, leaf in zip(
            derived["country"].tolist(),
            derived["admin_level"].tolist(),
            derived["leaf_id"].tolist(),
            strict=True,
        )
    ]
    assert spine.check().errors == []
    spine.coverage.append(("FR", 2, "FR-GES"))
    finding = find(spine.check(), "derived_consistent")
    assert finding is not None and finding.rows == (("FR", 2, "FR-GES"),)
    spine.coverage = spine.coverage[1:-1]
    assert find(spine.check(), "derived_consistent") is not None


def test_spine_rules_do_not_run_for_a_package() -> None:
    spine = good()
    data = LoadedTables(spine.tables(), PROV, [], RELATIONS)
    meta = PackageMeta("p", "test", "1", {}, "2026.11.0", None)
    report = validate(data, meta=meta, spine=False, known_ids={"XX"})
    spine_rules = {
        "default_root", "default_one_parent", "m49_tree", "composite_overlap",
        "sovereignty_dual", "alias_code",
    }  # fmt: skip
    assert not spine_rules & rules(report)


# ------------------------------------------------------------ column_unique_per_universe


def package_tables(*tables: TableSchema) -> LoadedTables:
    inputs = [TableInput(t, frame(t, [])) for t in tables]
    return LoadedTables(inputs, PROV, [], [])


def data_table(
    name: str, *columns: str, universe: str = "region", key: tuple[str, ...] = ("id",)
) -> TableSchema:
    specs = [text("id", False)]
    if universe == "historic" or "year" in key:
        specs.append(ColumnSpec("year", "Int64", nullable=False))
    specs += [ColumnSpec(c, "Int64") for c in columns]
    return TableSchema(name, key, tuple(specs), universe=universe)


def package_report(*tables: TableSchema) -> Report:
    meta = PackageMeta("p", "test", "1", {}, "2026.11.0", None)
    return validate(package_tables(*tables), meta=meta, known_ids={"XX"})


def test_a_column_name_repeated_in_one_universe_fails() -> None:
    report = package_report(data_table("pop_a", "population"), data_table("pop_b", "population"))
    finding = find(report, "column_unique_per_universe")
    assert finding is not None
    assert finding.rows == ("population",)
    assert finding.table == "pop_a, pop_b"


def test_the_same_name_in_the_two_universes_is_fine() -> None:
    report = package_report(
        data_table("pop", "population"),
        data_table("pop_series", "population", universe="historic", key=("id", "year")),
    )
    assert find(report, "column_unique_per_universe") is None


def test_id_and_year_are_not_data_columns() -> None:
    report = package_report(
        data_table("a", "x", universe="historic", key=("id", "year")),
        data_table("b", "y", universe="historic", key=("id", "year")),
    )
    assert find(report, "column_unique_per_universe") is None


def test_identity_and_underscore_tables_are_not_data_tables() -> None:
    alias = schema("aliases", ("alias",), text("alias", False), text("source"))
    other = data_table("other", "source")
    report = package_report(alias, other)
    assert find(report, "column_unique_per_universe") is None


def test_the_spine_is_exempt_from_the_column_rule() -> None:
    a = data_table("admin_a", "admin_level")
    b = data_table("admin_b", "admin_level")
    data = package_tables(a, b)
    assert find(validate(data, meta=META, spine=True), "column_unique_per_universe") is None


def test_string_dtype_is_used_by_the_helpers() -> None:
    assert text("x").pandas_dtype() == string_dtype()
