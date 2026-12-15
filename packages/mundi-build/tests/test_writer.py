"""Tests for the SQLite writer and the ``_mundi_*`` metadata tables."""

import hashlib
import json
import math
import os
import sqlite3
import subprocess
import sys
import textwrap
from dataclasses import fields, replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from mundi_build import writer
from mundi_build.codec import CodecError, encode, write_table
from mundi_build.schema import (
    CODE_SYSTEMS_SCHEMA,
    RELATIONS_SCHEMA,
    ColumnSpec,
    FrameBins,
    SchemaError,
    TableSchema,
    string_dtype,
)
from mundi_build.sources import SourceEntry, source_record
from mundi_build.writer import (
    META_KEYS,
    SCHEMA_VERSION,
    SQLITE_NAMES,
    LoadedTables,
    NamespaceSpec,
    PackageMeta,
    ProvRecord,
    RelationSpec,
    TableInput,
    WriterError,
    build,
    load_tables,
    open_built,
    read_meta,
    sqlite_name,
)

TESTS_DIR = Path(__file__).parent
EPOCH = 1_700_000_000
EPOCH_ISO = "2023-11-14T22:13:20Z"

META = PackageMeta(
    package="mundi-data-test",
    provider="test",
    data_version="2026.11.0",
    built_against={"mundi-spine": "2026.11.0"},
    built_against_spine="2026.11.0",
    edge_hash=None,
)
SOURCES: list[dict[str, Any]] = [
    {
        "source_id": "src-a",
        "publisher": "Pub",
        "dataset": "Data",
        "revision": "r1",
        "url": "https://example.org/a.csv",
        "license": "CC BY 4.0",
        "attribution": "Pub, Data",
        "license_status": "attribution-required",
        "retrieved": "2026-01-02",
        "sha256": "ab" * 32,
        "encoding": "utf-8",
        "separator": ",",
        "quoting": "quoted",
    },
]
PROV = [
    ProvRecord(1, "src-a", "2020-01-01", "observed"),
    ProvRecord(2, "src-a", "2025-01-01", "derived:carry"),
]

COLUMNS = (
    ColumnSpec("id", "string", nullable=False),
    ColumnSpec("year", "Int64", nullable=False),
    ColumnSpec("big", "Int64", unit="persons"),
    ColumnSpec("ratio", "Float64", doc="A ratio."),
    ColumnSpec("flag", "boolean"),
    ColumnSpec("kind", "category", levels=("a", "b")),
    ColumnSpec("day", "date"),
    ColumnSpec("geom", "wkb"),
    ColumnSpec("name", "string"),
)
SCHEMA = TableSchema(
    "obs",
    ("id", "year"),
    COLUMNS,
    kind="frame",
    bins=FrameBins((0, 5), True, ("big", "ratio")),
    fill_policy="sum_children(default)",
    mixed_ref=True,
    overlap_basis="claimant",
    territory_basis="current",
)
KIND = SCHEMA.column("kind").pandas_dtype()
NS = NamespaceSpec(
    scope="BR",
    system="DTB",
    shape_class="digits",
    min_len=7,
    max_len=7,
    admin_level=2,
    region_type="municipality",
    authority="IBGE",
    owner="test",
    doc="Municipalities.",
)
NS_ROW = (
    "BR",
    "DTB",
    "digits",
    7,
    7,
    0,
    0,
    0,
    2,
    "municipality",
    "IBGE",
    None,
    "test",
    "Municipalities.",
)
REL = RelationSpec("default", "partition", "test", "Administrative tree.")
REL_ROW = ("default", "partition", "test", "Administrative tree.")


def make_frame(n: int = 3) -> pd.DataFrame:
    """A frame for ``SCHEMA`` with ``n`` unique rows, deliberately out of key order."""
    return pd.DataFrame(
        {
            "id": pd.Series([f"R{(i * 7919) % n:06d}" for i in range(n)], dtype=string_dtype()),
            "year": pd.Series([2020] * n, dtype="Int64"),
            "big": pd.Series([2**53 + i for i in range(n)], dtype="Int64"),
            "ratio": pd.Series([i / 3 for i in range(n)], dtype="Float64"),
            "flag": pd.Series([i % 2 == 0 for i in range(n)], dtype="boolean"),
            "kind": pd.Series([("a", "b")[i % 2] for i in range(n)], dtype=KIND),  # pyright: ignore[reportArgumentType]
            "day": pd.to_datetime(["2020-02-29"] * n).astype("datetime64[s]"),
            "geom": pd.Series([bytes([i % 256, 1, 2]) for i in range(n)], dtype=object),
            "name": pd.Series([f"n{i}" for i in range(n)], dtype=string_dtype()),
            "_prov": pd.Series([1 + i % 2 for i in range(n)], dtype="Int64"),
        }
    )


def kwargs(n: int = 3, **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "meta": META,
        "tables": [TableInput(SCHEMA, make_frame(n))],
        "sources": SOURCES,
        "prov": PROV,
        "namespaces": [NS],
        "relations": [REL],
        "refs": ["BR", "AR"],
        "source_date_epoch": EPOCH,
    }
    base.update(extra)
    return base


def count(path: Path) -> tuple[Any, ...]:
    with open_built(path) as con:
        return con.execute("select count(*) from obs").fetchone()


# ------------------------------------------------------------------ byte identity

CHILD = textwrap.dedent(
    """
    import datetime, sys, time
    from pathlib import Path
    sys.path.insert(0, {tests!r})
    import test_writer as t
    from mundi_build import writer

    out, epoch, clock, mode = Path(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
    n = int(sys.argv[5])

    time.time = lambda: clock
    time.time_ns = lambda: int(clock * 1e9)

    class FakeDT(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(clock, tz)

        @classmethod
        def utcnow(cls):
            return cls.fromtimestamp(clock)

        @classmethod
        def today(cls):
            return cls.fromtimestamp(clock)

    datetime.datetime = FakeDT
    if mode == "kill":
        orig = writer._insert_table

        def hook(con, table):
            orig(con, table)
            print("READY", flush=True)
            time.sleep(120)

        writer._insert_table = hook
    writer.build(out, **t.kwargs(n, source_date_epoch=epoch))
    """
).format(tests=str(TESTS_DIR))


def run_child(
    script: Path, out: Path, epoch: int, clock: float, mode: str = "build", n: int = 3
) -> subprocess.Popen[str]:
    args = [sys.executable, str(script), str(out), str(epoch), str(clock), mode, str(n)]
    return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


@pytest.fixture
def child_script(tmp_path: Path) -> Path:
    script = tmp_path / "child_build.py"
    script.write_text(CHILD)
    return script


def test_byte_identity_with_a_different_process_clock(tmp_path: Path, child_script: Path) -> None:
    a, b = tmp_path / "a" / "data.sqlite", tmp_path / "b" / "data.sqlite"
    for out, clock in ((a, 1.0e9), (b, 2.0e9)):
        proc = run_child(child_script, out, EPOCH, clock)
        _, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err
    assert a.read_bytes() == b.read_bytes()
    assert read_meta(a)["build_time"] == EPOCH_ISO


