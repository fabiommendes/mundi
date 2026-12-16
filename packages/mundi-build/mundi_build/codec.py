"""The single CSV codec for committed tables (ADR 0004).

File format, one record per line:

- UTF-8, LF line endings, one header row with the schema column names plus the
  implicit trailing ``_prov`` column (``TableSchema.storage_columns``), rows sorted
  by primary key (Unicode code point order for strings).
- Fields are quoted with ``"`` only when they contain ``,`` or ``"`` (the quote is
  doubled). This is what ``csv.QUOTE_MINIMAL`` does and it is deterministic.
- Escapes inside values: ``\\`` for a backslash, ``\\r`` for CR, ``\\n`` for LF.
  The NA token is the two characters ``\\N``, so the literal string ``\\N`` is stored
  as ``\\\\N``.
- ``Int64`` is integer text, ``Float64`` is ``repr`` (``inf`` and ``-inf`` are
  allowed; NaN is refused, since SQLite cannot store it; ``-0.0`` is normalized to
  ``0.0`` because SQLite reads it back that way), ``boolean`` is ``true``/``false``,
  ``date`` is ISO ``YYYY-MM-DD``, ``wkb`` is lowercase hex, ``category`` and ``string`` are text. Empty strings, non-NFC
  strings and control characters (C0 including tab, DEL, C1; CR and LF are escaped
  instead) are refused.

Rows in error messages are 0-based positions among the data rows.
"""

from __future__ import annotations

import csv
import datetime as dt
import decimal
import io
import itertools
import math
import os
import re
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from mundi_build.schema import TableSchema, find_control_character

__all__ = [
    "NA_TOKEN",
    "CodecError",
    "check_roundtrip",
    "check_string",
    "decode",
    "encode",
    "read_table",
    "scale_column",
    "to_float64",
    "write_table",
]

NA_TOKEN = "\\N"
_INT64_MIN = -(2**63)
_INT64_MAX = 2**63 - 1
_INT_RE = re.compile(r"(0|-?[1-9][0-9]*)\Z")
_FLOAT_RE = re.compile(r"-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?\Z")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_HEX_RE = re.compile(r"([0-9a-fA-F]{2})+\Z")
_KEY_RE = re.compile(r"[A-Za-z0-9_]+\Z")


class CodecError(ValueError):
    """A value, file or operation the codec refuses.

    ``table``, ``row`` (0-based data row) and ``column`` locate the problem; they are
    also part of the message.
    """

    def __init__(
        self,
        message: str,
        *,
        table: str,
        row: int | None = None,
        column: str | None = None,
    ) -> None:
        where = f"table {table!r}"
        if row is not None:
            where += f", row {row}"
        if column is not None:
            where += f", column {column!r}"
        super().__init__(f"{where}: {message}")
        self.table = table
        self.row = row
        self.column = column


# --------------------------------------------------------------------- values


def _is_missing(value: object, *, nan_is_value: bool) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    return not nan_is_value and isinstance(value, float) and math.isnan(value)


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


_UNESCAPES = {"\\": "\\", "r": "\r", "n": "\n"}


def _unescape(text: str) -> str | None:
    """Undo ``_escape``; ``None`` if ``text`` holds an invalid escape sequence."""
    if "\\" not in text:
        return text
    out: list[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char != "\\":
            out.append(char)
            i += 1
            continue
        if i + 1 >= len(text) or text[i + 1] not in _UNESCAPES:
            return None
        out.append(_UNESCAPES[text[i + 1]])
        i += 2
    return "".join(out)


def check_string(value: str) -> None:
    """Raise ``ValueError`` unless ``value`` may be stored as a ``string`` cell.

    The one rule set for string values (ADR 0004), shared by the codec and the
    writer: not empty, NFC-normalized, no control character (see
    ``schema.find_control_character``) and encodable as UTF-8.
    """
    if value == "":
        raise ValueError("empty string (use a missing value instead)")
    if not value.isascii() and unicodedata.normalize("NFC", value) != value:
        raise ValueError(f"string {value!r} is not NFC-normalized")
    control = find_control_character(value)
    if control is not None:
        raise ValueError(f"string {value!r} has a {control}")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"string is not valid UTF-8: {exc}") from exc


