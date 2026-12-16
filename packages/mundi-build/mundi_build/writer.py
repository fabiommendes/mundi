"""The SQLite writer and the ``_mundi_*`` metadata tables (ADR 0003, 0004, 0007).

``build`` writes ``<name>.sqlite.<random>.tmp`` next to the target, finishes it (``ANALYZE``,
rollback journal, close, fsync) and publishes it with ``os.replace``. The published
path is never opened for writing, so readers holding the old inode stay consistent.

Every timestamp comes from ``SOURCE_DATE_EPOCH`` (argument or environment variable);
no wall clock is read. Tables are created in SQLite name order, rows go in primary-key order and
``_mundi_dropped`` rows in (source_id, row, reason, raw) order, so the same inputs give
the same bytes whatever the order of the lists and frames.

A table whose schema declares ``indexes`` gets one ``CREATE INDEX`` per column list,
after its rows are inserted, named ``ix_<sqlite table>_<column>_...`` (``index_name``).

Storage of the dtypes: ``Int64`` INTEGER, ``Float64`` REAL, ``boolean`` INTEGER 0/1,
``string`` and ``category`` TEXT, ``date`` ISO ``YYYY-MM-DD`` TEXT, ``wkb`` BLOB. NA is
SQL NULL. SQLite cannot store a NaN (it turns into NULL), so a ``Float64`` NaN makes
the build fail instead of silently becoming NA.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from mundi_build import codec
from mundi_build.schema import (
    BUILTIN_SCHEMAS,
    CODE_SYSTEMS_SCHEMA,
    DROPPED_SCHEMA,
    PROV_COLUMN,
    PROV_SCHEMA,
    RELATIONS_SCHEMA,
    SQLITE_TYPES,
    ColumnSpec,
    TableSchema,
    check_exported_key,
    load_schema,
)
from mundi_build.sources import SourceError, check_source_row

__all__ = [
    "SCHEMA_VERSION",
    "SQLITE_NAMES",
    "LoadedTables",
    "NamespaceSpec",
    "PackageMeta",
    "ProvRecord",
    "RelationSpec",
    "TableInput",
    "WriterError",
    "build",
    "canonical_dump",
    "index_name",
    "load_tables",
    "open_built",
    "read_meta",
    "sqlite_name",
]

SCHEMA_VERSION = 1
"""File-format version stored in ``_mundi_meta.schema_version`` (ADR 0007)."""

# `spine_version` comes on top of these, for provider "mundi" only (see `_meta_rows`).
META_KEYS = (
    "package",
    "provider",
    "data_version",
    "schema_version",
    "built_against",
    "built_against_spine",
    "edge_hash",
    "inputs",
    "build_time",
    "writer",
)
_SPINE_PROVIDER = "mundi"
_JSON_META_KEYS = ("built_against", "inputs")
_SOURCE_FIELDS = (
    "source_id",
    "publisher",
    "dataset",
    "revision",
    "url",
    "license",
    "attribution",
    "license_status",
    "retrieved",
    "sha256",
    "encoding",
    "separator",
    "quoting",
)
_DROPPED_FIELDS = ("source_id", "row", "reason", "raw")
_PROV_METHODS = ("observed", "projected", "estimated")
_RELATION_KINDS = ("partition", "overlay")
_SHAPE_CLASSES = ("digits", "upper", "upper_digits")
_RELATION_NAME = re.compile(r"[a-z][a-z0-9_]*")
_PAGE_SIZE = 4096

SQLITE_NAMES: dict[str, str] = {
    "relation": "region_m2m",
    "aliases": "_mundi_aliases",
    "territorial_overlaps": "_mundi_territorial_overlaps",
    "edge_changes": "_mundi_edge_changes",
    "reserved_tags": "_mundi_reserved_tags",
}
"""Committed table name to SQLite table name, for the contract tables that differ.