def test_other_epoch_changes_only_build_time(tmp_path: Path) -> None:
    a = build(tmp_path / "a.sqlite", **kwargs())
    b = build(tmp_path / "b.sqlite", **kwargs(source_date_epoch=EPOCH + 86400))
    meta_a, meta_b = read_meta(a), read_meta(b)
    assert meta_a.pop("build_time") != meta_b.pop("build_time")
    assert meta_a == meta_b
    dumps: list[list[str]] = []
    for path in (a, b):
        with open_built(path) as con:
            dumps.append([line for line in con.iterdump() if "build_time" not in line])
    assert dumps[0] == dumps[1]


def test_epoch_from_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    path = build(tmp_path / "e.sqlite", **kwargs(source_date_epoch=None))
    assert read_meta(path)["build_time"] == EPOCH_ISO


def test_missing_epoch_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    with pytest.raises(WriterError, match="SOURCE_DATE_EPOCH"):
        build(tmp_path / "e.sqlite", **kwargs(source_date_epoch=None))
    assert not (tmp_path / "e.sqlite").exists()
    assert leftovers(tmp_path / "e.sqlite") == []


# ------------------------------------------------------------------- killed build


def leftovers(out: Path) -> list[Path]:
    """Temporary files of builds of ``out`` (``<name>.<random>.tmp`` and journals)."""
    return sorted(out.parent.glob(out.name + ".*"))


def test_killed_build_leaves_published_file_intact(tmp_path: Path, child_script: Path) -> None:
    out = tmp_path / "pkg" / "data.sqlite"

    def kill_midway(epoch: int) -> None:
        proc = run_child(child_script, out, epoch, 5.0, mode="kill", n=3000)
        assert proc.stdout is not None and proc.stderr is not None
        ready = proc.stdout.readline().strip()
        if ready != "READY":
            proc.wait(timeout=60)
            pytest.fail(f"child did not reach the write phase: {proc.stderr.read()}")
        proc.kill()
        proc.wait(timeout=60)
        proc.stdout.close()
        proc.stderr.close()

    # first build, killed mid-write: nothing is published, the killed build's own
    # temporary file stays (documented: a SIGKILLed build cannot clean up)
    kill_midway(EPOCH)
    assert not out.exists()
    killed = leftovers(out)
    assert any(p.name.endswith(".tmp") for p in killed)

    # the next build publishes and does not touch a file it did not create
    build(out, **kwargs(50))
    first = out.read_bytes()
    assert set(killed) <= set(leftovers(out))
    assert [p for p in leftovers(out) if p not in killed] == []
    assert count(out) == (50,)

    # a rebuild killed mid-write: the published bytes stay those of the previous version
    kill_midway(EPOCH + 1)
    assert out.read_bytes() == first
    with open_built(out) as con:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert count(out) == (50,)

    build(out, **kwargs(60))
    assert count(out) == (60,)


RACE_CHILD = textwrap.dedent(
    """
    import os, sys, time
    from pathlib import Path
    sys.path.insert(0, {tests!r})
    import pandas as pd
    import test_writer as t
    from mundi_build import writer
    from mundi_build.writer import TableInput

    out, tag, n, stage, gate = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4], Path(sys.argv[5])

    def wait() -> None:
        print("waiting", flush=True)
        for _ in range(3000):
            if gate.exists():
                return
            time.sleep(0.02)
        raise SystemExit("gate never opened")

    if stage == "publish":
        real_fsync = writer._fsync
        writer._fsync = lambda p: (wait(), real_fsync(p))[1]  # between close and os.replace
    elif stage == "write":
        real_insert = writer._insert_table
        writer._insert_table = lambda con, table: (real_insert(con, table), wait())[0]

    frame = t.make_frame(n).assign(id=lambda d: tag + d["id"].str[1:])
    writer.build(out, **t.kwargs(tables=[TableInput(t.SCHEMA, frame)]))
    print("done", flush=True)
    """
).format(tests=str(TESTS_DIR))


def test_concurrent_builds_of_one_output_each_publish_a_complete_file(tmp_path: Path) -> None:
    """Build A is closed and about to publish while build B is still writing.

    With a shared ``.tmp`` name, B would unlink A's file and A would publish B's
    half-written inode (the Breaker's a04c scenario).
    """
    script = tmp_path / "race_child.py"
    script.write_text(RACE_CHILD)
    out = tmp_path / "pkg" / "data.sqlite"
    gate_a, gate_b = tmp_path / "gate_a", tmp_path / "gate_b"

    def start(tag: str, n: int, stage: str, gate: Path) -> subprocess.Popen[str]:
        args = [sys.executable, str(script), str(out), tag, str(n), stage, str(gate)]
        return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    a = start("A", 10, "publish", gate_a)
    assert a.stdout is not None
    assert a.stdout.readline().strip() == "waiting"  # A has closed its file
    b = start("B", 2000, "write", gate_b)
    assert b.stdout is not None
    assert b.stdout.readline().strip() == "waiting"  # B has written its rows
    gate_a.touch()
    _, err_a = a.communicate(timeout=120)
    assert a.returncode == 0, err_a
    gate_b.touch()
    _, err_b = b.communicate(timeout=120)
    assert b.returncode == 0, err_b

    # last publish wins: B's complete build
    assert count(out) == (2000,)
    with open_built(out) as con:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert con.execute("select count(*) from sqlite_stat1 where tbl = 'obs'").fetchone() == (1,)
        assert con.execute("select count(*) from obs where id like 'B%'").fetchone() == (2000,)
    assert leftovers(out) == []


def test_build_never_removes_a_file_it_did_not_create(tmp_path: Path) -> None:
    out = tmp_path / "data.sqlite"
    foreign = [out.with_name("data.sqlite.tmp"), out.with_name("data.sqlite.abc.tmp")]
    for path in foreign:
        path.write_bytes(b"someone else")
    with pytest.raises(WriterError):
        build(out, **kwargs(tables=[TableInput(SCHEMA, make_frame().assign(_prov=99))]))
    build(out, **kwargs())
    assert all(p.read_bytes() == b"someone else" for p in foreign)


def test_failed_build_leaves_published_file_and_no_tmp(tmp_path: Path) -> None:
    out = build(tmp_path / "data.sqlite", **kwargs())
    before = out.read_bytes()
    bad = make_frame().assign(_prov=pd.Series([1, 1, 99], dtype="Int64"))
    with pytest.raises(WriterError):
        build(out, **kwargs(tables=[TableInput(SCHEMA, bad)]))
    assert out.read_bytes() == before
    assert leftovers(out) == []


# --------------------------------------------------------------------- inode test


