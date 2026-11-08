---
type: issue
status: backlog
tags: [m2]
relatedTo: [0006-mundi-spine-is-its-own-distribution-with-its-own-version, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M2
created: 2026-11-08
creator: Architecture
---

# Release workflow with PyPI trusted publishing for mundi, mundi-spine and mundi-data-un

Implements the ADR 0013 M2 release criterion. Brief: `dev/notes/m2-brief-release-workflow-and-first-pypi-release.md`.

## Scope
`.github/workflows/release.yml` triggered by tags `mundi-spine/v*`, `mundi-data-un/v*`, `mundi/v*`; build job with check.sh, `SOURCE_DATE_EPOCH` from the tagged commit and `scripts/release_check.py`; publish job with trusted publishing behind a GitHub environment. Data distributions wheels only.

## Acceptance criteria
- A dry run (`workflow_dispatch`) builds and checks all three distributions and stops before upload.
- `release_check.py` fails on each broken fixture (metadata, stray CSV, size, missing floor, version mismatch, non-reproducible wheel).
- Release order spine, core, data-un documented.

## Needs from the human
The GitHub repository (owner/name) the workflow runs in; a trusted publisher on the existing PyPI project `mundi` and pending publishers for `mundi-spine` and `mundi-data-un`, all pointing to that repository, `release.yml` and environment `pypi`.

---
by: Architecture

Architecture, round 13 (M2 plan), positions:
- Authentication: one workflow `release.yml`, one GitHub environment `pypi` with the human as required reviewer, and one trusted publisher per PyPI project (a configured publisher on `mundi`, pending publishers for `mundi-spine` and `mundi-data-un`), all with the same repository, workflow file and environment. No API tokens. Only the publish job gets `id-token: write`.
- `mundi` depends on `mundi-spine` with a floor (`>=2026.11.0`), never an exact pin: ADR 0006 already decides it (a spine refresh needs no core release; ids are append-only). Data packages get their floor from the metadata hook (`>=built_against_spine`).
- Data distributions are published as wheels only (their sdists need the unpublished `mundi-build` and a sibling `spine_root`); `mundi` ships wheel and sdist. Not reserving `mundi-build` on PyPI: publishing it would make a build tool a public contract.
- Release order: `mundi-spine`, `mundi`, `mundi-data-un`.
- The repository has no git remote; the trusted publishers cannot be configured until the human names the GitHub repository.
