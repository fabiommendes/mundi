"""Tests for the CSV codec. Byte-exact where the format is a contract (ADR 0004)."""

import csv
import datetime as dt
import math
import os
import unicodedata
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from mundi_build.codec import (
    NA_TOKEN,
    CodecError,
    check_roundtrip,
    decode,
    encode,
    read_table,
    scale_column,
    to_float64,
    write_table,
)
from mundi_build.schema import PROV_SCHEMA, ColumnSpec, TableSchema, string_dtype


def prov(frame: pd.DataFrame) -> pd.DataFrame:
    """``frame`` plus the implicit ``_prov`` column (all 1)."""
    return frame.assign(_prov=pd.array([1] * len(frame), dtype="Int64"))


NFD_SAO = unicodedata.normalize("NFD", "São")
STRING = string_dtype()

COUNTRY = TableSchema(
    name="country",
    primary_key=("id",),
    columns=(
        ColumnSpec("id", "string", nullable=False),
        ColumnSpec("name", "string"),
        ColumnSpec("numeric_code", "string"),
        ColumnSpec("pop", "Int64"),
        ColumnSpec("share", "Float64"),
        ColumnSpec("income", "category", levels=("LMC", "UMC")),
        ColumnSpec("flag", "boolean"),
    ),
)


def country_frame() -> pd.DataFrame:
    """The S5 fixture of the spec review, minus the banned empty string."""
    return pd.DataFrame(
        {
            "id": pd.array(["NA", "BR", "CS", "XK"], dtype=STRING),
            "name": pd.array(["Namibia", "Brazil", "Serbia", None], dtype=STRING),
            "numeric_code": pd.array(["516", "076", "891", None], dtype=STRING),
            "pop": pd.array([2_540_905, None, 10, 7_794_328_161], dtype="Int64"),
            "share": pd.array([0.1 + 0.2, 1 / 3, None, 0.5], dtype="Float64"),
            "income": pd.Categorical(["UMC", "UMC", None, "LMC"], categories=["LMC", "UMC"]),
            "flag": pd.array([True, None, False, True], dtype="boolean"),
            "_prov": pd.array([1, 2, 1, 2], dtype="Int64"),
        }
    )


def test_country_exact_bytes_and_sorting() -> None:
    data = encode(country_frame(), COUNTRY)
    assert data == (
        b"id,name,numeric_code,pop,share,income,flag,_prov\n"
        b"BR,Brazil,076,\\N,0.3333333333333333,UMC,\\N,2\n"
        b"CS,Serbia,891,10,\\N,\\N,false,1\n"
        b"NA,Namibia,516,2540905,0.30000000000000004,UMC,true,1\n"
        b"XK,\\N,\\N,7794328161,0.5,LMC,true,2\n"
    )
    assert NA_TOKEN == "\\N" and len(NA_TOKEN) == 2


def test_decode_keeps_na_and_leading_zeros() -> None:
    frame = decode(encode(country_frame(), COUNTRY), COUNTRY)
    assert frame["id"].tolist() == ["BR", "CS", "NA", "XK"]  # Namibia stays "NA"
    assert frame["numeric_code"].tolist()[0] == "076"
    assert frame["name"].iloc[3] is pd.NA
    assert dict(frame.dtypes) == COUNTRY.pandas_dtypes()
    assert frame["pop"].iloc[3] == 7_794_328_161


def test_missing_string_decodes_to_pd_na() -> None:
    schema = TableSchema("s", ("id",), (ColumnSpec("id", "string"), ColumnSpec("s", "string")))
    frame = decode(b"id,s,_prov\na,\\N,1\nb,x,1\n", schema)
    assert frame["s"].iloc[0] is pd.NA
    assert frame["s"].dtype == string_dtype()
    assert frame["s"].dtype.na_value is pd.NA  # pyright: ignore[reportAttributeAccessIssue]


def test_int64_above_2_pow_53_and_extremes() -> None:
    schema = TableSchema("n", ("id",), (ColumnSpec("id", "Int64"), ColumnSpec("v", "Int64")))
    values = [2**53 + 1, 2**63 - 1, -(2**63), 0, -1]
    df = prov(
        pd.DataFrame(
            {"id": pd.array(range(5), dtype="Int64"), "v": pd.array(values, dtype="Int64")}
        )
    )
    data = encode(df, schema)
    assert data == (
        b"id,v,_prov\n0,9007199254740993,1\n1,9223372036854775807,1\n"
        b"2,-9223372036854775808,1\n3,0,1\n4,-1,1\n"
    )
    assert decode(data, schema)["v"].tolist() == values


