---
type: issue
status: backlog
tags: [breaker, m1, wave1]
kind: defect
milestone: M1
created: 2026-11-07
creator: breaker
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
