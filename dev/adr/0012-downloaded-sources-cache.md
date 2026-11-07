---
type: adr
status: proposed
tags: [phase-1, committee]
created: 2026-11-07
creator: Architecture
---

# Downloaded-sources cache

Source: RFC D6.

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
- Each provider lists its raw inputs in `build/sources.toml`, with URL, expected sha256 and license.
  - A hash mismatch fails the build.
  - Updating the hash is a reviewed diff that records the upstream change.
  - Nothing is evicted automatically. `mundi-build cache clean` removes the cache.
- Runtime downloads (1:10m geometry, municipal shapes) are out of phase 1 and need their own RFC.

## Consequences

- Upstream changes become visible in review.
- Users stay offline-safe.
