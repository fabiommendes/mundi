"""A deliberately broken build: it reads the clock through pandas.

Usage: ``python clock_trap_build.py TARGET.sqlite``. It builds a tiny file whose only
table holds ``pd.Timestamp.now()``. ``freezegun`` patches ``datetime`` and ``time`` but
not this call (it goes through the C clock), so a freezegun-based reproducibility test
passes on it; the double build of ``scripts/data_checks.py`` must not: two runs write two
different stamps, and under libfaketime at two dates they differ by years.

Ported from the breaker's trap script (N5). Tests only; never imported by the product.
"""

import sys
from pathlib import Path

import pandas as pd
from mundi_build.schema import ColumnSpec, TableSchema, string_dtype
from mundi_build.writer import PackageMeta, ProvRecord, TableInput, build

SCHEMA = TableSchema(
    "stamp",
    ("id",),
    (ColumnSpec("id", "string", nullable=False), ColumnSpec("seen", "string")),
)


def main(target: Path) -> None:
    now = str(pd.Timestamp.now())  # the trap: not covered by freezegun
    frame = pd.DataFrame(
        {
            "id": pd.Series(["A"], dtype=string_dtype()),
            "seen": pd.Series([now], dtype=string_dtype()),
            "_prov": pd.Series([1], dtype="Int64"),
        }
    )
    source = {
        "source_id": "trap-src",
        "publisher": "Trap",
        "dataset": "trap",
        "revision": "r1",
        "url": "https://example.org/trap.csv",
        "license": "CC0",
        "attribution": "Trap",
        "license_status": "open",
        "retrieved": "2026-01-02",
        "sha256": "ab" * 32,
        "encoding": "utf-8",
        "separator": ",",
        "quoting": "quoted",
    }
    meta = PackageMeta("mundi-data-trap", "trap", "2026.11.0", {}, None, None)
    target.parent.mkdir(parents=True, exist_ok=True)
    build(
        target,
        meta=meta,
        tables=[TableInput(SCHEMA, frame)],
        sources=[source],
        prov=[ProvRecord(1, "trap-src", "2020-01-01", "observed")],
        source_date_epoch=1_700_000_000,
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
