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

# mundi-data-ibge: censo2022 provider from SIDRA 9514

Census 2022 population by sex and age (SIDRA table 9514) as the provider `censo2022`. Needs `dtb`. With `ibgepop`, replaces the dropped `freire2019` (C0013.2).

## Acceptance criteria
- 5-year bins up to 100+, one set of columns per sex, pinned responses, normalized `_prov`.
- The national total is 203,080,756; sexes and bins add up to the published totals.
- `BR-MUN:5101837` did not exist in 2022 and has no row.

---
by: Coordinator

Done, merged into `m3-dtb`. Review: the totals of the 5570 municipalities equal SIDRA table 4714, a separate table, and the 42 sex and age columns add up to the total in every region.
