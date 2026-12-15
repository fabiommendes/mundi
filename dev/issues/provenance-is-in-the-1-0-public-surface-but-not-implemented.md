---
type: issue
status: completed
tags: [m2]
relatedTo: [0010-public-api-of-mundi-1-0, reading-historic-id-year-columns]
kind: task
milestone: M2
created: 2026-11-08
creator: Architecture
closed: 2026-12-15
---

# provenance() is in the 1.0 public surface but not implemented

Gap found in the `m1-readme` review (committee round 13). ADR 0010 lists `provenance` in the public 1.0 surface; no M1 issue implemented it and `mundi/__init__.py` does not export it.

## Scope
- `mundi.provenance(cols, ids, *, year=None)` returns, per requested cell, the provenance record it points to (`provider`, `source_id`, `ref`, `method`) joined with the `_mundi_sources` licence and attribution fields, reindexed to the input ids like `select`.
- `year=` follows the historic RFC (`reading-historic-id-year-columns`, Decision item 5), so this waits for that RFC's acceptance.
- Implementation in `mundi/_select.py` next to `select` (RFC item 6: year handling lives there only); export by the integrator.

## Acceptance criteria
- On a fixture provider with two sources, `provenance` gives the right `source_id`, `ref` and `method` per cell, including `derived:sum_children` rows written by the fill.
- Missing values give NA provenance; non-`str` ids raise `TypeError`; duplicate ids are kept.

---
by: claude

by: Breaker

Breaker, round 14: confirmed on main c2ff74c that `mundi/__init__.py` exports neither `provenance` nor `select`. `provenance` is also missing from the spec (no REQ or AT mentions it). RFC `reading-historic-id-year-columns` item 5 depends on it, so the spec text should land before or together with RFC revision 3. Note for the AT: category missing values come back as NaN, not pd.NA (issue filed this round), so a NA-provenance assertion must state the marker per dtype.

---
by: Coordinator

Decided: one column per call, `provenance(col, ids, *, bind=None, year=None)`, as ADR 0007 has it; the full contract is in ADR 0010. One column gives a flat frame with the index of `select`; several would need column levels. This replaces the `cols` of the scope above.

---
by: Coordinator

Done in 46d2b14.
