"""Build-time validators: the fatal checks of ADR 0007 and the hierarchy checks of ADR 0011.

``validate`` runs on the ``LoadedTables`` of a package, before ``writer.build``. The
writer stays write-only: it checks what writing needs (``_prov`` values, frame dtypes,
primary keys, NaN). Rule checks live here. A package build is ``load_tables`` ->
``validate`` -> ``Report.raise_for_errors`` -> ``build``.

``PRAGMA foreign_key_check`` is *not* repeated here: the writer runs it on the file it
writes, and the check needs the SQLite file anyway. The ``foreign_key`` rule below is a
different check: ``region.country_id`` must point at a region.

Tables are found by their committed names: ``region``, ``relation``, ``aliases`` and,
for the spine, ``partial_levels``. A missing table skips its rules. Every other table is
a data table, keyed by its ``id`` column (a table without ``id`` skips the id rules).

What "known" means. ``known_ids``, ``known_namespaces`` and ``known_relations`` are the
spine's and the declared dependencies' own registries. ``known_tables`` carries their
committed ``region`` and ``relation`` frames, by committed name (concatenate the frames
of several dependencies). It adds its region ids to ``known_ids`` and feeds the rules
that need the foreign hierarchy: the partition check of a package against the spine's
levels (REQ-56) and the ``territorial_overlap`` pairs of the spine (REQ-54). Without it,
those rules see only the package's own tables.

A region is *current* when its ``valid_to`` is null (the validators know no reference
date).

Rule ids, stable and short; tests and callers match on them, never on the message:

``unique_key``, ``dtype``, ``id_grammar``, ``id_namespace``, ``orphan``,
``alias_owner``, ``foreign_key``, ``relation_declared``, ``default_cycle``,
``relation_cycle``, ``partition_single_parent``, ``reserved_name``,
``country_outside_spine``, ``namespace_reserved_tag``, ``namespace_overlap``,
``namespace_region_type``, ``namespace_region_mismatch``, ``dropped_threshold``,
``level_partition``, ``reachability``, ``group_member``, ``city_country``, ``continent_complete``,
``additivity_overlap``, ``fill_relation``, ``fill_ref_not_date``, ``retired_parent``,
``column_unique_per_universe``.

``reachability`` exempts regions of type ``country_group`` (REQ-55): a group is a set of
countries, not an area, so it has no partition parent. ``group_member`` is the rule that
replaces it for them: every group needs at least one member in an overlay relation that the
package itself owns, and every member must be a region the spine (or a dependency) holds,
current or retired.

``reachability`` also exempts regions of type ``city``: a city lies inside a country without
covering it with its siblings. ``city_country`` replaces it: every city has exactly one edge,
in an overlay that the package owns, to a current region of type ``country``.

Spine-only rules (``spine=True``): ``default_root`` (REQ-29), ``default_one_parent``
(REQ-30), ``m49_tree`` (REQ-61), ``composite_overlap`` (REQ-48), ``sovereignty_dual``
(REQ-32), ``alias_code`` (REQ-14) and the part of ``derived_consistent`` about the table
``level_coverage``, which equals the coverage the REQ-26 check derives. Each runs only when the
tables it reads are loaded. ``dual_identities``, a curated table the spine does not ship,
is read when a caller (``prepare``) passes it.

In every package, ``derived_consistent`` also checks that the generated committed column
``region.parent_id`` equals the ``default`` parent. A region table without the column is a
warning when one of its regions has a ``default`` parent: the core reads the column, so
``Region.parent`` and ``regions(parent_id=...)`` miss the region.

``column_unique_per_universe`` (ADR 0009, spec round 12 D8) mirrors the core's import
check: in one package a non-key column name (anything but ``id`` and ``year``) appears at
most once per universe across its data tables. Identity tables (``region``, ``relation``,
``aliases``) are not data tables for it, and the spine is exempt (the core never disables
it and nobody selects its tables by qualified name).

``additivity_overlap`` covers every non-key ``Int64``/``Float64`` column of every data
table keyed by ``id``, whatever its ``fill_policy`` (REQ-54: "in a column"): a complete
source with both ``XK`` and ``RS`` needs an ``overlap_basis`` as much as a filled one.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from mundi_build.fill import reference_date
from mundi_build.schema import _OPERATORS, PROV_COLUMN, string_dtype  # pyright: ignore[reportPrivateUsage]
from mundi_build.writer import (
    LoadedTables,
    NamespaceSpec,
    PackageMeta,
    RelationSpec,
    TableInput,
    sqlite_name,
)

__all__ = [
    "RESERVED_COLUMNS",
    "Finding",
    "Report",
    "ValidationError",
    "validate",
]

RESERVED_COLUMNS = frozenset(
    {
        "name",
        "name_key",
        "type",
        "subtype",
        "parent_id",
        "country_id",
        "admin_level",
        "short_code",
        "long_code",
        "numeric_code",
        "valid_from",
        "valid_to",
        "geometry",
    }
)
"""Identity column names no provider may export (ADR 0009), besides the DSL operators."""

_MAX_ROWS = 1000  # rows kept in one Finding
_MESSAGE_ROWS = 5  # rows shown per finding in ValidationError's message
_IDENTITY_TABLES = frozenset({"region", "relation", "aliases"})
_NOT_DATA_TABLES = _IDENTITY_TABLES | {"partial_levels"}

# G1 (spec, Grammar), as one regular expression.
_G1 = (
    r"(?:XX|[A-Z]{2}|[A-Z]{2}-[A-Z0-9]{1,3}|[A-Z]{4}|X[A-Z]{2}"
    r"|[A-Z]{2}-[A-Z][A-Z0-9]{1,7}:[A-Z0-9]+(?:~[0-9]{4})?)"
)
_DISAMBIG = r"~[0-9]{4}\Z"
_CLASSES = {"digits": "[0-9]", "upper": "[A-Z]", "upper_digits": "[A-Z0-9]"}
_ISO_LEVELS = (1, 2)
_ROOT = "XX"
_NO_DEFAULT_EDGE = frozenset({"continent", "m49_area"})
_CODE_ALIAS_KINDS = frozenset({"former_code", "iso3166_2_dual", "legacy_0x", "alternate_code"})
_KEY_COLUMNS = frozenset({"id", "year"})
_COUNTRY_GROUP = "country_group"
_CITY = "city"


@dataclass(frozen=True)
class Finding:
    """One failed (or warned) check.

    ``rows`` are the offending ids, or key tuples for composite keys, or row positions
    for nullability findings, or other short identifiers (relation names, columns,
    sources) as the rule documents. At most 1000 are kept; the message gives the total.
    """

    rule: str
    table: str
    rows: tuple[Any, ...]
    message: str


class ValidationError(ValueError):
    """The build must stop. ``errors`` carries every failed finding."""

    def __init__(self, errors: Sequence[Finding]) -> None:
        self.errors = list(errors)
        lines = [f"validation failed with {len(self.errors)} error(s)"]
        for finding in self.errors:
            shown = ", ".join(repr(r) for r in finding.rows[:_MESSAGE_ROWS])
            more = len(finding.rows) - _MESSAGE_ROWS
            tail = f", ... +{more} more" if more > 0 else ""
            lines.append(
                f"- [{finding.rule}] {finding.table}: {finding.message} (rows: {shown}{tail})"
            )
        super().__init__("\n".join(lines))


@dataclass(frozen=True, eq=False)
class Report:
    """The result of ``validate``.

    ``level_coverage`` is the derived table ``level_coverage(country, admin_level,
    leaf_id)`` of REQ-26: the leaves exempt from the partition check that a level needs
    to cover its country (``BE-BRU`` at ``(BE, 2)``).
    """

    errors: list[Finding]
    warnings: list[Finding]
    level_coverage: pd.DataFrame

    @property
    def ok(self) -> bool:
        """True when there are no errors."""
        return not self.errors

    def raise_for_errors(self) -> None:
        """Raise ``ValidationError`` if there is any error."""
        if self.errors:
            raise ValidationError(self.errors)


def validate(
    loaded: LoadedTables,
    *,
    meta: PackageMeta,
    known_ids: Collection[str] = (),
    known_namespaces: Sequence[NamespaceSpec] = (),
    known_relations: Sequence[RelationSpec] = (),
    reserved_tags: Collection[str] = (),
    dropped: pd.DataFrame | None = None,
    dropped_thresholds: Mapping[str, float] | None = None,
    spine: bool = False,
    known_tables: Mapping[str, pd.DataFrame] | None = None,
) -> Report:
    """Run every check and return the ``Report``; nothing is raised for a finding.

    ``spine=True`` validates the spine itself: ``type = country`` is allowed, ISO-form
    ids need no namespace, REQ-26 runs for levels 1 and 2 of every country and every
    current country must have a ``continent`` row. ``spine=False`` validates a package:
    ids must fall in its own namespaces or in ``known_ids``, no region has
    ``type = country``, REQ-26 runs for the levels its namespaces declare (REQ-56) and
    every region must be reachable from the spine through a partition (REQ-55), except the
    ``country_group`` regions, which need members instead (``group_member``), and the ``city``
    regions, which need one country instead (``city_country``).

    ``dropped`` is the ``_mundi_dropped`` frame (``source_id``, ``row``, ``reason``,
    ``raw``). ``dropped_thresholds`` gives, per ``source_id``, the largest fraction of
    its rows that may be dropped; a source without an entry tolerates none. Rows kept
    are counted over all tables through ``_prov``.

    ``known_tables`` is an addition to the planned signature; see the module docstring.
    """
    thresholds = dict(dropped_thresholds or {})
    for source, limit in thresholds.items():
        if not 0.0 <= limit <= 1.0:
            raise ValueError(f"dropped threshold of {source!r} must be in [0, 1], got {limit}")
    ctx = _Ctx(
        loaded,
        meta,
        set(known_ids),
        known_namespaces,
        known_relations,
        {t.upper() for t in reserved_tags},
        dict(known_tables or {}),
        spine,
    )
    ctx.run(dropped, thresholds)
    return Report(ctx.errors, ctx.warnings, ctx.coverage)


# --------------------------------------------------------------------------- helpers


def _obj(series: Any) -> np.ndarray[Any, Any]:
    """A column as an object array; NA stays ``pd.NA``."""
    return series.astype(object).to_numpy()


def _coll(values: Collection[Any]) -> Any:
    """A set as an ``isin`` argument: pandas takes any collection, its stubs say sequences."""
    return values


def _bools(values: Any) -> np.ndarray[Any, Any]:
    return np.asarray(values, dtype=bool)


def _levels(series: Any) -> np.ndarray[Any, Any]:
    """An integer-ish column as float64 with NaN for NA."""
    numeric: Any = pd.to_numeric(series, errors="coerce")
    return numeric.to_numpy(dtype="float64", na_value=np.nan)


def _empty_coverage() -> pd.DataFrame:
    return _coverage_frame([])


def _coverage_frame(rows: Iterable[tuple[str, int, str]]) -> pd.DataFrame:
    data = sorted(rows)
    return pd.DataFrame(
        {
            "country": pd.Series([r[0] for r in data], dtype=string_dtype()),
            "admin_level": pd.Series([r[1] for r in data], dtype="Int64"),
            "leaf_id": pd.Series([r[2] for r in data], dtype=string_dtype()),
        }
    )


def _empty_edges() -> pd.DataFrame:
    return pd.DataFrame({"child": np.array([], dtype=object), "parent": np.array([], dtype=object)})


def _peel(nodes: set[Any], forward: dict[Any, list[Any]], back: dict[Any, list[Any]]) -> set[Any]:
    """Remove, repeatedly, the nodes with no remaining predecessor (Kahn's algorithm)."""
    indegree = {n: sum(1 for m in back.get(n, ()) if m in nodes) for n in nodes}
    stack = [n for n, d in indegree.items() if d == 0]
    gone: set[Any] = set()
    while stack:
        node = stack.pop()
        gone.add(node)
        for nxt in forward.get(node, ()):
            if nxt in nodes and nxt not in gone:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    stack.append(nxt)
    return nodes - gone


def _cyclic_nodes(child: np.ndarray[Any, Any], parent: np.ndarray[Any, Any]) -> set[Any]:
    """Nodes on a cycle or on a path between cycles (self loops included).

    Iterative and linear: peel the nodes with no child, then those with no parent.
    """
    up: dict[Any, list[Any]] = {}
    down: dict[Any, list[Any]] = {}
    for c, p in zip(child.tolist(), parent.tolist(), strict=True):
        up.setdefault(c, []).append(p)
        down.setdefault(p, []).append(c)
    nodes = set(up) | set(down)
    nodes = _peel(nodes, up, down)
    return _peel(nodes, down, up)


# ----------------------------------------------------------------------------- context


class _Ctx:
    def __init__(
        self,
        loaded: LoadedTables,
        meta: PackageMeta,
        known_ids: set[str],
        known_namespaces: Sequence[NamespaceSpec],
        known_relations: Sequence[RelationSpec],
        reserved_tags: set[str],
        known_tables: dict[str, pd.DataFrame],
        spine: bool,
    ) -> None:
        self.loaded = loaded
        self.meta = meta
        self.known_namespaces = known_namespaces
        self.reserved_tags = reserved_tags
        self.known_tables = known_tables
        self.spine = spine
        self.errors: list[Finding] = []
        self.warnings: list[Finding] = []
        self.coverage = _empty_coverage()
        self.tables: dict[str, TableInput] = {t.schema.name: t for t in loaded.tables}
        self.broken: set[str] = set()
        self.kinds: dict[str, str] = {r.relation: r.kind for r in known_relations}
        self.kinds.update({r.relation: r.kind for r in loaded.relations})
        self.namespaces = loaded.namespaces
        self._edges: dict[str, pd.DataFrame] = {}

        self.own_ids: set[str] = set()
        region = self.table("region", ("id",))
        if region is not None:
            self.own_ids = set(region["id"].dropna().astype(object).tolist())
        foreign = known_tables.get("region")
        if foreign is not None and "id" in foreign.columns:
            known_ids = known_ids | set(foreign["id"].dropna().astype(object).tolist())
        self.known = known_ids
        self.all_ids = self.own_ids | self.known
        self._shapes = [
            (ns.prefix, f"{_CLASSES[ns.shape_class]}{{{ns.min_len},{ns.max_len}}}")
            for ns in self.namespaces
            if not ns.alias_only and not ns.head_only and ns.shape_class is not None
        ]

    # ---- access

    def fail(self, rule: str, table: str, rows: Iterable[Any], message: str) -> None:
        self._add(self.errors, rule, table, rows, message)

    def warn(self, rule: str, table: str, rows: Iterable[Any], message: str) -> None:
        self._add(self.warnings, rule, table, rows, message)

    @staticmethod
    def _add(target: list[Finding], rule: str, table: str, rows: Iterable[Any], msg: str) -> None:
        kept = list(rows)
        if len(kept) > _MAX_ROWS:
            msg = f"{msg} [{len(kept)} rows, first {_MAX_ROWS} kept]"
            kept = kept[:_MAX_ROWS]
        target.append(Finding(rule, table, tuple(kept), msg))

    def table(self, name: str, columns: Sequence[str] = ()) -> pd.DataFrame | None:
        """The frame of table ``name`` if it exists, is not broken and has ``columns``."""
        found = self.tables.get(name)
        if found is None or name in self.broken:
            return None
        if any(c not in found.frame.columns for c in columns):
            return None
        return found.frame

    def data_tables(self) -> list[TableInput]:
        return [t for t in self.loaded.tables if t.schema.name not in _NOT_DATA_TABLES]

    def edges(self, relation: str) -> pd.DataFrame:
        """Rows ``(child, parent)`` of ``relation``: the package's own plus the known ones."""
        if relation in self._edges:
            return self._edges[relation]
        parts: list[pd.DataFrame] = []
        for frame in (self.table("relation", ("child", "parent", "relation")),
                      self.known_tables.get("relation")):  # fmt: skip
            if frame is None or not {"child", "parent", "relation"} <= set(frame.columns):
                continue
            selected = frame[_bools(_obj(frame["relation"]) == relation)]
            parts.append(
                pd.DataFrame({"child": _obj(selected["child"]), "parent": _obj(selected["parent"])})
            )
        if parts:
            both = pd.concat(parts, ignore_index=True).dropna().drop_duplicates()
            edges = both.reset_index(drop=True)
        else:
            edges = _empty_edges()
        self._edges[relation] = edges
        return edges

    def region_view(self) -> pd.DataFrame | None:
        """Own plus known regions as ``id``, ``type``, ``country``, ``level``, ``current``."""
        parts: list[pd.DataFrame] = []
        for frame in (self.table("region", ("id",)), self.known_tables.get("region")):
            if frame is None or "id" not in frame.columns:
                continue
            size = len(frame)
            na = np.full(size, None, dtype=object)
            parts.append(
                pd.DataFrame(
                    {
                        "id": _obj(frame["id"]),
                        "type": _obj(frame["type"]) if "type" in frame.columns else na,
                        "country": _obj(frame["country_id"])
                        if "country_id" in frame.columns
                        else na,
                        "level": _levels(frame["admin_level"])
                        if "admin_level" in frame.columns
                        else np.full(size, np.nan),
                        "current": _bools(frame["valid_to"].isna())
                        if "valid_to" in frame.columns
                        else np.ones(size, dtype=bool),
                    }
                )
            )
        if not parts:
            return None
        view = pd.concat(parts, ignore_index=True).dropna(subset=["id"])
        view = view.drop_duplicates("id", keep="first").reset_index(drop=True)
        country = view["country"].where(view["country"].notna(), None)
        is_country = _bools(view["type"] == "country")
        view["country"] = np.where(is_country & country.isna().to_numpy(), view["id"], country)
        return view

    def in_namespaces(self, ids: pd.Series) -> np.ndarray[Any, Any]:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
        """Mask of the ids inside one of the package's own, non alias-only namespaces.

        In the spine, ids without ``:`` (world, ISO and continent forms) are its own.
        """
        ok = np.zeros(len(ids), dtype=bool)
        if self.spine:
            ok |= ~_bools(ids.str.contains(":", regex=False))
        for prefix, shape in self._shapes:
            starts = _bools(ids.str.startswith(prefix))
            if not starts.any():
                continue
            where = np.flatnonzero(starts)
            codes = ids.iloc[where].str.slice(len(prefix)).str.replace(_DISAMBIG, "", regex=True)
            ok[where[_bools(codes.str.fullmatch(shape))]] = True
        return ok

    # ---- driver

    def run(self, dropped: pd.DataFrame | None, thresholds: dict[str, float]) -> None:
        self.check_provider()
        for table in self.loaded.tables:
            self.check_frame(table)
        for table in self.loaded.tables:
            self.check_keys(table)
        self.check_ids()
        self.check_relations()
        self.check_namespaces()
        self.check_country_type()
        self.check_reserved_names()
        self.check_dropped(dropped, thresholds)
        self.coverage = self.check_levels()
        self.check_reachability()
        self.check_groups()
        self.check_cities()
        self.check_continents()
        self.check_fill_policies()
        self.check_retired_parents()
        self.check_parent_ids()
        self.check_column_uniqueness()
        if self.spine:
            self.check_default_tree()
            self.check_m49_tree()
            self.check_duals()
            self.check_alias_codes()
            self.check_derived()
        self.check_context()

    # ---- ADR 0009, provider id

    def check_provider(self) -> None:
        provider = self.meta.provider
        if "__" in provider or provider in _OPERATORS:
            self.fail(
                "reserved_name",
                "_mundi_meta",
                (provider,),
                "a provider id may not contain '__' or equal an operator name (ADR 0009)",
            )

    # ---- dtypes and nullability

    def check_frame(self, table: TableInput) -> None:
        name, schema, frame = table.schema.name, table.schema, table.frame
        if frame.columns.has_duplicates:
            dup = sorted({str(c) for c in frame.columns[frame.columns.duplicated()]})
            self.fail("dtype", name, dup, "duplicate columns")
            self.broken.add(name)
            return
        expected = {c.name: c for c in schema.storage_columns()}
        missing = [n for n in expected if n not in frame.columns]
        extra = [str(c) for c in frame.columns if c not in expected]
        if missing or extra:
            self.fail(
                "dtype",
                name,
                [*missing, *extra],
                f"columns do not match the schema: missing {missing}, unexpected {extra}",
            )
        for spec in expected.values():
            if spec.name not in frame.columns:
                continue
            series = frame[spec.name]
            if not bool(series.dtype == spec.pandas_dtype()):
                banned = (
                    "; unsigned and narrow integer types are banned (ADR 0007)"
                    if pd.api.types.is_integer_dtype(series.dtype)
                    and not isinstance(series.dtype, pd.Int64Dtype)
                    else ""
                )
                self.fail(
                    "dtype",
                    name,
                    (spec.name,),
                    f"column {spec.name!r} has dtype {series.dtype}, the schema says "
                    f"{spec.dtype}{banned}",
                )
                continue
            absent = _bools(series.isna())
            if absent.any() and not spec.nullable:
                self.fail(
                    "dtype",
                    name,
                    np.flatnonzero(absent).tolist(),
                    f"missing values in non-nullable column {spec.name!r} (row positions)",
                )
            if spec.dtype == "Float64":
                floats = series.to_numpy(dtype="float64", na_value=0.0)
                bad = np.flatnonzero(np.isnan(floats))
                if len(bad):
                    self.fail(
                        "dtype",
                        name,
                        bad.tolist(),
                        f"NaN in Float64 column {spec.name!r} (row positions)",
                    )

    # ---- unique keys

    def check_keys(self, table: TableInput) -> None:
        name, frame = table.schema.name, table.frame
        key = list(table.schema.primary_key)
        if name in self.broken or any(k not in frame.columns for k in key):
            return
        repeated = _bools(frame.duplicated(subset=key, keep=False))
        if not repeated.any():
            return
        found = frame.loc[repeated, key].drop_duplicates()
        rows = [r[0] if len(key) == 1 else r for r in found.itertuples(index=False, name=None)]
        self.fail("unique_key", name, rows, f"duplicate primary key {key}")

    # ---- ids: grammar, namespaces, orphans, aliases, country_id

    def check_ids(self) -> None:
        region = self.table("region", ("id",))
        if region is not None:
            self.id_rules("region", "id", region["id"], orphans=False)
            self.check_country_ids(region)
        relation = self.table("relation", ("child", "parent"))
        if relation is not None:
            for column in ("child", "parent"):
                self.id_rules("relation", column, relation[column])
        aliases = self.table("aliases", ("id",))
        if aliases is not None:
            self.id_rules("aliases", "id", aliases["id"], orphans=False)
            foreign = sorted(set(aliases["id"].dropna().astype(object)) - self.own_ids)
            if foreign:
                self.fail(
                    "alias_owner",
                    "aliases",
                    foreign,
                    "an alias belongs to the owner of its target id: targets must be own "
                    "region ids (REQ-46)",
                )
        for table in self.data_tables():
            if table.schema.name in self.broken or "id" not in table.frame.columns:
                continue
            self.id_rules(table.schema.name, "id", table.frame["id"])

    def id_rules(self, table: str, column: str, ids: Any, *, orphans: bool = True) -> None:
        unique = pd.Series(pd.unique(_obj(ids.dropna())), dtype=object)
        if unique.empty:
            return
        grammar = _bools(unique.str.fullmatch(_G1))
        if not grammar.all():
            self.fail(
                "id_grammar",
                table,
                sorted(unique[~grammar]),
                f"column {column!r}: ids do not match the region id grammar (G1)",
            )
        known = _bools(unique.isin(_coll(self.known)))
        outside = grammar & ~known & ~self.in_namespaces(unique)
        if outside.any():
            self.fail(
                "id_namespace",
                table,
                sorted(unique[outside]),
                f"column {column!r}: ids are outside the package's namespaces and not known",
            )
        if orphans:
            orphan = ~_bools(unique.isin(_coll(self.all_ids)))
            if orphan.any():
                self.fail(
                    "orphan",
                    table,
                    sorted(unique[orphan]),
                    f"column {column!r}: ids are not regions of the package or known",
                )

    def check_country_ids(self, region: pd.DataFrame) -> None:
        if "country_id" not in region.columns:
            return
        values = pd.Series(pd.unique(_obj(region["country_id"].dropna())), dtype=object)
        missing = ~_bools(values.isin(_coll(self.all_ids)))
        if missing.any():
            self.fail(
                "foreign_key",
                "region",
                sorted(values[missing]),
                "country_id is not a region id",
            )
        if "type" in region.columns:
            kinds = dict(zip(_obj(region["id"]), _obj(region["type"]), strict=True))
            wrong = sorted(
                v
                for v in values[~missing]
                if v in kinds and kinds[v] not in ("country", "withdrawn_country")
            )
            if wrong:
                self.fail(
                    "foreign_key",
                    "region",
                    wrong,
                    "country_id points at a region that is not a country",
                )

    # ---- relations: declared, cycles, single parent

    def check_relations(self) -> None:
        relation = self.table("relation", ("child", "parent", "relation"))
        if relation is not None:
            used = sorted(set(relation["relation"].dropna().astype(object)))
            undeclared = [r for r in used if r not in self.kinds]
            if undeclared:
                self.fail(
                    "relation_declared",
                    "relation",
                    undeclared,
                    "relations used but not declared as partition or overlay (REQ-28)",
                )
        names = set(self.kinds)
        if relation is not None:
            names |= set(relation["relation"].dropna().astype(object))
        for name in sorted(names):
            edges = self.edges(name)
            if edges.empty:
                continue
            cyclic = _cyclic_nodes(_obj(edges["child"]), _obj(edges["parent"]))
            if cyclic:
                rule = "default_cycle" if name == "default" else "relation_cycle"
                self.fail(
                    rule,
                    "relation",
                    sorted(cyclic),
                    f"relation {name!r} has a cycle (nodes on or between cycles)",
                )
            if self.kinds.get(name) == "partition":
                many = _bools(edges["child"].duplicated(keep=False))
                if many.any():
                    self.fail(
                        "partition_single_parent",
                        "relation",
                        sorted(set(edges["child"][many])),
                        f"in partition {name!r} a child has more than one parent",
                    )

    # ---- namespaces

    def check_namespaces(self) -> None:
        known_prefixes = {ns.prefix for ns in self.known_namespaces}
        region = self.tables.get("region")
        type_levels: tuple[str, ...] | None = None
        if region is not None:
            for spec in region.schema.columns:
                if spec.name == "type" and spec.dtype == "category":
                    type_levels = spec.levels
        for ns in self.namespaces:
            if ns.system.upper() in self.reserved_tags:
                self.fail(
                    "namespace_reserved_tag",
                    "code_systems",
                    (ns.prefix,),
                    f"system {ns.system!r} is a reserved tag and can never be registered (REQ-43)",
                )
            if ns.prefix in known_prefixes:
                self.fail(
                    "namespace_overlap",
                    "code_systems",
                    (ns.prefix,),
                    "the prefix is already registered by the spine or a dependency",
                )
            if ns.region_type == "country" and not self.spine:
                self.fail(
                    "country_outside_spine",
                    "code_systems",
                    (ns.prefix,),
                    "only the spine may declare region_type country",
                )
            elif (
                ns.region_type is not None
                and type_levels is not None
                and ns.region_type not in type_levels
            ):
                self.fail(
                    "namespace_region_type",
                    "code_systems",
                    (ns.prefix,),
                    f"region_type {ns.region_type!r} is not a level of region.type",
                )
        self.check_namespace_regions()

    def check_namespace_regions(self) -> None:
        """Regions of a system carry its ``region_type`` and ``admin_level`` (REQ-56)."""
        region = self.table("region", ("id",))
        if region is None:
            return
        ids = pd.Series(_obj(region["id"]), dtype=object)
        types = _obj(region["type"]) if "type" in region.columns else None
        levels = _levels(region["admin_level"]) if "admin_level" in region.columns else None
        for ns in self.namespaces:
            if ns.alias_only:
                continue
            mine = _bools(ids.str.startswith(ns.prefix).fillna(False))
            wrong = np.zeros(len(ids), dtype=bool)
            if types is not None and ns.region_type is not None:
                wrong |= mine & _bools(types != ns.region_type)
            if levels is not None and ns.admin_level is not None:
                wrong |= mine & ~(levels == ns.admin_level)
            if wrong.any():
                self.fail(
                    "namespace_region_mismatch",
                    "region",
                    sorted(ids[wrong]),
                    f"regions of {ns.prefix} must have type {ns.region_type!r} and "
                    f"admin_level {ns.admin_level}",
                )

    # ---- type = country, reserved names

    def check_country_type(self) -> None:
        region = self.table("region", ("id", "type"))
        if region is None or self.spine:
            return
        countries = _bools(_obj(region["type"]) == "country")
        if countries.any():
            self.fail(
                "country_outside_spine",
                "region",
                sorted(_obj(region["id"])[countries]),
                "type = country is reserved to the spine (ISO 3166-1 and user-assigned codes)",
            )

    def check_reserved_names(self) -> None:
        """Data tables export no identity column but their ``id`` key (ADR 0009).

        Not run for the spine, whose curated tables hold the identity columns.
        ``__`` and operator names are refused earlier, by ``schema.ColumnSpec``.
        """
        if self.spine:
            return
        for table in self.data_tables():
            clash = sorted(
                c.name
                for c in table.schema.columns
                if c.name != "id" and (c.name in RESERVED_COLUMNS or c.name in _OPERATORS)
            )
            if clash:
                self.fail(
                    "reserved_name",
                    table.schema.name,
                    clash,
                    "reserved identity names cannot be exported by a provider (ADR 0009)",
                )

    # ---- _mundi_dropped thresholds

    def check_dropped(self, dropped: pd.DataFrame | None, thresholds: dict[str, float]) -> None:
        if dropped is None or dropped.empty:
            return
        if "source_id" not in dropped.columns:
            self.fail(
                "dropped_threshold", "_mundi_dropped", (), "the dropped frame has no source_id"
            )
            return
        lost = Counter(str(s) for s in dropped["source_id"].astype(object).fillna("<none>"))
        source_of = {p.prov: p.source_id for p in self.loaded.prov}
        kept: Counter[str] = Counter()
        for table in self.loaded.tables:
            if PROV_COLUMN not in table.frame.columns:
                continue
            counts: Any = table.frame[PROV_COLUMN].value_counts()
            for prov, count in counts.items():
                kept[source_of.get(int(prov), "<unknown>")] += int(count)
        for source in sorted(lost):
            fraction = lost[source] / (lost[source] + kept[source])
            limit = thresholds.get(source, 0.0)
            text = (
                f"source {source!r}: {lost[source]} dropped of {lost[source] + kept[source]} "
                f"({fraction:.4f}), threshold {limit}"
            )
            if fraction > limit:
                self.fail("dropped_threshold", "_mundi_dropped", (source,), text)
            else:
                self.warn("dropped_threshold", "_mundi_dropped", (source,), text)

    # ---- REQ-26: partition check with the leaf exemption

    def level_scope(self) -> dict[int, set[str] | None]:
        """Levels to check mapped to the countries to check (``None`` is all of them)."""
        if self.spine:
            return dict.fromkeys(_ISO_LEVELS)
        levels = {
            int(ns.admin_level)
            for ns in self.namespaces
            if not ns.alias_only and ns.admin_level in _ISO_LEVELS
        }
        region = self.table("region", ("id", "country_id", "admin_level"))
        scope: dict[int, set[str] | None] = {}
        if region is None:
            return scope
        own_level = _levels(region["admin_level"])
        own_country = _obj(region["country_id"])
        for k in sorted(levels):
            countries = {c for c in own_country[own_level == k] if isinstance(c, str)}
            if countries:
                scope[k] = countries
        return scope

    def check_levels(self) -> pd.DataFrame:
        view = self.region_view()
        scope = self.level_scope()
        if view is None or not scope:
            return _empty_coverage()
        exempt = self.partial_levels()
        cur = view[view["current"]].reset_index(drop=True)
        size = len(cur)
        index = pd.Index(cur["id"])
        edges = self.edges("default")
        child = index.get_indexer(_obj(edges["child"]))
        parent_of = index.get_indexer(_obj(edges["parent"]))
        keep = (child >= 0) & (parent_of >= 0)
        child, parent_of = child[keep], parent_of[keep]
        if np.unique(child).size != child.size:
            return _empty_coverage()  # more than one default parent: partition_single_parent
        parent = np.full(size, -1, dtype=np.int64)
        parent[child] = parent_of
        groups = self.depth_groups(parent)
        if groups is None:
            return _empty_coverage()  # cycle: default_cycle

        ids = _obj(cur["id"])
        level = _levels(cur["level"])
        country = _obj(cur["country"])
        has_country = np.array([isinstance(c, str) for c in country], dtype=bool)
        has_child = np.bincount(parent_of, minlength=size) > 0
        rows: list[tuple[str, int, str]] = []
        for k, allowed in sorted(scope.items()):
            in_scope = has_country & (
                np.ones(size, dtype=bool)
                if allowed is None
                else np.array([c in allowed for c in country], dtype=bool)
            )
            if exempt:
                in_scope &= np.array([(c, k) not in exempt for c in country], dtype=bool)
            with np.errstate(invalid="ignore"):
                member = level == k
                deep = level >= k
                upper = level == k - 1
                shallow = level < k
            below = np.bincount(parent_of[deep[child]], minlength=size)
            seen = member.astype(np.int64)
            for group in groups[1:]:
                seen[group] += seen[parent[group]]
            under = np.zeros(size, dtype=np.int64)
            for group in reversed(groups[1:]):
                np.add.at(under, parent[group], member[group].astype(np.int64) + under[group])
            leaf = ~has_child
            problems = {
                "members nested in another member (a member is a default ancestor of another)": member
                & (seen >= 2),
                "leaves with no member of the level among themselves and their ancestors": leaf
                & deep
                & (seen == 0),
                "leaves covered by more than one member of the level": leaf & deep & (seen >= 2),
                "parents with children at the level and no member of it among their descendants": upper
                & (below > 0)
                & (under == 0),
            }
            for text, mask in problems.items():
                self.report_by_country(k, text, ids, country, mask & in_scope)
            for position in np.flatnonzero(leaf & shallow & (seen == 0) & in_scope):
                rows.append((str(country[position]), k, str(ids[position])))
        return _coverage_frame(rows)

    def report_by_country(
        self,
        k: int,
        text: str,
        ids: np.ndarray[Any, Any],
        country: np.ndarray[Any, Any],
        mask: np.ndarray[Any, Any],
    ) -> None:
        by_country: dict[str, list[str]] = {}
        for position in np.flatnonzero(mask):
            by_country.setdefault(str(country[position]), []).append(str(ids[position]))
        for code in sorted(by_country):
            self.fail(
                "level_partition",
                "region",
                sorted(by_country[code]),
                f"{code} level {k} is not a partition: {text}",
            )

    @staticmethod
    def depth_groups(parent: np.ndarray[Any, Any]) -> list[np.ndarray[Any, Any]] | None:
        """Row positions grouped by depth in the forest, or ``None`` if it has a cycle.

        Iterative and linear, so a very deep chain cannot hit the recursion limit.
        """
        up = parent.tolist()
        kids: list[list[int]] = [[] for _ in up]
        for node, above in enumerate(up):
            if above >= 0:
                kids[above].append(node)
        frontier = [node for node, above in enumerate(up) if above < 0]
        groups: list[np.ndarray[Any, Any]] = []
        total = 0
        while frontier:
            groups.append(np.array(frontier, dtype=np.int64))
            total += len(frontier)
            frontier = [kid for node in frontier for kid in kids[node]]
        return groups if total == len(up) else None

    def partial_levels(self) -> set[tuple[str, int]]:
        frame = self.table("partial_levels", ("country", "admin_level"))
        if frame is None:
            return set()
        return {
            (str(c), int(v))
            for c, v in zip(_obj(frame["country"]), frame["admin_level"].tolist(), strict=True)
            if not pd.isna(v)
        }

    # ---- REQ-55: reachability from the spine

    def check_reachability(self) -> None:
        region = self.table("region", ("id",))
        if self.spine or region is None:
            return
        partitions = {n for n, kind in self.kinds.items() if kind == "partition"}
        relation = self.table("relation", ("child", "parent", "relation"))
        reached = set(self.known)
        if relation is not None:
            edges = relation[_bools(pd.Series(_obj(relation["relation"])).isin(_coll(partitions)))]
            below: dict[Any, list[Any]] = {}
            pairs = zip(_obj(edges["child"]).tolist(), _obj(edges["parent"]).tolist(), strict=True)
            for c, p in pairs:
                if isinstance(c, str) and isinstance(p, str) and c in self.own_ids:
                    below.setdefault(p, []).append(c)
            stack = [p for p in below if p in reached]
            while stack:
                for c in below[stack.pop()]:
                    if c not in reached:
                        reached.add(c)
                        if c in below:
                            stack.append(c)
        exempt = self.group_ids() | self.city_ids()
        lost = sorted(self.own_ids - reached - exempt)
        if lost:
            self.fail(
                "reachability",
                "region",
                lost,
                "regions with no partition path to a spine region (REQ-55)",
            )

    def group_ids(self) -> set[str]:
        """The package's own regions of type ``country_group``."""
        return self._own_ids_of_type(_COUNTRY_GROUP)

    def city_ids(self) -> set[str]:
        """The package's own regions of type ``city``."""
        return self._own_ids_of_type(_CITY)

    def _own_ids_of_type(self, kind: str) -> set[str]:
        region = self.table("region", ("id", "type"))
        if region is None:
            return set()
        mask = _bools(_obj(region["type"]) == kind)
        return set(_obj(region["id"])[mask].tolist())

    # ---- REQ-55: a country group has members instead of a partition parent

    def check_groups(self) -> None:
        """A group has a member in an overlay of its own package; members are spine regions."""
        groups = self.group_ids()
        if self.spine or not groups:
            return
        own_overlays = {
            r.relation
            for r in self.loaded.relations
            if r.kind == "overlay" and r.owner == self.meta.provider
        }
        relation = self.table("relation", ("child", "parent", "relation"))
        members: dict[str, set[str]] = {g: set() for g in groups}
        if relation is not None:
            for child, parent, name in zip(
                _obj(relation["child"]).tolist(),
                _obj(relation["parent"]).tolist(),
                _obj(relation["relation"]).tolist(),
                strict=True,
            ):
                if name in own_overlays and parent in members and isinstance(child, str):
                    members[parent].add(child)
        empty = sorted(g for g, found in members.items() if not found)
        if empty:
            self.fail(
                "group_member",
                "region",
                empty,
                "country groups with no member in an overlay relation of this package (REQ-55)",
            )
        foreign = sorted(
            {
                m
                for found in members.values()
                for m in found
                if m in self.own_ids or m not in self.known
            }
        )
        if foreign:
            self.fail(
                "group_member",
                "relation",
                foreign,
                "members of a country group that are not regions of the spine (REQ-55)",
            )

    # ---- REQ-55: a city has one country instead of a partition parent

    def check_cities(self) -> None:
        """A city has exactly one edge, in an overlay of its package, to a current country."""
        cities = self.city_ids()
        if self.spine or not cities:
            return
        own_overlays = {
            r.relation
            for r in self.loaded.relations
            if r.kind == "overlay" and r.owner == self.meta.provider
        }
        relation = self.table("relation", ("child", "parent", "relation"))
        view = self.region_view()
        countries: set[str] = set()
        if view is not None:
            current = _bools(view["current"])
            countries = set(view["id"][(view["type"] == "country").to_numpy() & current])
        parents: dict[str, list[str]] = {c: [] for c in cities}
        if relation is not None:
            for child, parent, name in zip(
                _obj(relation["child"]).tolist(),
                _obj(relation["parent"]).tolist(),
                _obj(relation["relation"]).tolist(),
                strict=True,
            ):
                if name in own_overlays and child in parents and isinstance(parent, str):
                    parents[child].append(parent)
        none = sorted(c for c, found in parents.items() if not found)
        if none:
            self.fail(
                "city_country",
                "region",
                none,
                "cities with no edge in an overlay relation of this package to a country (REQ-55)",
            )
        several = sorted(c for c, found in parents.items() if len(set(found)) > 1)
        if several:
            self.fail(
                "city_country",
                "relation",
                several,
                "cities with more than one country in the overlay relations of this package",
            )
        elsewhere = sorted(
            c for c, found in parents.items() if found and not set(found) <= countries
        )
        if elsewhere:
            self.fail(
                "city_country",
                "relation",
                elsewhere,
                "cities whose parent in an overlay relation is not a current country (REQ-55)",
            )

    # ---- current regions under retired parents

    def check_retired_parents(self) -> None:
        """A current region may not have a retired parent in a partition."""
        view = self.region_view()
        if view is None:
            return
        retired = set(view["id"][~view["current"]])
        if not retired:
            return
        current = set(view["id"][view["current"]])
        for name, kind in sorted(self.kinds.items()):
            if kind != "partition":
                continue
            edges = self.edges(name)
            is_current = _bools(edges["child"].isin(_coll(current)))
            bad = edges[is_current & _bools(edges["parent"].isin(_coll(retired)))]
            if len(bad):
                self.fail(
                    "retired_parent",
                    "relation",
                    sorted(set(bad["child"])),
                    f"current regions whose parent in partition {name!r} is retired",
                )

    # ---- checks that ran on incomplete context

    def check_context(self) -> None:
        """Warn, with rule ``not_checked``, about checks that ran on incomplete context."""
        if self.spine:
            return
        if not self.known and self.own_ids:
            self.warn(
                "not_checked",
                "region",
                ("reachability",),
                "no known ids were given: every region counts as unreachable from the spine",
            )
        if "region" not in self.known_tables and self.level_scope():
            self.warn(
                "not_checked",
                "region",
                ("level_partition",),
                "known_tables has no spine region: REQ-26 ran on the package's regions only",
            )
        if "relation" not in self.known_tables:
            needs = [
                t
                for t in self.data_tables()
                if t.schema.overlap_basis is None
                and "id" in t.frame.columns
                and any(
                    c.dtype in ("Int64", "Float64") and c.name not in t.schema.primary_key
                    for c in t.schema.columns
                )
            ]
            if needs:
                self.warn(
                    "not_checked",
                    needs[0].schema.name,
                    ("additivity_overlap",),
                    "known_tables has no spine relation: territorial_overlap pairs are unknown",
                )

    # ---- REQ-31: continent completeness (spine)

    def check_continents(self) -> None:
        view = self.region_view()
        if not self.spine or view is None:
            return
        cur = view[view["current"] & _bools(view["type"] == "country")]
        continents = set(view["id"][_bools(view["type"] == "continent")])
        edges = self.edges("continent")
        covered = set(edges["child"][_bools(edges["parent"].isin(_coll(continents)))])
        lost = sorted(set(cur["id"]) - covered)
        if lost:
            self.fail(
                "continent_complete",
                "relation",
                lost,
                "current countries with no continent row (REQ-31, F3)",
            )

    # ---- ADR 0009, round 12 D8: column names per universe

    def check_column_uniqueness(self) -> None:
        """A non-key column name is exported by one table per universe.

        Mirrors the core's import check: the key columns are ``id`` and ``year``, and
        ``region``, ``relation`` and the ``_mundi_*`` tables are not data tables. The spine
        is exempt, as it is for the core, which never disables it.
        """
        if self.spine:
            return
        owners: dict[tuple[str, str], set[str]] = {}
        for table in self.loaded.tables:
            schema = table.schema
            if schema.name in ("region", "relation") or sqlite_name(schema.name).startswith("_"):
                continue
            for column in schema.columns:
                if column.name not in _KEY_COLUMNS:
                    owners.setdefault((schema.universe, column.name), set()).add(schema.name)
        for (universe, column), names in sorted(owners.items()):
            if len(names) > 1:
                self.fail(
                    "column_unique_per_universe",
                    ", ".join(sorted(names)),
                    (column,),
                    f"column {column!r} is exported by several tables of the {universe} "
                    "universe, so provider.column would not mean one thing (ADR 0009)",
                )

    # ---- spine: REQ-29 and REQ-30, the default tree

    def default_parents(self) -> dict[str, list[str]]:
        """Child to the list of its ``default`` parents."""
        edges = self.edges("default")
        parents: dict[str, list[str]] = {}
        pairs = zip(_obj(edges["child"]).tolist(), _obj(edges["parent"]).tolist(), strict=True)
        for child, parent in pairs:
            parents.setdefault(str(child), []).append(str(parent))
        return parents

    def check_default_tree(self) -> None:
        """REQ-29: ``XX`` is the only root and the shape of the tree; REQ-30: one parent."""
        region = self.table("region", ("id", "type"))
        if region is None or self.table("relation", ("child", "parent", "relation")) is None:
            return
        ids = [str(i) for i in _obj(region["id"]).tolist()]
        types = _obj(region["type"]).tolist()
        size = len(ids)
        level = _levels(region["admin_level"]) if "admin_level" in region.columns else None
        has_level = level is not None
        levels = level if level is not None else np.full(size, np.nan)
        owner = (
            dict(zip(ids, _obj(region["country_id"]).tolist(), strict=True))
            if "country_id" in region.columns
            else None
        )
        kind = dict(zip(ids, types, strict=True))
        depth = dict(zip(ids, levels.tolist(), strict=True))
        # ISO subdivisions mapped to NA are linked by subdivision_overlay only (REQ-29).
        unlinked = {
            i
            for i, t, v in zip(ids, types, levels.tolist(), strict=True)
            if t in _NO_DEFAULT_EDGE or (t == "subdivision" and has_level and np.isnan(v))
        }
        parents = self.default_parents()

        nodes = set(parents) | {p for ps in parents.values() for p in ps}
        roots = sorted(n for n in nodes if n not in parents)
        if roots and roots != [_ROOT]:
            self.fail("default_root", "relation", roots, f"{_ROOT} is the only root of default")
        if _ROOT in parents:
            self.fail("default_root", "relation", (_ROOT,), f"{_ROOT} has a default parent")
        wrong = sorted(
            i
            for i, t in zip(ids, types, strict=True)
            if t in ("country", "withdrawn_country") and parents.get(i, [_ROOT]) != [_ROOT]
        )
        if wrong:
            self.fail(
                "default_root",
                "relation",
                wrong,
                f"every current or withdrawn country has default parent {_ROOT}",
            )
        linked = sorted(i for i in unlinked if i in parents)
        if linked:
            self.fail(
                "default_root",
                "relation",
                linked,
                "continents, M49 areas and NA-level ISO subdivisions have no default edge",
            )
        if owner is not None:
            misplaced: list[str] = []
            for i, t in zip(ids, types, strict=True):
                if t != "subdivision" or i in unlinked or len(parents.get(i, [])) != 1:
                    continue
                parent = parents[i][0]
                inside = (
                    kind.get(parent) == "subdivision"
                    and not np.isnan(depth.get(parent, np.nan))
                    and owner.get(parent) == owner.get(i)
                )
                if parent != owner.get(i) and not inside:
                    misplaced.append(i)
            if misplaced:
                self.fail(
                    "default_root",
                    "relation",
                    sorted(misplaced),
                    "an ISO subdivision with an admin_level has its country or a subdivision "
                    "of the same country with an admin_level as default parent",
                )
        lacking = sorted(
            i for i in ids if i != _ROOT and i not in unlinked and len(parents.get(i, [])) != 1
        )
        if lacking:
            self.fail(
                "default_one_parent",
                "relation",
                lacking,
                "every region except XX, continents, M49 areas and NA-level ISO subdivisions "
                "has exactly one default parent (REQ-30)",
            )

    # ---- spine: REQ-61, the m49 tree

    def check_m49_tree(self) -> None:
        """Every M49 area has an ``m49`` child, and the tree joins areas, countries and ``XX``."""
        region = self.table("region", ("id", "type"))
        if region is None or self.table("relation", ("child", "parent", "relation")) is None:
            return
        kind = dict(
            zip(
                [str(i) for i in _obj(region["id"]).tolist()],
                _obj(region["type"]).tolist(),
                strict=True,
            )
        )
        areas = {i for i, t in kind.items() if t == "m49_area"}
        edges = self.edges("m49")
        childless = sorted(areas - {str(p) for p in edges["parent"]})
        if childless:
            self.fail("m49_tree", "relation", childless, "every M49 area has an m49 child (REQ-61)")
        bad: list[tuple[str, str]] = []
        for child, parent in zip(edges["child"], edges["parent"], strict=True):
            up_ok = parent == _ROOT or parent in areas
            down_ok = child in areas or kind.get(str(child)) in ("country", "withdrawn_country")
            if not (up_ok and down_ok):
                bad.append((str(child), str(parent)))
        if bad:
            self.fail(
                "m49_tree",
                "relation",
                sorted(bad),
                "m49 joins M49 areas and countries to M49 areas or XX (REQ-61)",
            )

    # ---- spine: REQ-12, REQ-32, REQ-48, REQ-54, duals and composites

    def check_duals(self) -> None:
        relation = self.table("relation", ("child", "parent", "relation"))
        aliases = self.table("aliases", ("alias", "kind", "id"))
        overlaps = self.table("territorial_overlaps", ("child", "other", "kind"))
        sovereignty = {
            (str(c), str(p)) for c, p in self.edges("sovereignty").itertuples(index=False)
        }
        duals: set[tuple[str, str]] = set()  # (iso3166_2 code, canonical id)
        if aliases is not None:
            for alias, kind, target in zip(
                _obj(aliases["alias"]).tolist(),
                _obj(aliases["kind"]).tolist(),
                _obj(aliases["id"]).tolist(),
                strict=True,
            ):
                if kind == "iso3166_2_dual":
                    duals.add((str(alias), str(target)))
        if relation is not None and aliases is not None:
            expected = {(target, alias[:2]) for alias, target in duals}
            if sovereignty != expected:
                self.fail(
                    "sovereignty_dual",
                    "relation",
                    sorted(sovereignty ^ expected),
                    "sovereignty has exactly one row per iso3166_2_dual alias: the canonical "
                    "id to the country that prefixes the alias (REQ-32)",
                )
        if overlaps is None:
            return
        pairs = {
            (str(c), str(o), str(k))
            for c, o, k in zip(
                _obj(overlaps["child"]).tolist(),
                _obj(overlaps["other"]).tolist(),
                _obj(overlaps["kind"]).tolist(),
                strict=True,
            )
        }
        if relation is not None:
            written = {
                (str(c), str(p))
                for c, p in self.edges("territorial_overlap").itertuples(index=False)
            }
            wanted = {(c, o) for c, o, _ in pairs}
            if written != wanted:
                self.fail(
                    "composite_overlap",
                    "relation",
                    sorted(written ^ wanted),
                    "every territorial_overlaps row is a territorial_overlap edge and no other "
                    "territorial_overlap edge exists (REQ-54)",
                )
        parents = self.default_parents()
        broken: list[tuple[str, str]] = []
        for child, other, kind in sorted(pairs):
            if kind != "composite":
                continue
            has_alias = any(code == other for code, _ in duals)
            has_edge = any(c == child for c, _ in sovereignty)
            parent_ok = not parents or (
                child not in parents.get(other, []) and parents.get(child) == [_ROOT]
            )
            if has_alias or has_edge or not parent_ok:
                broken.append((child, other))
        if broken:
            self.fail(
                "composite_overlap",
                "territorial_overlaps",
                broken,
                "a composite yields no alias and no sovereignty edge; the subdivision keeps its "
                "ISO parent and the country sits under XX (REQ-48)",
            )
        agreement = self.table("dual_identities", ("iso3166_2", "iso3166_1", "kind"))
        if agreement is not None:
            rows = [
                (str(a), str(b), str(k))
                for a, b, k in zip(
                    _obj(agreement["iso3166_2"]).tolist(),
                    _obj(agreement["iso3166_1"]).tolist(),
                    _obj(agreement["kind"]).tolist(),
                    strict=True,
                )
            ]
            dual_rows = {(a, b) for a, b, k in rows if k == "dual"}
            composite_rows = {(b, a) for a, b, k in rows if k == "composite"}
            composite_overlaps = {(c, o) for c, o, k in pairs if k == "composite"}
            if composite_rows != composite_overlaps:
                self.fail(
                    "composite_overlap",
                    "dual_identities",
                    sorted(composite_rows ^ composite_overlaps),
                    "dual_identities and territorial_overlaps disagree on the composite rows "
                    "(REQ-48)",
                )
            if aliases is not None and dual_rows != duals:
                self.fail(
                    "sovereignty_dual",
                    "dual_identities",
                    sorted(dual_rows ^ duals),
                    "dual_identities rows of kind dual and iso3166_2_dual aliases disagree "
                    "(REQ-12)",
                )

    # ---- spine: REQ-14, code aliases

    def check_alias_codes(self) -> None:
        aliases = self.table("aliases", ("alias", "kind", "id"))
        if aliases is None:
            return
        by_string: dict[str, set[tuple[str, str]]] = {}
        for alias, kind, target in zip(
            _obj(aliases["alias"]).tolist(),
            _obj(aliases["kind"]).tolist(),
            _obj(aliases["id"]).tolist(),
            strict=True,
        ):
            if kind in _CODE_ALIAS_KINDS:
                by_string.setdefault(str(alias), set()).add((str(kind), str(target)))
        equal = sorted(a for a in by_string if a in self.all_ids)
        if equal:
            self.fail(
                "alias_code", "aliases", equal, "a code alias never equals a region id (REQ-14)"
            )
        clashing = sorted(
            a
            for a, rows in by_string.items()
            if len({k for k, _ in rows}) > 1
            or (next(iter(rows))[0] != "former_code" and len({t for _, t in rows}) > 1)
        )
        if clashing:
            self.fail(
                "alias_code",
                "aliases",
                clashing,
                "a code alias appears under one kind, and only former_code repeats it, once "
                "per target (REQ-14)",
            )

    # ---- spine: generated committed columns and tables

    def check_parent_ids(self) -> None:
        """``region.parent_id`` is the ``default`` parent, and is there when one exists."""
        region = self.table("region", ("id",))
        if region is None or self.table("relation", ("child", "parent", "relation")) is None:
            return
        parents = self.default_parents()
        ids = [str(i) for i in _obj(region["id"]).tolist()]
        if "parent_id" not in region.columns:
            if without := sorted(i for i in ids if i in parents):
                self.warn(
                    "derived_consistent",
                    "region",
                    without,
                    "regions have a default parent and the table has no column parent_id",
                )
            return
        stale = sorted(
            i
            for i, p in zip(ids, _obj(region["parent_id"]).tolist(), strict=True)
            if len(parents.get(i, [])) <= 1
            and (parents[i][0] if i in parents else None)
            != (None if p is None or p is pd.NA else str(p))
        )
        if stale:
            self.fail(
                "derived_consistent",
                "region",
                stale,
                "region.parent_id differs from the default parent in relation",
            )

    def check_derived(self) -> None:
        """``level_coverage`` is REQ-26's."""
        stored = self.table("level_coverage", ("country", "admin_level", "leaf_id"))
        if stored is not None:
            have = {
                (str(c), int(k), str(leaf))
                for c, k, leaf in zip(
                    _obj(stored["country"]).tolist(),
                    stored["admin_level"].tolist(),
                    _obj(stored["leaf_id"]).tolist(),
                    strict=True,
                )
            }
            derived = {
                (str(c), int(k), str(leaf))
                for c, k, leaf in zip(
                    _obj(self.coverage["country"]).tolist(),
                    self.coverage["admin_level"].tolist(),
                    _obj(self.coverage["leaf_id"]).tolist(),
                    strict=True,
                )
            }
            if have != derived:
                self.fail(
                    "derived_consistent",
                    "level_coverage",
                    sorted(have ^ derived),
                    "level_coverage differs from the leaves the REQ-26 check derives",
                )

    # ---- fill_relation and additivity over territorial_overlap

    def check_fill_policies(self) -> None:
        pairs = self.overlap_pairs()
        for table in self.data_tables():
            schema = table.schema
            relation = schema.fill_relation
            if relation is not None and self.kinds.get(relation) != "partition":
                state = "overlay" if self.kinds.get(relation) == "overlay" else "undeclared"
                self.fail(
                    "fill_relation",
                    schema.name,
                    (relation,),
                    f"fill_policy sum_children({relation}) needs a declared partition, found {state}",
                )
            if relation is not None:
                self.check_fill_refs(table)
            if schema.overlap_basis is None and pairs and schema.name not in self.broken:
                self.check_additivity(table, pairs)

    def check_fill_refs(self, table: TableInput) -> None:
        """``fill_ref_not_date``: the build-time fill reads its reference date from the ``ref``.

        ``apply_fills`` leaves a group whose ``ref`` is not a date empty without a word, so a
        table that declares ``sum_children`` must point only to provenance records with a date.
        """
        refs = {r.prov: r.ref for r in self.loaded.prov}
        used = {p for p in table.frame[PROV_COLUMN].dropna().astype(object).tolist() if p in refs}
        bad = sorted(p for p in used if reference_date(refs[p]) is None)
        if bad:
            listed = ", ".join(f"{p} (ref {refs[p]!r})" for p in bad)
            self.fail(
                "fill_ref_not_date",
                table.schema.name,
                bad,
                f"fill_policy sum_children needs a ref in YYYY, YYYY-MM or YYYY-MM-DD; "
                f"_prov with another ref: {listed}",
            )

    def overlap_pairs(self) -> list[tuple[str, str, set[str], set[str]]]:
        """``(child, other, ids of the child side, ids of the other side)`` per overlap.

        A side holds the value of a region or of the region that contains it: the
        ``other`` side is the ISO 3166-2 region and its ``default`` ancestors up to its
        country (``RS-KM`` and ``RS``), so a value on ``RS`` is a value on that side.
        """
        edges = self.edges("territorial_overlap")
        if edges.empty:
            return []
        default = self.edges("default")
        parent_of = dict(zip(default["child"], default["parent"], strict=True))
        view = self.region_view()
        level: dict[str, float] = {}
        if view is not None:
            level = dict(zip(view["id"], view["level"], strict=True))
        pairs: list[tuple[str, str, set[str], set[str]]] = []
        for child, other in zip(edges["child"], edges["parent"], strict=True):
            side = {str(other)}
            node = str(other)
            for _ in range(32):
                up = parent_of.get(node)
                if up is None or up == "XX":
                    break
                side.add(str(up))
                if level.get(str(up)) == 0:
                    break
                node = str(up)
            pairs.append((str(child), str(other), {str(child)}, side))
        return pairs

    def check_additivity(
        self, table: TableInput, pairs: list[tuple[str, str, set[str], set[str]]]
    ) -> None:
        """Fail when both sides of an overlap have values and no ``overlap_basis`` is set."""
        schema, frame = table.schema, table.frame
        if "id" not in frame.columns:
            return
        key = [c for c in schema.primary_key if c != "id"]
        values = [
            c.name
            for c in schema.columns
            if c.dtype in ("Int64", "Float64") and c.name not in schema.primary_key
        ]
        found: list[tuple[str, str, str]] = []
        for child, other, left, right in pairs:
            for column in values:
                sides: list[Any] = []
                for side in (left, right):
                    present = _bools(frame["id"].isin(_coll(side))) & _bools(frame[column].notna())
                    sides.append(frame[present][key])
                if not key:
                    clash = all(len(s) for s in sides)
                else:
                    clash = not sides[0].merge(sides[1], on=key).empty
                if clash:
                    found.append((child, other, column))
        if found:
            self.fail(
                "additivity_overlap",
                schema.name,
                found,
                "both sides of a territorial_overlap carry values and the table declares no "
                "overlap_basis (rows are (child, other, column); ADR 0011, REQ-54)",
            )
