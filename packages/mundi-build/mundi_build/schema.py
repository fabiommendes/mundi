"""Table schemas: the ``<table>.schema.toml`` loader (ADR 0004, ADR 0007).

A schema file looks like this::

    kind = "frame"               # "table" (default) or "frame"
    universe = "historic"        # "region" (default) or "historic"
    primary_key = ["id", "year"]
    partition_by = "year:10"     # optional: "<int column>:<width>" or a column name
    fill_policy = "none"         # optional: "none" or "sum_children(<relation>)"
    mixed_source = false         # optional
    mixed_ref = false            # optional
    overlap_basis = "claimant"   # optional: "claimant" or "listed" (ADR 0011)
    territory_basis = "current"  # optional: "current" or "as_reported" (ADR 0005)
    indexes = [["parent", "relation"]]   # optional: secondary indexes, one list of columns each

    [bins]                       # required for frames, forbidden for tables
    edges = [0, 5, 10]
    open_last = true
    columns = ["pop_0_4", "pop_5_9", "pop_10_plus"]   # one per bin, in edge order

    [[columns]]
    name = "id"
    dtype = "string"
    nullable = false             # optional, default true
    unit = "persons"             # optional
    doc = "Region id."           # optional
    levels = ["a", "b"]          # category only
    scale = 1000                 # optional, Int64 only: multiplier for scale_column

A ``historic`` table is keyed by exactly ``["id", "year"]``: ``id`` a non-nullable
``string`` and ``year`` a non-nullable ``Int64``. Other axes (sex, age, variant) are
columns, never key columns. A ``region`` table that exports columns is keyed by
``["id"]``; ``check_exported_key`` enforces it for the tables a package ships. The table
name is the file name without ``.schema.toml``.
"""

from __future__ import annotations

import re
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

__all__ = [
    "ALLOWED_DTYPES",
    "BUILTIN_SCHEMAS",
    "CODE_SYSTEMS_SCHEMA",
    "CODE_SYSTEMS_TABLE",
    "DROPPED_SCHEMA",
    "DROPPED_TABLE",
    "PROV_COLUMN",
    "PROV_SCHEMA",
    "PROV_TABLE",
    "RELATIONS_SCHEMA",
    "RELATIONS_TABLE",
    "SQLITE_TYPES",
    "ColumnSpec",
    "FrameBins",
    "SchemaError",
    "TableSchema",
    "check_exported_key",
    "find_control_character",
    "load_schema",
    "string_dtype",
]

ALLOWED_DTYPES = ("Int64", "Float64", "string", "boolean", "category", "date", "wkb")

SQLITE_TYPES: dict[str, str] = {
    "Int64": "INTEGER",
    "Float64": "REAL",
    "string": "TEXT",
    "boolean": "INTEGER",
    "category": "TEXT",
    "date": "TEXT",
    "wkb": "BLOB",
}
"""dtype to SQLite storage class. ``date`` is stored as ISO text (``YYYY-MM-DD``)."""

_OPERATORS = ("eq", "ne", "gt", "ge", "lt", "le", "in", "isnull")
PROV_COLUMN = "_prov"
"""Name of the implicit, reserved provenance column of every data table (ADR 0007)."""

PROV_TABLE = "_prov"
"""Name of the committed provenance table (``_prov.csv``)."""

CODE_SYSTEMS_TABLE = "code_systems"
"""Name of the committed code system registry (``code_systems.csv``, spec Tables)."""

RELATIONS_TABLE = "relations"
"""Name of the committed relation registry (``relations.csv``, spec Tables)."""

DROPPED_TABLE = "_dropped"
"""Name of the committed table of dropped source rows (``_dropped.csv``)."""

_NO_PROV_TABLES = frozenset({PROV_TABLE, CODE_SYSTEMS_TABLE, RELATIONS_TABLE, DROPPED_TABLE})

