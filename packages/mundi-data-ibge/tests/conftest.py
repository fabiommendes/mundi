"""Fixtures of the dtb tests: the prepare module, the built files and a registry."""

import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from mundi_build.hatch import build_package

from mundi import _providers

ROOT = Path(__file__).resolve().parent.parent
SPINE_ROOT = ROOT.parent / "mundi-spine"
EPOCH = 1_767_225_600


@pytest.fixture(scope="session")
def dtb_prepare() -> ModuleType:
    """``dtb/prepare.py`` loaded by path (``dtb/`` is not a package)."""
    spec = importlib.util.spec_from_file_location("dtb_prepare", ROOT / "dtb" / "prepare.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["dtb_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def ibgepop_prepare() -> ModuleType:
    """``ibgepop/prepare.py`` loaded by path."""
    path = ROOT / "ibgepop" / "prepare.py"
    spec = importlib.util.spec_from_file_location("ibgepop_prepare", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ibgepop_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def ibgegdp_prepare() -> ModuleType:
    """``ibgegdp/prepare.py`` loaded by path."""
    path = ROOT / "ibgegdp" / "prepare.py"
    spec = importlib.util.spec_from_file_location("ibgegdp_prepare", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ibgegdp_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def built(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """The spine and dtb files, built and validated the way the hatch hook does."""
    folder = tmp_path_factory.mktemp("built")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
        return {
            "mundi": build_package(SPINE_ROOT, output=folder / "spine.sqlite"),
            "dtb": build_package(ROOT, provider="dtb", output=folder / "dtb.sqlite"),
            "ibgepop": build_package(ROOT, provider="ibgepop", output=folder / "ibgepop.sqlite"),
            "ibgegdp": build_package(ROOT, provider="ibgegdp", output=folder / "ibgegdp.sqlite"),
        }


@pytest.fixture
def world(built: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The core sees the real spine and the built dtb file, and nothing else."""
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry(built)  # pyright: ignore[reportPrivateUsage]
    yield
    _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]