def _format_string(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"expected a string, got {type(value).__name__}")
    check_string(value)
    return _escape(value)


def _make_category_formatter(levels: tuple[str, ...]) -> Callable[[object], str]:
    allowed = frozenset(levels)

    def fmt(value: object) -> str:
        if not isinstance(value, str) or value not in allowed:
            raise ValueError(f"{value!r} is not one of the levels {list(levels)}")
        return _escape(value)

    return fmt


def _format_int(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, int | np.integer):
        raise TypeError(f"expected an integer, got {type(value).__name__} {value!r}")
    number = int(value)
    if not _INT64_MIN <= number <= _INT64_MAX:
        raise ValueError(f"{number} does not fit in Int64")
    return str(number)


def _format_float(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, int | float | np.integer | np.floating):
        raise TypeError(f"expected a number, got {type(value).__name__} {value!r}")
    number = float(value)
    if math.isnan(number):
        raise ValueError("NaN is not allowed (SQLite cannot store it); use a missing value")
    if math.isinf(number):
        return "inf" if number > 0 else "-inf"
    if number == 0.0:
        return "0.0"  # -0.0 is normalized: SQLite reads it back as 0.0
    return repr(number)


def _format_bool(value: object) -> str:
    if not isinstance(value, bool | np.bool_):
        raise TypeError(f"expected a boolean, got {type(value).__name__} {value!r}")
    return "true" if value else "false"


def _format_date(value: object) -> str:
    if isinstance(value, pd.Timestamp | dt.datetime | np.datetime64):
        stamp = pd.Timestamp(value)
        if not isinstance(stamp, pd.Timestamp):
            raise TypeError(f"{value!r} is not a valid date")
        if stamp.time() != dt.time(0) or stamp.nanosecond:
            raise ValueError(f"{value!r} has a time of day")
        value = stamp.date()
    if not isinstance(value, dt.date):
        raise TypeError(f"expected a date, got {type(value).__name__} {value!r}")
    return value.isoformat()


def _format_wkb(value: object) -> str:
    if not isinstance(value, bytes | bytearray | memoryview):
        raise TypeError(f"expected bytes, got {type(value).__name__}")
    data = bytes(value)
    if not data:
        raise ValueError("empty wkb")
    return data.hex()


def _formatter(schema: TableSchema, column: str) -> Callable[[object], str]:
    spec = schema.column(column)
    match spec.dtype:
        case "Int64":
            return _format_int
        case "Float64":
            return _format_float
        case "string":
            return _format_string
        case "boolean":
            return _format_bool
        case "category":
            return _make_category_formatter(spec.levels)
        case "date":
            return _format_date
        case _:
            return _format_wkb


def _parse_float(text: str) -> float:
    if text in ("inf", "-inf"):
        return math.inf if text == "inf" else -math.inf
    if not _FLOAT_RE.match(text):
        raise ValueError(f"invalid float {text!r}")
    number = float(text)
    if math.isinf(number):
        raise ValueError(f"float {text!r} overflows")
    return 0.0 if number == 0.0 else number  # -0.0 is normalized to 0.0


def _parse_int(text: str) -> int:
    if not _INT_RE.match(text):
        raise ValueError(f"invalid integer {text!r}")
    number = int(text)
    if not _INT64_MIN <= number <= _INT64_MAX:
        raise ValueError(f"{number} does not fit in Int64")
    return number


def _parse_bool(text: str) -> bool:
    if text not in ("true", "false"):
        raise ValueError(f"invalid boolean {text!r} (expected true or false)")
    return text == "true"


def _parse_date(text: str) -> dt.date:
    if not _DATE_RE.match(text):
        raise ValueError(f"invalid date {text!r} (expected YYYY-MM-DD)")
    try:
        return dt.date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"invalid date {text!r}") from exc


