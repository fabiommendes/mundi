---
type: issue
status: completed
tags: [m1, api, breaker]
relatedTo: [0010-public-api-of-mundi-1-0, 0002-python-3-12-floor-and-runtime-dependency-policy]
kind: defect
priority: low
milestone: M2
created: 2026-11-08
creator: Breaker
closed: 2026-12-15
---

# Missing values of category columns come back as NaN, not pd.NA

Found by the Breaker, committee round 14. Severity: low (NA marker contract).

## Reproduction (ran, main c2ff74c, pandas 3.1.1)
Script: `/tmp/claude-1000/m1-surface/catna.py`.
`regions(["AD", "AU"]).to_dataframe(["wesp.development", "wesp.ldc", "subtype", "valid_to"])`, value for `AD`:
- `wesp.development` (category): `nan`, `is pd.NA` False
- `subtype` (category, spine identity column): `nan`, `is pd.NA` False
- `wesp.ldc` (boolean): `<NA>`, `is pd.NA` True
- `valid_to` (date): `NaT` (documented in the `select` docstring)

## Expected
ADR 0010: "A missing value is `None` on a `Region` and `pd.NA` in frames, which holds because of the explicit dtype casts in ADR 0002 (C0002.1, C0010.2)." `pd.Categorical` cannot hold `pd.NA`, so either the ADR/spec say that category and date columns use NaN/NaT (and the C0002.1 test asserts that per dtype), or category is read differently. `x is pd.NA` checks on a category column are silently false today.

## Clause
ADR 0010 (missing value marker), ADR 0002 C0002.1.

---
by: Coordinator

Decided: document it. `pd.Categorical` cannot hold `pd.NA`, and reading categories as strings would lose the levels and their order. ADR 0010 now states the marker per dtype: NaN for category, NaT for date, `pd.NA` for the rest. Remaining work: the docstring of `select`, the README, and a test per dtype on pandas 2.2 and 3.

---
by: Coordinator

Done in 46d2b14.
