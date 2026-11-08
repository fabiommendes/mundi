"""Two providers of one data distribution are both discovered (ADR 0007, no core change).

The fixture distribution ``multi_minimal`` of ``mundi-build`` declares two
``mundi.data`` entry points. The test reads them from its ``pyproject.toml``, builds both
files in place (the editable layout) and lets the core locate them by the dotted import
package.
"""

import shutil
import tomllib
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from mundi_build.hatch import build_distribution

from mundi import _providers

FIXTURES = Path(__file__).parent.parent / "packages" / "mundi-build" / "tests" / "fixtures"


def entry_points(project: Path, dist: str) -> list[SimpleNamespace]:
    with (project / "pyproject.toml").open("rb") as handle:
        declared = tomllib.load(handle)["project"]["entry-points"]["mundi.data"]
    return [
        SimpleNamespace(name=name, value=value, dist=SimpleNamespace(name=dist))
        for name, value in declared.items()
    ]


@pytest.fixture
def distributions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[list[SimpleNamespace]]:
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry(None)
    ignore = shutil.ignore_patterns("data.sqlite*", "__pycache__")
    site = tmp_path / "site"
    spine = shutil.copytree(FIXTURES / "spine_minimal", site / "spine_minimal", ignore=ignore)
    multi = shutil.copytree(FIXTURES / "multi_minimal", site / "multi_minimal", ignore=ignore)
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    build_distribution(spine, editable=True)
    build_distribution(multi, editable=True)
    monkeypatch.syspath_prepend(str(spine))
    monkeypatch.syspath_prepend(str(multi))
    eps = [*entry_points(spine, "mundi-spine"), *entry_points(multi, "mundi-data-multi")]
    monkeypatch.setattr(_providers, "_entry_points", lambda: eps)
    yield eps
    _providers._set_registry(None)


def test_two_providers_of_one_distribution_are_listed(
    distributions: list[SimpleNamespace], tmp_path: Path
) -> None:
    info = {p.provider: p for p in _providers.providers()}
    assert sorted(info) == ["alpha", "beta", "mundi"]
    for name in ("alpha", "beta"):
        assert info[name].disabled_reason is None, info[name].disabled_reason
        assert info[name].distribution == "mundi-data-multi"
        assert info[name].data_version == "2026.11.0"
        assert info[name].built_against_spine == "2026.11.0"
    multi = tmp_path / "site" / "multi_minimal" / "mundi_data_multi"
    assert info["alpha"].path == multi / "alpha" / "data.sqlite"
    assert info["beta"].path == multi / "beta" / "data.sqlite"
