"""Builders for tiny provider files (``data.sqlite``) made with ``mundi_build.writer``.

Tests only: the core runtime never imports ``mundi_build``. Every builder writes
``<tmp_path>/<provider>/data.sqlite`` and publishes it with ``os.replace``, so calling a
builder again for the same provider replaces the file with a new inode, the way an
upgrade does.

The tables are minimal stand-ins, not the real spine schemas: ``region(id, name)``,
``aliases(alias, kind, id)``, ``reserved_tags(tag, reason)`` and ``value_table`` data
tables.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from mundi_build.schema import ColumnSpec, TableSchema, string_dtype
from mundi_build.writer import (
    NamespaceSpec,
    PackageMeta,
    ProvRecord,
    RelationSpec,
    TableInput,
    build,
)

EPOCH = 1_700_000_000
SPINE_PROVIDER = "mundi"
SPINE_PACKAGE = "mundi-spine"


def default_source(provider: str) -> dict[str, Any]:
    """A ``_mundi_sources`` row for ``provider`` with a licence and an attribution."""
    return {
        "source_id": f"{provider}-src",
        "publisher": "Test publisher",
        "dataset": f"{provider} dataset",
        "revision": "r1",
        "url": f"https://example.org/{provider}.csv",
        "license": "CC BY 4.0",
        "attribution": f"Test publisher, {provider} dataset",
        "license_status": "attribution-required",
        "retrieved": "2026-01-02",
        "sha256": "ab" * 32,
        "encoding": "utf-8",
        "separator": ",",
        "quoting": "quoted",
    }


def namespace(spec: str | NamespaceSpec, owner: str) -> NamespaceSpec:
    """A ``NamespaceSpec`` from ``"SCOPE-SYSTEM"`` (digits, 1 to 9 long), or as given.

    ``"SCOPE-SYSTEM@N"`` also sets ``admin_level`` to ``N``.
    """
    if isinstance(spec, NamespaceSpec):
        return spec
    spec, _, level = spec.partition("@")
    scope, _, system = spec.partition("-")
    return NamespaceSpec(
        scope=scope,
        system=system,
        shape_class="digits",
        min_len=1,
        max_len=9,
        region_type="municipality",
        admin_level=int(level) if level else None,
        authority="Test authority",
        owner=owner,
        doc="Fixture namespace.",
    )


def _prov_frame(n: int) -> Any:
    return pd.Series([1] * n, dtype="Int64")


def _strings(values: Sequence[str]) -> Any:
    return pd.Series(list(values), dtype=string_dtype())


def region_table(ids: Sequence[str]) -> TableInput:
    """A ``region(id, name)`` table (the ids ``_mundi_refs`` of other providers resolve to)."""
    schema = TableSchema(
        "region",
        ("id",),
        (ColumnSpec("id", "string", nullable=False), ColumnSpec("name", "string")),
    )
    frame = pd.DataFrame(
        {"id": _strings(ids), "name": _strings(ids), "_prov": _prov_frame(len(ids))}
    )
    return TableInput(schema, frame)


def alias_table(aliases: Sequence[tuple[str, str, str]]) -> TableInput:
    """An ``aliases(alias, kind, id)`` table from ``(alias, kind, id)`` triples."""
    schema = TableSchema(
        "aliases",
        ("alias", "kind", "id"),
        (
            ColumnSpec("alias", "string", nullable=False),
            ColumnSpec("kind", "string", nullable=False),
            ColumnSpec("id", "string", nullable=False),
        ),
    )
    frame = pd.DataFrame(
        {
            "alias": _strings([a[0] for a in aliases]),
            "kind": _strings([a[1] for a in aliases]),
            "id": _strings([a[2] for a in aliases]),
            "_prov": _prov_frame(len(aliases)),
        }
    )
    return TableInput(schema, frame)


def reserved_tags_table(tags: Sequence[str]) -> TableInput:
    """A ``reserved_tags(tag, reason)`` table (stored as ``_mundi_reserved_tags``)."""
    schema = TableSchema(
        "reserved_tags",
        ("tag",),
        (
            ColumnSpec("tag", "string", nullable=False),
            ColumnSpec("reason", "string", nullable=False),
        ),
    )
    frame = pd.DataFrame(
        {
            "tag": _strings(tags),
            "reason": _strings([f"{t} is reserved" for t in tags]),
            "_prov": _prov_frame(len(tags)),
        }
    )
    return TableInput(schema, frame)


def value_table(
    name: str = "t", values: Mapping[str, int] | None = None, column: str = "value"
) -> TableInput:
    """A data table ``name(id, <column>)``; ``values`` maps id to an integer."""
    values = {"A": 1, "B": 2} if values is None else values
    schema = TableSchema(
        name,
        ("id",),
        (
            ColumnSpec("id", "string", nullable=False),
            ColumnSpec(column, "Int64", nullable=False),
        ),
    )
    frame = pd.DataFrame(
        {
            "id": _strings(list(values)),
            column: pd.Series(list(values.values()), dtype="Int64"),
            "_prov": _prov_frame(len(values)),
        }
    )
    return TableInput(schema, frame)


def make_provider(
    tmp_path: Path,
    provider: str,
    *,
    data_version: str,
    namespaces: Sequence[str | NamespaceSpec] = (),
    aliases: Sequence[tuple[str, str, str]] = (),
    refs: Sequence[str] = (),
    built_against_spine: str | None = None,
    built_against: Mapping[str, str] | None = None,
    tables: Sequence[TableInput] = (),
    region_ids: Sequence[str] = (),
    reserved_tags: Sequence[str] = (),
    sources: Sequence[dict[str, Any]] | None = None,
    package: str | None = None,
    inputs: Sequence[Path] = (),
    input_root: Path | None = None,
    relations: Sequence[RelationSpec] = (),
    prov: Sequence[ProvRecord] | None = None,
) -> Path:
    """Build ``<tmp_path>/<provider>/data.sqlite`` and return its path.

    ``aliases`` are ``(alias, kind, id)`` triples; ``region_ids`` fill a ``region`` table;
    ``reserved_tags`` a ``reserved_tags`` table; ``tables`` are extra data tables (their
    ``_prov`` column must be 1, the only provenance record). ``built_against`` is merged
    over ``{"mundi-spine": built_against_spine}``. ``package`` defaults to
    ``mundi-data-<provider>`` (``mundi-spine`` for the spine). ``relations`` fill
    ``_mundi_relations``. ``prov`` replaces the single default provenance record (id 1,
    first source, ``observed``); the ``_prov`` column of ``tables`` points into it.
    """
    deps: dict[str, str] = {}
    if built_against_spine is not None:
        deps[SPINE_PACKAGE] = built_against_spine
    deps.update(built_against or {})
    if package is None:
        package = SPINE_PACKAGE if provider == SPINE_PROVIDER else f"mundi-data-{provider}"
    all_tables = list(tables)
    if region_ids:
        all_tables.append(region_table(region_ids))
    if aliases:
        all_tables.append(alias_table(aliases))
    if reserved_tags:
        all_tables.append(reserved_tags_table(reserved_tags))
    source_rows = list(sources) if sources is not None else [default_source(provider)]
    records = (
        list(prov)
        if prov is not None
        else [ProvRecord(1, source_rows[0]["source_id"], "2020-01-01", "observed")]
    )
    meta = PackageMeta(
        package=package,
        provider=provider,
        data_version=data_version,
        built_against=deps,
        built_against_spine=built_against_spine,
        edge_hash=None,
    )
    return build(
        tmp_path / provider / "data.sqlite",
        meta=meta,
        tables=all_tables,
        sources=source_rows,
        prov=records,
        namespaces=[namespace(n, provider) for n in namespaces],
        relations=relations,
        refs=refs,
        inputs=inputs,
        input_root=input_root,
        source_date_epoch=EPOCH,
    )


def make_spine(
    tmp_path: Path,
    *,
    version: str,
    region_ids: Sequence[str],
    reserved_tags: Sequence[str] = (),
    namespaces: Sequence[str | NamespaceSpec] = ("XX-M49",),
    aliases: Sequence[tuple[str, str, str]] = (),
) -> Path:
    """Build the spine (provider ``mundi``, package ``mundi-spine``) with its ``region`` ids."""
    return make_provider(
        tmp_path,
        SPINE_PROVIDER,
        data_version=version,
        region_ids=region_ids,
        reserved_tags=reserved_tags,
        namespaces=namespaces,
        aliases=aliases,
    )


def patch_meta(path: Path, **values: str) -> None:
    """Overwrite ``_mundi_meta`` keys of a built file in place (before any reader opens it)."""
    con = sqlite3.connect(path)
    try:
        for key, value in values.items():
            con.execute("UPDATE _mundi_meta SET value = ? WHERE key = ?", (value, key))
        con.commit()
    finally:
        con.close()
