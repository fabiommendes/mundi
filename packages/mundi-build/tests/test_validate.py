"""Tests for the build-time validators: one failing and one passing fixture per rule."""

import time
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, NamedTuple

import numpy as np
import pandas as pd
import pytest
from mundi_build.codec import decode, encode
from mundi_build.schema import ColumnSpec, SchemaError, TableSchema, string_dtype
from mundi_build.validate import Finding, Report, ValidationError, validate
from mundi_build.writer import (
    LoadedTables,
    NamespaceSpec,
    PackageMeta,
    ProvRecord,
    RelationSpec,
    TableInput,
)

META = PackageMeta(
    package="mundi-data-test",
    provider="test",
    data_version="2026.11.0",
    built_against={"mundi-spine": "2026.11.0"},
    built_against_spine="2026.11.0",
    edge_hash=None,
)
PROV = [ProvRecord(1, "src-a", "2020-01-01", "observed")]
TYPES = (
    "world",
    "continent",
    "m49_area",
    "country",
    "withdrawn_country",
    "subdivision",
    "municipality",
    "district",
    "country_group",
    "city",
)
REGION = TableSchema(
    "region",
    ("id",),
    (
        ColumnSpec("id", "string", nullable=False),
        ColumnSpec("name", "string"),
        ColumnSpec("type", "category", nullable=False, levels=TYPES),
        ColumnSpec("country_id", "string"),
        ColumnSpec("admin_level", "Int64"),
        ColumnSpec("valid_to", "date"),
    ),
)
RELATION = TableSchema(
    "relation",
    ("child", "parent", "relation"),
    (
        ColumnSpec("child", "string", nullable=False),
        ColumnSpec("parent", "string", nullable=False),
        ColumnSpec("relation", "string", nullable=False),
    ),
)
ALIASES = TableSchema(
    "aliases",
    ("alias", "kind", "id"),
    (
        ColumnSpec("alias", "string", nullable=False),
        ColumnSpec("kind", "string", nullable=False),
        ColumnSpec("id", "string", nullable=False),
    ),
)
PARTIAL = TableSchema(
    "partial_levels",
    ("country", "admin_level"),
    (
        ColumnSpec("country", "string", nullable=False),
        ColumnSpec("admin_level", "Int64", nullable=False),
        ColumnSpec("reason", "string", nullable=False),
    ),
)
POP = TableSchema(
    "pop",
    ("id", "year"),
    (
        ColumnSpec("id", "string", nullable=False),
        ColumnSpec("year", "Int64", nullable=False),
        ColumnSpec("pop", "Int64"),
    ),
    fill_policy="sum_children(default)",
)
RELATIONS = [
    RelationSpec("default", "partition", "mundi", "Administrative tree."),
    RelationSpec("continent", "overlay", "mundi", "Continents."),
    RelationSpec("territorial_overlap", "overlay", "mundi", "Overlaps."),
    RelationSpec("cir", "partition", "test", "Health regions."),
    RelationSpec("member", "overlay", "test", "Country to group."),
    RelationSpec("city_country", "overlay", "test", "City to country."),
]
MUN = NamespaceSpec(
    scope="BR",
    system="MUN",
    shape_class="digits",
    min_len=7,
    max_len=7,
    admin_level=2,
    region_type="municipality",
    authority="IBGE",
    owner="test",
    doc="Municipalities.",
)
MUN6 = NamespaceSpec(
    scope="BR",
    system="MUN6",
    shape_class="digits",
    min_len=6,
    max_len=6,
    alias_only=True,
    authority="DATASUS",
    owner="test",
    doc="Alias only.",
)
WESP = NamespaceSpec(
    scope="XX",
    system="WESP",
    shape_class="upper",
    min_len=2,
    max_len=8,
    region_type="country_group",
    authority="UN DESA",
    owner="test",
    doc="Country groups.",
)
WUP = NamespaceSpec(
    scope="XX",
    system="WUP",
    shape_class="digits",
    min_len=1,
    max_len=5,
    region_type="city",
    authority="UN DESA",
    owner="test",
    doc="Cities.",
)
DF_MUN = "BR-MUN:5300108"
SAO_PAULO = "XX-WUP:7303"
BRASILIA = "XX-WUP:2551"
LDC = "XX-WESP:LDC"
SIDS = "XX-WESP:SIDS"
KNOWN = {"XX", "BR", "BR-DF", "BR-AC"}


class R(NamedTuple):
    """A region row: id, type, country, admin level, retired flag."""

    id: str
    type: str
    country: str | None = None
    level: int | None = None
    retired: bool = False


