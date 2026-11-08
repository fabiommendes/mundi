---
type: issue
status: backlog
tags: [m2]
relatedTo: [0008-provider-ids-per-dataset-distributions-per-publisher, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria, 0012-downloaded-sources-cache]
kind: task
milestone: M2
created: 2026-11-08
creator: Architecture
---

# mundi-data-un: wesp provider from the WESP 2026 annex

Implements ADR 0013 M2 for `wesp` (ADR 0008 C0008.3, ADR 0012 C0012.3, C0013.4). Brief: `dev/notes/m2-brief-mundi-data-un-wesp.md`.

## Scope
Tables A-H of the WESP 2026 statistical annex transcribed from the PDF (kind `manual`, `license_status = restricted-risk`), turned by a maintainer `prepare.py` into categorical columns on countries and `XX-WESP:` group regions with an overlay `wesp_member`; built by the hatch hook against the spine.

## Acceptance criteria
- Two independent transcriptions agree; every ISO alpha-3 resolves on the real spine.
- C0013.4 regressions: `KOR` and `HKG` classified; no `eu13`/`eu15` mix-up; "Northern America".
- `mundi.verify()` clean with spine plus wesp; `providers()` shows the licence and attribution.

## Open (committee)
`XX-WESP:` groups are regions of type `country_group` with no partition parent, which REQ-55 (reachability through a partition) forbids. Architecture proposes a spec amendment: REQ-55 does not apply to `type = country_group`; members link by the overlay `wesp_member`. The alternative (a partition `group -> XX`) would declare as additive a relation whose children overlap.
