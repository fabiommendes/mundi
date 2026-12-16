---
type: issue
status: completed
tags: [m3, data]
relatedTo: [0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M3
created: 2026-12-15
creator: Coordinator
closed: 2026-12-16
---

# mundi-data-datasus: susterr provider from the DATASUS Base Territorial

Health regions (`BR-CIR`) and macro-regions (`BR-MACSUS`) as the provider `susterr` of `mundi-data-datasus`: codes and link tables only. Needs `dtb`. Facts in note `source-facts-for-the-spine-and-m2-m3-providers`, section 2.

## Acceptance criteria
The DATASUS items of ADR 0013 M3: member-set identity (`23011`, `3101~2024`), the 2025-10 to 2026-02 transfer, a clean pinned release, placeholder rows in `_mundi_dropped`, `CIR` and `MACSUS` under the state.

## Open
The CC BY-ND 3.0 statement of the DATASUS site (C0013.3): the human decides before publishing.

---
by: Coordinator

Decided by the human on 2026-12-16: publish with the licence risk recorded (`license_status = restricted-risk`), as `wesp` does. The licence no longer blocks the release. It applies to the IBGE and the DATASUS data of M3.

---
by: Coordinator

Done, merged into `m3-dtb`. Review: the health region and macro-region of the 5571 municipalities equal the link tables of the 2026-06 zip, read by a separate script. A data package can now depend on another one (`depends_on`, `[tool.mundi.dependency_roots]`, commit 7278455), so `mundi-data-ibge` must be released before `mundi-data-datasus`. The date of a change is an upper bound: the date of the first release read that shows it.