def make(schema: TableSchema, **columns: list[Any]) -> pd.DataFrame:
    """A frame with the schema's dtypes; columns not given are all NA. ``_prov`` is 1."""
    size = len(next(iter(columns.values())))
    data: dict[str, pd.Series] = {}  # pyright: ignore[reportMissingTypeArgument, reportUnknownVariableType]
    for spec in schema.columns:
        values = columns.get(spec.name, [None] * size)
        if spec.dtype == "date":
            stamps = pd.to_datetime(pd.Series(values, dtype=object))
            data[spec.name] = stamps.astype("datetime64[s]")
        else:
            data[spec.name] = pd.Series(values, dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
    data["_prov"] = pd.Series([1] * size, dtype="Int64")
    return pd.DataFrame(data)


def regions(*rows: R) -> TableInput:
    frame = make(
        REGION,
        id=[r.id for r in rows],
        name=[r.id for r in rows],
        type=[r.type for r in rows],
        country_id=[r.country for r in rows],
        admin_level=[r.level for r in rows],
        valid_to=["2020-01-01" if r.retired else None for r in rows],
    )
    return TableInput(REGION, frame)


def relation_frame(*rows: tuple[str, str, str]) -> pd.DataFrame:
    return make(
        RELATION,
        child=[r[0] for r in rows],
        parent=[r[1] for r in rows],
        relation=[r[2] for r in rows],
    )


def edges(*rows: tuple[str, str, str]) -> TableInput:
    return TableInput(RELATION, relation_frame(*rows))


def pop_table(rows: Sequence[tuple[str, int, int | None]], schema: TableSchema = POP) -> TableInput:
    frame = make(
        schema,
        id=[r[0] for r in rows],
        year=[r[1] for r in rows],
        pop=[r[2] for r in rows],
    )
    return TableInput(schema, frame)


def loaded(
    *tables: TableInput,
    namespaces: list[NamespaceSpec] | None = None,
    relations: list[RelationSpec] | None = None,
) -> LoadedTables:
    return LoadedTables(
        list(tables),
        PROV,
        [MUN, MUN6] if namespaces is None else namespaces,
        RELATIONS if relations is None else relations,
    )


def check(data: LoadedTables, **kwargs: Any) -> Report:
    options: dict[str, Any] = {"meta": META, "known_ids": KNOWN}
    options.update(kwargs)
    return validate(data, **options)


def rules(report: Report) -> set[str]:
    return {f.rule for f in report.errors}


def finding(report: Report, rule: str, table: str | None = None) -> Finding:
    found = [f for f in report.errors if f.rule == rule and table in (None, f.table)]
    assert found, f"no {rule} finding in {[(f.rule, f.table) for f in report.errors]}"
    return found[0]


def clean_package(*extra: TableInput) -> LoadedTables:
    """One municipality under the known state ``BR-DF``."""
    return loaded(
        regions(R(DF_MUN, "municipality", "BR", 2)),
        edges((DF_MUN, "BR-DF", "default")),
        *extra,
    )


def test_a_region_table_without_parent_id_is_a_warning() -> None:
    (found,) = [w for w in check(clean_package()).warnings if w.rule == "derived_consistent"]
    assert found.rows == (DF_MUN,) and "parent_id" in found.message


# ------------------------------------------------------------------- spine fixtures


def spine_tables(
    rows: list[R],
    links: list[tuple[str, str, str]],
    *,
    continents: bool = True,
) -> list[TableInput]:
    """A spine: XX, two continents, every country under XX and (by default) in a continent."""
    base = [R("XX", "world"), R("XAS", "continent"), R("XEU", "continent")]
    countries = [r.id for r in rows if r.type == "country"]
    default = [(c, "XX", "default") for c in countries]
    continent = [(c, "XAS", "continent") for c in countries] if continents else []
    return [regions(*base, *rows), edges(*default, *continent, *links)]


def spine_check(
    rows: list[R],
    links: list[tuple[str, str, str]],
    *extra: TableInput,
    continents: bool = True,
) -> Report:
    data = loaded(*spine_tables(rows, links, continents=continents), *extra, namespaces=[])
    return check(data, spine=True, known_ids=())


JP = [
    R("JP", "country", "JP", 0),
    R("JP-01", "subdivision", "JP", 1),
    R("JP-02", "subdivision", "JP", 1),
]
JP_LINKS = [("JP-01", "JP", "default"), ("JP-02", "JP", "default")]
BE = [
    R("BE", "country", "BE", 0),
    R("BE-VLG", "subdivision", "BE", 1),
    R("BE-WAL", "subdivision", "BE", 1),
    R("BE-BRU", "subdivision", "BE", 1),
    R("BE-VAN", "subdivision", "BE", 2),
    R("BE-WLG", "subdivision", "BE", 2),
]
BE_LINKS = [
    ("BE-VLG", "BE", "default"),
    ("BE-WAL", "BE", "default"),
    ("BE-BRU", "BE", "default"),
    ("BE-VAN", "BE-VLG", "default"),
    ("BE-WLG", "BE-WAL", "default"),
]


def coverage(report: Report) -> list[tuple[str, int, str]]:
    frame = report.level_coverage
    return list(
        zip(
            frame["country"].tolist(),
            frame["admin_level"].tolist(),
            frame["leaf_id"].tolist(),
            strict=True,
        )
    )


# ----------------------------------------------------------------- Report and errors


def test_empty_input_is_ok() -> None:
    report = check(loaded(namespaces=[], relations=[]))
    assert report.ok
    assert report.errors == [] and report.warnings == []
    assert list(report.level_coverage.columns) == ["country", "admin_level", "leaf_id"]
    report.raise_for_errors()


def test_clean_package_passes() -> None:
    report = check(clean_package())
    assert report.ok, report.errors
    assert coverage(report) == []


def test_raise_for_errors_carries_findings_and_truncates_rows() -> None:
    frame = make(POP, id=["BR"] * 8, year=[2020] * 8, pop=[1] * 8)
    report = check(loaded(TableInput(POP, frame)))
    assert not report.ok
    with pytest.raises(ValidationError) as caught:
        report.raise_for_errors()
    error = caught.value
    assert error.errors == report.errors
    assert any(f.rule == "unique_key" for f in error.errors)
    text = str(error)
    assert "[unique_key] pop" in text
    two_findings = ValidationError(
        [Finding("orphan", "relation", tuple(f"X{i}" for i in range(9)), "bad ids")]
    )
    assert "'X0'" in str(two_findings) and "'X4'" in str(two_findings)
    assert "'X5'" not in str(two_findings) and "+4 more" in str(two_findings)


# ----------------------------------------------------------------------- unique keys


def test_unique_key_fails_on_duplicates() -> None:
    frame = make(POP, id=["BR", "BR", "AC"], year=[2020, 2020, 2020], pop=[1, 2, 3])
    report = check(loaded(TableInput(POP, frame)), known_ids={"BR", "AC"})
    found = finding(report, "unique_key", "pop")
    assert found.rows == (("BR", 2020),)


def test_unique_key_single_column_rows_are_scalars() -> None:
    table = regions(R(DF_MUN, "municipality", "BR", 2), R(DF_MUN, "municipality", "BR", 2))
    assert finding(check(loaded(table)), "unique_key", "region").rows == (DF_MUN,)


def test_unique_key_passes_with_distinct_keys() -> None:
    frame = make(POP, id=["BR", "BR"], year=[2020, 2021], pop=[1, 2])
    assert check(loaded(TableInput(POP, frame))).ok


# --------------------------------------------------------------- ids: grammar, shape


def test_f1_link_to_six_digit_id_fails_grammar_and_orphan() -> None:
    data = clean_package()
    link = edges((DF_MUN, "BR-DF", "default"), ("BR-110001", "BR-DF", "default"))
    report = check(replace(data, tables=[data.tables[0], link]))
    assert finding(report, "id_grammar", "relation").rows == ("BR-110001",)
    assert "orphan" in rules(report)


def test_id_namespace_fails_on_wrong_shape_and_alias_only_prefix() -> None:
    short = regions(R("BR-MUN:530010", "municipality", "BR", 2))
    assert finding(check(loaded(short)), "id_namespace", "region").rows == ("BR-MUN:530010",)
    alias_only = regions(R("BR-MUN6:530010", "municipality", "BR", 2))
    assert finding(check(loaded(alias_only)), "id_namespace", "region").rows == ("BR-MUN6:530010",)


def test_id_namespace_fails_for_unknown_iso_id_in_a_package() -> None:
    data = clean_package()
    link = edges((DF_MUN, "ZZ-ZZ", "default"))
    report = check(replace(data, tables=[data.tables[0], link]))
    assert finding(report, "id_namespace", "relation").rows == ("ZZ-ZZ",)


def test_id_namespace_passes_for_known_ids_and_disambiguated_ids() -> None:
    rows = [R(DF_MUN, "municipality", "BR", 2), R("BR-MUN:5300108~2031", "municipality", "BR", 2)]
    data = loaded(
        regions(*rows),
        edges((DF_MUN, "BR-DF", "default"), ("BR-MUN:5300108~2031", "BR-DF", "default")),
    )
    assert check(data).ok


def test_ids_of_a_namespace_need_the_namespace_only_when_not_known() -> None:
    data = clean_package()
    assert check(data, known_ids=KNOWN | {"BR-MUN:5300108"}).ok


def test_data_table_ids_follow_the_same_rules() -> None:
    table = pop_table([("BR-110001", 2020, 1), ("BR-DF", 2020, 2)])
    report = check(clean_package(table))
    assert finding(report, "id_grammar", "pop").rows == ("BR-110001",)
    assert finding(report, "orphan", "pop").rows == ("BR-110001",)


# ------------------------------------------------------------------------- orphans


def test_orphan_relation_endpoint_and_data_id_fail() -> None:
    data = clean_package(pop_table([("BR-MUN:1111111", 2020, 1)]))
    link = edges((DF_MUN, "BR-DF", "default"), ("BR-MUN:2222222", DF_MUN, "default"))
    report = check(replace(data, tables=[data.tables[0], link, data.tables[2]]))
    assert finding(report, "orphan", "relation").rows == ("BR-MUN:2222222",)
    assert finding(report, "orphan", "pop").rows == ("BR-MUN:1111111",)


def test_orphan_passes_when_ids_are_regions_or_known() -> None:
    assert check(clean_package(pop_table([(DF_MUN, 2020, 1), ("BR-DF", 2020, 2)]))).ok


# ------------------------------------------------------------------------- aliases


def test_alias_must_target_an_own_region() -> None:
    def aliases(*ids: str) -> TableInput:
        frame = make(
            ALIASES,
            alias=[f"a{i}" for i in range(len(ids))],
            kind=["alternate_code"] * len(ids),
            id=list(ids),
        )
        return TableInput(ALIASES, frame)

    assert check(clean_package(aliases(DF_MUN))).ok
    report = check(clean_package(aliases(DF_MUN, "BR-DF")))
    assert finding(report, "alias_owner", "aliases").rows == ("BR-DF",)


# ------------------------------------------------------------------ foreign key rule


def test_country_id_must_be_a_country_region() -> None:
    rows = [*JP, R("JP-03", "subdivision", "ZZ", 1), R("JP-04", "subdivision", "JP-01", 1)]
    report = spine_check(rows, [*JP_LINKS, ("JP-03", "JP", "default"), ("JP-04", "JP", "default")])
    found = [f for f in report.errors if f.rule == "foreign_key"]
    assert {r for f in found for r in f.rows} == {"ZZ", "JP-01"}
    assert spine_check(JP, JP_LINKS).ok


# --------------------------------------------------- relations: declared, cycle, parents


def test_relation_must_be_declared() -> None:
    data = clean_package()
    link = edges((DF_MUN, "BR-DF", "default"), (DF_MUN, "BR-AC", "bogus"))
    report = check(replace(data, tables=[data.tables[0], link]))
    assert finding(report, "relation_declared", "relation").rows == ("bogus",)
    assert check(clean_package()).ok


def test_relation_declared_accepts_known_relations() -> None:
    data = loaded(
        regions(R(DF_MUN, "municipality", "BR", 2)),
        edges((DF_MUN, "BR-DF", "default")),
        relations=[],
    )
    assert "relation_declared" in rules(check(data))
    assert check(data, known_relations=RELATIONS).ok


def test_default_cycle_fails_and_a_tree_passes() -> None:
    rows = [R("AA-A1", "subdivision"), R("AA-A2", "subdivision"), R("AA-A3", "subdivision")]
    cycle = [
        ("AA-A1", "AA-A2", "default"),
        ("AA-A2", "AA-A3", "default"),
        ("AA-A3", "AA-A1", "default"),
    ]
    assert finding(spine_check(rows, cycle), "default_cycle").rows == ("AA-A1", "AA-A2", "AA-A3")
    loop = spine_check(rows, [("AA-A1", "AA-A1", "default")])
    assert finding(loop, "default_cycle").rows == ("AA-A1",)
    tree = [("AA-A1", "AA-A2", "default"), ("AA-A2", "AA-A3", "default")]
    assert "default_cycle" not in rules(spine_check(rows, tree))


def test_cycle_through_the_known_hierarchy_is_found() -> None:
    known = relation_frame(("AA", "BR-MUN:5300108", "default"))
    data = loaded(
        regions(R(DF_MUN, "municipality", "BR", 2)),
        edges((DF_MUN, "AA", "default")),
    )
    report = check(data, known_ids=KNOWN | {"AA"}, known_tables={"relation": known})
    assert "default_cycle" in rules(report)


def test_other_relation_cycle_uses_its_own_rule() -> None:
    rows = [R("AA-A1", "subdivision"), R("AA-A2", "subdivision")]
    cycle = [("AA-A1", "AA-A2", "territorial_overlap"), ("AA-A2", "AA-A1", "territorial_overlap")]
    report = spine_check(rows, cycle)
    assert finding(report, "relation_cycle").rows == ("AA-A1", "AA-A2")
    assert "default_cycle" not in rules(report)


def test_partition_child_has_one_parent_but_an_overlay_may_have_many() -> None:
    rows = [R("AA-A1", "subdivision"), R("AA-A2", "subdivision"), R("AA-A3", "subdivision")]
    two = [("AA-A1", "AA-A2", "default"), ("AA-A1", "AA-A3", "default")]
    assert finding(spine_check(rows, two), "partition_single_parent").rows == ("AA-A1",)
    overlay = [("AA-A1", "AA-A2", "continent"), ("AA-A1", "AA-A3", "continent")]
    assert "partition_single_parent" not in rules(spine_check(rows, overlay))


# ------------------------------------------------------------------ dtypes, nullability


def test_f9_unsigned_column_fails() -> None:
    table = pop_table([(DF_MUN, 2020, 1)])
    frame = table.frame.assign(pop=np.array([1], dtype="uint32"))
    report = check(clean_package(TableInput(POP, frame)))
    found = finding(report, "dtype", "pop")
    assert found.rows == ("pop",) and "uint32" in found.message and "banned" in found.message


def test_narrow_signed_and_plain_int64_fail() -> None:
    frame = pop_table([(DF_MUN, 2020, 1)]).frame
    for dtype in ("int32", "int64"):
        report = check(clean_package(TableInput(POP, frame.assign(pop=np.array([1], dtype=dtype)))))
        assert finding(report, "dtype", "pop").rows == ("pop",)
    assert check(clean_package(pop_table([(DF_MUN, 2020, 1)]))).ok


def test_non_nullable_column_with_na_fails() -> None:
    frame = make(POP, id=[DF_MUN, None], year=[2020, 2020], pop=[1, 2])
    report = check(clean_package(TableInput(POP, frame)))
    found = finding(report, "dtype", "pop")
    assert found.rows == (1,)


def test_missing_and_unexpected_columns_fail() -> None:
    frame = pop_table([(DF_MUN, 2020, 1)]).frame.drop(columns=["pop"]).assign(extra=1)
    report = check(clean_package(TableInput(POP, frame)))
    assert finding(report, "dtype", "pop").rows == ("pop", "extra")


def test_nan_in_a_float_column_fails() -> None:
    schema = TableSchema(
        "ratio",
        ("id",),
        (ColumnSpec("id", "string", nullable=False), ColumnSpec("v", "Float64")),
    )
    values = pd.arrays.FloatingArray(np.array([np.nan, 1.0]), np.array([False, False]))
    frame = pd.DataFrame(
        {
            "id": pd.Series([DF_MUN, "BR-DF"], dtype=string_dtype()),
            "v": pd.Series(values),
            "_prov": pd.Series([1, 1], dtype="Int64"),
        }
    )
    report = check(clean_package(TableInput(schema, frame)))
    assert finding(report, "dtype", "ratio").rows == (0,)


# ----------------------------------------------------------------------- reserved names


def test_reserved_names_fail_in_data_tables_but_id_is_allowed() -> None:
    schema = TableSchema(
        "wpp",
        ("id",),
        (
            ColumnSpec("id", "string", nullable=False),
            ColumnSpec("name", "string"),
            ColumnSpec("admin_level", "Int64"),
            ColumnSpec("population", "Int64"),
        ),
    )
    frame = make(schema, id=[DF_MUN], name=["x"], admin_level=[1], population=[1])
    report = check(clean_package(TableInput(schema, frame)))
    assert finding(report, "reserved_name", "wpp").rows == ("admin_level", "name")
    clean = TableSchema(
        "wpp",
        ("id",),
        (ColumnSpec("id", "string", nullable=False), ColumnSpec("population", "Int64")),
    )
    assert check(clean_package(TableInput(clean, make(clean, id=[DF_MUN], population=[1])))).ok


def test_reserved_names_do_not_apply_to_identity_tables_or_the_spine() -> None:
    assert check(clean_package()).ok  # region exports type, admin_level, ...
    assert spine_check(JP, JP_LINKS).ok


def test_double_underscore_and_operator_names_are_refused_by_the_schema() -> None:
    with pytest.raises(SchemaError):
        ColumnSpec("a__b", "string")
    with pytest.raises(SchemaError):
        ColumnSpec("gt", "Int64")


def test_provider_id_may_not_contain_double_underscore_or_be_an_operator() -> None:
    for provider in ("a__b", "isnull"):
        report = check(clean_package(), meta=replace(META, provider=provider))
        assert finding(report, "reserved_name", "_mundi_meta").rows == (provider,)
    assert check(clean_package(), meta=replace(META, provider="wpp")).ok


# ----------------------------------------------------------------- type = country


def test_country_type_outside_the_spine_fails() -> None:
    data = loaded(regions(R("XX-WB:XKX", "country", None, 0)), namespaces=[])
    namespaces = [
        NamespaceSpec(
            scope="XX",
            system="WB",
            shape_class="upper",
            min_len=3,
            max_len=3,
            region_type="district",
            authority="WB",
            owner="test",
            doc="d",
        )
    ]
    report = check(replace(data, namespaces=namespaces))
    assert finding(report, "country_outside_spine", "region").rows == ("XX-WB:XKX",)


def test_country_type_in_the_spine_passes() -> None:
    assert spine_check(JP, JP_LINKS).ok


def test_namespace_with_region_type_country_fails_outside_the_spine() -> None:
    ns = replace(MUN, region_type="country")
    report = check(replace(clean_package(), namespaces=[ns]))
    assert finding(report, "country_outside_spine", "code_systems").rows == ("BR-MUN:",)


# --------------------------------------------------------------------------- namespaces


def test_reserved_tag_namespace_fails() -> None:
    sus = replace(MUN, system="SUS")
    data = replace(clean_package(), namespaces=[MUN, sus])
    report = check(data, reserved_tags={"SUS"})
    assert finding(report, "namespace_reserved_tag", "code_systems").rows == ("BR-SUS:",)
    assert "namespace_reserved_tag" not in rules(check(clean_package(), reserved_tags={"SUS"}))


def test_namespace_overlapping_a_known_prefix_fails() -> None:
    report = check(clean_package(), known_namespaces=[replace(MUN, owner="other")])
    assert finding(report, "namespace_overlap", "code_systems").rows == ("BR-MUN:",)
    other = replace(MUN, system="OTHER")
    assert check(clean_package(), known_namespaces=[other]).ok


def test_namespace_region_type_must_be_a_level_of_region_type() -> None:
    bad = replace(MUN, region_type="planet")
    report = check(replace(clean_package(), namespaces=[bad]))
    assert finding(report, "namespace_region_type", "code_systems").rows == ("BR-MUN:",)


def test_regions_must_carry_the_type_and_level_of_their_namespace() -> None:
    wrong_type = loaded(
        regions(R(DF_MUN, "district", "BR", 2)), edges((DF_MUN, "BR-DF", "default"))
    )
    assert finding(check(wrong_type), "namespace_region_mismatch").rows == (DF_MUN,)
    wrong_level = loaded(
        regions(R(DF_MUN, "municipality", "BR", 1)), edges((DF_MUN, "BR-DF", "default"))
    )
    assert finding(check(wrong_level), "namespace_region_mismatch").rows == (DF_MUN,)


# ------------------------------------------------------------------------ _mundi_dropped


def dropped_frame(count: int, source: str = "src-a") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "source_id": [source] * count,
            "row": list(range(count)),
            "reason": ["no id"] * count,
            "raw": ["x"] * count,
        }
    )


