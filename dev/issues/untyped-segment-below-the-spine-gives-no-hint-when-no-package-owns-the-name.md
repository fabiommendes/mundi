---
type: issue
status: completed
tags: [m2]
relatedTo: [code-resolution-and-search, 0010-public-api-of-mundi-1-0]
kind: defect
priority: low
milestone: M2
created: 2026-11-08
creator: Architecture
closed: 2026-12-15
---

# Untyped segment below the spine gives no hint when no package owns the name

Found in the `m1-readme` review (committee round 13). With only the spine installed, `mundi.code("Brazil/Brasília")` raises `UnknownRegion: no subdivision named 'Brasília' below BR`. ADR 0010 says an untyped segment below the spine raises an error that hints at the systems where the name exists; with no data package installed no system is known, so no hint is possible, but the message should still say that regions below ISO subdivisions need a typed segment (`Brazil/MUN:Brasília`) and the package that provides it.

## Acceptance criteria
- With only the spine, the message of `code("Brazil/Brasília")` mentions typed segments and gives the `SYSTEM:name` form; the exception class stays `UnknownRegion` (no system is known to carry the name).
- With the `dtb` fixture installed, the existing `UntypedSegmentError` hint is unchanged.

---
by: Coordinator

Accepted as written.

---
by: Coordinator

Done in bc49999.
