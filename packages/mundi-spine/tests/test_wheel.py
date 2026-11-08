"""The spine wheel: contents, installed size, entry point and metadata (ADR 0006, 0013 M1)."""

import os
import subprocess
import sys
import zipfile
from importlib.metadata import entry_points
from pathlib import Path

import mundi_build
import pytest
from mundi_build.hatch import check_metadata
from mundi_build.writer import read_meta

ROOT = Path(__file__).resolve().parent.parent
EPOCH = 1_767_225_600
BUDGET = 25 * 1024 * 1024


@pytest.fixture(scope="module")
def wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the wheel with hatchling's own API, in a subprocess, as a real build does."""
    scratch = tmp_path_factory.mktemp("wheel")
    paths = [str(Path(mundi_build.__file__).parent.parent)]
    if "mundi" not in {e.name for e in entry_points(group="hatch")}:
        # A bare PYTHONPATH run: register the hatch plugin with a tiny dist-info.
        dist_info = scratch / "shim" / "mundi_build_shim-0.dist-info"
        dist_info.mkdir(parents=True)
        (dist_info / "METADATA").write_text("Metadata-Version: 2.1\nName: shim\nVersion: 0\n")
        (dist_info / "entry_points.txt").write_text("[hatch]\nmundi = mundi_build.hatch\n")
        paths.append(str(dist_info.parent))
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONPATH"] = os.pathsep.join([*paths, *filter(None, [os.environ.get("PYTHONPATH")])])
    env["SOURCE_DATE_EPOCH"] = str(EPOCH)
    out = scratch / "dist"
    out.mkdir()
    snippet = f"import hatchling.build as b; print(b.build_wheel({str(out)!r}))"
    result = subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return out / result.stdout.strip().splitlines()[-1]


def test_the_wheel_ships_only_the_code_and_the_built_file(wheel: Path) -> None:
    with zipfile.ZipFile(wheel) as archive:
        names = sorted(archive.namelist())
    package = [n for n in names if n.startswith("mundi_spine/")]
    assert package == ["mundi_spine/__init__.py", "mundi_spine/data.sqlite", "mundi_spine/py.typed"]
    assert not [n for n in names if n.endswith((".csv", ".schema.toml", ".tmp", "-journal"))]


def test_installed_size_is_under_the_budget(wheel: Path) -> None:
    with zipfile.ZipFile(wheel) as archive:
        installed = sum(item.file_size for item in archive.infolist())
    assert installed < BUDGET
    print(f"installed size: {installed} bytes, wheel: {wheel.stat().st_size} bytes")


def test_entry_point_and_metadata(wheel: Path, tmp_path: Path) -> None:
    with zipfile.ZipFile(wheel) as archive:
        (points,) = [n for n in archive.namelist() if n.endswith("entry_points.txt")]
        text = archive.read(points).decode()
        (metadata,) = [n for n in archive.namelist() if n.endswith("METADATA")]
        info = archive.read(metadata).decode()
        (tmp_path / "data.sqlite").write_bytes(archive.read("mundi_spine/data.sqlite"))
    assert "[mundi.data]" in text and "mundi = mundi_spine" in text
    assert "Requires-Dist" not in info
    meta = read_meta(tmp_path / "data.sqlite")
    assert meta["provider"] == "mundi" and meta["spine_version"] == meta["data_version"]
    check_metadata(wheel, root=ROOT)


def test_two_wheel_builds_hold_the_same_file(
    wheel: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mundi_build.hatch import build_package

    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    again = build_package(ROOT, output=tmp_path / "data.sqlite")
    with zipfile.ZipFile(wheel) as archive:
        assert archive.read("mundi_spine/data.sqlite") == again.read_bytes()