def _parse_wkb(text: str) -> bytes:
    if not _HEX_RE.match(text):
        raise ValueError("invalid wkb hex")
    return bytes.fromhex(text)


def _parse_text(text: str) -> str:
    """Unescape a string cell and apply ``check_string``."""
    value = _unescape(text)
    if value is None:
        raise ValueError(f"invalid escape sequence in {text!r}")
    check_string(value)
    return value


def _parser(schema: TableSchema, column: str) -> Callable[[str], Any]:
    spec = schema.column(column)
    match spec.dtype:
        case "Int64":
            return _parse_int
        case "Float64":
            return _parse_float
        case "string":
            return _parse_text
        case "boolean":
            return _parse_bool
        case "category":
            levels = frozenset(spec.levels)

            def parse_category(text: str) -> str:
                value = _parse_text(text)
                if value not in levels:
                    raise ValueError(f"{value!r} is not one of the levels {list(spec.levels)}")
                return value

            return parse_category
        case "date":
            return _parse_date
        case _:
            return _parse_wkb


# ------------------------------------------------------------------- encoding


def _normalized(df: pd.DataFrame, schema: TableSchema) -> dict[str, list[Any]]:
    """Per column, the validated python values (``None`` for missing)."""
    columns = schema.storage_columns()
    names = [c.name for c in columns]
    if set(df.columns) != set(names) or len(df.columns) != len(names):
        raise CodecError(
            f"columns {list(df.columns)} do not match the schema columns {names}",
            table=schema.name,
        )
    out: dict[str, list[Any]] = {}
    for spec in columns:
        series = df[spec.name]
        fmt = _formatter(schema, spec.name)
        nan_is_value = isinstance(series.dtype, pd.Float64Dtype)
        values: list[Any] = []
        for row, value in enumerate(series.astype(object).tolist()):
            if _is_missing(value, nan_is_value=nan_is_value):
                if not spec.nullable or spec.name in schema.primary_key:
                    raise CodecError("missing value in a non-nullable column", table=schema.name,
                                     row=row, column=spec.name)  # fmt: skip
                values.append(None)
                continue
            try:
                fmt(value)
            except (ValueError, TypeError) as exc:
                raise CodecError(str(exc), table=schema.name, row=row, column=spec.name) from exc
            values.append(value)
        out[spec.name] = values
    return out


def _sort_key(
    values: dict[str, list[Any]], schema: TableSchema
) -> Callable[[int], tuple[Any, ...]]:
    def key(row: int) -> tuple[Any, ...]:
        parts: list[Any] = []
        for name in schema.primary_key:
            value = values[name][row]
            if isinstance(value, pd.Timestamp | np.datetime64):
                value = pd.Timestamp(value).date()
            elif isinstance(value, bytearray | memoryview):
                value = bytes(value)
            elif isinstance(value, np.generic):
                value = value.item()
            parts.append(value)
        return tuple(parts)

    return key


def _order(values: dict[str, list[Any]], schema: TableSchema, count: int) -> list[int]:
    key = _sort_key(values, schema)
    try:
        order = sorted(range(count), key=key)
    except TypeError as exc:  # e.g. NaN-free but mixed types cannot happen after validation
        raise CodecError(f"cannot sort by primary key: {exc}", table=schema.name) from exc
    for a, b in itertools.pairwise(order):
        if key(a) == key(b):
            raise CodecError(f"duplicate primary key {key(a)!r}", table=schema.name, row=max(a, b))
    return order


def encode(df: pd.DataFrame, schema: TableSchema) -> bytes:
    """Encode ``df`` as canonical CSV bytes, rows sorted by primary key.

    Raises ``CodecError`` on empty or non-NFC strings, values outside the dtype
    (including categories outside their levels), missing values in non-nullable or
    primary key columns, duplicate keys and column mismatches.
    """
    values = _normalized(df, schema)
    count = len(df)
    order = _order(values, schema, count)
    columns = schema.storage_columns()
    formatters = [_formatter(schema, c.name) for c in columns]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow([c.name for c in columns])
    for row in order:
        writer.writerow(
            [
                NA_TOKEN if values[c.name][row] is None else fmt(values[c.name][row])
                for c, fmt in zip(columns, formatters)
            ]
        )
    return buffer.getvalue().encode("utf-8")


