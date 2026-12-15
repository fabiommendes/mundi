---
type: issue
status: backlog
kind: defect
priority: low
created: 2026-12-15
creator: Coordinator
---

# aggregate does not detect a territory counted twice through an overlay in a hand-built set

`regions(["XSA", "BR"]).aggregate(col)` adds the continent and one of its countries. The same happens with `FR-6AE` and `FR-67` (`territorial_overlap` or `subdivision_overlay`) and with `BQ` and `NL-BQ1`. The check of nested members follows partition relations only (ADR 0010).

Latent today: `wpp` has values only for countries and `XX`.

Overlays cannot all be refused: `PR` and `US` are linked by `sovereignty`, and their populations do add, so `countries()` must keep working. A fix has to say, per relation, whether the parent's figures include the child.

Decide before a package ships values for continents or for overlapping subdivisions.
