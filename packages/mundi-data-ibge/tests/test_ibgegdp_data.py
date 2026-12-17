"""The committed ibgegdp data, read through the core.

The known values were read off the raw responses of SIDRA table 5938 with a separate script.
"""

# pandas-stubs types most frame operations as unions (Series | DataFrame | scalar), which no
# annotation here can narrow.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false, reportOperatorIssue=false
# pyright: reportIndexIssue=false

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

import mundi

pytestmark = pytest.mark.usefixtures("world")

ROOT = Path(__file__).resolve().parent.parent
NAMES = [
    "gdp",
    "taxes_on_products",
    "gva",
    "gva_agriculture",
    "gva_industry",
    "gva_services",
    "gva_public_administration",
]
COLUMNS = [f"ibgegdp.{name}" for name in NAMES]
PARTS = COLUMNS[3:]
YEARS = range(2002, 2024)
FULL_YEARS = range(2002, 2022)
MUNICIPALITIES = {
    **dict.fromkeys((2002, 2003, 2004), 5560),
    **dict.fromkeys((2005, 2006, 2007, 2008), 5564),
    **dict.fromkeys((2009, 2010, 2011, 2012), 5565),
    **dict.fromkeys(range(2013, 2024), 5570),
}
FIRST_YEAR = {
    "BR-MUN:2200954": 2005,  # Aroeiras do Itaim
    "BR-MUN:5003900": 2005,  # Figueirão
    "BR-MUN:5104526": 2005,  # Ipiranga do Norte
    "BR-MUN:5104542": 2005,  # Itanhangá
    "BR-MUN:2206720": 2009,  # Nazária
    "BR-MUN:1504752": 2013,  # Mojuí dos Campos
    "BR-MUN:4212650": 2013,  # Pescaria Brava
    "BR-MUN:4220000": 2013,  # Balneário Rincão
    "BR-MUN:4314548": 2013,  # Pinto Bandeira
    "BR-MUN:5006275": 2013,  # Paraíso das Águas
}
LARGEST_GAP = {
    "state": 24_000,
    "macro_region": 2_000,
    "country": 2_000,
    "gdp_identity": 1_000,
    "gva_parts": 2_000,
}
"""The largest differences, in reais, found in the source; see ``ibgegdp/prepare.py``."""


_TABLE: list[pd.DataFrame] = []


@pytest.fixture
def table() -> pd.DataFrame:
    """Every place and year of 2002-2023, the seven columns, missing values included.

    Read once: the frame is the same for every test, and the read takes seconds.
    """
    if not _TABLE:
        ids = ["BR", *mundi.regions(country="BR", admin_level=2).ids]
        states = list(mundi.regions(country="BR", admin_level=1).ids)
        macro = [f"BR-RGN:{n}" for n in range(1, 6)]
        _TABLE.append(mundi.select(COLUMNS, ids + states + macro, year=YEARS))
    return _TABLE[0]


@pytest.mark.parametrize(
    ("region", "year", "expected"),
    [
        ("BR", 2002, [1488787276000, 218572609000, 1270214667000, 81515199000]),
        ("BR-DF", 2002, [53902200000, 6926279000, 46975921000, 165417000]),
        ("BR-MUN:3550308", 2002, [188706119000, 33670931000, 155035188000, 8535000]),
        ("BR-MUN:3550308", 2012, [538877121000, 101430124000, 437446998000, 16999000]),
        ("BR-MUN:5300108", 2021, [286943782000, 29915404000, 257028378000, 2286948000]),
        ("BR-SP", 2021, [2719751231000, 473385800000, 2246365431000, 46193518000]),
        ("BR", 2021, [9012142000000, 1298143000000, 7713999000000, 591085000000]),
    ],
)
def test_known_values(region: str, year: int, expected: list[int]) -> None:
    row = mundi.select(COLUMNS[:4], [region], year=year).iloc[0]
    assert row.tolist() == expected
    assert row.dtype == "Int64"


def test_the_other_parts_of_a_known_year() -> None:
    row = mundi.select(PARTS, ["BR-MUN:5300108"], year=2021).iloc[0]
    assert row.tolist() == [2286948000, 10235490000, 127696742000, 116809198000]


