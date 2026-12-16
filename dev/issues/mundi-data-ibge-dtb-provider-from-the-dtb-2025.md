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

# mundi-data-ibge: dtb provider from the DTB 2025

Territorial division of Brazil as the provider `dtb` of the new distribution `mundi-data-ibge`.

## Data model
- Regions: RGN, MESO, MICRO, RGINT, RGI, MUN (`admin_level` 2), DIST, SUBDIST with the official IBGE codes; `BR-MUN6:` aliases by truncation of the known 7-digit codes (ADR 0005).
- Partitions: `default` (SUBDIST, DIST, MUN, state), `ibge_immediate` (MUN, RGI, RGINT, state), `ibge_legacy` (MICRO, MESO, state), `ibge_region` (state, RGN, BR).
- `ibge_micro` (MUN to MICRO) is an overlay: REQ-64 forbids a current child of a retired parent in a partition.
- The first release replays DTB 2022 to 2025 through the release diff, which gives former names, retired districts and `valid_from` dates.
- `legacy_0x` aliases only for the 5570 municipalities of DTB 2022 (`BR-5300108`). The 0.x micro-region codes were wrong (F1), so they get none.

## Acceptance criteria
The `dtb` items of ADR 0013 M3, and the spec acceptance tests that need `dtb`, run against the real data.

## Open
- Licence: the files state none; a web search reports that the IBGE portal states CC BY-ND 3.0 for its content, the same notice as DATASUS. Recorded as `restricted-risk`. The human decides before the package is published. It also applies to `ibgepop` and `censo2022`.
- The second release needs the previous one read from its git tag, as the spine does; the replay is only for the first.

---
by: Coordinator

Decided by the human on 2026-12-16: publish with the licence risk recorded (`license_status = restricted-risk`), as `wesp` does. The licence no longer blocks the release. It applies to the IBGE and the DATASUS data of M3.

---
by: Coordinator

Done on branch `m3-dtb`. The review of the other M3 providers found that the region table had no `parent_id`, so `Region.parent` was `None` and `regions(parent_id="BR-SP")` was empty. Fixed in 36bbaa2; the build now checks the column in every package.
