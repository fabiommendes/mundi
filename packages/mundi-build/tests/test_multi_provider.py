"""Tests for a data distribution that ships several providers (``multi_minimal``).

The fixture lists two providers as ``[[tool.mundi.providers]]`` entries, each with its own
dotted import package, tables and sources. Wheels are built by hatchling's own API in a
subprocess, as in ``test_hatch.py``.
"""

import os
import shutil
import subprocess
import sys
import zipfile
from importlib.metadata import entry_points
from pathlib import Path

import mundi_build
import pytest
from mundi_build.hatch import (
    PackageError,
    build_distribution,
    build_package,
    check_metadata,
    read_config,
    read_configs,
)
from mundi_build.writer import open_built, read_meta

TESTS_DIR = Path(__file__).parent
MULTI = TESTS_DIR / "fixtures" / "multi_minimal"
SPINE = TESTS_DIR / "fixtures" / "spine_minimal"
EPOCH = 1_700_000_000
ALPHA_MEMBER = "mundi_data_multi/alpha/data.sqlite"
BETA_MEMBER = "mundi_data_multi/beta/data.sqlite"
BUILD_SNIPPET = "import sys, hatchling.build as b; print(getattr(b, sys.argv[2])(sys.argv[1]))"


def copy_project(destination: Path) -> Path:
    """Copy the fixture distribution; it finds its spine at ``../spine_minimal``."""
    ignore = shutil.ignore_patterns("data.sqlite*", "__pycache__")
    shutil.copytree(MULTI, destination, ignore=ignore)
    sibling = destination.parent / SPINE.name
    if not sibling.exists():
        shutil.copytree(SPINE, sibling, ignore=ignore)
    return destination


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return copy_project(tmp_path / "multi")


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    entries = [str(Path(mundi_build.__file__).parent.parent)]
    if "mundi" not in {e.name for e in entry_points(group="hatch")}:
        dist_info = tmp_path / "shim" / "mundi_build_shim-0.dist-info"
        dist_info.mkdir(parents=True)
        (dist_info / "METADATA").write_text(
            "Metadata-Version: 2.1\nName: mundi-build-shim\nVersion: 0\n"
        )
        (dist_info / "entry_points.txt").write_text("[hatch]\nmundi = mundi_build.hatch\n")
        entries.append(str(dist_info.parent))
    base = {k: v for k, v in os.environ.items() if k != "SOURCE_DATE_EPOCH"}
    paths = [*entries, *filter(None, [base.get("PYTHONPATH")])]
    return {**base, "PYTHONPATH": os.pathsep.join(paths), "SOURCE_DATE_EPOCH": str(EPOCH)}


def run_wheel(
    project: Path, out: Path, env: dict[str, str], *, kind: str = "wheel"
) -> subprocess.CompletedProcess[str]:
    out.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [sys.executable, "-c", BUILD_SNIPPET, str(out), f"build_{kind}"],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def build_wheel(project: Path, out: Path, env: dict[str, str]) -> Path:
    result = run_wheel(project, out, env)
    assert result.returncode == 0, result.stderr
    return out / result.stdout.strip().splitlines()[-1]


def edit_config(project: Path, old: str, new: str) -> None:
    pyproject = project / "pyproject.toml"
    text = pyproject.read_text()
    assert old in text
    pyproject.write_text(text.replace(old, new))


@pytest.fixture(autouse=True)
def epoch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))


# ------------------------------------------------------------------------ config


def test_read_configs_returns_one_config_per_provider(project: Path) -> None:
    alpha, beta = read_configs(project)
    assert (alpha.provider, alpha.import_package) == ("alpha", "mundi_data_multi.alpha")
    assert (beta.provider, beta.import_package) == ("beta", "mundi_data_multi.beta")
    assert alpha.data_dir == project.resolve() / "alpha" / "data"
    assert beta.schema_dir == project.resolve() / "beta" / "schema"
    assert beta.sources == project.resolve() / "beta" / "sources.toml"
    assert alpha.data_path == project.resolve() / "mundi_data_multi" / "alpha" / "data.sqlite"
    assert beta.wheel_member == BETA_MEMBER
    for config in (alpha, beta):  # the distribution-wide keys repeat
        assert config.package == "mundi-data-multi"
        assert config.spine_version == "2026.11.0"
        assert config.dependencies == ("pandas>=2.2",)
        assert config.built_against == {"mundi-spine": "2026.11.0"}


def test_read_config_needs_a_name_when_there_are_several(project: Path) -> None:
    with pytest.raises(PackageError, match=r"2 providers \(alpha, beta\); name one"):
        read_config(project)
    assert read_config(project, "beta").provider == "beta"
    with pytest.raises(PackageError, match="no provider 'gamma'"):
        read_config(project, "gamma")