def test_2022_and_2023_have_the_gdp_only(table: pd.DataFrame) -> None:
    last = table.loc[(slice(None), [2022, 2023]), :]
    last = last.drop(index="BR-MUN:5101837", level="id")  # created in 2025, not in the table
    assert last["ibgegdp.gdp"].notna().all()
    assert last[COLUMNS[1:]].isna().all().all()
    assert table.loc[(slice(None), 2021), COLUMNS[1:]].notna().any(axis=None)
    assert mundi.select(["ibgegdp.gdp"], ["BR"], year=[2022, 2023])["ibgegdp.gdp"].tolist() == [
        10_079_676_378_000,
        10_943_345_439_000,
    ]
    assert mundi.select(["ibgegdp.gva"], ["BR"], year=2023)["ibgegdp.gva"].isna().all()


def test_without_a_year_the_gdp_is_the_one_of_2023_and_the_rest_of_2021() -> None:
    ids = ["BR", "BR-RGN:2", "BR-SP", "BR-MUN:3550308"]
    current = mundi.regions(ids).to_dataframe(COLUMNS)
    in_2023 = mundi.select(["ibgegdp.gdp"], ids, year=2023)
    assert current["ibgegdp.gdp"].to_dict() == in_2023["ibgegdp.gdp"].to_dict()
    assert current.loc["BR", "ibgegdp.gdp"] == 10_943_345_439_000
    assert current.loc["BR-MUN:3550308", "ibgegdp.gdp"] == 1_066_825_105_000
    assert current.loc["BR", "ibgegdp.gva"] == 7_713_999_000_000
    in_2021 = mundi.select(COLUMNS[1:], ids, year=2021)
    assert current[COLUMNS[1:]].to_dict() == in_2021.to_dict()
    assert str(current["ibgegdp.gdp"].dtype) == "Int64"


def test_number_of_municipalities_by_year(table: pd.DataFrame) -> None:
    municipalities = table.loc[table.index.get_level_values("id").str.startswith("BR-MUN:")]
    counts = municipalities["ibgegdp.gdp"].notna().groupby("year").sum()
    assert counts.to_dict() == MUNICIPALITIES


def test_first_year_of_the_municipalities_created_after_2002(table: pd.DataFrame) -> None:
    known = table["ibgegdp.gdp"].dropna().reset_index()
    first = known.groupby("id")["year"].min()
    first = first[first.index.str.startswith("BR-MUN:")]
    assert first[first > 2002].to_dict() == FIRST_YEAR
    early = table.loc[list(FIRST_YEAR), :].loc[(slice(None), 2002), :]
    assert early.isna().all().all()  # missing, never 0


def test_the_municipality_created_in_2025_is_not_in_the_table(table: pd.DataFrame) -> None:
    created_in_2025 = table.loc[("BR-MUN:5101837", slice(None)), :]
    assert created_in_2025.isna().all().all()
    assert mundi.provenance("ibgegdp.gdp", ["BR-MUN:5101837"], year=2023)["source_id"].isna().all()


def test_values_are_whole_thousands_of_reais(table: pd.DataFrame) -> None:
    for column in COLUMNS:
        values = table[column].dropna()
        assert (values % 1000 == 0).all(), column


def test_negative_values_and_zeros_are_kept(table: pd.DataFrame) -> None:
    gdp = table["ibgegdp.gdp"]
    assert gdp.loc[("BR-MUN:2404507", 2012)] == -19_046_000
    assert table["ibgegdp.gva"].loc[("BR-MUN:2929206", 2012)] == -358_827_000
    assert table["ibgegdp.gva"].loc[("BR-MUN:5204250", 2021)] == -227_726_000
    assert table["ibgegdp.gva_agriculture"].loc[("BR-MUN:3553658", 2015)] == -2_299_000
    assert table["ibgegdp.gva_agriculture"].loc[("BR-MUN:3303203", 2002)] == 0
    assert (table["ibgegdp.taxes_on_products"] < 0).sum() > 50
    assert (gdp.dropna() <= 0).sum() == 1  # the one municipality of 2012


def levels(table: pd.DataFrame, column: str) -> tuple[pd.DataFrame, ...]:
    """Municipalities, states, macro-regions and Brazil as year-by-id frames of one column."""
    wide = table[column].astype("float64").unstack("year")  # exact: the values are below 2**53
    ids = wide.index.to_series()
    municipalities = wide[ids.str.startswith("BR-MUN:")]
    states = wide[ids.str.fullmatch(r"BR-[A-Z]{2}")]
    macro = wide[ids.str.startswith("BR-RGN:")]
    return municipalities, states, macro, wide.loc[["BR"]]


