---
type: note
status: open
kind: investigation
tags: [committee, m1]
created: 2026-11-07
creator: breaker
---

# Breaker attack on M1 wave 1 (codec, schema, sources)

Attack on the merged M1 wave 1 (`packages/mundi-build/mundi_build/{codec,schema,sources}.py` on `main` at c348400), by the Breaker member, 2026-11-07.

"Ran" means executed with the repository venv (Python 3.12.13, pandas 3.1.1), plus a scratch venv with pandas 2.2.3 for the dtype check. Scripts are in `$TMPDIR/w1` (`a1.py` codec and schema, `a2.py` sources with a local HTTP server, `a3.py` pandas 2.2 against 3.1). Nothing in the repository was modified, apart from the r2 entries below.

## Defects (one issue each, milestone M1)

**W1. `clean_cache` deletes whatever directory `MUNDI_CACHE_DIR` points to (high)**
- Affected Scope: `sources.clean_cache`, the CLI `mundi-build cache clean`.
- Scenario: `MUNDI_CACHE_DIR=.`, or the variable pointing at a project folder.
- Result: `shutil.rmtree(..., ignore_errors=True)` wipes it silently. The only guard is `/` and the home directory.
- Confirmed by: ran.
- Direction: delete only cache-created files (a marker file, or `<provider>/<12-hex>-*`).
- Issue: `clean-cache-deletes-whatever-directory-mundi-cache-dir-points-to`.

**W2. `retrieved` is taken from the file mtime (medium)**
- Affected Scope: `sources.source_record`, ADR 0004 reproducible builds, `_mundi_sources`.
- Scenario: a `cp` or `touch` of the cached file, or another maintainer downloading it.
- Result: `retrieved` went from `2026-11-07` to `1970-01-01` after `os.utime`. Identical inputs build different SQLite bytes on different machines, and the libfaketime double build cannot catch it.
- Confirmed by: ran.
- Direction: `retrieved` becomes a reviewed field in `sources.toml`.
- Issue: `source-record-takes-retrieved-from-file-mtime-breaking-reproducible-builds`.

**W3. The `www.ibge.gov.br` refusal is incomplete (low)**
- Scenario and result: `https://www.ibge.gov.br./x.csv` (trailing dot) and `https://ibge.gov.br/x.csv` are accepted. Redirects to any host are followed silently (302 tested). Uppercase is handled correctly.
- Confirmed by: ran.
- Direction: normalize the host before comparing, and decide on the apex and on cross-host redirects.
- Issue: `www-ibge-gov-br-refusal-bypassed-by-a-trailing-dot-the-apex-host-and-redirects`.

**W4. `sniff` decides the encoding from the first 64 KiB only (low)**
- Scenario: 72 KB of ASCII followed by `São` in ISO-8859-1.
- Result: sniffed as `utf-8`.
- Confirmed by: ran.
- Direction: validate the whole file as UTF-8 when the sample is pure ASCII.
- Issue: `sniff-misdetects-encoding-when-the-first-64-kib-are-ascii`.

**W5. A `Float64` primary key accepts NaN (low)**
- Result: two NaN keys pass the duplicate check, and `encode` of the same rows in another order gives different bytes.
- Confirmed by: ran.
- Direction: forbid `Float64`/`wkb` primary keys, or NaN in keys.
- Issue: `float64-primary-keys-accept-nan-duplicates-pass-and-encode-is-not-canonical`.

**W6. Control characters are accepted (low)**
- Result: `"x\x00y"` encodes and decodes unchanged. A NUL makes git treat the committed CSV as binary, so the reviewable diff of ADR 0004 is lost.
- Confirmed by: ran.
- Direction: refuse C0 controls except the escaped CR/LF.
- Issue: `codec-accepts-nul-and-other-control-characters-turning-committed-csv-into-binary-for-git`.

**W7. Schema validation gaps (low)**
- Result: `fill_policy = "bogus"` is accepted (ADR 0011 allows `none | sum_children(rel)`). `universe = "historic"` is accepted without `year` in the key. A frame's `bins` are tied to no column, so C0004.1 has nothing to compare.
- Confirmed by: ran.
- Issue: `schema-accepts-free-text-fill-policy-historic-tables-without-year-and-frame-bins-tied-to-no-column`.

**W8. A corrupt cached file has no recovery path (low)**
- Result: every `fetch` raises `HashMismatchError` with "update the hash in sources.toml", the wrong advice for local corruption. An unwritable cache directory raises a bare `PermissionError`.
- Confirmed by: ran.
- Issue: `corrupt-cached-source-has-no-recovery-path-and-a-misleading-message`.

**W9. Partitioned tables cannot be empty, and `write_table` is not atomic per file (low)**
- Result: `write_table` of an empty partitioned table raises, and `read_table` raises with no files. Each file is written in place with `write_bytes`.
- Confirmed by: ran (empty case); traced (atomicity).
- Issue: `partitioned-tables-cannot-be-empty-and-write-table-writes-files-non-atomically`.

## Attacks that found nothing

- **Codec escapes:**
  - The literal `\N` is stored as `\\N`. Embedded CR/LF are escaped. Quotes and commas use QUOTE_MINIMAL with doubled quotes.
  - A hand-edited quoted `"\N"` decodes as NA, but re-encodes unquoted, so `check_roundtrip`'s byte check catches it.
  - An invalid escape (`a\N` inside text) fails.
- **NFC:** enforced on write for strings, enforced by the schema on category levels, and detected on read.
- **Floats:** `Float64` keeps NaN and NA distinct. `-0.0`, `inf`, `-inf` and `5e-324` round-trip, and floats overflowing to inf on read are refused.
- **Int64 and dates:** `Int64` at ±2^63 bounds is exact, with no float path. Dates at `datetime64[s]`, including 1600-01-01; a tz-aware midnight writes its local date; a time of day is refused.
- **wkb:** lowercase hex; uppercase hex is caught by the byte check.
- **Keys and partitions:**
  - Duplicate primary keys are refused (non-float keys).
  - A row in the wrong partition file is refused, and stale partitions are removed.
  - Partition keys are ASCII-only and checked for case-fold collisions; table names cannot contain `--`, so the stale-file glob cannot hit another table.
- **File-level rejects:** a CRLF file is refused with a clear message, and a BOM file is refused (as a header mismatch). Empty and 1-row tables work.
- **Size:** 1e6 rows × 5 columns encode in 8.7 s and decode in 3.6 s (52 MiB). Fine against the 10 MB per file budget.
- **pandas versions:** `string_dtype()` gives `StringDtype(python, na_value=<NA>)` on pandas 3.1.1 and `string[python]` with `pd.NA` on 2.2.3. Decoded dtypes and NA are identical on both, and bytes are stable. `read_table`/`decode` never call `pd.read_csv`.
- **Schema rejects:** duplicate TOML keys, unknown or unsigned dtypes, a missing or unknown primary key, unsorted or float bin edges, `scale` on a non-`Int64` column, and NFD or empty category levels.
- **Sources:**
  - A hash mismatch on download leaves no partial file (temp file plus `os.replace`).
  - A missing `manual` entry gives instructions.
  - Uppercase `WWW.IBGE.GOV.BR` is refused.
  - `..` and `%2E%2E` / `%5C` in the URL filename are refused.
  - Concurrent fetches of one entry each write their own temp file, and `os.replace` is atomic (traced).
  - Two entries with the same URL and different hashes get different cache paths, and the wrong one fails loudly.
- **Not a defect here:** two tables with the same name in different directories cannot be detected by `load_schema`. Name uniqueness belongs to the writer (wave 2) and is noted on its issue scope.
