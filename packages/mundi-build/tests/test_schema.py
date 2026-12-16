"""Tests for the schema.toml loader."""

from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from mundi_build.schema import (
    BUILTIN_SCHEMAS,
    CODE_SYSTEMS_SCHEMA,
    DROPPED_SCHEMA,
    PROV_SCHEMA,
    RELATIONS_SCHEMA,
    SQLITE_TYPES,
    ColumnSpec,
    FrameBins,
    SchemaError,
    TableSchema,
    check_exported_key,
    load_schema,
)

GOOD = """
kind = "frame"
universe = "historic"
primary_key = ["id", "year"]
partition_by = "year:10"
fill_policy = "sum_children(default)"
mixed_source = true

[bins]
edges = [0, 5]
open_last = true
columns = ["pop", "other"]

[[columns]]
name = "id"
dtype = "string"
nullable = false
doc = "Region id."

[[columns]]
name = "year"
dtype = "Int64"
nullable = false

[[columns]]
name = "pop"
dtype = "Int64"
unit = "persons"
scale = 1000

[[columns]]
name = "other"
dtype = "Float64"

[[columns]]
name = "income"
dtype = "category"
levels = ["LMC", "UMC"]
"""

ID_COLUMN = '[[columns]]\nname = "id"\ndtype = "string"\n'


