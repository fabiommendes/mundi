---
type: issue
status: backlog
tags: [breaker, m1, wave1]
kind: defect
priority: high
milestone: M1
created: 2026-11-07
creator: breaker
---

# clean_cache deletes whatever directory MUNDI_CACHE_DIR points to

`mundi_build.sources.clean_cache()` runs `shutil.rmtree(cache_dir(), ignore_errors=True)`. The only guard refuses `/` and the home directory. Whatever `MUNDI_CACHE_DIR` points to is deleted, silently: `.` (the current directory, typically the repository) or a project folder.

Reproduction (ran in a scratch directory):

```python
import os
from pathlib import Path
from mundi_build import sources as S

os.makedirs("p2", exist_ok=True)
Path("p2/keep.py").write_text("x")
os.chdir("p2")
os.environ["MUNDI_CACHE_DIR"] = "."
S.clean_cache()
print(os.path.exists("keep.py"))  # False: the working directory's contents are gone
```

Expected: `clean_cache` deletes only what the cache created. Options:
- refuse a root that does not contain a marker file written by `fetch` (e.g. `.mundi-cache`);
- or delete only `<root>/<provider>/<12-hex>-*` files and the empty provider folders.

Also refuse a root that is or contains the current working directory, or a git work tree. `mundi-build cache clean` exposes this on the CLI.
