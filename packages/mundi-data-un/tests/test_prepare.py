"""``build/prepare.py``: the committed tables are in sync, and every mapping check bites."""

import shutil
import tomllib
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

import mundi

ROOT = Path(__file__).resolve().parent.parent
TRANSCRIPTION = Path("build") / "transcription" / "wesp2026.csv"
EXCEPTIONS = Path("build") / "curated" / "name_exceptions.csv"
GROUPS = Path("build") / "curated" / "groups.csv"
IDS = Path("build") / "curated" / "ids.csv"


@pytest.fixture
def copy(tmp_path: Path, spine_file: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A scratch copy of the package, and the core on the real spine alone."""
    from mundi import _providers

    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    _providers._set_registry({"mundi": spine_file})  # pyright: ignore[reportPrivateUsage]
    target = tmp_path / "mundi-data-un"
    for name in ("build", "schema", "data", "pyproject.toml"):
        source = ROOT / name
        if source.is_dir():
            shutil.copytree(source, target / name)
        else:
            shutil.copy(source, target / name)
    yield target
    _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def fails(prepare_module: ModuleType, root: Path) -> str:
    with pytest.raises(prepare_module.PrepareError) as caught:
        prepare_module.prepare(root, prepare_module.MundiLookup())
    return str(caught.value)


def test_the_committed_tables_are_in_sync(
    prepare_module: ModuleType, copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert prepare_module.main(["--root", str(copy), "--check"]) == 0
    assert "up to date" in capsys.readouterr().out
    assert prepare_module.main(["--root", str(ROOT), "--check"]) == 0


def test_check_reports_a_stale_table(
    prepare_module: ModuleType, copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    edit(copy / "data" / "classification.csv", "KR,developed", "KR,developing")
    assert prepare_module.main(["--root", str(copy), "--check"]) == 1
    assert "classification.csv" in capsys.readouterr().err


def test_prepare_writes_the_same_bytes_twice(prepare_module: ModuleType, copy: Path) -> None:
    before = {p.name: p.read_bytes() for p in (copy / "data").iterdir()}
    assert prepare_module.main(["--root", str(copy)]) == 0
    assert prepare_module.main(["--root", str(copy)]) == 0
    assert {p.name: p.read_bytes() for p in (copy / "data").iterdir()} == before


def test_a_new_group_is_minted_by_appending_a_row(prepare_module: ModuleType, copy: Path) -> None:
    ids = (copy / IDS).read_text(encoding="utf-8").splitlines()
    kept = [line for line in ids if not line.startswith("XX-WESP:LDC,")]
    (copy / IDS).write_text("\n".join(kept) + "\n", encoding="utf-8")
    assert prepare_module.main(["--root", str(copy)]) == 0
    # Sorted and appended; the new row says the version of the package it was minted in.
    version = tomllib.loads((copy / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    again = [
        line.replace(",2026.11.0,1", f",{version},1") if line.startswith("XX-WESP:LDC,") else line
        for line in ids
    ]
    assert (copy / IDS).read_text(encoding="utf-8").splitlines() == again


def test_an_id_without_a_group_is_refused(prepare_module: ModuleType, copy: Path) -> None:
    edit(copy / GROUPS, "SIDS,Small island developing States,G,\\N,1\n", "")
    assert "without a group" in fails(prepare_module, copy)


def test_one_name_with_two_iso_codes_fails(prepare_module: ModuleType, copy: Path) -> None:
    edit(copy / TRANSCRIPTION, ",Japan,JPN,", ",Japan,KOR,")
    with pytest.raises(prepare_module.PrepareError, match="several ISO codes"):
        prepare_module.read_transcription(copy / TRANSCRIPTION)


def test_an_iso_code_of_another_country_fails(prepare_module: ModuleType, copy: Path) -> None:
    text = (copy / TRANSCRIPTION).read_text(encoding="utf-8").replace(",JPN,", ",KOR,")
    (copy / TRANSCRIPTION).write_text(text, encoding="utf-8")
    assert "'Japan': ISO code KOR is KR, the name gives JP" in fails(prepare_module, copy)


def test_an_unknown_iso_code_fails(prepare_module: ModuleType, copy: Path) -> None:
    text = (copy / TRANSCRIPTION).read_text(encoding="utf-8").replace(",JPN,", ",ZZZ,")
    (copy / TRANSCRIPTION).write_text(text, encoding="utf-8")
    assert "ISO code ZZZ does not resolve in the spine" in fails(prepare_module, copy)


def test_a_name_with_neither_an_id_nor_an_exception_fails(
    prepare_module: ModuleType, copy: Path
) -> None:
    edit(copy / EXCEPTIONS, "Republic of Korea,KR", "Korea Republic,KR")
    message = fails(prepare_module, copy)
    assert "'Republic of Korea': no id by name and no exception" in message
    assert "'Korea Republic': the exception names no transcribed name" in message


def test_an_exception_the_spine_resolves_by_itself_fails(
    prepare_module: ModuleType, copy: Path
) -> None:
    lines = (copy / EXCEPTIONS).read_text(encoding="utf-8").splitlines()
    lines.insert(2, "Canada,CA,not needed,1")
    (copy / EXCEPTIONS).write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert "'Canada': the exception is not needed" in fails(prepare_module, copy)


def test_an_exception_to_a_wrong_id_fails_against_the_iso_code(
    prepare_module: ModuleType, copy: Path
) -> None:
    edit(copy / EXCEPTIONS, "Republic of Korea,KR", "Republic of Korea,KP")
    assert "ISO code KOR is KR, the name gives KP" in fails(prepare_module, copy)


def test_a_name_without_an_iso_code_must_still_resolve(
    prepare_module: ModuleType, copy: Path
) -> None:
    edit(copy / TRANSCRIPTION, ",Aruba,,", ",Arubaa,,")
    assert "'Arubaa': no id by name and no exception" in fails(prepare_module, copy)


def test_the_page_must_match_the_table(prepare_module: ModuleType, copy: Path) -> None:
    edit(
        copy / TRANSCRIPTION,
        "A,Northern America,Canada,CAN,149",
        "A,Northern America,Canada,CAN,150",
    )
    with pytest.raises(prepare_module.PrepareError, match="page '150'"):
        prepare_module.read_transcription(copy / TRANSCRIPTION)


def test_a_repeated_row_fails(prepare_module: ModuleType, copy: Path) -> None:
    row = "A,Northern America,Canada,CAN,149\n"
    edit(copy / TRANSCRIPTION, row, row + row)
    with pytest.raises(prepare_module.PrepareError, match="repeated"):
        prepare_module.read_transcription(copy / TRANSCRIPTION)


def test_a_country_in_two_income_groups_fails(prepare_module: ModuleType, copy: Path) -> None:
    edit(
        copy / TRANSCRIPTION,
        "E,Low-income,Afghanistan,AFG,151",
        "E,Low-income,Afghanistan,AFG,151\nE,High-income,Afghanistan,AFG,151",
    )
    assert "AF: several income values" in fails(prepare_module, copy)


def test_a_group_with_no_member_fails(prepare_module: ModuleType, copy: Path) -> None:
    edit(copy / GROUPS, "Northern America,A,Northern America", "Northern America,A,North America")
    message = fails(prepare_module, copy)
    assert "group NAMER (Northern America) has no member" in message
    assert "group 'Northern America' is in no group" in message


def test_the_real_spine_resolves_every_iso_code_of_the_transcription(
    prepare_module: ModuleType, copy: Path
) -> None:
    rows = prepare_module.read_transcription(copy / TRANSCRIPTION)
    codes = {r.iso3 for r in rows if r.iso3}
    assert len(codes) == 192  # table I lists 196 codes; AND, LIE, MCO and SMR are in no table A-H
    assert {mundi.code(c) for c in codes}.issuperset({"KR", "US", "GB"})