def test_the_single_form_is_unchanged(tmp_path: Path) -> None:
    spine = SPINE
    (config,) = read_configs(spine)
    assert config == read_config(spine)
    assert (config.provider, config.import_package) == ("mundi", "mundi_spine")
    assert config.data_path == spine.resolve() / "mundi_spine" / "data.sqlite"
    assert config.wheel_member == "mundi_spine/data.sqlite"


def test_mixing_the_two_forms_fails(project: Path) -> None:
    edit_config(project, "[tool.mundi]\n", '[tool.mundi]\nprovider = "alpha"\n')
    with pytest.raises(PackageError, match=r"mixes \[\[tool.mundi.providers\]\].*provider"):
        read_configs(project)


def test_a_distribution_key_inside_a_provider_entry_fails(project: Path) -> None:
    edit_config(project, 'provider = "beta"\n', 'provider = "beta"\nspine_version = "2026.11.0"\n')
    with pytest.raises(PackageError, match=r"unknown \[\[tool.mundi.providers\]\] #2 keys.*spine"):
        read_configs(project)


def test_two_providers_cannot_share_an_import_package(project: Path) -> None:
    edit_config(
        project,
        'import_package = "mundi_data_multi.beta"',
        'import_package = "mundi_data_multi.alpha"',
    )
    edit_config(project, 'beta = "mundi_data_multi.beta"', 'beta = "mundi_data_multi.alpha"')
    with pytest.raises(PackageError, match="share the import_package 'mundi_data_multi.alpha'"):
        read_configs(project)


def test_two_providers_cannot_share_an_id_or_a_data_dir(project: Path) -> None:
    edit_config(project, 'data_dir = "beta/data"', 'data_dir = "alpha/data"')
    with pytest.raises(PackageError, match="share the data_dir"):
        read_configs(project)
    edit_config(
        project,
        'data_dir = "alpha/data"\nsources = "beta',
        'data_dir = "beta/data"\nsources = "beta',
    )
    edit_config(project, 'provider = "beta"', 'provider = "alpha"')
    with pytest.raises(PackageError, match="share the provider id 'alpha'"):
        read_configs(project)


def test_the_spine_cannot_be_listed_with_other_providers(project: Path) -> None:
    edit_config(project, 'provider = "beta"', 'provider = "mundi"')
    with pytest.raises(PackageError, match="single form"):
        read_configs(project)


@pytest.mark.parametrize("bad", ["mundi_data_multi.", ".beta", "mundi-data.beta", "a..b"])
def test_every_part_of_a_dotted_import_package_is_an_identifier(project: Path, bad: str) -> None:
    edit_config(project, 'import_package = "mundi_data_multi.beta"', f'import_package = "{bad}"')
    with pytest.raises(PackageError, match="not a package name"):
        read_configs(project)


def test_an_empty_provider_list_fails(project: Path) -> None:
    pyproject = project / "pyproject.toml"
    text = pyproject.read_text()
    text = text[: text.index("[[tool.mundi.providers]]")]
    pyproject.write_text(text.replace("[tool.mundi]\n", "[tool.mundi]\nproviders = []\n"))
    with pytest.raises(PackageError, match="non-empty list"):
        read_configs(project)


def test_a_provider_without_an_entry_point_fails(project: Path) -> None:
    edit_config(project, 'beta = "mundi_data_multi.beta"\n', "")
    with pytest.raises(PackageError, match=r"provider 'beta' has no entry point.*beta = "):
        read_configs(project)
    edit_config(project, 'alpha = "mundi_data_multi.alpha"', 'gamma = "mundi_data_multi.alpha"')
    with pytest.raises(PackageError, match="provider 'alpha' has no entry point"):
        read_configs(project)


def test_an_entry_point_that_differs_from_the_import_package_fails(project: Path) -> None:
    edit_config(project, 'beta = "mundi_data_multi.beta"', 'beta = "mundi_data_multi"')
    with pytest.raises(PackageError, match=r"entry point beta = 'mundi_data_multi' differs"):
        read_configs(project)


def test_an_entry_point_without_a_provider_fails(project: Path) -> None:
    line = 'beta = "mundi_data_multi.beta"\n'
    edit_config(project, line, line + 'gamma = "mundi_data_multi.gamma"\n')
    with pytest.raises(PackageError, match=r"without a provider.*: gamma;"):
        read_configs(project)


