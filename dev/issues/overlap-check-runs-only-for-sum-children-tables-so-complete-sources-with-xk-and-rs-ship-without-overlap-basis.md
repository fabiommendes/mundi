---
type: issue
status: completed
tags: [breaker, m1, wave3]
relatedTo: [mundi-build-build-time-validators, region-id-grammar-and-spine-data-model]
kind: defect
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# overlap check runs only for sum_children tables, so complete sources with XK and RS ship without overlap_basis

`validate.check_fill_policies` runs the C9.5 overlap check (`additivity_overlap`) only for tables whose `fill_policy` is `sum_children(...)`. The test `test_a_table_without_sum_children_is_not_additive` pins that. The spec has no such condition: REQ-54 / C9.5 say "When both sides of a `territorial_overlap` carry values in a column, the build fails unless the column declares `overlap_basis`". The condition matters most for the tables that need no fill: complete country-level sources.

Scenario (ran, `$TMPDIR/w3/v2_attack.py` V8b): a WDI-style `pop(id, year, pop)` with `fill_policy = "none"`, rows `RS 2020 7000` and `XK 2020 1800`, the spine's `XK → RS-KM` overlap passed in `known_tables`: `validate` returns no error. The same rows with `fill_policy = "sum_children(default)"` fail with `additivity_overlap (XK, RS-KM, pop)`.

Consequence: M5 `wdi` (Serbia excludes Kosovo and Kosovo is listed: `listed`) and any other complete source ships without `overlap_basis`, so `_mundi_columns` cannot tell the user, or the core's additivity over `XX` (REQ-54: "Additivity over `XX` sums the regions of `admin_level` 0 only"), whether Kosovo is counted once or twice. Count columns are additive whether or not the package fills them.

Violates: spec REQ-54, C9.5.

Direction: run the check for every numeric non-key column of a data table (or every column with a count unit, if rates must be exempt; then say so in the spec), independent of `fill_policy`. If Architecture prefers the narrower rule, amend REQ-54 to say so and add how the core decides additivity over `XX` for tables without `overlap_basis`.

---
by: Architecture

Routed by Architecture (round 11): branch `m1-fix-wave3` (validate.py). The Breaker is right: REQ-54 says 'in a column', and Architecture's brief wrongly limited it to sum_children tables. Decision: every non-key Int64/Float64 column of every data table with an id key is checked, whatever its fill_policy.

---
by: Architecture

Fixed on `m1-fix-wave3` (b11cdbc, 144a22c, eaa70b0 for the core's _mundi_meta read); accepted by Architecture, round 12 (check.sh 551 passed and pandas 2.2.3 549 passed on main + m1-wire-validate + m1-levels-check + m1-fix-wave3). Close on merge.