def sixteen_rows() -> LoadedTables:
    rows = [R(f"BR-MUN:{n:07d}", "municipality", "BR", 2) for n in range(8)]
    links = [(r.id, "BR-DF", "default") for r in rows]
    return loaded(regions(*rows), edges(*links))  # 8 + 8 rows kept from src-a


def test_dropped_fraction_above_the_threshold_fails() -> None:
    report = check(sixteen_rows(), dropped=dropped_frame(4), dropped_thresholds={"src-a": 0.1})
    found = finding(report, "dropped_threshold")
    assert found.rows == ("src-a",) and "4 dropped of 20" in found.message


def test_dropped_fraction_within_the_threshold_only_warns() -> None:
    report = check(sixteen_rows(), dropped=dropped_frame(4), dropped_thresholds={"src-a": 0.1})
    assert not report.ok
    report = check(sixteen_rows(), dropped=dropped_frame(4), dropped_thresholds={"src-a": 0.2})
    assert report.ok
    assert [w.rule for w in report.warnings if w.rule == "dropped_threshold"] == [
        "dropped_threshold"
    ]


def test_dropped_source_without_a_threshold_tolerates_nothing() -> None:
    assert "dropped_threshold" in rules(check(sixteen_rows(), dropped=dropped_frame(1)))
    assert check(sixteen_rows(), dropped=None).ok
    assert check(sixteen_rows(), dropped=dropped_frame(0)).ok