def test_in_place_rewrite_breaks_an_immutable_reader(tmp_path: Path) -> None:
    """Negative control (raw sqlite3, not the writer): why the writer never rewrites."""
    path = tmp_path / "live.sqlite"
    w = sqlite3.connect(path)
    w.execute("create table region(id text primary key, name text)")
    old_rows = [(f"BR-{i:07}", "x" * 50) for i in range(20000)]
    w.executemany("insert into region values(?,?)", old_rows)
    w.commit()
    w.close()
    reader = sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)
    assert reader.execute("select count(*) from region").fetchone() == (20000,)

    w = sqlite3.connect(path, isolation_level=None)
    w.execute("delete from region where id < 'BR-0010000'")
    w.execute("vacuum")
    w.execute("begin")
    new_rows = [(f"AR-{i:07}", "y" * 80) for i in range(30000)]
    w.executemany("insert into region values(?,?)", new_rows)
    w.execute("commit")
    w.close()
    expected = {
        "select count(*) from region": (40000,),
        "select name from region where id='BR-0015000'": ("x" * 50,),
        "select count(*) from region where id like 'AR-%'": (30000,),
    }
    fresh = sqlite3.connect(path)
    for query, answer in expected.items():
        assert fresh.execute(query).fetchone() == answer
    broken = 0
    for query, answer in expected.items():
        try:
            if reader.execute(query).fetchone() != answer:
                broken += 1
        except sqlite3.DatabaseError:
            broken += 1
    assert broken > 0, "the in-place rewrite should give stale answers or 'malformed'"


def test_rebuild_changes_the_inode_and_old_readers_stay_consistent(tmp_path: Path) -> None:
    out = build(tmp_path / "data.sqlite", **kwargs(500))
    inode = out.stat().st_ino
    old = open_built(out)
    assert old.execute("select count(*) from obs").fetchone() == (500,)

    build(out, **kwargs(900, source_date_epoch=EPOCH + 1))
    assert out.stat().st_ino != inode
    assert old.execute("select count(*) from obs").fetchone() == (500,)
    assert old.execute("pragma integrity_check").fetchone() == ("ok",)
    assert old.execute(
        "select build_time from (select value as build_time from _mundi_meta"
        " where key = 'build_time')"
    ).fetchone() == (EPOCH_ISO,)
    assert read_meta(out)["build_time"] != EPOCH_ISO
    assert count(out) == (900,)
    old.close()


# --------------------------------------------------------------- metadata tables


def test_meta_keys_and_values(tmp_path: Path) -> None:
    root = tmp_path / "in"
    (root / "sub").mkdir(parents=True)
    (root / "z.csv").write_bytes(b"zz")
    (root / "sub" / "a.csv").write_bytes(b"abc\n")
    path = build(
        tmp_path / "data.sqlite",
        **kwargs(
            inputs=[root / "z.csv", root / "sub" / "a.csv"],
            input_root=root,
            meta=PackageMeta("p", "prov", "2026.11.0", {"x": "1"}, None, "ff" * 8),
        ),
    )
    meta = read_meta(path)
    assert list(meta) == sorted(
        [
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
        ]
    )
    assert meta["schema_version"] == SCHEMA_VERSION == 1
    assert meta["built_against"] == {"x": "1"}
    assert meta["built_against_spine"] is None
    assert meta["edge_hash"] == "ff" * 8
    inputs = meta["inputs"]
    assert inputs == [
        {"path": "sub/a.csv", "size": 4, "sha256": hashlib.sha256(b"abc\n").hexdigest()},
        {"path": "z.csv", "size": 2, "sha256": hashlib.sha256(b"zz").hexdigest()},
    ]
    assert str(meta["writer"]).startswith("mundi-build ")
    assert meta["build_time"] == EPOCH_ISO
    with open_built(path) as con:
        raw = dict(con.execute("select key, value from _mundi_meta").fetchall())
    assert raw["built_against_spine"] is None
    assert raw["schema_version"] == "1"


def test_columns_sources_prov_and_friends(tmp_path: Path) -> None:
    dropped = pd.DataFrame(
        {"source_id": ["src-a"], "row": [4], "reason": ["no id"], "raw": ["x,y"]}
    )
    path = build(tmp_path / "data.sqlite", **kwargs(dropped=dropped))
    with open_built(path) as con:
        rows = con.execute(
            "select table_name, column_name, dtype, nullable, kind, universe, unit, doc, levels,"
            " fill_policy, mixed_source, mixed_ref, overlap_basis, territory_basis, bins"
            " from _mundi_columns order by rowid"
        ).fetchall()
        assert sorted(r[1] for r in rows) == sorted(c.name for c in COLUMNS)
        by_name = {r[1]: r for r in rows}
        assert by_name["id"][3] == 0 and by_name["big"][3] == 1
        assert by_name["big"][6] == "persons" and by_name["ratio"][7] == "A ratio."
        assert json.loads(by_name["kind"][8]) == ["a", "b"] and by_name["id"][8] is None
        bins = '{"columns":["big","ratio"],"edges":[0,5],"open_last":true}'
        for row in rows:
            assert row[0] == "obs" and row[4] == "frame" and row[5] == "region"
            assert row[9:] == ("sum_children(default)", 0, 1, "claimant", "current", bins)
        src = con.execute("select * from _mundi_sources").fetchall()
        assert src == [tuple(SOURCES[0].values())]
        assert con.execute("select * from _mundi_prov order by prov").fetchall() == [
            (1, "src-a", "2020-01-01", "observed"),
            (2, "src-a", "2025-01-01", "derived:carry"),
        ]
        assert con.execute("select * from _mundi_namespaces").fetchall() == [NS_ROW]
        assert con.execute("select * from _mundi_relations").fetchall() == [REL_ROW]
        assert con.execute("select id from _mundi_refs order by id").fetchall() == [
            ("AR",),
            ("BR",),
        ]
        assert con.execute("select * from _mundi_dropped").fetchall() == [
            ("src-a", 4, "no id", "x,y")
        ]
        assert con.execute("pragma foreign_key_check").fetchall() == []
        assert con.execute("pragma journal_mode").fetchone() == ("delete",)
        assert con.execute("select count(*) from sqlite_stat1").fetchone()[0] > 0
        ddl = con.execute("select sql from sqlite_master where name='obs'").fetchone()[0]
        assert "WITHOUT ROWID" in ddl and "REFERENCES _mundi_prov(prov)" in ddl
        ids = [r[0] for r in con.execute("select id from obs")]
        assert ids == sorted(ids)
        info = con.execute("pragma table_info(obs)").fetchall()
        assert [r[1] for r in info] == [c.name for c in COLUMNS] + ["_prov"]


def test_empty_optional_tables_still_exist(tmp_path: Path) -> None:
    path = build(
        tmp_path / "data.sqlite",
        meta=META,
        tables=[],
        sources=[],
        prov=[],
        source_date_epoch=EPOCH,
    )
    with open_built(path) as con:
        names = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        assert {
            "_mundi_meta",
            "_mundi_columns",
            "_mundi_sources",
            "_mundi_prov",
            "_mundi_namespaces",
            "_mundi_relations",
            "_mundi_refs",
            "_mundi_dropped",
        } <= names
        assert con.execute("select count(*) from _mundi_dropped").fetchone() == (0,)


# ------------------------------------------------- namespaces, relations, sqlite names


def ns(**changes: Any) -> NamespaceSpec:
    return replace(NS, **changes)


