---
type: issue
status: completed
tags: [m5, data]
relatedTo: [0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M5
created: 2026-12-16
creator: Coordinator
closed: 2026-12-16
---

# mundi-data-worldbank: wdi provider from the World Development Indicators

New package `packages/mundi-data-worldbank` with the provider `wdi`. Scope in the last comment of ADR 0013.

## Acceptance criteria
- A curated, committed table maps each WDI code to its column and unit. A code missing from the source, or with a licence other than CC BY 4.0, fails `prepare.py`.
- Every economy of the source is mapped to a region or dropped with a reason. A new one fails `prepare.py`.
- Values are those of the source, without rounding. `mundi.provenance` gives the year of each most recent value.
- `income` has the fiscal year it refers to in its documentation and its provenance.
- Serbia excludes Kosovo in the source: the tables declare `overlap_basis`.
- Fits the budgets: 10 MB per CSV, 25 MiB installed, 50 MB committed.

---
by: Coordinator

Done, merged into `m5-worldbank`. Review with a separate script over the bulk CSV of 2026-11, while the package reads the archived Excel file of the same release: 342,196 historic values and 8,073 most recent values, no difference in value or year, and the income group of all the economies agrees.