_CONTROL_RE = re.compile("[\x00-\x09\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_FILL_POLICY = re.compile(r"none|sum_children\(([a-z][a-z0-9_]*)\)")
_NON_KEY_DTYPES = ("Float64", "wkb")
_OVERLAP_BASES = ("claimant", "listed", None)
_TERRITORY_BASES = ("current", "as_reported", None)
_IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_]*\Z")
_TABLE_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
_HISTORIC_KEY = ("id", "year")
_REGION_KEY = ("id",)
_KEYED_BY_OTHERS = frozenset({
    "relation", "aliases", "level_coverage", "admin_levels", "territorial_overlaps",
    "reserved_tags", "edge_changes",
})  # fmt: skip
"""Relation and metadata tables: they export no ``provider.column`` and keep their keys."""
_RESERVED_PREFIX = "sqlite_"
_SUFFIX = ".schema.toml"


class SchemaError(ValueError):
    """A schema is malformed or uses a banned dtype."""


def find_control_character(text: str) -> str | None:
    """Describe the first control character of ``text``, or ``None`` if it has none.

    Refused: the C0 controls (U+0000..U+001F, tab included), DEL and the C1 controls
    (U+0080..U+009F). CR and LF are the exception: the codec escapes them (ADR 0004).
    """
    found = _CONTROL_RE.search(text)
    if found is None:
        return None
    return f"control character U+{ord(found.group()):04X} at position {found.start()}"


def _identifier(value: str, what: str) -> None:
    if not _IDENT.match(value):
        raise SchemaError(f"{what} {value!r} must be an ASCII identifier")


@dataclass(frozen=True)
class ColumnSpec:
    """One column: dtype, nullability, unit, doc, category levels and scale factor."""

    name: str
    dtype: str
    nullable: bool = True
    unit: str | None = None
    doc: str = ""
    levels: tuple[str, ...] = ()
    scale: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise SchemaError(f"column name must be a string, got {self.name!r}")
        if self.name != PROV_COLUMN:  # the implicit column is built in code only
            _identifier(self.name, "column name")
            if self.name.lower().startswith(_RESERVED_PREFIX):
                raise SchemaError(
                    f"column name {self.name!r} must not start with {_RESERVED_PREFIX!r} "
                    "(reserved by SQLite)"
                )
        if "__" in self.name:
            raise SchemaError(f"column name {self.name!r} must not contain '__'")
        if self.name in _OPERATORS:
            raise SchemaError(f"column name {self.name!r} is a query operator")
        if self.dtype not in ALLOWED_DTYPES:
            raise SchemaError(
                f"column {self.name!r}: dtype {self.dtype!r} is not allowed "
                f"(allowed: {', '.join(ALLOWED_DTYPES)})"
            )
        if self.dtype == "category":
            if not self.levels:
                raise SchemaError(f"column {self.name!r}: category needs levels")
            if len(set(self.levels)) != len(self.levels):
                raise SchemaError(f"column {self.name!r}: duplicate levels")
            for level in self.levels:
                if not isinstance(level, str) or not level:  # pyright: ignore[reportUnnecessaryIsInstance]
                    raise SchemaError(f"column {self.name!r}: levels must be non-empty strings")
                if unicodedata.normalize("NFC", level) != level:
                    raise SchemaError(f"column {self.name!r}: level {level!r} is not NFC")
                control = find_control_character(level)
                if control is not None:
                    raise SchemaError(f"column {self.name!r}: level {level!r} has a {control}")
        elif self.levels:
            raise SchemaError(f"column {self.name!r}: only category columns have levels")
        if self.scale is not None:
            if self.dtype != "Int64":
                raise SchemaError(f"column {self.name!r}: scale needs dtype Int64")
            if isinstance(self.scale, bool) or not isinstance(self.scale, int) or self.scale < 1:  # pyright: ignore[reportUnnecessaryIsInstance]
                raise SchemaError(f"column {self.name!r}: scale must be a positive integer")

    def pandas_dtype(self) -> object:
        """The exact pandas dtype object for this column."""
        match self.dtype:
            case "Int64":
                return pd.Int64Dtype()
            case "Float64":
                return pd.Float64Dtype()
            case "string":
                return string_dtype()
            case "boolean":
                return pd.BooleanDtype()
            case "category":
                return pd.CategoricalDtype(list(self.levels), ordered=False)
            case "date":
                return pd.api.types.pandas_dtype("datetime64[s]")
            case _:  # wkb: Python ``bytes`` in an object column
                return pd.api.types.pandas_dtype("object")