def test_namespace_prefix_is_derived() -> None:
    assert NS.prefix == "BR-DTB:"


HEAD_ONLY = ns(
    scope="XX",
    system="CONTINENT",
    shape_class=None,
    min_len=None,
    max_len=None,
    head_only=True,
    typed_head=True,
    admin_level=None,
)
ALIAS_ONLY = ns(system="SUS", alias_only=True, region_type=None)


def test_valid_namespace_rows_are_written(tmp_path: Path) -> None:
    namespaces = [NS, HEAD_ONLY, ALIAS_ONLY, ns(system="X", source="IBGE table 6579")]
    path = build(tmp_path / "d.sqlite", **kwargs(namespaces=namespaces))
    with open_built(path) as con:
        rows = con.execute("select * from _mundi_namespaces").fetchall()
    assert [r[:2] for r in rows] == [
        ("BR", "DTB"),
        ("BR", "SUS"),
        ("BR", "X"),
        ("XX", "CONTINENT"),
    ]
    assert rows[0] == NS_ROW
    assert rows[1][2:5] == ("digits", 7, 7) and rows[1][5] == 1 and rows[1][9] is None
    assert rows[2][11] == "IBGE table 6579"
    assert rows[3][2:5] == (None, None, None) and rows[3][6:8] == (1, 1)


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"min_len": 8}, "min_len 8 is above max_len 7"),
        ({"min_len": 0}, "at least 1"),
        ({"system": ""}, "empty system"),
        ({"scope": ""}, "empty scope"),
        ({"shape_class": None}, "required unless head_only"),
        ({"min_len": None}, "required unless head_only"),
        ({"max_len": None}, "required unless head_only"),
        ({"shape_class": "hex"}, "shape_class must be one of"),
        ({"head_only": True}, "null if head_only"),
        ({"alias_only": True}, "null if alias_only"),
        ({"region_type": None}, "region_type is required"),
    ],
)
def test_bad_namespace_rows_fail(tmp_path: Path, changes: dict[str, Any], match: str) -> None:
    with pytest.raises(WriterError, match=match):
        build(tmp_path / "d.sqlite", **kwargs(namespaces=[ns(**changes)]))
    assert not (tmp_path / "d.sqlite").exists()


def test_duplicate_namespaces_fail(tmp_path: Path) -> None:
    with pytest.raises(WriterError, match="duplicate namespaces"):
        build(tmp_path / "d.sqlite", **kwargs(namespaces=[NS, ns(doc="again")]))
    other_scope = ns(scope="AR")
    build(tmp_path / "d.sqlite", **kwargs(namespaces=[NS, other_scope]))


def test_relation_rows(tmp_path: Path) -> None:
    relations = [
        RelationSpec("m49", "partition", "t", "d"),
        RelationSpec("sov", "overlay", "t", "d"),
    ]
    path = build(tmp_path / "d.sqlite", **kwargs(relations=relations))
    with open_built(path) as con:
        assert con.execute("select * from _mundi_relations").fetchall() == [
            ("m49", "partition", "t", "d"),
            ("sov", "overlay", "t", "d"),
        ]


@pytest.mark.parametrize(
    ("relation", "match"),
    [
        (RelationSpec("x", "weird", "t", "d"), "kind must be"),
        (RelationSpec("Default", "partition", "t", "d"), "must match"),
        (RelationSpec("1a", "partition", "t", "d"), "must match"),
        (RelationSpec("a-b", "partition", "t", "d"), "must match"),
    ],
)
def test_bad_relation_rows_fail(tmp_path: Path, relation: RelationSpec, match: str) -> None:
    with pytest.raises(WriterError, match=match):
        build(tmp_path / "d.sqlite", **kwargs(relations=[relation]))


def test_duplicate_relations_fail(tmp_path: Path) -> None:
    with pytest.raises(WriterError, match="duplicate relation"):
        build(tmp_path / "d.sqlite", **kwargs(relations=[REL, REL]))


def test_sqlite_names_map() -> None:
    assert SQLITE_NAMES == {
        "relation": "region_m2m",
        "aliases": "_mundi_aliases",
        "territorial_overlaps": "_mundi_territorial_overlaps",
        "edge_changes": "_mundi_edge_changes",
        "reserved_tags": "_mundi_reserved_tags",
    }
    assert sqlite_name("relation") == "region_m2m"
    assert sqlite_name("aliases") == "_mundi_aliases"
    assert sqlite_name("region") == "region"
    assert sqlite_name("region_m2m") == "region_m2m"
    assert len(set(SQLITE_NAMES.values())) == len(SQLITE_NAMES)


def simple_table(name: str) -> TableInput:
    schema = TableSchema(name, ("id",), (ColumnSpec("id", "string", nullable=False),))
    frame = pd.DataFrame(
        {"id": pd.Series(["a"], dtype=string_dtype()), "_prov": pd.Series([1], dtype="Int64")}
    )
    return TableInput(schema, frame)


def test_tables_are_stored_under_their_sqlite_names(tmp_path: Path) -> None:
    committed = ["relation", "aliases", "territorial_overlaps", "edge_changes", "reserved_tags"]
    tables = [simple_table(n) for n in [*committed, "region"]]
    path = build(tmp_path / "d.sqlite", **kwargs(tables=tables))
    with open_built(path) as con:
        names = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        stored = {r[0] for r in con.execute("select distinct table_name from _mundi_columns")}
        assert con.execute("select id, _prov from region_m2m").fetchall() == [("a", 1)]
    expected = {sqlite_name(n) for n in [*committed, "region"]}
    assert expected <= names and stored == expected
    assert not names & {"relation", "aliases", "territorial_overlaps", "edge_changes"}


def test_colliding_sqlite_names_fail(tmp_path: Path) -> None:
    tables = [simple_table("relation"), simple_table("region_m2m")]
    with pytest.raises(WriterError, match="one SQLite table name"):
        build(tmp_path / "d.sqlite", **kwargs(tables=tables))


@pytest.mark.parametrize("name", ["code_systems", "relations"])
def test_builtin_tables_cannot_be_passed_as_data_tables(tmp_path: Path, name: str) -> None:
    with pytest.raises(WriterError, match="built in"):
        build(tmp_path / "d.sqlite", **kwargs(tables=[simple_table(name)]))


def test_schema_version_stays_1() -> None:
    assert SCHEMA_VERSION == 1


# --------------------------------------------------------------- dtype round trip