def test_int64_rejects_floats_and_bools() -> None:
    schema = TableSchema("n", ("id",), (ColumnSpec("id", "Int64"),))
    with pytest.raises(CodecError, match="expected an integer"):
        encode(prov(pd.DataFrame({"id": [1.0, 2.0]})), schema)
    with pytest.raises(CodecError, match="expected an integer"):
        encode(prov(pd.DataFrame({"id": pd.Series([True, False], dtype=object)})), schema)
    with pytest.raises(CodecError, match="does not fit"):
        encode(prov(pd.DataFrame({"id": pd.Series([2**63], dtype=object)})), schema)


FLOATS = TableSchema("f", ("id",), (ColumnSpec("id", "string"), ColumnSpec("x", "Float64")))


def float_frame(values: Sequence[float | None]) -> pd.DataFrame:
    ids = [f"r{i}" for i in range(len(values))]
    return prov(
        pd.DataFrame({"id": pd.array(ids, dtype=STRING), "x": pd.array(values, dtype="Float64")})
    )


def test_float_edge_values_exact_bytes() -> None:
    values = [-0.0, math.inf, 5e-324, 0.1 + 0.2, -math.inf, 1e22, 1e-5, 123456789.125]
    data = encode(float_frame(values), FLOATS)
    assert data == (
        b"id,x,_prov\nr0,0.0,1\nr1,inf,1\nr2,5e-324,1\nr3,0.30000000000000004,1\n"
        b"r4,-inf,1\nr5,1e+22,1\nr6,1e-05,1\nr7,123456789.125,1\n"
    )
    back = decode(data, FLOATS)["x"].tolist()
    assert back == values  # -0.0 == 0.0
    assert math.copysign(1.0, back[0]) == 1.0  # the sign is gone: SQLite drops it too
    assert back[2] == 5e-324


def test_negative_zero_is_normalized_in_encode_and_decode(tmp_path: Path) -> None:
    data = encode(float_frame([-0.0, 0.0]), FLOATS)
    assert data == b"id,x,_prov\nr0,0.0,1\nr1,0.0,1\n"
    back = decode(b"id,x,_prov\nr0,-0.0,1\n", FLOATS)["x"].tolist()
    assert math.copysign(1.0, back[0]) == 1.0
    # a committed "-0.0" is not canonical: the byte round trip refuses it
    path = write_file(tmp_path, b"id,x,_prov\nr0,-0.0,1\n")
    with pytest.raises(CodecError, match="canonical"):
        check_roundtrip(path, FLOATS)


def test_float_nan_is_refused_and_na_is_kept() -> None:
    import numpy as np

    array = pd.arrays.FloatingArray(np.array([math.nan, 0.0]), np.array([False, True]))
    df = prov(pd.DataFrame({"id": pd.array(["a", "b"], dtype=STRING), "x": array}))
    with pytest.raises(CodecError, match="NaN") as info:
        encode(df, FLOATS)
    assert (info.value.row, info.value.column) == (0, "x")
    with pytest.raises(CodecError, match="invalid float"):
        decode(b"id,x,_prov\na,nan,1\n", FLOATS)
    back = decode(b"id,x,_prov\na,\\N,1\nb,-inf,1\n", FLOATS)["x"]
    assert back.iloc[0] is pd.NA and back.iloc[1] == -math.inf


def test_literal_backslash_n_is_not_na() -> None:
    schema = TableSchema("s", ("id",), (ColumnSpec("id", "string"), ColumnSpec("s", "string")))
    df = prov(pd.DataFrame(
        {"id": pd.array(["a", "b", "c"], dtype=STRING),
         "s": pd.array(["\\N", None, "a\\b"], dtype=STRING)}
    ))  # fmt: skip
    data = encode(df, schema)
    assert data == b"id,s,_prov\na,\\\\N,1\nb,\\N,1\nc,a\\\\b,1\n"
    back = decode(data, schema)["s"].tolist()
    assert back[0] == "\\N" and len(back[0]) == 2
    assert back[1] is pd.NA
    assert back[2] == "a\\b"


