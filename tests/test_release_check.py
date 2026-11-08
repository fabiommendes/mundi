"""Tests for ``scripts/release_check.py`` and the structure of ``.github/workflows/release.yml``.

The checks run on synthetic wheels and sdists (each check fails on a broken fixture) and,
when ``uv`` can build offline, on real wheels of ``mundi-spine``. The workflow cannot run
here, so its YAML is parsed and its structure asserted: triggers, jobs, ``needs``,
permissions and environment.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from mundi_build.hatch import PackageConfig, build_package, read_config

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "packages" / "mundi-build" / "tests" / "fixtures"
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
EPOCH = 1_700_000_000


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "release_check", ROOT / "scripts" / "release_check.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["release_check"] = module
    spec.loader.exec_module(module)
    return module


rc = load_script()


# --------------------------------------------------------------------- fixtures


@pytest.fixture(autouse=True)
def epoch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Building a data.sqlite needs SOURCE_DATE_EPOCH."""
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[PackageConfig, Path]:
    """The fixture data package and its built ``data.sqlite`` (built once)."""
    root = tmp_path_factory.mktemp("pkg")
    ignore = shutil.ignore_patterns("data.sqlite*", "__pycache__")
    shutil.copytree(FIXTURES / "spine_minimal", root / "spine_minimal", ignore=ignore)
    shutil.copytree(FIXTURES / "pkg_minimal", root / "proj", ignore=ignore)
    config = read_config(root / "proj")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
        return config, build_package(config.root, output=root / "data.sqlite")


@pytest.fixture
def data_dist(monkeypatch: pytest.MonkeyPatch, built: tuple[PackageConfig, Path]) -> Any:
    """The fixture package registered as a wheel-only data distribution."""
    config, _ = built
    dist = rc.Distribution(config.package, "proj", wheel_only=True, data=True)
    monkeypatch.setattr(rc, "DISTRIBUTIONS", (*rc.DISTRIBUTIONS, dist))
    return dist


def metadata_text(
    name: str, version: str, *requires: str, extra: str = "", content_type: str = ""
) -> str:
    lines = ["Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}"]
    lines += [f"Requires-Dist: {r}" for r in requires]
    if content_type:
        lines.append(f"Description-Content-Type: {content_type}")
    return "\n".join(lines) + "\n" + extra