def test_dtype_round_trip(tmp_path: Path) -> None:
    frame = pd.DataFrame(
        {
            "id": pd.Series(["b", "a", "c"], dtype=string_dtype()),
            "year": pd.Series([2021, 2020, 2022], dtype="Int64"),
            "big": pd.Series([2**63 - 1, 2**53 + 1, None], dtype="Int64"),
            "ratio": pd.Series([None, 1.5, float("inf")], dtype="Float64"),
            "flag": pd.Series([True, False, None], dtype="boolean"),
            "kind": pd.Series(["b", None, "a"], dtype=KIND),  # pyright: ignore[reportArgumentType]
            "day": pd.Series(np.array(["2020-02-29", "NaT", "0999-01-05"], dtype="datetime64[s]")),
            "geom": pd.Series([b"\x01\x00\xff", None, b""], dtype=object),
            "name": pd.Series([None, "ç", "x"], dtype=string_dtype()),
            "_prov": pd.Series([1, 2, 1], dtype="Int64"),
        }
    )
    path = build(tmp_path / "d.sqlite", **kwargs(tables=[TableInput(SCHEMA, frame)]))
    with open_built(path) as con:
        rows = con.execute(
            "select id, year, big, typeof(big), ratio, typeof(ratio), flag, typeof(flag),"
            " kind, day, typeof(day), geom, typeof(geom), name, typeof(name), _prov from obs"
        ).fetchall()
    # primary key order: (a, 2020), (b, 2021), (c, 2022); the bytes come back as bytes
    # and every NA as NULL.
    assert rows == [
        ("a", 2020, 2**53 + 1, "integer", 1.5, "real", 0, "integer")
        + (None, None, "null", None, "null", "ç", "text", 2),
        ("b", 2021, 2**63 - 1, "integer", None, "null", 1, "integer")
        + ("b", "2020-02-29", "text", b"\x01\x00\xff", "blob", None, "null", 1),
        ("c", 2022, None, "null", float("inf"), "real", None, "null")
        + ("a", "0999-01-05", "text", b"", "blob", "x", "text", 1),
    ]


def test_na_is_null_and_nan_is_refused(tmp_path: Path) -> None:
    # SQLite turns a bound NaN into NULL, so NA and NaN would be indistinguishable.
    # The writer refuses NaN instead of silently turning it into NA.
    values = np.array([1.0, np.nan, 0.0])
    nan_array = pd.arrays.FloatingArray(values, np.array([False, False, True]))
    nan = make_frame().assign(ratio=pd.Series(nan_array))
    assert nan["ratio"].isna().tolist() == [False, False, True]  # NaN is a value, NA is not
    with pytest.raises(WriterError, match="NaN"):
        build(tmp_path / "d.sqlite", **kwargs(tables=[TableInput(SCHEMA, nan)]))
    assert not (tmp_path / "d.sqlite").exists()
    na = make_frame().assign(ratio=pd.Series([1.0, None, 2.0], dtype="Float64"))
    path = build(tmp_path / "ok.sqlite", **kwargs(tables=[TableInput(SCHEMA, na)]))
    with open_built(path) as con:
        assert con.execute("select count(*) from obs where ratio is null").fetchone() == (1,)


# ------------------------------------------------------------------ string rules

BAD_STRINGS = [
    ("", "empty"),
    ("Sa\u0303o", "NFC"),
    ("a\x00b", "control character"),
    ("a\tb", "control character"),
    ("a\x7fb", "control character"),
    ("a\x85b", "control character"),
    ("a\ud800b", "UTF-8"),
]


@pytest.mark.parametrize(("value", "match"), BAD_STRINGS)
def test_string_values_the_codec_refuses_are_refused_by_the_writer(
    tmp_path: Path, value: str, match: str
) -> None:
    schema = TableSchema(
        "t", ("id",), (ColumnSpec("id", "string", nullable=False), ColumnSpec("s", "string"))
    )
    frame = pd.DataFrame(
        {
            "id": pd.Series(["a", "b"], dtype=string_dtype()),
            "s": pd.Series(["ok", value], dtype=string_dtype()),
            "_prov": pd.Series([1, 1], dtype="Int64"),
        }
    )
    with pytest.raises(CodecError):
        encode(frame, schema)
    with pytest.raises(WriterError, match=match):
        build(tmp_path / "d.sqlite", **kwargs(tables=[TableInput(schema, frame)]))
    assert not (tmp_path / "d.sqlite").exists()


def test_the_writer_keeps_na_and_ordinary_strings(tmp_path: Path) -> None:
    schema = TableSchema("t", ("id",), (ColumnSpec("id", "string", nullable=False),
                                        ColumnSpec("s", "string")))  # fmt: skip
    frame = pd.DataFrame(
        {
            "id": pd.Series(["a", "b", "c"], dtype=string_dtype()),
            "s": pd.Series(["São", None, "a\nb"], dtype=string_dtype()),
            "_prov": pd.Series([1, 1, 1], dtype="Int64"),
        }
    )
    path = build(tmp_path / "d.sqlite", **kwargs(tables=[TableInput(schema, frame)]))
    with open_built(path) as con:
        assert con.execute("select s from t order by id").fetchall() == [
            ("São",),
            (None,),
            ("a\nb",),
        ]


# --------------------------------------------------------------------- sources


def source(**changes: Any) -> dict[str, Any]:
    row = dict(SOURCES[0])
    for key, value in changes.items():
        if value is _DROP:
            del row[key]
        else:
            row[key] = value
    return row


_DROP = object()


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"licence_status": "open"}, "unknown keys"),
        ({"license_status": "free-for-all"}, "license_status"),
        ({"license_status": _DROP}, "license_status"),
        ({"attribution": None}, "attribution"),
        ({"attribution": ""}, "attribution"),
        ({"attribution": _DROP}, "attribution"),
        *[({k: _DROP}, k) for k in ("source_id", "url", "license", "retrieved", "sha256")],
        *[({k: ""}, k) for k in ("source_id", "url", "license", "retrieved", "sha256")],
        ({"url": None}, "url"),
        ({"publisher": 3}, "publisher"),
    ],
)
def test_bad_sources_fail(tmp_path: Path, changes: dict[str, Any], match: str) -> None:
    with pytest.raises(WriterError, match=match):
        build(tmp_path / "d.sqlite", **kwargs(sources=[source(**changes)]))
    assert not (tmp_path / "d.sqlite").exists()


@pytest.mark.parametrize("status", ["open", "restricted-risk"])
def test_attribution_is_optional_unless_required(tmp_path: Path, status: str) -> None:
    row = source(license_status=status, attribution=None)
    path = build(tmp_path / "d.sqlite", **kwargs(sources=[row]))
    with open_built(path) as con:
        got = con.execute("select license_status, attribution from _mundi_sources").fetchall()
    assert got == [(status, None)]


def test_minimal_source_with_only_the_required_fields(tmp_path: Path) -> None:
    keys = ("source_id", "url", "license", "license_status", "retrieved", "sha256")
    row = {k: SOURCES[0][k] for k in keys} | {"license_status": "open"}
    build(tmp_path / "d.sqlite", **kwargs(sources=[row]))


@pytest.mark.parametrize(
    ("status", "attribution"),
    [("open", None), ("attribution-required", "Pub"), ("restricted-risk", None)],
)
def test_source_record_output_passes_unchanged(
    tmp_path: Path, status: str, attribution: str | None
) -> None:
    entry = SourceEntry(
        name="src-a",
        url="https://example.org/a.csv",
        sha256="ab" * 32,
        license="CC BY 4.0",
        kind="http",
        retrieved="2026-01-02",
        license_status=status,
        attribution=attribution,
    )
    record = source_record(entry)
    path = build(tmp_path / "d.sqlite", **kwargs(sources=[record], prov=[], tables=[]))
    with open_built(path) as con:
        row = con.execute("select source_id, license_status, attribution from _mundi_sources")
        assert row.fetchall() == [("src-a", status, attribution)]


