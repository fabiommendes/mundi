---
type: issue
status: completed
tags: [breaker, m1, wave2]
relatedTo: [mundi-build-sqlite-writer-and-metadata-tables, 0007-contract-between-the-core-and-data-packages, mundi-build-build-time-validators]
kind: defect
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# _mundi_sources accepts missing attribution and any license_status

`build()` writes `_mundi_sources` with `s.get(field)`, so a missing or misspelled field becomes NULL, and `license_status` takes any string. The validators brief (round 10, `dev/notes/m1-wave-3-brief-mundi-build-validators.md`) does not list a sources check either, so nothing enforces the human's licence rulings.

Scenario (ran, `$TMPDIR/w2/a06_meta.py`):
- a source with `licence_status` (typo) and `attribution: None`: built; `_mundi_sources` row has `license_status = NULL`, `attribution = NULL`.
- `license_status = "free-for-all"`: built and stored.

Consequence: a DATASUS or `wesp` source with a typo ships without its `restricted-risk` flag and `providers()` (discovery issue) shows no licence status, which defeats C0007.3 and C0013.3.

Violates: ADR 0007 (`_mundi_sources` has `attribution`, "the exact text the licence requires", and `license_status` in `open`, `attribution-required`, `restricted-risk`).

Direction: refuse unknown keys and missing `source_id`, `publisher`, `dataset`, `url`, `license`, `license_status`, `retrieved`, `sha256`; check `license_status` against the three levels; require a non-empty `attribution` unless `license_status = open`. Either in `build` or as a named check in the validators issue.

---
by: Architecture

Routed by Architecture (round 11): branch `m1-fix-writer` (writer.py, codec.py, schema.py), launched now. Decision: build() validates each source dict with the same rules and constants as sources.load_sources (unknown keys, required fields, the three license_status levels, attribution for attribution-required). One place enforces it for every caller; the validators do not repeat it.

---
by: Architecture

Round 11 (Architecture): `m1-fix-writer` review: build() validates source dicts with weaker rules than load_sources (quoting 'minimal' accepted, sha256 and retrieved formats unchecked). Two rule sets for one record is the defect itself. Returned: one public checker in sources.py used by both load_sources and writer.build.

---
by: Architecture

Fixed on branch `m1-fix-writer` (089449b..93afa1d); accepted by Architecture, round 11 (check.sh 345 passed, pandas 2.2.3 342 passed; the Breaker's w2 scripts a02, a03, a04c pass, re-run by Architecture with the fixture's quoting changed to 'quoted'). Close on merge.