def test_special_characters_exact_bytes() -> None:
    schema = TableSchema("s", ("id",), (ColumnSpec("id", "string"), ColumnSpec("s", "string")))
    texts = ["line1\nline2", "a,b", 'say "hi"', " lead", "cr\rlf\r\nend", "ünï😀"]
    df = prov(pd.DataFrame(
        {"id": pd.array([str(i) for i in range(len(texts))], dtype=STRING),
         "s": pd.array(texts, dtype=STRING)}
    ))  # fmt: skip
    data = encode(df, schema)
    assert data == (
        b"id,s,_prov\n"
        b"0,line1\\nline2,1\n"
        b'1,"a,b",1\n'
        b'2,"say ""hi""",1\n'
        b"3, lead,1\n"
        b"4,cr\\rlf\\r\\nend,1\n" + "5,ünï😀,1\n".encode()
    )
    assert b"\r" not in data
    assert decode(data, schema)["s"].tolist() == texts


def test_crlf_copy_is_rejected() -> None:
    data = encode(country_frame(), COUNTRY)
    with pytest.raises(CodecError, match=r"\.gitattributes") as info:
        decode(data.replace(b"\n", b"\r\n"), COUNTRY)
    assert info.value.table == "country"


def test_missing_final_lf_and_bad_utf8_are_rejected() -> None:
    data = encode(country_frame(), COUNTRY)
    with pytest.raises(CodecError, match="LF"):
        decode(data[:-1], COUNTRY)
    with pytest.raises(CodecError, match="UTF-8"):
        decode(data + b"\xff\n", COUNTRY)


def test_nfd_string_rejected_with_location() -> None:
    schema = TableSchema(
        "city", ("id",), (ColumnSpec("id", "string"), ColumnSpec("name", "string"))
    )
    df = prov(
        pd.DataFrame(
            {
                "id": pd.array(["a", "b"], dtype=STRING),
                "name": pd.array(["ok", NFD_SAO], dtype=STRING),
            }
        )
    )
    with pytest.raises(CodecError, match="NFC") as info:
        encode(df, schema)
    assert (info.value.table, info.value.row, info.value.column) == ("city", 1, "name")
    assert "table 'city', row 1, column 'name'" in str(info.value)
    with pytest.raises(CodecError, match="NFC"):
        decode(f"id,name,_prov\na,{NFD_SAO},1\n".encode(), schema)


def test_empty_string_rejected_with_table_row_column() -> None:
    schema = TableSchema(
        "city", ("id",), (ColumnSpec("id", "string"), ColumnSpec("name", "string"))
    )
    df = prov(
        pd.DataFrame(
            {
                "id": pd.array(["a", "b", "c"], dtype=STRING),
                "name": pd.array(["x", "y", ""], dtype=STRING),
            }
        )
    )
    with pytest.raises(CodecError, match="empty string") as info:
        encode(df, schema)
    assert (info.value.table, info.value.row, info.value.column) == ("city", 2, "name")
    assert "table 'city', row 2, column 'name'" in str(info.value)
    with pytest.raises(CodecError, match="empty string"):
        decode(b"id,name,_prov\na,,1\n", schema)


CONTROLS = ["\x00", "\x01", "\t", "\x0b", "\x0c", "\x1b", "\x1f", "\x7f", "\x80", "\x85", "\x9f"]


@pytest.mark.parametrize("char", CONTROLS)
def test_control_characters_rejected_with_table_row_column(char: str) -> None:
    schema = TableSchema(
        "city", ("id",), (ColumnSpec("id", "string"), ColumnSpec("name", "string"))
    )
    df = prov(
        pd.DataFrame(
            {
                "id": pd.array(["a", "b"], dtype=STRING),
                "name": pd.array(["x", f"y{char}z"], dtype=STRING),
            }
        )
    )
    with pytest.raises(CodecError, match="control character") as info:
        encode(df, schema)
    assert (info.value.table, info.value.row, info.value.column) == ("city", 1, "name")
    assert "table 'city', row 1, column 'name'" in str(info.value)
    with pytest.raises(CodecError, match="control character") as info:
        decode(f"id,name,_prov\na,x,1\nb,y{char}z,1\n".encode(), schema)
    assert (info.value.table, info.value.row, info.value.column) == ("city", 1, "name")


def test_control_characters_rejected_in_category_cells() -> None:
    schema = TableSchema(
        "t", ("id",), (ColumnSpec("id", "string"), ColumnSpec("c", "category", levels=("a",)))
    )
    with pytest.raises(CodecError, match="control character"):
        decode(b"id,c,_prov\nx,a\x00,1\n", schema)


