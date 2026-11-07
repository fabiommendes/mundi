import mundi_spine


def test_import() -> None:
    assert mundi_spine.__doc__ is not None
    assert "mundi" in mundi_spine.__doc__
