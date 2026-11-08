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

# README rewrite against the 1.0 API

Implements ADR 0010 (B13) and ADR 0013 M1. Depends on: "code() resolution and search()" and the accessor issue.

## Scope
Rewrite `README.md` against the 1.0 API:
- `region`, `code` with typed paths, `regions` with the qualified DSL (`wpp__population__gt` or `bind`), `RegionSet`, the accessor, `providers()` with attribution;
- the platform support limits from ADR 0003;
- the breaking changes from 0.x.

Examples that need data packages not yet published use the spine only, or are marked as doctest-skipped with the milestone that enables them.

## Acceptance criteria
- `r2 check` runs the README doctests and they pass.
- No 0.x API appears in the README.

---
by: Architecture

Scope note, committee round 9 (Breaker C9.6): the 0.x breaking changes list `region("BR").parent` becoming `XX` (it was `XSA`) and the `continent=` filter that replaces `parent_id="XSA"`.

---
by: Architecture

Architecture, round 13: `m1-readme` (86174c8 AT-13/AT-36 tests, b2f5f0f README, 808f097) ACCEPTED. check.sh 1132 passed, 3 skipped, 93 README doctests pass (re-run by Architecture on a clean worktree); pandas 2.2.3 pytest 1131 passed, 3 skipped, README doctest passes with `MUNDI_PROVIDERS_PATH=mundi=packages/mundi-spine/mundi_spine/data.sqlite` (the isolated run has no entry point, so the brief's plain command cannot find the spine). No 0.x API is presented as current usage; data-package examples are skipped with their milestone (M2 `mundi-data-un`, M3 `mundi-data-ibge`).
Positions on the documenter's findings:
- `regions(continent=..., m49=...)` take ids only (`XSA`, `XX-M49:005`): not a defect. DSL values are ids; converting names or codes inside a filter would be a second resolution path next to `code()`. The README shows `mundi.code("South America")` as the way in.
- `code("Brazil/Brasília")` with no package installed raises `UnknownRegion` without a hint: filed separately (low priority).
- `provenance()` is in the ADR 0010 public surface and does not exist: filed separately (M2, with the historic RFC's `year=`).
- Pinned data-dependent outputs (250 countries, the Africa counts, a `search` list): accepted; a spine refresh is a reviewed release and updating these lines is part of it.
- Distribution name `mundi-data-ibge` comes from `mundi._firstparty`; the README follows the code.
Close on merge.
