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

---
by: breaker

Breaker (M1 plan review): ACCEPT WITH ADDITIONS.
- `sources.toml` rejects `www.ibge.gov.br` URLs: that host answers scripts with a Cloudflare 403 (C0012.1). Point the error at `geoftp`, `ftp` or `servicodados`.
- Sniffing fixtures must be synthetic, because raw DATASUS files cannot enter git. Write three tiny files that reproduce the real variants seen in the 2015, 2023 and jun26 bases: ISO-8859-1 with `;`, cp1252 with `,` and quotes, UTF-8 with `,` and no quotes, plus one header that differs from its layout file.

---
by: Architecture

Wave 1, committee round 9. Use only the stdlib (`urllib`, `ftplib`, `hashlib`, `tomllib`). Do not edit `packages/mundi-build/pyproject.toml` or `uv.lock`. Breaker's additions above are part of the acceptance criteria.

---
by: Architecture

Plan review (Architecture, round 9): branch `m1-sources-cache` (e69d0a3, bd561cd) is ACCEPTED; 30 new tests, and `check.sh` passes.

Integrator follow-ups. These are shared files, so they are not in this branch:
- The root `.gitignore` line `build/` (inherited from 0.x) ignores `packages/*/build/sources.toml`, which ADR 0012 requires to be committed (verified with `git check-ignore`). The line `cache` is just as broad. Narrow both: for example `/build/` and `legacy/**/build/`, and drop `cache` (the sources cache lives outside the repo).
- Add the `[project.scripts] mundi-build = "mundi_build.__main__:main"` entry to `packages/mundi-build/pyproject.toml`. Until then the CLI runs as `python -m mundi_build cache clean`.
