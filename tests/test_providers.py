"""Tests for provider discovery, the snapshot connection policy and the import checks."""

from __future__ import annotations

import os
import signal
import sqlite3
import subprocess
import sys
import threading
import warnings
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mundi import _providers
from mundi.errors import (
    AmbiguousRegion,
    LegacyIdError,
    MundiStaleDataWarning,
    ProviderDisabled,
    ProviderNotInstalled,
    RegionLookupError,
    UnknownRegion,
    UntypedSegmentError,
)
from tests.fixtures.providers import (
    make_provider,
    make_spine,
    patch_meta,
    value_table,
)

ROOT = Path(__file__).resolve().parents[1]
SPINE_VERSION = "2026.11.0"
HAS_FORK = hasattr(os, "fork")

Use = Callable[..., None]


@pytest.fixture(autouse=True)
def registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[Use]:
    """Start each test with no registry; ``use(name=path, ...)`` installs one."""
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry(None)

    def use(**paths: Path) -> None:
        _providers._set_registry(paths)

    yield use
    _providers._set_registry(None)


def by_name() -> dict[str, _providers.ProviderInfo]:
    return {info.provider: info for info in _providers.providers()}


def reason(name: str) -> str | None:
    return by_name()[name].disabled_reason


def spine(tmp_path: Path, **kwargs: Any) -> Path:
    kwargs.setdefault("region_ids", ["AR", "BR"])
    return make_spine(tmp_path, version=SPINE_VERSION, **kwargs)


def package(tmp_path: Path, name: str, **kwargs: Any) -> Path:
    kwargs.setdefault("data_version", "2026.11.0")
    kwargs.setdefault("built_against_spine", SPINE_VERSION)
    return make_provider(tmp_path, name, **kwargs)


def run_python(code: str, tmp_path: Path, **env: str) -> subprocess.CompletedProcess[str]:
    """Run ``code`` in a fresh interpreter that can import ``mundi`` from this checkout."""
    path = os.pathsep.join(p for p in (str(ROOT), os.environ.get("PYTHONPATH", "")) if p)
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        check=False,
        text=True,
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": path, **env},
        timeout=60,
    )


# ----------------------------------------------------------------------- errors


def test_error_classes() -> None:
    for cls in (UnknownRegion, AmbiguousRegion, UntypedSegmentError, ProviderNotInstalled):
        assert issubclass(cls, RegionLookupError)
    assert issubclass(LegacyIdError, RegionLookupError)
    assert issubclass(RegionLookupError, LookupError)
    assert AmbiguousRegion("x", ["B", "A"]).candidates == ["A", "B"]
    assert ProviderNotInstalled("x", "mundi-data-ibge").distribution == "mundi-data-ibge"
    err = ProviderDisabled("wpp", "unsupported")
    assert (err.provider, err.reason) == ("wpp", "unsupported")


# --------------------------------------------------------------------- discovery


def test_two_providers_are_discovered_and_queried(tmp_path: Path, registry: Use) -> None:
    registry(
        mundi=spine(tmp_path),
        a=package(tmp_path, "a", tables=[value_table("t", {"X": 7})], refs=["BR"]),
        b=package(tmp_path, "b", tables=[value_table("t", {"X": 9})], namespaces=["BR-B"]),
    )
    info = by_name()
    assert list(info) == ["a", "b", "mundi"]
    assert all(i.disabled_reason is None and not i.stale for i in info.values())
    assert info["a"].distribution == "mundi-data-a"
    assert info["a"].data_version == "2026.11.0"
    assert info["a"].schema_version == 1
    assert info["a"].built_against_spine == SPINE_VERSION
    assert info["mundi"].built_against_spine is None
    assert info["mundi"].distribution == "mundi-spine"
    assert info["a"].path == tmp_path / "a" / "data.sqlite"
    (lic,) = info["a"].licenses
    assert lic == ("a-src", "CC BY 4.0", "Test publisher, a dataset", "attribution-required")
    assert _providers.query("a", "SELECT value FROM t WHERE id = ?", ["X"]) == [(7,)]
    assert _providers.query("b", "SELECT value FROM t WHERE id = ?", ["X"]) == [(9,)]
    assert _providers.query("mundi", "SELECT id FROM region ORDER BY id") == [("AR",), ("BR",)]


