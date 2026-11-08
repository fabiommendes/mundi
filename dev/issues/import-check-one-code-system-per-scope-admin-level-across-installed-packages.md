---
type: issue
status: completed
tags: [m1]
relatedTo: [0011-hierarchies-admin-levels-and-build-time-fill-policies, core-provider-discovery-snapshot-connection-policy-and-providers]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# Import check: one code system per (scope, admin_level) across installed packages

Implements ADR 0011 as amended in committee round 11 (D3) and the draft REQ-63 on `region-id-grammar-and-spine-data-model`. Module `mundi/_providers.py`.

## Scope
- New import check, after the namespace check: among enabled non-spine providers, group `_mundi_namespaces` rows by `(scope, admin_level)` for `admin_level` in {1, 2}. A group with systems from two or more providers disables every provider in it, with a reason naming the others. The spine is never disabled. The outcome does not depend on discovery order.
- `mundi.verify()` running REQ-26 over the union belongs to `mundi-verify-and-the-data-checks-in-r2-check`.

## Acceptance criteria
- AT-43 import half: two fixture packages declaring `(BR, 2)` are both disabled and the spine stays enabled; with one uninstalled the other loads; three providers in a chain give the same result in every order.
- Packages with `admin_level` NULL systems in the same scope are unaffected.

---
by: Architecture

Round 11 (Architecture): `m1-levels-check` accepted (37c857f; check.sh 545 passed together with m1-wire-validate on main, pandas 2.2.3 74 passed). Close on merge; verify() half stays with the verify issue.