def test_the_levels_add_up_within_the_rounding_of_the_source(table: pd.DataFrame) -> None:
    """The first digit of an IBGE code is the macro-region, the first two the state."""
    macro_of = {f"BR-{uf}": f"BR-RGN:{code[0]}" for code, uf in _STATE.items()}
    worst = dict.fromkeys(("state", "macro_region", "country"), 0)
    for column in COLUMNS:
        municipalities, states, macro, brazil = levels(table, column)
        by_state = municipalities.groupby(lambda i: "BR-" + _STATE[i[7:9]]).sum(min_count=1)
        by_macro = states.groupby(macro_of).sum(min_count=1)
        gaps = {
            "state": (by_state - states).abs().max().max(),
            "macro_region": (by_macro - macro).abs().max().max(),
            "country": (macro.sum(min_count=1) - brazil.iloc[0]).abs().max(),
        }
        for name, gap in gaps.items():
            worst[name] = max(worst[name], int(gap))
    assert worst == {name: LARGEST_GAP[name] for name in worst}


_STATE = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}  # fmt: skip


def test_gdp_is_gva_plus_taxes_and_gva_is_its_four_parts(table: pd.DataFrame) -> None:
    full = table.loc[(slice(None), list(FULL_YEARS)), :]
    full = full.dropna(subset=["ibgegdp.gdp"])
    gdp_gap = full["ibgegdp.gdp"] - full["ibgegdp.gva"] - full["ibgegdp.taxes_on_products"]
    parts_gap = full["ibgegdp.gva"] - full[PARTS].sum(axis=1)
    assert gdp_gap.notna().all() and parts_gap.notna().all()
    assert gdp_gap.abs().max() == LARGEST_GAP["gdp_identity"]
    assert parts_gap.abs().max() == LARGEST_GAP["gva_parts"]


def test_the_column_docs_say_what_the_values_are(built: dict[str, Path]) -> None:
    connection = sqlite3.connect(built["ibgegdp"])
    docs = dict(
        connection.execute(
            "SELECT column_name, doc FROM _mundi_columns WHERE table_name = 'series'"
        ).fetchall()
    )
    units = {
        unit
        for (unit,) in connection.execute(
            "SELECT unit FROM _mundi_columns WHERE table_name = 'series' AND unit IS NOT NULL"
        )
    }
    connection.close()
    assert units == {"current BRL"}
    for name in NAMES:
        assert "current prices" in docs[name] and "multiple of 1000" in docs[name]
    assert "deflator" in docs["gdp"]
    assert "2022 and 2023" in docs["gva"]


def test_provenance_is_an_estimate_at_the_end_of_the_year() -> None:
    frame = mundi.provenance("ibgegdp.gdp", ["BR", "BR-MUN:3550308"], year=[2002, 2023])
    assert frame["source_id"].tolist() == ["sidra-5938-2002", "sidra-5938-2023"] * 2
    assert frame["ref"].tolist() == [pd.Timestamp("2002-12-31"), pd.Timestamp("2023-12-31")] * 2
    assert set(frame["method"]) == {"estimated"}
    assert set(frame["provider"]) == {"ibgegdp"}
    assert set(frame["license_status"]) == {"restricted-risk"}
    assert set(frame["revision"]) == {"2016-12-14", "2025-12-19"}


def test_the_current_columns_name_the_year_of_each_value() -> None:
    gdp = mundi.provenance("ibgegdp.gdp", ["BR"])
    assert gdp["source_id"].tolist() == ["sidra-5938-2023"]
    gva = mundi.provenance("ibgegdp.gva", ["BR", "BR-MUN:5300108"])
    assert gva["source_id"].tolist() == ["sidra-5938-2021"] * 2
    assert gva["ref"].dt.year.tolist() == [2021, 2021]


def test_the_partitions_fit_the_budget() -> None:
    sizes = {path.name: path.stat().st_size for path in (ROOT / "ibgegdp" / "data").glob("*.csv")}
    assert {n for n in sizes if n.startswith("series--")} == {
        "series--2000.csv",
        "series--2010.csv",
        "series--2020.csv",
    }
    assert max(sizes.values()) < 10_000_000
    assert sum(sizes.values()) < 12_000_000


def test_verify() -> None:
    assert mundi.verify().ok
    (row,) = [p for p in mundi.providers() if p.provider == "ibgegdp"]
    assert row.disabled_reason is None