@pytest.mark.parametrize("key", ["data_dir", "schema_dir"])
def test_a_provider_cannot_nest_its_inputs_in_those_of_another(project: Path, key: str) -> None:
    old = f'{key} = "beta/{key.removesuffix("_dir")}"'
    edit_config(project, old, f'{key} = "alpha/data/beta"')
    with pytest.raises(PackageError, match=r"of provider 'beta' is inside .*provider 'alpha'"):
        read_configs(project)


def test_a_single_provider_without_an_entry_point_fails(tmp_path: Path) -> None:
    spine = tmp_path / "spine_minimal"
    shutil.copytree(SPINE, spine, ignore=shutil.ignore_patterns("data.sqlite*"))
    edit_config(spine, 'mundi = "mundi_spine"\n', "")
    with pytest.raises(PackageError, match="no entry point"):
        read_config(spine)


# ------------------------------------------------------------------------- build


def test_build_package_builds_the_named_provider(project: Path, tmp_path: Path) -> None:
    with pytest.raises(PackageError, match="name one"):
        build_package(project, output=tmp_path / "x.sqlite")
    alpha = build_package(project, provider="alpha", output=tmp_path / "alpha.sqlite")
    beta = build_package(project, provider="beta", output=tmp_path / "beta.sqlite")
    with open_built(alpha) as con:
        assert [r[0] for r in con.execute("select id from items order by id")] == [
            "XX-ITEM:A01",
            "XX-ITEM:A02",
            "XX-ITEM:A03",
        ]
    with open_built(beta) as con:
        assert [r[0] for r in con.execute("select id from things order by id")] == [
            "XX-THNG:B01",
            "XX-THNG:B02",
            "XX-THNG:B03",
        ]
    assert read_meta(alpha)["provider"] == "alpha"
    assert read_meta(beta)["provider"] == "beta"
    assert read_meta(beta)["package"] == "mundi-data-multi"


def test_build_distribution_builds_every_provider(project: Path, tmp_path: Path) -> None:
    built = build_distribution(project, output_dir=tmp_path / "out")
    assert built == {
        "alpha": tmp_path / "out" / "alpha" / "data.sqlite",
        "beta": tmp_path / "out" / "beta" / "data.sqlite",
    }
    one = build_package(project, provider="beta", output=tmp_path / "beta.sqlite")
    assert built["beta"].read_bytes() == one.read_bytes()
    with pytest.raises(PackageError, match="explicit output"):
        build_distribution(project)


def test_an_editable_build_writes_each_file_into_its_import_package(project: Path) -> None:
    built = build_distribution(project, editable=True)
    assert built == {
        "alpha": project.resolve() / "mundi_data_multi" / "alpha" / "data.sqlite",
        "beta": project.resolve() / "mundi_data_multi" / "beta" / "data.sqlite",
    }
    assert all(path.is_file() for path in built.values())
    assert not (project / "mundi_data_multi" / "data.sqlite").exists()


def test_a_missing_import_package_directory_fails(project: Path, tmp_path: Path) -> None:
    shutil.rmtree(project / "mundi_data_multi" / "beta")
    with pytest.raises(PackageError, match="'mundi_data_multi.beta' not found"):
        build_package(project, provider="beta", output=tmp_path / "beta.sqlite")


def test_a_validation_error_in_one_provider_aborts_the_distribution(
    project: Path, tmp_path: Path
) -> None:
    relation = project / "beta" / "data" / "relation.csv"
    relation.write_text(relation.read_text().replace("BR-DF", "BR-ZZ"))
    with pytest.raises(PackageError, match="mundi-data-multi"):
        build_distribution(project, output_dir=tmp_path / "out")


# ------------------------------------------------------------------------- wheel


