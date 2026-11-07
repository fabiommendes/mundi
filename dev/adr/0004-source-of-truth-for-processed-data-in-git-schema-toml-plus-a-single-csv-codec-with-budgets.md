---
type: adr
status: proposed
tags: [phase-1, committee]
created: 2026-11-07
creator: Architecture
---

# Source of truth for processed data in git: schema.toml plus a single CSV codec, with budgets

Source: RFC D4.6, revision 3 S5 and S7 (findings R8, R11, R12), revision 4 N5.

## Context

Processed data must be reviewable and reproducible. Raw sources never enter git or a wheel (AGENTS.md). Default pandas CSV reading corrupts our data: `NA` (Namibia) is read as NaN, `076` becomes 76.0, `Int64` becomes float64, and empty and missing strings collapse into one (R8). The Brazilian municipal projection alone is 29 MB of CSV (R12). Natural Earth at 1:10m is 31.2 MiB installed (R11).

## Options considered

- Commit processed data as CSV with a dtype sidecar, as Parquet (binary, needs pyarrow at build time), or as gzipped CSV (no readable diff).
- Build from upstream downloads in CI and commit nothing.

## Decision

- For each table, git holds:
  - `<table>.schema.toml`: dtypes, nullability, kind, fill policy, provenance flags, unit and doc. It is the single truth for the schema, and `_mundi_columns` is derived from it.
  - The data as UTF-8 CSV, NFC-normalized, with LF line endings, sorted by primary key.
- One codec in `mundi-build` writes and reads every committed CSV. It reads with the schema dtypes and `keep_default_na=False`. The NA token is `\N`. It refuses empty strings and never round-trips integers through float. `r2 check` round-trips every committed table byte for byte.
- Tables of kind `frame` are wide on the bin axis and long on year. M2 and M3 use 5-year age bins.
- Budgets:
  - 10 MB per CSV file; larger tables are partitioned by year range or by state.
  - 50 MB of CSV per provider.
  - 25 MiB installed per wheel, measured by `r2 check`.
  - Over budget, the provider moves to its own distribution (see the ADR on providers and distributions).
- No gzip and no Parquet in git.
- Builds are reproducible:
  - The reference date is an explicit build input.
  - `SOURCE_DATE_EPOCH` sets every timestamp.
  - `r2 check` builds twice under libfaketime at distant dates and compares the outputs byte for byte (N5).

## Consequences

- A change to a figure shows up as a diff in review.
- The repository grows with each data release. Git delta compression and the budgets bound the growth.
- Releases do not depend on upstream availability. Re-processing upstream is a maintainer action, cached under the ADR on the source cache.
- Natural Earth 1:10m and the Brazilian municipal shapes do not fit the budget in phase 1 and wait for a runtime-download RFC.
