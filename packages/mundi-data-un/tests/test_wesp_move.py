"""The move of wesp into ``mundi_data_un.wesp`` changes the path of its file, not its content."""

import re
import shutil
from pathlib import Path

import pytest
from mundi_build.hatch import build_package, read_config
from mundi_build.writer import canonical_dump

ROOT = Path(__file__).resolve().parent.parent
SPINE_ROOT = ROOT.parent / "mundi-spine"
EPOCH = 1_767_225_600


def test_the_list_form_builds_the_same_content_as_the_single_form(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rewrite the package to the single form at ``mundi_data_un`` (where wesp lived before
    the move) and compare the canonical dumps of the two builds."""
    monkeypatch.setenv("SOURCE_DATE_EPOCH", str(EPOCH))
    old = tmp_path / "mundi-data-un"
    shutil.copytree(
        ROOT, old, ignore=shutil.ignore_patterns("data.sqlite*", "__pycache__", ".pytest_cache")
    )
    (tmp_path / "mundi-spine").symlink_to(SPINE_ROOT, target_is_directory=True)
    pyproject = old / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    text = text.replace('wpp = "mundi_data_un.wpp"\n', "").replace(
        'hdr = "mundi_data_un.hdr"\n', ""
    )
    text = text.replace('wup = "mundi_data_un.wup"\n', "")
    text = text.replace('codps = "mundi_data_un.codps"\n', "")
    text = text.replace('wesp = "mundi_data_un.wesp"', 'wesp = "mundi_data_un"')
    text = re.sub(r"\n\[\[tool\.mundi\.providers\]\]\n(.*\n)*?(?=\n|\Z)", "\n", text)
    text = text.replace(
        "[tool.mundi]\n",
        '[tool.mundi]\nprovider = "wesp"\nimport_package = "mundi_data_un"\n'
        'schema_dir = "schema"\ndata_dir = "data"\nsources = "build/sources.toml"\n',
        1,
    )
    pyproject.write_text(text, encoding="utf-8")
    assert read_config(old).import_package == "mundi_data_un"
    assert read_config(ROOT, provider="wesp").import_package == "mundi_data_un.wesp"
    before = build_package(old, output=tmp_path / "before.sqlite")
    after = build_package(ROOT, provider="wesp", output=tmp_path / "after.sqlite")
    assert canonical_dump(before) == canonical_dump(after)
