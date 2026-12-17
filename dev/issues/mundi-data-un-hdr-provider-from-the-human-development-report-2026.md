---
type: issue
status: completed
tags: [m7, data]
relatedTo: [0014-phase-2-data-sources-cldr-hdr-wgi-ibgegdp-and-wup]
kind: task
milestone: M7
created: 2026-12-17
creator: Coordinator
closed: 2026-12-17
---

# mundi-data-un: hdr provider from the Human Development Report 2026

Provider `hdr` in `mundi-data-un`. Scope in ADR 0014.

## Acceptance criteria
- The source is pinned by sha256 in `sources.toml`; no raw file enters git.
- A curated table maps every entity of the source to a region or drops it with a reason. A new one fails `prepare.py`.
- Values are those of the source, without rounding, and `mundi.provenance` gives the year of each one.
- Column docs and units are complete. The README of the package and of the root describe the provider.
- The provider id is in `mundi/_firstparty.py`. `r2 check` passes.
- Fits the budgets: 10 MB per CSV, 25 MiB installed, 50 MB committed.
- `mundi-data-un` becomes 2026.12.0; the data of `wpp` and `wesp` do not change.
