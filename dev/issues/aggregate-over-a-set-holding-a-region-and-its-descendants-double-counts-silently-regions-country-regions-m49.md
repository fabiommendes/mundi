---
type: issue
status: completed
tags: [m1, api, breaker]
relatedTo: [0010-public-api-of-mundi-1-0, 0011-hierarchies-admin-levels-and-build-time-fill-policies]
kind: defect
milestone: M2
created: 2026-11-08
creator: Breaker
closed: 2026-12-15
---

# aggregate over a set holding a region and its descendants double counts silently (regions(country=), regions(m49=))

Found by the Breaker, committee round 14. Severity: medium (silent wrong answer, fires as soon as M2 ships a numeric region column).

## Reproduction (ran, main c2ff74c)
Scripts: `/tmp/claude-1000/m1-surface/probe_sets.py`, `/tmp/claude-1000/m1-surface/probe_obj.py`.
- `regions(country="BR")` holds 28 regions: `BR` itself plus its 27 states.
- `regions(m49="XX-M49:002")` holds 66 regions: 60 countries plus 6 M49 areas (Northern Africa, Sub-Saharan Africa and its sub-areas), as the docstring says ("areas included").
- No numeric provider column is installed yet, so the Int64 identity column `admin_level` stands in for one: `regions(country="BR").aggregate("admin_level")` returns 27 = 0 (BR) + 27 x 1 (states). The set sums a parent together with its children. With `wpp.population` (country and areas filled by `sum_children`) the Brazil total is 2x and the Africa total about 3x, with no error.
- Both sets are built with `overlay=False`, so the REQ-33 overlay refusal (`OverlayAggregationError`) never fires.

## Expected
`aggregate` without weights never counts a territory twice (ADR 0011 additivity; REQ-33 refuses overlays for the same reason). A set in which a member is a `default`/partition ancestor of another member must raise like an overlay set, or `regions(country=)`/`regions(m49=)` must not mix levels.

## Clause
ADR 0010 (`RegionSet.aggregate` replaces `pop-sum`), ADR 0011 / REQ-33 (no double counting over overlapping members).

## Related, lower
The opposite error also exists: `region("XX").children() - region("XX-WESP:LDC").children(relation="wesp_member")` is flagged as overlay (the flag is OR-ed in `RegionSet._combine`), so a subset of a partition refuses to sum. That one is loud, not silent.

---
by: Coordinator

Decided: `regions(country=)` and `regions(m49=)` keep their members; the sum refuses nested members (ADR 0010, REQ-33). Reuse `OverlayAggregationError`. The check reads the partition relations for the members of the set, not the flag. A weighted mean stays allowed, as for overlays. The related point, the overlay flag kept by `_combine`, is left as it is: it fails loudly.

---
by: Coordinator

Done in 46d2b14. Sets whose members are linked only by an overlay stay undetected (ADR 0010); follow-up issue filed.
