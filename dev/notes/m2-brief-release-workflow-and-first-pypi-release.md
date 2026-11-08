---
type: note
status: open
kind: spike
tags: [m2, brief]
relatedTo: [release-workflow-with-pypi-trusted-publishing-for-mundi-mundi-spine-and-mundi-data-un]
created: 2026-11-08
creator: Architecture
---

# M2 brief: release workflow and first PyPI release

Brief by Architecture, committee round 13 (main ed9f449). Not launched until the coordinator approves the M2 plan and the human answers the questions in the plan (GitHub repository, PyPI publishers).

## Brief
Branch `m2-release-workflow`. Issue `release-workflow-with-pypi-trusted-publishing-for-mundi-mundi-spine-and-mundi-data-un`. ADRs 0001, 0002, 0004 (reproducibility), 0006 (CalVer, `Requires-Dist` floors), 0013 (M2: trusted publishing, `pycountry-un` untouched).

Distributions and tags:
- `mundi-spine`, tag `mundi-spine/vYYYY.M.N` (first: `mundi-spine/v2026.11.0`), wheel only.
- `mundi-data-un`, tag `mundi-data-un/vYYYY.M.N`, wheel only.
- `mundi`, tag `mundi/v<pep440>` (first: `mundi/v1.0.0a1`), wheel and sdist.
Data distributions ship wheels only: their sdists need `mundi-build` (never published) and `spine_root` (a sibling directory), so an sdist on PyPI could never be built (committee decision in the plan).

1. `.github/workflows/release.yml`, triggered by a push of a tag matching one of the three prefixes (and `workflow_dispatch` with a tag input for a dry run that stops before upload).
   - Job `build` (no PyPI permissions): checkout at the tag with full history; map the tag prefix to the package directory; fail when the tag version differs from that package's `pyproject.toml` version; `SOURCE_DATE_EPOCH` = commit time of the tagged commit (`git log -1 --format=%ct <tag>`); run `sh scripts/check.sh`; build with `uv build --package <name>` (`--wheel` for data distributions); run `scripts/release_check.py` on the artifacts; upload them as a workflow artifact.
   - Job `publish`: `needs: build`, GitHub environment `pypi` (required reviewer: the human), `permissions: id-token: write` only here, downloads the artifact, `pypa/gh-action-pypi-publish@release/v1` with no token (trusted publishing).
2. `scripts/release_check.py <dist-dir> --package <name>`: for every wheel, `mundi_build.hatch.check_metadata`; no `.csv`, `.schema.toml`, `-journal` or `.tmp` file inside; unpacked size under 25 MiB; `Requires-Dist` floors present (`mundi-spine>=<built_against_spine>` for data wheels, `mundi-spine>=` floor for `mundi`); version equals the tag; a second build of the same tag gives identical wheel bytes (reproducibility, ADR 0004). For `mundi` also `twine check`-equivalent metadata validation of the sdist (use `packaging`/`pkginfo` already in the env, or document the dependency as an integrator item).
3. Tests for `release_check.py` on synthetic wheels (as `tests/test_data_checks.py` does), each check failing on a broken fixture.
4. Release order documented in the workflow header and in the report: `mundi-spine` first, then `mundi`, then `mundi-data-un` (each depends on the previous). `pycountry-un` is not touched.

Core 1.0.0a1 (integrator items listed in the report, not edited here): root `pyproject.toml` version `1.0.0a1` and `mundi/__init__.py` `__version__`; `dependencies = ["pandas>=2.2", "mundi-spine>=2026.11.0"]`; README install line `pip install --pre mundi` (or `mundi==1.0.0a1`), because a plain `pip install mundi` resolves to 0.2.3 while 1.0 is a pre-release; `mundi-data-un` depends on `mundi>=1.0.0a1,<2` (an explicit pre-release in the specifier lets pip pick it without `--pre`).

Files: `.github/workflows/release.yml` (one isolated commit, granted by this brief), `scripts/release_check.py`, its tests. Nothing else.

## Common preamble (as of main ed9f449)

- Repo /home/chips/git/data, uv workspace, Python 3.12. Work only in your worktree; create the branch named above from current main. If the rtk hook blocks git, use /usr/bin/git. Small English commits ending with a blank line and "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>". Never touch main, never push, merge or tag, never upload anything to PyPI.
- Read AGENTS.md, your issue with every comment (Breaker comments are acceptance criteria; Architecture comments are decisions), the ADRs named above as amended through round 13, and the spec `dev/spec/region-id-grammar-and-spine-data-model.md`.
- APIs: the list in the "Common preamble" of `dev/notes/m1-brief-code-resolution-and-search.md`, plus what M1 wave 5/6 added: `mundi_build.fill.apply_fills` (run by `hatch._build` between two validations), `mundi_build.diff` (`diff`, `ByCode`, `ByMembers`, `DiffResult`), `mundi_build.writer.canonical_dump`, `scripts/data_checks.py` (the data steps of check.sh), and the public core `mundi.code`, `mundi.search`, `mundi.verify`, `mundi.VerifyReport`, `df.mundi`.
- Shared-files rule: never edit `mundi/__init__.py`, any `pyproject.toml`, `uv.lock`, `scripts/check.sh`, `.github/`, `.gitattributes`, `dev/` or `GLOSSARY.md` unless this brief grants an isolated commit for the integrator. List exports and shared changes in the report.
- `sh scripts/check.sh` must pass. Extra round on pandas 2.2.3: `PYTHONPATH=.:packages/mundi-build:packages/mundi-spine uv run --isolated --no-project -p 3.12 --with pandas==2.2.3 --with pytest --with hatchling pytest tests packages/mundi-build/tests packages/mundi-spine/tests -q -p no:cacheprovider --import-mode=importlib` (add `packages/mundi-data-un` to PYTHONPATH and its tests to the list when your branch touches it). Never `--with ./packages/...` (stale wheel).
- Temp files in $TMPDIR or tmp_path, never /tmp. Raw sources (PDFs, downloads) never enter git; they live in the ADR 0012 cache.
- Final report in Portuguese, bullets: branch, commits, check.sh count, pandas 2.2.3 count, public API or data produced, deviations, integrator items, open questions.
