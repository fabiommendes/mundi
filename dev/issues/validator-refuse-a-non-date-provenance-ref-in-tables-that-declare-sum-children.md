---
type: issue
status: completed
tags: [m2]
relatedTo: [mundi-build-build-time-fill-policies-sum-children, 0011-hierarchies-admin-levels-and-build-time-fill-policies]
kind: enhancement
milestone: M2
created: 2026-11-08
creator: Architecture
closed: 2026-12-15
---

# Validator: refuse a non-date provenance ref in tables that declare sum_children

Follow-up from the `m1-fill` review (committee round 13).

`mundi_build.fill.apply_fills` takes the reference date R of a group from the `ref` of the children's provenance record, parsed as `YYYY`, `YYYY-MM` or `YYYY-MM-DD`. A group whose `ref` is not a date is never filled, and nothing reports it. A package can then ship a table that declares `fill_policy = "sum_children(<relation>)"` with parents silently left empty.

## Scope
- New fatal rule in `mundi_build.validate` (stable id, for example `fill_ref_not_date`): for a table whose schema declares `sum_children`, every `_prov` its rows point to must have a `ref` in one of the three date forms. The finding lists the offending `_prov` ids and refs.
- `fill.py` keeps its skip as a backstop; the validator makes it unreachable in a valid build.

## Acceptance criteria
- A fixture table with `sum_children(default)` whose rows point to a provenance record with `ref = "latest"` fails the build naming the rule and the `_prov` id.
- The same table with `ref = "2020"`, `"2020-07"` and `"2020-07-01"` passes.
- Tables without a fill policy are not checked by this rule.

---
by: Coordinator

Accepted as written.

---
by: Coordinator

Done in bc49999. The writer already accepts only `YYYY-MM-DD`; the rule reports the problem earlier.
