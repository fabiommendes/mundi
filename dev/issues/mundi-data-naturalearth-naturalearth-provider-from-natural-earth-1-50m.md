---
type: issue
status: in_progress
tags: [m4, data]
relatedTo: [0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M4
created: 2026-12-16
creator: Coordinator
---

# mundi-data-naturalearth: naturalearth provider from Natural Earth 1:50m

Country shapes and admin-1 shapes of 9 countries (AU, BR, CA, CN, ID, IN, RU, US, ZA) as `naturalearth.shape`. Facts in the last comment of ADR 0013; format in the last comment of ADR 0010.

## Acceptance criteria
- A committed `ne_ids.csv` maps every feature of both layers to a mundi id or excludes it with a reason. A new or unmapped feature fails `prepare.py`.
- The six former ISO codes resolve through the `former_codes` of the spine, not by hand. `XK` has a shape.
- One valid shape per region id. Every country of the spine has one, except a list checked by a test.
- Fits the budgets: 10 MB per CSV, 25 MiB installed.
- The documentation says that borders are the de facto view of Natural Earth, and that admin-1 covers 9 countries only.
