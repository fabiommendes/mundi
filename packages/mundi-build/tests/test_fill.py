"""Tests for ``sum_children`` fills: one hand-written expected output per case (ADR 0011)."""

import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from mundi_build.fill import METHOD, apply_fills
from mundi_build.hatch import build_package
from mundi_build.schema import ColumnSpec, TableSchema
from mundi_build.writer import LoadedTables, ProvRecord, TableInput
from pandas.testing import assert_frame_equal

TESTS_DIR = Path(__file__).parent
KINDS = {"default": "partition", "m49": "partition", "continent": "overlay"}


def schema(
    name: str = "pop",
    *,
    year: bool = False,
    dtype: str = "Int64",
    policy: str = "sum_children(default)",
    **options: Any,
) -> TableSchema:
    columns = [ColumnSpec("id", "string", nullable=False)]
    if year:
        columns.append(ColumnSpec("year", "Int64", nullable=False))
    columns.append(ColumnSpec("pop", dtype))
    key = ("id", "year") if year else ("id",)
    return TableSchema(
        name,
        key,
        tuple(columns),
        universe="historic" if year else "region",
        fill_policy=policy,
        **options,
    )


def table(spec: TableSchema, rows: list[tuple[Any, ...]]) -> TableInput:
    """Rows are ``(id, [year,] pop, prov)``."""
    names = [c.name for c in spec.columns] + ["_prov"]
    data = {
        name: pd.Series([r[i] for r in rows], dtype=spec.column(name).pandas_dtype())  # pyright: ignore[reportArgumentType]
        for i, name in enumerate(names)
    }
    return TableInput(spec, pd.DataFrame(data))


def regions(
    *rows: tuple[str, str] | tuple[str, str, str | None, str | None],
) -> pd.DataFrame:
    """Rows are ``(id, type)`` or ``(id, type, valid_from, valid_to)``."""
    full = [(r[0], r[1], *(r[2:] if len(r) == 4 else (None, None))) for r in rows]
    return pd.DataFrame(
        {
            "id": [r[0] for r in full],
            "type": [r[1] for r in full],
            "valid_from": pd.to_datetime(pd.Series([r[2] for r in full], dtype=object)),
            "valid_to": pd.to_datetime(pd.Series([r[3] for r in full], dtype=object)),
        }
    )


def edges(*rows: tuple[str, str, str]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "child": [r[0] for r in rows],
            "parent": [r[1] for r in rows],
            "relation": [r[2] for r in rows],
        }
    )


