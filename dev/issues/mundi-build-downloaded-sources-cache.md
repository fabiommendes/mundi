---
type: issue
status: backlog
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
---

# mundi-build: downloaded-sources cache

Implements ADR 0012, in `packages/mundi-build`. Independent of the codec issues.

## Scope
- Cache at `$MUNDI_CACHE_DIR`, then `$XDG_CACHE_HOME/mundi/sources`, then `~/.cache/mundi/sources`; files stored as `<provider>/<sha256-prefix>-<filename>`.
- `build/sources.toml` with URL, sha256, license and `kind` (`http`, `ftp`, `manual`).
- Hash mismatch fails the build.
- `ftp://` support.
- Sniffing of encoding and separator, recorded for `_mundi_sources`.
- `mundi-build cache clean`.

## Acceptance criteria
- Tests run offline, against a local HTTP server and a fake FTP fixture.
- A mismatched hash fails with a message saying which file and which hash.
- A `manual` entry without the file gives instructions instead of downloading.