def test_cr_lf_stay_escaped_and_other_text_is_accepted() -> None:
    schema = TableSchema("t", ("id",), (ColumnSpec("id", "string"), ColumnSpec("v", "string")))
    text = "line1\r\nline2   é   \U0001f600"
    df = prov(
        pd.DataFrame({"id": pd.array(["a"], dtype=STRING), "v": pd.array([text], dtype=STRING)})
    )
    data = encode(df, schema)
    assert b"line1\\r\\nline2" in data
    assert decode(data, schema)["v"].tolist() == [text]


def test_boolean_and_category() -> None:
    data = encode(country_frame(), COUNTRY)
    assert b",true," in data and b",false," in data
    with pytest.raises(CodecError, match="levels") as info:
        encode(country_frame().assign(income=["UMC", "UMC", "XXX", "LMC"]), COUNTRY)
    assert (info.value.row, info.value.column) == (2, "income")
    with pytest.raises(CodecError, match="levels"):
        decode(data.replace(b"LMC", b"XXX"), COUNTRY)
    with pytest.raises(CodecError, match="invalid boolean"):
        decode(data.replace(b",false,", b",False,"), COUNTRY)
    with pytest.raises(CodecError, match="expected a boolean"):
        encode(country_frame().assign(flag=pd.Series([1, 0, 1, 0], dtype=object)), COUNTRY)


def test_date_and_wkb() -> None:
    schema = TableSchema(
        "g", ("id",),
        (ColumnSpec("id", "string"), ColumnSpec("d", "date"), ColumnSpec("w", "wkb")),
    )  # fmt: skip
    df = prov(
        pd.DataFrame(
            {
                "id": pd.array(["a", "b"], dtype=STRING),
                "d": pd.Series([dt.date(2022, 8, 1), None], dtype=object),
                "w": pd.Series([b"\x01\x02\xff", None], dtype=object),
            }
        )
    )
    data = encode(df, schema)
    assert data == b"id,d,w,_prov\na,2022-08-01,0102ff,1\nb,\\N,\\N,1\n"
    back = decode(data, schema)
    assert dict(back.dtypes) == schema.pandas_dtypes()
    assert back["d"].iloc[0] == pd.Timestamp("2022-08-01") and pd.isna(back["d"].iloc[1])
    assert back["w"].iloc[0] == b"\x01\x02\xff"
    assert encode(back, schema) == data
    with pytest.raises(CodecError, match="time of day"):
        encode(df.assign(d=[pd.Timestamp("2022-08-01 10:00"), None]), schema)
    with pytest.raises(CodecError, match="invalid date"):
        decode(b"id,d,w,_prov\na,2022-13-01,00,1\n", schema)
    with pytest.raises(CodecError, match="invalid wkb"):
        decode(b"id,d,w,_prov\na,2022-01-01,0,1\n", schema)


def test_a_cell_longer_than_the_field_limit_of_csv() -> None:
    schema = TableSchema("g", ("id",), (ColumnSpec("id", "string"), ColumnSpec("w", "wkb")))
    limit = csv.field_size_limit()
    shape = b"\x01\xfe" * limit
    frame = pd.DataFrame(
        {"id": pd.array(["a"], dtype=STRING), "w": pd.Series([shape], dtype=object)}
    )
    data = encode(prov(frame), schema)
    assert decode(data, schema)["w"].iloc[0] == shape
    assert csv.field_size_limit() == limit
    with pytest.raises(CodecError, match="invalid wkb"):
        decode(data.replace(b"a,01", b"a,0"), schema)
    assert csv.field_size_limit() == limit


def test_header_and_shape_errors() -> None:
    data = encode(country_frame(), COUNTRY)
    with pytest.raises(CodecError, match="header"):
        decode(data.replace(b"numeric_code", b"code"), COUNTRY)
    with pytest.raises(CodecError, match="expected 8 fields") as info:
        decode(data + b"a,b\n", COUNTRY)
    assert info.value.row == 4
    with pytest.raises(CodecError, match="columns"):
        encode(country_frame().drop(columns=["flag"]), COUNTRY)
    with pytest.raises(CodecError, match="columns"):
        encode(country_frame().assign(extra=1), COUNTRY)
    with pytest.raises(CodecError, match="escape"):
        decode(b"id,name,_prov\na,x\\q,1\n", TableSchema("t", ("id",), COUNTRY.columns[:2]))
    with pytest.raises(CodecError, match="malformed"):
        decode(b'id,name,_prov\na,"x\n', TableSchema("t", ("id",), COUNTRY.columns[:2]))


