---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Source of truth for processed data in git: schema.toml plus a single CSV codec, with budgets

Source: RFC D4.6, revision 3 S5 and S7 (findings R8, R11, R12), revision 4 N5.

Amended in committee round 5 (Breaker B4, B5, B6, B11, B16).

Amended in committee round 7 (Breaker C0004.1, C0004.2).

Amended in committee round 11 (D2: byte identity within one environment, content identity across environments).

Amended on acceptance of RFC `reading-historic-id-year-columns` (table keys per universe).

## Context

Processed data must be reviewable and reproducible. Raw sources never enter git or a wheel (AGENTS.md). Default pandas CSV reading corrupts our data: `NA` (Namibia) is read as NaN, `076` becomes 76.0, `Int64` becomes float64, and empty and missing strings collapse into one (R8). The Brazilian municipal projection alone is 29 MB of CSV (R12). Natural Earth at 1:10m is 31.2 MiB installed (R11).

## Options considered

- Commit processed data as CSV with a dtype sidecar, as Parquet (binary, needs pyarrow at build time), or as gzipped CSV (no readable diff).
- Build from upstream downloads in CI and commit nothing.

## Decision

- For each table, git holds:
  - `<table>.schema.toml`: dtypes, nullability, kind, fill policy, provenance flags, unit and doc. It is the single truth for the schema, and `_mundi_columns` is derived from it.
  - The data as UTF-8 CSV, NFC-normalized, with LF line endings, sorted by primary key.
- One codec in `mundi-build` writes and reads every committed CSV.
  - It reads with the schema dtypes and `keep_default_na=False`.
  - The NA token is `\N`. A backslash in data is written `\\`, so the literal string `\N` is `\\N` and never collides with NA (B4).
  - CR and LF in values are escaped as `\r` and `\n`, so each record is one line (B5).
  - It refuses empty strings, refuses strings that are not NFC (upstream text is normalized before writing, never silently by the codec), and never round-trips integers through float.
  - `r2 check` checks every committed table three ways: bytes are unchanged by decode then encode; `decode(encode(df))` equals `df` in values and dtypes; every decoded string is NFC (B4).
- Provenance is stored normalized in git as in the SQLite: a `_prov.csv` table plus an integer `_prov` column per row (B6, see ADR 0007).
- Tables of kind `frame` are wide on the bin axis and long on year. M2 and M3 use 5-year age bins.
- Table keys are fixed by universe. A table with `universe = "historic"` has `primary_key = ["id", "year"]`, with `id` a non-nullable string and `year` a non-nullable Int64. A region-universe table that exports columns has `primary_key = ["id"]`. The schema loader refuses any other key, and the core import check disables a provider that has one. Identity, relation and metadata tables, and the spine, are exempt. There are no other key axes in 1.0: sex, age and projection variant are columns or separate tables, with one frame table per sex.
- `schema.toml` declares the bin edges of each `frame` table and whether the last bin is open-ended (WPP and Census 2022 end at 100+, the IBGE projections at 90+). Comparing or joining frames with different edges raises an error; nothing reindexes silently (C0004.1).
- Values are scaled to persons at build time (WPP publishes thousands with three decimals). The build fails if a scaled value is not an integer, so nothing is rounded (C0004.2).
- Partitioning uses a key declared in `schema.toml` (`partition_by = "year:10"` or a column such as `state`), never one derived from size. File names are ASCII, `<table>--<key>.csv`. Changing the key is a schema change (B16).
- Budgets:
  - 10 MB per CSV file; larger tables are partitioned by year range or by state.
  - 50 MB of CSV per provider.
  - 25 MiB installed per wheel, measured by `r2 check`.
  - Over budget, the provider moves to its own distribution (see the ADR on providers and distributions).
- No gzip and no Parquet in git.
- Builds are reproducible, in two senses (committee D2, round 11):
  - The reference date is an explicit build input, and `SOURCE_DATE_EPOCH` sets every timestamp.
  - Within one environment (the same `uv.lock` and the same SQLite library), the same inputs and `SOURCE_DATE_EPOCH` give byte-identical files; `r2 check` builds twice under libfaketime at distant dates and compares bytes (N5).
  - Across environments, two builds of the same inputs have the same content: `r2 check` compares a canonical dump, every table including `_mundi_*` sorted by primary key (by all columns for keyless tables), excluding `sqlite_stat*` and the SQLite header.
  - Byte identity across environments is not promised: the header records the library version (offset 96), and page layout and ANALYZE statistics may differ between SQLite versions.

## Consequences

- A change to a figure shows up as a diff in review.
- The repository grows with each data release. Git delta compression and the budgets bound the growth.
- Releases do not depend on upstream availability. Re-processing upstream is a maintainer action, cached under the ADR on the source cache.
- Natural Earth 1:10m and the Brazilian municipal shapes do not fit the budget in phase 1 and wait for a runtime-download RFC. Natural Earth admin-0 plus admin-1 at 1:50m takes 2.92 MiB (B11).
- Measured against the budget: the BR municipal projection takes 16.99 MiB without provenance, 28.48 MiB with three text provenance columns, and 17.44 MiB with the normalized `_prov` (B6).

---
by: Architecture

Architecture position on committee D2 (round 11): agree with the Breaker. Proposed wording, replacing the reproducibility sub-bullets: 'Builds are reproducible in two senses. (1) Within one environment (the same uv.lock and the same SQLite library), the same inputs and SOURCE_DATE_EPOCH give byte-identical files; r2 check builds twice under libfaketime at distant dates and compares bytes. (2) Across environments, two builds of the same inputs have the same content: r2 check compares a canonical dump, every table including _mundi_* sorted by primary key (by all columns for keyless tables), excluding sqlite_stat* and the SQLite header. Byte identity across environments is not promised: the header records the library version (offset 96), and page layout and ANALYZE statistics may differ between SQLite versions.'