def test_environment_variable_replaces_discovery(
    tmp_path: Path, registry: Use, monkeypatch: pytest.MonkeyPatch
) -> None:
    one = package(tmp_path, "one", built_against_spine=None)
    two = package(tmp_path, "two", built_against_spine=None)
    monkeypatch.setenv(
        _providers.ENV_PROVIDERS_PATH, os.pathsep.join([f"one={one}", f"two={two}", "oops"])
    )
    info = by_name()
    assert list(info) == ["one", "oops", "two"]
    assert info["one"].disabled_reason is None and info["two"].disabled_reason is None
    assert "malformed" in str(info["oops"].disabled_reason)


def test_entry_point_discovery_reads_the_package_resources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, registry: Use
) -> None:
    site = tmp_path / "site"
    pkg = site / "fake_data_pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    built = make_provider(tmp_path, "fake", data_version="2026.11.0")
    os.replace(built, pkg / "data.sqlite")
    monkeypatch.syspath_prepend(str(site))
    ep = SimpleNamespace(name="fake", value="fake_data_pkg", dist=SimpleNamespace(name="mundi-x"))
    monkeypatch.setattr(_providers, "_entry_points", lambda: [ep])
    info = by_name()["fake"]
    assert info.disabled_reason is None
    assert info.distribution == "mundi-x"
    assert info.path == pkg / "data.sqlite"


def test_zip_install_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, registry: Use
) -> None:
    import zipfile

    archive = tmp_path / "pkg.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("zipped/data.sqlite", b"not read")
    ep = SimpleNamespace(name="zipped", value="zipped", dist=SimpleNamespace(name="mundi-zipped"))
    monkeypatch.setattr(_providers, "_entry_points", lambda: [ep])
    monkeypatch.setattr(
        _providers.resources, "files", lambda _name: zipfile.Path(archive, "zipped/")
    )
    info = by_name()["zipped"]
    assert info.disabled_reason is not None and "zip install" in info.disabled_reason
    assert info.distribution == "mundi-zipped"
    with pytest.raises(ProviderDisabled, match="zip install"):
        _providers.query("zipped", "SELECT 1")


def test_missing_entry_point_package_is_disabled(
    monkeypatch: pytest.MonkeyPatch, registry: Use
) -> None:
    ep = SimpleNamespace(name="ghost", value="no_such_pkg_xyz", dist=None)
    monkeypatch.setattr(_providers, "_entry_points", lambda: [ep])
    info = by_name()["ghost"]
    assert info.disabled_reason is not None and "no_such_pkg_xyz" in info.disabled_reason


def test_import_never_fails_with_a_corrupt_provider(tmp_path: Path) -> None:
    corrupt = tmp_path / "data.sqlite"
    corrupt.write_bytes(b"this is not a database" * 100)
    env = {_providers.ENV_PROVIDERS_PATH: f"bad={corrupt}"}
    done = run_python("import mundi, mundi._providers; print('imported')", tmp_path, **env)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "imported"
    code = "import mundi._providers as p; i,=p.providers(); print(i.provider, i.disabled_reason)"
    used = run_python(code, tmp_path, **env)
    assert used.returncode == 0, used.stderr
    assert used.stdout.startswith("bad cannot read")


def test_missing_file_is_disabled(tmp_path: Path, registry: Use) -> None:
    registry(gone=tmp_path / "nope.sqlite")
    assert "cannot read" in str(reason("gone"))


# ------------------------------------------------------------------ import checks


def test_unknown_schema_version_disables_only_that_provider(tmp_path: Path, registry: Use) -> None:
    future = package(tmp_path, "future")
    patch_meta(future, schema_version="2")
    registry(mundi=spine(tmp_path), future=future, ok=package(tmp_path, "ok"))
    info = by_name()
    assert "schema_version" in str(info["future"].disabled_reason)
    assert info["future"].schema_version == 2
    assert info["ok"].disabled_reason is None
    assert info["mundi"].disabled_reason is None
    with pytest.raises(ProviderDisabled) as excinfo:
        _providers.query("future", "SELECT 1")
    assert excinfo.value.provider == "future"
    assert excinfo.value.reason == info["future"].disabled_reason
    assert _providers.query("mundi", "SELECT count(*) FROM region") == [(2,)]
    with pytest.raises(ProviderNotInstalled):
        _providers.query("nobody", "SELECT 1")


def test_disabled_provider_is_left_out_of_snapshot_id(tmp_path: Path, registry: Use) -> None:
    bad = package(tmp_path, "bad")
    patch_meta(bad, schema_version="9")
    spine_path = spine(tmp_path)
    registry(mundi=spine_path, bad=bad)
    with_bad = _providers.snapshot_id()
    registry(mundi=spine_path)
    assert _providers.snapshot_id() == with_bad


