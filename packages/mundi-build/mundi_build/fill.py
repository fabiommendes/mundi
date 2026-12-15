"""Build-time fill policies: ``sum_children(<relation>)`` (ADR 0011, REQ-33, REQ-62).

``apply_fills`` runs between ``validate`` and ``writer.build``. The runtime never fills.
It adds rows to the data tables whose schema declares ``fill_policy =
"sum_children(<relation>)"`` and one provenance record per distinct ``(source_id, ref)``
with ``method = "derived:sum_children"``. The input is never mutated.

What a fill is
--------------
* The relation must be declared a ``partition`` in ``relation_kinds``; otherwise
  ``ValueError`` (an overlay would double count, REQ-33).
* A table is filled column by column over its non-key ``Int64`` and ``Float64`` columns
  (the same columns the ``additivity_overlap`` rule covers). A table needs an ``id``
  column; the remaining primary-key columns (``year`` of a historic table) split the rows
  into independent groups.
* Rows are grouped by the remaining key columns and by the ``(source_id, ref)`` of their
  provenance record. The method is not part of the group, so a filled row feeds the next
  level and fills chain bottom-up (municipalities, states, country, world) to a fixpoint.
* A parent ``P`` gets a value in column ``c`` for a group only when every child of ``P`` in
  the relation that is valid at ``R`` has a non-NA ``c`` in that group. ``R`` is the
  reference date of the group's ``ref`` (``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD``; a group
  whose ``ref`` is not a date is never filled). A child is valid at ``R`` when
  ``valid_from <= R < valid_to``, an NA bound being open (REQ-18). An NA child, or a child
  without a row in the group, blocks the fill.
* One row has one ``_prov``, so a parent that already has a row with any non-NA value
  column is left alone, including its NA cells. A parent whose row has only NA values is
  replaced by the filled row. Existing values are never overwritten.
* Over ``default``, children of type ``withdrawn_country`` are skipped unless the table
  declares ``territory_basis = "as_reported"`` (REQ-62, AT-42). With ``overlap_basis =
  "claimant"`` the ISO 3166-1 or user-assigned side of a ``territorial_overlap`` (the
  ``child`` of its rows: ``XK``, ``EH``, ``SJ``) is skipped too, because the claimant already
  includes it (REQ-54, AT-41); with ``listed`` nothing is skipped.
* ``Int64`` sums stay ``Int64``; ``Float64`` sums go through ``codec.to_float64``.

New provenance ids continue after the largest existing one. They are given in the order
of the first use by ``(table name, remaining key values, source_id, ref)``, so the result
does not depend on how many passes the fixpoint takes.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from mundi_build.codec import to_float64
from mundi_build.schema import PROV_COLUMN, TableSchema
from mundi_build.writer import LoadedTables, ProvRecord, TableInput

__all__ = ["METHOD", "apply_fills"]

METHOD = "derived:sum_children"
"""``_prov.method`` of every row the fill adds."""

_REF = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?\Z")
_WITHDRAWN = "withdrawn_country"
_OVERLAP = "territorial_overlap"
_DEFAULT = "default"
_SRC, _REFC, _NEW = "_src", "_ref", "_new"  # work columns; schema names never start with "_"
_PARENT, _CHILD = "_parent", "_child"


def apply_fills(
    loaded: LoadedTables,
    *,
    region: pd.DataFrame,
    relation: pd.DataFrame,
    relation_kinds: Mapping[str, str],
) -> LoadedTables:
    """Return ``loaded`` with the ``sum_children`` rows and provenance records added.

    ``region`` (``id``, ``type``, ``valid_from``, ``valid_to``) and ``relation``
    (``child``, ``parent``, ``relation``) are the hierarchy to sum over: the spine frames
    plus the package's own rows. ``relation_kinds`` maps a relation to ``partition`` or
    ``overlay``. Raises ``ValueError`` when a table fills over a relation that is not a
    declared partition. ``loaded`` is returned as is when nothing is filled.
    """
    filled = [
        t
        for t in sorted(loaded.tables, key=lambda t: t.schema.name)
        if t.schema.fill_relation is not None
    ]
    for table in filled:
        name = table.schema.fill_relation
        kind = relation_kinds.get(str(name))
        if kind != "partition":
            state = kind if kind is not None else "undeclared"
            raise ValueError(
                f"{table.schema.name}: sum_children({name}) needs a declared partition, "
                f"found {state}"
            )
    lookup = {r.prov: (r.source_id, r.ref) for r in loaded.prov}
    hierarchy = _Hierarchy(region, relation)
    next_id = max(lookup, default=0) + 1
    new_ids: dict[tuple[str, str], int] = {}
    replaced: dict[str, TableInput] = {}
    for table in filled:
        result = _fill_table(table, hierarchy, lookup)
        if result is None:
            continue
        frame, groups = result
        marks: list[tuple[str, str] | None] = frame.pop(_NEW).tolist()
        for pair in groups:
            if pair not in new_ids:
                new_ids[pair] = next_id + len(new_ids)
        frame[PROV_COLUMN] = [
            new_ids[pair] if pair is not None else prov
            for pair, prov in zip(marks, frame[PROV_COLUMN].tolist(), strict=True)
        ]
        replaced[table.schema.name] = TableInput(table.schema, frame.astype({PROV_COLUMN: "Int64"}))
    if not replaced:
        return loaded
    records = [ProvRecord(i, src, ref, METHOD) for (src, ref), i in new_ids.items()]
    return LoadedTables(
        [replaced.get(t.schema.name, t) for t in loaded.tables],
        [*loaded.prov, *records],
        loaded.namespaces,
        loaded.relations,
    )


class _Hierarchy:
    """The region facts and the edges the fill reads."""

    def __init__(self, region: pd.DataFrame, relation: pd.DataFrame) -> None:
        regions = region.drop_duplicates("id") if "id" in region.columns else region.iloc[:0]
        ids = regions["id"].astype(object) if "id" in regions.columns else pd.Series(dtype=object)
        index = pd.Index(ids.tolist(), dtype=object)

        def column(name: str) -> pd.Series:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
            if name not in regions.columns:
                return pd.Series([None] * len(index), index=index, dtype=object)
            return pd.Series(regions[name].astype(object).tolist(), index=index, dtype=object)

        self.type_of = column("type")
        self.valid_from = column("valid_from")
        self.valid_to = column("valid_to")
        edges = relation if {"child", "parent", "relation"} <= set(relation.columns) else None
        self.edges: pd.DataFrame = (
            pd.DataFrame(
                {
                    _CHILD: edges["child"].astype(object).tolist(),
                    _PARENT: edges["parent"].astype(object).tolist(),
                    "relation": edges["relation"].astype(object).tolist(),
                }
            )
            if edges is not None
            else pd.DataFrame({_CHILD: [], _PARENT: [], "relation": []}, dtype=object)
        )

    def children(self, relation: str, schema: TableSchema) -> Any:
        """Edges ``(_child, _parent)`` of ``relation`` after the territory and overlap rules."""
        rows: Any = self.edges[self.edges["relation"] == relation][[_CHILD, _PARENT]]
        rows = rows.dropna().drop_duplicates().reset_index(drop=True)
        if relation == _DEFAULT:
            skipped: set[Any] = set()
            if schema.territory_basis != "as_reported":
                types = self.type_of.reindex(rows[_CHILD]).to_numpy()
                skipped.update(rows[_CHILD][types == _WITHDRAWN].tolist())
            if schema.overlap_basis == "claimant":
                skipped.update(self.edges[self.edges["relation"] == _OVERLAP][_CHILD].tolist())
            rows = rows[~rows[_CHILD].isin(list(skipped))].reset_index(drop=True)
        return rows

    def valid_at(self, rows: Any, moment: np.datetime64) -> Any:
        """The edges whose child is valid at ``moment`` (``valid_from <= R < valid_to``)."""
        start = self.valid_from.reindex(rows[_CHILD]).to_numpy()
        end = self.valid_to.reindex(rows[_CHILD]).to_numpy()
        started = np.array(
            [v is None or pd.isna(v) or _day(v) <= moment for v in start], dtype=bool
        )
        open_end = np.array([v is None or pd.isna(v) or moment < _day(v) for v in end], dtype=bool)
        return rows[started & open_end].reset_index(drop=True)


def _day(value: Any) -> np.datetime64:
    return np.datetime64(pd.Timestamp(value).date().isoformat(), "D")


def reference_date(ref: str) -> np.datetime64 | None:
    """The day a provenance ``ref`` (``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD``) stands for, else ``None``."""
    found = _REF.match(ref)
    if found is None:
        return None
    year, month, day = found.groups()
    try:
        return np.datetime64(date(int(year), int(month or 1), int(day or 1)).isoformat(), "D")
    except ValueError:
        return None


def _fill_table(
    table: TableInput,
    hierarchy: _Hierarchy,
    lookup: dict[int, tuple[str, str]],
) -> tuple[Any, list[tuple[str, str]]] | None:
    """The filled frame (with a ``_new`` column holding the group of each new row) or ``None``.

    The second item lists, for the new rows only, their ``(source_id, ref)`` in the
    deterministic order that numbers the provenance records.
    """
    schema, frame = table.schema, table.frame
    relation = schema.fill_relation
    values = [
        c.name
        for c in schema.columns
        if c.dtype in ("Int64", "Float64") and c.name not in schema.primary_key
    ]
    if relation is None or "id" not in schema.primary_key or not values:
        return None
    rest = [c for c in schema.primary_key if c != "id"]
    keys = ["id", *rest]
    edges: Any = hierarchy.children(relation, schema)
    if edges.empty:
        return None

    pairs = [lookup.get(p) for p in frame[PROV_COLUMN].astype(object).tolist()]
    work: Any = frame.copy()
    work["id"] = work["id"].astype(object)
    work[_SRC] = pd.Series([p[0] if p else None for p in pairs], index=work.index, dtype=object)
    work[_REFC] = pd.Series([p[1] if p else None for p in pairs], index=work.index, dtype=object)
    work[_NEW] = pd.Series([False] * len(work), index=work.index, dtype=bool)
    by_moment: dict[str, tuple[Any, Any]] = {}  # pyright: ignore[reportMissingTypeArgument, reportUnknownVariableType]

    while True:
        additions: list[Any] = []
        for ref in sorted({r for r in work[_REFC].tolist() if isinstance(r, str)}):
            moment = reference_date(ref)
            if moment is None:
                continue
            if ref not in by_moment:
                valid = hierarchy.valid_at(edges, moment)
                by_moment[ref] = (valid, valid.groupby(_PARENT).size())
            valid, expected = by_moment[ref]
            found = _sums(work[work[_REFC] == ref], valid, expected, schema, rest, values)
            if found is not None:
                found[_REFC] = ref
                additions.append(found)
        if not additions:
            break
        added: Any = pd.concat(additions, ignore_index=True)
        present = work[keys].assign(_any=work[values].notna().any(axis=1).to_numpy())
        added = added.merge(present, how="left", on=keys)
        added = added[added["_any"].isna() | (added["_any"] == False)]
        if added.empty:
            break
        added = added.drop(columns="_any")
        replace = work[keys].merge(added[keys].assign(_hit=True), how="left", on=keys)["_hit"]
        work = work[replace.isna().to_numpy()]
        added[_NEW] = True
        for spec in schema.storage_columns():
            if spec.name not in added.columns:
                added[spec.name] = pd.Series(
                    [pd.NA] * len(added),
                    index=added.index,
                    dtype=spec.pandas_dtype(),  # pyright: ignore[reportArgumentType]
                )
        work = pd.concat([work, added[list(work.columns)]], ignore_index=True)

    if not work[_NEW].any():
        return None
    old, new = work[~work[_NEW]], work[work[_NEW]]
    new = new.sort_values([*rest, "id"], kind="stable")
    groups = new[[*rest, _SRC, _REFC]].drop_duplicates().sort_values([*rest, _SRC, _REFC])
    order = list(zip(groups[_SRC].tolist(), groups[_REFC].tolist(), strict=True))
    out = pd.concat([old, new], ignore_index=True)
    marks = [
        None if not flag else (src, ref)
        for flag, src, ref in zip(
            out[_NEW].tolist(), out[_SRC].tolist(), out[_REFC].tolist(), strict=True
        )
    ]
    out = out[[c.name for c in schema.storage_columns()]].astype(
        {name: schema.column(name).pandas_dtype() for name in (*keys, *values)}  # pyright: ignore[reportArgumentType]
    )
    out[_NEW] = pd.Series(marks, index=out.index, dtype=object)
    return out, list(dict.fromkeys(order))


def _sums(
    rows: Any,
    edges: Any,
    expected: Any,  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
    schema: TableSchema,
    rest: list[str],
    values: list[str],
) -> Any:
    """One pass: the complete parents of the group rows ``rows``, or ``None``."""
    merged = rows.merge(edges, how="inner", left_on="id", right_on=_CHILD)
    if merged.empty:
        return None
    group = [_PARENT, *rest, _SRC]
    counts = merged.groupby(group, sort=True, dropna=True, observed=True)[values].count()
    if counts.empty:
        return None
    numeric = merged[[*group, *values]].copy()
    for name in values:
        if schema.column(name).dtype == "Float64":
            numeric[name] = merged[name].to_numpy(dtype="float64", na_value=0.0)
    with np.errstate(invalid="ignore"):  # inf - inf: to_float64 reports it below
        sums = numeric.groupby(group, sort=True, dropna=True, observed=True)[values].sum()
    needed = expected.reindex(counts.index.get_level_values(_PARENT)).to_numpy()
    complete = counts.to_numpy() == needed[:, None]
    keep = complete.any(axis=1)
    if not keep.any():
        return None
    out = sums[keep].reset_index().rename(columns={_PARENT: "id"})
    mask = complete[keep]
    for position, name in enumerate(values):
        spec = schema.column(name)
        if spec.dtype == "Float64":
            out[name] = to_float64(out[name].to_numpy(dtype="float64"), ~mask[:, position])
        else:
            out[name] = out[name].astype("Int64").where(mask[:, position])
    for name in rest:
        out[name] = out[name].astype(schema.column(name).pandas_dtype())  # pyright: ignore[reportArgumentType]
    return out
