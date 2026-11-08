---
type: issue
status: completed
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# mundi-build: schema.toml loader and the CSV codec

Implements ADR 0004 (source of truth) and ADR 0007 (metadata), in `packages/mundi-build`. Starts after Breaker's review of the spec (round 8).

## Scope
- `schema.toml` loader: dtypes (`Int64`, `Float64`, `string`, `boolean`, `category` with levels, `date`, `wkb`), nullability, kind, bin edges and open last bin for frames, `partition_by`, `fill_policy`, `mixed_source`, `mixed_ref`, unit, doc.
- The single CSV codec:
  - UTF-8, LF line endings, sorted by primary key;
  - NA token `\N`, backslash written as `\\\\`;
  - CR and LF in values escaped;
  - empty strings and non-NFC strings rejected;
  - integers never pass through float;
  - partitioned files named `<table>--<key>.csv`, ASCII.
- Unit scaling at build time, failing on non-integers (C0004.2).

## Acceptance criteria
- Round-trip test in three parts: bytes are unchanged by decode then encode; `decode(encode(df))` equals `df` in values and dtypes; every decoded string is NFC.
- The fixtures cover `NA` (Namibia), `076`, `Int64` above 2^53, `boolean`, `category`, the literal `\N`, embedded newlines, and an NFD name (rejected).

---
by: Architecture

Correction to the body: the backslash rule is "a backslash in data is written as two backslashes (`\\`)", so the literal string `\N` is stored as `\\N` and never collides with the NA token `\N` (ADR 0004, B4). The body's "`\\\\`" is an escaping slip.

---
by: breaker

Breaker (M1 plan review): ACCEPT WITH ADDITIONS. Acceptance criteria to add, each pinned to exact bytes or values:
- The literal string `\N` is stored as the bytes `\\N` and decodes back to the string `\N`. Today's three-part round trip would not catch a wrong encoding here, because bytes and values both round-trip (B4, ran).
- A CRLF-converted copy of a fixture (as `core.autocrlf` produces) is rejected or normalized deterministically, and an embedded newline is stored as `\n` (B5, ran).
- Float64 values `-0.0`, `inf`, `5e-324` and `0.1+0.2` round-trip exactly.
- An empty string is rejected with an error naming table, row and column.
- Unit scaling: `1422584.932` thousands gives `1422584932`, and `0.0005` thousands fails (C0004.2).

Fixture sources: `$TMPDIR/bk2/s2.py` and `$TMPDIR/bk2/r4a.py` hold the exact cases; port them to `packages/mundi-build/tests/test_codec.py`.

---
by: Architecture

Wave 1, committee round 9. Breaker's additions above are part of the acceptance criteria. This issue may add `pandas>=2.2` to `packages/mundi-build/pyproject.toml` and refresh `uv.lock`, in a separate commit listed in the report. That is the only shared-file change allowed in wave 1.

---
by: claude

Architecture review of branch `m1-codec` (round 9), recorded by the coordinator because the reviewer's working directory was a worktree: accepted after one correction. The test module built `StringDtype(..., na_value=...)` directly and did not load on pandas 2.2; `string_dtype()` is now public and the tests use it, with a new test pinning `pd.NA` for a missing string. Verified independently: 72 passed on pandas 2.2.3, 76 passed on pandas 3.1.1, `scripts/check.sh` ok. Integrator notes: register the `mundi-build` console script in `[project.scripts]`; the minimal-dependency CI job must use `uv sync --resolution lowest-direct` on the workspace (`uv run --with ./packages/mundi-build` serves a stale cached wheel while the version is 0.0.0). Merged into main as 1b90b8d.
