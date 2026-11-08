---
type: issue
status: completed
tags: [m2]
relatedTo: [0008-provider-ids-per-dataset-distributions-per-publisher, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria, 0012-downloaded-sources-cache]
kind: task
milestone: M2
created: 2026-11-08
creator: Architecture
closed: 2026-11-08
---

# mundi-data-un: wesp provider from the WESP 2026 annex

Implements ADR 0013 M2 for `wesp` (ADR 0008 C0008.3, ADR 0012 C0012.3, C0013.4). Brief: `dev/notes/m2-brief-mundi-data-un-wesp.md`.

## Scope
Tables A-H of the WESP 2026 statistical annex transcribed from the PDF (kind `manual`, `license_status = restricted-risk`), turned by a maintainer `prepare.py` into categorical columns on countries and `XX-WESP:` group regions with an overlay `wesp_member`; built by the hatch hook against the spine.

## Acceptance criteria
- Two independent transcriptions agree; every ISO alpha-3 resolves on the real spine.
- C0013.4 regressions: `KOR` and `HKG` classified; no `eu13`/`eu15` mix-up; "Northern America".
- `mundi.verify()` clean with spine plus wesp; `providers()` shows the licence and attribution.

## Open (committee)
`XX-WESP:` groups are regions of type `country_group` with no partition parent, which REQ-55 (reachability through a partition) forbids. Architecture proposes a spec amendment: REQ-55 does not apply to `type = country_group`; members link by the overlay `wesp_member`. The alternative (a partition `group -> XX`) would declare as additive a relation whose children overlap.

---
by: Architecture

Architecture, round 13: D3 decided (a) by the coordinator. Spec patch for REQ-55 drafted at `$TMPDIR/spec-req55.patch` (full file `$TMPDIR/spec-req55.md`, = /tmp/claude-1000/...) for the coordinator to apply. Added text: "Regions of type `country_group` (WESP groups, `XX-WESP:`) are exempt: a group is a set of countries, not an area, so it has no partition parent; its members are linked to it through an overlay relation of the owning package (`wesp_member`, country to group), every member must be a current or retired spine region, and a group with no member fails the build (round 13)." `m2-wesp` implements the validator side (reachability exemption plus an empty-group rule) and keeps `mundi/_verify.py` in step. Launched with `m2-spine-release` and `m2-release-workflow`.

---
by: Architecture

Architecture, round 13: `m2-wesp` review, RETURNED for one fix. Everything else is accepted as reported.
- Blocker: check.sh fails on the README doctest `[(p.provider, p.disabled_reason) for p in mundi.providers()]`, which pinned the set of installed providers; installing `wesp` in the workspace changed it. Fix in this branch (README edit granted): make the example independent of what else is installed, e.g. `[(p.provider, p.disabled_reason) for p in mundi.providers() if p.provider == "mundi"]`, and select the spine by provider id, not by position `providers()[0]`.
- Accepted: PDF `https://desapublications.un.org/file/21554/download`, sha256 64020fc6...d5c3, pages 149-153 printed (PDF 167-171); two independent transcriptions, 0 differences; 33 `XX-WESP:` groups, 212 classified countries, 868 `wesp_member` edges; `group_member` rule and the `country_group` reachability exemption in `validate.py`; `_prov.ref = 2026-01-01` with the as-of dates in the column docs; `MAJDEV` for G7 (registered shape `upper{2,8}`); `fuel_exporter` NA where WESP does not monitor the country; empty `iso3` where table I has no row, resolved by name.
- D2 answer: `code("XX/WESP:Least developed countries")` failing is by design (typed segments resolve through partitions, REQ-39); `code("XX-WESP:LDC")` is the route.
- D1 is a real gap, filed separately: the hatch hook builds one provider per distribution, ADR 0008 puts `wpp` and `wesp` in `mundi-data-un`.
Integrator: isolated commit c7b76d7 (data-un pyproject); `.gitattributes` line `packages/**/build/transcription/*.csv text eol=lf`; glossary term `country_group` (propose via r2 glossary).

---
by: claude

Architecture, round 13: `m2-wesp` ACCEPTED after acb33a1 (README example selects the spine by provider id). Merged after `m2-spine-release`; the integrator commit c7b76d7 was corrected on merge: `spine_version` and `built_against.mundi-spine` = 2026.11.0, `dependencies = ["mundi>=1.0.0a1,<2"]`, package version 2026.11.0. Recorded by the coordinator from the member's report.