def test_overlapping_namespaces_disable_both_providers(tmp_path: Path, registry: Use) -> None:
    registry(
        mundi=spine(tmp_path),
        a=package(tmp_path, "a", namespaces=["BR-MUN", "BR-A"]),
        b=package(tmp_path, "b", namespaces=["BR-MUN"]),
        c=package(tmp_path, "c", namespaces=["BR-MUN6"]),
    )
    info = by_name()
    assert "BR-MUN" in str(info["a"].disabled_reason)
    assert "BR-MUN" in str(info["b"].disabled_reason)
    assert info["c"].disabled_reason is None
    assert info["mundi"].disabled_reason is None


def test_namespace_overlap_with_the_spine_disables_only_the_package(
    tmp_path: Path, registry: Use
) -> None:
    registry(mundi=spine(tmp_path), a=package(tmp_path, "a", namespaces=["XX-M49"]))
    info = by_name()
    assert "XX-M49" in str(info["a"].disabled_reason)
    assert info["mundi"].disabled_reason is None


def test_reserved_tag_disables_the_declaring_provider(tmp_path: Path, registry: Use) -> None:
    registry(
        mundi=spine(tmp_path, reserved_tags=["SUS"]),
        a=package(tmp_path, "a", namespaces=["BR-SUS"]),
        b=package(tmp_path, "b", namespaces=["BR-MUN"]),
    )
    info = by_name()
    assert "SUS" in str(info["a"].disabled_reason)
    assert info["b"].disabled_reason is None


def test_alias_clash_between_packages_disables_both(tmp_path: Path, registry: Use) -> None:
    registry(
        mundi=spine(tmp_path, aliases=[("US-PR", "iso3166_2_dual", "BR")]),
        a=package(
            tmp_path, "a", aliases=[("X1", "alternate_code", "BR"), ("only-a", "legacy_0x", "BR")]
        ),
        b=package(tmp_path, "b", aliases=[("X1", "alternate_code", "AR")]),
        c=package(tmp_path, "c", aliases=[("Name", "common_name", "BR")]),
        d=package(tmp_path, "d", aliases=[("Name", "common_name", "AR")]),
    )
    info = by_name()
    assert "'X1'" in str(info["a"].disabled_reason)
    assert "'X1'" in str(info["b"].disabled_reason)
    assert info["c"].disabled_reason is None and info["d"].disabled_reason is None
    assert info["mundi"].disabled_reason is None


def test_alias_clash_with_the_spine_never_disables_the_spine(tmp_path: Path, registry: Use) -> None:
    registry(
        mundi=spine(tmp_path, aliases=[("US-PR", "iso3166_2_dual", "BR")]),
        a=package(tmp_path, "a", aliases=[("US-PR", "former_code", "AR")]),
        b=package(tmp_path, "b", aliases=[("fine", "former_code", "AR")]),
    )
    info = by_name()
    assert "'US-PR'" in str(info["a"].disabled_reason)
    assert "mundi" in str(info["a"].disabled_reason)
    assert info["b"].disabled_reason is None
    assert info["mundi"].disabled_reason is None


def test_one_provider_may_repeat_a_former_code(tmp_path: Path, registry: Use) -> None:
    registry(
        mundi=spine(tmp_path),
        a=package(
            tmp_path,
            "a",
            aliases=[("OLD", "former_code", "BR"), ("OLD", "former_code", "AR")],
        ),
    )
    assert reason("a") is None


def test_spine_missing_disables_packages_built_against_it(tmp_path: Path, registry: Use) -> None:
    registry(
        a=package(tmp_path, "a"),
        free=package(tmp_path, "free", built_against_spine=None),
    )
    info = by_name()
    assert info["a"].disabled_reason == "spine not installed"
    assert info["free"].disabled_reason is None