# ------------------------------------------------------------------- decoding


def _build_column(spec_dtype: str, dtype: object, values: list[Any]) -> object:
    mask = np.array([v is None for v in values], dtype=bool)
    present = [v for v in values if v is not None]

    def dense(fill: Any, np_dtype: Any) -> Any:
        it = iter(present)
        return np.array([fill if m else next(it) for m in mask], dtype=np_dtype)

    match spec_dtype:
        case "Int64":
            return pd.arrays.IntegerArray(dense(0, np.int64), mask)
        case "Float64":
            return pd.arrays.FloatingArray(dense(0.0, np.float64), mask)
        case "boolean":
            return pd.arrays.BooleanArray(dense(False, np.bool_), mask)
        case "string":
            return pd.array(values, dtype=dtype)  # pyright: ignore[reportArgumentType]
        case "category":
            return pd.Categorical(values, dtype=dtype)  # pyright: ignore[reportArgumentType]
        case "date":
            iso = ["NaT" if v is None else v.isoformat() for v in values]
            return np.array(iso, dtype="datetime64[s]")
        case _:
            array = np.empty(len(values), dtype=object)
            for i, v in enumerate(values):
                array[i] = pd.NA if v is None else v
            return array


@contextmanager
def _field_size_limit(size: int) -> Iterator[None]:
    """Let ``csv`` read fields of ``size`` characters; its default limit is 131072.

    The shape of a large country is longer than that in hex. The limit is global to the
    process, so the previous one is restored, and it is never lowered.
    """
    previous = csv.field_size_limit()
    csv.field_size_limit(max(previous, size))
    try:
        yield
    finally:
        csv.field_size_limit(previous)


def decode(data: bytes, schema: TableSchema) -> pd.DataFrame:
    """Decode CSV bytes into a frame with exactly ``schema.pandas_dtypes()``.

    Rows keep the order of the file. Raises ``CodecError`` on CR characters (a CRLF
    checkout), invalid UTF-8, header mismatch, malformed rows or cells, empty or
    non-NFC strings, categories outside their levels and NA in non-nullable columns.
    """
    table = schema.name
    if b"\r" in data:
        raise CodecError(
            "found CR characters: the file has CRLF line endings (a git core.autocrlf "
            "checkout). Fix .gitattributes (`*.csv text eol=lf`) and check the file out again",
            table=table,
        )
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CodecError(f"not valid UTF-8: {exc}", table=table) from exc
    if not text.endswith("\n"):
        raise CodecError("the file does not end with a LF", table=table)
    lines = text[:-1].split("\n")
    with _field_size_limit(len(text)):
        reader = csv.reader(lines, strict=True)
        try:
            header = next(reader)
        except (StopIteration, csv.Error):
            raise CodecError("missing or malformed header", table=table) from None
        columns_spec = schema.storage_columns()
        names = [c.name for c in columns_spec]
        if header != names:
            raise CodecError(
                f"header {header} does not match the schema columns {names}", table=table
            )
        parsers = [_parser(schema, n) for n in names]
        columns: list[list[Any]] = [[] for _ in names]
        row = 0
        try:
            for record in reader:
                if len(record) != len(names):
                    raise CodecError(
                        f"expected {len(names)} fields, found {len(record)}", table=table, row=row
                    )
                for spec, parse, cell, out in zip(columns_spec, parsers, record, columns):
                    if cell == NA_TOKEN:
                        if not spec.nullable or spec.name in schema.primary_key:
                            raise CodecError("NA in a non-nullable column", table=table, row=row,
                                             column=spec.name)  # fmt: skip
                        out.append(None)
                        continue
                    try:
                        out.append(parse(cell))
                    except ValueError as exc:
                        raise CodecError(str(exc), table=table, row=row, column=spec.name) from exc
                row += 1
        except csv.Error as exc:
            raise CodecError(f"malformed CSV: {exc}", table=table, row=row) from exc
    dtypes = schema.pandas_dtypes()
    frame = pd.DataFrame(
        {
            spec.name: pd.Series(_build_column(spec.dtype, dtypes[spec.name], values))
            for spec, values in zip(columns_spec, columns)
        }
    )
    return frame


