"""Fixtures of the factbook tests: the prepare module, the built files and a registry."""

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
def factbook_prepare() -> ModuleType:
    """``factbook/prepare.py`` loaded by path (``factbook/`` is not a package).

    It imports ``factbook_parsers`` from its own folder, as it does when it runs as a script.
    """
    folder = str(ROOT / "factbook")
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(folder)
        spec = importlib.util.spec_from_file_location(
            "factbook_prepare", ROOT / "factbook" / "prepare.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules["factbook_prepare"] = module
        spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def parsers(factbook_prepare: ModuleType) -> ModuleType:
    """``factbook/factbook_parsers.py``, the module that ``prepare.py`` uses."""
    return factbook_prepare.parsers


@pytest.fixture(scope="session")
def built(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """The spine and factbook files, built and validated the way the hatch hook does."""
    folder = tmp_path_factory.mktemp("built")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
        return {
            "mundi": build_package(PACKAGES / "mundi-spine", output=folder / "spine.sqlite"),
            "factbook": build_package(ROOT, output=folder / "factbook.sqlite"),
        }


@pytest.fixture(scope="module")
def world(built: dict[str, Path]) -> Iterator[None]:
    """The core sees the real spine and the built factbook file, and nothing else."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
        _providers._set_registry(built)  # pyright: ignore[reportPrivateUsage]
        yield
        _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]
