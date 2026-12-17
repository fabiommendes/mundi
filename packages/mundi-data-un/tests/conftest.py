"""Fixtures shared by the wesp tests: the prepare module, the built files and a registry."""

import importlib.util
import sys
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType

import pytest
from mundi_build.hatch import build_package

from mundi import _providers

ROOT = Path(__file__).resolve().parent.parent
SPINE_ROOT = ROOT.parent / "mundi-spine"
EPOCH = 1_767_225_600


@pytest.fixture(scope="session")
def prepare_module() -> ModuleType:
    """``build/prepare.py`` loaded by path (``build/`` is not a package)."""
    spec = importlib.util.spec_from_file_location("wesp_prepare", ROOT / "build" / "prepare.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["wesp_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def wpp_prepare_module() -> ModuleType:
    """``wpp/prepare.py`` loaded by path."""
    spec = importlib.util.spec_from_file_location("wpp_prepare", ROOT / "wpp" / "prepare.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["wpp_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def hdr_prepare_module() -> ModuleType:
    """``hdr/prepare.py`` loaded by path."""
    spec = importlib.util.spec_from_file_location("hdr_prepare", ROOT / "hdr" / "prepare.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["hdr_prepare"] = module
    spec.loader.exec_module(module)
    return module


@contextmanager
def recorded_warnings() -> Iterator[list[warnings.WarningMessage]]:
    """The warnings of the block, without ``ResourceWarning``.

    The garbage collector may run inside the block and find connections and sockets that
    other tests left open; these are not warnings of the build.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        warnings.simplefilter("ignore", ResourceWarning)
        yield caught


@pytest.fixture(scope="session")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, list[str]]:
    """Spine file, wesp file and the build warnings of the latter, built the way the hatch
    hook builds them (validation included)."""
    patch = pytest.MonkeyPatch()
    patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    try:
        folder = tmp_path_factory.mktemp("built")
        spine = build_package(SPINE_ROOT, output=folder / "spine.sqlite")
        with recorded_warnings() as caught:
            wesp = build_package(ROOT, provider="wesp", output=folder / "wesp.sqlite")
        return spine, wesp, [str(w.message) for w in caught]
    finally:
        patch.undo()


@pytest.fixture(scope="session")
def built_wpp(
    built: tuple[Path, Path, list[str]], tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, list[str]]:
    """The wpp file and its build warnings, built after the spine like the wesp one."""
    patch = pytest.MonkeyPatch()
    patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    try:
        with recorded_warnings() as caught:
            wpp = build_package(
                ROOT, provider="wpp", output=tmp_path_factory.mktemp("wpp") / "wpp.sqlite"
            )
        return wpp, [str(w.message) for w in caught]
    finally:
        patch.undo()


@pytest.fixture
def wpp_file(built_wpp: tuple[Path, list[str]]) -> Path:
    return built_wpp[0]


@pytest.fixture
def spine_file(built: tuple[Path, Path, list[str]]) -> Path:
    return built[0]


@pytest.fixture
def wesp_file(built: tuple[Path, Path, list[str]]) -> Path:
    return built[1]


@pytest.fixture
def build_warnings(built: tuple[Path, Path, list[str]]) -> list[str]:
    return built[2]


@pytest.fixture
def world(
    spine_file: Path, wesp_file: Path, wpp_file: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """The core sees the real spine and the built wesp and wpp files."""
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry({"mundi": spine_file, "wesp": wesp_file, "wpp": wpp_file})  # pyright: ignore[reportPrivateUsage]
    yield
    _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


@pytest.fixture(scope="session")
def built_hdr(
    built: tuple[Path, Path, list[str]], tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, list[str]]:
    """The hdr file and its build warnings, built after the spine like the others."""
    patch = pytest.MonkeyPatch()
    patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    try:
        with recorded_warnings() as caught:
            hdr = build_package(
                ROOT, provider="hdr", output=tmp_path_factory.mktemp("hdr") / "hdr.sqlite"
            )
        return hdr, [str(w.message) for w in caught]
    finally:
        patch.undo()


@pytest.fixture
def hdr_file(built_hdr: tuple[Path, list[str]]) -> Path:
    return built_hdr[0]


@pytest.fixture
def hdr_world(spine_file: Path, hdr_file: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The core sees the real spine and the built hdr file, and nothing else."""
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry({"mundi": spine_file, "hdr": hdr_file})  # pyright: ignore[reportPrivateUsage]
    yield
    _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


@pytest.fixture(scope="session")
def wup_prepare_module() -> ModuleType:
    """``wup/prepare.py`` loaded by path."""
    spec = importlib.util.spec_from_file_location("wup_prepare", ROOT / "wup" / "prepare.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["wup_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def built_wup(
    built: tuple[Path, Path, list[str]], tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, list[str]]:
    """The wup file and its build warnings, built after the spine like the others."""
    patch = pytest.MonkeyPatch()
    patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    try:
        with recorded_warnings() as caught:
            wup = build_package(
                ROOT, provider="wup", output=tmp_path_factory.mktemp("wup") / "wup.sqlite"
            )
        return wup, [str(w.message) for w in caught]
    finally:
        patch.undo()


@pytest.fixture
def wup_file(built_wup: tuple[Path, list[str]]) -> Path:
    return built_wup[0]


@pytest.fixture(scope="session")
def codps_prepare_module() -> ModuleType:
    """``codps/prepare.py`` loaded by path."""
    spec = importlib.util.spec_from_file_location("codps_prepare", ROOT / "codps" / "prepare.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["codps_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def built_codps(
    built: tuple[Path, Path, list[str]], tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, list[str]]:
    """The codps file and its build warnings, built after the spine like the others."""
    patch = pytest.MonkeyPatch()
    patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    try:
        with recorded_warnings() as caught:
            codps = build_package(
                ROOT, provider="codps", output=tmp_path_factory.mktemp("codps") / "codps.sqlite"
            )
        return codps, [str(w.message) for w in caught]
    finally:
        patch.undo()
