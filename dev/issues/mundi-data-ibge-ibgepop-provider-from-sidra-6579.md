---
type: issue
status: todo
tags: [m3, data]
relatedTo: [0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M3
created: 2026-12-15
creator: Coordinator
---

# mundi-data-ibge: ibgepop provider from SIDRA 6579

Annual municipal population estimates (SIDRA table 6579) as the provider `ibgepop`. Needs `dtb`.

## Acceptance criteria
- Pinned API responses by sha256, normalized `_prov`, values as `Int64`.
- Every municipality of every year maps to a `BR-MUN:` id; 5570 against 5571 municipalities by year is checked.
- Years without an estimate (census years) stay absent and are documented; nothing is interpolated.
