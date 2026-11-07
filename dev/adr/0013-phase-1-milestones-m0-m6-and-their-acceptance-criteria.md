---
type: adr
status: proposed
tags: [phase-1, committee]
created: 2026-11-07
creator: Architecture
---

# Phase 1 milestones M0-M6 and their acceptance criteria

Source: RFC D7, revision 3 S8, coordinator rulings on Q1, Q2, Q5 and Q6.

Amended in committee round 5 (Breaker B6, B10, B11, B12, B13).

## Context

The goals set by the human: a usable mundi; every data loader working; at least one new data source; geopandas with bundled free geography; the r2 scheme. Coordinator rulings: the Factbook stays as a static source built from the archived editions (it ended in Feb 2026); epidemic, pydemic and covid19 are out of scope.

## Decision

Milestones, in order. Each one is done when `r2 check` passes with its acceptance criteria.

- **M0, tooling.**
  - Workspace, hatchling, Python 3.12, ruff, pyright, pytest, `r2 check`, CI.
  - Delete `mundi-contact-matrix`, `mundi-epidemic` and the epidemic code.
  - Stop tracking the `mundi-data/` extracts.
  - Glossary terms: region, region id, code system, namespace, provider, distribution, spine, universe, reference date.
- **M1, core 1.0 alpha and `mundi-spine`.**
  - `mundi-build`: codec, writer, validators, source cache.
  - The spine, built from pinned iso-codes/pycountry and M49, with never-delete checks, aliases and `admin_levels`.
  - Core reader with the snapshot connection policy, query compiler and public API, each per its spec (ids, `code()`, hierarchy).
  - Tests rewritten against the specs, including Breaker's F2 cases, the France `admin_level` case, and the B7/B8/B9 path cases.
  - README rewritten against the 1.0 API, with its examples run as doctests (B13).
  - `former_codes.csv` curated in the spine, starting with the six Natural Earth codes (B10).
- **M2, `mundi-data-un` (`wesp`, `wpp`); first PyPI release.**
  - WESP groups as relations and categorical columns.
  - WPP population and 5-year age distribution for an explicit reference year, plus a wide historic table.
  - Size re-measured against the budgets.
- **M3, `mundi-data-ibge` (`dtb`) and `mundi-data-cnes`.** Acceptance criteria:
  - official IBGE codes under the code-system tags;
  - minted `ids.csv` wherever no official source is cited;
  - no alphabetical 0.x ids;
  - meso and micro-regions retired at 2017-12-31;
  - zero orphans, with the F1 data as a regression test;
  - the Freire et al. 2019 municipal projection ships as provider `freire2019` in `mundi-data-freire2019`, with normalized `_prov` (measured at 17.4 MiB, B6, B12).
- **M4, `mundi[geo]` and `mundi-data-naturalearth` (`naturalearth`).**
  - 1:50m only: admin-0 for the world (242 features) and admin-1 for the 9 countries NE covers at that scale (AU, BR, CA, US, CN, IN, ID, RU, ZA; 294 features), about 2.92 MiB (B11).
  - A committed `ne_ids.csv` in which every feature is mapped or explicitly excluded; `-99` features map to `XK` and the like.
- **M5, `mundi-data-worldbank` (`wdi`), the new source.** Most-recent-value columns declare `mixed_ref`.
- **M6, `mundi-data-factbook` (`factbook`).** Static, built from the archived editions, with the edition recorded in `_mundi_sources.revision`.

## Consequences

- `mundi` plus `mundi-data-un` is the first usable release.
- Geography and the new source come after the identity contract is proven.