def test_dropped_threshold_outside_zero_one_is_refused() -> None:
    with pytest.raises(ValueError, match="threshold"):
        check(sixteen_rows(), dropped=dropped_frame(1), dropped_thresholds={"src-a": 1.5})


# ----------------------------------------------------------------------- REQ-26 partition


def test_jp_like_one_level_passes_and_its_prefectures_cover_level_two() -> None:
    report = spine_check(JP, JP_LINKS)
    assert report.ok, report.errors
    assert coverage(report) == [("JP", 2, "JP-01"), ("JP", 2, "JP-02")]


def test_aq_like_without_subdivisions_passes_and_covers_itself() -> None:
    report = spine_check([R("AQ", "country", "AQ", 0)], [])
    assert report.ok, report.errors
    assert coverage(report) == [("AQ", 1, "AQ"), ("AQ", 2, "AQ")]


def test_be_like_leaf_exemption_yields_level_coverage() -> None:
    report = spine_check(BE, BE_LINKS)
    assert report.ok, report.errors
    assert coverage(report) == [("BE", 2, "BE-BRU")]
    assert report.level_coverage["admin_level"].dtype == "Int64"


def test_at22_level_two_sibling_under_the_country_fails_and_is_listed() -> None:
    rows = [*BE, R("BE-ZZZ", "subdivision", "BE", 2)]
    report = spine_check(rows, [*BE_LINKS, ("BE-ZZZ", "BE", "default")])
    found = finding(report, "level_partition", "region")
    assert found.rows == ("BE-ZZZ",) and "BE level 1" in found.message


