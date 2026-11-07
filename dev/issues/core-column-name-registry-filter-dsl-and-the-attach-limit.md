---
type: issue
status: backlog
tags: [m1]
relatedTo: [core-reads-select-dtype-casts-column-names-dsl-region-and-regionset, 0009-column-naming-qualified-names-reserved-identity-names-explicit-binding]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
---

# Core column-name registry, filter DSL and the ATTACH limit

Part (b) of the split of `core-reads-select-dtype-casts-column-names-dsl-region-and-regionset` (Breaker M1 plan review). Implements ADR 0009 (column names) and ADR 0010 (DSL). Modules `mundi/_names.py` and `mundi/_dsl.py`.

Depends on: `core-reads-select-dtype-casts-region-and-regionset`. Wave 5.

## Scope
- Column registry:
  - qualified names; a short name resolves only when unique among enabled providers;
  - `bind` per process and per call;
  - `MUNDI_STRICT_NAMES`;
  - reserved names;
  - the core's static first-party table (provider id → distribution → code systems), so errors say "install mundi-data-X".
- Query compiler for the closed DSL:
  - operators `eq ne gt ge lt le in isnull`;
  - `provider__column__op`, parsed from the right, where the first segment matches installed or first-party provider ids;
  - the dict form;
  - `valid_at`;
  - `regions()` and `countries()`.
- An explicit error for a filter that would JOIN more than 10 providers (ATTACH limit, R5; no other issue covers it).

## Acceptance criteria
- F6: two providers exporting `population` give an ambiguity error at use and never at import (port `$TMPDIR/bk/p1.py`).
- `wdi__population__gt` without WDI installed raises `ProviderNotInstalled` naming the distribution.
- A filter across 11 fixture providers raises the ATTACH-limit error with a clear message. Enrichment of 12 columns from 12 providers works.

---
by: Architecture

Scope change, committee round 9 (Breaker C9.2, C9.6; spec REQ-26, REQ-62):
- `regions(admin_level=k, country=C, cover=True)` returns L(C, k) plus the `level_coverage` leaves (AT-22).
- `regions(parent_id=<continent or M49 id>)` raises `ValueError` with a hint to use `continent=` or `m49=`, instead of returning an empty set (AT-42).
- Add `continent=` and `m49=` filters over the overlay and the partition.
