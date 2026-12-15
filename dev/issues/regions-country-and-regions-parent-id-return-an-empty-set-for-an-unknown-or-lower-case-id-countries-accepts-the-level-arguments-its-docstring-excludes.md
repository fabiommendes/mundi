---
type: issue
status: completed
tags: [m1, api, breaker]
relatedTo: [0010-public-api-of-mundi-1-0]
kind: defect
priority: low
milestone: M2
created: 2026-11-08
creator: Breaker
closed: 2026-12-15
---

# regions(country=) and regions(parent_id=) return an empty set for an unknown or lower-case id; countries() accepts the level arguments its docstring excludes

Found by the Breaker, committee round 14. Severity: low (silent empty results on typos).

## Reproduction (ran, main c2ff74c)
Script: `/tmp/claude-1000/m1-surface/probe_sets.py`.
- `regions(country="br")`, `regions(country="Brazil")`, `regions(country="ZZ")`, `regions(parent_id="br")`, `regions(parent_id="ZZZ")`: each returns an empty `RegionSet`, no error.
- The same mistakes on the sibling arguments raise: `regions(continent="xaf")` and `regions(m49="002")` raise `UnknownRegion` ("no region with id ...").
- `countries(admin_level=1)` returns an empty set and `countries(country="BR")` returns `{BR}`. The docstring says these arguments ("admin_level, country, cover") are not accepted, but `**filters` forwards them to `regions()`.
- `regions(name__contains="Bra")` raises `ProviderNotInstalled: no provider 'name' installed`: an unknown operator is read as the qualified name `name.contains`. The message should name the closed operator set.

## Expected
An id argument that names no region raises `UnknownRegion`, the same for `country=`, `parent_id=`, `continent=` and `m49=`. `countries()` refuses the level arguments with `TypeError`/`ValueError`, as its docstring says. An unknown DSL operator raises a `ValueError` that lists `eq ne gt ge lt le in isnull`.

## Clause
ADR 0010 (closed DSL; `regions(parent_id=<continent>)` raises rather than returning an empty set, C9.6, which sets the rule that a wrong argument must not give an empty set).

---
by: Coordinator

Decided as expected in the issue (ADR 0010).

---
by: Coordinator

Done in 46d2b14. A region of the wrong type also raises `ValueError`.