def to_float64(
    values: Sequence[float] | np.ndarray[Any, Any],
    na: Sequence[bool] | np.ndarray[Any, Any] | None = None,
) -> pd.arrays.FloatingArray:
    """Turn computed ``float64`` data into a ``Float64`` array, refusing NaN.

    ``values`` is numpy ``float64`` data (for example the result of a numpy division);
    ``na`` is an optional boolean mask of the positions that are missing. Pandas >= 3
    turns a NaN inside a ``Float64`` array into NA, which would make a ``0/0`` look
    like a missing value (ADR 0007), so a build step computes in numpy and passes the
    result through this function: it raises ``ValueError`` (with the first row) if any
    value that is not masked is NaN. The values under the mask are ignored and stored
    as missing. ``inf`` and ``-inf`` pass.
    """
    data = np.array(values, dtype=np.float64, copy=True)
    if data.ndim != 1:
        raise ValueError(f"expected one-dimensional data, got {data.ndim} dimensions")
    mask = np.zeros(data.shape, dtype=bool) if na is None else np.asarray(na, dtype=bool)
    if mask.shape != data.shape:
        raise ValueError(f"mask has shape {mask.shape}, values have shape {data.shape}")
    bad = np.flatnonzero(np.isnan(data) & ~mask)
    if bad.size:
        raise ValueError(
            f"NaN at row {int(bad[0])} ({bad.size} in all): a computed 0/0 or inf - inf; "
            "use a mask for missing values"
        )
    data[mask] = 0.0
    return pd.arrays.FloatingArray(data, mask.copy())


# ------------------------------------------------------------------ partitions


