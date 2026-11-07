---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Provider ids per dataset, distributions per publisher

Source: RFC Q3, the coordinator's compromise, Breaker's three conditions (round 3), revision 4.

Amended in committee round 5 (Breaker B12, B14).

Amended in committee round 7 (Breaker C0008.1, C0008.2, C0008.3; human licence rulings).

Amended in committee round 8 (spec O13).

## Context

Data has to be split into PyPI distributions, and qualified column names (`<provider>.<column>`) appear in user code. A per-publisher distribution (`mundi-data-un`) that later splits because of size or cadence (WPP every two years, WESP every year) must not rename columns (R12).

## Options considered

- Provider id and distribution both per publisher.
- Both per dataset.
- Provider id per dataset, distribution per publisher, with splitting allowed.

## Decision

- Provider ids are per dataset and fixed forever. They must be valid Python identifiers, may not contain `__` and may not equal a DSL operator name (B14). Initial ids: `mundi` (spine), `wpp`, `wesp`, `dtb` (IBGE territorial division), `ibgepop` (IBGE SIDRA table 6579, annual municipal population estimates), `censo2022` (IBGE SIDRA table 9514, Census 2022 by sex and age), `susterr` (DATASUS Base Territorial: codes and link tables only, municipality → CIR and municipality → MACSUS, no derived indicators), `cnes` (reserved, see below), `naturalearth` (renamed from `ne`, which clashes with the operator `ne`, B14), `wdi`, `factbook`.
- Distributions start per publisher. `mundi-data-un` ships `wpp` and `wesp`. `mundi-data-ibge` ships `dtb`, `ibgepop` and `censo2022`. `mundi-data-datasus` ships `susterr` (C0008.1, C0008.2). `freire2019` is dropped by the human's licence ruling.
- `cnes` stays reserved for CNES healthcare capacity. The human's ruling limits DATASUS material to codes and link tables, so `cnes` ships only if the human confirms that capacity counts are allowed.
- `wesp` is a manual transcription of the WESP 2026 PDF annex (tables A-H), with attribution and `license_status = restricted-risk` (C0008.3, ADR 0007).
- The core ships a static table of first-party provider ids, their distributions and their code systems, so that an error can name the package to install (B14). The spine's `code_systems` lists only spine systems, and each package registers its own in `_mundi_namespaces` (spec O13, round 8).
- A provider lives in exactly one distribution at a time. Its id, namespaces and ids never change when it moves.
- On a split, the old distribution name becomes a meta-package that depends on the new distributions, so an upgrade keeps every provider.
- Namespaces belong to a provider, never to a distribution.
- A split happens when a distribution exceeds the budgets in the ADR on the source of truth, or when two providers need different dependency pins.

## Consequences

- User code that uses qualified names survives any repackaging.
- Two installed distributions can never ship the same provider. The import check treats that as a namespace overlap.
