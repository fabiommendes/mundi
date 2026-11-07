---
type: issue
status: backlog
tags: [breaker, m1, wave1]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
---

# corrupt cached source has no recovery path and a misleading message

When a cached file no longer matches its sha256 (local corruption, a manual copy of the wrong file), `fetch` raises `HashMismatchError` on every call. The message says "If upstream changed on purpose, update the hash in sources.toml", which points the maintainer at the wrong fix. Nothing re-downloads or quarantines the bad file. An unwritable cache directory surfaces as a bare `PermissionError`, not a `SourceError`.

```python
p = S.fetch(e, "prov"); p.write_bytes(b"corrupted")
S.fetch(e, "prov")   # HashMismatchError ... update the hash in sources.toml  (ran)
```

Expected: for a cached file with the wrong hash, move it aside (`<name>.bad-<hash12>`) and re-download for `http`/`ftp`, or say "the cached file is corrupt: delete it" for `manual`. Wrap filesystem errors in `SourceError` with the path.