def test_missing_in_key_or_non_nullable_column_is_rejected() -> None:
    with pytest.raises(CodecError, match="non-nullable") as info:
        encode(country_frame().assign(id=pd.array(["a", None, "b", "c"], dtype=STRING)), COUNTRY)
    assert (info.value.row, info.value.column) == (1, "id")
    with pytest.raises(CodecError, match="non-nullable"):
        decode(
            b"id,name,numeric_code,pop,share,income,flag,_prov\n\\N,a,b,1,1.0,LMC,true,1\n",
            COUNTRY,
        )


def test_duplicate_primary_key_is_rejected() -> None:
    with pytest.raises(CodecError, match="duplicate primary key"):
        encode(country_frame().assign(id=["A", "A", "B", "C"]), COUNTRY)


def test_empty_table_round_trips() -> None:
    header = b"id,name,numeric_code,pop,share,income,flag,_prov\n"
    empty = decode(header, COUNTRY)
    assert len(empty) == 0
    assert dict(empty.dtypes) == COUNTRY.pandas_dtypes()
    assert encode(empty, COUNTRY) == header


def test_composite_key_sorting() -> None:
    schema = TableSchema(
        "p", ("id", "year"),
        (ColumnSpec("id", "string"), ColumnSpec("year", "Int64")),
    )  # fmt: skip
    df = prov(pd.DataFrame(
        {"id": pd.array(["b", "a", "a", "B"], dtype=STRING),
         "year": pd.array([1, 10, 2, 5], dtype="Int64")}
    ))  # fmt: skip
    assert encode(df, schema) == b"id,year,_prov\nB,5,1\na,2,1\na,10,1\nb,1,1\n"


# ----------------------------------------------------------------- round trip


