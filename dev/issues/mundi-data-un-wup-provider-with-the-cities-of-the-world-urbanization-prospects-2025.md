---
type: issue
status: completed
tags: [m7, data]
relatedTo: [ids-and-place-in-the-hierarchy-for-the-cities-of-the-world-urbanization-prospects, 0014-phase-2-data-sources-cldr-hdr-wgi-ibgegdp-and-wup]
kind: task
milestone: M7
created: 2026-12-17
creator: Coordinator
closed: 2026-12-17
---

# mundi-data-un: wup provider with the cities of the World Urbanization Prospects 2025

Provider `wup` in `mundi-data-un`. Scope and ids in the accepted RFC on the cities of the World Urbanization Prospects.

## Acceptance criteria
- The source is pinned by sha256 in `sources.toml`; no raw file enters git.
- The 16,828 cities are regions `XX-WUP:<code>` of type `city`, with `country_id` and an overlay `wup_country` to the country. REQ-55 and the validator exempt `city` from the partition, and a city without a country fails the build.
- The glossary has the term City.
- Region universe, 2025: `population`, `area`, `density`, `built_up_area`, `latitude`, `longitude`, `is_capital`, `population_plausibility`. Historic universe, every five years from 1975 to 2050: `population` and `area`.
- Projections (after 2025) and estimates are told apart by the method in `mundi.provenance`.
- Adding the cities does not change the answer of `mundi.code` for the name of an existing region, and the README says how to find a city by name.
- The provider id is in `mundi/_firstparty.py`. The READMEs describe the provider. `r2 check` passes.
- Fits the budgets: 10 MB per CSV, 25 MiB installed, 50 MB committed.
- The data of `wpp`, `wesp` and `hdr` do not change.