def string_dtype() -> pd.StringDtype:
    """``StringDtype("python", na_value=pd.NA)``, also on pandas 2.2 (ADR 0002)."""
    try:
        return pd.StringDtype("python", na_value=pd.NA)  # pyright: ignore[reportCallIssue]
    except TypeError:  # pandas 2.2: the python-storage dtype already uses pd.NA
        return pd.StringDtype("python")


def _check_key_column(schema: TableSchema, name: str, dtype: str) -> None:
    column = schema.column(name)
    if column.dtype != dtype or column.nullable:
        raise SchemaError(f"table {schema.name!r}: {name!r} must be a non-nullable {dtype} column")


def check_exported_key(schema: TableSchema) -> None:
    """Refuse a data table of the ``region`` universe that is not keyed by ``["id"]``.

    A ``region`` table keyed by ``(id, year)`` that omits ``universe`` would be read as an
    implicit latest year (RFC ``reading-historic-id-year-columns``, item 7). Relation
    and metadata tables are exempt. Historic tables are checked on construction.

    Raises:
        SchemaError: the key is not ``["id"]`` or ``id`` is not a non-nullable string.
    """
    if schema.universe != "region" or schema.name in _KEYED_BY_OTHERS:
        return
    if schema.primary_key != _REGION_KEY:
        hint = (
            ' (a series keyed by "year" needs universe = "historic")'
            if ("year" in schema.primary_key)
            else ""
        )
        raise SchemaError(
            f"table {schema.name!r}: a region table that exports columns is keyed by "
            f"{list(_REGION_KEY)}, got {list(schema.primary_key)}{hint}"
        )
    _check_key_column(schema, "id", "string")


@dataclass(frozen=True)
class FrameBins:
    """Bin edges of a frame, whether the last bin is open (``100+``) and the bin columns.

    ``columns`` holds one column name per bin, in edge order: ``len(edges) - 1`` names,
    plus one when ``open_last``. ``TableSchema`` checks that they exist and are
    non-key ``Int64`` or ``Float64`` columns.
    """

    edges: tuple[int, ...]
    open_last: bool
    columns: tuple[str, ...]

    def __post_init__(self) -> None:
        if len(self.edges) < 2:
            raise SchemaError("bins: need at least two edges")
        if any(isinstance(e, bool) or not isinstance(e, int) for e in self.edges):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise SchemaError("bins: edges must be integers")
        if self.edges[0] < 0 or any(a >= b for a, b in zip(self.edges, self.edges[1:])):
            raise SchemaError("bins: edges must be non-negative and strictly increasing")
        count = len(self.edges) - 1 + int(self.open_last)
        if len(self.columns) != count:
            raise SchemaError(
                f"bins: {len(self.edges)} edges with open_last={self.open_last} need "
                f"{count} columns, got {len(self.columns)}"
            )
        if any(not isinstance(c, str) for c in self.columns):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise SchemaError("bins: columns must be strings")
        if len(set(self.columns)) != len(self.columns):
            raise SchemaError("bins: duplicate columns")


