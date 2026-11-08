"""The real spine and a tiny ``dtb`` provider for the ``code()`` and ``search()`` tests.

``build_spine`` builds ``packages/mundi-spine`` the way the hatch hook does. ``make_dtb`` builds a
provider ``dtb`` from ``dtb_subset.csv``, a subset of the IBGE localities API (Bom Jesus x5,
Paraná and Paranã, the district 220190305, the Campo Grande districts, the three Brasílias,
Porto Velho and the nine municipalities whose check digit fails). The raw IBGE dump never
enters git. Tests only: the core runtime never imports ``mundi_build``.
"""

from __future__ import annotations

import csv
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from mundi_build.hatch import build_package
from mundi_build.schema import ColumnSpec
from mundi_build.writer import RelationSpec

from tests.fixtures.providers import make_provider
from tests.fixtures.reads import SPINE_VERSION, relation_table, typed_table

ROOT = Path(__file__).resolve().parents[2]
SUBSET = Path(__file__).with_name("dtb_subset.csv")
SPINE_EPOCH = "1767225600"
DTB_TYPES = (
    "municipality",
    "district",
    "meso_region",
    "micro_region",
    "intermediate_region",
    "immediate_region",
)
DTB_NAMESPACES = (
    "BR-MESO",
    "BR-MICRO",
    "BR-RGINT",
    "BR-RGI",
    "BR-MUN@2",
    "BR-MUN6",
    "BR-DIST",
)
DTB_RELATIONS = (
    RelationSpec("ibge_legacy", "partition", "dtb", "MICRO under MESO under the state."),
    RelationSpec("ibge_immediate", "partition", "dtb", "RGI under RGINT under the state."),
)
# The DATASUS 6-digit code is the IBGE code without its check digit (spec Data facts); the nine
# municipalities whose check digit fails the mod-10 rule are among the rows.
MUN6_EXCEPTIONS = (
    "2201919",
    "2201988",
    "2202251",
    "2611533",
    "3117836",
    "3152131",
    "4305871",
    "5203939",
    "5203962",
)


@contextmanager
def _env(name: str, value: str) -> Iterator[None]:
    previous = os.environ.get(name)
    os.environ[name] = value
    try:
        yield
    finally:
        if previous is None:
            del os.environ[name]
        else:
            os.environ[name] = previous


def build_spine(directory: Path) -> Path:
    """``data.sqlite`` of the committed ``packages/mundi-spine`` tables, built in ``directory``."""
    with _env("SOURCE_DATE_EPOCH", SPINE_EPOCH):
        return build_package(ROOT / "packages" / "mundi-spine", output=directory / "data.sqlite")


def subset_rows() -> list[dict[str, str]]:
    """The rows of ``dtb_subset.csv``: ``id``, ``name``, ``type``, ``parent``, ``relation``, ``valid_to``."""
    with SUBSET.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def municipality_codes() -> list[str]:
    """The 7-digit IBGE codes of the municipalities of the subset, ascending."""
    return sorted(r["id"].partition(":")[2] for r in subset_rows() if r["type"] == "municipality")


def make_dtb(tmp_path: Path, *, extra_aliases: tuple[tuple[str, str, str], ...] = ()) -> Path:
    """Provider ``dtb`` with the subset, ``BR-MUN6`` alternate codes and ``extra_aliases``."""
    rows = subset_rows()
    columns = (
        ColumnSpec("id", "string", nullable=False),
        ColumnSpec("name", "string", nullable=False),
        ColumnSpec("type", "category", nullable=False, levels=DTB_TYPES),
        ColumnSpec("admin_level", "Int64"),
        ColumnSpec("country_id", "string"),
        ColumnSpec("valid_to", "date"),
    )
    region = typed_table(
        "region",
        columns,
        {
            "id": [r["id"] for r in rows],
            "name": [r["name"] for r in rows],
            "type": [r["type"] for r in rows],
            "admin_level": [2 if r["type"] == "municipality" else None for r in rows],
            "country_id": ["BR"] * len(rows),
            "valid_to": [
                date.fromisoformat(r["valid_to"]) if r["valid_to"] else None for r in rows
            ],
        },
    )
    edges = [(r["id"], r["parent"], r["relation"]) for r in rows]
    refs = sorted(
        {r["parent"] for r in rows if not r["parent"].startswith("BR-") or ":" not in r["parent"]}
    )
    aliases = [
        (f"BR-MUN6:{code[:6]}", "alternate_code", f"BR-MUN:{code}") for code in municipality_codes()
    ]
    return make_provider(
        tmp_path,
        "dtb",
        data_version=SPINE_VERSION,
        namespaces=DTB_NAMESPACES,
        aliases=[*aliases, *extra_aliases],
        refs=refs,
        tables=[region, relation_table(edges)],
        relations=DTB_RELATIONS,
        package="mundi-data-ibge",
    )