Every other table keeps its name. ``code_systems`` and ``relations`` are not here:
``build`` writes them from ``namespaces`` and ``relations`` into ``_mundi_namespaces``
and ``_mundi_relations``.
"""


def sqlite_name(table: str) -> str:
    """The SQLite table name of the committed table ``table`` (see ``SQLITE_NAMES``)."""
    return SQLITE_NAMES.get(table, table)


def index_name(schema: TableSchema, columns: Sequence[str]) -> str:
    """The deterministic SQLite name of a secondary index: ``ix_<table>_<column>_...``.

    ``<table>`` is the SQLite table name (``region_m2m`` for ``relation``), so the
    index of ``indexes = [["parent", "relation"]]`` is ``ix_region_m2m_parent_relation``.
    """
    return "_".join(("ix", sqlite_name(schema.name), *columns))


class WriterError(ValueError):
    """The inputs of a build are inconsistent, or the build cannot be written."""


@dataclass(frozen=True)
class PackageMeta:
    """Identity of a built file: the ``_mundi_meta`` fields the caller supplies."""

    package: str
    provider: str
    data_version: str
    built_against: dict[str, str]
    built_against_spine: str | None
    edge_hash: str | None


@dataclass(frozen=True)
class ProvRecord:
    """One ``_mundi_prov`` row. ``method`` is observed, projected, estimated or derived:<policy>."""

    prov: int
    source_id: str
    ref: str
    method: str


@dataclass(frozen=True, kw_only=True)
class NamespaceSpec:
    """One ``code_systems`` row, stored in ``_mundi_namespaces`` (spec Tables).

    ``shape_class`` is ``digits``, ``upper`` or ``upper_digits``. ``build`` checks the
    row: ``scope`` and ``system`` are not empty, ``min_len`` is at least 1 and not
    above ``max_len``, ``shape_class``, ``min_len`` and ``max_len`` are null iff
    ``head_only``, and ``region_type`` is null iff ``alias_only``. Cross-table rules
    (reserved tags, the ``region_type`` vocabulary) belong to the validators.
    """

    scope: str
    system: str
    authority: str
    owner: str
    doc: str
    shape_class: str | None = None
    min_len: int | None = None
    max_len: int | None = None
    alias_only: bool = False
    typed_head: bool = False
    head_only: bool = False
    admin_level: int | None = None
    region_type: str | None = None
    source: str | None = None

    @property
    def prefix(self) -> str:
        """The id prefix ``<scope>-<system>:``."""
        return f"{self.scope}-{self.system}:"


@dataclass(frozen=True)
class RelationSpec:
    """One ``relations`` row, stored in ``_mundi_relations``.

    ``kind`` is ``partition`` or ``overlay``; ``relation`` matches ``[a-z][a-z0-9_]*``.
    """

    relation: str
    kind: str
    owner: str
    doc: str


@dataclass(frozen=True)
class TableInput:
    """A data table: its schema and a frame with the schema columns plus ``_prov``."""

    schema: TableSchema
    frame: pd.DataFrame


# ------------------------------------------------------------------ public helpers


@dataclass(frozen=True)
class LoadedTables:
    """The committed tables of a package, its provenance records and its registries.

    The field names are the ``build`` keywords, so ``build(**fields)`` style calls stay
    simple. ``namespaces`` and ``relations`` are empty and ``dropped`` is ``None`` when the
    CSV files are absent.
    """

    tables: list[TableInput]
    prov: list[ProvRecord]
    namespaces: list[NamespaceSpec] = field(default_factory=list[NamespaceSpec])
    relations: list[RelationSpec] = field(default_factory=list[RelationSpec])
    dropped: pd.DataFrame | None = None


def load_tables(schema_dir: Path, data_dir: Path) -> LoadedTables:
    """Load every ``*.schema.toml`` in ``schema_dir`` and its CSV from ``data_dir``.

    CSV files are read with ``codec.read_table``. The frames carry the ``_prov``
    column. ``_prov.csv`` (schema ``schema.PROV_SCHEMA``) gives the provenance
    records; it must exist when any table does. ``code_systems.csv`` and
    ``relations.csv`` (built-in schemas) give ``namespaces`` and ``relations`` when
    present, and ``_dropped.csv`` (``schema.DROPPED_SCHEMA``) gives ``dropped``. Tables come
    sorted by name, records by ``prov``, registries by key.
    ``build(tables=loaded.tables, prov=loaded.prov, namespaces=loaded.namespaces,
    relations=loaded.relations, ...)`` works as is.
    """
    schema_dir, data_dir = Path(schema_dir), Path(data_dir)
    tables = [
        TableInput(schema, codec.read_table(schema, data_dir))
        for schema in _load_schemas(schema_dir)
    ]
    namespaces: list[NamespaceSpec] = []
    if (data_dir / f"{CODE_SYSTEMS_SCHEMA.name}.csv").is_file():
        frame = codec.read_table(CODE_SYSTEMS_SCHEMA, data_dir)
        namespaces = [
            NamespaceSpec(**{k: _py(v) for k, v in row.items()}) for row in frame.to_dict("records")
        ]
    relations: list[RelationSpec] = []
    if (data_dir / f"{RELATIONS_SCHEMA.name}.csv").is_file():
        frame = codec.read_table(RELATIONS_SCHEMA, data_dir)
        relations = [
            RelationSpec(**{k: _py(v) for k, v in row.items()}) for row in frame.to_dict("records")
        ]
    dropped: pd.DataFrame | None = None
    if (data_dir / f"{DROPPED_SCHEMA.name}.csv").is_file():
        dropped = codec.read_table(DROPPED_SCHEMA, data_dir)
    prov_path = data_dir / f"{PROV_SCHEMA.name}.csv"
    if not prov_path.is_file():
        if tables:
            raise WriterError(f"{prov_path} not found: every table row needs a _prov record")
        return LoadedTables(tables, [], namespaces, relations, dropped)
    frame = codec.read_table(PROV_SCHEMA, data_dir)
    records = [
        ProvRecord(int(p), str(s), str(r), str(m))
        for p, s, r, m in zip(
            frame["prov"].tolist(),
            frame["source_id"].tolist(),
            frame["ref"].tolist(),
            frame["method"].tolist(),
            strict=True,
        )
    ]
    return LoadedTables(tables, records, namespaces, relations, dropped)


def _load_schemas(schema_dir: Path) -> list[TableSchema]:
    """Every ``*.schema.toml`` of a package, with the key of each exported table checked."""
    schemas = [load_schema(p) for p in sorted(schema_dir.glob("*.schema.toml"))]
    for schema in schemas:
        check_exported_key(schema)
    return schemas


def _py(value: object) -> Any:
    """A cell as a plain Python value: NA becomes ``None``, numpy scalars unwrap."""
    if value is None or value is pd.NA or (isinstance(value, float) and np.isnan(value)):
        return None
    if isinstance(value, np.generic):
        return value.item()
    return value


def open_built(path: Path) -> sqlite3.Connection:
    """Open a built file read-only and immutable, the way the core does (ADR 0003)."""
    uri = f"{Path(path).resolve().as_uri()}?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True)


def read_meta(path: Path) -> dict[str, object]:
    """Return ``_mundi_meta`` decoded.

    ``schema_version`` is an ``int``; ``built_against`` and ``inputs`` are parsed JSON;
    ``built_against_spine`` and ``edge_hash`` are text or ``None`` (SQL NULL); the other keys stay
    text. ``spine_version`` is present only for provider ``mundi`` (the spine), where
    ``build`` sets it to ``data_version`` (ADR 0006).
    """
    con = open_built(path)
    try:
        rows = con.execute("SELECT key, value FROM _mundi_meta ORDER BY key").fetchall()
    finally:
        con.close()
    meta: dict[str, object] = {}
    for key, value in rows:
        if key == "schema_version":
            meta[key] = int(value)
        elif key in _JSON_META_KEYS:
            meta[key] = json.loads(value)
        else:
            meta[key] = value
    return meta


def canonical_dump(path: Path) -> bytes:
    """The content of a built file as deterministic UTF-8 text, for comparing builds.

    Every table, ``_mundi_*`` included, is listed by name; ``sqlite_*`` tables
    (``sqlite_stat1`` and friends) and the file header are left out, so the dump does
    not depend on page layout, the change counter or the SQLite version that wrote the
    file. A table is a line ``#table <name>``, a line with its columns as JSON
    ``[name, declared type, not null, primary key position]``, then one JSON array per
    row, sorted by primary key (by all columns for a table without one). Values are
    JSON: integers and floats as Python writes them, ``null`` for NULL, text as is and a
    BLOB as ``{"blob": "<hex>"}``. Two builds of the same inputs have equal dumps even
    where their bytes differ (another SQLite version, another platform).
    """
    con = open_built(path)
    try:
        names = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\' ORDER BY name"
            )
        ]
        lines: list[str] = []
        for name in names:
            quoted = '"' + name.replace('"', '""') + '"'
            info = con.execute(f"PRAGMA table_info({quoted})").fetchall()
            lines.append(f"#table {name}")
            lines.append(_json([[c[1], c[2], c[3], c[5]] for c in info]))
            key = [c[1] for c in sorted(info, key=lambda c: c[5]) if c[5]]
            order = ", ".join('"' + c.replace('"', '""') + '"' for c in key or [c[1] for c in info])
            for row in con.execute(f"SELECT * FROM {quoted} ORDER BY {order}"):
                lines.append(json.dumps([_dump_value(v) for v in row], ensure_ascii=False))
    finally:
        con.close()
    return ("\n".join(lines) + "\n").encode("utf-8")


def _dump_value(value: object) -> object:
    return {"blob": value.hex()} if isinstance(value, bytes) else value


# ------------------------------------------------------------------------- build


def build(
    output: Path,
    *,
    meta: PackageMeta,
    tables: Sequence[TableInput],
    sources: Sequence[dict[str, Any]],
    prov: Sequence[ProvRecord],
    namespaces: Sequence[NamespaceSpec] = (),
    relations: Sequence[RelationSpec] = (),
    refs: Iterable[str] = (),
    dropped: pd.DataFrame | None = None,
    inputs: Sequence[Path] = (),
    input_root: Path | None = None,
    source_date_epoch: int | None = None,
) -> Path:
    """Write the SQLite file and publish it at ``output``; return ``output``.

    ``output`` is the published path (for example ``data.sqlite``); the file is built
    as ``<output name>.<random>.tmp`` in the same directory (a unique name per build,
    so concurrent builds of one ``output`` never share a file) and moved with
    ``os.replace``; with concurrent builds the last one to publish wins, and each
    published file is one complete build. A failed or killed build leaves ``output``
    untouched. A failed build removes its own temporary file; a build killed with
    SIGKILL leaves it behind (``<output name>.*.tmp``) and no later build removes it,
    so delete such files by hand. ``sqlite3.Error`` and ``OSError`` raised while
    writing or publishing become ``WriterError`` that names ``output``.

    Only what writing needs is validated: ``_prov`` values exist in ``prov``, frames
    match the schemas (columns, dtypes, nullability), primary keys are unique and no
    ``Float64`` value is NaN. Rule checks belong to the validators.

    ``source_date_epoch`` defaults to the ``SOURCE_DATE_EPOCH`` environment variable;
    without either the build fails.
    """
    output = Path(output)
    if output.is_dir():
        raise WriterError(f"{output} is a directory; pass the path of the .sqlite file")
    epoch = _resolve_epoch(source_date_epoch)
    prov_ids = _check_prov(prov, sources)
    names = [t.schema.name for t in tables]
    if len(set(names)) != len(names):
        raise WriterError("duplicate table names")
    for name in names:
        if name in BUILTIN_SCHEMAS:
            raise WriterError(
                f"table {name!r} is built in: pass it as prov, namespaces, relations or dropped"
            )
    stored = [sqlite_name(n).lower() for n in names]  # SQLite folds the case of names
    if len(set(stored)) != len(stored):
        raise WriterError(f"two tables map to one SQLite table name: {sorted(stored)}")
    ordered = sorted(tables, key=lambda t: sqlite_name(t.schema.name))
    prepared = [_prepare(t, prov_ids) for t in ordered]
    meta_rows = _meta_rows(meta, epoch, _input_records(inputs, input_root))
    namespace_rows = _namespace_rows(namespaces)
    relation_rows = _relation_rows(relations)
    ref_rows = sorted({(r,) for r in refs})
    dropped_rows = _dropped_rows(dropped)

    tmp = _create_tmp(output)
    try:
        con = sqlite3.connect(tmp, isolation_level=None)
        try:
            _write(
                con,
                tables=prepared,
                meta_rows=meta_rows,
                sources=sources,
                prov=prov,
                namespace_rows=namespace_rows,
                relation_rows=relation_rows,
                ref_rows=ref_rows,
                dropped_rows=dropped_rows,
            )
        finally:
            con.close()
        _fsync(tmp)
        os.replace(tmp, output)
    except (sqlite3.Error, OSError) as exc:
        _remove_tmp(tmp)
        raise WriterError(_failure_message(output, exc)) from exc
    except BaseException:
        _remove_tmp(tmp)
        raise
    _fsync_dir(output.parent)
    return output


def _write(
    con: sqlite3.Connection,
    *,
    tables: list[_Prepared],
    meta_rows: list[tuple[str, str | None]],
    sources: Sequence[dict[str, Any]],
    prov: Sequence[ProvRecord],
    namespace_rows: list[tuple[Any, ...]],
    relation_rows: list[tuple[Any, ...]],
    ref_rows: list[tuple[str]],
    dropped_rows: list[tuple[Any, ...]],
) -> None:
    con.execute(f"PRAGMA page_size = {_PAGE_SIZE}")
    con.execute("PRAGMA journal_mode = DELETE")
    con.execute("PRAGMA synchronous = OFF")
    con.execute("BEGIN")
    try:
        for ddl in _METADATA_DDL:
            con.execute(ddl)
        con.executemany("INSERT INTO _mundi_meta VALUES (?, ?)", meta_rows)
        con.executemany(
            "INSERT INTO _mundi_columns VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [row for t in tables for row in _column_rows(t.schema)],
        )
        placeholders = ",".join("?" * len(_SOURCE_FIELDS))
        con.executemany(
            f"INSERT INTO _mundi_sources VALUES ({placeholders})",
            [
                tuple(s.get(f) for f in _SOURCE_FIELDS)
                for s in sorted(sources, key=lambda s: s["source_id"])
            ],
        )
        con.executemany(
            "INSERT INTO _mundi_prov VALUES (?,?,?,?)",
            [(p.prov, p.source_id, p.ref, p.method) for p in sorted(prov, key=lambda p: p.prov)],
        )
        con.executemany(
            "INSERT INTO _mundi_namespaces VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", namespace_rows
        )
        con.executemany("INSERT INTO _mundi_relations VALUES (?,?,?,?)", relation_rows)
        con.executemany("INSERT INTO _mundi_refs VALUES (?)", ref_rows)
        con.executemany("INSERT INTO _mundi_dropped VALUES (?,?,?,?)", dropped_rows)
        for table in tables:
            _insert_table(con, table)
        bad = con.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            raise WriterError(f"foreign key violations: {bad[:5]}")
    except sqlite3.IntegrityError as exc:
        raise WriterError(f"constraint violated while writing: {exc}") from exc
    con.execute("COMMIT")
    con.execute("ANALYZE")
    mode = con.execute("PRAGMA journal_mode = DELETE").fetchone()
    if mode is None or str(mode[0]).lower() != "delete":
        raise WriterError(f"journal_mode is {mode}, expected delete")


def _insert_table(con: sqlite3.Connection, table: _Prepared) -> None:
    """Create and fill one data table. Rows are already in primary-key order."""
    name = sqlite_name(table.schema.name)
    con.execute(_table_ddl(table.schema))
    marks = ",".join("?" * (len(table.schema.columns) + 1))
    con.executemany(f'INSERT INTO "{name}" VALUES ({marks})', table.rows())
    for columns in table.schema.indexes:
        listed = ", ".join(f'"{c}"' for c in columns)
        con.execute(f'CREATE INDEX "{index_name(table.schema, columns)}" ON "{name}" ({listed})')


# ------------------------------------------------------------------------ prepare


@dataclass(frozen=True)
class _Prepared:
    schema: TableSchema
    columns: list[list[Any]]  # python values per column, `_prov` last

    def rows(self) -> Iterator[tuple[Any, ...]]:
        return zip(*self.columns, strict=True)


def _resolve_epoch(explicit: int | None) -> int:
    if explicit is not None:
        if isinstance(explicit, bool) or not isinstance(explicit, int):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise WriterError(f"source_date_epoch must be an integer, got {explicit!r}")
        epoch = explicit
    else:
        text = os.environ.get("SOURCE_DATE_EPOCH")
        if text is None or text == "":
            raise WriterError(
                "no build time: pass source_date_epoch or set SOURCE_DATE_EPOCH "
                "(the writer never reads the wall clock)"
            )
        try:
            epoch = int(text)
        except ValueError as exc:
            raise WriterError(f"SOURCE_DATE_EPOCH must be an integer, got {text!r}") from exc
    if epoch < 0:
        raise WriterError(f"source date epoch must not be negative, got {epoch}")
    return epoch


def _check_source(source: dict[str, Any]) -> str:
    """Validate one ``_mundi_sources`` row with ``sources.check_source_row``; return its id."""
    try:
        check_source_row(source)
    except SourceError as exc:
        raise WriterError(str(exc)) from exc
    return source["source_id"]


def _check_prov(prov: Sequence[ProvRecord], sources: Sequence[dict[str, Any]]) -> set[int]:
    source_ids: set[str] = set()
    for source in sources:
        source_id = _check_source(source)
        if source_id in source_ids:
            raise WriterError(f"duplicate source_id {source_id!r}")
        source_ids.add(source_id)
    ids: set[int] = set()
    triples: dict[tuple[str, str, str], int] = {}
    for record in prov:
        if isinstance(record.prov, bool) or not isinstance(record.prov, int):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise WriterError(f"prov id must be an integer, got {record.prov!r}")
        if record.prov in ids:
            raise WriterError(f"duplicate prov id {record.prov}")
        ids.add(record.prov)
        if record.source_id not in source_ids:
            raise WriterError(f"prov {record.prov}: unknown source_id {record.source_id!r}")
        method = record.method
        if method not in _PROV_METHODS and not (
            method.startswith("derived:") and len(method) > len("derived:")
        ):
            raise WriterError(f"prov {record.prov}: invalid method {method!r}")
        if not isinstance(record.ref, str) or not _ISO_DATE.fullmatch(record.ref):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise WriterError(f"prov {record.prov}: ref must be an ISO date YYYY-MM-DD")
        try:
            dt.date.fromisoformat(record.ref)
        except ValueError as exc:
            raise WriterError(f"prov {record.prov}: ref {record.ref!r} is not a date") from exc
        triple = (record.source_id, record.ref, method)
        if triple in triples:
            raise WriterError(
                f"prov {record.prov} repeats (source_id, ref, method) {triple} of prov {triples[triple]}"
            )
        triples[triple] = record.prov
    return ids


def _series(frame: pd.DataFrame, name: str) -> pd.Series:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
    return frame[name]  # pyright: ignore[reportReturnType, reportUnknownVariableType]


def _dtype_ok(spec: ColumnSpec, dtype: object) -> bool:
    return bool(dtype == spec.pandas_dtype())


def _prepare(table: TableInput, prov_ids: set[int]) -> _Prepared:
    schema, frame = table.schema, table.frame
    where = f"table {schema.name!r}"
    expected = [c.name for c in schema.columns] + [PROV_COLUMN]
    if frame.columns.has_duplicates or set(frame.columns) != set(expected):
        raise WriterError(f"{where}: columns {list(frame.columns)} do not match {expected}")
    for spec in schema.columns:
        if not _dtype_ok(spec, frame[spec.name].dtype):
            raise WriterError(
                f"{where}, column {spec.name!r}: dtype {frame[spec.name].dtype} "
                f"does not match the schema ({spec.dtype})"
            )
    prov_series = frame[PROV_COLUMN]
    if prov_series.dtype != pd.Int64Dtype():
        raise WriterError(f"{where}: _prov must be Int64, got {prov_series.dtype}")
    if bool(prov_series.isna().any()):
        raise WriterError(f"{where}: _prov has missing values")
    unknown = sorted(set(prov_series.astype("int64").tolist()) - prov_ids)
    if unknown:
        raise WriterError(f"{where}: _prov values {unknown[:5]} are not in the prov records")
    pk = list(schema.primary_key)
    repeated = frame.duplicated(subset=pk, keep=False)
    if bool(repeated.any()):
        dup = frame.loc[repeated, pk].iloc[0].tolist()
        raise WriterError(f"{where}: duplicate primary key {dup}")
    if len(frame):
        frame = frame.sort_values(pk, kind="stable")
    columns = [_to_sql(schema.name, spec, _series(frame, spec.name)) for spec in schema.columns]
    columns.append(frame[PROV_COLUMN].astype("int64").tolist())
    return _Prepared(schema, columns)


def _to_sql(table: str, spec: ColumnSpec, series: pd.Series) -> list[Any]:  # pyright: ignore[reportUnknownParameterType, reportMissingTypeArgument]
    """Python values for one column, with NA as ``None``."""
    where = f"table {table!r}, column {spec.name!r}"
    missing: np.ndarray[Any, Any] = series.isna().to_numpy(dtype=bool)
    if missing.any() and not spec.nullable:
        raise WriterError(f"{where}: missing value in a non-nullable column")
    values: list[Any]
    match spec.dtype:
        case "Int64":
            values = series.to_numpy(dtype="int64", na_value=0).tolist()
        case "Float64":
            floats = series.to_numpy(dtype="float64", na_value=0.0)
            if np.isnan(floats[~missing]).any():
                raise WriterError(f"{where}: NaN cannot be stored in SQLite (it would become NULL)")
            floats[floats == 0.0] = 0.0  # -0.0 -> 0.0, as the codec does (SQLite drops the sign)
            values = floats.tolist()
        case "boolean":
            values = series.to_numpy(dtype=bool, na_value=False).astype("int64").tolist()
        case "string":
            values = series.astype(object).tolist()
            for v in values:
                if v is None or v is pd.NA:
                    continue
                try:
                    codec.check_string(v)
                except (TypeError, ValueError) as exc:
                    raise WriterError(f"{where}: {exc}") from exc
        case "category":
            values = series.astype(object).tolist()
        case "date":
            values = [None if pd.isna(v) else v.date().isoformat() for v in series.tolist()]
        case _:  # wkb
            values = series.tolist()
            for v in values:
                if not (v is None or v is pd.NA or isinstance(v, bytes)):
                    raise WriterError(f"{where}: wkb values must be bytes, got {type(v).__name__}")
    if missing.any():
        values = [None if m else v for v, m in zip(values, missing.tolist(), strict=True)]
    return values


# ---------------------------------------------------------------------- metadata


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _writer_version() -> str:
    try:
        return metadata.version("mundi-build")
    except metadata.PackageNotFoundError:
        return "unknown"


_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _input_records(inputs: Sequence[Path], root: Path | None) -> list[dict[str, object]]:
    records: dict[str, dict[str, object]] = {}
    base = Path(root).resolve() if root is not None else None
    for item in inputs:
        path = Path(item)
        if base is not None:
            path = (base / path).resolve()  # a relative input is relative to input_root
            try:
                rel = path.relative_to(base)
            except ValueError as exc:
                raise WriterError(f"input {path} is not inside input_root {root}") from exc
        else:
            rel = Path(path.name)
        key = rel.as_posix()
        if key in records:
            raise WriterError(f"duplicate input path {key!r}")
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as handle:
            while chunk := handle.read(1 << 20):
                digest.update(chunk)
                size += len(chunk)
        records[key] = {"path": key, "size": size, "sha256": digest.hexdigest()}
    return [records[k] for k in sorted(records)]


def _meta_rows(
    meta: PackageMeta, epoch: int, inputs: list[dict[str, object]]
) -> list[tuple[str, str | None]]:
    build_time = dt.datetime.fromtimestamp(epoch, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    values: dict[str, str | None] = {
        "package": meta.package,
        "provider": meta.provider,
        "data_version": meta.data_version,
        "schema_version": str(SCHEMA_VERSION),
        "built_against": _json(dict(meta.built_against)),
        "built_against_spine": meta.built_against_spine,
        "edge_hash": meta.edge_hash,
        "inputs": _json(inputs),
        "build_time": build_time,
        "writer": f"mundi-build {_writer_version()}",
    }
    expected = META_KEYS
    if meta.provider == _SPINE_PROVIDER:
        values["spine_version"] = meta.data_version  # derived, so it cannot disagree
        expected = (*META_KEYS, "spine_version")
    assert sorted(values) == sorted(expected)
    return sorted(values.items())


def _column_rows(schema: TableSchema) -> list[tuple[Any, ...]]:
    bins = (
        None
        if schema.bins is None
        else _json(
            {
                "edges": list(schema.bins.edges),
                "open_last": schema.bins.open_last,
                "columns": list(schema.bins.columns),
            }
        )
    )
    return [
        (
            sqlite_name(schema.name),
            c.name,
            c.dtype,
            int(c.nullable),
            schema.kind,
            schema.universe,
            c.unit,
            c.doc,
            _json(list(c.levels)) if c.levels else None,
            schema.fill_policy,
            int(schema.mixed_source),
            int(schema.mixed_ref),
            schema.overlap_basis,
            schema.territory_basis,
            bins,
        )
        for c in schema.columns
    ]


def _check_namespace(n: NamespaceSpec) -> None:
    where = f"namespace {n.prefix!r}"
    if not n.scope:
        raise WriterError(f"{where}: empty scope")
    if not n.system:
        raise WriterError(f"{where}: empty system")
    if n.shape_class is not None and n.shape_class not in _SHAPE_CLASSES:
        raise WriterError(f"{where}: shape_class must be one of {_SHAPE_CLASSES}")
    shape = (n.shape_class, n.min_len, n.max_len)
    if n.head_only and any(v is not None for v in shape):
        raise WriterError(f"{where}: shape_class, min_len and max_len must be null if head_only")
    if not n.head_only and any(v is None for v in shape):
        raise WriterError(
            f"{where}: shape_class, min_len and max_len are required unless head_only"
        )
    if n.min_len is not None and n.max_len is not None:
        if n.min_len < 1:
            raise WriterError(f"{where}: min_len must be at least 1, got {n.min_len}")
        if n.min_len > n.max_len:
            raise WriterError(f"{where}: min_len {n.min_len} is above max_len {n.max_len}")
    if n.alias_only and n.region_type is not None:
        raise WriterError(f"{where}: region_type must be null if alias_only")
    if not n.alias_only and n.region_type is None:
        raise WriterError(f"{where}: region_type is required unless alias_only")


def _namespace_rows(namespaces: Sequence[NamespaceSpec]) -> list[tuple[Any, ...]]:
    for n in namespaces:
        _check_namespace(n)
    keys = [(n.scope, n.system) for n in namespaces]
    if len(set(keys)) != len(keys):
        raise WriterError("duplicate namespaces (scope, system)")
    return [
        (
            n.scope,
            n.system,
            n.shape_class,
            n.min_len,
            n.max_len,
            int(n.alias_only),
            int(n.typed_head),
            int(n.head_only),
            n.admin_level,
            n.region_type,
            n.authority,
            n.source,
            n.owner,
            n.doc,
        )
        for n in sorted(namespaces, key=lambda n: (n.scope, n.system))
    ]


def _relation_rows(relations: Sequence[RelationSpec]) -> list[tuple[Any, ...]]:
    names = [r.relation for r in relations]
    if len(set(names)) != len(names):
        raise WriterError("duplicate relation names")
    for relation in relations:
        if not _RELATION_NAME.fullmatch(relation.relation):
            raise WriterError(f"relation {relation.relation!r}: name must match [a-z][a-z0-9_]*")
        if relation.kind not in _RELATION_KINDS:
            raise WriterError(f"relation {relation.relation!r}: kind must be partition or overlay")
    return [
        (r.relation, r.kind, r.owner, r.doc) for r in sorted(relations, key=lambda r: r.relation)
    ]


def _dropped_rows(dropped: pd.DataFrame | None) -> list[tuple[Any, ...]]:
    if dropped is None or dropped.empty:
        return []
    missing = [c for c in _DROPPED_FIELDS if c not in dropped.columns]
    if missing:
        raise WriterError(f"dropped frame lacks columns {missing}")
    rows: list[tuple[Any, ...]] = []
    for source_id, row, reason, raw in dropped[list(_DROPPED_FIELDS)].itertuples(index=False):
        rows.append(
            (
                None if pd.isna(source_id) else str(source_id),
                None if pd.isna(row) else int(row),
                None if pd.isna(reason) else str(reason),
                None if pd.isna(raw) else str(raw),
            )
        )
    # `_mundi_dropped` has no key: sort so the bytes do not depend on the frame order.
    return sorted(rows, key=lambda r: tuple((v is not None, v if v is not None else 0) for v in r))


# --------------------------------------------------------------------------- DDL

_METADATA_DDL = (
    "CREATE TABLE _mundi_meta (key TEXT PRIMARY KEY, value TEXT)",
    """CREATE TABLE _mundi_columns (
        table_name TEXT NOT NULL, column_name TEXT NOT NULL, dtype TEXT NOT NULL,
        nullable INTEGER NOT NULL, kind TEXT NOT NULL, universe TEXT NOT NULL,
        unit TEXT, doc TEXT, levels TEXT, fill_policy TEXT NOT NULL,
        mixed_source INTEGER NOT NULL, mixed_ref INTEGER NOT NULL,
        overlap_basis TEXT, territory_basis TEXT, bins TEXT,
        PRIMARY KEY (table_name, column_name))""",
    """CREATE TABLE _mundi_sources (
        source_id TEXT PRIMARY KEY, publisher TEXT, dataset TEXT, revision TEXT, url TEXT,
        license TEXT, attribution TEXT, license_status TEXT, retrieved TEXT, sha256 TEXT,
        encoding TEXT, separator TEXT, quoting TEXT)""",
    """CREATE TABLE _mundi_prov (
        prov INTEGER PRIMARY KEY,
        source_id TEXT NOT NULL REFERENCES _mundi_sources(source_id),
        ref TEXT NOT NULL, method TEXT NOT NULL)""",
    """CREATE TABLE _mundi_namespaces (
        scope TEXT NOT NULL, system TEXT NOT NULL, shape_class TEXT,
        min_len INTEGER, max_len INTEGER, alias_only INTEGER NOT NULL,
        typed_head INTEGER NOT NULL, head_only INTEGER NOT NULL, admin_level INTEGER,
        region_type TEXT, authority TEXT NOT NULL, source TEXT, owner TEXT NOT NULL,
        doc TEXT NOT NULL, PRIMARY KEY (scope, system))""",
    """CREATE TABLE _mundi_relations (
        relation TEXT PRIMARY KEY, kind TEXT NOT NULL, owner TEXT NOT NULL,
        doc TEXT NOT NULL)""",
    "CREATE TABLE _mundi_refs (id TEXT PRIMARY KEY)",
    "CREATE TABLE _mundi_dropped (source_id TEXT, row INTEGER, reason TEXT, raw TEXT)",
)


def _table_ddl(schema: TableSchema) -> str:
    columns = [
        f'"{c.name}" {SQLITE_TYPES[c.dtype]}' + ("" if c.nullable else " NOT NULL")
        for c in schema.columns
    ]
    columns.append(f'"{PROV_COLUMN}" INTEGER NOT NULL REFERENCES _mundi_prov(prov)')
    key = ", ".join(f'"{k}"' for k in schema.primary_key)
    name = sqlite_name(schema.name)
    return f'CREATE TABLE "{name}" ({", ".join(columns)}, PRIMARY KEY ({key})) WITHOUT ROWID'


# ------------------------------------------------------------------ file handling


def _create_tmp(output: Path) -> Path:
    """Create an empty, uniquely named temporary file next to ``output``.

    The name is ``<output name>.<random>.tmp``, so two builds of one ``output`` never
    share a temporary file and a build only ever removes the file it created.
    """
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=output.parent, prefix=output.name + ".", suffix=".tmp")
    except OSError as exc:
        raise WriterError(_failure_message(output, exc)) from exc
    os.close(fd)
    tmp = Path(name)
    try:
        tmp.chmod(0o644)  # mkstemp creates 0600; a published data file is world-readable
    except OSError as exc:
        _remove_tmp(tmp)
        raise WriterError(_failure_message(output, exc)) from exc
    return tmp


def _failure_message(output: Path, exc: sqlite3.Error | OSError) -> str:
    text = f"cannot build {output}: {exc}"
    if isinstance(exc, OSError):
        text += ". On Windows, stop every process holding mundi and retry (ADR 0003)."
    return text


def _remove_tmp(tmp: Path) -> None:
    for path in (tmp, tmp.with_name(tmp.name + "-journal")):
        path.unlink(missing_ok=True)


def _fsync(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:  # Windows cannot open directories
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
