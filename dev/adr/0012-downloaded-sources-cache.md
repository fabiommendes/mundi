---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Downloaded-sources cache

Source: RFC D6.

Amended in committee round 7 (Breaker C0012.1, C0012.2, C0012.3).

Amended in committee round 11 (wave 1 defects W1, W2, W8; `sources.toml` fields, apex refusal, `cache clean` marker).

Amended in committee round 13 (clarification: source kind `curated` for tables maintained in git).

## Context

Raw sources are downloaded by maintainers in order to produce the committed tables, and they must never enter git or a wheel. The legacy code caches into scattered locations (`~/.ibge-cache.db`, `./mundi-data`).

## Options considered

- A repo-local ignored folder, or a per-user cache.
- Downloads at runtime, or at build time only.

## Decision

- Only `mundi-build` downloads anything. The runtime of `mundi` never downloads.
- Cache location, in order of precedence:
  1. `$MUNDI_CACHE_DIR`
  2. `$XDG_CACHE_HOME/mundi/sources`
  3. `~/.cache/mundi/sources`
  Files are stored as `<provider>/<sha256-prefix>-<filename>`.
- Each provider lists its raw inputs in `build/sources.toml`, with URL, expected sha256, license and the retrieval date. Each entry requires `retrieved` (ISO date) and `license_status`; `attribution` is required when the status is `attribution-required`. `encoding`, `separator` and `quoting` are optional reviewed fields, filled from `python -m mundi_build sources sniff FILE`. `_mundi_sources` rows are built from `sources.toml` alone, never from file times, so wheels build offline and reproducibly (ADR 0004).
  - A hash mismatch fails the build.
  - Updating the hash is a reviewed diff that records the upstream change; `retrieved` is updated in the same diff.
  - Nothing is evicted automatically. `mundi-build cache clean` deletes only what `fetch` created, inside a root marked by a `.mundi-cache` file; an unmarked root, or one containing the current directory, is refused.
- IBGE inputs use `geoftp.ibge.gov.br`, `ftp.ibge.gov.br` or `servicodados.ibge.gov.br`. `www.ibge.gov.br` answers scripts with a Cloudflare challenge (HTTP 403) (C0012.1). The apex `ibge.gov.br` is refused as well, after host normalization (trailing dot, case), and the refusal applies at every redirect hop.
- The downloader supports `ftp://` (DATASUS Base Territorial is at `ftp://ftp.datasus.gov.br/territorio/`). DATASUS files change encoding (ISO-8859-1, cp1252, UTF-8) and separator (`,` or `;`) between releases and between tables, so the reader sniffs both and records them in `_mundi_sources` (C0012.2).
- Entries with `kind = "manual"` cover inputs a maintainer obtains by hand and transcribes (the WESP 2026 PDF). They are pinned by the sha256 of the obtained file, and the transcription is reviewed against the cited pages (C0012.3).
- Entries with `kind = "curated"` cover tables maintained by hand inside the repository (`build/curated/*.csv`). They have no `url` and no `sha256`: their bytes are already fixed by `_mundi_inputs`, so a fake hash is never recorded (committee round 13).
- Runtime downloads (1:10m geometry, municipal shapes) are out of phase 1 and need their own RFC.

## Consequences

- Upstream changes become visible in review.
- Users stay offline-safe.

---
by: Architecture

🟡 Clarification proposed by Architecture (round 11, issue source-record-takes-retrieved-from-file-mtime-breaking-reproducible-builds), for the coordinator to apply as 'Amended in committee round 11': in the bullet 'Each provider lists its raw inputs in build/sources.toml, with URL, expected sha256 and license', add 'and the retrieval date (retrieved), updated in the same reviewed diff as the hash. The build never takes the retrieval date from file times.' No change of direction: ADR 0004 already requires reproducible bytes.

---
by: Architecture

🟡 Extends the round 11 clarification above, after m1-fix-sources (for the coordinator to apply): (1) each sources.toml entry requires `retrieved` (ISO date) and `license_status`; `attribution` is required for `attribution-required`; `encoding`, `separator` and `quoting` are optional reviewed fields filled from `python -m mundi_build sources sniff FILE`; `_mundi_sources` rows are built from sources.toml alone. (2) The IBGE bullet also refuses the apex `ibge.gov.br`, after host normalization, at every redirect hop. (3) `cache clean` deletes only what fetch created, in a root marked by `.mundi-cache`.
