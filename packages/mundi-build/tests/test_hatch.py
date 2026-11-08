"""Tests for the hatch hooks: wheel and editable builds of ``fixtures/pkg_minimal``.

Wheels are built by hatchling's own API in a subprocess, so the plugin is found through
the ``hatch`` entry point exactly as a real build finds it. When ``mundi-build`` is not
installed (a bare ``PYTHONPATH`` run), a tiny dist-info that registers the same entry
point is put on the subprocess path instead.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import warnings
import zipfile
from importlib.metadata import entry_points
from pathlib import Path

import mundi_build
import pandas as pd
import pytest
from mundi_build.hatch import (
    MundiBuildWarning,
    PackageError,
    build_package,
    check_metadata,
    edge_hash,
    read_config,
)
from mundi_build.writer import WriterError, open_built, read_meta

TESTS_DIR = Path(__file__).parent
FIXTURE = TESTS_DIR / "fixtures" / "pkg_minimal"
SPINE = TESTS_DIR / "fixtures" / "spine_minimal"
EPOCH = 1_700_000_000
EPOCH_ISO = "2023-11-14T22:13:20Z"
IMPORT_PACKAGE = "mundi_data_minimal"
DATA_MEMBER = f"{IMPORT_PACKAGE}/data.sqlite"

BUILD_SNIPPET = (
    "import sys, hatchling.build as b; "
    "print(getattr(b, sys.argv[1])(sys.argv[2]))"  # build_wheel / build_editable
)


def copy_project(destination: Path, source: Path = FIXTURE) -> Path:
    """Copy a fixture package. ``pkg_minimal`` finds its spine at ``../spine_minimal``."""
    ignore = shutil.ignore_patterns("data.sqlite*", "__pycache__")
    shutil.copytree(source, destination, ignore=ignore)
    sibling = destination.parent / SPINE.name
    if source == FIXTURE and not sibling.exists():
        shutil.copytree(SPINE, sibling, ignore=ignore)
    return destination


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return copy_project(tmp_path / "proj")


@pytest.fixture
def plugin_shim(tmp_path: Path) -> list[str]:
    """Path entries for the subprocess: the mundi_build sources, and an entry point if needed."""
    entries = [str(Path(mundi_build.__file__).parent.parent)]
    registered = {e.name for e in entry_points(group="hatch")}
    if "mundi" not in registered:
        dist_info = tmp_path / "shim" / "mundi_build_shim-0.dist-info"
        dist_info.mkdir(parents=True)
        (dist_info / "METADATA").write_text(
            "Metadata-Version: 2.1\nName: mundi-build-shim\nVersion: 0\n"
        )
        (dist_info / "entry_points.txt").write_text("[hatch]\nmundi = mundi_build.hatch\n")
        entries.append(str(dist_info.parent))
    return entries


@pytest.fixture
def env(plugin_shim: list[str]) -> dict[str, str]:
    base = {k: v for k, v in os.environ.items() if k != "SOURCE_DATE_EPOCH"}
    paths = [*plugin_shim, *filter(None, [base.get("PYTHONPATH")])]
    return {**base, "PYTHONPATH": os.pathsep.join(paths), "SOURCE_DATE_EPOCH": str(EPOCH)}


def run_hatchling(
    action: str, project: Path, out: Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    out.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [sys.executable, "-c", BUILD_SNIPPET, action, str(out)],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def build_wheel(project: Path, out: Path, env: dict[str, str]) -> Path:
    result = run_hatchling("build_wheel", project, out, env)
    assert result.returncode == 0, result.stderr
    return out / result.stdout.strip().splitlines()[-1]


def extract_data(wheel: Path, destination: Path) -> Path:
    with zipfile.ZipFile(wheel) as archive:
        destination.write_bytes(archive.read(DATA_MEMBER))
    return destination


def wheel_metadata(wheel: Path) -> str:
    with zipfile.ZipFile(wheel) as archive:
        (name,) = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
        return archive.read(name).decode()


def rewrite_wheel(source: Path, target: Path, changes: dict[str, bytes | None]) -> Path:
    """Copy a wheel, replacing (or, with ``None``, dropping) the members whose name ends so."""
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(target, "w") as new:
        for item in old.infolist():
            data: bytes | None = old.read(item.filename)
            for suffix, replacement in changes.items():
                if item.filename.endswith(suffix):
                    data = replacement
            if data is not None:
                new.writestr(item.filename, data)
    return target


# ------------------------------------------------------------------- the wheel


def test_wheel_contains_data_sqlite_matching_the_config(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    wheel = build_wheel(project, tmp_path / "dist", env)
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
    assert names.count(DATA_MEMBER) == 1
    assert f"{IMPORT_PACKAGE}/__init__.py" in names
    assert not (project / IMPORT_PACKAGE / "data.sqlite").exists()  # the source tree stays clean
    meta = read_meta(extract_data(wheel, tmp_path / "data.sqlite"))
    assert meta["package"] == "mundi-data-minimal"
    assert meta["provider"] == "minimal"
    assert meta["data_version"] == "2026.11.0"
    assert meta["built_against"] == {"mundi-spine": "2026.11.0"}
    assert meta["built_against_spine"] == "2026.11.0"
    assert meta["build_time"] == EPOCH_ISO
    inputs = meta["inputs"]
    assert isinstance(inputs, list)
    assert [i["path"] for i in inputs] == [
        "build/sources.toml",
        "data/_prov.csv",
        "data/code_systems.csv",
        "data/items.csv",
        "data/region.csv",
        "data/relation.csv",
        "schema/items.schema.toml",
        "schema/region.schema.toml",
        "schema/relation.schema.toml",
    ]
    with open_built(tmp_path / "data.sqlite") as con:
        assert con.execute("select id, n, _prov from items order by id").fetchall() == [
            ("XX-ITEM:A01", 10, 1),
            ("XX-ITEM:A02", None, 1),
            ("XX-ITEM:A03", 30, 2),
        ]
        assert con.execute("select source_id, license_status from _mundi_sources").fetchall() == [
            ("minimal-manual", "open")
        ]
        assert con.execute("select scope, system from _mundi_namespaces").fetchall() == [
            ("XX", "ITEM")
        ]


def test_requires_dist_matches_built_against_spine(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    wheel = build_wheel(project, tmp_path / "dist", env)
    lines = [ln for ln in wheel_metadata(wheel).splitlines() if ln.startswith("Requires-Dist")]
    assert sorted(lines) == ["Requires-Dist: mundi-spine>=2026.11.0", "Requires-Dist: pandas>=2.2"]
    check_metadata(wheel)
    check_metadata(wheel, root=project)


def test_the_spine_itself_gets_no_bound(tmp_path: Path, env: dict[str, str]) -> None:
    spine = copy_project(tmp_path / "spine", source=SPINE)
    wheel = build_wheel(spine, tmp_path / "dist", env)
    assert "mundi-spine" not in wheel_metadata(wheel).replace("Name: mundi-spine", "")
    with zipfile.ZipFile(wheel) as archive:
        data = archive.read("mundi_spine/data.sqlite")
        assert not [n for n in archive.namelist() if n.endswith(".csv")]
    (tmp_path / "spine.sqlite").write_bytes(data)
    meta = read_meta(tmp_path / "spine.sqlite")
    assert meta["built_against_spine"] is None
    assert meta["built_against"] == {}
    assert meta["provider"] == "mundi"
    check_metadata(wheel, root=spine)


def test_check_metadata_fails_on_a_tampered_wheel(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    wheel = build_wheel(project, tmp_path / "dist", env)
    metadata = wheel_metadata(wheel)
    lower = metadata.replace("mundi-spine>=2026.11.0", "mundi-spine>=2025.1.0")
    bad = rewrite_wheel(wheel, tmp_path / "lower.whl", {"METADATA": lower.encode()})
    with pytest.raises(PackageError, match=r"mundi-spine>=2026\.11\.0"):
        check_metadata(bad)
    pinned = metadata.replace("mundi-spine>=2026.11.0", "mundi-spine==2026.11.0")
    bad = rewrite_wheel(wheel, tmp_path / "pinned.whl", {"METADATA": pinned.encode()})
    with pytest.raises(PackageError, match="Requires-Dist"):
        check_metadata(bad)
    dropped = metadata.replace("Requires-Dist: mundi-spine>=2026.11.0\n", "")
    bad = rewrite_wheel(wheel, tmp_path / "dropped.whl", {"METADATA": dropped.encode()})
    with pytest.raises(PackageError, match="Requires-Dist"):
        check_metadata(bad)
    renamed = metadata.replace("Version: 2026.11.0", "Version: 2026.12.0")
    bad = rewrite_wheel(wheel, tmp_path / "renamed.whl", {"METADATA": renamed.encode()})
    with pytest.raises(PackageError, match="Version"):
        check_metadata(bad)


def test_check_metadata_fails_without_data_sqlite(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    wheel = build_wheel(project, tmp_path / "dist", env)
    bad = rewrite_wheel(wheel, tmp_path / "empty.whl", {"data.sqlite": None})
    with pytest.raises(PackageError, match="data.sqlite"):
        check_metadata(bad)
    corrupt = rewrite_wheel(wheel, tmp_path / "corrupt.whl", {"data.sqlite": b"not sqlite"})
    with pytest.raises(PackageError, match="not a readable"):
        check_metadata(corrupt)
    with pytest.raises(PackageError, match="not a readable wheel"):
        check_metadata(tmp_path / "missing.whl")


def test_check_metadata_fails_when_a_committed_input_changed(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    wheel = build_wheel(project, tmp_path / "dist", env)
    check_metadata(wheel, root=project)
    csv = project / "data" / "items.csv"
    original = csv.read_bytes()
    csv.write_bytes(original.replace(b",30,", b",31,"))  # same size, other hash
    with pytest.raises(PackageError, match=r"data/items\.csv changed"):
        check_metadata(wheel, root=project)
    csv.write_bytes(original + b"XX-ITEM:A04,40,2\n")  # other size
    with pytest.raises(PackageError, match=r"data/items\.csv changed"):
        check_metadata(wheel, root=project)
    csv.write_bytes(original)
    check_metadata(wheel, root=project)
    (project / "data" / "extra.csv").write_text("a\n")
    with pytest.raises(PackageError, match=r"extra\.csv"):
        check_metadata(wheel, root=project)


# ---------------------------------------------------------------- reproducibility


def test_wheel_builds_are_byte_identical(
    tmp_path: Path, project: Path, env: dict[str, str]
) -> None:
    first = build_wheel(project, tmp_path / "dist1", env)
    second = build_wheel(project, tmp_path / "dist2", env)
    other_place = copy_project(tmp_path / "elsewhere" / "deeper" / "proj")
    third = build_wheel(other_place, tmp_path / "dist3", {**env, "TZ": "Pacific/Auckland"})
    fourth = build_wheel(project, tmp_path / "dist4", {**env, "TZ": "America/Sao_Paulo"})
    reference = extract_data(first, tmp_path / "ref.sqlite").read_bytes()
    for number, wheel in enumerate((second, third, fourth)):
        assert extract_data(wheel, tmp_path / f"d{number}.sqlite").read_bytes() == reference


def test_a_different_epoch_changes_only_the_build_time(
    tmp_path: Path, project: Path, env: dict[str, str]
) -> None:
    first = build_wheel(project, tmp_path / "dist1", env)
    second = build_wheel(project, tmp_path / "dist2", {**env, "SOURCE_DATE_EPOCH": str(EPOCH + 1)})
    meta = read_meta(extract_data(second, tmp_path / "second.sqlite"))
    assert meta["build_time"] == "2023-11-14T22:13:21Z"
    assert meta["inputs"] == read_meta(extract_data(first, tmp_path / "first.sqlite"))["inputs"]


# ------------------------------------------------------------------- editable


def inode(path: Path) -> int:
    return path.stat().st_ino


def test_editable_build_replaces_the_file_with_os_replace(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    target = project / IMPORT_PACKAGE / "data.sqlite"
    assert build_package(project, editable=True) == target
    first_inode = inode(target)
    reader = open_built(target)
    assert reader.execute("select n from items where id = 'XX-ITEM:A01'").fetchone() == (10,)

    csv = project / "data" / "items.csv"
    csv.write_bytes(csv.read_bytes().replace(b"A01,10,", b"A01,99,"))
    build_package(project, editable=True)
    assert inode(target) != first_inode
    assert not (project / IMPORT_PACKAGE / "data.sqlite.tmp").exists()
    # The reader keeps the old inode and its old answer; a new reader sees the new file.
    assert reader.execute("select n from items where id = 'XX-ITEM:A01'").fetchone() == (10,)
    reader.close()
    with open_built(target) as fresh:
        assert fresh.execute("select n from items where id = 'XX-ITEM:A01'").fetchone() == (99,)
    changed = read_meta(target)["inputs"]
    assert isinstance(changed, list)
    assert any(i["path"] == "data/items.csv" for i in changed)


def test_hatchling_editable_build_writes_into_the_source_tree(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    result = run_hatchling("build_editable", project, tmp_path / "dist", env)
    assert result.returncode == 0, result.stderr
    target = project / IMPORT_PACKAGE / "data.sqlite"
    assert read_meta(target)["build_time"] == EPOCH_ISO
    wheel = tmp_path / "dist" / result.stdout.strip().splitlines()[-1]
    with zipfile.ZipFile(wheel) as archive:
        assert DATA_MEMBER not in archive.namelist()
    # A standard wheel built afterwards ignores the stale file in the source tree.
    later = build_wheel(project, tmp_path / "dist2", {**env, "SOURCE_DATE_EPOCH": str(EPOCH + 5)})
    with zipfile.ZipFile(later) as archive:
        assert archive.namelist().count(DATA_MEMBER) == 1
    meta = read_meta(extract_data(later, tmp_path / "later.sqlite"))
    assert meta["build_time"] == "2023-11-14T22:13:25Z"


# -------------------------------------------------------------------- build time


def test_a_wheel_build_without_source_date_epoch_fails(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    with pytest.raises(PackageError, match="SOURCE_DATE_EPOCH"):
        build_package(project, output=tmp_path / "out" / "data.sqlite")
    assert not (tmp_path / "out").exists()
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "soon")
    with pytest.raises(PackageError, match="integer"):
        build_package(project, output=tmp_path / "out" / "data.sqlite")


def test_the_build_time_ignores_git_history(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    when = f"{EPOCH} +0000"
    git_env = {
        **os.environ,
        "GIT_AUTHOR_DATE": when,
        "GIT_COMMITTER_DATE": when,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
    }
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q"], ["add", "."], [*identity, "commit", "-q", "-m", "data"]):
        subprocess.run(["git", *args], cwd=project, env=git_env, check=True, capture_output=True)
    with pytest.raises(PackageError, match="SOURCE_DATE_EPOCH"):
        build_package(project, output=tmp_path / "out" / "data.sqlite")
    built = build_package(project, editable=True)
    assert read_meta(built)["build_time"] == "1970-01-01T00:00:00Z"


def test_an_editable_build_without_source_date_epoch_uses_epoch_zero(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    clockless = {k: v for k, v in env.items() if k != "SOURCE_DATE_EPOCH"}
    result = run_hatchling("build_editable", project, tmp_path / "dist", clockless)
    assert result.returncode == 0, result.stderr
    target = project / IMPORT_PACKAGE / "data.sqlite"
    assert read_meta(target)["build_time"] == "1970-01-01T00:00:00Z"
    failed = run_hatchling("build_wheel", project, tmp_path / "dist2", clockless)
    assert failed.returncode != 0
    assert "SOURCE_DATE_EPOCH" in failed.stderr


# ------------------------------------------------------------------------ config


def edit_config(project: Path, old: str, new: str) -> None:
    pyproject = project / "pyproject.toml"
    text = pyproject.read_text()
    assert old in text
    pyproject.write_text(text.replace(old, new))


def test_unknown_tool_mundi_key_fails(project: Path, tmp_path: Path, env: dict[str, str]) -> None:
    edit_config(project, 'provider = "minimal"\n', 'provider = "minimal"\nprovidr = "typo"\n')
    with pytest.raises(PackageError, match="unknown.*providr"):
        read_config(project)
    result = run_hatchling("build_wheel", project, tmp_path / "dist", env)
    assert result.returncode != 0
    assert "providr" in result.stderr


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('provider = "minimal"\n', "", "provider is required"),
        ('import_package = "mundi_data_minimal"\n', "", "import_package is required"),
        ('import_package = "mundi_data_minimal"', 'import_package = "a-b"', "package name"),
        ('schema_dir = "schema"', 'schema_dir = "../outside"', "outside"),
        ('sources = "build/sources.toml"', 'sources = "build/none.toml"', "not found"),
        ('spine_version = "2026.11.0"', 'spine_version = "latest"', "not a version"),
        ('dependencies = ["pandas>=2.2"]', 'dependencies = ["mundi-spine>=1"]', "spine_version"),
        ('dependencies = ["pandas>=2.2"]', 'dependencies = "pandas"', "list of strings"),
        ('version = "2026.11.0"\ndescr', "descr", "version must be a static"),
    ],
)
def test_bad_config_fails(project: Path, old: str, new: str, message: str) -> None:
    edit_config(project, old, new)
    with pytest.raises(PackageError, match=message):
        read_config(project)


def test_config_defaults(project: Path) -> None:
    edit_config(project, 'schema_dir = "schema"\n', "")
    edit_config(project, 'data_dir = "data"\n', "")
    edit_config(project, 'sources = "build/sources.toml"\n', "")
    config = read_config(project)
    assert config.schema_dir == config.data_dir == project.resolve() / "data"
    assert config.sources == project.resolve() / "build" / "sources.toml"
    assert config.package == "mundi-data-minimal"
    assert config.data_version == "2026.11.0"


def test_absent_sources_file_means_no_sources(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    edit_config(project, 'sources = "build/sources.toml"\n', "")
    (project / "build" / "sources.toml").unlink()
    assert read_config(project).sources is None
    # The provenance records still name a source, so the build refuses.
    with pytest.raises(WriterError, match="unknown source_id"):
        build_package(project, output=tmp_path / "data.sqlite")
    (project / "data" / "_prov.csv").write_text("prov,source_id,ref,method\n")
    for name in ("items", "region"):
        header = (project / "data" / f"{name}.csv").read_text().splitlines()[0]
        (project / "data" / f"{name}.csv").write_text(header + "\n")
    (project / "data" / "relation.csv").write_text("child,parent,relation,_prov\n")
    out = build_package(project, output=tmp_path / "data.sqlite")
    with open_built(out) as con:
        assert con.execute("select count(*) from _mundi_sources").fetchone() == (0,)


def test_a_non_editable_build_needs_an_output(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    with pytest.raises(PackageError, match="output"):
        build_package(project)
    assert not (project / IMPORT_PACKAGE / "data.sqlite").exists()


def test_the_failed_build_leaves_the_published_file(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    target = build_package(project, editable=True)
    before = target.read_bytes()
    (project / "data" / "items.csv").write_text("id,n,_prov\nXX-ITEM:A01,1,9\n")  # unknown _prov
    with pytest.raises(WriterError, match="_prov"):
        build_package(project, editable=True)
    assert target.read_bytes() == before


# ------------------------------------------------------- registration in mundi-build


def test_mundi_build_registers_the_plugin_and_the_script() -> None:
    with (TESTS_DIR.parent / "pyproject.toml").open("rb") as handle:
        project = tomllib.load(handle)["project"]
    assert project["entry-points"]["hatch"] == {"mundi": "mundi_build.hatch"}
    assert project["scripts"] == {"mundi-build": "mundi_build.__main__:main"}
    assert any(d.startswith("hatchling") for d in project["dependencies"])


def test_missing_tool_mundi_table_fails(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1"\n')
    with pytest.raises(PackageError, match=r"\[tool.mundi\] table is missing"):
        read_config(tmp_path)


# ------------------------------------------------- review fixes: contents and metadata


def requires_dist(metadata: str) -> list[str]:
    return sorted(
        line.split(":", 1)[1].strip()
        for line in metadata.splitlines()
        if line.startswith("Requires-Dist:")
    )


def test_wheel_excludes_leftovers_and_inputs_from_the_import_package(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    package = project / IMPORT_PACKAGE
    (package / "data.sqlite").write_bytes(b"stale build")
    (package / "data.sqlite.tmp").write_bytes(b"killed build")
    (package / "data.sqlite.tmp-journal").write_bytes(b"journal")
    (package / "data.sqlite-journal").write_bytes(b"journal")
    (package / "inner").mkdir()
    (package / "inner" / "copy.csv").write_text("a\n")
    (package / "inner" / "copy.schema.toml").write_text("x = 1\n")
    (package / "helper.py").write_text('"""Kept."""\n')
    wheel = build_wheel(project, tmp_path / "dist", env)
    with zipfile.ZipFile(wheel) as archive:
        members = archive.namelist()
    assert sorted(n for n in members if n.startswith(IMPORT_PACKAGE + "/")) == [
        f"{IMPORT_PACKAGE}/__init__.py",
        DATA_MEMBER,
        f"{IMPORT_PACKAGE}/helper.py",
    ]
    assert not [n for n in members if n.endswith((".csv", ".schema.toml", ".tmp", "-journal"))]
    # The shipped data.sqlite is the fresh build, not the stale file.
    assert read_meta(extract_data(wheel, tmp_path / "fresh.sqlite"))["build_time"] == EPOCH_ISO
    check_metadata(wheel, root=project)


def test_prepare_metadata_agrees_with_the_final_wheel(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    result = run_hatchling("prepare_metadata_for_build_wheel", project, tmp_path / "meta", env)
    assert result.returncode == 0, result.stderr
    dist_info = tmp_path / "meta" / result.stdout.strip().splitlines()[-1]
    prepared = requires_dist((dist_info / "METADATA").read_text())
    assert not (project / IMPORT_PACKAGE / "data.sqlite").exists()  # nothing was built
    wheel = build_wheel(project, tmp_path / "dist", env)
    assert prepared == requires_dist(wheel_metadata(wheel))
    assert prepared == ["mundi-spine>=2026.11.0", "pandas>=2.2"]


def test_wheel_from_an_sdist_needs_source_date_epoch(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    (project / IMPORT_PACKAGE / "data.sqlite.tmp").write_bytes(b"killed build")
    result = run_hatchling("build_sdist", project, tmp_path / "sdist", env)
    assert result.returncode == 0, result.stderr
    archive_path = tmp_path / "sdist" / result.stdout.strip().splitlines()[-1]
    unpacked = tmp_path / "unpacked"
    with tarfile.open(archive_path) as tar:
        names = tar.getnames()
        tar.extractall(unpacked, filter="data")
    shutil.copytree(SPINE, unpacked / SPINE.name)  # the sdist cannot carry the spine
    assert any(n.endswith("data/items.csv") for n in names)
    assert not any(n.endswith((".sqlite", ".tmp")) for n in names)
    (root,) = (d for d in unpacked.iterdir() if d.name != SPINE.name)
    no_clock = {k: v for k, v in env.items() if k != "SOURCE_DATE_EPOCH"}
    failed = run_hatchling("build_wheel", root, tmp_path / "w1", no_clock)
    assert failed.returncode != 0
    assert "SOURCE_DATE_EPOCH" in failed.stderr
    wheel = build_wheel(root, tmp_path / "w2", env)
    check_metadata(wheel, root=root)
    direct = build_wheel(project, tmp_path / "w3", env)
    assert (
        extract_data(wheel, tmp_path / "a.sqlite").read_bytes()
        == extract_data(direct, tmp_path / "b.sqlite").read_bytes()
    )


def test_a_crlf_csv_fails_naming_the_file(project: Path, tmp_path: Path) -> None:
    csv = project / "data" / "items.csv"
    csv.write_bytes(csv.read_bytes().replace(b"\n", b"\r\n"))
    with pytest.raises(PackageError, match=r"data/items\.csv: found CR"):
        build_package(project, output=tmp_path / "data.sqlite")


# ----------------------------------------------------- validation and the spine root


def spine_of(project: Path) -> Path:
    return project.parent / SPINE.name


def test_validation_errors_abort_the_build_with_the_rule_id(
    project: Path, tmp_path: Path, env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    items = project / "data" / "items.csv"
    items.write_text(items.read_text() + "XX-OTHER:A09,90,1\n")
    with pytest.raises(PackageError, match=r"\[id_namespace\]"):
        build_package(project, output=tmp_path / "data.sqlite")
    assert not (tmp_path / "data.sqlite").exists()
    result = run_hatchling("build_wheel", project, tmp_path / "dist", env)
    assert result.returncode != 0
    assert "id_namespace" in result.stderr
    assert not list((tmp_path / "dist").glob("*.whl"))


def test_the_spine_tables_reach_the_validators(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    relation = project / "data" / "relation.csv"
    relation.write_text(relation.read_text().replace("BR-DF", "BR-XX"))  # not a spine region
    with pytest.raises(PackageError, match=r"\[reachability\]"):
        build_package(project, output=tmp_path / "data.sqlite")
    relation.write_text(relation.read_text().replace("BR-XX", "BR-DF"))
    reserved = spine_of(project) / "data" / "reserved_tags.csv"
    reserved.write_text(reserved.read_text() + "ITEM,Taken.,1\n")
    with pytest.raises(PackageError, match=r"\[namespace_reserved_tag\]"):
        build_package(project, output=tmp_path / "data.sqlite")


def test_validation_warnings_surface(
    project: Path, tmp_path: Path, env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without a spine relation table the territorial_overlap pairs are unknown.
    for name in ("data/relation.csv", "schema/relation.schema.toml"):
        (spine_of(project) / name).unlink()
    schema = project / "schema" / "items.schema.toml"
    schema.write_text('fill_policy = "sum_children(default)"\n' + schema.read_text())
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    with pytest.warns(MundiBuildWarning, match="not_checked"):
        build_package(project, output=tmp_path / "data.sqlite")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        build_package(copy_project(tmp_path / "clean" / "proj"), output=tmp_path / "clean.sqlite")
    result = run_hatchling("build_wheel", project, tmp_path / "dist", env)
    assert result.returncode == 0, result.stderr
    assert "MundiBuildWarning" in result.stderr
    assert "territorial_overlap pairs are unknown" in result.stderr


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('spine_root = "../spine_minimal"\n', "", "spine_root is required"),
        ('mundi-spine = "2026.11.0"', 'mundi-spine = "2025.1.0"', r"built_against.*must equal"),
        ('provider = "minimal"', 'provider = "mundi"', "the spine itself"),
    ],
)
def test_bad_spine_root_config_fails(project: Path, old: str, new: str, message: str) -> None:
    edit_config(project, old, new)
    with pytest.raises(PackageError, match=message):
        read_config(project)


def test_the_spine_may_not_set_spine_version(tmp_path: Path) -> None:
    spine = copy_project(tmp_path / "spine", source=SPINE)
    edit_config(
        spine,
        'sources = "build/sources.toml"\n',
        'sources = "build/sources.toml"\nspine_version = "2026.11.0"\n',
    )
    with pytest.raises(PackageError, match="the spine itself"):
        read_config(spine)


def test_spine_root_needs_spine_version(project: Path) -> None:
    edit_config(project, 'mundi-spine = "2026.11.0"\n', "")
    edit_config(project, 'spine_version = "2026.11.0"\n', "")
    with pytest.raises(PackageError, match="spine_root needs spine_version"):
        read_config(project)


def test_the_spine_itself_may_not_set_spine_root(tmp_path: Path) -> None:
    spine = copy_project(tmp_path / "spine", source=SPINE)
    assert read_config(spine).spine_root is None
    edit_config(spine, 'sources = "build/sources.toml"\n', 'spine_root = "."\n')
    with pytest.raises(PackageError, match="the spine itself"):
        read_config(spine)


def test_built_against_may_list_the_spine_version_only(project: Path) -> None:
    assert read_config(project).spine_root == spine_of(project).resolve()
    edit_config(project, 'spine_version = "2026.11.0"\n', 'spine_version = "2026.11"\n')
    with pytest.raises(PackageError, match="must equal"):  # "2026.11.0" is not "2026.11"
        read_config(project)


def test_a_spine_of_another_version_fails_naming_both(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    edit_config(spine_of(project), 'version = "2026.11.0"', 'version = "2026.12.0"')
    with pytest.raises(PackageError, match=r"2026\.11\.0.*2026\.12\.0"):
        build_package(project, output=tmp_path / "data.sqlite")


def test_a_missing_or_wrong_spine_root_fails(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    edit_config(project, '"../spine_minimal"', '"../nowhere"')
    with pytest.raises(PackageError, match="cannot read"):
        build_package(project, output=tmp_path / "data.sqlite")
    edit_config(project, '"../nowhere"', '"."')  # a package that is not the spine
    with pytest.raises(PackageError, match="must be the spine package"):
        build_package(project, output=tmp_path / "data.sqlite")


# ------------------------------------------------------------- required excludes


WHEEL_BLOCK = """exclude = [
    "/mundi_data_minimal/**/*.csv",
    "/mundi_data_minimal/**/*.schema.toml",
    "/mundi_data_minimal/**/*.tmp",
    "/mundi_data_minimal/**/*-journal",
    "/mundi_data_minimal/data.sqlite",
]
"""


def test_a_wheel_without_the_required_excludes_fails_with_the_snippet(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    edit_config(project, WHEEL_BLOCK, 'exclude = ["/mundi_data_minimal/**/*.tmp"]\n')
    result = run_hatchling("build_wheel", project, tmp_path / "dist", env)
    assert result.returncode != 0
    assert "PackageError" in result.stderr
    assert "[tool.hatch.build.targets.wheel]" in result.stderr
    for pattern in ("*.csv", "*.schema.toml", "*-journal", "data.sqlite"):
        assert f'"/mundi_data_minimal/**/{pattern}",' in result.stderr or (
            f'"/mundi_data_minimal/{pattern}",' in result.stderr
        )
    assert not list((tmp_path / "dist").glob("*.whl"))
    # The snippet it prints is the fix: pasting it makes the build pass.
    edit_config(project, 'exclude = ["/mundi_data_minimal/**/*.tmp"]\n', WHEEL_BLOCK)
    build_wheel(project, tmp_path / "dist2", env)


def test_no_exclude_at_all_fails_for_wheel_and_sdist(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    pyproject = project / "pyproject.toml"
    text = pyproject.read_text()
    start = text.index("exclude = [")
    stop = text.index("[tool.hatch.build.hooks.mundi]")
    pyproject.write_text(text[:start].rstrip() + "\n\n" + text[stop:])
    wheel = run_hatchling("build_wheel", project, tmp_path / "w", env)
    assert wheel.returncode != 0
    assert "[tool.hatch.build.targets.wheel]" in wheel.stderr
    sdist = run_hatchling("build_sdist", project, tmp_path / "s", env)
    assert sdist.returncode != 0
    assert "[tool.hatch.build.targets.sdist]" in sdist.stderr
    assert "data.sqlite" in sdist.stderr


def test_the_global_exclude_counts_when_the_target_has_none(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    edit_config(project, WHEEL_BLOCK, "")
    edit_config(
        project, "[tool.hatch.build.targets.sdist]\n", "[tool.hatch.build.targets.sdist.x]\n"
    )
    pyproject = project / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text().replace(
            "[tool.hatch.build.targets.wheel]",
            "[tool.hatch.build]\n" + WHEEL_BLOCK + "\n[tool.hatch.build.targets.wheel]",
        )
    )
    wheel = build_wheel(project, tmp_path / "dist", env)
    with zipfile.ZipFile(wheel) as archive:
        assert not [n for n in archive.namelist() if n.endswith(".csv")]


# ------------------------------------------------------------------------- edge_hash


def relation_frame(rows: list[tuple[str, str, str]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["child", "parent", "relation"]).astype("string")


def test_edge_hash_is_the_sha256_of_the_sorted_default_lines() -> None:
    frame = relation_frame(
        [
            ("BR-DF", "BR", "default"),
            ("BR", "XX", "default"),
            ("BR", "XAS", "continent"),
            ("BR", "XEU", "continent"),
        ]
    )
    expected = hashlib.sha256(b"BR\tXX\nBR-DF\tBR\n").hexdigest()
    assert edge_hash(frame) == expected
    assert edge_hash(frame.iloc[::-1]) == expected


def test_edge_hash_ignores_other_relations_and_follows_default_edges() -> None:
    base = [("BR", "XX", "default"), ("BR-DF", "BR", "default")]
    plain = edge_hash(relation_frame(base))
    assert edge_hash(relation_frame([*base, ("BR", "XAS", "continent")])) == plain
    assert edge_hash(relation_frame([("BR", "XX", "default"), ("BR-DF", "XX", "default")])) != plain
    empty = edge_hash(relation_frame([("BR", "XAS", "continent")]))
    assert empty == hashlib.sha256(b"").hexdigest()


def test_the_spine_records_its_edge_hash_and_a_package_copies_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pkg = copy_project(tmp_path / "pkg")
    spine = tmp_path / SPINE.name
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    spine_file = build_package(spine, output=tmp_path / "spine.sqlite")
    package_file = build_package(pkg, output=tmp_path / "pkg.sqlite")
    expected = hashlib.sha256(b"BR\tXX\nBR-DF\tBR\n").hexdigest()
    assert read_meta(spine_file)["edge_hash"] == expected
    assert read_meta(package_file)["edge_hash"] == expected
