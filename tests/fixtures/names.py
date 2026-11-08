"""Fixture world for the column-name and filter tests.

A spine with Belgium (``BE-BRU`` is a level-1 leaf, so ``level_coverage`` lists it for
level 2), a ``continent`` overlay, an ``m49`` partition and the ``level_coverage`` table,
plus helpers for data providers that export chosen column names. Tests only.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from unittest import mock

import pandas as pd
from mundi_build.schema import ColumnSpec, TableSchema, string_dtype
from mundi_build.writer import RelationSpec, TableInput

from tests.fixtures import reads
from tests.fixtures.providers import make_provider, value_table
from tests.fixtures.reads import (
    EDGES,
    REGIONS,
    RELATIONS,
    SPINE_VERSION,
    full_region_table,
    relation_table,
)

AREA = "m49_area"
ROWS = (
    *REGIONS,
    ("XEU", "Europe", "continent", "XX", None, None, None, None, None, None, None),
    ("XX-M49:002", "Africa", AREA, None, None, None, None, None, None, None, None),
    ("XX-M49:018", "Southern Africa", AREA, None, None, None, None, None, None, None, None),
    ("ZA", "South Africa", "country", "XX", "ZA", 0, "ZA", "ZAF", "710", None, None),
    ("BE", "Belgium", "country", "XX", "BE", 0, "BE", "BEL", "056", None, None),
    ("BE-VLG", "Flanders", "subdivision", "BE", "BE", 1, "VLG", None, None, None, None),
    ("BE-WAL", "Wallonia", "subdivision", "BE", "BE", 1, "WAL", None, None, None, None),
    ("BE-BRU", "Brussels", "subdivision", "BE", "BE", 1, "BRU", None, None, None, None),
    ("BE-VAN", "Antwerp", "subdivision", "BE-VLG", "BE", 2, "VAN", None, None, None, None),
    ("BE-WBR", "Walloon Brabant", "subdivision", "BE-WAL", "BE", 2, "WBR", None, None, None, None),
)  # fmt: skip
ALL_EDGES = (
    *EDGES,
    ("XEU", "XX", "default"),
    ("ZA", "XX", "default"),
    ("BE", "XX", "default"),
    ("BE-VLG", "BE", "default"),
    ("BE-WAL", "BE", "default"),
    ("BE-BRU", "BE", "default"),
    ("BE-VAN", "BE-VLG", "default"),
    ("BE-WBR", "BE-WAL", "default"),
    ("BE", "XEU", "continent"),
    ("ZA", "XX-M49:018", "m49"),
    ("XX-M49:018", "XX-M49:002", "m49"),
    ("XX-M49:002", "XX", "m49"),
)
ALL_RELATIONS = (*RELATIONS, RelationSpec("m49", "partition", "mundi", "The M49 tree."))
COUNTRIES = {"AR", "BE", "BR", "ZA"}  # type country, valid today


def make_names_spine(tmp_path: Path) -> Path:
    """The spine of this module: ``ROWS``, ``ALL_EDGES`` and ``level_coverage``."""
    columns = (
        ColumnSpec("country", "string", nullable=False),
        ColumnSpec("admin_level", "Int64", nullable=False),
        ColumnSpec("leaf_id", "string", nullable=False),
    )
    frame = pd.DataFrame(
        {
            "country": pd.Series(["BE"], dtype=string_dtype()),
            "admin_level": pd.Series([2], dtype="Int64"),
            "leaf_id": pd.Series(["BE-BRU"], dtype=string_dtype()),
            "_prov": pd.Series([1], dtype="Int64"),
        }
    )
    coverage = TableInput(
        TableSchema("level_coverage", ("country", "admin_level", "leaf_id"), columns), frame
    )
    with mock.patch.object(reads, "TYPE_LEVELS", (*reads.TYPE_LEVELS, AREA)):
        region = full_region_table(ROWS)
    return make_provider(
        tmp_path,
        "mundi",
        data_version=SPINE_VERSION,
        namespaces=("XX-M49",),
        tables=[region, relation_table(ALL_EDGES), coverage],
        relations=ALL_RELATIONS,
    )


def make_column_provider(
    tmp_path: Path, provider: str, column: str, values: Mapping[str, int]
) -> Path:
    """Provider ``provider`` with one table ``t`` exporting ``column`` (Int64) for ``values``."""
    return make_provider(
        tmp_path,
        provider,
        data_version=SPINE_VERSION,
        tables=[value_table("t", values, column)],
    )
