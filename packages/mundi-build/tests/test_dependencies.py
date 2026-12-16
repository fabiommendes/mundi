"""Tests for packages whose rows use ids of other data packages or sibling providers.

``multi_minimal`` (providers ``alpha`` with ``XX-ITEM:`` ids and ``beta`` with ``XX-THNG:``)
is the base: ``beta`` uses ids of ``alpha``, first as a sibling, then from a copy of the
distribution under another name.
"""

import sqlite3
import zipfile
from email.parser import BytesParser
from pathlib import Path

import pytest
from mundi_build.hatch import (
    MundiBuildWarning,
    PackageError,
    build_package,
    check_metadata,
    read_config,
)
from mundi_build.writer import read_meta

from mundi import _providers

from .test_multi_provider import build_wheel, copy_project, edit_config, env

__all__ = ["env"]  # a fixture

EPOCH = 1_700_000_000
THINGS = "id,m,_prov\nXX-ITEM:A01,5,1\nXX-THNG:B01,10,1\n"
BETA = 'provider = "beta"\n'
OTHER_AGAINST = 'mundi-spine = "2026.11.0"\nmundi-data-multi = "2026.11.0"\n'
OTHER_ROOTS = '[tool.mundi.dependency_roots]\nmundi-data-multi = "../multi"\n\n'


@pytest.fixture(autouse=True)
def epoch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """The distribution, with a value of ``beta`` for a region of ``alpha``."""
    root = copy_project(tmp_path / "multi")
    (root / "beta" / "data" / "things.csv").write_text(THINGS)
    return root


@pytest.fixture
def other(tmp_path: Path, project: Path) -> Path:
    """Another distribution, ``mundi-data-other``, with ``beta`` only, built against ``project``."""
    root = copy_project(tmp_path / "other")
    (root / "beta" / "data" / "things.csv").write_text(THINGS)
    for path in (root / "beta" / "data").glob("*.csv"):  # its own namespace
        path.write_text(path.read_text().replace("THNG", "OTHR"))
    edit_config(root, 'name = "mundi-data-multi"', 'name = "mundi-data-other"')
    edit_config(root, 'alpha = "mundi_data_multi.alpha"\n', "")
    text = (root / "pyproject.toml").read_text()
    start, end = text.index("[[tool.mundi.providers]]"), text.rindex("[[tool.mundi.providers]]")
    (root / "pyproject.toml").write_text(text[:start] + OTHER_ROOTS + text[end:])
    edit_config(root, 'mundi-spine = "2026.11.0"\n', OTHER_AGAINST)
    return root


def refs(path: Path) -> list[str]:
    with sqlite3.connect(path) as connection:
        return [row[0] for row in connection.execute("SELECT id FROM _mundi_refs ORDER BY id")]


def test_an_undeclared_sibling_is_not_known(project: Path, tmp_path: Path) -> None:
    with pytest.raises(PackageError, match=r"\[orphan\]"):
        build_package(project, provider="beta", output=tmp_path / "beta.sqlite")


def test_a_provider_uses_the_ids_of_a_sibling(project: Path, tmp_path: Path) -> None:
    edit_config(project, BETA, BETA + 'depends_on = ["alpha"]\n')
    built = build_package(project, provider="beta", output=tmp_path / "beta.sqlite")
    assert refs(built) == ["BR", "BR-DF", "XX-ITEM:A01"]
    against = read_meta(built)["built_against"]
    assert against == {"mundi-spine": "2026.11.0", "mundi-data-multi": "2026.11.0"}
    assert read_config(project, "alpha").built_against == {"mundi-spine": "2026.11.0"}


