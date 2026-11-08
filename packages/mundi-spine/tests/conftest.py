"""Fixtures shared by the spine tests: the built file and the prepare module."""

import importlib.util
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from mundi_build.hatch import build_package
from mundi_build.writer import open_built

ROOT = Path(__file__).resolve().parent.parent
EPOCH = 1_767_225_600


@pytest.fixture(scope="session")
def prepare_module() -> ModuleType:
    """``build/prepare.py`` loaded by path (``build/`` is not a package)."""
    spec = importlib.util.spec_from_file_location("spine_prepare", ROOT / "build" / "prepare.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["spine_prepare"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def spine_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """``data.sqlite`` built from the committed tables, the way the hatch hook builds it."""
    patch = pytest.MonkeyPatch()
    patch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    try:
        return build_package(ROOT, output=tmp_path_factory.mktemp("spine") / "data.sqlite")
    finally:
        patch.undo()


@pytest.fixture(scope="session")
def con(spine_file: Path) -> Iterator[sqlite3.Connection]:
    connection = open_built(spine_file)
    yield connection
    connection.close()