@dataclass(frozen=True)
class TableSchema:
    """Schema of one committed table."""

    name: str
    primary_key: tuple[str, ...]
    columns: tuple[ColumnSpec, ...]
    kind: str = "table"
    universe: str = "region"
    bins: FrameBins | None = None
    partition_by: str | None = None
    fill_policy: str = "none"
    mixed_source: bool = False
    mixed_ref: bool = False
    overlap_basis: str | None = None
    territory_basis: str | None = None
    indexes: tuple[tuple[str, ...], ...] = ()
    """Secondary indexes the writer creates after the inserts: one column tuple each."""

    def __post_init__(self) -> None:
        if self.name not in (PROV_TABLE, DROPPED_TABLE):  # the built-in tables only
            if not _TABLE_NAME.match(self.name):
                raise SchemaError(f"table name {self.name!r} must match [a-z][a-z0-9_]*")
            if self.name.startswith(_RESERVED_PREFIX):
                raise SchemaError(
                    f"table name {self.name!r} must not start with {_RESERVED_PREFIX!r} "
                    "(reserved by SQLite)"
                )
        if not self.columns:
            raise SchemaError(f"table {self.name!r}: no columns")
        names = [c.name for c in self.columns]
        if PROV_COLUMN in names:
            raise SchemaError(
                f"table {self.name!r}: column name {PROV_COLUMN!r} is reserved "
                "(every table has an implicit trailing _prov column)"
            )
        if len({n.lower() for n in names}) != len(names):
            raise SchemaError(
                f"table {self.name!r}: duplicate column names (SQLite compares them "
                "case-insensitively)"
            )
        if not self.primary_key:
            raise SchemaError(f"table {self.name!r}: empty primary_key")
        if len(set(self.primary_key)) != len(self.primary_key):
            raise SchemaError(f"table {self.name!r}: duplicate primary_key columns")
        for key in self.primary_key:
            if key not in names:
                raise SchemaError(f"table {self.name!r}: primary_key column {key!r} not found")
            if self.column(key).dtype in _NON_KEY_DTYPES:
                raise SchemaError(
                    f"table {self.name!r}: primary_key column {key!r} has dtype "
                    f"{self.column(key).dtype} (Float64 and wkb cannot be keys)"
                )
        if self.kind not in ("table", "frame"):
            raise SchemaError(f"table {self.name!r}: kind must be 'table' or 'frame'")
        if self.universe not in ("region", "historic"):
            raise SchemaError(f"table {self.name!r}: universe must be 'region' or 'historic'")
        if self.kind == "frame" and self.bins is None:
            raise SchemaError(f"table {self.name!r}: a frame must declare bins")
        if self.kind == "table" and self.bins is not None:
            raise SchemaError(f"table {self.name!r}: only frames declare bins")
        if not _FILL_POLICY.fullmatch(self.fill_policy):
            raise SchemaError(
                f"table {self.name!r}: fill_policy {self.fill_policy!r} must be 'none' or "
                "'sum_children(<relation>)' with a relation matching [a-z][a-z0-9_]*"
            )
        if self.universe == "historic":
            if self.primary_key != _HISTORIC_KEY:
                raise SchemaError(
                    f"table {self.name!r}: a historic table is keyed by exactly "
                    f"{list(_HISTORIC_KEY)}, got {list(self.primary_key)}; sex, age and "
                    "variant go in columns"
                )
            _check_key_column(self, "id", "string")
            _check_key_column(self, "year", "Int64")
        if self.bins is not None:
            for column in self.bins.columns:
                if column not in names:
                    raise SchemaError(f"table {self.name!r}: bins column {column!r} not found")
                if column in self.primary_key:
                    raise SchemaError(f"table {self.name!r}: bins column {column!r} is a key")
                if self.column(column).dtype not in ("Int64", "Float64"):
                    raise SchemaError(
                        f"table {self.name!r}: bins column {column!r} must be Int64 or Float64"
                    )
        if self.overlap_basis not in _OVERLAP_BASES:
            raise SchemaError(
                f"table {self.name!r}: overlap_basis must be one of {_OVERLAP_BASES[:2]}"
            )
        if self.territory_basis not in _TERRITORY_BASES:
            raise SchemaError(
                f"table {self.name!r}: territory_basis must be one of {_TERRITORY_BASES[:2]}"
            )
        seen_indexes: set[tuple[str, ...]] = set()
        for index in self.indexes:
            if not index:
                raise SchemaError(f"table {self.name!r}: an index needs at least one column")
            if len(set(index)) != len(index):
                raise SchemaError(f"table {self.name!r}: index {list(index)} repeats a column")
            for column in index:
                if column not in names:
                    raise SchemaError(f"table {self.name!r}: index column {column!r} not found")
            if index in seen_indexes:
                raise SchemaError(f"table {self.name!r}: index {list(index)} is declared twice")
            seen_indexes.add(index)
        if self.partition_by is not None:
            column, _, width = self.partition_by.partition(":")
            if column not in names:
                raise SchemaError(f"table {self.name!r}: partition_by column {column!r} not found")
            if ":" in self.partition_by:
                if self.column(column).dtype != "Int64":
                    raise SchemaError(f"table {self.name!r}: 'col:width' needs an Int64 column")
                if not width.isascii() or not width.isdigit() or int(width) < 1:
                    raise SchemaError(
                        f"table {self.name!r}: partition width must be a positive integer"
                    )

    @property
    def fill_relation(self) -> str | None:
        """The relation of ``sum_children(<relation>)``, or ``None`` for ``none``."""
        found = _FILL_POLICY.fullmatch(self.fill_policy)
        return None if found is None else found.group(1)

    def storage_columns(self) -> tuple[ColumnSpec, ...]:
        """The declared columns plus the implicit trailing ``_prov`` (Int64, non-null).

        This is the column list of the CSV file and of the SQLite table. The built-in
        metadata tables (``_prov``, ``code_systems`` and ``relations``) have no
        ``_prov`` column of their own.
        """
        if self.name in _NO_PROV_TABLES:
            return self.columns
        return (*self.columns, _PROV_SPEC)

    def column(self, name: str) -> ColumnSpec:
        """The column named ``name`` (``_prov`` included); raises ``KeyError`` if absent."""
        for spec in self.storage_columns():
            if spec.name == name:
                return spec
        raise KeyError(name)

    def pandas_dtypes(self) -> dict[str, object]:
        """Column name to the exact pandas dtype object, in storage order (``_prov`` last)."""
        return {c.name: c.pandas_dtype() for c in self.storage_columns()}