def test_level_partition_fails_when_a_member_is_nested_in_another() -> None:
    rows = [*JP, R("JP-03", "subdivision", "JP", 1)]
    report = spine_check(rows, [*JP_LINKS, ("JP-03", "JP-01", "default")])
    assert finding(report, "level_partition").rows == ("JP-03",)


def test_level_partition_fails_when_children_exist_but_no_member_below() -> None:
    rows = [R("BE", "country", "BE", 0), R("BE-VAN", "subdivision", "BE", 2)]
    report = spine_check(rows, [("BE-VAN", "BE", "default")])
    assert any("BE" in f.message and "BE-VAN" in f.rows for f in report.errors)


def test_partial_levels_exempts_a_country_and_level() -> None:
    rows = [*BE, R("BE-ZZZ", "subdivision", "BE", 2)]
    links = [*BE_LINKS, ("BE-ZZZ", "BE", "default")]
    exempt = TableInput(
        PARTIAL,
        make(PARTIAL, country=["BE"], admin_level=[1], reason=["fixture"]),
    )
    report = spine_check(rows, links, exempt)
    assert "level_partition" not in rules(report)


def spine_known(rows: list[R], links: list[tuple[str, str, str]]) -> dict[str, pd.DataFrame]:
    tables = spine_tables(rows, links)
    return {"region": tables[0].frame, "relation": tables[1].frame}


BR_SPINE = [
    R("BR", "country", "BR", 0),
    R("BR-AC", "subdivision", "BR", 1),
    R("BR-DF", "subdivision", "BR", 1),
]
BR_LINKS = [("BR-AC", "BR", "default"), ("BR-DF", "BR", "default")]


def test_package_level_is_checked_against_the_known_spine() -> None:
    known = spine_known(BR_SPINE, BR_LINKS)
    report = check(clean_package(), known_ids=(), known_tables=known)
    assert report.ok, report.errors
    assert coverage(report) == [("BR", 2, "BR-AC")]  # a state without municipalities


def test_package_level_fails_when_members_are_nested() -> None:
    known = spine_known(BR_SPINE, BR_LINKS)
    nested = "BR-MUN:1111111"
    data = loaded(
        regions(R(DF_MUN, "municipality", "BR", 2), R(nested, "municipality", "BR", 2)),
        edges((DF_MUN, "BR-DF", "default"), (nested, DF_MUN, "default")),
    )
    report = check(data, known_ids=(), known_tables=known)
    assert finding(report, "level_partition").rows == (nested,)


def test_package_without_a_declared_level_skips_the_partition_check() -> None:
    known = spine_known(BR_SPINE, BR_LINKS)
    data = replace(clean_package(), namespaces=[replace(MUN, admin_level=None)])
    assert check(data, known_ids=(), known_tables=known).level_coverage.empty


