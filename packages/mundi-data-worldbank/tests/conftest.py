"""Fixtures of the wdi and wgi tests: the prepare modules, the built files and a registry."""

import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from mundi_build.hatch import build_package

from mundi import _providers

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ROOT.parent
EPOCH = 1_767_225_600


@pytest.fixture(scope="session")
def wdi_prepare() -> ModuleType:
    """``wdi/prepare.py`` loaded by path (``wdi/`` is not a package)."""
    path = ROOT / "wdi" / "prepare.py"
    spec = importlib.util.spec_from_file_location("wdi_prepare", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["wdi_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def wgi_prepare(wdi_prepare: ModuleType) -> ModuleType:
    """``wgi/prepare.py`` loaded by path, after ``wdi`` so that both see one module."""
    path = ROOT / "wgi" / "prepare.py"
    spec = importlib.util.spec_from_file_location("wgi_prepare", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["wgi_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def built(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """The spine, wdi and wgi files, built and validated the way the hatch hook does."""
    folder = tmp_path_factory.mktemp("built")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
        return {
            "mundi": build_package(PACKAGES / "mundi-spine", output=folder / "spine.sqlite"),
            "wdi": build_package(ROOT, provider="wdi", output=folder / "wdi.sqlite"),
            "wgi": build_package(ROOT, provider="wgi", output=folder / "wgi.sqlite"),
        }


@pytest.fixture(scope="module")
def world(built: dict[str, Path]) -> Iterator[None]:
    """The core sees the real spine and the built wdi and wgi files, and nothing else."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
        _providers._set_registry(built)  # pyright: ignore[reportPrivateUsage]
        yield
        _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]
