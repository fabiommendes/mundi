---
type: note
status: open
kind: spike
tags: [m2, brief]
relatedTo: [mundi-data-un-wesp-provider-from-the-wesp-2026-annex]
created: 2026-11-08
creator: Architecture
---

# M2 brief: mundi-data-un wesp

Brief by Architecture, committee round 13 (main ed9f449). Not launched until the coordinator approves the M2 plan.

## Brief
Branch `m2-wesp`. Issue `mundi-data-un-wesp-provider-from-the-wesp-2026-annex`. ADRs 0005 (minted `XX-WESP:` ids), 0007, 0008 (`wesp` provider, `license_status = restricted-risk`), 0009, 0011, 0012 (kind `manual`), 0013 (M2, C0013.4); spec REQ-55 as amended for `country_group` (see the issue), the `XX-WESP:` row of the registered shapes table; facts in `dev/notes/source-facts-for-the-spine-and-m2-m3-providers.md` section 4.

Scope: the WESP 2026 statistical annex (pp. 147-153), tables A-H as ADR 0013 requires: A developed, B economies in transition, C developing by region (the WESP subregions), D fuel exporters, E income groups (GNI per capita as at 1 July 2025), F LDC, G SIDS, H LLDC. Table I (ISO codes) is the key from printed names to ISO alpha-3. `wpp` is out of scope (it waits for the historic RFC).

1. Source. `packages/mundi-data-un/build/sources.toml` has one `kind = "manual"` entry for the WESP 2026 PDF: url of the PDF, sha256 of the obtained file, `retrieved`, licence text "Copyright (c) United Nations, 2026. All rights reserved", `license_status = "restricted-risk"`, attribution "United Nations, World Economic Situation and Prospects 2026, statistical annex". The PDF goes to the ADR 0012 cache, never into git. If the PDF cannot be downloaded from the sandbox, stop and report; do not transcribe from memory.
2. Transcription. `packages/mundi-data-un/build/transcription/wesp2026.csv` with one row per (table, group, printed country name, ISO alpha-3, page). Two independent transcriptions are made (the implementer, and a separate `tester` or `reviewer` subagent that does not see the first), and the branch commits only when they agree; the diff of the two runs is reported.
3. Prepare. `packages/mundi-data-un/build/prepare.py` (maintainer step, not the hatch hook) turns the transcription into the committed tables under `data/` with schemas under `schema/`; `prepare.py --check` reports whether `data/` is in sync. Mapping checks: every ISO alpha-3 resolves with `mundi.code()` against the real spine, and the printed name resolves to the same id or is listed in a small committed exceptions table with a reason.
4. Data model (one transcription, two derived views, no second source of truth):
   - categorical columns on countries in a region-universe table: `wesp.development` (`developed`, `transition`, `developing`), `wesp.region` (the WESP subregion, 2026 names such as "Northern America"), `wesp.income` (`high`, `upper_middle`, `lower_middle`, `low`; NA where WESP leaves a country unclassified, e.g. Ethiopia, Venezuela), booleans `wesp.fuel_exporter`, `wesp.ldc`, `wesp.sids`, `wesp.lldc`;
   - group regions `XX-WESP:<CODE>` of type `country_group`, minted in `ids.csv` with `key` = the WESP short code, and an overlay relation `wesp_member` (country to group);
   - namespace `XX-WESP:` declared in `_mundi_namespaces`, `admin_level` NA.
   Regression tests from C0013.4: `KOR` and `HKG` are classified; no group named `eu15` carries `eu13`'s members; "Northern America" is used.
5. Build through the hatch hook: `[tool.mundi]` with `provider = "wesp"`, `spine_version`, `spine_root = "../mundi-spine"`, `[tool.uv] cache-keys`, the wheel excludes the spine uses, build-system `requires = ["hatchling", "mundi-build"]`. These pyproject changes are one isolated commit for the integrator, as is any `uv.lock` change.
6. Tests against the real spine: built file passes `validate`, `mundi.verify()` clean with spine plus wesp, `regions(wesp__income="high")`, `region("XX-WESP:LDC")` members through `wesp_member`, `providers()` shows the restricted-risk licence and attribution, wheel size, `check_metadata`.

Files: everything under `packages/mundi-data-un/` except `pyproject.toml` (isolated commit). Nothing in `mundi/` or `packages/mundi-build/` unless a defect blocks you; then stop and report it.

## Common preamble (as of main ed9f449)

- Repo /home/chips/git/data, uv workspace, Python 3.12. Work only in your worktree; create the branch named above from current main. If the rtk hook blocks git, use /usr/bin/git. Small English commits ending with a blank line and "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>". Never touch main, never push, merge or tag, never upload anything to PyPI.
- Read AGENTS.md, your issue with every comment (Breaker comments are acceptance criteria; Architecture comments are decisions), the ADRs named above as amended through round 13, and the spec `dev/spec/region-id-grammar-and-spine-data-model.md`.
- APIs: the list in the "Common preamble" of `dev/notes/m1-brief-code-resolution-and-search.md`, plus what M1 wave 5/6 added: `mundi_build.fill.apply_fills` (run by `hatch._build` between two validations), `mundi_build.diff` (`diff`, `ByCode`, `ByMembers`, `DiffResult`), `mundi_build.writer.canonical_dump`, `scripts/data_checks.py` (the data steps of check.sh), and the public core `mundi.code`, `mundi.search`, `mundi.verify`, `mundi.VerifyReport`, `df.mundi`.
- Shared-files rule: never edit `mundi/__init__.py`, any `pyproject.toml`, `uv.lock`, `scripts/check.sh`, `.github/`, `.gitattributes`, `dev/` or `GLOSSARY.md` unless this brief grants an isolated commit for the integrator. List exports and shared changes in the report.
- `sh scripts/check.sh` must pass. Extra round on pandas 2.2.3: `PYTHONPATH=.:packages/mundi-build:packages/mundi-spine uv run --isolated --no-project -p 3.12 --with pandas==2.2.3 --with pytest --with hatchling pytest tests packages/mundi-build/tests packages/mundi-spine/tests -q -p no:cacheprovider --import-mode=importlib` (add `packages/mundi-data-un` to PYTHONPATH and its tests to the list when your branch touches it). Never `--with ./packages/...` (stale wheel).
- Temp files in $TMPDIR or tmp_path, never /tmp. Raw sources (PDFs, downloads) never enter git; they live in the ADR 0012 cache.
- Final report in Portuguese, bullets: branch, commits, check.sh count, pandas 2.2.3 count, public API or data produced, deviations, integrator items, open questions.