@pytest.mark.parametrize(
    ("built", "installed", "enabled"),
    [
        ("2026.11.0", "2026.11.0", True),
        ("2026.11.0", "2026.12.0", True),
        ("2026.9.0", "2026.10.0", True),
        ("2026.10.0", "2026.9.0", False),
        ("2026.11.1", "2026.11.0", False),
        ("2026.11.0", "2026.11.0a1", False),
        ("2026.11.0a0", "2026.11.0a1", True),
        ("2026.11.0rc1", "2026.11.0b2", False),
        ("2026.11.0", "2027.1.0", True),
        ("2026.11", "2026.11.0", True),
    ],
)
def test_spine_version_compare_is_numeric(
    tmp_path: Path, registry: Use, built: str, installed: str, enabled: bool
) -> None:
    registry(
        mundi=make_spine(tmp_path, version=installed, region_ids=["BR"]),
        a=package(tmp_path, "a", built_against_spine=built),
    )
    got = reason("a")
    if enabled:
        assert got is None
    else:
        assert got is not None and "spine" in got and built in got


def test_unparseable_spine_version_disables_the_package(tmp_path: Path, registry: Use) -> None:
    registry(
        mundi=make_spine(tmp_path, version="2026.11.0", region_ids=["BR"]),
        a=package(tmp_path, "a", built_against_spine="not-a-version"),
    )
    assert "not-a-version" in str(reason("a"))


def test_unresolved_refs_disable_the_provider(tmp_path: Path, registry: Use) -> None:
    registry(
        mundi=spine(tmp_path),
        ok=package(tmp_path, "ok", refs=["AR", "BR"]),
        bad=package(tmp_path, "bad", refs=["BR", "ZZ", "YY"]),
    )
    info = by_name()
    assert info["ok"].disabled_reason is None
    assert "YY, ZZ" in str(info["bad"].disabled_reason)


def test_refs_resolve_in_a_declared_dependency_only(tmp_path: Path, registry: Use) -> None:
    registry(
        mundi=spine(tmp_path),
        base=package(tmp_path, "base", region_ids=["BR-MUN:1"]),
        child=package(
            tmp_path,
            "child",
            refs=["BR", "BR-MUN:1"],
            built_against={"mundi-data-base": "2026.11.0"},
        ),
        stranger=package(tmp_path, "stranger", refs=["BR-MUN:1"]),
    )
    info = by_name()
    assert info["child"].disabled_reason is None
    assert "BR-MUN:1" in str(info["stranger"].disabled_reason)


def test_refs_of_a_disabled_dependency_do_not_resolve(tmp_path: Path, registry: Use) -> None:
    base = package(tmp_path, "base", region_ids=["BR-MUN:1"])
    patch_meta(base, schema_version="3")
    registry(
        mundi=spine(tmp_path),
        base=base,
        child=package(
            tmp_path, "child", refs=["BR-MUN:1"], built_against={"mundi-data-base": "2026.11.0"}
        ),
    )
    assert "BR-MUN:1" in str(reason("child"))


def test_provider_id_must_match_the_file(tmp_path: Path, registry: Use) -> None:
    registry(other=package(tmp_path, "real", built_against_spine=None))
    assert "real" in str(reason("other"))


# ------------------------------------------------------ snapshot, staleness, close


def test_replaced_file_keeps_old_answers_and_reports_stale(tmp_path: Path, registry: Use) -> None:
    path = package(tmp_path, "a", built_against_spine=None, tables=[value_table("t", {"X": 5})])
    registry(mundi=spine(tmp_path), a=path)
    parent_id = _providers.snapshot_id()
    env_value = os.pathsep.join([f"mundi={tmp_path / 'mundi' / 'data.sqlite'}", f"a={path}"])
    fresh = run_python(
        "import mundi._providers as p; print(p.snapshot_id())",
        tmp_path,
        **{_providers.ENV_PROVIDERS_PATH: env_value},
    )
    assert fresh.stdout.strip() == parent_id, fresh.stderr
    assert not by_name()["a"].stale

    old_inode = path.stat().st_ino
    package(
        tmp_path,
        "a",
        data_version="2026.11.1",
        built_against_spine=None,
        tables=[value_table("t", {"X": 6})],
    )
    assert path.stat().st_ino != old_inode
    assert _providers.query("a", "SELECT value FROM t") == [(5,)]
    info = by_name()["a"]
    assert info.stale and info.data_version == "2026.11.0"
    assert not by_name()["mundi"].stale
    assert _providers.snapshot_id() == parent_id

    other = run_python(
        "import mundi._providers as p; print(p.snapshot_id())",
        tmp_path,
        **{_providers.ENV_PROVIDERS_PATH: env_value},
    )
    assert other.returncode == 0, other.stderr
    assert other.stdout.strip() != parent_id

    _providers.close()
    assert _providers.query("a", "SELECT value FROM t") == [(6,)]
    assert not by_name()["a"].stale
    assert _providers.snapshot_id() == other.stdout.strip()


