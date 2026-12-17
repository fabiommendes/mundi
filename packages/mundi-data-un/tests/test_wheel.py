"""The wheel with wpp, wesp, hdr, wup and codps: contents, size, entry points and metadata (ADR 0004, 0007)."""

import os
import subprocess
import sys
import zipfile
from importlib.metadata import entry_points
from pathlib import Path

import mundi_build
import pytest
from mundi_build.hatch import build_package, check_metadata
from mundi_build.writer import read_meta

ROOT = Path(__file__).resolve().parent.parent
EPOCH = 1_767_225_600
BUDGET = 25 * 1024 * 1024
MEMBER = "mundi_data_un/wesp/data.sqlite"
WPP_MEMBER = "mundi_data_un/wpp/data.sqlite"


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
    package = [n for n in names if n.startswith("mundi_data_un/")]
    assert package == [
        "mundi_data_un/__init__.py",
        "mundi_data_un/codps/__init__.py",
        "mundi_data_un/codps/data.sqlite",
        "mundi_data_un/hdr/__init__.py",
        "mundi_data_un/hdr/data.sqlite",
        "mundi_data_un/py.typed",
        "mundi_data_un/wesp/__init__.py",
        "mundi_data_un/wesp/data.sqlite",
        "mundi_data_un/wpp/__init__.py",
        "mundi_data_un/wpp/data.sqlite",
        "mundi_data_un/wup/__init__.py",
        "mundi_data_un/wup/data.sqlite",
    ]
    assert not [
        n for n in names if n.endswith((".csv", ".pdf", ".schema.toml", ".tmp", "-journal"))
    ]


def test_installed_size_is_under_the_budget(wheel: Path) -> None:
    with zipfile.ZipFile(wheel) as archive:
        installed = sum(item.file_size for item in archive.infolist())
    assert installed < BUDGET
    print(f"installed size: {installed} bytes, wheel: {wheel.stat().st_size} bytes")


def test_entry_point_metadata_and_inputs(wheel: Path, tmp_path: Path) -> None:
    with zipfile.ZipFile(wheel) as archive:
        (points,) = [n for n in archive.namelist() if n.endswith("entry_points.txt")]
        text = archive.read(points).decode()
        (metadata,) = [n for n in archive.namelist() if n.endswith("METADATA")]
        info = archive.read(metadata).decode()
        (tmp_path / "data.sqlite").write_bytes(archive.read(MEMBER))
    assert "[mundi.data]" in text
    assert "wesp = mundi_data_un.wesp" in text and "wpp = mundi_data_un.wpp" in text
    assert "hdr = mundi_data_un.hdr" in text and "wup = mundi_data_un.wup" in text
    assert "codps = mundi_data_un.codps" in text
    requires = sorted(line for line in info.splitlines() if line.startswith("Requires-Dist"))
    assert requires == [
        "Requires-Dist: mundi-spine>=2026.11.0",
        "Requires-Dist: mundi<2,>=1.0.0a1",
    ]
    meta = read_meta(tmp_path / "data.sqlite")
    assert meta["provider"] == "wesp" and meta["built_against_spine"] == "2026.11.0"
    with zipfile.ZipFile(wheel) as archive:
        (tmp_path / "wpp.sqlite").write_bytes(archive.read(WPP_MEMBER))
    assert read_meta(tmp_path / "wpp.sqlite")["provider"] == "wpp"
    with zipfile.ZipFile(wheel) as archive:
        (tmp_path / "hdr.sqlite").write_bytes(archive.read("mundi_data_un/hdr/data.sqlite"))
    assert read_meta(tmp_path / "hdr.sqlite")["provider"] == "hdr"
    with zipfile.ZipFile(wheel) as archive:
        (tmp_path / "wup.sqlite").write_bytes(archive.read("mundi_data_un/wup/data.sqlite"))
    assert read_meta(tmp_path / "wup.sqlite")["provider"] == "wup"
    with zipfile.ZipFile(wheel) as archive:
        (tmp_path / "codps.sqlite").write_bytes(archive.read("mundi_data_un/codps/data.sqlite"))
    assert read_meta(tmp_path / "codps.sqlite")["provider"] == "codps"
    check_metadata(wheel, root=ROOT)


def test_two_wheel_builds_hold_the_same_file(
    wheel: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    with zipfile.ZipFile(wheel) as archive:
        for provider, member in (
            ("wesp", MEMBER),
            ("wpp", WPP_MEMBER),
            ("wup", "mundi_data_un/wup/data.sqlite"),
            ("codps", "mundi_data_un/codps/data.sqlite"),
        ):
            again = build_package(ROOT, provider=provider, output=tmp_path / f"{provider}.sqlite")
            assert archive.read(member) == again.read_bytes()