def _partition_key(schema: TableSchema, value: object) -> str:
    assert schema.partition_by is not None
    column, _, width = schema.partition_by.partition(":")
    if width:
        number = int(value)  # pyright: ignore[reportArgumentType]
        if number < 0:
            raise ValueError(f"negative partition value {number}")
        return str(number // int(width) * int(width))
    text = _format_string(value) if schema.column(column).dtype != "Int64" else str(value)
    if not _KEY_RE.match(text):
        raise ValueError(f"partition value {value!r} is not ASCII [A-Za-z0-9_]+")
    return text


def _partition_keys(df: pd.DataFrame, schema: TableSchema) -> list[str]:
    assert schema.partition_by is not None
    column = schema.partition_by.partition(":")[0]
    keys: list[str] = []
    for row, value in enumerate(df[column].astype(object).tolist()):
        if _is_missing(value, nan_is_value=False):
            raise CodecError("missing partition value", table=schema.name, row=row, column=column)
        try:
            keys.append(_partition_key(schema, value))
        except (ValueError, TypeError) as exc:
            raise CodecError(str(exc), table=schema.name, row=row, column=column) from exc
    return keys


def _file_name(schema: TableSchema, key: str | None) -> str:
    return f"{schema.name}.csv" if key is None else f"{schema.name}--{key}.csv"


def write_table(df: pd.DataFrame, schema: TableSchema, directory: Path) -> list[Path]:
    """Write the table into ``directory`` and return the written paths, sorted.

    One ``<table>.csv``, or one ``<table>--<key>.csv`` per partition when
    ``schema.partition_by`` is set (``year:10`` keys are the decade start, a column
    keys by its value, which must match ``[A-Za-z0-9_]+``). An empty partitioned
    table is a single header-only ``<table>.csv``. Every encoding happens before any
    file is touched. Each file is written as ``<name>.tmp`` and published with
    ``os.replace``, so a crash leaves the old or the new file, never a truncated one.
    Files of the same table that are not written (stale partitions, or the other
    layout) are removed after every file is published.
    """
    directory = Path(directory)
    contents: dict[str, bytes] = {}
    if schema.partition_by is None:
        contents[_file_name(schema, None)] = encode(df, schema)
    else:
        if len(df) == 0:
            contents[_file_name(schema, None)] = encode(df, schema)  # header-only marker
        else:
            keys = _partition_keys(df, schema)
            folded: dict[str, str] = {}
            for key in keys:
                if folded.setdefault(key.lower(), key) != key:
                    raise CodecError(
                        f"partition keys {folded[key.lower()]!r} and {key!r} differ only by case",
                        table=schema.name,
                    )
            key_series = pd.Series(keys, index=df.index)
            for key in sorted(set(keys)):
                part = df.loc[(key_series == key).to_numpy()]
                contents[_file_name(schema, key)] = encode(part, schema)
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    temporary: list[Path] = []
    try:
        for name in sorted(contents):
            path = directory / name
            tmp = path.with_name(name + ".tmp")
            temporary.append(tmp)
            tmp.write_bytes(contents[name])
        for name in sorted(contents):
            path = directory / name
            os.replace(path.with_name(name + ".tmp"), path)
            written.append(path)
    finally:
        for tmp in temporary:
            tmp.unlink(missing_ok=True)
    for stale in [directory / f"{schema.name}.csv", *directory.glob(f"{schema.name}--*.csv")]:
        if stale.name not in contents and stale.is_file():
            stale.unlink()
    return written


def read_table(schema: TableSchema, directory: Path) -> pd.DataFrame:
    """Read and concatenate the table's files, sorted by primary key.

    A partitioned table that is empty is a header-only ``<table>.csv``; reading it
    gives an empty frame with the schema dtypes. Raises ``CodecError`` if no file
    exists, a file fails to decode, a row sits in the wrong partition, a primary key
    repeats, a partitioned table has both ``<table>.csv`` and partition files, or its
    ``<table>.csv`` has rows.
    """
    directory = Path(directory)
    if schema.partition_by is None:
        paths = [directory / _file_name(schema, None)]
        if not paths[0].is_file():
            raise CodecError(f"file {paths[0]} not found", table=schema.name)
    else:
        paths = sorted(directory.glob(f"{schema.name}--*.csv"))
        marker = directory / _file_name(schema, None)
        if marker.is_file():
            if paths:
                raise CodecError(
                    f"both {marker.name} and partition files ({paths[0].name}, ...) exist "
                    f"in {directory}",
                    table=schema.name,
                )
            if len(decode(marker.read_bytes(), schema)):
                raise CodecError(
                    f"{marker.name} of a partitioned table must be header-only", table=schema.name
                )
            paths = [marker]
        elif not paths:
            raise CodecError(f"no partition files in {directory}", table=schema.name)
    frames: list[pd.DataFrame] = []
    for path in paths:
        frame = decode(path.read_bytes(), schema)
        if schema.partition_by is not None and path.name != _file_name(schema, None):
            expected = path.name[len(schema.name) + 2 : -len(".csv")]
            for row, key in enumerate(_partition_keys(frame, schema)):
                if key != expected:
                    raise CodecError(
                        f"row belongs to partition {key!r} but is in {path.name}",
                        table=schema.name,
                        row=row,
                    )
        frames.append(frame)
    frame = frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
    values = _normalized(frame, schema)
    order = _order(values, schema, len(frame))
    result = frame.iloc[order].reset_index(drop=True)
    # concat can widen dtypes in edge cases (e.g. empty parts): pin them again.
    return result.astype(schema.pandas_dtypes())  # pyright: ignore[reportArgumentType]


# --------------------------------------------------------------------- scaling


def scale_column(series: pd.Series, factor: int, *, table: str, column: str) -> pd.Series:
    """Multiply decimal input by ``factor`` exactly and return an ``Int64`` series.

    Input may be strings, floats (taken by their shortest repr), ints or
    ``Decimal``. Raises ``CodecError`` if a scaled value is not an integer
    (``0.0005`` x 1000), does not fit in Int64, or the input is not a finite number.
    """
    if isinstance(factor, bool) or not isinstance(factor, int) or factor < 1:  # pyright: ignore[reportUnnecessaryIsInstance]
        raise CodecError(f"scale factor must be a positive integer, got {factor!r}", table=table,
                         column=column)  # fmt: skip
    out: list[int | None] = []
    context = decimal.Context(prec=400, traps=[decimal.Inexact, decimal.InvalidOperation])
    for row, value in enumerate(series.astype(object).tolist()):
        if _is_missing(value, nan_is_value=False):
            out.append(None)
            continue
        try:
            if isinstance(value, bool):
                raise TypeError("booleans cannot be scaled")
            if isinstance(value, decimal.Decimal):
                number = value
            elif isinstance(value, int | np.integer | float | np.floating | str):
                number = decimal.Decimal(
                    str(value).strip() if isinstance(value, str) else str(value)
                )
            else:
                raise TypeError(f"cannot scale a {type(value).__name__}")
            if not number.is_finite():
                raise ValueError(f"{value!r} is not finite")
            scaled = context.multiply(number, decimal.Decimal(factor))
        except (ValueError, TypeError, decimal.DecimalException) as exc:
            raise CodecError(f"cannot scale {value!r}: {exc}", table=table, row=row,
                             column=column) from exc  # fmt: skip
        if scaled != scaled.to_integral_value():
            raise CodecError(
                f"{value!r} x {factor} = {scaled} is not an integer",
                table=table, row=row, column=column,
            )  # fmt: skip
        integer = int(scaled)
        if not _INT64_MIN <= integer <= _INT64_MAX:
            raise CodecError(f"{value!r} x {factor} does not fit in Int64", table=table, row=row,
                             column=column)  # fmt: skip
        out.append(integer)
    mask = np.array([v is None for v in out], dtype=bool)
    data = np.array([0 if v is None else v for v in out], dtype=np.int64)
    return pd.Series(pd.arrays.IntegerArray(data, mask), index=series.index, name=series.name)


# ------------------------------------------------------------------ round trip


def check_roundtrip(path: Path, schema: TableSchema) -> None:
    """The three-way check of ADR 0004 for one committed file.

    Raises ``CodecError`` unless (1) ``encode(decode(bytes)) == bytes``, (2) values
    and dtypes survive ``encode`` then ``decode`` and (3) every decoded string is NFC.
    """
    path = Path(path)
    table = schema.name
    data = path.read_bytes()
    frame = decode(data, schema)
    again = encode(frame, schema)
    if again != data:
        old, new = data.split(b"\n"), again.split(b"\n")
        line = next(
            (i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new))
        )
        raise CodecError(
            f"{path}: bytes change after decode then encode (first difference on line "
            f"{line + 1}; the file is not in canonical form)",
            table=table,
        )
    back = decode(again, schema)
    if list(back.columns) != list(frame.columns) or any(
        back[c].dtype != frame[c].dtype for c in frame.columns
    ):
        raise CodecError(f"{path}: dtypes change after encode then decode", table=table)
    try:
        pd.testing.assert_frame_equal(back, frame, check_dtype=True, check_exact=True)
    except AssertionError as exc:
        raise CodecError(
            f"{path}: values change after encode then decode: {exc}", table=table
        ) from exc
    for spec in schema.columns:
        if spec.dtype in ("string", "category"):
            for row, value in enumerate(frame[spec.name].astype(object).tolist()):
                if isinstance(value, str) and unicodedata.normalize("NFC", value) != value:
                    raise CodecError(f"{path}: string is not NFC", table=table, row=row,
                                     column=spec.name)  # fmt: skip
