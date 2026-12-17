---
type: issue
status: completed
tags: [m8, data]
relatedTo: [0015-population-by-sex-and-age-of-latin-america-from-cod-ps-the-codps-provider, census-and-household-survey-sources-by-country]
kind: task
priority: high
milestone: M8
created: 2026-12-17
creator: Coordinator
closed: 2026-12-17
---

# mundi-data-un: codps provider, population by sex and age of Latin America

Provider `codps` in `mundi-data-un`. The contract is ADR 0015.

## Acceptance criteria
- Every file is pinned by sha256 in `sources.toml`, with the licence, the attribution that HDX asks and the reference year; no raw file enters git.
- The 19 countries of ADR 0015 and all their first-level units in the source have values, or a row in `_dropped` with a reason.
- Every mapping of a P-code to a region was checked by name; a test compares the curated names with the names of the spine.
- `population` and `census_population` are never both filled for a region.
- For each country, the evidence for "projection" or "census" is in the curated table.
- The checks of ADR 0015 run in `prepare.py`, and each has a test with a source that breaks it.
- The provider id is in `mundi/_firstparty.py`. The READMEs describe the provider, the reference years and the units that differ from the spine.
- `r2 check` passes, and the data of `wesp`, `wpp`, `hdr` and `wup` do not change.