# ------------------------------------------------------------------ failing builds


def test_unknown_prov_fails(tmp_path: Path) -> None:
    frame = make_frame().assign(_prov=pd.Series([1, 2, 3], dtype="Int64"))
    with pytest.raises(WriterError, match=r"_prov values \[3\]"):
        build(tmp_path / "d.sqlite", **kwargs(tables=[TableInput(SCHEMA, frame)]))
    assert not (tmp_path / "d.sqlite").exists()


def test_duplicate_primary_key_fails(tmp_path: Path) -> None:
    frame = make_frame()
    frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    with pytest.raises(WriterError, match="duplicate primary key"):
        build(tmp_path / "d.sqlite", **kwargs(tables=[TableInput(SCHEMA, frame)]))
    assert not (tmp_path / "d.sqlite").exists()


def test_wrong_dtype_columns_and_nulls_fail(tmp_path: Path) -> None:
    out = tmp_path / "d.sqlite"
    frame = make_frame().astype({"big": "Float64"})
    with pytest.raises(WriterError, match="dtype"):
        build(out, **kwargs(tables=[TableInput(SCHEMA, frame)]))
    frame = make_frame().drop(columns="_prov")
    with pytest.raises(WriterError, match="columns"):
        build(out, **kwargs(tables=[TableInput(SCHEMA, frame)]))
    frame = make_frame().assign(year=pd.Series([2020, None, 2022], dtype="Int64"))
    with pytest.raises(WriterError, match="non-nullable"):
        build(out, **kwargs(tables=[TableInput(SCHEMA, frame)]))


def test_bad_prov_records_fail(tmp_path: Path) -> None:
    with pytest.raises(WriterError, match="unknown source_id"):
        build(
            tmp_path / "d.sqlite", **kwargs(prov=[ProvRecord(1, "nope", "2020-01-01", "observed")])
        )
    with pytest.raises(WriterError, match="invalid method"):
        build(
            tmp_path / "d.sqlite", **kwargs(prov=[ProvRecord(1, "src-a", "2020-01-01", "guessed")])
        )


# ------------------------------------------------------------------ load_tables


def write_pop(tmp_path: Path, *, with_prov: bool = True) -> None:
    (tmp_path / "pop.schema.toml").write_text(
        'primary_key = ["id"]\n[[columns]]\nname = "id"\ndtype = "string"\nnullable = false\n'
        '[[columns]]\nname = "n"\ndtype = "Int64"\n'
    )
    (tmp_path / "pop.csv").write_text("id,n,_prov\nb,2,2\na,\\N,1\n")
    if with_prov:
        (tmp_path / "_prov.csv").write_text(
            "prov,source_id,ref,method\n2,src-a,2025-01-01,derived:carry\n1,src-a,2020-01-01,observed\n"
        )


def test_load_tables_reads_schema_csv_and_prov(tmp_path: Path) -> None:
    write_pop(tmp_path)
    loaded = load_tables(tmp_path, tmp_path)
    assert isinstance(loaded, LoadedTables)
    (table,) = loaded.tables
    assert table.schema.name == "pop"
    assert table.frame["id"].tolist() == ["a", "b"]
    assert table.frame["n"].isna().tolist() == [True, False]
    assert table.frame["_prov"].tolist() == [1, 2]
    assert loaded.prov == PROV
    path = build(
        tmp_path / "out" / "data.sqlite",
        meta=META,
        tables=loaded.tables,
        prov=loaded.prov,
        sources=SOURCES,
        source_date_epoch=EPOCH,
    )
    with open_built(path) as con:
        assert con.execute("select id, n, _prov from pop order by id").fetchall() == [
            ("a", None, 1),
            ("b", 2, 2),
        ]


def write_keyed(tmp_path: Path, name: str, key: str, *, universe: str | None = None) -> None:
    universe_line = "" if universe is None else f'universe = "{universe}"\n'
    (tmp_path / f"{name}.schema.toml").write_text(
        f"primary_key = [{key}]\n{universe_line}"
        '[[columns]]\nname = "id"\ndtype = "string"\nnullable = false\n'
        '[[columns]]\nname = "year"\ndtype = "Int64"\nnullable = false\n'
        '[[columns]]\nname = "n"\ndtype = "Int64"\n'
    )


def test_load_tables_refuses_a_series_table_without_a_universe(tmp_path: Path) -> None:
    write_keyed(tmp_path, "pop", '"id", "year"')
    with pytest.raises(SchemaError, match='pop.*keyed by.*universe = "historic"'):
        load_tables(tmp_path, tmp_path)


def test_load_tables_refuses_a_historic_table_with_another_key(tmp_path: Path) -> None:
    write_keyed(tmp_path, "pop", '"id", "year", "n"', universe="historic")
    with pytest.raises(SchemaError, match="keyed by exactly"):
        load_tables(tmp_path, tmp_path)


def test_load_tables_accepts_the_two_keys_and_the_identity_tables(tmp_path: Path) -> None:
    write_keyed(tmp_path, "series", '"id", "year"', universe="historic")
    write_keyed(tmp_path, "relation", '"id", "year"')  # identity tables keep their own keys
    (tmp_path / "_prov.csv").write_text("prov,source_id,ref,method\n")
    (tmp_path / "series.csv").write_text("id,year,n,_prov\n")
    (tmp_path / "relation.csv").write_text("id,year,n,_prov\n")
    assert [t.schema.name for t in load_tables(tmp_path, tmp_path).tables] == ["relation", "series"]


