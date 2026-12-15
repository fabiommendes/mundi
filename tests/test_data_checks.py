"""Tests for ``scripts/data_checks.py``: every data check of ``check.sh`` passes on a good
workspace and fails on a deliberately broken fixture.

The workspace is a copy of the ``mundi-build`` fixtures (a spine and a package built
against it) in ``tmp_path``.
"""

from __future__ import annotations

import importlib.util
import shutil
import sqlite3
import stat
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from mundi_build.codec import read_table, write_table
from mundi_build.hatch import PackageConfig, build_package, read_config
from mundi_build.schema import BUILTIN_SCHEMAS, load_schema

from mundi import _providers

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "packages" / "mundi-build" / "tests" / "fixtures"
TRAP = ROOT / "tests" / "fixtures" / "clock_trap_build.py"
EPOCH = 1_700_000_000


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "data_checks", ROOT / "scripts" / "data_checks.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["data_checks"] = module
    spec.loader.exec_module(module)
    return module


dc = load_script()


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The steps set SOURCE_DATE_EPOCH and MUNDI_PROVIDERS_PATH; restore them afterwards."""
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    monkeypatch.setenv("MUNDI_PROVIDERS_PATH", "")
    yield
    _providers.close()


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """A workspace root with the members ``spine_minimal`` and ``proj`` (a package)."""
    root = tmp_path / "ws"
    root.mkdir()
    ignore = shutil.ignore_patterns("data.sqlite*", "__pycache__")
    shutil.copytree(FIXTURES / "spine_minimal", root / "spine_minimal", ignore=ignore)
    shutil.copytree(FIXTURES / "pkg_minimal", root / "proj", ignore=ignore)
    (root / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["spine_minimal", "proj"]\n', encoding="utf-8"
    )
    for config in dc.data_packages(root):  # the hand-written fixtures are not in canonical form
        schemas = [load_schema(p) for p in sorted(config.schema_dir.glob("*.schema.toml"))]
        schemas += [
            s for s in BUILTIN_SCHEMAS.values() if (config.data_dir / f"{s.name}.csv").is_file()
        ]
        for schema in schemas:
            write_table(read_table(schema, config.data_dir), schema, config.data_dir)
    return root


@pytest.fixture
def packages(workspace: Path) -> list[PackageConfig]:
    return dc.data_packages(workspace)


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


# --------------------------------------------------------------------- the good path


def test_members_with_tool_mundi_are_found(packages: list[PackageConfig]) -> None:
    assert sorted(p.provider for p in packages) == ["minimal", "mundi"]


def test_every_step_passes_on_a_good_workspace(
    workspace: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    steps = ["roundtrip", "build", "stale-editable", "double-build", "verify", "hashes"]
    assert dc.main(["--root", str(workspace), "--out", str(tmp_path / "out"), *steps]) == 0
    out = capsys.readouterr().out
    assert out.count("canonical-dump sha256") == 2
    assert "verify: ok" in out
    assert "two builds are byte-identical" in out


# ------------------------------------------------------------------------ roundtrip


def test_roundtrip_fails_on_a_file_not_in_canonical_form(
    workspace: Path, packages: list[PackageConfig]
) -> None:
    dc.roundtrip(packages)
    lines = (workspace / "proj" / "data" / "items.csv").read_text(encoding="utf-8").splitlines()
    (workspace / "proj" / "data" / "items.csv").write_text(
        "\n".join([lines[0], lines[3], lines[2], lines[1]]) + "\n", encoding="utf-8"
    )
    with pytest.raises(dc.CheckFailed, match="items.csv"):
        dc.roundtrip(packages)


def test_main_exits_1_and_names_the_step(
    workspace: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    edit(workspace / "proj" / "data" / "items.csv", "XX-ITEM:A01,10", "XX-ITEM:A01,010")
    assert dc.main(["--root", str(workspace), "--out", str(tmp_path / "o"), "roundtrip"]) == 1
    assert "FAILED roundtrip" in capsys.readouterr().err


# ----------------------------------------------------------------------------- build


def test_build_fails_when_the_validators_do(
    workspace: Path, packages: list[PackageConfig], tmp_path: Path
) -> None:
    files = dc.build(packages, tmp_path / "out")
    assert set(files) == {"mundi", "minimal"}
    edit(workspace / "proj" / "data" / "relation.csv", "XX-ITEM:A01,BR-DF", "XX-ITEM:A01,BR-ZZ")
    with pytest.raises(dc.CheckFailed, match="build failed"):
        dc.build(packages, tmp_path / "out2")


# ------------------------------------------------------------------- stale editable


def test_stale_editable_fails_when_the_tree_build_is_older_than_the_csv(
    workspace: Path, packages: list[PackageConfig], tmp_path: Path
) -> None:
    build_package(workspace / "proj", editable=True)
    out = tmp_path / "out"
    dc.build(packages, out)
    dc.stale_editable(packages, out)
    edit(workspace / "proj" / "data" / "items.csv", "XX-ITEM:A01,10", "XX-ITEM:A01,11")
    dc.build(packages, out)
    with pytest.raises(dc.CheckFailed, match=r"items\.csv"):
        dc.stale_editable(packages, out)


# ------------------------------------------------------------------------- wheels


def synthetic_wheel(
    project: Path, directory: Path, *, spine_bound: str = "2026.11.0", extra: str = ""
) -> Path:
    """A wheel-shaped zip of a data package, without hatchling: data, METADATA, padding."""
    directory.mkdir(parents=True, exist_ok=True)
    config = read_config(project)
    built = build_package(project, output=directory / f"{config.provider}.sqlite")
    wheel = directory / f"{config.import_package}-{config.data_version}-py3-none-any.whl"
    requires = f"Requires-Dist: mundi-spine>={spine_bound}\n" if config.spine_version else ""
    metadata = (
        f"Metadata-Version: 2.1\nName: {config.package}\nVersion: {config.data_version}\n"
        f"{requires}{extra}"
    )
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.write(built, f"{config.import_package}/data.sqlite")
        archive.writestr(
            f"{config.import_package}-{config.data_version}.dist-info/METADATA", metadata
        )
    return wheel


@pytest.fixture
def wheels_workspace(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, list[PackageConfig]]:
    """``dc.wheels`` with the wheel build replaced by a synthetic one (no hatch plugin needed)."""
    (workspace / "pyproject.toml").write_text(
        '[project]\nname = "root"\nversion = "1"\ndependencies = ["pandas>=2.2", "mundi-spine"]\n'
        '[tool.uv.workspace]\nmembers = ["spine_minimal", "proj"]\n',
        encoding="utf-8",
    )
    allowlist = workspace / "allowlist.txt"
    allowlist.write_text("# comment\npandas>=2.2\nmundi-spine\n", encoding="utf-8")
    monkeypatch.setattr(dc, "ALLOWLIST", allowlist)

    def fake(project: Path, directory: Path) -> Path:
        if project == workspace:
            directory.mkdir(parents=True, exist_ok=True)
            wheel = directory / "root-1-py3-none-any.whl"
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr("root/__init__.py", "")
            return wheel
        return synthetic_wheel(project, directory, **fake.options)  # type: ignore[attr-defined]

    fake.options = {}  # type: ignore[attr-defined]
    monkeypatch.setattr(dc, "build_wheel", fake)
    return workspace, dc.data_packages(workspace)


def test_wheels_pass_on_good_wheels(
    wheels_workspace: tuple[Path, list[PackageConfig]], tmp_path: Path
) -> None:
    root, packages = wheels_workspace
    dc.wheels(root, packages, tmp_path / "out")


def test_wheels_fail_when_requires_dist_disagrees_with_built_against_spine(
    wheels_workspace: tuple[Path, list[PackageConfig]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, packages = wheels_workspace
    good = dc.build_wheel
    monkeypatch.setattr(
        dc,
        "build_wheel",
        lambda p, d: synthetic_wheel(p, d, spine_bound="2025.1.0") if p != root else good(p, d),
    )
    with pytest.raises(dc.CheckFailed, match="Requires-Dist"):
        dc.wheels(root, packages, tmp_path / "out")


def test_wheels_fail_on_a_committed_file_changed_after_the_build(
    wheels_workspace: tuple[Path, list[PackageConfig]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, packages = wheels_workspace
    good = dc.build_wheel

    def stale(project: Path, directory: Path) -> Path:
        wheel = good(project, directory)
        items = project / "data" / "items.csv"
        if items.is_file():
            edit(items, "XX-ITEM:A01,10", "XX-ITEM:A01,11")
        return wheel

    monkeypatch.setattr(dc, "build_wheel", stale)
    with pytest.raises(dc.CheckFailed, match="changed since the build"):
        dc.wheels(root, packages, tmp_path / "out")


def test_wheels_fail_on_a_runtime_dependency_beyond_the_spine(
    wheels_workspace: tuple[Path, list[PackageConfig]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, packages = wheels_workspace
    good = dc.build_wheel
    monkeypatch.setattr(
        dc,
        "build_wheel",
        lambda p, d: (
            synthetic_wheel(p, d, extra="Requires-Dist: requests\n") if p != root else good(p, d)
        ),
    )
    with pytest.raises(dc.CheckFailed, match="requests"):
        dc.wheels(root, packages, tmp_path / "out")


def test_wheels_fail_over_the_size_budget(
    wheels_workspace: tuple[Path, list[PackageConfig]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, packages = wheels_workspace
    monkeypatch.setattr(dc, "SIZE_BUDGET", 2000)
    with pytest.raises(dc.CheckFailed, match="budget"):
        dc.wheels(root, packages, tmp_path / "out")


def test_installed_size_counts_unpacked_bytes(tmp_path: Path) -> None:
    wheel = tmp_path / "w.whl"
    with zipfile.ZipFile(wheel, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("a/b.bin", b"\0" * 100_000)
    assert dc.installed_size(wheel) == 100_000
    assert wheel.stat().st_size < 1000


def test_the_allowlist_matches_the_root_pyproject() -> None:
    dc.check_allowlist(ROOT / "pyproject.toml", dc.ALLOWLIST)


def test_a_new_runtime_dependency_fails_the_allowlist(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\ndependencies = ["pandas>=2.2", "mundi-spine", "requests"]\n')
    with pytest.raises(dc.CheckFailed, match="requests"):
        dc.check_allowlist(pyproject, dc.ALLOWLIST)
    pyproject.write_text('[project]\ndependencies = ["pandas>=2.2"]\n')
    with pytest.raises(dc.CheckFailed, match="mundi-spine"):
        dc.check_allowlist(pyproject, dc.ALLOWLIST)
    pyproject.write_text('[project]\ndependencies = ["pandas>=2.2", "mundi-spine>=1"]\n')
    with pytest.raises(dc.CheckFailed):
        dc.check_allowlist(pyproject, dc.ALLOWLIST)


# ------------------------------------------------------------------------ double build


def trap(config: PackageConfig, target: Path) -> list[str]:
    return [sys.executable, str(TRAP), str(target)]


def test_double_build_passes_for_a_hermetic_build(
    packages: list[PackageConfig], tmp_path: Path
) -> None:
    dc.double_build(packages, tmp_path, faketime=None)


def test_double_build_catches_a_pandas_clock_read_with_no_faketime(
    packages: list[PackageConfig], tmp_path: Path
) -> None:
    """``pd.Timestamp.now()`` in a build: freezegun misses it, the double build does not."""
    with pytest.raises(dc.CheckFailed, match="two builds differ"):
        dc.double_build(packages[:1], tmp_path, faketime=None, command=trap)


def test_find_faketime_fails_in_ci_without_faketime(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("CI", "true")
    with pytest.raises(dc.CheckFailed, match="faketime is required in CI"):
        dc.find_faketime()


def test_find_faketime_skips_outside_ci_without_faketime(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.delenv("CI", raising=False)
    assert dc.find_faketime() is None
    monkeypatch.setenv("CI", "")
    assert dc.find_faketime() is None


def test_find_faketime_returns_the_path_in_ci(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = fake_faketime(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("CI", "true")
    assert dc.find_faketime() == str(fake)


def fake_faketime(directory: Path) -> Path:
    """An executable that logs the date it is given and runs the rest of the command."""
    script = directory / "faketime"
    script.write_text(
        f'#!/bin/sh\necho "$1" >> "{directory}/dates.log"\nshift\nexec "$@"\n', encoding="utf-8"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def test_double_build_runs_the_two_builds_at_two_distant_dates(
    packages: list[PackageConfig], tmp_path: Path
) -> None:
    fake = fake_faketime(tmp_path)
    dc.double_build(packages[:1], tmp_path / "work", faketime=str(fake))
    assert (tmp_path / "dates.log").read_text().splitlines() == list(dc.FAKE_DATES)
    assert dc.FAKE_DATES[0][:4] != dc.FAKE_DATES[1][:4]


@pytest.mark.skipif(shutil.which("faketime") is None, reason="libfaketime is not installed")
def test_double_build_catches_a_pandas_clock_read_under_libfaketime(
    packages: list[PackageConfig], tmp_path: Path
) -> None:
    with pytest.raises(dc.CheckFailed, match="2035|differ"):
        dc.double_build(packages[:1], tmp_path, faketime=shutil.which("faketime"), command=trap)


@pytest.mark.skipif(shutil.which("faketime") is None, reason="libfaketime is not installed")
def test_double_build_passes_under_libfaketime(
    packages: list[PackageConfig], tmp_path: Path
) -> None:
    dc.double_build(packages, tmp_path, faketime=shutil.which("faketime"))


def test_without_faketime_the_clock_part_is_reported_as_skipped(
    packages: list[PackageConfig], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dc.double_build(packages[:1], tmp_path, faketime=None)
    assert "clock part of the double build is skipped" in capsys.readouterr().out


def test_a_build_that_fails_fails_the_double_build(
    packages: list[PackageConfig], tmp_path: Path
) -> None:
    with pytest.raises(dc.CheckFailed, match="build 1 failed"):
        dc.double_build(
            packages[:1],
            tmp_path,
            faketime=None,
            command=lambda c, t: [sys.executable, "-c", "raise SystemExit(3)"],
        )


# ---------------------------------------------------------------------------- verify


def test_verify_step_fails_on_a_package_without_its_spine(
    packages: list[PackageConfig], tmp_path: Path
) -> None:
    files = dc.build(packages, tmp_path)
    dc.verify(files)
    with pytest.raises(dc.CheckFailed, match="verify"):
        dc.verify({"minimal": files["minimal"]})


def test_verify_step_fails_on_a_cross_provider_orphan(
    workspace: Path, packages: list[PackageConfig], tmp_path: Path
) -> None:
    """Package build passes (its spine says BR-DF exists) but the spine it meets is another."""
    files = dc.build(packages, tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    replaced = build_package(workspace / "spine_minimal", output=other / "spine.sqlite")
    con = sqlite3.connect(replaced)
    con.execute("DELETE FROM region WHERE id = 'BR-DF'")
    con.commit()
    con.close()
    with pytest.raises(dc.CheckFailed, match="verify"):
        dc.verify({"mundi": replaced, "minimal": files["minimal"]})


# ------------------------------------------------------------- several providers


@pytest.fixture
def multi_workspace(tmp_path: Path) -> Path:
    """A workspace with the spine and ``multi``, a distribution with two providers."""
    root = tmp_path / "multi_ws"
    root.mkdir()
    ignore = shutil.ignore_patterns("data.sqlite*", "__pycache__")
    shutil.copytree(FIXTURES / "spine_minimal", root / "spine_minimal", ignore=ignore)
    shutil.copytree(FIXTURES / "multi_minimal", root / "multi_minimal", ignore=ignore)
    (root / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["spine_minimal", "multi_minimal"]\n', encoding="utf-8"
    )
    for config in dc.data_packages(root):
        schemas = [load_schema(p) for p in sorted(config.schema_dir.glob("*.schema.toml"))]
        schemas += [
            s for s in BUILTIN_SCHEMAS.values() if (config.data_dir / f"{s.name}.csv").is_file()
        ]
        for schema in schemas:
            write_table(read_table(schema, config.data_dir), schema, config.data_dir)
    return root


def test_every_provider_of_a_distribution_is_checked(
    multi_workspace: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    packages = dc.data_packages(multi_workspace)
    assert sorted(p.provider for p in packages) == ["alpha", "beta", "mundi"]
    for config in packages:  # an editable build, as `uv sync` makes it
        build_package(config.root, provider=config.provider, editable=True)
    steps = ["roundtrip", "build", "stale-editable", "double-build", "verify", "hashes"]
    assert dc.main(["--root", str(multi_workspace), "--out", str(tmp_path / "o"), *steps]) == 0
    out = capsys.readouterr().out
    assert out.count("canonical-dump sha256") == 3
    assert "mundi-data-multi alpha: editable data.sqlite is current" in out
    assert "mundi-data-multi beta: editable data.sqlite is current" in out
    assert "mundi-data-multi beta: two builds are byte-identical" in out
    assert "verify: ok" in out


def test_a_stale_editable_file_of_one_provider_is_named(
    multi_workspace: Path, tmp_path: Path
) -> None:
    packages = dc.data_packages(multi_workspace)
    for config in packages:
        build_package(config.root, provider=config.provider, editable=True)
    edit(multi_workspace / "multi_minimal" / "beta" / "data" / "things.csv", ",30,", ",31,")
    out = tmp_path / "o"
    dc.build(packages, out)
    with pytest.raises(dc.CheckFailed, match=r"mundi-data-multi beta: the editable .*beta"):
        dc.stale_editable(packages, out)
