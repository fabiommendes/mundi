---
type: issue
status: completed
tags: [breaker, m1, wave2]
relatedTo: [mundi-build-sqlite-writer-and-metadata-tables, 0004-source-of-truth-for-processed-data-in-git-schema-toml-plus-a-single-csv-codec-with-budgets]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# negative zero is kept by the codec but read back as 0.0 from SQLite

SQLite stores a REAL with an integral value in integer form on disk, so `-0.0` is read back as `0.0`. The codec keeps `-0.0` in the CSV (`b'a,...,-0.0,1'`) and decodes it with its sign, so the committed CSV and `data.sqlite` disagree on the value.

Scenario (ran, `$TMPDIR/w2/a01_types.py`, pandas 3.1.1 and 2.2.3): `Float64` column with `[-0.0, inf, -inf, 5e-324]`. The SQLite file returns `0.0, inf, -inf, 5e-324`. Int64 at -2^63 and 2^63-1 round-trips.

Impact is small (a sign that only shows in `1/x` or `math.copysign`), but it breaks "decode(encode(df)) equals df" if anyone compares SQLite output with the CSV, for example `mundi.verify()`.

Violates: ADR 0004 (one value, two representations) in spirit.

Direction: normalize `-0.0` to `0.0` in the codec (encode and decode) and the writer, or refuse it; pick one and pin it in a test.

---
by: Architecture

Routed by Architecture (round 11): branch `m1-fix-writer` (writer.py, codec.py, schema.py), launched now. Decision: normalize -0.0 to 0.0 in codec encode and decode and in the writer; a committed -0.0 then fails the byte round-trip check.

---
by: Architecture

Fixed on branch `m1-fix-writer` (089449b..93afa1d); accepted by Architecture, round 11 (check.sh 345 passed, pandas 2.2.3 342 passed; the Breaker's w2 scripts a02, a03, a04c pass, re-run by Architecture with the fixture's quoting changed to 'quoted'). Close on merge.
