---
type: issue
status: completed
tags: [m6, data]
relatedTo: [0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M6
created: 2026-12-16
creator: Coordinator
closed: 2026-12-16
---

# mundi-data-factbook: factbook provider from the last edition of the World Factbook

New package `packages/mundi-data-factbook` with the provider `factbook`. Scope in the last comment of ADR 0013.

## Acceptance criteria
- `sources.toml` pins the zip of the commit by sha256. No raw file enters git.
- Every profile of the source is mapped to a region or dropped with a reason. A new one fails `prepare.py`.
- A text that the parser of a column does not understand fails `prepare.py`, unless a curated table resolves it. No value is lost in silence.
- Scales ("million", "billion", "trillion"), units, signs and years are read from the text; `mundi.provenance` gives the year of each value.
- Regions with several profiles follow the rule of the ADR, with tests for `PS`, `SJ` and `UM`.
- Columns that include territories with their own region (France, Serbia, Kosovo) declare their territory basis and overlaps.
- The README and tests that use `factbook` as a provider that is not installed use another example.
- `mundi-factbook`, the legacy package, is removed from the tip as the other absorbed packages were, when nothing depends on it.
- The package is in the workspace and in the release workflow. `r2 check` passes.
- Fits the budgets: 10 MB per CSV, 25 MiB installed, 50 MB committed.

---
by: Coordinator

Correction: `packages/mundi-factbook`, the legacy package, stays. The other absorbed packages (`mundi-wb`, `mundi-ibge`) are still at the tip, so removing them is one task for all of them, outside M6.

---
by: Coordinator

Done, merged into `m6-factbook`. Review with a separate script over the JSON of the pinned commit, for the regions with one profile: 5,359 numbers compared in value and year, 5,347 equal, and the other 12 checked by hand (7 uninhabited territories with population 0, 5 heights in a text with other numbers). Coordinates agree as well, and every value the package leaves out has its reason in the curated tables.
