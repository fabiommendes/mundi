"""``mundi.verify()`` over the real spine: it passes on main (ADR 0001)."""

from pathlib import Path

from mundi._verify import verify_files


def test_verify_passes_on_the_built_spine(spine_file: Path) -> None:
    report = verify_files({"mundi": spine_file})
    assert report.ok, str(report)
    assert set(report.findings) == {"mundi"}