def test_the_wheel_carries_one_file_per_provider_and_one_floor(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    wheel = build_wheel(project, tmp_path / "dist", env)
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        (metadata,) = [n for n in names if n.endswith(".dist-info/METADATA")]
        text = archive.read(metadata).decode()
    assert names.count(ALPHA_MEMBER) == 1
    assert names.count(BETA_MEMBER) == 1
    assert not [n for n in names if n.endswith((".csv", ".schema.toml"))]
    lines = [ln for ln in text.splitlines() if ln.startswith("Requires-Dist")]
    assert sorted(lines) == ["Requires-Dist: mundi-spine>=2026.11.0", "Requires-Dist: pandas>=2.2"]
    check_metadata(wheel)
    check_metadata(wheel, root=project)
    assert not (project / "mundi_data_multi" / "alpha" / "data.sqlite").exists()


def rewrite_wheel(source: Path, target: Path, changes: dict[str, bytes | None]) -> Path:
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(target, "w") as new:
        for item in old.infolist():
            data: bytes | None = old.read(item.filename)
            for suffix, replacement in changes.items():
                if item.filename.endswith(suffix):
                    data = replacement
            if data is not None:
                new.writestr(item.filename, data)
    return target


def test_check_metadata_checks_every_provider_file(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    wheel = build_wheel(project, tmp_path / "dist", env)
    with zipfile.ZipFile(wheel) as archive:
        alpha = archive.read(ALPHA_MEMBER)
    dropped = rewrite_wheel(wheel, tmp_path / "dropped.whl", {BETA_MEMBER: None})
    check_metadata(dropped)  # alone it is a valid one-provider wheel ...
    with pytest.raises(PackageError, match="differ from the providers"):
        check_metadata(dropped, root=project)  # ... but not this distribution's
    corrupt = rewrite_wheel(wheel, tmp_path / "corrupt.whl", {BETA_MEMBER: b"not sqlite"})
    with pytest.raises(PackageError, match=r"beta/data\.sqlite is not a readable"):
        check_metadata(corrupt)
    twice = rewrite_wheel(wheel, tmp_path / "twice.whl", {BETA_MEMBER: alpha})
    with pytest.raises(PackageError, match="two data.sqlite files are the provider 'alpha'"):
        check_metadata(twice)
    swapped = rewrite_wheel(wheel, tmp_path / "swapped.whl", {"alpha/data.sqlite": None})
    with zipfile.ZipFile(swapped, "a") as archive:
        archive.writestr("mundi_data_multi/gamma/data.sqlite", alpha)
    with pytest.raises(PackageError, match="differ from the providers"):
        check_metadata(swapped, root=project)


def test_check_metadata_fails_when_one_providers_input_changed(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    wheel = build_wheel(project, tmp_path / "dist", env)
    csv = project / "beta" / "data" / "things.csv"
    original = csv.read_bytes()
    csv.write_bytes(original.replace(b",30,", b",31,"))
    with pytest.raises(PackageError, match=r"beta/data/things\.csv changed"):
        check_metadata(wheel, root=project)
    csv.write_bytes(original)
    check_metadata(wheel, root=project)
    (project / "alpha" / "data" / "extra.csv").write_text("a\n")
    with pytest.raises(PackageError, match=r"'alpha'.*extra\.csv"):
        check_metadata(wheel, root=project)


def test_a_floor_that_disagrees_with_a_provider_file_fails(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    wheel = build_wheel(project, tmp_path / "dist", env)
    with zipfile.ZipFile(wheel) as archive:
        (name,) = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
    text = zipfile.ZipFile(wheel).read(name).decode()
    lower = rewrite_wheel(
        wheel,
        tmp_path / "lower.whl",
        {"METADATA": text.replace("mundi-spine>=2026.11.0", "mundi-spine>=2025.1.0").encode()},
    )
    with pytest.raises(PackageError, match=r"mundi-spine>=2026\.11\.0"):
        check_metadata(lower)


def test_the_wheel_build_needs_a_recursive_exclude_of_the_built_file(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    edit_config(
        project,
        '    "/mundi_data_multi/**/data.sqlite",\n]\n\n[tool.hatch.build.targets.sdist]',
        '    "/mundi_data_multi/alpha/data.sqlite",\n'
        '    "/mundi_data_multi/beta/data.sqlite",\n]\n\n[tool.hatch.build.targets.sdist]',
    )
    result = run_wheel(project, tmp_path / "dist", env)
    assert result.returncode != 0
    assert "exclude lacks /mundi_data_multi/**/data.sqlite" in result.stderr


def test_a_stale_file_of_an_earlier_layout_stays_out_of_the_wheel(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    (project / "mundi_data_multi" / "data.sqlite").write_bytes(b"stale")
    (project / "mundi_data_multi" / "alpha" / "data.sqlite").write_bytes(b"stale")
    wheel = build_wheel(project, tmp_path / "dist", env)
    with zipfile.ZipFile(wheel) as archive:
        found = sorted(n for n in archive.namelist() if n.endswith("data.sqlite"))
        assert found == [ALPHA_MEMBER, BETA_MEMBER]
        assert archive.read(ALPHA_MEMBER) != b"stale"


def test_the_editable_hook_builds_every_provider(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    result = run_wheel(project, tmp_path / "dist", env, kind="editable")
    assert result.returncode == 0, result.stderr
    for provider in ("alpha", "beta"):
        built = project / "mundi_data_multi" / provider / "data.sqlite"
        assert read_meta(built)["provider"] == provider


def test_a_recursive_exclude_of_the_parent_package_covers_its_subpackages(
    project: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    # The fixture already relies on it: no exclude is listed per subpackage.
    text = (project / "pyproject.toml").read_text()
    assert '"/mundi_data_multi/alpha/**/*.csv"' not in text
    build_wheel(project, tmp_path / "dist", env)