_PROV_SPEC = ColumnSpec(PROV_COLUMN, "Int64", nullable=False, doc="Row provenance id.")

PROV_SCHEMA = TableSchema(
    name=PROV_TABLE,
    primary_key=("prov",),
    columns=(
        ColumnSpec("prov", "Int64", nullable=False),
        ColumnSpec("source_id", "string", nullable=False),
        ColumnSpec("ref", "string", nullable=False),
        ColumnSpec("method", "string", nullable=False),
    ),
)
"""Schema of ``_prov.csv``: ``prov`` (key), ``source_id``, ``ref`` and ``method``."""

CODE_SYSTEMS_SCHEMA = TableSchema(
    name=CODE_SYSTEMS_TABLE,
    primary_key=("scope", "system"),
    columns=(
        ColumnSpec("scope", "string", nullable=False, doc="iso3166_1 form or XX."),
        ColumnSpec("system", "string", nullable=False, doc="Code system tag."),
        ColumnSpec(
            "shape_class",
            "category",
            levels=("digits", "upper", "upper_digits"),
            doc="Shape of the codes; null iff head_only.",
        ),
        ColumnSpec("min_len", "Int64", doc="Shortest code, at least 1; null iff head_only."),
        ColumnSpec("max_len", "Int64", doc="Longest code, at least min_len; null iff head_only."),
        ColumnSpec("alias_only", "boolean", nullable=False, doc="Codes are aliases only."),
        ColumnSpec("typed_head", "boolean", nullable=False, doc="Typed head (M49, CONTINENT)."),
        ColumnSpec("head_only", "boolean", nullable=False, doc="No id carries this prefix."),
        ColumnSpec("admin_level", "Int64", doc="Admin level of the regions; null for the spine."),
        ColumnSpec("region_type", "string", doc="Region type of the codes; null iff alias_only."),
        ColumnSpec("authority", "string", nullable=False, doc="Issuing authority."),
        ColumnSpec("source", "string", doc="Citation of the code list; null if minted in ids.csv."),
        ColumnSpec("owner", "string", nullable=False, doc="Provider id."),
        ColumnSpec("doc", "string", nullable=False),
    ),
)
"""Schema of ``code_systems.csv`` (SQLite ``_mundi_namespaces``), the same in every package."""