def world(*countries: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    return (
        regions(("XX", "world"), *((c, "country") for c in countries)),
        edges(*((c, "XX", "default") for c in countries)),
    )


def prov(*rows: tuple[int, str, str]) -> list[ProvRecord]:
    return [ProvRecord(p, s, r, "observed") for p, s, r in rows]


def fill(
    tables: list[TableInput],
    records: list[ProvRecord],
    hierarchy: tuple[pd.DataFrame, pd.DataFrame],
) -> LoadedTables:
    return apply_fills(
        LoadedTables(tables, records),
        region=hierarchy[0],
        relation=hierarchy[1],
        relation_kinds=KINDS,
    )


def values(result: LoadedTables, name: str = "pop") -> dict[tuple[Any, ...], Any]:
    """``(id,)`` or ``(id, year)`` to the value (``None`` for NA)."""
    frame = next(t.frame for t in result.tables if t.schema.name == name)
    width = len(frame.columns) - 2
    return {
        tuple(row[:width]): (None if pd.isna(row[width]) else row[width])
        for row in frame.astype(object).itertuples(index=False, name=None)
    }


def origin(result: LoadedTables, name: str, key: tuple[Any, ...]) -> tuple[str, str, str]:
    """``(source_id, ref, method)`` of the row with ``key``."""
    frame = next(t.frame for t in result.tables if t.schema.name == name)
    width = len(key)
    for row in frame.astype(object).itertuples(index=False, name=None):
        if tuple(row[:width]) == key:
            record = next(r for r in result.prov if r.prov == row[-1])
            return record.source_id, record.ref, record.method
    raise AssertionError(f"no row {key}")


A1 = (1, "src-a", "2020-01-01")


# ---------------------------------------------------------------------- the policy


def test_simple_partition_fill() -> None:
    spec = schema()
    data = table(spec, [("A", 1, 1), ("B", 2, 1)])
    result = fill([data], prov(A1), world("A", "B"))
    assert values(result) == {("A",): 1, ("B",): 2, ("XX",): 3}
    assert origin(result, "pop", ("XX",)) == ("src-a", "2020-01-01", METHOD)
    assert origin(result, "pop", ("A",)) == ("src-a", "2020-01-01", "observed")
    assert [r.prov for r in result.prov] == [1, 2]
    assert result.prov[1] == ProvRecord(2, "src-a", "2020-01-01", METHOD)


def test_nothing_to_fill_returns_the_input() -> None:
    spec = schema(policy="none")
    data = table(spec, [("A", 1, 1), ("B", 2, 1)])
    loaded = LoadedTables([data], prov(A1))
    result = apply_fills(
        loaded, region=world("A", "B")[0], relation=world("A", "B")[1], relation_kinds=KINDS
    )
    assert result is loaded


def test_chained_fill_over_two_levels() -> None:
    spec = schema()
    data = table(spec, [("A1", 1, 1), ("A2", 2, 1), ("B1", 10, 1), ("C", 100, 1)])
    hierarchy = (
        regions(
            ("XX", "world"),
            ("A", "country"),
            ("B", "country"),
            ("C", "country"),
            ("A1", "subdivision"),
            ("A2", "subdivision"),
            ("B1", "subdivision"),
        ),
        edges(
            ("A", "XX", "default"),
            ("B", "XX", "default"),
            ("C", "XX", "default"),
            ("A1", "A", "default"),
            ("A2", "A", "default"),
            ("B1", "B", "default"),
        ),
    )
    result = fill([data], prov(A1), hierarchy)
    assert values(result) == {
        ("A1",): 1,
        ("A2",): 2,
        ("B1",): 10,
        ("C",): 100,
        ("A",): 3,
        ("B",): 10,
        ("XX",): 113,
    }
    assert origin(result, "pop", ("XX",)) == ("src-a", "2020-01-01", METHOD)


def test_a_na_child_and_a_child_without_a_row_block_the_fill() -> None:
    spec = schema()
    hierarchy = world("A", "B", "C")
    blocked_by_na = table(spec, [("A", 1, 1), ("B", None, 1), ("C", 3, 1)])
    assert values(fill([blocked_by_na], prov(A1), hierarchy)) == {
        ("A",): 1,
        ("B",): None,
        ("C",): 3,
    }
    blocked_by_absence = table(spec, [("A", 1, 1), ("C", 3, 1)])
    assert values(fill([blocked_by_absence], prov(A1), hierarchy)) == {("A",): 1, ("C",): 3}


def test_two_source_ref_groups_do_not_mix() -> None:
    spec = schema()
    hierarchy = world("A", "B")
    two_sources = table(spec, [("A", 1, 1), ("B", 2, 2)])
    records = prov(A1, (2, "src-b", "2020-01-01"))
    assert values(fill([two_sources], records, hierarchy)) == {("A",): 1, ("B",): 2}
    two_refs = table(spec, [("A", 1, 1), ("B", 2, 2)])
    records = prov(A1, (2, "src-a", "2021-01-01"))
    assert values(fill([two_refs], records, hierarchy)) == {("A",): 1, ("B",): 2}


def test_an_existing_parent_value_is_never_overwritten() -> None:
    spec = schema()
    data = table(spec, [("A", 1, 1), ("B", 2, 1), ("XX", 100, 2)])
    records = prov(A1, (2, "src-w", "2019-01-01"))
    result = fill([data], records, world("A", "B"))
    assert values(result) == {("A",): 1, ("B",): 2, ("XX",): 100}
    assert origin(result, "pop", ("XX",)) == ("src-w", "2019-01-01", "observed")
    assert result.prov == records
    assert result.tables[0].frame is not None


def test_a_parent_row_with_only_na_values_is_filled() -> None:
    spec = schema()
    data = table(spec, [("A", 1, 1), ("B", 2, 1), ("XX", None, 2)])
    records = prov(A1, (2, "src-w", "2019-01-01"))
    result = fill([data], records, world("A", "B"))
    assert values(result) == {("A",): 1, ("B",): 2, ("XX",): 3}
    assert origin(result, "pop", ("XX",)) == ("src-a", "2020-01-01", METHOD)


def test_a_relation_that_is_not_a_declared_partition_is_refused() -> None:
    hierarchy = world("A", "B")
    for policy, kinds in (
        ("sum_children(continent)", KINDS),
        ("sum_children(ghost)", KINDS),
    ):
        spec = schema(policy=policy)
        loaded = LoadedTables([table(spec, [("A", 1, 1), ("B", 2, 1)])], prov(A1))
        with pytest.raises(
            ValueError, match=r"needs a declared partition, found (overlay|undeclared)"
        ):
            apply_fills(loaded, region=hierarchy[0], relation=hierarchy[1], relation_kinds=kinds)


def test_children_not_valid_at_the_reference_date_are_not_required() -> None:
    spec = schema()
    data = table(spec, [("A", 1, 1), ("B", 2, 1)])
    hierarchy = (
        regions(
            ("XX", "world"),
            ("A", "country"),
            ("B", "country"),
            ("OLD", "country", None, "2020-01-01"),  # valid_to is exclusive: gone at R
            ("NEW", "country", "2020-01-02", None),
        ),
        edges(
            ("A", "XX", "default"),
            ("B", "XX", "default"),
            ("OLD", "XX", "default"),
            ("NEW", "XX", "default"),
        ),
    )
    assert values(fill([data], prov(A1), hierarchy))[("XX",)] == 3
    on_the_last_day = regions(
        ("XX", "world"), ("A", "country"), ("B", "country"), ("OLD", "country", None, "2020-01-02")
    )
    blocked = (
        on_the_last_day,
        edges(("A", "XX", "default"), ("B", "XX", "default"), ("OLD", "XX", "default")),
    )
    assert ("XX",) not in values(fill([data], prov(A1), blocked))


def test_a_ref_that_is_not_a_date_is_not_filled() -> None:
    spec = schema()
    data = table(spec, [("A", 1, 1), ("B", 2, 1)])
    result = fill([data], prov((1, "src-a", "latest")), world("A", "B"))
    assert values(result) == {("A",): 1, ("B",): 2}


# --------------------------------------------------------- territory and overlaps


CSHH_HIERARCHY = (
    regions(
        ("XX", "world"),
        ("CZ", "country"),
        ("SK", "country"),
        ("CSHH", "withdrawn_country"),
    ),
    edges(("CZ", "XX", "default"), ("SK", "XX", "default"), ("CSHH", "XX", "default")),
)
CSHH_ROWS = [("CSHH", 15, 1), ("CZ", 10, 1), ("SK", 5, 1)]
CSHH_PROV = prov((1, "src-a", "1990-01-01"))


def test_at42_withdrawn_country_is_skipped_by_default() -> None:
    data = table(schema(), CSHH_ROWS)
    result = fill([data], CSHH_PROV, CSHH_HIERARCHY)
    assert values(result)[("XX",)] == 15  # CZ + SK, never CSHH


def test_at42_as_reported_includes_the_withdrawn_country() -> None:
    data = table(schema(territory_basis="as_reported"), CSHH_ROWS)
    result = fill([data], CSHH_PROV, CSHH_HIERARCHY)
    assert values(result)[("XX",)] == 30  # CSHH + CZ + SK as reported


def test_a_skipped_withdrawn_country_without_a_value_does_not_block() -> None:
    data = table(schema(), [("CZ", 10, 1), ("SK", 5, 1)])
    assert values(fill([data], CSHH_PROV, CSHH_HIERARCHY))[("XX",)] == 15


OVERLAP_HIERARCHY = (
    regions(
        ("XX", "world"),
        ("RS", "country"),
        ("HU", "country"),
        ("XK", "country"),
        ("RS-KM", "subdivision"),
    ),
    edges(
        ("RS", "XX", "default"),
        ("HU", "XX", "default"),
        ("XK", "XX", "default"),
        ("RS-KM", "RS", "default"),
        ("XK", "RS-KM", "territorial_overlap"),
    ),
)
OVERLAP_ROWS = [("HU", 10, 1), ("RS", 7, 1), ("XK", 2, 1)]


def test_claimant_basis_counts_the_territory_once() -> None:
    data = table(schema(overlap_basis="claimant"), OVERLAP_ROWS)
    result = fill([data], prov(A1), OVERLAP_HIERARCHY)
    assert values(result)[("XX",)] == 17  # HU + RS, XK is inside RS


def test_listed_basis_skips_nothing() -> None:
    data = table(schema(overlap_basis="listed"), OVERLAP_ROWS)
    result = fill([data], prov(A1), OVERLAP_HIERARCHY)
    assert values(result)[("XX",)] == 19  # HU + RS + XK


def test_a_skipped_overlap_side_does_not_block_the_claimant_fill() -> None:
    data = table(schema(overlap_basis="claimant"), [("HU", 10, 1), ("RS", 7, 1)])
    assert values(fill([data], prov(A1), OVERLAP_HIERARCHY))[("XX",)] == 17


# --------------------------------------------------------------- historic and dtypes


def test_a_historic_table_is_filled_per_year() -> None:
    spec = schema(year=True)
    data = table(
        spec,
        [
            ("A", 2000, 1, 1),
            ("A", 2001, 10, 2),
            ("B", 2000, 2, 1),
            ("B", 2001, None, 2),  # blocks 2001 only
        ],
    )
    records = prov(A1, (2, "src-a", "2021-01-01"))
    result = fill([data], records, world("A", "B"))
    assert values(result) == {
        ("A", 2000): 1,
        ("A", 2001): 10,
        ("B", 2000): 2,
        ("B", 2001): None,
        ("XX", 2000): 3,
    }
    assert origin(result, "pop", ("XX", 2000)) == ("src-a", "2020-01-01", METHOD)


def test_int64_sums_stay_int64() -> None:
    spec = schema()
    data = table(spec, [("A", 2**40, 1), ("B", 2**40, 1)])
    frame = fill([data], prov(A1), world("A", "B")).tables[0].frame
    assert frame["pop"].dtype == pd.Int64Dtype()
    assert frame["id"].dtype == spec.column("id").pandas_dtype()
    assert frame["_prov"].dtype == pd.Int64Dtype()
    assert frame["pop"].tolist()[-1] == 2**41


def test_float64_sums_go_through_to_float64() -> None:
    spec = schema(dtype="Float64")
    data = table(spec, [("A", 0.1, 1), ("B", 0.2, 1)])
    frame = fill([data], prov(A1), world("A", "B")).tables[0].frame
    assert frame["pop"].dtype == pd.Float64Dtype()
    assert frame["pop"].tolist()[-1] == 0.1 + 0.2
    # to_float64 refuses the NaN of inf - inf instead of storing a silent NA
    broken = table(spec, [("A", float("inf"), 1), ("B", float("-inf"), 1)])
    with pytest.raises(ValueError, match="NaN"):
        fill([broken], prov(A1), world("A", "B"))


# ---------------------------------------------------------- provenance and purity


def test_prov_ids_continue_after_the_largest_and_are_deterministic() -> None:
    first = schema("a_pop")
    second = schema("b_pop", year=True)
    t1 = table(first, [("A", 1, 5), ("B", 2, 5)])
    t2 = table(second, [("A", 2000, 1, 9), ("B", 2000, 2, 9), ("A", 2001, 1, 5), ("B", 2001, 2, 5)])
    records = prov((5, "src-b", "2020-01-01"), (9, "src-a", "2010-01-01"))
    hierarchy = world("A", "B")
    result = fill([t1, t2], records, hierarchy)
    # a_pop is numbered first and src-b/2020 is shared with the 2001 rows of b_pop
    assert result.prov[2:] == [
        ProvRecord(10, "src-b", "2020-01-01", METHOD),
        ProvRecord(11, "src-a", "2010-01-01", METHOD),
    ]
    assert origin(result, "b_pop", ("XX", 2001)) == ("src-b", "2020-01-01", METHOD)
    assert origin(result, "b_pop", ("XX", 2000)) == ("src-a", "2010-01-01", METHOD)
    again = fill([t2, t1], records, hierarchy)
    assert again.prov == result.prov
    assert values(again, "a_pop") == values(result, "a_pop")


def test_the_input_is_not_mutated() -> None:
    spec = schema(year=True)
    data = table(spec, [("A", 2000, 1, 1), ("B", 2000, 2, 1)])
    before = data.frame.copy(deep=True)
    records = prov(A1)
    loaded = LoadedTables([data], records)
    hierarchy = world("A", "B")
    region_before, relation_before = hierarchy[0].copy(), hierarchy[1].copy()
    result = apply_fills(
        loaded, region=hierarchy[0], relation=hierarchy[1], relation_kinds=dict(KINDS)
    )
    assert result is not loaded
    assert len(result.tables[0].frame) == 3
    assert_frame_equal(data.frame, before)
    assert loaded.tables == [data] and loaded.prov == prov(A1) and records == prov(A1)
    assert_frame_equal(hierarchy[0], region_before)
    assert_frame_equal(hierarchy[1], relation_before)


# --------------------------------------------------------------------- end to end


def test_build_package_writes_the_filled_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    ignore = shutil.ignore_patterns("data.sqlite*", "__pycache__")
    shutil.copytree(
        TESTS_DIR / "fixtures" / "spine_minimal", tmp_path / "spine_minimal", ignore=ignore
    )
    project = tmp_path / "proj"
    shutil.copytree(TESTS_DIR / "fixtures" / "pkg_minimal", project, ignore=ignore)
    schema_file = project / "schema" / "items.schema.toml"
    schema_file.write_text('fill_policy = "sum_children(default)"\n' + schema_file.read_text())
    (project / "data" / "items.csv").write_text(
        "id,n,_prov\nXX-ITEM:A01,10,1\nXX-ITEM:A02,20,1\nXX-ITEM:A03,30,1\n"
    )
    output = build_package(project, output=tmp_path / "data.sqlite")
    with sqlite3.connect(output) as db:
        rows = db.execute(
            "SELECT i.id, i.n, p.source_id, p.ref, p.method FROM items i "
            "JOIN _mundi_prov p ON p.prov = i._prov ORDER BY i.id"
        ).fetchall()
    observed = ("minimal-manual", "2020-01-01", "observed")
    derived = ("minimal-manual", "2020-01-01", METHOD)
    assert rows == [
        ("BR", 60, *derived),
        ("BR-DF", 60, *derived),
        ("XX", 60, *derived),
        ("XX-ITEM:A01", 10, *observed),
        ("XX-ITEM:A02", 20, *observed),
        ("XX-ITEM:A03", 30, *observed),
    ]
    # the committed CSV keeps only the observed rows
    assert (project / "data" / "items.csv").read_text().count("\n") == 4
