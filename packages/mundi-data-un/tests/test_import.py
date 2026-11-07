import mundi_data_un


def test_providers() -> None:
    assert mundi_data_un.PROVIDERS == ("wpp", "wesp")
