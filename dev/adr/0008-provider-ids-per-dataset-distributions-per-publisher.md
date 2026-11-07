---
type: adr
status: proposed
tags: [phase-1, committee]
created: 2026-11-07
creator: Architecture
---

# Provider ids per dataset, distributions per publisher

Source: RFC Q3, the coordinator's compromise, Breaker's three conditions (round 3), revision 4.

## Context

Data has to be split into PyPI distributions, and qualified column names (`<provider>.<column>`) appear in user code. A per-publisher distribution (`mundi-data-un`) that later splits because of size or cadence (WPP every two years, WESP every year) must not rename columns (R12).

## Options considered

- Provider id and distribution both per publisher.
- Both per dataset.
- Provider id per dataset, distribution per publisher, with splitting allowed.

## Decision

- Provider ids are per dataset and fixed forever. They must be valid Python identifiers without `__`. Initial ids: `mundi` (spine), `wpp`, `wesp`, `dtb` (IBGE territorial division), `cnes`, `ne`, `wdi`, `factbook`.
- Distributions start per publisher. `mundi-data-un` ships `wpp` and `wesp`.
- A provider lives in exactly one distribution at a time. Its id, namespaces and ids never change when it moves.
- On a split, the old distribution name becomes a meta-package that depends on the new distributions, so an upgrade keeps every provider.
- Namespaces belong to a provider, never to a distribution.
- A split happens when a distribution exceeds the budgets in the ADR on the source of truth, or when two providers need different dependency pins.

## Consequences

- User code that uses qualified names survives any repackaging.
- Two installed distributions can never ship the same provider. The import check treats that as a namespace overlap.