# ------------------------------------------------------------------------ reachability


def test_unreachable_package_region_fails() -> None:
    orphan = "BR-MUN:2222222"
    data = loaded(
        regions(R(DF_MUN, "municipality", "BR", 2), R(orphan, "municipality", "BR", 2)),
        edges((DF_MUN, "BR-DF", "default")),
    )
    assert finding(check(data), "reachability", "region").rows == (orphan,)


def test_a_region_linked_only_through_an_overlay_is_unreachable() -> None:
    data = loaded(
        regions(R(DF_MUN, "municipality", "BR", 2)), edges((DF_MUN, "BR-DF", "continent"))
    )
    assert finding(check(data), "reachability").rows == (DF_MUN,)


def test_chain_of_partition_edges_reaches_the_spine() -> None:
    far = "BR-MUN:1111111"
    data = loaded(
        regions(R(DF_MUN, "municipality", "BR", 2), R(far, "municipality", "BR", 2)),
        edges((DF_MUN, "BR-DF", "default"), (far, DF_MUN, "default")),
    )
    assert "reachability" not in rules(check(data))


def test_the_spine_needs_no_reachability() -> None:
    assert "reachability" not in rules(spine_check(JP, JP_LINKS))


# ------------------------------------------------------------- country groups (REQ-55)


def group_package(*links: tuple[str, str, str], groups: Sequence[str] = (LDC,)) -> LoadedTables:
    return loaded(
        regions(*(R(g, "country_group") for g in groups)),
        edges(*links),
        namespaces=[WESP],
    )


def test_a_country_group_needs_no_partition_parent() -> None:
    data = group_package(("BR", LDC, "member"), ("BR-DF", LDC, "member"))
    report = check(data)
    assert report.ok, report.errors


def test_a_group_member_may_be_a_retired_spine_region() -> None:
    data = group_package(("CSHH", LDC, "member"))
    assert check(data, known_ids=KNOWN | {"CSHH"}).ok


def test_a_group_with_no_member_fails() -> None:
    data = group_package(("BR", LDC, "member"), groups=(LDC, SIDS))
    found = finding(check(data), "group_member", "region")
    assert found.rows == (SIDS,)
    assert "reachability" not in rules(check(data))


def test_a_group_with_no_relation_row_at_all_fails() -> None:
    report = check(loaded(regions(R(LDC, "country_group")), namespaces=[WESP]))
    assert finding(report, "group_member", "region").rows == (LDC,)


def test_a_member_in_an_overlay_of_another_package_does_not_count() -> None:
    data = group_package(("BR", LDC, "continent"))
    assert finding(check(data), "group_member", "region").rows == (LDC,)


def test_a_member_in_a_partition_does_not_count() -> None:
    data = group_package(("BR", LDC, "cir"))
    assert finding(check(data), "group_member", "region").rows == (LDC,)


def test_a_group_member_must_be_a_spine_region() -> None:
    data = loaded(
        regions(R(LDC, "country_group"), R(SIDS, "country_group")),
        edges((SIDS, LDC, "member"), ("BR", SIDS, "member")),
        namespaces=[WESP],
    )
    report = check(data)
    assert finding(report, "group_member", "relation").rows == (SIDS,)
    assert "reachability" not in rules(report)


def test_a_group_member_unknown_to_the_spine_fails() -> None:
    data = group_package(("ZZ", LDC, "member"))
    report = check(data)
    assert finding(report, "group_member", "relation").rows == ("ZZ",)
    assert "orphan" in rules(report)


def test_the_exemption_is_only_for_country_groups() -> None:
    data = loaded(
        regions(R(LDC, "country_group"), R(DF_MUN, "municipality", "BR", 2)),
        edges(("BR", LDC, "member")),
        namespaces=[WESP, MUN],
    )
    assert finding(check(data), "reachability", "region").rows == (DF_MUN,)


# ------------------------------------------------------------------ cities (REQ-55)


def city_package(
    *links: tuple[str, str, str], cities: Sequence[str] = (SAO_PAULO,)
) -> LoadedTables:
    return loaded(
        regions(*(R(c, "city", "BR") for c in cities)),
        edges(*links),
        namespaces=[WUP],
    )


def city_check(data: LoadedTables) -> Report:
    """The spine knows BR, BR-DF, a current country AR and a retired one, CSHH."""
    known = spine_known(
        [
            R("BR", "country", "BR", 0),
            R("BR-DF", "subdivision", "BR", 1),
            R("AR", "country", "AR", 0),
            R("CSHH", "country", "CSHH", 0, retired=True),
        ],
        [("BR-DF", "BR", "default")],
    )
    return check(data, known_ids=KNOWN | {"AR", "CSHH"}, known_tables=known)


def test_a_city_needs_no_partition_parent() -> None:
    report = city_check(city_package((SAO_PAULO, "BR", "city_country")))
    assert report.ok, report.errors


def test_a_city_without_a_country_fails() -> None:
    data = city_package((SAO_PAULO, "BR", "city_country"), cities=(SAO_PAULO, BRASILIA))
    report = city_check(data)
    assert finding(report, "city_country", "region").rows == (BRASILIA,)
    assert "reachability" not in rules(report)


def test_a_city_with_two_countries_fails() -> None:
    data = city_package((SAO_PAULO, "BR", "city_country"), (SAO_PAULO, "AR", "city_country"))
    assert finding(city_check(data), "city_country", "relation").rows == (SAO_PAULO,)


def test_a_city_of_a_subdivision_fails() -> None:
    report = city_check(city_package((SAO_PAULO, "BR-DF", "city_country")))
    assert finding(report, "city_country", "relation").rows == (SAO_PAULO,)


def test_a_city_of_a_retired_country_fails() -> None:
    report = city_check(city_package((SAO_PAULO, "CSHH", "city_country")))
    assert finding(report, "city_country", "relation").rows == (SAO_PAULO,)


def test_an_edge_in_an_overlay_of_another_package_does_not_count() -> None:
    report = city_check(city_package((SAO_PAULO, "BR", "continent")))
    assert finding(report, "city_country", "region").rows == (SAO_PAULO,)


def test_an_edge_in_a_partition_does_not_count() -> None:
    report = city_check(city_package((SAO_PAULO, "BR", "cir")))
    assert finding(report, "city_country", "region").rows == (SAO_PAULO,)