def test_removed_file_is_stale(tmp_path: Path, registry: Use) -> None:
    path = package(tmp_path, "a", built_against_spine=None)
    registry(a=path)
    assert not by_name()["a"].stale
    path.unlink()
    assert by_name()["a"].stale
    assert _providers.query("a", "SELECT count(*) FROM _mundi_meta")[0][0] > 0


def test_close_releases_connections_and_allows_a_new_snapshot(
    tmp_path: Path, registry: Use
) -> None:
    registry(a=package(tmp_path, "a", built_against_spine=None, tables=[value_table()]))
    snap = _providers._get_snapshot()
    con = snap["a"].con
    assert con is not None
    _providers.close()
    assert snap["a"].con is None
    with pytest.raises(sqlite3.ProgrammingError):
        con.execute("SELECT 1")
    assert _providers.query("a", "SELECT count(*) FROM t") == [(2,)]
    assert _providers._get_snapshot() is not snap


def test_snapshot_is_taken_lazily_and_once(tmp_path: Path, registry: Use) -> None:
    registry(a=package(tmp_path, "a", built_against_spine=None))
    assert _providers._snapshot is None
    first = _providers._get_snapshot()
    assert _providers._get_snapshot() is first


def test_connection_is_read_only_and_shared(tmp_path: Path, registry: Use) -> None:
    registry(a=package(tmp_path, "a", built_against_spine=None, tables=[value_table()]))
    with pytest.raises(sqlite3.OperationalError):
        _providers.query("a", "DELETE FROM t")
    assert _providers._get_snapshot()["a"].con is _providers._get_snapshot()["a"].con


# --------------------------------------------------------------------- threading


def test_thread_pool_queries_one_provider(tmp_path: Path, registry: Use) -> None:
    values = {f"R{i:03d}": i for i in range(200)}
    registry(a=package(tmp_path, "a", built_against_spine=None, tables=[value_table("t", values)]))

    def work(seed: int) -> list[int]:
        out: list[int] = []
        for i in range(150):
            key = f"R{(seed * 31 + i * 7) % 200:03d}"
            (row,) = _providers.query("a", "SELECT value FROM t WHERE id = ?", [key])
            out.append(row[0] - int(key[1:]))
        return out

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(work, range(8)))
    assert all(v == 0 for r in results for v in r)


def test_first_use_from_many_threads_takes_one_snapshot(tmp_path: Path, registry: Use) -> None:
    registry(a=package(tmp_path, "a", built_against_spine=None))
    barrier = threading.Barrier(8)

    def grab(_: int) -> int:
        barrier.wait()
        return id(_providers._get_snapshot())

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert len(set(pool.map(grab, range(8)))) == 1


def test_other_thread_without_check_same_thread_raises(tmp_path: Path) -> None:
    """Negative control (S4): a plain connection cannot be used from another thread."""
    path = package(tmp_path, "a", built_against_spine=None)
    uri = f"{path.resolve().as_uri()}?mode=ro&immutable=1"
    plain = sqlite3.connect(uri, uri=True)
    shared = sqlite3.connect(uri, uri=True, check_same_thread=False)
    outcome: dict[str, object] = {}

    def use(name: str, con: sqlite3.Connection) -> None:
        try:
            outcome[name] = con.execute("SELECT count(*) FROM _mundi_meta").fetchone()
        except sqlite3.ProgrammingError as exc:
            outcome[name] = exc

    for name, con in (("plain", plain), ("shared", shared)):
        thread = threading.Thread(target=use, args=(name, con))
        thread.start()
        thread.join()
    plain.close()
    shared.close()
    assert isinstance(outcome["plain"], sqlite3.ProgrammingError)
    assert isinstance(outcome["shared"], tuple)


# --------------------------------------------------------------------------- fork