def write_file(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "country.csv"
    path.write_bytes(data)
    return path


def test_check_roundtrip_accepts_canonical_file(tmp_path: Path) -> None:
    check_roundtrip(write_file(tmp_path, encode(country_frame(), COUNTRY)), COUNTRY)


def test_check_roundtrip_rejects_non_canonical_files(tmp_path: Path) -> None:
    data = encode(country_frame(), COUNTRY)
    unsorted = data.split(b"\n")
    swapped = b"\n".join([unsorted[0], unsorted[2], unsorted[1], *unsorted[3:]])
    with pytest.raises(CodecError, match="canonical"):
        check_roundtrip(write_file(tmp_path, swapped), COUNTRY)
    with pytest.raises(CodecError, match="canonical"):
        check_roundtrip(write_file(tmp_path, data.replace(b"BR,Brazil", b'BR,"Brazil"')), COUNTRY)
    with pytest.raises(CodecError, match="canonical"):
        check_roundtrip(write_file(tmp_path, data.replace(b"0.5", b"0.50")), COUNTRY)
    with pytest.raises(CodecError, match=r"\.gitattributes"):
        check_roundtrip(write_file(tmp_path, data.replace(b"\n", b"\r\n")), COUNTRY)
    with pytest.raises(CodecError, match="NFC"):
        check_roundtrip(write_file(tmp_path, data.replace(b"Brazil", NFD_SAO.encode())), COUNTRY)


def test_decode_encode_value_round_trip() -> None:
    df = country_frame()
    back = decode(encode(df, COUNTRY), COUNTRY)
    expected = df.sort_values("id").reset_index(drop=True)
    pd.testing.assert_frame_equal(back, expected, check_dtype=True, check_exact=True)


# ----------------------------------------------------------------- partitions

PARTITIONED = TableSchema(
    name="pop",
    primary_key=("state", "year"),
    columns=(
        ColumnSpec("state", "string"),
        ColumnSpec("year", "Int64"),
        ColumnSpec("n", "Int64"),
    ),
    partition_by="year:10",
)


def partition_frame() -> pd.DataFrame:
    return prov(
        pd.DataFrame(
            {
                "state": pd.array(["SP", "RJ", "SP", "RJ", "SP"], dtype=STRING),
                "year": pd.array([1999, 2000, 2000, 2015, 1990], dtype="Int64"),
                "n": pd.array([1, 2, 3, 4, 5], dtype="Int64"),
            }
        )
    )


def test_partition_by_year_names_and_content(tmp_path: Path) -> None:
    paths = write_table(partition_frame(), PARTITIONED, tmp_path)
    assert [p.name for p in paths] == ["pop--1990.csv", "pop--2000.csv", "pop--2010.csv"]
    assert all(p.name.isascii() for p in paths)
    assert (
        tmp_path / "pop--2000.csv"
    ).read_bytes() == b"state,year,n,_prov\nRJ,2000,2,1\nSP,2000,3,1\n"
    back = read_table(PARTITIONED, tmp_path)
    expected = partition_frame().sort_values(["state", "year"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(back, expected, check_dtype=True)
    for path in paths:
        check_roundtrip(path, PARTITIONED)


def test_stale_partitions_are_removed(tmp_path: Path) -> None:
    write_table(partition_frame(), PARTITIONED, tmp_path)
    other = tmp_path / "pop_other--1990.csv"
    other.write_bytes(b"keep me")
    unrelated = tmp_path / "notes.txt"
    unrelated.write_text("x")
    paths = write_table(partition_frame().query("year >= 2000"), PARTITIONED, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "notes.txt", "pop--2000.csv", "pop--2010.csv", "pop_other--1990.csv",
    ]  # fmt: skip
    assert [p.name for p in paths] == ["pop--2000.csv", "pop--2010.csv"]


def test_switching_layout_removes_the_other_layout(tmp_path: Path) -> None:
    unpartitioned = TableSchema("pop", PARTITIONED.primary_key, PARTITIONED.columns)
    write_table(partition_frame(), PARTITIONED, tmp_path)
    paths = write_table(partition_frame(), unpartitioned, tmp_path)
    assert [p.name for p in paths] == ["pop.csv"]
    assert [p.name for p in tmp_path.iterdir()] == ["pop.csv"]
    write_table(partition_frame(), PARTITIONED, tmp_path)
    assert not (tmp_path / "pop.csv").exists()


def test_partition_by_column_requires_ascii_keys(tmp_path: Path) -> None:
    schema = TableSchema(
        "br", ("id",), (ColumnSpec("id", "Int64"), ColumnSpec("state", "string")),
        partition_by="state",
    )  # fmt: skip
    df = prov(
        pd.DataFrame(
            {"id": pd.array([1, 2], dtype="Int64"), "state": pd.array(["SP", "MG"], dtype=STRING)}
        )
    )
    assert [p.name for p in write_table(df, schema, tmp_path)] == ["br--MG.csv", "br--SP.csv"]
    bad = df.assign(state=pd.array(["SP", "São Paulo"], dtype=STRING))
    with pytest.raises(CodecError, match="ASCII") as info:
        write_table(bad, schema, tmp_path)
    assert (info.value.row, info.value.column) == (1, "state")
    clash = df.assign(state=pd.array(["SP", "sp"], dtype=STRING))
    with pytest.raises(CodecError, match="case"):
        write_table(clash, schema, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["br--MG.csv", "br--SP.csv"]


def test_failed_write_leaves_directory_untouched(tmp_path: Path) -> None:
    write_table(partition_frame(), PARTITIONED, tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    bad = partition_frame().assign(state=pd.array(["SP", "RJ", "", "RJ", "SP"], dtype=STRING))
    with pytest.raises(CodecError, match="empty string"):
        write_table(bad, PARTITIONED, tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_read_table_errors(tmp_path: Path) -> None:
    with pytest.raises(CodecError, match="no partition files"):
        read_table(PARTITIONED, tmp_path)
    unpartitioned = TableSchema("pop", PARTITIONED.primary_key, PARTITIONED.columns)
    with pytest.raises(CodecError, match="not found"):
        read_table(unpartitioned, tmp_path)
    write_table(partition_frame(), PARTITIONED, tmp_path)
    (tmp_path / "pop--2000.csv").rename(tmp_path / "pop--1980.csv")
    with pytest.raises(CodecError, match="partition '2000'"):
        read_table(PARTITIONED, tmp_path)


def test_empty_partitioned_table_is_a_header_only_file(tmp_path: Path) -> None:
    empty = partition_frame().iloc[:0]
    paths = write_table(empty, PARTITIONED, tmp_path)
    assert [p.name for p in paths] == ["pop.csv"]
    assert (tmp_path / "pop.csv").read_bytes() == b"state,year,n,_prov\n"
    back = read_table(PARTITIONED, tmp_path)
    assert len(back) == 0
    assert dict(back.dtypes) == PARTITIONED.pandas_dtypes()
    check_roundtrip(tmp_path / "pop.csv", PARTITIONED)


def test_partitioned_table_becomes_empty_and_back(tmp_path: Path) -> None:
    write_table(partition_frame(), PARTITIONED, tmp_path)
    write_table(partition_frame().iloc[:0], PARTITIONED, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["pop.csv"]
    write_table(partition_frame(), PARTITIONED, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "pop--1990.csv", "pop--2000.csv", "pop--2010.csv",
    ]  # fmt: skip
    assert len(read_table(PARTITIONED, tmp_path)) == 5


def test_read_refuses_marker_and_partitions_together(tmp_path: Path) -> None:
    write_table(partition_frame(), PARTITIONED, tmp_path)
    (tmp_path / "pop.csv").write_bytes(b"state,year,n,_prov\n")
    with pytest.raises(CodecError, match="both pop.csv and partition files"):
        read_table(PARTITIONED, tmp_path)


def test_read_refuses_a_marker_with_rows(tmp_path: Path) -> None:
    (tmp_path / "pop.csv").write_bytes(b"state,year,n,_prov\nSP,2000,1,1\n")
    with pytest.raises(CodecError, match="header-only"):
        read_table(PARTITIONED, tmp_path)


def test_empty_write_still_validates_columns(tmp_path: Path) -> None:
    with pytest.raises(CodecError, match="do not match"):
        write_table(pd.DataFrame({"state": []}), PARTITIONED, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_files_are_published_through_tmp_and_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_table(partition_frame(), PARTITIONED, tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    real = os.replace
    calls: list[tuple[str, str]] = []

    def spy(src: Any, dst: Any) -> None:
        calls.append((Path(src).name, Path(dst).name))
        assert Path(src).read_bytes()  # the tmp file is complete before publishing
        real(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    write_table(partition_frame().query("year >= 2000"), PARTITIONED, tmp_path)
    assert calls == [("pop--2000.csv.tmp", "pop--2000.csv"), ("pop--2010.csv.tmp", "pop--2010.csv")]
    assert not list(tmp_path.glob("*.tmp"))
    assert before.keys() > {p.name for p in tmp_path.iterdir()}


def test_crash_before_publishing_leaves_old_files_and_no_tmp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_table(partition_frame(), PARTITIONED, tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    def boom(src: Any, dst: Any) -> None:
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="disk gone"):
        write_table(partition_frame().query("year >= 2000"), PARTITIONED, tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_unpartitioned_write_and_read(tmp_path: Path) -> None:
    paths = write_table(country_frame(), COUNTRY, tmp_path / "out")
    assert paths == [tmp_path / "out" / "country.csv"]
    pd.testing.assert_frame_equal(
        read_table(COUNTRY, tmp_path / "out"),
        country_frame().sort_values("id").reset_index(drop=True),
    )


# -------------------------------------------------------------------- scaling


def test_scale_column_exact_thousands() -> None:
    series = pd.Series([1422584.932, "0.001", 3, Decimal("2.5"), None, 12.0], name="pop")
    scaled = scale_column(series, 1000, table="wpp", column="pop")
    assert scaled.dtype == pd.Int64Dtype()
    assert scaled.name == "pop"
    assert scaled.iloc[0] == 1422584932
    assert scaled.tolist()[:4] == [1422584932, 1, 3000, 2500]
    assert scaled.iloc[4] is pd.NA
    assert scaled.iloc[5] == 12000


def test_scale_column_works_on_float_series_without_float_error() -> None:
    values = [0.1 + 0.2 + i for i in range(3)]  # 0.30000000000000004 is not a thousandth
    with pytest.raises(CodecError, match="not an integer"):
        scale_column(pd.Series(values), 1000, table="t", column="c")
    ok = scale_column(pd.Series([0.29, 1.1, 8.333]), 1000, table="t", column="c")
    assert ok.tolist() == [290, 1100, 8333]


def test_scale_column_rejects_non_integer_result() -> None:
    with pytest.raises(CodecError, match="not an integer") as info:
        scale_column(pd.Series([1.0, 0.0005]), 1000, table="wpp", column="pop")
    assert (info.value.table, info.value.row, info.value.column) == ("wpp", 1, "pop")


def test_scale_column_rejects_bad_input() -> None:
    for bad in ["abc", float("inf"), True, b"1", "NaN"]:
        with pytest.raises(CodecError):
            scale_column(pd.Series([bad], dtype=object), 1000, table="t", column="c")
    with pytest.raises(CodecError, match="fit"):
        scale_column(pd.Series([2**62]), 1000, table="t", column="c")
    with pytest.raises(CodecError, match="positive"):
        scale_column(pd.Series([1]), 0, table="t", column="c")


# ----------------------------------------------------------------- _prov column


def test_prov_is_the_implicit_last_column() -> None:
    names = [c.name for c in COUNTRY.storage_columns()]
    assert names[-1] == "_prov" and names[:-1] == [c.name for c in COUNTRY.columns]
    assert list(COUNTRY.pandas_dtypes())[-1] == "_prov"
    assert COUNTRY.column("_prov").dtype == "Int64" and not COUNTRY.column("_prov").nullable
    with pytest.raises(CodecError, match="columns"):
        encode(country_frame().drop(columns="_prov"), COUNTRY)
    with pytest.raises(CodecError, match="non-nullable") as info:
        encode(country_frame().assign(_prov=pd.array([1, None, 1, 1], dtype="Int64")), COUNTRY)
    assert (info.value.row, info.value.column) == (1, "_prov")
    with pytest.raises(CodecError, match="non-nullable"):
        decode(b"id,name,_prov\na,b,\\N\n", TableSchema("t", ("id",), COUNTRY.columns[:2]))


def test_prov_table_round_trips(tmp_path: Path) -> None:
    assert [c.name for c in PROV_SCHEMA.storage_columns()] == ["prov", "source_id", "ref", "method"]
    df = pd.DataFrame(
        {
            "prov": pd.array([2, 1], dtype="Int64"),
            "source_id": pd.array(["wpp", "wpp"], dtype=STRING),
            "ref": pd.array(["2025-01-01", "2020-01-01"], dtype=STRING),
            "method": pd.array(["derived:carry", "observed"], dtype=STRING),
        }
    )
    (path,) = write_table(df, PROV_SCHEMA, tmp_path)
    assert path.name == "_prov.csv"
    assert path.read_bytes() == (
        b"prov,source_id,ref,method\n1,wpp,2020-01-01,observed\n2,wpp,2025-01-01,derived:carry\n"
    )
    check_roundtrip(path, PROV_SCHEMA)


# --------------------------------------------------------------------- to_float64


def test_to_float64_refuses_a_computed_zero_over_zero() -> None:
    num = np.array([0.0, 1.0, 2.0])
    den = np.array([0.0, 1.0, 0.0])
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = num / den  # [nan, 1.0, inf]
    with pytest.raises(ValueError, match="NaN at row 0"):
        to_float64(ratio)
    # the pandas route is what loses the NaN on pandas >= 3: it never gets the chance
    ok = to_float64(ratio[1:])
    assert ok.dtype == pd.Float64Dtype()
    assert ok.tolist() == [1.0, math.inf]


def test_to_float64_masks_missing_values_and_keeps_inf() -> None:
    result = to_float64(np.array([math.nan, 1.5, -math.inf]), [True, False, False])
    assert result.dtype == pd.Float64Dtype()
    assert result.isna().tolist() == [True, False, False]
    assert result[1:].tolist() == [1.5, -math.inf]
    with pytest.raises(ValueError, match="NaN at row 2 \\(1 in all\\)"):
        to_float64(np.array([math.nan, 1.5, math.nan]), [True, False, False])


def test_to_float64_checks_its_arguments_and_copies() -> None:
    source = np.array([1.0, 2.0])
    result = to_float64(source)
    source[0] = 99.0
    assert result.tolist() == [1.0, 2.0]
    with pytest.raises(ValueError, match="mask"):
        to_float64(source, [True])
    with pytest.raises(ValueError, match="one-dimensional"):
        to_float64(np.zeros((2, 2)))


def test_to_float64_result_is_accepted_by_the_codec() -> None:
    values = to_float64(np.array([1.0, math.inf, 0.0]), [False, False, True])
    frame = prov(pd.DataFrame({"id": pd.array(["a", "b", "c"], dtype=STRING), "x": values}))
    assert encode(frame, FLOATS) == b"id,x,_prov\na,1.0,1\nb,inf,1\nc,\\N,1\n"
