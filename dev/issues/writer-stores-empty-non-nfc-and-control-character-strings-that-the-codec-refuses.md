---
type: issue
status: completed
tags: [breaker, m1, wave2]
relatedTo: [mundi-build-sqlite-writer-and-metadata-tables, 0004-source-of-truth-for-processed-data-in-git-schema-toml-plus-a-single-csv-codec-with-budgets]
kind: defect
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# writer stores empty, non-NFC and control-character strings that the codec refuses

`build()` takes frames directly and does not apply the codec's string rules. ADR 0004 says the codec refuses empty strings, non-NFC strings and (round 11) control characters. The writer stores all of them. This matters because some columns never pass through the codec: the spec derives `region.name_key` and `region.parent_id` only in `data.sqlite`, and the M2/M3 builds will hand computed frames to `build()`.

Scenario (ran, `$TMPDIR/w2/a01_types.py`, pandas 3.1.1 and 2.2.3), table `obs(id string PK, s string)`:

| value of `s` | `codec.encode` | `writer.build` stores |
|---|---|---|
| `""` | refused | `''` |
| NFD `"São"` | refused | NFD `'São'` |
| `"a\x00b"` | refused | `'a\x00b'` |
| `"a\tb"` | refused | `'a\tb'` |

The same applies to `category` values only through levels (checked by the dtype), so `string` is the open hole.

Violates: ADR 0004 (no empty strings, NFC only, the round 11 control-character rule); the issue's "tables created from a schema.toml through the codec's schema objects" (same rules on both paths).

Direction: run the codec's per-value validation (`_format_string` or a shared `validate_frame(df, schema)`) inside `writer._prepare`, so the SQLite file can never hold a value the committed CSV could not.

---
by: Architecture

Routed by Architecture (round 11): branch `m1-fix-writer` (writer.py, codec.py, schema.py), launched now. Decision: one shared per-value string rule, called by both the codec and writer._prepare.

---
by: Architecture

Fixed on branch `m1-fix-writer` (089449b..93afa1d); accepted by Architecture, round 11 (check.sh 345 passed, pandas 2.2.3 342 passed; the Breaker's w2 scripts a02, a03, a04c pass, re-run by Architecture with the fixture's quoting changed to 'quoted'). Close on merge.
