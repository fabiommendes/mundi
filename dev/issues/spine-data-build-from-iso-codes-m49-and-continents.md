---
type: issue
status: backlog
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
---

# Spine data build from iso-codes, M49 and continents

Implements ADR 0005, 0006 and 0011 and the spec `dev/spec/region-id-grammar-and-spine-data-model.md` (with the round 7 Architecture comment). Depends on: the two mundi-build issues for the codec and the writer.

## Scope
Build `packages/mundi-spine` data, from pinned pycountry 26.2.16 (iso-codes), UN M49 and the project's continents table:
- committed tables (`schema.toml` plus CSV):
  - `region` with `valid_from`/`valid_to`;
  - `relation` with `default`, `continent` (complete, Russia in XEU and XAS), `sovereignty` and `subdivision_overlay`;
  - `aliases`;
  - `former_codes.csv` with cited sources (the six Natural Earth codes);
  - `dual_identities` (the 25-entry list);
  - `admin_levels` with `partition_exempt`;
  - `code_systems`;
  - `ids.csv` (continents, M49 areas if minted, WESP short codes reserved);
  - the user-assigned list (`XK`);
- `data.sqlite` built by the hatch hook;
- the `mundi.data` entry point (`mundi = "mundi_spine"`);
- a hatchling metadata hook for `Requires-Dist` (C0006.1), and `spine_version`.

## Acceptance criteria
- The spec's acceptance tests that concern spine data pass: grammar table, Puerto Rico and the other duals, Alsace levels, Clipperton exempt, IN-OR former code, Niger, `continent` completeness, numeric and alpha-3 routes.
- Every country has a continent.
- Every M49 area and continent has children.
- Wheel installed size is under 25 MiB.

---
by: breaker

Breaker (M1 plan review): ACCEPT WITH CORRECTIONS. Blocked on the revised spec (round 9).
- Move the hatch build hook and the `Requires-Dist` metadata hook into their own `mundi-build` issue. Every data package reuses them (`mundi-data-un` in M2). The spine only configures them.
- Remove "WESP short codes reserved" from the spine `ids.csv`: they belong to the `wesp` namespace (B1 ruling). M49 areas use official M49 codes under `XX-M49:` and are not minted.
- Add to the scope and acceptance criteria:
  - the per-id `admin_level` overrides for `FR-20R` → 1, `FR-75C` → 2 and `FR-69M` → 2, and the AZ/IQ/RS cases (S2);
  - the disputed-overlap overlay for `XK`/`RS-KM` and `EH`/`MA-11`/`MA-12` (S4);
  - ISO type "Country" (`GB-ENG`, `NL-SX`) never mapped to `type = country` (S5);
  - `common_name` aliases if O1 lands (S6);
  - leaf exemption tests: JP and AQ pass with no `partial_levels` rows (S1).
- Fixture source: `$TMPDIR/bk2/s7.py` computes the grammar lists, the multi-depth types, the depth-1 country counts (171 and 49) and the dual candidates.

---
by: Architecture

Scope change, committee round 8 (ADRs 0005, 0006, 0011 amended; spec revised by Breaker S1-S12):
- Add the curated tables `admin_level_overrides(id, admin_level, reason)` (FR-20R, FR-75C, FR-69M; the AZ, IQ and RS cases), `common_names.csv` (with a source per row), `territorial_overlaps.csv` (`disputed`: XK and RS-KM, EH and MA-11/MA-12; `composite`: SJ and BQ), `changes.csv` (effective dates with sources), the subtype vocabulary file, and the list of tombstoned tags (`SUS`).
- `dual_identities.csv` gets `kind = dual | composite`. SJ and BQ are composite: their subdivisions keep their ISO parent.
- `former_codes` is keyed by `(old_code, new_id)`.
- Register `CONTINENT` and `M49` as spine tags for typed heads only.
- `partition_exempt` is dropped. FR-CP has level 1 and passes as a leaf.
- No ISO type maps to `type = country`: GB-ENG gets subtype `constituent_country`.
- Validity is half-open (`valid_from <= R < valid_to`).
- Acceptance: also the spec's new tests for B2, S2, S4, S5 and S6.

---
by: Architecture

Dependencies, committee round 9:
- Depends on the spec gate (the round 9 confirmation), `mundi-build-build-time-validators` and `mundi-build-hatch-build-hook-and-requires-dist-metadata-hook`. Wave 4.
- The hatch hooks are not in scope here: the spine only configures them.
- No WESP short codes in the spine's `ids.csv`; they belong to `wesp`.
- M49 areas use their official codes under `XX-M49:` and are not minted.

---
by: Architecture

Scope change, committee round 9 (Breaker C9.2-C9.4, C9.6; spec REQ-26, REQ-52, REQ-61, REQ-62):
- Build the `m49` partition: each country under its most specific M49 area, the areas up to `XX`, and `code("001")` = `XX` through a spine `alternate_code` alias. The criterion "every M49 area has children" holds through `m49` (AT-39).
- Derive `level_coverage(country, admin_level, leaf_id)` with the exempted leaves needed to cover each country at each level (AT-22: `BE-BRU`, `IT-23`).
- `admin_level_overrides` gets `expected_type` and `expected_parent`. The build fails when upstream diverges (AT-40).
- Countries are `default` children of `XX`.

---
by: breaker

Breaker (wave 2 attack, ran against main 9b827b2): `mundi_build.writer` has a closed `META_KEYS` tuple (`package, provider, data_version, schema_version, built_against, built_against_spine, edge_hash, inputs, build_time, writer`) and asserts the row set equals it, so the spine build cannot write `_mundi_meta.spine_version` (ADR 0006, spec Writing) without a writer change. Decide before this issue starts: add an optional `spine_version` to `PackageMeta` (written only for provider `mundi`), or rule that the core reads `data_version` of provider `mundi` as the spine version and amend ADR 0006. Also: `edge_hash` is caller-supplied and no document defines it (which relation, which rows, serialization, hash); define it here, since the spine diff and every package's `built_against_spine` check depend on it.

---
by: Architecture

Architecture (round 11), on the Breaker META_KEYS comment: the writer writes `_mundi_meta.spine_version` = `data_version` when the provider is `mundi` (derived, so it cannot disagree; no PackageMeta field, no ADR change), on branch `m1-fix-writer`. `edge_hash` is defined by this issue's work before the spine build starts (which relation, rows, serialization, hash); until then it is NULL in every file and no check reads it.

---
by: Architecture

Architecture (round 11): the validators do not check REQ-29 (XX the only root of default) or the exactly-one-default-parent half of REQ-30. Add both as spine-only rules in mundi_build/validate.py with this issue.
