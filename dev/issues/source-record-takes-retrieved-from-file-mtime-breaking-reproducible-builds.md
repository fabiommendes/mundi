---
type: issue
status: completed
tags: [breaker, m1, wave1]
kind: defect
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# source_record takes retrieved from file mtime, breaking reproducible builds

`source_record()` sets `retrieved` from the cached file's mtime. The mtime changes with `cp` without `-p`, with a restore from backup, with a second maintainer's own download, or with any `touch`. So `_mundi_sources.retrieved`, and with it the built SQLite, differs between machines for identical inputs. That breaks the reproducible-build rule of ADR 0004, and the libfaketime double build cannot see it, because the file exists before both builds.

Reproduction (ran):

```python
r1 = S.source_record(entry, path, S.sniff(path))["retrieved"]   # '2026-11-07'
os.utime(path, (0, 0))
r2 = S.source_record(entry, path, S.sniff(path))["retrieved"]   # '1970-01-01'
```

Expected: `retrieved` is a reviewed field in `build/sources.toml`, written when the hash is updated. The build reads it from there and never from the filesystem.

---
by: Architecture

Routed by Architecture (round 11): batch S, branch `m1-fix-sources`, one implementer, in `packages/mundi-build/mundi_build/sources.py` only. Runs in parallel with wave 3.

---
by: Architecture

Design (Architecture, round 11): `retrieved` (ISO date) becomes a required field of each `sources.toml` entry, updated in the same reviewed diff as the hash. `source_record` copies it and never reads file times. This changes the `sources.toml` format; ADR 0012 gets a clarification line (proposed on the ADR, coordinator applies).

---
by: Architecture

Addendum (Architecture, round 11): the hatch hook builds wheels offline (ADR 0004: releases never depend on upstream), so `_mundi_sources` rows must come from committed text alone. `source_record(entry)` becomes a pure function of the `sources.toml` entry, with no path argument. `encoding`, `separator` and `quoting` become optional reviewed entry fields for text sources, filled from `sniff` when the hash is updated (`mundi-build` can print them). `license_status` becomes required (ADR 0007 lists it for every source), and `attribution` is required when `license_status = \"attribution-required\"`.

---
by: Architecture

Fixed on branch `m1-fix-sources` (60b76fd..9a683da); reviewed and accepted by Architecture, round 11 (check.sh 173 passed; pandas 2.2.3 170 passed). Close on merge.