def data_wheel(
    directory: Path,
    built: tuple[PackageConfig, Path],
    *,
    metadata: str | None = None,
    members: dict[str, bytes] | None = None,
    padding: int = 0,
) -> Path:
    config, sqlite = built
    directory.mkdir(parents=True, exist_ok=True)
    wheel = directory / f"{config.import_package}-{config.data_version}-py3-none-any.whl"
    text = metadata or metadata_text(
        config.package, config.data_version, f"mundi-spine>={config.spine_version}"
    )
    with zipfile.ZipFile(wheel, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(sqlite, f"{config.import_package}/data.sqlite")
        archive.writestr(f"{config.import_package}-{config.data_version}.dist-info/METADATA", text)
        for name, content in (members or {}).items():
            archive.writestr(name, content)
        if padding:
            archive.writestr("padding.bin", b"\0" * padding)
    return wheel


def core_wheel(directory: Path, metadata: str, *, members: dict[str, bytes] | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    wheel = directory / "mundi-1.0.0a1-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("mundi/__init__.py", "")
        archive.writestr("mundi-1.0.0a1.dist-info/METADATA", metadata)
        for name, content in (members or {}).items():
            archive.writestr(name, content)
    return wheel


def core_sdist(directory: Path, metadata: str, *, members: dict[str, bytes] | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    sdist = directory / "mundi-1.0.0a1.tar.gz"
    files = {"mundi-1.0.0a1/PKG-INFO": metadata.encode(), **(members or {})}
    with tarfile.open(sdist, "w:gz") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            info.mtime = EPOCH
            archive.addfile(info, io.BytesIO(content))
    return sdist


GOOD_CORE = metadata_text("mundi", "1.0.0a1", "pandas>=2.2", "mundi-spine>=2026.11.0")


@pytest.fixture
def core(tmp_path: Path) -> tuple[Path, Path]:
    """A good ``mundi`` release: ``(dist, rebuild)`` with identical wheel and sdist."""
    for name in ("dist", "rebuild"):
        core_wheel(tmp_path / name, GOOD_CORE)
        core_sdist(tmp_path / name, GOOD_CORE)
    return tmp_path / "dist", tmp_path / "rebuild"


@pytest.fixture
def data(tmp_path: Path, built: tuple[PackageConfig, Path], data_dist: Any) -> tuple[Path, Path]:
    """A good data release: ``(dist, rebuild)``."""
    for name in ("dist", "rebuild"):
        data_wheel(tmp_path / name, built)
    return tmp_path / "dist", tmp_path / "rebuild"


def tag_of(built: tuple[PackageConfig, Path]) -> str:
    config, _ = built
    return f"{config.package}/v{config.data_version}"


# --------------------------------------------------------------------- good path


def test_a_good_data_release_passes(
    data: tuple[Path, Path], built: tuple[PackageConfig, Path]
) -> None:
    config, _ = built
    assert rc.check_release(data[0], config.package, tag_of(built), data[1]) == []


def test_a_good_core_release_passes(core: tuple[Path, Path]) -> None:
    assert rc.check_release(core[0], "mundi", "mundi/v1.0.0a1", core[1]) == []


def test_the_cli_exits_0_on_a_good_release_and_1_on_a_bad_one(
    core: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    args = [str(core[0]), "--package", "mundi", "--source", str(core[0]), "--rebuild-dir"]
    assert rc.main([*args, str(core[1]), "--tag", "mundi/v1.0.0a1"]) == 0
    assert rc.main([*args, str(core[1]), "--tag", "mundi/v1.0.0a2"]) == 1
    assert "differs from the tag version" in capsys.readouterr().err


# --------------------------------------------------------------- each check fails


def test_data_metadata_floor_must_equal_built_against_spine(
    tmp_path: Path, built: tuple[PackageConfig, Path], data_dist: Any
) -> None:
    config, _ = built
    for name in ("dist", "rebuild"):
        text = metadata_text(config.package, config.data_version, "mundi-spine>=2026.1.0")
        data_wheel(tmp_path / name, built, metadata=text)
    problems = rc.check_release(
        tmp_path / "dist", config.package, tag_of(built), tmp_path / "rebuild"
    )
    assert any("Requires-Dist for mundi-spine" in p for p in problems)


def test_data_metadata_name_must_agree_with_the_data(
    tmp_path: Path, built: tuple[PackageConfig, Path], data_dist: Any
) -> None:
    config, _ = built
    for name in ("dist", "rebuild"):
        text = metadata_text("mundi-data-other", config.data_version, "mundi-spine>=2026.11.0")
        data_wheel(tmp_path / name, built, metadata=text)
    problems = rc.check_release(
        tmp_path / "dist", config.package, tag_of(built), tmp_path / "rebuild"
    )
    assert any("Name 'mundi-data-other'" in p for p in problems)


@pytest.mark.parametrize(
    "member",
    ["pkg/data/regions.csv", "pkg/schema/x.schema.toml", "pkg/data.sqlite-journal", "pkg/x.tmp"],
)
def test_stray_files_in_a_data_wheel_fail(
    tmp_path: Path, built: tuple[PackageConfig, Path], data_dist: Any, member: str
) -> None:
    config, _ = built
    for name in ("dist", "rebuild"):
        data_wheel(tmp_path / name, built, members={member: b"x"})
    problems = rc.check_release(
        tmp_path / "dist", config.package, tag_of(built), tmp_path / "rebuild"
    )
    assert any(f"contains {member}" in p for p in problems)


def test_stray_files_in_the_sdist_fail(tmp_path: Path) -> None:
    for name in ("dist", "rebuild"):
        core_wheel(tmp_path / name, GOOD_CORE)
        core_sdist(tmp_path / name, GOOD_CORE, members={"mundi-1.0.0a1/mundi/t.csv": b"a,b\n"})
    problems = rc.check_release(tmp_path / "dist", "mundi", "mundi/v1.0.0a1", tmp_path / "rebuild")
    assert any("mundi-1.0.0a1.tar.gz: contains" in p and "t.csv" in p for p in problems)


def test_a_wheel_over_the_size_budget_fails(
    tmp_path: Path,
    built: tuple[PackageConfig, Path],
    data_dist: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, _ = built
    monkeypatch.setattr(rc, "SIZE_BUDGET", 1000)
    for name in ("dist", "rebuild"):
        data_wheel(tmp_path / name, built, padding=2000)
    problems = rc.check_release(
        tmp_path / "dist", config.package, tag_of(built), tmp_path / "rebuild"
    )
    assert any("exceed the budget" in p for p in problems)


def test_a_core_release_without_a_spine_floor_fails(tmp_path: Path) -> None:
    text = metadata_text("mundi", "1.0.0a1", "pandas>=2.2", "mundi-spine")
    for name in ("dist", "rebuild"):
        core_wheel(tmp_path / name, text)
        core_sdist(tmp_path / name, text)
    problems = rc.check_release(tmp_path / "dist", "mundi", "mundi/v1.0.0a1", tmp_path / "rebuild")
    assert sum("no 'mundi-spine>=<floor>'" in p for p in problems) == 2  # wheel and sdist


def test_an_exact_spine_pin_fails(tmp_path: Path) -> None:
    text = metadata_text("mundi", "1.0.0a1", "mundi-spine>=2026.11.0,==2026.11.0")
    for name in ("dist", "rebuild"):
        core_wheel(tmp_path / name, text)
        core_sdist(tmp_path / name, text)
    problems = rc.check_release(tmp_path / "dist", "mundi", "mundi/v1.0.0a1", tmp_path / "rebuild")
    assert any("exact pin" in p for p in problems)


def test_a_version_that_differs_from_the_tag_fails(core: tuple[Path, Path]) -> None:
    problems = rc.check_release(core[0], "mundi", "mundi/v1.0.0a2", core[1])
    assert sum("differs from the tag version" in p for p in problems) == 2


def test_the_tag_version_is_compared_as_pep_440(core: tuple[Path, Path]) -> None:
    assert rc.check_release(core[0], "mundi", "mundi/v1.0.0alpha1", core[1]) == []


def test_a_wheel_that_differs_in_the_second_build_fails(core: tuple[Path, Path]) -> None:
    core_wheel(core[1], GOOD_CORE, members={"mundi/extra.py": b"# clock\n"})
    problems = rc.check_release(core[0], "mundi", "mundi/v1.0.0a1", core[1])
    assert any("second build of the same tag differs" in p for p in problems)


def test_a_missing_second_build_fails(core: tuple[Path, Path]) -> None:
    (core[1] / "mundi-1.0.0a1.tar.gz").unlink()
    problems = rc.check_release(core[0], "mundi", "mundi/v1.0.0a1", core[1])
    assert any("missing from the second build" in p for p in problems)


def test_invalid_core_metadata_fails(tmp_path: Path) -> None:
    text = metadata_text(
        "mundi",
        "1.0.0a1",
        "mundi-spine>=2026.11.0",
        "not a requirement !!",
        content_type="text/html",
    )
    for name in ("dist", "rebuild"):
        core_wheel(tmp_path / name, text)
        core_sdist(tmp_path / name, text)
    problems = rc.check_release(tmp_path / "dist", "mundi", "mundi/v1.0.0a1", tmp_path / "rebuild")
    assert any("invalid Requires-Dist" in p for p in problems)
    assert any("Description-Content-Type" in p for p in problems)


def test_a_wrong_distribution_name_fails(tmp_path: Path) -> None:
    text = metadata_text("other", "1.0.0a1", "mundi-spine>=2026.11.0")
    for name in ("dist", "rebuild"):
        core_wheel(tmp_path / name, text)
        core_sdist(tmp_path / name, text)
    problems = rc.check_release(tmp_path / "dist", "mundi", "mundi/v1.0.0a1", tmp_path / "rebuild")
    assert any("Name 'other'" in p for p in problems)


def test_a_data_release_with_an_sdist_fails(
    data: tuple[Path, Path], built: tuple[PackageConfig, Path]
) -> None:
    config, _ = built
    core_sdist(data[0], GOOD_CORE)
    core_sdist(data[1], GOOD_CORE)
    problems = rc.check_release(data[0], config.package, tag_of(built), data[1])
    assert any("ships wheels only" in p for p in problems)


def test_a_core_release_without_an_sdist_fails(core: tuple[Path, Path]) -> None:
    (core[0] / "mundi-1.0.0a1.tar.gz").unlink()
    problems = rc.check_release(core[0], "mundi", "mundi/v1.0.0a1", core[1])
    assert any("expected one sdist" in p for p in problems)


def test_a_stray_file_in_the_dist_directory_fails(core: tuple[Path, Path]) -> None:
    (core[0] / "notes.txt").write_text("x")
    problems = rc.check_release(core[0], "mundi", "mundi/v1.0.0a1", core[1])
    assert any("unexpected files" in p for p in problems)


def test_the_gitignore_that_uv_build_writes_is_not_an_artifact(core: tuple[Path, Path]) -> None:
    (core[0] / ".gitignore").write_text("*\n")
    assert rc.check_release(core[0], "mundi", "mundi/v1.0.0a1", core[1]) == []


@pytest.mark.parametrize(
    ("package", "tag", "message"),
    [
        ("mundi", "mundi-spine/v2026.11.0", "is for mundi-spine, not for mundi"),
        ("mundi", "mundi/1.0.0a1", "is not '<package>/v<version>'"),
        ("mundi", "mundi/vbanana", "not a PEP 440 version"),
        ("mundi", "mundi-build/v0.0.0", "not a releasable distribution"),
    ],
)
def test_bad_tags_and_packages_fail(
    core: tuple[Path, Path], package: str, tag: str, message: str
) -> None:
    assert any(message in p for p in rc.check_release(core[0], package, tag, core[1]))


def test_mundi_build_is_never_releasable() -> None:
    with pytest.raises(rc.ReleaseError, match="not a releasable"):
        rc.distribution("mundi-build")
    assert [d.name for d in rc.DISTRIBUTIONS] == ["mundi-spine", "mundi", "mundi-data-un"]
    assert [d.wheel_only for d in rc.DISTRIBUTIONS] == [True, False, True]


# ------------------------------------------------------------------------- plan


def test_the_dry_run_plan_has_the_three_distributions_in_release_order() -> None:
    matrix = rc.plan(None)
    assert [e["package"] for e in matrix["include"]] == ["mundi-spine", "mundi", "mundi-data-un"]
    assert [e["wheel_only"] for e in matrix["include"]] == [True, False, True]
    for entry in matrix["include"]:
        assert str(entry["tag"]).startswith(f"{entry['package']}/v")


def test_a_tag_plan_has_its_package_only(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "mundi"\nversion = "1.0.0a1"\n')
    assert rc.plan("mundi/v1.0.0a1", tmp_path) == {
        "include": [
            {"package": "mundi", "tag": "mundi/v1.0.0a1", "version": "1.0.0a1", "wheel_only": False}
        ]
    }


def test_a_tag_that_differs_from_pyproject_fails_the_plan(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "mundi"\nversion = "1.0.0a1"\n')
    with pytest.raises(rc.ReleaseError, match="pyproject.toml says 1.0.0a1"):
        rc.plan("mundi/v1.0.0", tmp_path)


def test_the_plan_cli_prints_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert rc.main(["--plan"]) == 0
    assert len(json.loads(capsys.readouterr().out)["include"]) == 3
    assert rc.main(["--plan", "mundi-build/v0.0.0"]) == 1


# ------------------------------------------------------------ real built wheels


@pytest.fixture(scope="module")
def spine_builds(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Path, Path]]:
    """Two real builds of ``mundi-spine`` with ``uv build`` (offline: workspace and cache)."""
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    base = tmp_path_factory.mktemp("real")
    for name in ("dist", "rebuild"):
        run = subprocess.run(
            [
                uv,
                "build",
                "--package",
                "mundi-spine",
                "--wheel",
                "--offline",
                "--out-dir",
                str(base / name),
            ],
            cwd=ROOT,
            env={**os.environ, "SOURCE_DATE_EPOCH": str(EPOCH)},
            capture_output=True,
            text=True,
            check=False,
        )
        if run.returncode != 0:
            pytest.skip(f"uv build cannot run offline here: {run.stderr[-300:]}")
    yield base / "dist", base / "rebuild"


def spine_tag() -> str:
    with (ROOT / "packages" / "mundi-spine" / "pyproject.toml").open("rb") as handle:
        return f"mundi-spine/v{tomllib.load(handle)['project']['version']}"


def test_a_real_spine_wheel_passes(spine_builds: tuple[Path, Path]) -> None:
    source = ROOT / "packages" / "mundi-spine"
    assert (
        rc.check_release(
            spine_builds[0], "mundi-spine", spine_tag(), spine_builds[1], source=source
        )
        == []
    )


def test_a_real_spine_wheel_fails_with_a_stray_csv(
    spine_builds: tuple[Path, Path], tmp_path: Path
) -> None:
    (wheel,) = list(spine_builds[0].glob("*.whl"))
    broken = tmp_path / "dist"
    broken.mkdir()
    with zipfile.ZipFile(wheel) as source, zipfile.ZipFile(broken / wheel.name, "w") as target:
        for item in source.infolist():
            target.writestr(item, source.read(item.filename))
        target.writestr("mundi_spine/data/regions.csv", "a\n")
    problems = rc.check_release(broken, "mundi-spine", spine_tag(), spine_builds[1])
    assert any("regions.csv" in p for p in problems)
    assert any("differs" in p for p in problems)


# ------------------------------------------------------------- workflow structure


def _scalar(text: str) -> Any:
    text = text.strip()
    if text[:1] == text[-1:] and text[:1] in "\"'" and len(text) >= 2:
        return text[1:-1]
    if text.startswith("[") and text.endswith("]"):
        return [_scalar(p) for p in text[1:-1].split(",") if p.strip()]
    if text.isdigit():
        return int(text)
    return {"true": True, "false": False}.get(text, text)


def parse_yaml(text: str) -> Any:
    """A parser for the YAML subset ``release.yml`` is written in (PyYAML is not a dependency).

    Block mappings, block sequences (of scalars or mappings), ``|`` literal blocks, quoted and
    plain scalars, flow lists on one line, full-line comments. ``test_the_yaml_subset_parser...``
    compares it with PyYAML when that is installed.
    """
    lines = [
        (len(raw) - len(raw.lstrip(" ")), raw.strip(), raw)
        for raw in text.splitlines()
        if raw.strip() and not raw.lstrip().startswith("#")
    ]
    position = 0

    def block(indent: int) -> Any:
        return sequence(indent) if lines[position][1].startswith("- ") else mapping(indent)

    def sequence(indent: int) -> list[Any]:
        nonlocal position
        items: list[Any] = []
        while (
            position < len(lines)
            and lines[position][0] == indent
            and lines[position][1].startswith("- ")
        ):
            rest = lines[position][1][2:]
            if re.match(r"[\w.\-/]+:( |$)", rest):
                lines[position] = (indent + 2, rest, " " * (indent + 2) + rest)
                items.append(mapping(indent + 2))
            else:
                items.append(_scalar(rest))
                position += 1
        return items

    def mapping(indent: int) -> dict[str, Any]:
        nonlocal position
        result: dict[str, Any] = {}
        while position < len(lines) and lines[position][0] == indent:
            match = re.fullmatch(r"([\w.\-/]+):(?: (.*))?", lines[position][1])
            assert match, f"cannot parse {lines[position][1]!r}"
            key, value = match.group(1), (match.group(2) or "").strip()
            position += 1
            if value == "|":
                body: list[str] = []
                while position < len(lines) and lines[position][0] > indent:
                    body.append(lines[position][2])
                    position += 1
                width = min(len(b) - len(b.lstrip(" ")) for b in body)
                result[key] = "\n".join(b[width:] for b in body) + "\n"
            elif value:
                result[key] = _scalar(value)
            elif position < len(lines) and lines[position][0] > indent:
                result[key] = block(lines[position][0])
            else:
                result[key] = None
        return result

    return block(lines[0][0])


def workflow() -> dict[str, Any]:
    parsed = parse_yaml(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    return parsed


def test_the_yaml_subset_parser_agrees_with_pyyaml_when_installed() -> None:
    yaml = pytest.importorskip("yaml")
    expected = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    expected["on"] = expected.pop(True)
    assert workflow() == expected


def test_the_workflow_triggers_on_the_three_tag_prefixes_and_on_dispatch() -> None:
    on = workflow()["on"]
    assert sorted(on["push"]["tags"]) == ["mundi-data-un/v*", "mundi-spine/v*", "mundi/v*"]
    assert "branches" not in on["push"]
    assert "tag" in on["workflow_dispatch"]["inputs"]


def test_the_jobs_and_their_dependencies() -> None:
    jobs = workflow()["jobs"]
    assert set(jobs) == {"plan", "build", "publish"}
    assert jobs["build"]["needs"] == "plan"
    assert jobs["publish"]["needs"] == "build"
    assert "needs" not in jobs["plan"]


def test_only_the_publish_job_can_write_the_oidc_token() -> None:
    flow = workflow()
    assert flow["permissions"] == {"contents": "read"}
    assert flow["jobs"]["publish"]["permissions"] == {"id-token": "write"}
    for name in ("plan", "build"):
        assert "permissions" not in flow["jobs"][name]
    assert "id-token" not in json.dumps({k: v for k, v in flow.items() if k != "jobs"})


def test_publish_uses_the_pypi_environment_trusted_publishing_and_never_runs_in_a_dry_run() -> None:
    publish = workflow()["jobs"]["publish"]
    assert publish["environment"] == "pypi"
    assert publish["if"] == "github.event_name == 'push'"
    uses = [step["uses"] for step in publish["steps"] if "uses" in step]
    assert "pypa/gh-action-pypi-publish@release/v1" in uses
    publisher = next(s for s in publish["steps"] if s.get("uses", "").startswith("pypa/"))
    assert "with" not in publisher  # no token, no password: trusted publishing


def test_build_checks_builds_and_uploads_without_publishing() -> None:
    build = workflow()["jobs"]["build"]
    text = json.dumps(build)
    assert "environment" not in build
    assert "pypa/gh-action-pypi-publish" not in text
    runs = "\n".join(step.get("run", "") for step in build["steps"])
    assert "sh scripts/check.sh" in runs
    assert "git log -1 --format=%ct" in runs
    assert "uv build --package" in runs
    assert "scripts/release_check.py" in runs
    assert build["strategy"]["matrix"] == "${{ fromJSON(needs.plan.outputs.matrix) }}"
    assert (
        build["steps"][0]["with"]["fetch-depth"] == "0"
        or build["steps"][0]["with"]["fetch-depth"] == 0
    )
    assert any(s.get("uses", "").startswith("actions/upload-artifact@") for s in build["steps"])


def test_the_workflow_does_not_hard_code_the_repository() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "<OWNER>/<REPO>" in text
    assert "github.com/" not in text
    assert "pydemic" not in text
    for line in text.splitlines():
        if not line.lstrip().startswith("#"):
            assert "<OWNER>" not in line


def test_untrusted_values_are_passed_through_env_not_interpolated_into_scripts() -> None:
    for job in workflow()["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), step


def test_the_packages_are_the_ones_of_the_workspace() -> None:
    for dist in rc.DISTRIBUTIONS:
        assert (ROOT / dist.directory / "pyproject.toml").is_file()
