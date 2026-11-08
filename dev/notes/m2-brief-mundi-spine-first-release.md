---
type: note
status: open
kind: spike
tags: [m2, brief]
relatedTo: [spine-first-release-follow-ups-citations-curated-source-hash-licences-version-admin-levels-review]
created: 2026-11-08
creator: Architecture
---

# M2 brief: mundi-spine first release

Brief by Architecture, committee round 13 (main ed9f449). Not launched until the coordinator approves the M2 plan.

## Brief
Branch `m2-spine-release`. Issue `spine-first-release-follow-ups-citations-curated-source-hash-licences-version-admin-levels-review` with every comment. ADRs 0005, 0006, 0012, 0013 (M2); spec REQ-16, REQ-25, REQ-47, REQ-51, AT-8, AT-23.

Goal: the committed spine is releasable as `mundi-spine 2026.11.0` (no pre-release suffix: the spine is data, and a pre-release floor would leak into every `Requires-Dist`).

1. Citations (REQ-16, REQ-47). Every `former_codes.csv` row cites an ISO 3166 newsletter or an ISO OBP change entry (date and the change text), never a Wikipedia page or "to be confirmed". Every curated `common_names.csv` row cites its source; rows derived from pycountry `official_name` keep that citation. Research with the `web-fetch` agent; when a newsletter number cannot be confirmed, cite the OBP entry with its date and say "newsletter not identified" in `note`. No row keeps a placeholder.
2. Curated source without false provenance. Replace the all-zero sha256 of `mundi-curated` with a new source kind `curated` in `mundi_build.sources`: no `sha256` and no `url`; `retrieved` is the date of the last curation review; the bytes are already pinned by `_mundi_inputs` of the built file. Kind `manual` keeps its sha256. Update `check_source_row` and the sources tests. This is an ADR 0012 clarification the coordinator records.
3. Version rule. `minted_in` is the package version of the release that adds the row. Set `packages/mundi-spine/pyproject.toml` version to `2026.11.0` and make every `ids.csv` `minted_in` equal to it; `spine_version` in `_mundi_meta` and in `edge_changes` follows the package version. The pyproject change is one isolated commit for the integrator.
4. `admin_levels` review. Review the 360 generated `(country, subdivision_type)` rows against REQ-25 and AT-8/AT-23 (shallowest ISO depth rule, overrides, FR/AZ/IQ/RS cases). Fix rows that are wrong, and record the review (rows checked, rows changed with reason) as a section of the branch report; the coordinator files it as an r2 note.
5. Licence record. `license_status` stays `attribution-required` for pycountry/iso-codes (LGPL-2.1) and UN M49 unless the human rules otherwise; the `attribution` text of each source names the upstream and its licence exactly. The risk is recorded in the report for the coordinator's note; no code change beyond the attribution strings.
6. After the release (not on this branch): `previous_release = "2026.11.0"` in `packages/mundi-spine/build/config.toml` lands in the first commit after the tag `mundi-spine/v2026.11.0` (integrator).

Files: `packages/mundi-spine/build/` (curated CSVs, prepare.py if needed), regenerated `packages/mundi-spine/data/*.csv`, `packages/mundi-spine/build/sources.toml`, `packages/mundi-build/mundi_build/sources.py` and its tests, spine tests. Isolated integrator commits: spine `pyproject.toml` version; `.gitattributes` line `packages/**/build/curated/*.csv text eol=lf` (and `packages/**/data/*.csv text eol=lf`).

Acceptance: `prepare.py --check` in sync (run with `uv run --with pycountry==26.2.16`); no `wikipedia.org`, `to be confirmed` or all-zero sha256 left in the spine sources or curated tables (a test greps for them); `mundi.verify()` clean; check.sh and the pandas 2.2.3 round pass.

## Common preamble (as of main ed9f449)

- Repo /home/chips/git/data, uv workspace, Python 3.12. Work only in your worktree; create the branch named above from current main. If the rtk hook blocks git, use /usr/bin/git. Small English commits ending with a blank line and "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>". Never touch main, never push, merge or tag, never upload anything to PyPI.
- Read AGENTS.md, your issue with every comment (Breaker comments are acceptance criteria; Architecture comments are decisions), the ADRs named above as amended through round 13, and the spec `dev/spec/region-id-grammar-and-spine-data-model.md`.
- APIs: the list in the "Common preamble" of `dev/notes/m1-brief-code-resolution-and-search.md`, plus what M1 wave 5/6 added: `mundi_build.fill.apply_fills` (run by `hatch._build` between two validations), `mundi_build.diff` (`diff`, `ByCode`, `ByMembers`, `DiffResult`), `mundi_build.writer.canonical_dump`, `scripts/data_checks.py` (the data steps of check.sh), and the public core `mundi.code`, `mundi.search`, `mundi.verify`, `mundi.VerifyReport`, `df.mundi`.
- Shared-files rule: never edit `mundi/__init__.py`, any `pyproject.toml`, `uv.lock`, `scripts/check.sh`, `.github/`, `.gitattributes`, `dev/` or `GLOSSARY.md` unless this brief grants an isolated commit for the integrator. List exports and shared changes in the report.
- `sh scripts/check.sh` must pass. Extra round on pandas 2.2.3: `PYTHONPATH=.:packages/mundi-build:packages/mundi-spine uv run --isolated --no-project -p 3.12 --with pandas==2.2.3 --with pytest --with hatchling pytest tests packages/mundi-build/tests packages/mundi-spine/tests -q -p no:cacheprovider --import-mode=importlib` (add `packages/mundi-data-un` to PYTHONPATH and its tests to the list when your branch touches it). Never `--with ./packages/...` (stale wheel).
- Temp files in $TMPDIR or tmp_path, never /tmp. Raw sources (PDFs, downloads) never enter git; they live in the ADR 0012 cache.
- Final report in Portuguese, bullets: branch, commits, check.sh count, pandas 2.2.3 count, public API or data produced, deviations, integrator items, open questions.
