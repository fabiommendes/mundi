"""Fixture providers for the read tests: a spine with a full ``region`` table and data providers.

``build_world`` writes a spine (``mundi``) with identity columns, validity dates and the
``default``, ``continent`` relations, plus a data provider ``popx`` with one column of
every schema dtype. Tests only: the core never imports ``mundi_build``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
from mundi_build.schema import ColumnSpec, TableSchema, string_dtype
from mundi_build.writer import RelationSpec, TableInput

from tests.fixtures.providers import make_provider

SPINE_VERSION = "2026.11.0"
TYPE_LEVELS = ("world", "continent", "country", "withdrawn_country", "subdivision")
SUBTYPE_LEVELS = ("state", "region")

# id, name, type, parent, country, admin_level, short, long, numeric, valid_from, valid_to
REGIONS: Sequence[tuple[Any, ...]] = (
    ("XX", "World", "world", None, None, None, None, None, "001", None, None),
    ("XSA", "South America", "continent", "XX", None, None, None, None, None, None, None),
    ("BR", "Brazil", "country", "XX", "BR", 0, "BR", "BRA", "076", None, None),
    ("AR", "Argentina", "country", "XX", "AR", 0, "AR", "ARG", "032", None, None),
    ("CSHH", "Czechoslovakia", "withdrawn_country", "XX", None, None, "CSHH", None, None, None, date(1993, 1, 1)),
    ("BR-SP", "Sao Paulo", "subdivision", "BR", "BR", 1, "SP", None, None, None, None),
    ("BR-RJ", "Rio de Janeiro", "subdivision", "BR", "BR", 1, "RJ", None, None, None, None),
    ("BR-OLD", "Old BR", "subdivision", "BR", "BR", 1, "OLD", None, None, None, date(2023, 1, 1)),
    ("BR-NEW", "New BR", "subdivision", "BR", "BR", 1, "NEW", None, None, date(2023, 1, 1), None),
)  # fmt: skip

EDGES: Sequence[tuple[str, str, str]] = (
    ("BR", "XX", "default"),
    ("AR", "XX", "default"),
    ("CSHH", "XX", "default"),
    ("XSA", "XX", "default"),
    ("BR-SP", "BR", "default"),
    ("BR-RJ", "BR", "default"),
    ("BR-OLD", "BR", "default"),
    ("BR-NEW", "BR", "default"),
    ("BR", "XSA", "continent"),
    ("AR", "XSA", "continent"),
)

RELATIONS = (
    RelationSpec("default", "partition", "mundi", "The administrative partition."),
    RelationSpec("continent", "overlay", "mundi", "Continent membership."),
)


def _strings(values: Sequence[str | None]) -> pd.Series:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
    return pd.Series(list(values), dtype=string_dtype())


def _dates(values: Sequence[date | None]) -> pd.Series:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
    return pd.to_datetime(pd.Series(list(values), dtype=object)).astype("datetime64[s]")


def full_region_table(rows: Sequence[tuple[Any, ...]] = REGIONS) -> TableInput:
    """A ``region`` table with every identity column (spine layout)."""
    columns = (
        ColumnSpec("id", "string", nullable=False),
        ColumnSpec("name", "string", nullable=False),
        ColumnSpec("type", "category", nullable=False, levels=TYPE_LEVELS),
        ColumnSpec("subtype", "category", levels=SUBTYPE_LEVELS),
        ColumnSpec("parent_id", "string"),
        ColumnSpec("country_id", "string"),
        ColumnSpec("admin_level", "Int64"),
        ColumnSpec("short_code", "string"),
        ColumnSpec("long_code", "string"),
        ColumnSpec("numeric_code", "string"),
        ColumnSpec("valid_from", "date"),
        ColumnSpec("valid_to", "date"),
    )
    cols = list(zip(*rows, strict=True))
    frame = pd.DataFrame(
        {
            "id": _strings(cols[0]),
            "name": _strings(cols[1]),
            "type": pd.Categorical(cols[2], categories=TYPE_LEVELS),
            "subtype": pd.Categorical(
                [
                    "state" if t == "subdivision" and p == "BR" else None
                    for t, p in zip(cols[2], cols[3], strict=True)
                ],
                categories=SUBTYPE_LEVELS,
            ),
            "parent_id": _strings(cols[3]),
            "country_id": _strings(cols[4]),
            "admin_level": pd.Series(list(cols[5]), dtype="Int64"),
            "short_code": _strings(cols[6]),
            "long_code": _strings(cols[7]),
            "numeric_code": _strings(cols[8]),
            "valid_from": _dates(cols[9]),
            "valid_to": _dates(cols[10]),
            "_prov": pd.Series([1] * len(rows), dtype="Int64"),
        }
    )
    return TableInput(TableSchema("region", ("id",), columns), frame)


def relation_table(edges: Sequence[tuple[str, str, str]] = EDGES) -> TableInput:
    """A ``relation`` table (stored as ``region_m2m``) from ``(child, parent, relation)``."""
    columns = (
        ColumnSpec("child", "string", nullable=False),
        ColumnSpec("parent", "string", nullable=False),
        ColumnSpec("relation", "string", nullable=False),
    )
    frame = pd.DataFrame(
        {
            "child": _strings([e[0] for e in edges]),
            "parent": _strings([e[1] for e in edges]),
            "relation": _strings([e[2] for e in edges]),
            "_prov": pd.Series([1] * len(edges), dtype="Int64"),
        }
    )
    return TableInput(TableSchema("relation", ("child", "parent", "relation"), columns), frame)


def make_world_spine(
    tmp_path: Path,
    rows: Sequence[tuple[Any, ...]] = REGIONS,
    edges: Sequence[tuple[str, str, str]] = EDGES,
) -> Path:
    """The spine with a full ``region`` table, ``region_m2m`` and two declared relations."""
    return make_provider(
        tmp_path,
        "mundi",
        data_version=SPINE_VERSION,
        namespaces=("XX-M49",),
        tables=[full_region_table(rows), relation_table(edges)],
        relations=RELATIONS,
    )


def typed_table(
    name: str,
    columns: Sequence[ColumnSpec],
    data: Mapping[str, Sequence[Any]],
    *,
    universe: str = "region",
    primary_key: Sequence[str] = ("id",),
    prov: Sequence[int] | None = None,
) -> TableInput:
    """A data table. ``data`` maps column name to values; ``id`` must be among the columns.

    ``prov`` gives the ``_prov`` of each row (all 1 by default).
    """
    n = len(data["id"])
    frame = pd.DataFrame(
        {c.name: _column(c, data[c.name]) for c in columns}
        | {"_prov": pd.Series([1] * n if prov is None else list(prov), dtype="Int64")}
    )
    schema = TableSchema(name, tuple(primary_key), tuple(columns), universe=universe)
    return TableInput(schema, frame)


def _column(spec: ColumnSpec, values: Sequence[Any]) -> Any:
    match spec.dtype:
        case "string":
            return _strings(values)
        case "category":
            return pd.Categorical(values, categories=spec.levels)
        case "date":
            return _dates(values)
        case "wkb":
            return pd.Series(list(values), dtype=object)
        case _:
            return pd.Series(list(values), dtype=spec.dtype)


POPX_COLUMNS = (
    ColumnSpec("id", "string", nullable=False),
    ColumnSpec("population", "Int64"),
    ColumnSpec("density", "Float64"),
    ColumnSpec("label", "string"),
    ColumnSpec("flag", "boolean"),
    ColumnSpec("kind", "category", levels=("urban", "rural")),
    ColumnSpec("since", "date"),
)


def popx_table(ids: Sequence[str], populations: Sequence[int | None] | None = None) -> TableInput:
    """Table ``pop`` of provider ``popx``: one column of every readable dtype.

    Row ``i`` has ``population = i`` (or ``populations[i]``), ``density = i / 2``,
    ``label = f"n{i}"``, ``flag = i % 2 == 0``, ``kind`` alternating and ``since`` in 2000.
    Every column is NA on the last row.
    """
    n = len(ids)
    pops = list(range(n)) if populations is None else list(populations)
    last = n - 1

    def na_last(values: list[Any]) -> list[Any]:
        return [None if i == last else v for i, v in enumerate(values)]

    return typed_table(
        "pop",
        POPX_COLUMNS,
        {
            "id": list(ids),
            "population": na_last(pops),
            "density": na_last([i / 2 for i in range(n)]),
            "label": na_last([f"n{i}" for i in range(n)]),
            "flag": na_last([i % 2 == 0 for i in range(n)]),
            "kind": na_last(["urban" if i % 2 else "rural" for i in range(n)]),
            "since": na_last([date(2000, 1, 1 + i % 28) for i in range(n)]),
        },
    )


def make_popx(
    tmp_path: Path,
    ids: Sequence[str],
    *,
    provider: str = "popx",
    populations: Sequence[int | None] | None = None,
    extra: Sequence[TableInput] = (),
) -> Path:
    """Provider ``popx`` with the ``pop`` table over ``ids`` and any ``extra`` tables."""
    return make_provider(
        tmp_path,
        provider,
        data_version=SPINE_VERSION,
        tables=[popx_table(ids, populations), *extra],
    )