RELATIONS_SCHEMA = TableSchema(
    name=RELATIONS_TABLE,
    primary_key=("relation",),
    columns=(
        ColumnSpec("relation", "string", nullable=False, doc="Relation name [a-z][a-z0-9_]*."),
        ColumnSpec("kind", "category", nullable=False, levels=("partition", "overlay")),
        ColumnSpec("owner", "string", nullable=False, doc="Provider id."),
        ColumnSpec("doc", "string", nullable=False),
    ),
)
"""Schema of ``relations.csv`` (SQLite ``_mundi_relations``)."""

DROPPED_SCHEMA = TableSchema(
    name=DROPPED_TABLE,
    primary_key=("source_id", "row", "raw"),
    columns=(
        ColumnSpec("source_id", "string", nullable=False, doc="Source the row came from."),
        ColumnSpec("row", "Int64", nullable=False, doc="Line of the row in its source file."),
        ColumnSpec("reason", "string", nullable=False, doc="Why the row has no region id."),
        ColumnSpec("raw", "string", nullable=False, doc="The row as the source has it."),
    ),
)
"""Schema of ``_dropped.csv`` (SQLite ``_mundi_dropped``): source rows left out (ADR 0007).

``raw`` is in the key because a source may be an archive of several files, whose line
numbers repeat."""

BUILTIN_SCHEMAS: dict[str, TableSchema] = {
    s.name: s for s in (PROV_SCHEMA, CODE_SYSTEMS_SCHEMA, RELATIONS_SCHEMA, DROPPED_SCHEMA)
}
"""The built-in metadata schemas by table name. Packages cannot declare these tables."""

_TOP_KEYS = {
    "name", "kind", "universe", "primary_key", "partition_by", "fill_policy",
    "mixed_source", "mixed_ref", "overlap_basis", "territory_basis", "indexes", "bins",
    "columns",
}  # fmt: skip
_COLUMN_KEYS = {"name", "dtype", "nullable", "unit", "doc", "levels", "scale"}
_BINS_KEYS = {"edges", "open_last", "columns"}


def _check_keys(table: dict[str, Any], allowed: set[str], where: str) -> None:
    extra = sorted(set(table) - allowed)
    if extra:
        raise SchemaError(f"{where}: unknown keys {extra}")


def _typed(table: dict[str, Any], key: str, kind: type, default: Any, where: str) -> Any:
    value = table.get(key, default)
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise SchemaError(f"{where}: {key!r} must be {kind.__name__}, got {value!r}")
    return value


def _str_list(value: Any, key: str, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):  # pyright: ignore[reportUnknownVariableType]
        raise SchemaError(f"{where}: {key!r} must be a list of strings")
    return tuple(value)  # pyright: ignore[reportUnknownArgumentType]


def _load_column(raw: Any, where: str) -> ColumnSpec:
    if not isinstance(raw, dict):
        raise SchemaError(f"{where}: each column must be a table")
    raw = dict(raw)  # pyright: ignore[reportUnknownArgumentType]
    _check_keys(raw, _COLUMN_KEYS, where)
    name = _typed(raw, "name", str, None, where)
    if name == PROV_COLUMN:
        raise SchemaError(f"{where}: column name {PROV_COLUMN!r} is reserved")
    where = f"{where}, column {name!r}"
    scale = _typed(raw, "scale", int, None, where) if "scale" in raw else None
    return ColumnSpec(
        name=name,
        dtype=_typed(raw, "dtype", str, None, where),
        nullable=_typed(raw, "nullable", bool, True, where),
        unit=_typed(raw, "unit", str, None, where) if "unit" in raw else None,
        doc=_typed(raw, "doc", str, "", where),
        levels=_str_list(raw.get("levels", []), "levels", where),
        scale=scale,
    )