def write(tmp_path: Path, text: str, name: str = "pop.schema.toml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def table(extra: str = "", columns: str = ID_COLUMN) -> str:
    return f'primary_key = ["id"]\n{extra}\n{columns}'


def test_load_full_schema(tmp_path: Path) -> None:
    schema = load_schema(write(tmp_path, GOOD))
    assert schema.name == "pop"
    assert schema.kind == "frame"
    assert schema.universe == "historic"
    assert schema.primary_key == ("id", "year")
    assert schema.bins == FrameBins(edges=(0, 5), open_last=True, columns=("pop", "other"))
    assert schema.partition_by == "year:10"
    assert schema.fill_policy == "sum_children(default)"
    assert schema.fill_relation == "default"
    assert schema.mixed_source and not schema.mixed_ref
    assert schema.column("pop") == ColumnSpec(
        "pop", "Int64", nullable=True, unit="persons", scale=1000
    )
    assert schema.column("id").nullable is False
    assert schema.column("id").doc == "Region id."
    assert schema.column("income").levels == ("LMC", "UMC")


def test_defaults(tmp_path: Path) -> None:
    schema = load_schema(write(tmp_path, table()))
    assert (schema.kind, schema.universe, schema.fill_policy) == ("table", "region", "none")
    assert schema.bins is None and schema.partition_by is None
    assert not schema.mixed_source and not schema.mixed_ref


def test_overlap_and_territory_basis(tmp_path: Path) -> None:
    extra = 'overlap_basis = "claimant"\nterritory_basis = "as_reported"'
    schema = load_schema(write(tmp_path, table(extra)))
    assert (schema.overlap_basis, schema.territory_basis) == ("claimant", "as_reported")
    plain = load_schema(write(tmp_path, table()))
    assert plain.overlap_basis is None and plain.territory_basis is None


@pytest.mark.parametrize("key", ["overlap_basis", "territory_basis"])
def test_basis_rejects_unknown_value(tmp_path: Path, key: str) -> None:
    with pytest.raises(SchemaError, match=key):
        load_schema(write(tmp_path, table(f'{key} = "bogus"')))


def test_prov_is_a_reserved_column_name(tmp_path: Path) -> None:
    columns = ID_COLUMN + '\n[[columns]]\nname = "_prov"\ndtype = "Int64"\n'
    with pytest.raises(SchemaError, match="_prov"):
        load_schema(write(tmp_path, table(columns=columns)))


def test_pandas_dtypes_are_exact(tmp_path: Path) -> None:
    dtypes = load_schema(write(tmp_path, GOOD)).pandas_dtypes()
    string = dtypes["id"]
    assert isinstance(string, pd.StringDtype)
    assert string.storage == "python"
    assert string.na_value is pd.NA
    assert dtypes["year"] == pd.Int64Dtype()
    assert dtypes["income"] == pd.CategoricalDtype(["LMC", "UMC"])
    assert list(dtypes) == ["id", "year", "pop", "other", "income", "_prov"]
    assert dtypes["_prov"] == pd.Int64Dtype()


def test_every_dtype_maps_to_sqlite() -> None:
    assert SQLITE_TYPES == {
        "Int64": "INTEGER",
        "Float64": "REAL",
        "string": "TEXT",
        "boolean": "INTEGER",
        "category": "TEXT",
        "date": "TEXT",
        "wkb": "BLOB",
    }
    for dtype in SQLITE_TYPES:
        spec = ColumnSpec("c", dtype, levels=("a",) if dtype == "category" else ())
        assert spec.pandas_dtype() is not None


@pytest.mark.parametrize(
    "dtype", ["uint8", "UInt8", "Int8", "Int16", "Int32", "int64", "float32", "Float32", "object"]
)
def test_rejects_banned_dtypes(tmp_path: Path, dtype: str) -> None:
    columns = f'[[columns]]\nname = "id"\ndtype = "{dtype}"\n'
    with pytest.raises(SchemaError, match="not allowed"):
        load_schema(write(tmp_path, table(columns=columns)))


def test_rejects_unknown_primary_key(tmp_path: Path) -> None:
    text = table().replace('["id"]', '["id", "nope"]')
    with pytest.raises(SchemaError, match="'nope' not found"):
        load_schema(write(tmp_path, text))


@pytest.mark.parametrize(
    "name", ["a__b", "__x", "eq", "ne", "gt", "ge", "lt", "le", "in", "isnull"]
)
def test_rejects_reserved_column_names(tmp_path: Path, name: str) -> None:
    columns = f'[[columns]]\nname = "{name}"\ndtype = "Int64"\n'
    text = table(columns=columns).replace('["id"]', f'["{name}"]')
    with pytest.raises(SchemaError):
        load_schema(write(tmp_path, text))


def test_rejects_frame_without_bins(tmp_path: Path) -> None:
    with pytest.raises(SchemaError, match="must declare bins"):
        load_schema(write(tmp_path, table('kind = "frame"')))


def test_rejects_bins_on_table() -> None:
    columns = (ColumnSpec("id", "string"),)
    with pytest.raises(SchemaError, match="only frames"):
        TableSchema("t", ("id",), columns, bins=FrameBins((0, 5), False, ("x",)))


@pytest.mark.parametrize("edges", [(0,), (5, 0), (0, 0, 5), (-1, 5)])
def test_rejects_bad_bin_edges(edges: tuple[int, ...]) -> None:
    with pytest.raises(SchemaError):
        FrameBins(edges, False, ("a",) * (len(edges) - 1))


def test_rejects_bad_category_levels() -> None:
    with pytest.raises(SchemaError, match="needs levels"):
        ColumnSpec("c", "category")
    with pytest.raises(SchemaError, match="only category"):
        ColumnSpec("c", "string", levels=("a",))
    with pytest.raises(SchemaError, match="duplicate"):
        ColumnSpec("c", "category", levels=("a", "a"))
    with pytest.raises(SchemaError, match="NFC"):
        ColumnSpec("c", "category", levels=("São",))


@pytest.mark.parametrize("char", ["\x00", "\t", "\x1f", "\x7f", "\x80", "\x9f"])
def test_rejects_control_characters_in_levels(char: str) -> None:
    with pytest.raises(SchemaError, match="control character"):
        ColumnSpec("c", "category", levels=("ok", f"a{char}b"))


def test_accepts_cr_lf_and_printable_unicode_in_levels() -> None:
    spec = ColumnSpec("c", "category", levels=("a\nb", "a\r\nb", "São", " "))
    assert len(spec.levels) == 4


def test_rejects_scale_on_non_integer() -> None:
    with pytest.raises(SchemaError, match="Int64"):
        ColumnSpec("c", "Float64", scale=1000)
    with pytest.raises(SchemaError, match="positive"):
        ColumnSpec("c", "Int64", scale=0)


def test_rejects_malformed_files(tmp_path: Path) -> None:
    with pytest.raises(SchemaError, match="invalid TOML"):
        load_schema(write(tmp_path, "primary_key = ["))
    with pytest.raises(SchemaError, match="unknown keys"):
        load_schema(write(tmp_path, table('colour = "red"')))
    with pytest.raises(SchemaError, match="unknown keys"):
        load_schema(write(tmp_path, table(columns=ID_COLUMN + "x = 1\n")))
    with pytest.raises(SchemaError, match="schema.toml"):
        load_schema(write(tmp_path, table(), name="pop.toml"))
    with pytest.raises(SchemaError, match="does not match"):
        load_schema(write(tmp_path, table('name = "other"')))
    with pytest.raises(SchemaError, match="columns"):
        load_schema(write(tmp_path, 'primary_key = ["id"]'))
    with pytest.raises(SchemaError, match="kind"):
        load_schema(write(tmp_path, table('kind = "cube"')))
    with pytest.raises(SchemaError, match="universe"):
        load_schema(write(tmp_path, table('universe = "moon"')))
    with pytest.raises(SchemaError, match="duplicate column"):
        load_schema(write(tmp_path, table(columns=ID_COLUMN * 2)))
    with pytest.raises(SchemaError, match="edges"):
        text = 'kind = "frame"\n[bins]\nedges = [0, "x"]\nopen_last = false\ncolumns = ["a"]\n'
        load_schema(write(tmp_path, 'primary_key = ["id"]\n' + text + ID_COLUMN))


@pytest.mark.parametrize("partition_by", ["nope", "id:10", "year:0", "year:x"])
def test_rejects_bad_partition_by(partition_by: str) -> None:
    columns = (ColumnSpec("id", "string"), ColumnSpec("year", "Int64"))
    with pytest.raises(SchemaError):
        TableSchema("t", ("id",), columns, partition_by=partition_by)


@pytest.mark.parametrize("dtype", ["Float64", "wkb"])
def test_rejects_float_and_wkb_primary_keys(dtype: str) -> None:
    columns = (ColumnSpec("k", dtype, nullable=False), ColumnSpec("v", "Int64"))
    with pytest.raises(SchemaError, match="cannot be keys"):
        TableSchema("t", ("k",), columns)
    with pytest.raises(SchemaError, match="cannot be keys"):
        TableSchema("t", ("v", "k"), columns)


@pytest.mark.parametrize("dtype", ["Int64", "string", "boolean", "date"])
def test_accepts_other_primary_key_dtypes(dtype: str) -> None:
    schema = TableSchema("t", ("k",), (ColumnSpec("k", dtype, nullable=False),))
    assert schema.primary_key == ("k",)


def simple(**kwargs: Any) -> TableSchema:
    columns = (ColumnSpec("id", "string"), ColumnSpec("year", "Int64", nullable=False))
    return TableSchema("t", kwargs.pop("primary_key", ("id",)), columns, **kwargs)


@pytest.mark.parametrize("policy", ["bogus", "", "None", "sum_children", "sum_children()",
                                    "sum_children(Default)", "sum_children(a-b)",
                                    "sum_children(1a)", "sum_children(a) ", "sum_children(a)x"])  # fmt: skip
def test_rejects_free_text_fill_policy(policy: str) -> None:
    with pytest.raises(SchemaError, match="fill_policy"):
        simple(fill_policy=policy)


def test_fill_relation_is_parsed() -> None:
    assert simple().fill_relation is None
    assert simple(fill_policy="none").fill_relation is None
    assert simple(fill_policy="sum_children(default)").fill_relation == "default"
    assert simple(fill_policy="sum_children(m49_2)").fill_relation == "m49_2"


def historic(key: tuple[str, ...] = ("id", "year"), **kwargs: Any) -> TableSchema:
    columns = (
        ColumnSpec("id", "string", nullable=False),
        ColumnSpec("year", "Int64", nullable=False),
        ColumnSpec("variant", "string", nullable=False),
        ColumnSpec("x", "Int64"),
    )
    return TableSchema("t", key, columns, universe="historic", **kwargs)


def test_a_historic_table_is_keyed_by_id_and_year() -> None:
    assert historic().primary_key == ("id", "year")


@pytest.mark.parametrize(
    "key",
    [("id",), ("year",), ("year", "id"), ("id", "year", "variant")],
    ids=["no year", "year only", "reversed", "extra axis"],
)
def test_a_historic_table_with_another_key_is_refused(key: tuple[str, ...]) -> None:
    with pytest.raises(SchemaError, match="keyed by exactly"):
        historic(key)


@pytest.mark.parametrize(
    "id_column",
    [ColumnSpec("id", "string"), ColumnSpec("id", "Int64", nullable=False)],
    ids=["nullable", "not string"],
)
def test_historic_id_must_be_a_non_nullable_string(id_column: ColumnSpec) -> None:
    columns = (id_column, ColumnSpec("year", "Int64", nullable=False))
    with pytest.raises(SchemaError, match="'id' must be a non-nullable string"):
        TableSchema("t", ("id", "year"), columns, universe="historic")


@pytest.mark.parametrize(
    "year",
    [ColumnSpec("year", "Int64"), ColumnSpec("year", "string", nullable=False)],
    ids=["nullable", "not Int64"],
)
def test_historic_year_must_be_non_nullable_int64(year: ColumnSpec) -> None:
    columns = (ColumnSpec("id", "string", nullable=False), year)
    with pytest.raises(SchemaError, match="year"):
        TableSchema("t", ("id", "year"), columns, universe="historic")


def region_table(name: str, key: tuple[str, ...], *, id_nullable: bool = False) -> TableSchema:
    columns = (
        ColumnSpec("id", "string", nullable=id_nullable),
        ColumnSpec("year", "Int64", nullable=False),
        ColumnSpec("x", "Int64"),
    )
    return TableSchema(name, key, columns)


def test_a_region_table_that_exports_columns_is_keyed_by_id() -> None:
    check_exported_key(region_table("pop", ("id",)))


def test_a_series_keyed_table_without_a_universe_is_refused() -> None:
    with pytest.raises(SchemaError, match='universe = "historic"'):
        check_exported_key(region_table("pop", ("id", "year")))
    with pytest.raises(SchemaError, match='universe = "historic"'):
        check_exported_key(region_table("region", ("id", "year")))


def test_a_region_table_needs_a_non_nullable_string_id() -> None:
    with pytest.raises(SchemaError, match="'id' must be a non-nullable string"):
        check_exported_key(region_table("pop", ("id",), id_nullable=True))


@pytest.mark.parametrize("name", ["relation", "aliases", "level_coverage", "edge_changes"])
def test_relation_and_metadata_tables_keep_their_keys(name: str) -> None:
    check_exported_key(region_table(name, ("id", "year")))


def test_a_historic_table_passes_the_exported_key_check() -> None:
    check_exported_key(historic())


def frame_schema(bins: FrameBins) -> TableSchema:
    columns = (
        ColumnSpec("id", "string"),
        ColumnSpec("a", "Int64"),
        ColumnSpec("b", "Float64"),
        ColumnSpec("s", "string"),
    )
    return TableSchema("t", ("id",), columns, kind="frame", bins=bins)


def test_frame_bin_columns_are_checked_against_the_table() -> None:
    ok = frame_schema(FrameBins((0, 5), False, ("a",)))
    assert ok.bins is not None and ok.bins.columns == ("a",)
    assert frame_schema(FrameBins((0, 5, 10), False, ("a", "b"))).bins is not None
    for columns, match in [
        (("a", "zzz"), "not found"),
        (("a", "id"), "is a key"),
        (("a", "s"), "Int64 or Float64"),
    ]:
        with pytest.raises(SchemaError, match=match):
            frame_schema(FrameBins((0, 5, 10), False, columns))


@pytest.mark.parametrize(
    ("edges", "open_last", "columns"),
    [((0, 5, 10), False, ("a",)), ((0, 5, 10), True, ("a", "b")), ((0, 5), False, ("a", "b")),
     ((0, 5, 10), False, ("a", "a"))],
)  # fmt: skip
def test_rejects_bin_column_count_mismatch(
    edges: tuple[int, ...], open_last: bool, columns: tuple[str, ...]
) -> None:
    with pytest.raises(SchemaError, match="bins"):
        FrameBins(edges, open_last, columns)


def test_open_last_adds_a_column() -> None:
    assert FrameBins((0, 5, 10), True, ("a", "b", "c")).columns == ("a", "b", "c")


FRAME_TOML = """
kind = "frame"
primary_key = ["id"]
[bins]
edges = [0, 5]
open_last = true
{columns}
[[columns]]
name = "id"
dtype = "string"
[[columns]]
name = "a"
dtype = "Int64"
[[columns]]
name = "b"
dtype = "Int64"
"""


def test_toml_bins_columns(tmp_path: Path) -> None:
    schema = load_schema(write(tmp_path, FRAME_TOML.format(columns='columns = ["a", "b"]')))
    assert schema.bins == FrameBins((0, 5), True, ("a", "b"))
    with pytest.raises(SchemaError, match="columns"):
        load_schema(write(tmp_path, FRAME_TOML.format(columns="")))
    with pytest.raises(SchemaError, match="not found"):
        load_schema(write(tmp_path, FRAME_TOML.format(columns='columns = ["a", "zzz"]')))
    with pytest.raises(SchemaError, match="need 2 columns"):
        load_schema(write(tmp_path, FRAME_TOML.format(columns='columns = ["a"]')))


def shape(schema: TableSchema) -> list[tuple[str, str, bool]]:
    return [(c.name, c.dtype, c.nullable) for c in schema.columns]


def test_code_systems_schema_matches_the_spec() -> None:
    assert CODE_SYSTEMS_SCHEMA.primary_key == ("scope", "system")
    assert shape(CODE_SYSTEMS_SCHEMA) == [
        ("scope", "string", False),
        ("system", "string", False),
        ("shape_class", "category", True),
        ("min_len", "Int64", True),
        ("max_len", "Int64", True),
        ("alias_only", "boolean", False),
        ("typed_head", "boolean", False),
        ("head_only", "boolean", False),
        ("admin_level", "Int64", True),
        ("region_type", "string", True),
        ("authority", "string", False),
        ("source", "string", True),
        ("owner", "string", False),
        ("doc", "string", False),
    ]
    assert CODE_SYSTEMS_SCHEMA.column("shape_class").levels == ("digits", "upper", "upper_digits")


def test_relations_schema_matches_the_spec() -> None:
    assert RELATIONS_SCHEMA.primary_key == ("relation",)
    assert shape(RELATIONS_SCHEMA) == [
        ("relation", "string", False),
        ("kind", "category", False),
        ("owner", "string", False),
        ("doc", "string", False),
    ]
    assert RELATIONS_SCHEMA.column("kind").levels == ("partition", "overlay")


def test_metadata_tables_have_no_prov_column_and_data_tables_do() -> None:
    for schema in (PROV_SCHEMA, CODE_SYSTEMS_SCHEMA, RELATIONS_SCHEMA, DROPPED_SCHEMA):
        assert schema.storage_columns() == schema.columns
        assert "_prov" not in schema.pandas_dtypes()
        assert BUILTIN_SCHEMAS[schema.name] is schema
    assert set(BUILTIN_SCHEMAS) == {"_prov", "code_systems", "relations", "_dropped"}
    plain = simple()
    assert [c.name for c in plain.storage_columns()][-1] == "_prov"


@pytest.mark.parametrize("name", ["code_systems", "relations", "_prov", "_dropped"])
def test_load_schema_refuses_builtin_table_names(tmp_path: Path, name: str) -> None:
    with pytest.raises(SchemaError, match="built-in"):
        load_schema(write(tmp_path, table(), name=f"{name}.schema.toml"))


def test_load_schema_accepts_similar_names(tmp_path: Path) -> None:
    for name in ("relation", "code_system", "relations2"):
        assert load_schema(write(tmp_path, table(), name=f"{name}.schema.toml")).name == name


def test_column_lookup() -> None:
    schema = TableSchema("t", ("id",), (ColumnSpec("id", "string"),))
    with pytest.raises(KeyError):
        schema.column("missing")


@pytest.mark.parametrize("name", ["Obs", "OBS", "1obs", "_obs", "a-b", "sqlite_data", "sqlite_"])
def test_table_names_are_lowercase_identifiers_without_the_sqlite_prefix(name: str) -> None:
    with pytest.raises(SchemaError, match="table name"):
        TableSchema(name, ("id",), (ColumnSpec("id", "string"),))


def test_table_names_that_are_fine() -> None:
    for name in ("obs", "a1_b2", "sqlite", "my_sqlite_data"):
        TableSchema(name, ("id",), (ColumnSpec("id", "string"),))


@pytest.mark.parametrize("names", [("Pop", "pop"), ("id", "ID"), ("pop", "POP")])
def test_column_names_are_unique_case_insensitively(names: tuple[str, str]) -> None:
    columns = (ColumnSpec("id0", "string"), *(ColumnSpec(n, "Int64") for n in names))
    with pytest.raises(SchemaError, match="case-insensitively"):
        TableSchema("obs", ("id0",), columns)


@pytest.mark.parametrize("name", ["sqlite_x", "SQLite_x", "SQLITE_AUTO"])
def test_column_names_cannot_start_with_sqlite_prefix(name: str) -> None:
    with pytest.raises(SchemaError, match="sqlite_"):
        ColumnSpec(name, "string")


def test_the_loader_applies_the_name_rules(tmp_path: Path) -> None:
    with pytest.raises(SchemaError, match="table name"):
        load_schema(write(tmp_path, table(), name="Pop.schema.toml"))
    two = ID_COLUMN + '[[columns]]\nname = "ID"\ndtype = "string"\n'
    with pytest.raises(SchemaError, match="case-insensitively"):
        load_schema(write(tmp_path, table(columns=two)))


TWO_COLUMNS = ID_COLUMN + '\n[[columns]]\nname = "parent"\ndtype = "string"\n'


def test_indexes_default_to_none(tmp_path: Path) -> None:
    assert load_schema(write(tmp_path, table())).indexes == ()


def test_indexes_are_loaded_in_order(tmp_path: Path) -> None:
    extra = 'indexes = [["parent", "id"], ["parent"]]'
    schema = load_schema(write(tmp_path, table(extra, TWO_COLUMNS)))
    assert schema.indexes == (("parent", "id"), ("parent",))


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ('indexes = "parent"', "list of column lists"),
        ("indexes = [[]]", "at least one column"),
        ('indexes = [["nope"]]', "not found"),
        ('indexes = [["parent", "parent"]]', "repeats a column"),
        ('indexes = [["parent"], ["parent"]]', "declared twice"),
        ("indexes = [[1]]", "list of strings"),
        ('indexes = ["parent"]', "list of strings"),
    ],
)
def test_indexes_reject_bad_declarations(tmp_path: Path, extra: str, message: str) -> None:
    with pytest.raises(SchemaError, match=message):
        load_schema(write(tmp_path, table(extra, TWO_COLUMNS)))
