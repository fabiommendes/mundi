import mundi


def test_import_and_version() -> None:
    assert mundi.__version__ == "1.0.0a1"