def load_schema(path: Path) -> TableSchema:
    """Read and validate ``<table>.schema.toml``.

    Raises ``SchemaError`` on malformed TOML, unknown keys, banned dtypes (unsigned
    and narrow integers, anything outside ``ALLOWED_DTYPES``), unknown primary key
    columns, column names containing ``__`` or equal to an operator, a ``fill_policy``
    that is not ``none`` or ``sum_children(<relation>)``, historic tables without a
    ``year`` key, and frames without bins or with bins tied to no suitable column.
    """
    path = Path(path)
    if not path.name.endswith(_SUFFIX):
        raise SchemaError(f"{path}: schema files are named '<table>{_SUFFIX}'")
    table_name = path.name[: -len(_SUFFIX)]
    if table_name in BUILTIN_SCHEMAS:
        raise SchemaError(f"{path}: {table_name!r} is a built-in metadata table")
    where = str(path)
    try:
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise SchemaError(f"{where}: invalid TOML: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise SchemaError(f"{where}: not UTF-8: {exc}") from exc
    _check_keys(raw, _TOP_KEYS, where)
    declared = raw.get("name", table_name)
    if declared != table_name:
        raise SchemaError(f"{where}: name {declared!r} does not match the file name")
    bins = None
    if "bins" in raw:
        raw_bins = raw["bins"]
        if not isinstance(raw_bins, dict):
            raise SchemaError(f"{where}: 'bins' must be a table")
        raw_bins = dict(raw_bins)  # pyright: ignore[reportUnknownArgumentType]
        _check_keys(raw_bins, _BINS_KEYS, f"{where}, bins")
        edges = raw_bins.get("edges")
        if not isinstance(edges, list):
            raise SchemaError(f"{where}: bins.edges must be a list of integers")
        bins = FrameBins(
            edges=tuple(edges),  # pyright: ignore[reportUnknownArgumentType]
            open_last=_typed(raw_bins, "open_last", bool, None, f"{where}, bins"),
            columns=_str_list(raw_bins.get("columns"), "columns", f"{where}, bins"),
        )
    raw_columns = raw.get("columns")
    if not isinstance(raw_columns, list) or not raw_columns:
        raise SchemaError(f"{where}: needs a non-empty [[columns]] array")
    overlap_basis = (
        _typed(raw, "overlap_basis", str, None, where) if "overlap_basis" in raw else None
    )
    territory_basis = (
        _typed(raw, "territory_basis", str, None, where) if "territory_basis" in raw else None
    )
    partition_by = raw.get("partition_by")
    if partition_by is not None:
        partition_by = _typed(raw, "partition_by", str, None, where)
    raw_indexes = raw.get("indexes", [])
    if not isinstance(raw_indexes, list):
        raise SchemaError(f"{where}: 'indexes' must be a list of column lists")
    indexes = tuple(
        _str_list(item, "indexes", where)
        for item in raw_indexes  # pyright: ignore[reportUnknownVariableType]
    )
    return TableSchema(
        name=table_name,
        primary_key=_str_list(raw.get("primary_key"), "primary_key", where),
        columns=tuple(_load_column(c, where) for c in raw_columns),  # pyright: ignore[reportUnknownVariableType]
        kind=_typed(raw, "kind", str, "table", where),
        universe=_typed(raw, "universe", str, "region", where),
        bins=bins,
        partition_by=partition_by,
        fill_policy=_typed(raw, "fill_policy", str, "none", where),
        mixed_source=_typed(raw, "mixed_source", bool, False, where),
        mixed_ref=_typed(raw, "mixed_ref", bool, False, where),
        overlap_basis=overlap_basis,
        territory_basis=territory_basis,
        indexes=indexes,
    )