def test_the_core_resolves_the_refs_of_a_sibling(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit_config(project, BETA, BETA + 'depends_on = ["alpha"]\n')
    built = {
        "mundi": build_package(tmp_path / "spine_minimal", output=tmp_path / "mundi.sqlite"),
        "alpha": build_package(project, provider="alpha", output=tmp_path / "alpha.sqlite"),
        "beta": build_package(project, provider="beta", output=tmp_path / "beta.sqlite"),
    }
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    try:
        _providers._set_registry(built)  # pyright: ignore[reportPrivateUsage]
        assert {p.provider: p.disabled_reason for p in _providers.providers()}["beta"] is None
        del built["alpha"]
        _providers._set_registry(built)  # pyright: ignore[reportPrivateUsage]
        reason = {p.provider: p.disabled_reason for p in _providers.providers()}["beta"]
        assert reason is not None and "XX-ITEM:A01" in reason
    finally:
        _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


def test_a_package_uses_the_ids_of_another_distribution(
    other: Path, tmp_path: Path, env: dict[str, str]
) -> None:
    built = build_package(other, output=tmp_path / "beta.sqlite")
    assert "XX-ITEM:A01" in refs(built)
    wheel = build_wheel(other, tmp_path / "dist", env)
    with zipfile.ZipFile(wheel) as archive:
        name = next(n for n in archive.namelist() if n.endswith("METADATA"))
        requires = BytesParser().parsebytes(archive.read(name)).get_all("Requires-Dist", [])
        content = {n: archive.read(n) for n in archive.namelist()}
    assert "mundi-data-multi>=2026.11.0" in requires
    check_metadata(wheel, root=other)
    content[name] = content[name].replace(b"Requires-Dist: mundi-data-multi>=2026.11.0\n", b"")
    with zipfile.ZipFile(wheel, "w") as archive:
        for member, data in content.items():
            archive.writestr(member, data)
    with pytest.raises(PackageError, match="Requires-Dist for mundi-data-multi"):
        check_metadata(wheel)


def test_the_edge_hash_is_of_the_spine_only(other: Path, project: Path, tmp_path: Path) -> None:
    alpha = build_package(project, provider="alpha", output=tmp_path / "alpha.sqlite")
    beta = build_package(other, output=tmp_path / "beta.sqlite")
    assert read_meta(alpha)["edge_hash"] == read_meta(beta)["edge_hash"]


def test_a_dependency_of_another_version_or_name_fails(
    other: Path, project: Path, tmp_path: Path
) -> None:
    edit_config(project, 'version = "2026.11.0"\ndesc', 'version = "2026.12.0"\ndesc')
    with pytest.raises(PackageError, match=r"built_against mundi-data-multi.*2026\.12\.0"):
        build_package(other, output=tmp_path / "beta.sqlite")
    edit_config(project, 'name = "mundi-data-multi"', 'name = "mundi-data-renamed"')
    with pytest.raises(PackageError, match="is the distribution 'mundi-data-renamed'"):
        build_package(other, output=tmp_path / "beta.sqlite")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (OTHER_ROOTS, "", "must have the same distributions"),
        (OTHER_AGAINST, 'mundi-spine = "2026.11.0"\n', "must have the same distributions"),
        ('"../multi"\n', '"../multi"\nmundi-spine = "../spine_minimal"\n', "is spine_root"),
        ('"pandas>=2.2"', '"mundi-data-multi>=1"', "do not list mundi-data-multi"),
        ('name = "mundi-data-other"', 'name = "mundi-data-multi"', "cannot depend on itself"),
        (BETA, BETA + 'depends_on = ["alpha"]\n', "not another provider"),
        (BETA, BETA + 'depends_on = ["beta"]\n', "not another provider"),
        (BETA, BETA + "dropped_thresholds = {x = 2}\n", "dropped_thresholds must map"),
    ],
)
def test_bad_dependency_config_fails(other: Path, old: str, new: str, message: str) -> None:
    edit_config(other, old, new)
    with pytest.raises(PackageError, match=message):
        read_config(other)


def test_dropped_rows_need_a_threshold_and_reach_the_file(project: Path, tmp_path: Path) -> None:
    (project / "alpha" / "data" / "_dropped.csv").write_text(
        "source_id,row,reason,raw\nalpha-manual,7,placeholder,0000;IGNORADO\n"
    )
    output = tmp_path / "alpha.sqlite"
    with pytest.raises(PackageError, match="dropped_threshold"):
        build_package(project, provider="alpha", output=output)
    limit = "dropped_thresholds = {alpha-manual = 0.2}\n"
    edit_config(project, 'provider = "alpha"\n', f'provider = "alpha"\n{limit}')
    with pytest.warns(MundiBuildWarning, match="1 dropped of"):
        build_package(project, provider="alpha", output=output)
    with sqlite3.connect(output) as connection:
        rows = connection.execute("SELECT * FROM _mundi_dropped").fetchall()
    assert rows == [("alpha-manual", 7, "placeholder", "0000;IGNORADO")]