def test_the_city_exemption_does_not_cover_a_municipality() -> None:
    data = loaded(
        regions(R(SAO_PAULO, "city", "BR"), R(DF_MUN, "municipality", "BR", 2)),
        edges((SAO_PAULO, "BR", "city_country")),
        namespaces=[WUP, MUN],
    )
    assert finding(city_check(data), "reachability", "region").rows == (DF_MUN,)


# -------------------------------------------------------------------- continents, F3


def test_current_country_without_a_continent_row_fails() -> None:
    report = spine_check(JP, JP_LINKS, continents=False)
    assert finding(report, "continent_complete", "relation").rows == ("JP",)
    assert spine_check(JP, JP_LINKS).ok


def test_f3_namibia_survives_the_codec_with_its_continent() -> None:
    links = relation_frame(("NA", "XX", "default"), ("NA", "XAF", "continent"))
    region = regions(R("XX", "world"), R("XAF", "continent"), R("NA", "country", "NA", 0))
    region_back = decode(encode(region.frame, REGION), REGION)
    links_back = decode(encode(links, RELATION), RELATION)
    assert "NA" in region_back["id"].tolist()
    assert ("NA", "XAF", "continent") in list(
        zip(links_back["child"], links_back["parent"], links_back["relation"], strict=True)
    )
    data = loaded(TableInput(REGION, region_back), TableInput(RELATION, links_back), namespaces=[])
    report = check(data, spine=True, known_ids=())
    assert report.ok, report.errors
    missing = decode(encode(links.iloc[:1], RELATION), RELATION)
    broken = loaded(TableInput(REGION, region_back), TableInput(RELATION, missing), namespaces=[])
    assert finding(check(broken, spine=True, known_ids=()), "continent_complete").rows == ("NA",)


# ----------------------------------------------------- additivity and fill_relation


SERBIA = [
    R("RS", "country", "RS", 0),
    R("RS-KM", "subdivision", "RS", 1),
    R("XK", "country", "XK", 0),
]
SERBIA_LINKS = [("RS-KM", "RS", "default"), ("XK", "RS-KM", "territorial_overlap")]


def overlap_check(schema: TableSchema, rows: Sequence[tuple[str, int, int | None]]) -> Report:
    known = spine_known(SERBIA, SERBIA_LINKS)
    data = loaded(pop_table(rows, schema), namespaces=[])
    return check(data, known_ids=(), known_tables=known)


def test_at41_values_on_both_sides_of_an_overlap_fail() -> None:
    report = overlap_check(POP, [("RS", 2020, 7_000_000), ("XK", 2020, 1_800_000)])
    found = finding(report, "additivity_overlap", "pop")
    assert found.rows == (("XK", "RS-KM", "pop"),)


def test_values_on_the_ISO_side_region_itself_also_fail() -> None:
    report = overlap_check(POP, [("RS-KM", 2020, 1), ("XK", 2020, 2)])
    assert finding(report, "additivity_overlap").rows == (("XK", "RS-KM", "pop"),)


def test_overlap_basis_lets_both_sides_carry_values() -> None:
    claimant = replace(POP, overlap_basis="claimant")
    assert overlap_check(claimant, [("RS", 2020, 1), ("XK", 2020, 2)]).ok


def test_one_side_only_or_different_years_do_not_double_count() -> None:
    assert "additivity_overlap" not in rules(overlap_check(POP, [("XK", 2020, 2)]))
    split = overlap_check(POP, [("RS", 2020, 1), ("XK", 2021, 2)])
    assert "additivity_overlap" not in rules(split)
    na_side = overlap_check(POP, [("RS", 2020, None), ("XK", 2020, 2)])
    assert "additivity_overlap" not in rules(na_side)


def test_a_complete_source_without_fill_policy_is_checked_too() -> None:
    plain = replace(POP, fill_policy="none")
    report = overlap_check(plain, [("RS", 2020, 1), ("XK", 2020, 2)])
    assert finding(report, "additivity_overlap", "pop").rows == (("XK", "RS-KM", "pop"),)


def test_a_complete_source_with_overlap_basis_passes() -> None:
    plain = replace(POP, fill_policy="none", overlap_basis="claimant")
    assert overlap_check(plain, [("RS", 2020, 1), ("XK", 2020, 2)]).ok


def test_overlap_pairs_of_the_spine_come_from_its_own_relation_table() -> None:
    rows = [
        R("RS", "country", "RS", 0),
        R("RS-KM", "subdivision", "RS", 1),
        R("XK", "country", "XK", 0),
    ]
    data = loaded(
        *spine_tables(rows, SERBIA_LINKS),
        pop_table([("RS", 2020, 1), ("XK", 2020, 2)]),
        namespaces=[],
    )
    report = check(data, spine=True, known_ids=())
    assert finding(report, "additivity_overlap", "pop").rows == (("XK", "RS-KM", "pop"),)


def test_fill_relation_must_be_a_declared_partition() -> None:
    table = pop_table([(DF_MUN, 2020, 1)])
    overlay = replace(POP, fill_policy="sum_children(continent)")
    undeclared = replace(POP, fill_policy="sum_children(nowhere)")
    bad = check(clean_package(pop_table([(DF_MUN, 2020, 1)], overlay)))
    assert finding(bad, "fill_relation", "pop").rows == ("continent",)
    assert "overlay" in finding(bad, "fill_relation").message
    worse = check(clean_package(pop_table([(DF_MUN, 2020, 1)], undeclared)))
    assert "undeclared" in finding(worse, "fill_relation").message
    assert check(clean_package(table)).ok


def with_ref(data: LoadedTables, ref: str) -> LoadedTables:
    return replace(data, prov=[ProvRecord(1, "src-a", ref, "observed")])


def test_sum_children_table_with_a_non_date_ref_fails_naming_the_prov() -> None:
    data = with_ref(clean_package(pop_table([(DF_MUN, 2020, 1)])), "latest")
    found = finding(check(data), "fill_ref_not_date", "pop")
    assert found.rows == (1,)
    assert "latest" in found.message


@pytest.mark.parametrize("ref", ["2020", "2020-07", "2020-07-01"])
def test_sum_children_table_with_a_date_ref_passes(ref: str) -> None:
    data = with_ref(clean_package(pop_table([(DF_MUN, 2020, 1)])), ref)
    assert "fill_ref_not_date" not in rules(check(data))


