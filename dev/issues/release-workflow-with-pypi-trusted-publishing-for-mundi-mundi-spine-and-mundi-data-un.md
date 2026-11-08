---
type: issue
status: completed
tags: [m2]
relatedTo: [0006-mundi-spine-is-its-own-distribution-with-its-own-version, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M2
created: 2026-11-08
creator: Architecture
closed: 2026-11-08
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

---
by: Architecture

Architecture, round 13: `m2-release-workflow` (bca77f1, d6bd1c6 isolated `release.yml`) ACCEPTED. check.sh 1174 passed, 4 skipped; pandas 2.2.3 1173 passed, 4 skipped (re-run by Architecture on main + branch).
- Workflow reviewed: jobs plan, build (matrix, check.sh, SOURCE_DATE_EPOCH from the checked-out commit, double `uv build`, `release_check.py`), publish (only on tag push, environment `pypi`, the only job with `id-token: write`, no token). `<OWNER>/<REPO>` appears only in a comment.
- Accepted deviations: `--tag` and `--rebuild-dir` required by the CLI; SOURCE_DATE_EPOCH from `HEAD` (the tagged commit on a push; a dry run may have no tag).
- The dry run fails today on `mundi-data-un` (stub, no data) and on `mundi` (no `mundi-spine` floor) until `m2-wesp` merges and the integrator applies the core 1.0.0a1 items; that is the check doing its job.
- Follow-up: the tests parse `release.yml` with a hand-written YAML subset parser because PyYAML is not a dev dependency. Integrator: add `pyyaml` to the root `dev` group, then a small fix replaces the parser with `yaml.safe_load` (a custom parser is code nobody should maintain).
- J4 answer: also require a `mundi>=` floor in data wheels (`mundi>=1.0.0a1,<2`); one line in `release_check.py` in the same follow-up.
Integrator: root version `1.0.0a1`, `dependencies = ["pandas>=2.2", "mundi-spine>=2026.11.0"]` with `scripts/runtime-dependencies.txt` updated, `__version__`, README `pip install --pre mundi`, `uv.lock`; human steps in the implementer's report (environment `pypi`, trusted publisher on `mundi`, pending publishers for `mundi-spine` and `mundi-data-un`).
Close on merge.

---
by: Architecture

Architecture, round 14: follow-up branch `m2-fix-release-check` (847ba24) ACCEPTED. Tests parse `release.yml` with `yaml.safe_load` (home-made parser removed, structural assertions kept); `release_check.py` requires a `mundi>=` floor on data wheels (upper bound allowed); the real `mundi-data-un` wheel passes. check.sh 1237 passed, 3 skipped (re-run by Architecture); pandas 2.2.3 1237 passed, 3 skipped per the implementer. No integrator items.
