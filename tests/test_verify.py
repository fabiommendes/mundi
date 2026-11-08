"""Tests for ``mundi.verify()``: the conformance table against ``mundi_build.validate``,
and the rules only ``verify`` has (cross-provider ones and disabled providers).

The core never imports ``mundi_build``; these tests do, to build tiny provider files and
to run the build-time validators on the same cases (ADR 0007).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, NamedTuple

import pandas as pd
import pytest
from mundi_build.schema import ColumnSpec, TableSchema
from mundi_build.validate import validate
from mundi_build.writer import (
    LoadedTables,
    NamespaceSpec,
    PackageMeta,
    ProvRecord,
    RelationSpec,
    TableInput,
    build,
)

from mundi import _providers
from mundi._verify import Finding, VerifyReport, verify, verify_files
from tests.fixtures.providers import default_source

EPOCH = 1_700_000_000
TYPES = ("world", "country", "subdivision", "municipality", "district")


def table(name: str, key: tuple[str, ...], *columns: ColumnSpec, **options: Any) -> TableSchema:
    return TableSchema(name, key, columns, **options)


REGION = table(
    "region",
    ("id",),
    ColumnSpec("id", "string", nullable=False),
    ColumnSpec("name", "string"),
    ColumnSpec("type", "category", nullable=False, levels=TYPES),
    ColumnSpec("country_id", "string"),
    ColumnSpec("admin_level", "Int64"),
    ColumnSpec("valid_to", "date"),
)
RELATION = table(
    "relation",
    ("child", "parent", "relation"),
    ColumnSpec("child", "string", nullable=False),
    ColumnSpec("parent", "string", nullable=False),
    ColumnSpec("relation", "string", nullable=False),
)
ALIASES = table(
    "aliases",
    ("alias", "kind", "id"),
    ColumnSpec("alias", "string", nullable=False),
    ColumnSpec("kind", "string", nullable=False),
    ColumnSpec("id", "string", nullable=False),
)
PARTIAL = table(
    "partial_levels",
    ("country", "admin_level"),
    ColumnSpec("country", "string", nullable=False),
    ColumnSpec("admin_level", "Int64", nullable=False),
    ColumnSpec("reason", "string", nullable=False),
)
TAGS = table(
    "reserved_tags",
    ("tag",),
    ColumnSpec("tag", "string", nullable=False),
    ColumnSpec("reason", "string", nullable=False),
)
POP = table(
    "pop",
    ("id", "year"),
    ColumnSpec("id", "string", nullable=False),
    ColumnSpec("year", "Int64", nullable=False),
    ColumnSpec("pop", "Int64"),
)
RELATIONS = [
    RelationSpec("default", "partition", "mundi", "Administrative tree."),
    RelationSpec("territorial_overlap", "overlay", "mundi", "Overlaps."),
]
MUN = NamespaceSpec(
    scope="BR",
    system="MUN",
    shape_class="digits",
    min_len=7,
    max_len=7,
    admin_level=2,
    region_type="municipality",
    authority="IBGE",
    owner="test",
    doc="Municipalities.",
)
M49 = replace(MUN, scope="XX", system="M49", shape_class="digits", admin_level=None, owner="mundi")


class R(NamedTuple):
    id: str
    type: str
    country: str | None = None
    level: int | None = None


def frame(schema: TableSchema, **columns: list[Any]) -> pd.DataFrame:
    size = len(next(iter(columns.values())))
    data: dict[str, Any] = {}
    for spec in schema.columns:
        values = columns.get(spec.name, [None] * size)
        if spec.dtype == "date":
            data[spec.name] = pd.to_datetime(pd.Series(values, dtype=object)).astype(
                "datetime64[s]"
            )
        else:
            data[spec.name] = pd.Series(values, dtype=spec.pandas_dtype())  # pyright: ignore[reportArgumentType]
    data["_prov"] = pd.Series([1] * size, dtype="Int64")
    return pd.DataFrame(data)


def regions(*rows: R) -> TableInput:
    return TableInput(
        REGION,
        frame(
            REGION,
            id=[r.id for r in rows],
            name=[r.id for r in rows],
            type=[r.type for r in rows],
            country_id=[r.country for r in rows],
            admin_level=[r.level for r in rows],
        ),
    )


def edges(*rows: tuple[str, str, str]) -> TableInput:
    return TableInput(
        RELATION,
        frame(
            RELATION,
            child=[r[0] for r in rows],
            parent=[r[1] for r in rows],
            relation=[r[2] for r in rows],
        ),
    )


def aliases(*rows: tuple[str, str, str]) -> TableInput:
    return TableInput(
        ALIASES,
        frame(
            ALIASES, alias=[r[0] for r in rows], kind=[r[1] for r in rows], id=[r[2] for r in rows]
        ),
    )


def pop(schema: TableSchema, *rows: tuple[str, int, int]) -> TableInput:
    return TableInput(
        schema,
        frame(
            schema,
            id=[r[0] for r in rows],
            year=[r[1] for r in rows],
            pop=[r[2] for r in rows],
        ),
    )


def partial(*rows: tuple[str, int]) -> TableInput:
    return TableInput(
        PARTIAL,
        frame(
            PARTIAL,
            country=[r[0] for r in rows],
            admin_level=[r[1] for r in rows],
            reason=["fixture"] * len(rows),
        ),
    )


def tags(*names: str) -> TableInput:
    return TableInput(TAGS, frame(TAGS, tag=list(names), reason=["fixture"] * len(names)))


def write(
    tmp_path: Path,
    provider: str,
    tables: Sequence[TableInput],
    *,
    namespaces: Sequence[NamespaceSpec] = (),
    relations: Sequence[RelationSpec] = (),
    refs: Sequence[str] = (),
) -> Path:
    """Build ``<tmp_path>/<provider>/data.sqlite`` the way a package build would."""
    source = default_source(provider)
    meta = PackageMeta(
        package="mundi-spine" if provider == "mundi" else f"mundi-data-{provider}",
        provider=provider,
        data_version="2026.11.0",
        built_against={},
        built_against_spine=None if provider == "mundi" else "2026.11.0",
        edge_hash=None,
    )
    return build(
        tmp_path / provider / "data.sqlite",
        meta=meta,
        tables=list(tables),
        sources=[source],
        prov=[ProvRecord(1, source["source_id"], "2020-01-01", "observed")],
        namespaces=namespaces,
        relations=relations,
        refs=refs,
        source_date_epoch=EPOCH,
    )


# ------------------------------------------------------------- the shared fixture world

SPINE_REGIONS = [
    R("XX", "world"),
    R("BR", "country", "BR", 0),
    R("BR-SP", "subdivision", "BR", 1),
    R("BR-RJ", "subdivision", "BR", 1),
    R("RS", "country", "RS", 0),
    R("RS-KM", "subdivision", "RS", 1),
    R("XK", "country", "XK", 0),
]
SPINE_EDGES = [
    ("BR", "XX", "default"),
    ("BR-SP", "BR", "default"),
    ("BR-RJ", "BR", "default"),
    ("RS", "XX", "default"),
    ("RS-KM", "RS", "default"),
    ("XK", "XX", "default"),
    ("XK", "RS-KM", "territorial_overlap"),
]
SP = "BR-MUN:0000001"
SP2 = "BR-MUN:0000002"
RJ = "BR-MUN:0000003"
DEEP = "BR-MUN:0000004"


@dataclass(frozen=True)
class Case:
    """A package on top of the fixture spine, and the shared rules both sides must report."""

    name: str
    expect: frozenset[str]
    tables: tuple[TableInput, ...] = ()
    namespaces: tuple[NamespaceSpec, ...] = (MUN,)
    reserved: tuple[str, ...] = ()
    spine_namespaces: tuple[NamespaceSpec, ...] = ()


def ok(*extra: TableInput) -> tuple[TableInput, ...]:
    return (regions(R(SP, "municipality", "BR", 2), R(SP2, "municipality", "BR", 2)), *extra)


def tree(*extra: tuple[str, str, str]) -> TableInput:
    return edges((SP, "BR-SP", "default"), (SP2, "BR-SP", "default"), *extra)


def case(name: str, *rules: str, **kwargs: Any) -> Case:
    return Case(name, frozenset(rules), **kwargs)


PLAIN = pop(POP, ("XK", 2020, 1), ("RS", 2021, 5))
CLASH = pop(POP, ("XK", 2020, 1), ("RS", 2020, 5))
CLASH_KM = pop(POP, ("XK", 2020, 1), ("RS-KM", 2020, 5))
CLAIMANT = replace(POP, overlap_basis="claimant")

CASES = [
    case("clean", tables=(*ok(), tree())),
    case(
        "orphan id in a data table",
        "orphan",
        tables=(*ok(pop(POP, (SP, 2020, 1), ("BR-MUN:0000009", 2020, 2))), tree()),
    ),
    case(
        "orphan edge parent",
        "orphan",
        tables=(*ok(), tree((SP2, "BR-ZZ", "default"))),
    ),
    case(
        "namespace prefix already declared by the spine",
        "namespace_overlap",
        tables=(*ok(), tree()),
        namespaces=(MUN, M49),
        spine_namespaces=(M49,),
    ),
    case(
        "reserved tag as a system",
        "namespace_reserved_tag",
        tables=(*ok(), tree()),
        namespaces=(MUN, replace(MUN, scope="BR", system="TAG", admin_level=None)),
        reserved=("TAG",),
    ),
    case(
        "alias to a region of another provider",
        "alias_owner",
        tables=(*ok(aliases(("Sampa", "common_name", "BR-SP"))), tree()),
    ),
    case(
        "alias to an own region",
        tables=(*ok(aliases(("Sampa", "common_name", SP))), tree()),
    ),
    case(
        "level 2 member nested in another member",
        "level_partition",
        tables=(*ok(), edges((SP, "BR-SP", "default"), (SP2, SP, "default"))),
    ),
    case(
        "level 2 leaf below no member",
        "level_partition",
        tables=(
            regions(
                R(SP, "municipality", "BR", 2),
                R(SP2, "municipality", "BR", 2),
                R(DEEP, "district", "BR", 3),
            ),
            edges((SP, "BR-SP", "default"), (SP2, "BR-SP", "default"), (DEEP, "BR-RJ", "default")),
        ),
    ),
    case(
        "level 2 covered by a leaf without a member parent and another with",
        "level_partition",
        tables=(
            regions(
                R(SP, "municipality", "BR", 2),
                R(SP2, "municipality", "BR", 2),
                R(RJ, "municipality", "BR", 2),
            ),
            edges((SP, "BR-SP", "default"), (SP2, SP, "default"), (RJ, "BR-RJ", "default")),
        ),
    ),
    case(
        "an exempt level may be broken",
        tables=(
            *ok(partial(("BR", 2))),
            edges((SP, "BR-SP", "default"), (SP2, SP, "default")),
        ),
    ),
    case("territorial overlap, values on different years", tables=(*ok(PLAIN), tree())),
    case(
        "territorial overlap, both sides in one year",
        "additivity_overlap",
        tables=(*ok(CLASH), tree()),
    ),
    case(
        "territorial overlap, the region side is the ISO 3166-2 region",
        "additivity_overlap",
        tables=(*ok(CLASH_KM), tree()),
    ),
    case(
        "territorial overlap with an overlap_basis",
        tables=(*ok(pop(CLAIMANT, ("XK", 2020, 1), ("RS", 2020, 5))), tree()),
    ),
]
SHARED = frozenset(
    {
        "orphan",
        "namespace_overlap",
        "namespace_reserved_tag",
        "alias_owner",
        "level_partition",
        "additivity_overlap",
    }
)


def spine_tables(c: Case) -> list[TableInput]:
    tables = [regions(*SPINE_REGIONS), edges(*SPINE_EDGES)]
    if c.reserved:
        tables.append(tags(*c.reserved))
    return tables


def validate_rules(c: Case) -> set[str]:
    spine = spine_tables(c)
    meta = PackageMeta("mundi-data-test", "test", "2026.11.0", {}, "2026.11.0", None)
    # `partial_levels` and `reserved_tags` are not package tables for `validate`
    report = validate(
        LoadedTables(
            list(c.tables), [ProvRecord(1, "s", "2020-01-01", "observed")], list(c.namespaces), []
        ),
        meta=meta,
        known_ids=[r.id for r in SPINE_REGIONS],
        known_namespaces=list(c.spine_namespaces),
        known_relations=RELATIONS,
        reserved_tags=c.reserved,
        known_tables={"region": spine[0].frame, "relation": spine[1].frame},
    )
    return {f.rule for f in report.errors}


def verify_rules(c: Case, tmp_path: Path) -> VerifyReport:
    spine = write(
        tmp_path,
        "mundi",
        spine_tables(c),
        namespaces=c.spine_namespaces,
        relations=RELATIONS,
    )
    package = write(tmp_path, "test", c.tables, namespaces=c.namespaces)
    return verify_files({"mundi": spine, "test": package})


@pytest.mark.parametrize("c", CASES, ids=[c.name for c in CASES])
def test_validate_and_verify_give_the_same_verdict(c: Case, tmp_path: Path) -> None:
    built = validate_rules(c) & SHARED
    scanned = verify_rules(c, tmp_path).rules() & SHARED
    assert built == c.expect, "mundi_build.validate"
    assert scanned == c.expect, "mundi.verify"


def test_the_clean_case_has_no_finding_at_all(tmp_path: Path) -> None:
    report = verify_rules(CASES[0], tmp_path)
    assert report.ok and set(report.findings) == {"mundi", "test"}


# ------------------------------------------------------------ rules only verify has


def pair(tmp_path: Path, package: Sequence[TableInput], **options: Any) -> VerifyReport:
    spine = write(tmp_path, "mundi", spine_tables(CASES[0]), relations=RELATIONS)
    other = write(tmp_path, "test", package, **options)
    return verify_files({"mundi": spine, "test": other})


def test_findings_name_their_provider_and_rows(tmp_path: Path) -> None:
    report = pair(tmp_path, (*ok(CLASH), tree()), namespaces=(MUN,))
    assert not report.ok and report.rules("mundi") == frozenset()
    (found,) = report.findings["test"]
    assert isinstance(found, Finding)
    assert (found.rule, found.table, found.rows) == (
        "additivity_overlap",
        "pop",
        (("XK", "RS-KM", "pop"),),
    )
    assert "FAILED" in str(report) and "additivity_overlap" in str(report)


def test_a_ref_that_resolves_nowhere_is_reported(tmp_path: Path) -> None:
    report = pair(tmp_path, (*ok(), tree()), refs=("BR-SP", "BR-ZZ"))
    (found,) = report.findings["test"]
    assert (found.rule, found.rows) == ("ref_unresolved", ("BR-ZZ",))


def test_two_packages_that_cover_level_2_of_one_country_double_it(tmp_path: Path) -> None:
    """AT-43: each package alone is a partition; together they cover BR twice."""
    other = replace(MUN, system="DIS", shape_class="digits", owner="other")
    one = write(
        tmp_path,
        "one",
        (regions(R(SP, "municipality", "BR", 2)), edges((SP, "BR-SP", "default"))),
        namespaces=(MUN,),
    )
    two = write(
        tmp_path,
        "two",
        (
            regions(R("BR-DIS:0000001", "municipality", "BR", 2)),
            edges(("BR-DIS:0000001", SP, "default")),
        ),
        namespaces=(other,),
    )
    spine = write(tmp_path, "mundi", spine_tables(CASES[0]), relations=RELATIONS)
    report = verify_files({"mundi": spine, "one": one, "two": two})
    assert report.rules() == {"level_partition"}
    assert report.rules("one") | report.rules("two") == {"level_partition"}


def test_a_default_cycle_and_a_second_parent_are_findings_not_exceptions(tmp_path: Path) -> None:
    loop = write(
        tmp_path / "loop",
        "test",
        (
            regions(R(SP, "municipality", "BR", 2), R(SP2, "municipality", "BR", 2)),
            edges((SP, SP2, "default"), (SP2, SP, "default")),
        ),
        namespaces=(MUN,),
    )
    spine = write(tmp_path, "mundi", spine_tables(CASES[0]), relations=RELATIONS)
    assert verify_files({"mundi": spine, "test": loop}).rules("test") == {"default_cycle"}
    twice = write(
        tmp_path / "twice",
        "test",
        (
            regions(R(SP, "municipality", "BR", 2)),
            edges((SP, "BR-SP", "default"), (SP, "BR-RJ", "default")),
        ),
        namespaces=(MUN,),
    )
    assert verify_files({"mundi": spine, "test": twice}).rules("test") == {
        "partition_single_parent"
    }


def test_code_aliases_must_be_unique_across_providers(tmp_path: Path) -> None:
    spine = write(tmp_path, "mundi", spine_tables(CASES[0]), relations=RELATIONS)
    mine = (regions(R(SP, "municipality", "BR", 2)), edges((SP, "BR-SP", "default")))
    one = write(
        tmp_path / "a", "one", (*mine, aliases(("0001", "alternate_code", SP))), namespaces=(MUN,)
    )
    other = replace(MUN, system="DIS", owner="two")
    two = write(
        tmp_path / "b",
        "two",
        (
            regions(R("BR-DIS:0000001", "municipality", "BR", 2)),
            edges(("BR-DIS:0000001", "BR-RJ", "default")),
            aliases(("0001", "alternate_code", "BR-DIS:0000001")),
        ),
        namespaces=(other,),
    )
    report = verify_files({"mundi": spine, "one": one, "two": two})
    assert report.rules("one") == report.rules("two") >= {"alias_unique"}
    assert report.rules("mundi") == frozenset()


def test_an_unreadable_file_is_a_finding_and_leaves_the_scan_going(tmp_path: Path) -> None:
    spine = write(tmp_path, "mundi", spine_tables(CASES[0]), relations=RELATIONS)
    broken = tmp_path / "broken.sqlite"
    broken.write_bytes(b"not a database")
    report = verify_files({"mundi": spine, "broken": broken, "gone": tmp_path / "gone.sqlite"})
    assert report.rules("broken") == report.rules("gone") == {"unreadable"}
    assert report.rules("mundi") == frozenset()


def test_verify_reports_a_disabled_provider_with_its_reason(tmp_path: Path) -> None:
    spine = write(tmp_path, "mundi", spine_tables(CASES[0]), relations=RELATIONS)
    a = write(tmp_path / "a", "one", ok(), namespaces=(MUN,))
    b = write(tmp_path / "b", "two", ok(), namespaces=(MUN,))
    _providers._set_registry({"mundi": spine, "one": a, "two": b})  # pyright: ignore[reportPrivateUsage]
    try:
        report = verify()
    finally:
        _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]
    for name, other in (("one", "two"), ("two", "one")):
        (found,) = [f for f in report.findings[name] if f.rule == "provider_disabled"]
        assert other in found.message
    assert report.rules("mundi") == frozenset()


def test_verify_passes_on_enabled_providers(tmp_path: Path) -> None:
    spine = write(tmp_path, "mundi", spine_tables(CASES[0]), relations=RELATIONS)
    good = write(tmp_path, "test", (*ok(), tree()), namespaces=(MUN,))
    _providers._set_registry({"mundi": spine, "test": good})  # pyright: ignore[reportPrivateUsage]
    try:
        report = verify()
    finally:
        _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]
    assert report.ok, str(report)