def test_load_tables_requires_prov_csv(tmp_path: Path) -> None:
    write_pop(tmp_path, with_prov=False)
    with pytest.raises(WriterError, match="_prov.csv"):
        load_tables(tmp_path, tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    assert load_tables(empty, empty) == LoadedTables([], [], [], [])


def registry_files(directory: Path) -> None:
    """Write ``code_systems.csv`` and ``relations.csv`` through the codec."""
    s = string_dtype()
    systems = pd.DataFrame(
        {
            "scope": pd.array(["XX", "BR", "BR"], dtype=s),
            "system": pd.array(["CONTINENT", "SUS", "DTB"], dtype=s),
            "shape_class": pd.Categorical(
                [None, "upper", "digits"], CODE_SYSTEMS_SCHEMA.column("shape_class").levels
            ),
            "min_len": pd.array([None, 2, 7], dtype="Int64"),
            "max_len": pd.array([None, 4, 7], dtype="Int64"),
            "alias_only": pd.array([False, True, False], dtype="boolean"),
            "typed_head": pd.array([True, False, False], dtype="boolean"),
            "head_only": pd.array([True, False, False], dtype="boolean"),
            "admin_level": pd.array([None, None, 2], dtype="Int64"),
            "region_type": pd.array(["continent", None, "municipality"], dtype=s),
            "authority": pd.array(["UN", "DATASUS", "IBGE"], dtype=s),
            "source": pd.array([None, None, "IBGE table"], dtype=s),
            "owner": pd.array(["spine", "susterr", "dtb"], dtype=s),
            "doc": pd.array(["Continents.", "SUS codes.", "Municipalities."], dtype=s),
        }
    )
    relations = pd.DataFrame(
        {
            "relation": pd.array(["sovereignty", "default"], dtype=s),
            "kind": pd.Categorical(
                ["overlay", "partition"], RELATIONS_SCHEMA.column("kind").levels
            ),
            "owner": pd.array(["spine", "spine"], dtype=s),
            "doc": pd.array(["Dual identities.", "Administrative tree."], dtype=s),
        }
    )
    write_table(systems, CODE_SYSTEMS_SCHEMA, directory)
    write_table(relations, RELATIONS_SCHEMA, directory)


def test_load_tables_reads_the_registries(tmp_path: Path) -> None:
    write_pop(tmp_path)
    registry_files(tmp_path)
    loaded = load_tables(tmp_path, tmp_path)
    assert [(n.scope, n.system) for n in loaded.namespaces] == [
        ("BR", "DTB"),
        ("BR", "SUS"),
        ("XX", "CONTINENT"),
    ]
    dtb, sus, continent = loaded.namespaces
    assert dtb == replace(NS, source="IBGE table", owner="dtb")
    assert type(dtb.min_len) is int and type(dtb.alias_only) is bool
    assert sus.alias_only and sus.region_type is None and sus.source is None
    assert continent.head_only and continent.typed_head and continent.shape_class is None
    assert loaded.relations == [
        RelationSpec("default", "partition", "spine", "Administrative tree."),
        RelationSpec("sovereignty", "overlay", "spine", "Dual identities."),
    ]


def test_registries_round_trip_through_build(tmp_path: Path) -> None:
    write_pop(tmp_path)
    registry_files(tmp_path)
    loaded = load_tables(tmp_path, tmp_path)
    path = build(
        tmp_path / "out" / "data.sqlite",
        meta=META,
        sources=SOURCES,
        source_date_epoch=EPOCH,
        **{f.name: getattr(loaded, f.name) for f in fields(loaded)},
    )
    with open_built(path) as con:
        assert con.execute("select * from _mundi_namespaces order by scope, system").fetchall() == [
            (
                "BR",
                "DTB",
                "digits",
                7,
                7,
                0,
                0,
                0,
                2,
                "municipality",
                "IBGE",
                "IBGE table",
                "dtb",
                "Municipalities.",
            ),
            (
                "BR",
                "SUS",
                "upper",
                2,
                4,
                1,
                0,
                0,
                None,
                None,
                "DATASUS",
                None,
                "susterr",
                "SUS codes.",
            ),
            (
                "XX",
                "CONTINENT",
                None,
                None,
                None,
                0,
                1,
                1,
                None,
                "continent",
                "UN",
                None,
                "spine",
                "Continents.",
            ),
        ]
        assert con.execute("select * from _mundi_relations order by relation").fetchall() == [
            ("default", "partition", "spine", "Administrative tree."),
            ("sovereignty", "overlay", "spine", "Dual identities."),
        ]


def test_registries_are_optional_and_need_no_prov(tmp_path: Path) -> None:
    assert load_tables(tmp_path, tmp_path) == LoadedTables([], [], [], [])
    registry_files(tmp_path)
    loaded = load_tables(tmp_path, tmp_path)
    assert loaded.tables == [] and loaded.prov == []
    assert len(loaded.namespaces) == 3 and len(loaded.relations) == 2
    (tmp_path / "relations.csv").unlink()
    assert load_tables(tmp_path, tmp_path).relations == []
    assert len(load_tables(tmp_path, tmp_path).namespaces) == 3


def test_package_schema_named_code_systems_is_refused(tmp_path: Path) -> None:
    (tmp_path / "code_systems.schema.toml").write_text(
        'primary_key = ["id"]\n[[columns]]\nname = "id"\ndtype = "string"\n'
    )
    with pytest.raises(SchemaError, match="built-in"):
        load_tables(tmp_path, tmp_path)


def test_registry_csv_with_a_bad_row_fails_at_build(tmp_path: Path) -> None:
    registry_files(tmp_path)
    loaded = load_tables(tmp_path, tmp_path)
    bad = [replace(n, min_len=9) if n.system == "DTB" else n for n in loaded.namespaces]
    with pytest.raises(WriterError, match="min_len 9 is above max_len 7"):
        build(
            tmp_path / "d.sqlite",
            meta=META,
            tables=[],
            sources=[],
            prov=[],
            namespaces=bad,
            source_date_epoch=EPOCH,
        )


# --------------------------------------------------------- identifiers and failures


def test_sqlite_names_are_compared_case_insensitively(tmp_path: Path) -> None:
    # `relation` is stored as `region_m2m`; a table whose name only differs in case
    # must be refused by build() itself (the schema refuses upper-case names, so the
    # schema object is altered after construction).
    clash = simple_table("region_m2m")
    object.__setattr__(clash.schema, "name", "Region_M2M")
    with pytest.raises(WriterError, match="one SQLite table name"):
        build(tmp_path / "d.sqlite", **kwargs(tables=[simple_table("relation"), clash]))


def test_unusable_target_directory_is_a_writer_error(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(WriterError, match=r"cannot build .*file.*data\.sqlite"):
        build(blocker / "data.sqlite", **kwargs())


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions")
def test_read_only_target_directory_is_a_writer_error(tmp_path: Path) -> None:
    target = tmp_path / "ro"
    target.mkdir()
    target.chmod(0o500)
    try:
        with pytest.raises(WriterError, match="cannot build"):
            build(target / "data.sqlite", **kwargs())
    finally:
        target.chmod(0o700)


def test_sqlite_and_os_errors_while_writing_are_writer_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "data.sqlite"

    def broken(*args: Any, **kw: Any) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(writer, "_write", broken)
    with pytest.raises(WriterError, match=r"cannot build .*data\.sqlite: disk I/O error"):
        build(out, **kwargs())
    monkeypatch.undo()

    def full(path: Path) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(writer, "_fsync", full)
    with pytest.raises(WriterError, match="No space left"):
        build(out, **kwargs())
    assert not out.exists()
    assert leftovers(out) == []


# ------------------------------------------------------------------ input order


def test_bytes_do_not_depend_on_the_order_of_tables_and_dropped_rows(tmp_path: Path) -> None:
    tables = [simple_table(n) for n in ("zeta", "alpha", "relation", "mid")]
    dropped = pd.DataFrame(
        {
            "source_id": ["src-a", None, "src-a", "src-a", "src-a"],
            "row": [3, 1, 2, 2, None],
            "reason": ["r", "r", "b", "a", "r"],
            "raw": ["x", None, "y", "z", "w"],
        }
    )
    forward = build(tmp_path / "f.sqlite", **kwargs(tables=tables, dropped=dropped))
    backward = build(
        tmp_path / "b.sqlite",
        **kwargs(tables=tables[::-1], dropped=dropped.iloc[::-1].reset_index(drop=True)),
    )
    assert forward.read_bytes() == backward.read_bytes()
    with open_built(forward) as con:
        got = con.execute("select * from _mundi_dropped order by rowid").fetchall()
    assert got == [
        (None, 1, "r", None),
        ("src-a", None, "r", "w"),
        ("src-a", 2, "a", "z"),
        ("src-a", 2, "b", "y"),
        ("src-a", 3, "r", "x"),
    ]


def test_negative_zero_is_stored_as_positive_zero(tmp_path: Path) -> None:
    frame = make_frame().assign(ratio=pd.Series([-0.0, 0.0, -1.5], dtype="Float64"))
    path = build(tmp_path / "d.sqlite", **kwargs(tables=[TableInput(SCHEMA, frame)]))
    with open_built(path) as con:
        got = [r[0] for r in con.execute("select ratio from obs order by id")]
    assert sorted(got) == [-1.5, 0.0, 0.0]
    assert all(math.copysign(1.0, v) == 1.0 for v in got if v == 0.0)
    prepared = writer._to_sql("obs", SCHEMA.column("ratio"), pd.Series(frame["ratio"]))  # pyright: ignore[reportPrivateUsage]
    assert [math.copysign(1.0, v) for v in prepared] == [1.0, 1.0, -1.0]


def test_spine_version_is_written_only_for_the_mundi_provider(tmp_path: Path) -> None:
    spine = PackageMeta("mundi-spine", "mundi", "2026.11.3", {}, None, None)
    path = build(tmp_path / "spine.sqlite", **kwargs(meta=spine))
    meta = read_meta(path)
    assert meta["spine_version"] == meta["data_version"] == "2026.11.3"
    assert meta["provider"] == "mundi"
    assert set(meta) == {*META_KEYS, "spine_version"}
    other = build(tmp_path / "other.sqlite", **kwargs())
    assert "spine_version" not in read_meta(other)
    assert set(read_meta(other)) == set(META_KEYS)


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"sha256": "AB" * 32}, "sha256"),
        ({"sha256": "ab" * 31}, "sha256"),
        ({"retrieved": "2026-13-45"}, "retrieved"),
        ({"retrieved": "yesterday"}, "retrieved"),
        ({"quoting": "minimal"}, "quoting"),
        ({"encoding": "utf-16"}, "encoding"),
        ({"separator": "|"}, "separator"),
        ({"url": "https://www.ibge.gov.br/x.csv"}, "ibge"),
    ],
)
def test_build_applies_the_load_sources_rules(
    tmp_path: Path, changes: dict[str, Any], match: str
) -> None:
    with pytest.raises(WriterError, match=match):
        build(tmp_path / "d.sqlite", **kwargs(sources=[source(**changes)]))


