"""The SQLite writer and the ``_mundi_*`` metadata tables (ADR 0003, 0004, 0007).

``build`` writes ``<name>.sqlite.tmp`` next to the target, finishes it (``ANALYZE``,
rollback journal, close, fsync) and publishes it with ``os.replace``. The published
path is never opened for writing, so readers holding the old inode stay consistent.

Every timestamp comes from ``SOURCE_DATE_EPOCH`` (argument or environment variable);
no wall clock is read. Rows go in primary-key order, so the same inputs give the same
bytes.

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
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from mundi_build import codec
from mundi_build.schema import (
    PROV_COLUMN,
    PROV_SCHEMA,
    SQLITE_TYPES,
    ColumnSpec,
    TableSchema,
    load_schema,
)

__all__ = [
    "SCHEMA_VERSION",
    "LoadedTables",
    "NamespaceSpec",
    "PackageMeta",
    "ProvRecord",
    "RelationSpec",
    "TableInput",
    "WriterError",
    "build",
    "load_tables",
    "open_built",
    "read_meta",
]

SCHEMA_VERSION = 1
"""File-format version stored in ``_mundi_meta.schema_version`` (ADR 0007)."""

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
_JSON_META_KEYS = ("built_against", "inputs")
_NULLABLE_TEXT_META_KEYS = ("built_against_spine", "edge_hash")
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
_PAGE_SIZE = 4096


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


@dataclass(frozen=True)
class NamespaceSpec:
    """One ``_mundi_namespaces`` row."""

    prefix: str
    system: str
    shape: str
    owner: str
    admin_level: int | None
    alias_only: bool = False


@dataclass(frozen=True)
class RelationSpec:
    """One ``_mundi_relations`` row. ``kind`` is ``partition`` or ``overlay``."""

    name: str
    kind: str


@dataclass(frozen=True)
class TableInput:
    """A data table: its schema and a frame with the schema columns plus ``_prov``."""

    schema: TableSchema
    frame: pd.DataFrame


# ------------------------------------------------------------------ public helpers


@dataclass(frozen=True)
class LoadedTables:
    """The committed tables of a package and its provenance records."""

    tables: list[TableInput]
    prov: list[ProvRecord]


def load_tables(schema_dir: Path, data_dir: Path) -> LoadedTables:
    """Load every ``*.schema.toml`` in ``schema_dir`` and its CSV from ``data_dir``.

    CSV files are read with ``codec.read_table``. The frames carry the ``_prov``
    column. ``_prov.csv`` (schema ``schema.PROV_SCHEMA``) gives the provenance
    records; it must exist when any table does. Tables come sorted by name, records
    by ``prov``. ``build(tables=loaded.tables, prov=loaded.prov, ...)`` works as is.
    """
    schema_dir, data_dir = Path(schema_dir), Path(data_dir)
    tables = [
        TableInput(schema, codec.read_table(schema, data_dir))
        for schema in (load_schema(p) for p in sorted(schema_dir.glob("*.schema.toml")))
    ]
    prov_path = data_dir / f"{PROV_SCHEMA.name}.csv"
    if not prov_path.is_file():
        if tables:
            raise WriterError(f"{prov_path} not found: every table row needs a _prov record")
        return LoadedTables(tables, [])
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
    return LoadedTables(tables, records)


def open_built(path: Path) -> sqlite3.Connection:
    """Open a built file read-only and immutable, the way the core does (ADR 0003)."""
    uri = f"{Path(path).resolve().as_uri()}?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True)


def read_meta(path: Path) -> dict[str, object]:
    """Return ``_mundi_meta`` decoded.

    ``schema_version`` is an ``int``; ``built_against`` and ``inputs`` are parsed JSON;
    ``built_against_spine`` and ``edge_hash`` are text or ``None``; the other keys stay
    text.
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
        elif key in _NULLABLE_TEXT_META_KEYS:
            meta[key] = None if value == "null" else value
        else:
            meta[key] = value
    return meta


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
    as ``output + ".tmp"`` in the same directory and moved with ``os.replace``. A
    failed or killed build leaves ``output`` untouched.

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
    prepared = [_prepare(t, prov_ids) for t in tables]
    meta_rows = _meta_rows(meta, epoch, _input_records(inputs, input_root))
    namespace_rows = _namespace_rows(namespaces)
    relation_rows = _relation_rows(relations)
    ref_rows = sorted({(r,) for r in refs})
    dropped_rows = _dropped_rows(dropped)

    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".tmp")
    _remove_tmp(tmp)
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
        con.close()
    except BaseException:
        con.close()
        _remove_tmp(tmp)
        raise
    _fsync(tmp)
    try:
        os.replace(tmp, output)
    except OSError as exc:
        _remove_tmp(tmp)
        raise WriterError(
            f"cannot publish {output}: {exc}. On Windows, stop every process "
            "holding mundi and retry (ADR 0003)."
        ) from exc
    _fsync_dir(output.parent)
    return output


