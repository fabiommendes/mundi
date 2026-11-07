"""Tests for the schema.toml loader."""

from pathlib import Path

import pandas as pd
import pytest
from mundi_build.schema import (
    SQLITE_TYPES,
    ColumnSpec,
    FrameBins,
    SchemaError,
    TableSchema,
    load_schema,
)

GOOD = """
kind = "frame"
universe = "historic"
primary_key = ["id", "year"]
partition_by = "year:10"
fill_policy = "carry"
mixed_source = true

[bins]
edges = [0, 5, 10]
open_last = true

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
    assert schema.bins == FrameBins(edges=(0, 5, 10), open_last=True)
    assert schema.partition_by == "year:10"
    assert schema.fill_policy == "carry"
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
    assert list(dtypes) == ["id", "year", "pop", "income", "_prov"]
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
        TableSchema("t", ("id",), columns, bins=FrameBins((0, 5), False))


@pytest.mark.parametrize("edges", [(0,), (5, 0), (0, 0, 5), (-1, 5)])
def test_rejects_bad_bin_edges(edges: tuple[int, ...]) -> None:
    with pytest.raises(SchemaError):
        FrameBins(edges, False)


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
        text = 'kind = "frame"\n[bins]\nedges = [0, "x"]\nopen_last = false\n'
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


def test_column_lookup() -> None:
    schema = TableSchema("t", ("id",), (ColumnSpec("id", "string"),))
    with pytest.raises(KeyError):
        schema.column("missing")