@pytest.mark.skipif(not HAS_FORK, reason="needs os.fork")
def test_forked_child_does_not_inherit_a_held_lock(tmp_path: Path, registry: Use) -> None:
    registry(
        a=package(tmp_path, "a", built_against_spine=None, tables=[value_table("t", {"X": 3})])
    )
    parent_snapshot = _providers._get_snapshot()
    parent_lock = parent_snapshot["a"].lock
    held, release = threading.Event(), threading.Event()

    def hold() -> None:
        with parent_lock:
            held.set()
            release.wait(30)

    holder = threading.Thread(target=hold)
    holder.start()
    assert held.wait(10)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            pid = os.fork()
        if pid == 0:
            code = 3
            try:
                signal.alarm(20)
                if _providers._snapshot is not None:
                    code = 4
                else:
                    snap = _providers._get_snapshot()
                    child_lock = snap["a"].lock
                    ok = child_lock is not parent_lock and child_lock.acquire(timeout=5)
                    if ok:
                        child_lock.release()
                    rows = _providers.query("a", "SELECT value FROM t")
                    code = 0 if ok and rows == [(3,)] else 5
            finally:
                os._exit(code)
        _, status = os.waitpid(pid, 0)
    finally:
        release.set()
        holder.join()
    assert os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0, status
    assert parent_snapshot["a"].lock is parent_lock
    assert _providers._get_snapshot() is parent_snapshot


@pytest.mark.skipif(not HAS_FORK, reason="needs os.fork")
def test_snapshot_id_of_a_forked_worker_detects_an_upgrade(tmp_path: Path, registry: Use) -> None:
    path = package(tmp_path, "a", built_against_spine=None, tables=[value_table("t", {"X": 5})])
    registry(a=path)
    parent_id = _providers.snapshot_id()
    assert _providers.query("a", "SELECT value FROM t") == [(5,)]

    def worker() -> tuple[str, int]:
        read, write = os.pipe()
        pid = os.fork()
        if pid == 0:
            code = 1
            try:
                signal.alarm(20)
                os.close(read)
                (row,) = _providers.query("a", "SELECT value FROM t")
                os.write(write, f"{_providers.snapshot_id()} {row[0]}".encode())
                code = 0
            finally:
                os._exit(code)
        os.close(write)
        with os.fdopen(read) as handle:
            sid, value = handle.read().split()
        os.waitpid(pid, 0)
        return sid, int(value)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        assert worker() == (parent_id, 5)
        package(
            tmp_path,
            "a",
            data_version="2026.11.1",
            built_against_spine=None,
            tables=[value_table("t", {"X": 7})],
        )
        worker_id, worker_value = worker()
    assert worker_value == 7
    assert worker_id != parent_id
    assert _providers.snapshot_id() == parent_id
    assert _providers.query("a", "SELECT value FROM t") == [(5,)]


# --------------------------------------------------------- editable install input check


def editable(tmp_path: Path, registry: Use) -> tuple[Path, Path]:
    """A provider whose recorded input is a CSV under a directory with a pyproject.toml."""
    root = tmp_path / "pkgroot"
    (root / "data").mkdir(parents=True)
    (root / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    csv = root / "data" / "in.csv"
    csv.write_text("id,v\na,1\n")
    path = make_provider(root, "a", data_version="2026.11.0", inputs=[csv], input_root=root)
    registry(a=path)
    return root, csv


def test_unchanged_inputs_do_not_warn(tmp_path: Path, registry: Use) -> None:
    editable(tmp_path, registry)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert reason("a") is None


@pytest.mark.parametrize("text", ["id,v\na,2\n", "id,v\na,1\nb,2\n"], ids=["same size", "new size"])
def test_changed_input_warns_once_per_stale_provider(
    tmp_path: Path, registry: Use, text: str
) -> None:
    _, csv = editable(tmp_path, registry)
    csv.write_text(text)
    with pytest.warns(MundiStaleDataWarning, match=r"provider 'a'.*data/in\.csv") as caught:
        by_name()
    assert len(caught) == 1
    by_name()  # the snapshot is taken once: no second warning


def test_absent_inputs_are_skipped_silently(tmp_path: Path, registry: Use) -> None:
    _, csv = editable(tmp_path, registry)
    csv.unlink()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert reason("a") is None


def test_no_package_root_is_skipped_silently(tmp_path: Path, registry: Use) -> None:
    _, csv = editable(tmp_path, registry)
    csv.write_text("changed\n")
    (tmp_path / "pkgroot" / "pyproject.toml").unlink()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert reason("a") is None


def test_wheel_style_file_without_inputs_is_silent(tmp_path: Path, registry: Use) -> None:
    registry(a=package(tmp_path, "a", built_against_spine=None))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert reason("a") is None


def test_snapshot_does_not_import_the_build_package() -> None:
    code = (
        "import sys, mundi, mundi._providers as p; p.providers(); "
        "print('mundi_build' in sys.modules)"
    )
    done = run_python(code, ROOT, **{_providers.ENV_PROVIDERS_PATH: ""})
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "False"
