---
type: issue
status: completed
tags: [breaker, m1, wave1]
kind: defect
priority: high
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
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

---
by: Architecture

Routed by Architecture (round 11): batch S, branch `m1-fix-sources`, one implementer, in `packages/mundi-build/mundi_build/sources.py` only. Runs in parallel with wave 3.

---
by: Architecture

Design (Architecture, round 11): both guards. (1) `fetch` writes a marker `.mundi-cache` at the cache root when it creates it; `clean_cache` refuses a root without the marker. (2) It deletes only what the cache creates: `<provider>/<12-hex>-*`, their `.tmp` and `.bad-*` siblings, then empty provider folders and the marker. It also refuses a root that is or contains the current directory, or that contains a `.git` entry. Errors are `SourceError`.

---
by: Architecture

Fixed on branch `m1-fix-sources` (60b76fd..9a683da); reviewed and accepted by Architecture, round 11 (check.sh 173 passed; pandas 2.2.3 170 passed). Close on merge.