def _write(
    con: sqlite3.Connection,
    *,
    tables: list[_Prepared],
    meta_rows: list[tuple[str, str]],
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
        con.executemany("INSERT INTO _mundi_namespaces VALUES (?,?,?,?,?,?)", namespace_rows)
        con.executemany("INSERT INTO _mundi_relations VALUES (?,?)", relation_rows)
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
    con.execute(_table_ddl(table.schema))
    marks = ",".join("?" * (len(table.schema.columns) + 1))
    con.executemany(f'INSERT INTO "{table.schema.name}" VALUES ({marks})', table.rows())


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


def _check_prov(prov: Sequence[ProvRecord], sources: Sequence[dict[str, Any]]) -> set[int]:
    source_ids: set[str] = set()
    for source in sources:
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not source_id:
            raise WriterError(f"source without a source_id: {source!r}")
        if source_id in source_ids:
            raise WriterError(f"duplicate source_id {source_id!r}")
        source_ids.add(source_id)
    ids: set[int] = set()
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
            values = floats.tolist()
        case "boolean":
            values = series.to_numpy(dtype=bool, na_value=False).astype("int64").tolist()
        case "string" | "category":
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


def _input_records(inputs: Sequence[Path], root: Path | None) -> list[dict[str, object]]:
    records: dict[str, dict[str, object]] = {}
    for item in inputs:
        path = Path(item)
        if root is not None:
            try:
                rel = path.relative_to(root)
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
) -> list[tuple[str, str]]:
    build_time = dt.datetime.fromtimestamp(epoch, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    values = {
        "package": meta.package,
        "provider": meta.provider,
        "data_version": meta.data_version,
        "schema_version": str(SCHEMA_VERSION),
        "built_against": _json(dict(meta.built_against)),
        "built_against_spine": "null"
        if meta.built_against_spine is None
        else meta.built_against_spine,
        "edge_hash": "null" if meta.edge_hash is None else meta.edge_hash,
        "inputs": _json(inputs),
        "build_time": build_time,
        "writer": f"mundi-build {_writer_version()}",
    }
    assert sorted(values) == sorted(META_KEYS)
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
            schema.name,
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


def _namespace_rows(namespaces: Sequence[NamespaceSpec]) -> list[tuple[Any, ...]]:
    prefixes = [n.prefix for n in namespaces]
    if len(set(prefixes)) != len(prefixes):
        raise WriterError("duplicate namespace prefixes")
    return [
        (n.prefix, n.system, n.shape, n.owner, n.admin_level, int(n.alias_only))
        for n in sorted(namespaces, key=lambda n: n.prefix)
    ]


def _relation_rows(relations: Sequence[RelationSpec]) -> list[tuple[Any, ...]]:
    names = [r.name for r in relations]
    if len(set(names)) != len(names):
        raise WriterError("duplicate relation names")
    for relation in relations:
        if relation.kind not in _RELATION_KINDS:
            raise WriterError(f"relation {relation.name!r}: kind must be partition or overlay")
    return [(r.name, r.kind) for r in sorted(relations, key=lambda r: r.name)]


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
    return rows


# --------------------------------------------------------------------------- DDL

_METADATA_DDL = (
    "CREATE TABLE _mundi_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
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
        prefix TEXT PRIMARY KEY, system TEXT, shape TEXT, owner TEXT,
        admin_level INTEGER, alias_only INTEGER)""",
    "CREATE TABLE _mundi_relations (name TEXT PRIMARY KEY, kind TEXT)",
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
    return f'CREATE TABLE "{schema.name}" ({", ".join(columns)}, PRIMARY KEY ({key})) WITHOUT ROWID'


# ------------------------------------------------------------------ file handling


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
