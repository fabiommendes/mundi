---
type: issue
status: completed
tags: [m2, data]
relatedTo: [reading-historic-id-year-columns, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria, build-several-providers-in-one-data-distribution]
kind: task
priority: high
milestone: M2
created: 2026-12-15
creator: Coordinator
closed: 2026-12-15
---

# mundi-data-un: wpp provider from WPP 2024

Population by age and sex from World Population Prospects 2024, as the provider `wpp` of `mundi-data-un`. Facts about the source are in note `source-facts-for-the-spine-and-m2-m3-providers`, section 4, and in the Breaker's last comment on RFC `reading-historic-id-year-columns`.

## Data model
- Regions: the 237 `Country/Area` locations, plus `World` as `XX`. Other WPP aggregates are left out.
- `series`: historic, key `(id, year)`, column `population`, 1950-2100. Estimates to 2023, then the medium variant from 2024; the column doc says so.
- Two historic frames, one per sex, with the 21 five-year bins up to 100+: `pop_m_0_4` ... `pop_m_100`, and the same for `pop_f_`.
- `current`: region universe, key `id`, column `population` and the same bins by sex, for the reference year 2026 (the year of the data release). The reference year is an explicit input of the preparation step and is recorded in the provenance.
- Values are persons, `Int64`, with no rounding: the preparation fails if a scaled value is not an integer (ADR 0004).
- `territory_basis = "current"`.

## Acceptance criteria
- `sources.toml` pins the WPP 2024 files by url and sha256, with the January 2026 Togo correction, the licence CC BY 3.0 IGO and its attribution. Raw files stay in the ADR 0012 cache and never enter git.
- Every location maps to a spine id by its M49 or ISO code, never by name. An unmapped location fails the preparation, or is in a committed exceptions table with a reason.
- Tests against the built file: known values checked by hand against the source, `XX` against the sum of the countries, and male plus female bins against the total within the published differences (up to 15 persons, so never as an equality).
- The budgets of ADR 0004 are measured and reported: 10 MB per CSV, 50 MB per provider, 25 MiB per wheel.
- `wesp` does not change: same canonical dump.
- The README examples marked `+SKIP` that use `wpp` are checked against the real package, and use only columns that exist.

---
by: Coordinator

Merged (2026-12-15). 1423 tests pass. A script that shares no code with `wpp/prepare.py` compared every committed value with the raw UN files: 1,545,334 historic and 10,234 current values, all equal.

- The main WPP 2024 file still holds the Togo of July 2024. The correction comes only in the update zip of January 2026, which is pinned as a second source (Togo 2023: 9,304,338 before, 8,223,850 after).
- The World row of the UN file was not updated. `XX` is the sum of the 237 areas, recorded as `derived:sum_children`. It is 1,080,297 below the UN row in 2023 and 1,150,723 below in 2026.
- Budgets: largest CSV 4.7 MB, provider 10.5 MB, wheel 7.59 MiB installed.