def test_nullable_meta_keys_are_sql_null_and_the_string_null_round_trips(tmp_path: Path) -> None:
    meta = PackageMeta("p", "prov", "2026.11.0", {}, None, None)
    path = build(tmp_path / "a.sqlite", **kwargs(meta=meta))
    with open_built(path) as con:
        nulls = con.execute("select key from _mundi_meta where value is null order by 1").fetchall()
    assert nulls == [("built_against_spine",), ("edge_hash",)]
    meta = PackageMeta("p", "prov", "2026.11.0", {}, "null", "null")
    literal = read_meta(build(tmp_path / "b.sqlite", **kwargs(meta=meta)))
    assert literal["built_against_spine"] == "null"
    assert literal["edge_hash"] == "null"


def test_relative_and_symlinked_input_paths_are_resolved(tmp_path: Path) -> None:
    root = tmp_path / "pkg"
    (root / "data").mkdir(parents=True)
    (root / "data" / "obs.csv").write_bytes(b"abc")
    link = tmp_path / "pkglink"
    link.symlink_to(root)
    expected = [{"path": "data/obs.csv", "size": 3, "sha256": hashlib.sha256(b"abc").hexdigest()}]
    for index, (inputs, input_root) in enumerate(
        [
            ([Path("data/obs.csv")], root),
            ([root / "data" / "obs.csv"], link),
            ([link / "data" / "obs.csv"], root),
        ]
    ):
        out = build(tmp_path / f"o{index}.sqlite", **kwargs(inputs=inputs, input_root=input_root))
        assert read_meta(out)["inputs"] == expected
    with pytest.raises(WriterError, match="not inside input_root"):
        build(tmp_path / "x.sqlite", **kwargs(inputs=[Path("../x.csv")], input_root=root))


def test_prov_triples_are_unique_and_refs_are_iso_dates(tmp_path: Path) -> None:
    twin = [*PROV, ProvRecord(3, "src-a", "2020-01-01", "observed")]
    with pytest.raises(WriterError, match="repeats"):
        build(tmp_path / "d.sqlite", **kwargs(prov=twin))
    for ref in ("last tuesday", "2020", "20200101", "2020-13-01", "2020-1-1"):
        with pytest.raises(WriterError, match="ref"):
            build(tmp_path / "d.sqlite", **kwargs(prov=[ProvRecord(1, "src-a", ref, "observed")]))


# ------------------------------------------------------------------------ indexes

INDEXED = replace(SCHEMA, name="relation", indexes=(("kind", "name"), ("flag",)))


def index_rows(path: Path) -> list[tuple[str, str, str]]:
    with open_built(path) as con:
        return con.execute(
            "SELECT name, tbl_name, sql FROM sqlite_master WHERE type = 'index' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()


def test_indexes_are_created_with_deterministic_names(tmp_path: Path) -> None:
    out = build(tmp_path / "a.sqlite", **kwargs(tables=[TableInput(INDEXED, make_frame())]))
    assert [(name, table) for name, table, _ in index_rows(out)] == [
        ("ix_region_m2m_flag", "region_m2m"),
        ("ix_region_m2m_kind_name", "region_m2m"),
    ]
    assert writer.index_name(INDEXED, ("kind", "name")) == "ix_region_m2m_kind_name"


def test_no_indexes_without_the_key(tmp_path: Path) -> None:
    out = build(tmp_path / "a.sqlite", **kwargs())
    assert index_rows(out) == []


def test_an_index_is_used_by_the_planner(tmp_path: Path) -> None:
    out = build(tmp_path / "a.sqlite", **kwargs(10, tables=[TableInput(INDEXED, make_frame(10))]))
    with open_built(out) as con:
        plan = con.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM region_m2m WHERE kind = 'a' AND name = 'n1'"
        ).fetchall()
    assert any("ix_region_m2m_kind_name" in str(row) for row in plan)


def test_indexed_builds_are_byte_identical(tmp_path: Path) -> None:
    tables = [TableInput(INDEXED, make_frame(50))]
    one = build(tmp_path / "one.sqlite", **kwargs(tables=tables))
    two = build(tmp_path / "two.sqlite", **kwargs(tables=tables))
    assert one.read_bytes() == two.read_bytes()