@pytest.mark.parametrize("ref", ["2020-13", "2020-02-30"])
def test_an_impossible_date_is_not_a_date_ref(ref: str) -> None:
    data = with_ref(clean_package(pop_table([(DF_MUN, 2020, 1)])), ref)
    assert "fill_ref_not_date" in rules(check(data))


def test_table_without_a_fill_policy_is_not_checked_for_the_ref() -> None:
    plain = replace(POP, fill_policy="none")
    data = with_ref(clean_package(pop_table([(DF_MUN, 2020, 1)], plain)), "latest")
    assert "fill_ref_not_date" not in rules(check(data))


# -------------------------------------------------------------------------- performance


def test_six_thousand_regions_and_fifty_thousand_rows_validate_quickly() -> None:
    countries = [f"{a}{b}" for a in "ABCDEFGHIJ" for b in "ABCDEFGHIJKLMNOPQRST"]  # 200
    rows: list[R] = []
    links: list[tuple[str, str, str]] = []
    for code in countries:
        rows.append(R(code, "country", code, 0))
        firsts = [f"{code}-A{n}" for n in range(5)]
        for first in firsts:
            rows.append(R(first, "subdivision", code, 1))
            links.append((first, code, "default"))
        for n in range(24):
            second = f"{code}-B{n:02d}"
            rows.append(R(second, "subdivision", code, 2))
            links.append((second, firsts[n % 5], "default"))
    assert len(rows) == 6000
    ids = [r.id for r in rows]
    years = range(2010, 2019)
    table = pop_table([(i, y, 1) for i in ids for y in years][:50_000])
    data = loaded(*spine_tables(rows, links), table, namespaces=[])
    start = time.perf_counter()
    report = check(data, spine=True, known_ids=())
    elapsed = time.perf_counter() - start
    assert report.ok, report.errors[:3]
    assert elapsed < 2.0, f"validation took {elapsed:.2f}s"
    assert len(report.level_coverage) == 0


# ------------------------------------------------- Breaker round: robustness and gaps


def test_package_partition_cycle_fails() -> None:
    a, b = "BR-MUN:1111111", "BR-MUN:2222222"
    data = loaded(
        regions(R(a, "municipality", "BR", 2), R(b, "municipality", "BR", 2)),
        edges((a, b, "cir"), (b, a, "cir"), (a, "BR-DF", "default"), (b, "BR-DF", "default")),
    )
    assert finding(check(data), "relation_cycle", "relation").rows == (a, b)


def test_deep_chains_do_not_hit_the_recursion_limit() -> None:
    size = 3000
    ids = [f"AA-{np.base_repr(n, 36).zfill(3)}" for n in range(size)]
    rows = [R(i, "subdivision") for i in ids]
    chain = [(ids[n], ids[n - 1], "default") for n in range(1, size)]
    cycles = ("default_cycle", "relation_cycle", "partition_single_parent")
    assert not [f for f in spine_check(rows, chain).errors if f.rule in cycles]
    loop = [*chain, (ids[0], ids[-1], "default")]
    cycle = finding(spine_check(rows, loop), "default_cycle")
    assert len(cycle.rows) == 1000 and "3000 rows" in cycle.message
    muns = [f"BR-MUN:{n:07d}" for n in range(size)]
    package = loaded(
        regions(*[R(m, "municipality", "BR", 2) for m in muns]),
        edges(
            (muns[0], "BR-DF", "cir"),
            *[(muns[n], muns[n - 1], "cir") for n in range(1, size)],
            *[(m, "BR-DF", "default") for m in muns],
        ),
    )
    assert check(package).ok


@pytest.mark.parametrize(
    "bad",
    [
        "BR-MUN:\u0665\u0663\u0660\u0660\u0661\u0660\u0668",  # Arabic-Indic digits
        "BR-MUN:\uff15\uff13\uff10\uff10\uff11\uff10\uff18",  # fullwidth digits
        "br-mun:5300108",
        "BR-MUN:530010",
        "BR-MUN:5300108 ",
        "BR-MUN:5300108\n",
        "BR-MUN:5300108~2031\n",
    ],
)
def test_ids_are_ascii_and_exact(bad: str) -> None:
    data = loaded(regions(R(bad, "municipality", "BR", 2)), edges((bad, "BR-DF", "default")))
    assert rules(check(data)) & {"id_grammar", "id_namespace"}


def test_missing_spine_tables_give_not_checked_warnings() -> None:
    table = pop_table([(DF_MUN, 2020, 1)])
    report = check(clean_package(table))
    flagged = {w.rows[0] for w in report.warnings if w.rule == "not_checked"}
    assert flagged == {"level_partition", "additivity_overlap"}
    known = {
        "region": regions(R("BR-DF", "subdivision", "BR", 1)).frame,
        "relation": relation_frame(),
    }
    report = check(clean_package(table), known_tables=known)
    assert not [w for w in report.warnings if w.rule == "not_checked"]
    bare = check(clean_package(), known_ids=())
    assert any(w.rows == ("reachability",) for w in bare.warnings)
    assert not [w for w in spine_check(JP, JP_LINKS).warnings if w.rule == "not_checked"]


def test_a_source_with_every_row_dropped_is_a_threshold_error() -> None:
    report = check(loaded(), dropped=dropped_frame(3), dropped_thresholds={"src-a": 0.5})
    found = finding(report, "dropped_threshold")
    assert found.rows == ("src-a",) and "3 dropped of 3" in found.message


def test_retired_parent_fails_for_a_current_child() -> None:
    old, new = "BR-MUN:1111111", "BR-MUN:2222222"
    data = loaded(
        regions(R(old, "municipality", "BR", 2, retired=True), R(new, "municipality", "BR", 2)),
        edges((old, "BR-DF", "default"), (new, old, "cir")),
    )
    assert finding(check(data), "retired_parent", "relation").rows == (new,)
    fine = loaded(
        regions(R(old, "municipality", "BR", 2, retired=True), R(new, "municipality", "BR", 2)),
        edges((old, "BR-DF", "default"), (new, "BR-DF", "default")),
    )
    assert "retired_parent" not in rules(check(fine))


def test_overlap_in_disjoint_years_passes_for_the_iso_region_too() -> None:
    assert overlap_check(POP, [("RS-KM", 2005, 1), ("XK", 2020, 2)]).errors == []
