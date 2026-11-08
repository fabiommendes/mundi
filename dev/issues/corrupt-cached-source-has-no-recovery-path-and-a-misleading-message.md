---
type: issue
status: completed
tags: [breaker, m1, wave1]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# corrupt cached source has no recovery path and a misleading message

When a cached file no longer matches its sha256 (local corruption, a manual copy of the wrong file), `fetch` raises `HashMismatchError` on every call. The message says "If upstream changed on purpose, update the hash in sources.toml", which points the maintainer at the wrong fix. Nothing re-downloads or quarantines the bad file. An unwritable cache directory surfaces as a bare `PermissionError`, not a `SourceError`.

```python
p = S.fetch(e, "prov"); p.write_bytes(b"corrupted")
S.fetch(e, "prov")   # HashMismatchError ... update the hash in sources.toml  (ran)
```

Expected: for a cached file with the wrong hash, move it aside (`<name>.bad-<hash12>`) and re-download for `http`/`ftp`, or say "the cached file is corrupt: delete it" for `manual`. Wrap filesystem errors in `SourceError` with the path.

---
by: Architecture

Routed by Architecture (round 11): batch S, branch `m1-fix-sources`, one implementer, in `packages/mundi-build/mundi_build/sources.py` only. Runs in parallel with wave 3.

---
by: Architecture

Design (Architecture, round 11): a cached file with the wrong hash is moved to `<name>.bad-<hash12>` and re-downloaded for `http`/`ftp`; for `manual` the error says the cached file is corrupt and to obtain it again. The message 'update the hash in sources.toml' appears only when a fresh download mismatches. `OSError` from the cache directory is wrapped in `SourceError` with the path.

---
by: Architecture

Fixed on branch `m1-fix-sources` (60b76fd..9a683da); reviewed and accepted by Architecture, round 11 (check.sh 173 passed; pandas 2.2.3 170 passed). Close on merge.
