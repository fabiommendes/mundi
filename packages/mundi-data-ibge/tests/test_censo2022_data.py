"""The committed censo2022 data, read through the core.

The known values were read off the API responses with a separate script, not copied from the
committed table.
"""

from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pytest
from mundi_build.hatch import build_package
from mundi_build.schema import load_schema

import mundi
from mundi import _providers

pytestmark = pytest.mark.usefixtures("census_world")

ROOT = Path(__file__).resolve().parent.parent
BINS = [f"{s}_{s + 4}" for s in range(0, 100, 5)] + ["100"]
COLUMNS = [f"censo2022.pop_{sex}_{ages}" for sex in "mf" for ages in BINS]
TOTAL = "censo2022.population"


@pytest.fixture(scope="module")
def census_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output = tmp_path_factory.mktemp("censo2022") / "censo2022.sqlite"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SOURCE_DATE_EPOCH", "1767225600")
        return build_package(ROOT, provider="censo2022", output=output)


@pytest.fixture
def census_world(
    built: dict[str, Path], census_file: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """The core sees the real spine, dtb and censo2022, and nothing else."""
    monkeypatch.delenv(_providers.ENV_PROVIDERS_PATH, raising=False)
    files = {"mundi": built["mundi"], "dtb": built["dtb"], "censo2022": census_file}
    _providers._set_registry(files)  # pyright: ignore[reportPrivateUsage]
    yield
    _providers._set_registry(None)  # pyright: ignore[reportPrivateUsage]


def municipalities() -> pd.DataFrame:
    return mundi.regions(country="BR", admin_level=2).to_dataframe([TOTAL, *COLUMNS])


@pytest.mark.parametrize(
    ("region", "total", "boys_0_4", "women_45_49", "women_100"),
    [
        ("BR", 203_080_756, 6_461_689, 7_091_003, 27_244),
        ("BR-RGN:1", 17_354_884, 718_231, 527_548, 2_193),
        ("BR-SP", 44_411_238, 1_255_998, 1_639_164, 3_956),
        ("BR-MUN:3550308", 11_451_999, 305_140, 438_244, 1_424),
        ("BR-MUN:5107925", 110_635, 5_088, 3_169, 2),
        ("BR-MUN:3166600", 833, 13, 25, 0),  # Serra da Saudade; the last one is "-" in SIDRA
    ],
)
def test_known_values(
    region: str, total: int, boys_0_4: int, women_45_49: int, women_100: int
) -> None:
    columns = ["population", "pop_m_0_4", "pop_f_45_49", "pop_f_100"]
    row = mundi.select([f"censo2022.{c}" for c in columns], [region]).iloc[0]
    assert row.tolist() == [total, boys_0_4, women_45_49, women_100]


def test_a_municipality_created_after_the_census_has_no_figures() -> None:
    frame = municipalities()
    assert len(frame) == 5571
    assert frame.index[frame.isna().any(axis=1)].tolist() == ["BR-MUN:5101837"]
    assert frame.loc["BR-MUN:5101837"].isna().all()


def test_the_levels_and_the_sexes_add_up() -> None:
    frame = municipalities()
    brazil = mundi.select([TOTAL, *COLUMNS], ["BR"]).iloc[0]
    assert (frame.dtypes == "Int64").all()
    assert frame.sum().tolist() == brazil.tolist()
    states = mundi.regions(country="BR", admin_level=1).to_dataframe([TOTAL, *COLUMNS])
    assert len(states) == 27 and states.sum().tolist() == brazil.tolist()
    assert (states[COLUMNS].sum(axis=1) == states[TOTAL]).all()


def test_the_columns_have_the_names_of_wpp() -> None:
    wpp = ROOT.parent / "mundi-data-un" / "wpp" / "schema" / "current.schema.toml"
    census = ROOT / "censo2022" / "schema" / "census.schema.toml"
    names = [[c.name for c in load_schema(path).columns] for path in (census, wpp)]
    assert names[0] == names[1]


def test_provenance() -> None:
    frame = mundi.provenance(TOTAL, ["BR", "BR-RGN:5", "BR-MT", "BR-MUN:5107925"])
    assert frame["source_id"].tolist() == ["sidra-9514-upper"] * 3 + ["sidra-9514-mun-co"]
    assert set(frame["ref"]) == {pd.Timestamp("2022-08-01")}
    assert set(frame["method"]) == {"observed"}
    assert set(frame["license_status"]) == {"restricted-risk"}


def test_verify_is_clean() -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "censo2022"]
    assert row.disabled_reason is None
