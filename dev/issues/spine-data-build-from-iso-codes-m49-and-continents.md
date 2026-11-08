---
type: issue
status: completed
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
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

---
by: breaker

Breaker on the wave 4 brief (`dev/notes/m1-wave-4-brief-spine-data-build.md`), before launch. Attack script ready: `$TMPDIR/w4/s_spine.py <data.sqlite> [wheel]`.
1. **Decision 2 does not hold across distributions.** "Prepare and the validator import `name_key` from `mundi`, so build and runtime cannot disagree" is true only when the installed core is the one the spine was built with. `mundi-spine` has its own version (ADR 0006) and accepts a range of cores, so a user who upgrades `mundi` within the major gets a new transliteration table querying keys committed with the old one: add `ð→d` to the table and "Ðakovo"-style names stop matching. Either freeze the table within a core major (changing it is a breaking change of the core), or store a `name_key_version` in `_mundi_meta` and have the core recompute or refuse on mismatch.
2. Add to the acceptance, all checkable on the built file: AT-6 (tables part: 25 `iso3166_2_dual` aliases, none a region id, one `sovereignty` edge each), AT-10 (`IN-OR` former code), AT-18 (`XK` country, level 0, `user_assigned` row), AT-20 data side (`CSHH` is `withdrawn_country`, retired, `default` parent `XX` per REQ-29), REQ-31 (every current country has a continent, including `TW` and `EH`), and "no code alias string equals a region id" (REQ-14).
3. Spec text to fix with the round (not the implementer's job): AT-24 says the `XK`+`RS` additivity case "warns and does not fail", while C9.5/AT-41 and the merged validator fail it; AT-29 still describes Piumhi `3101` → `3116` as a Jaccard >= 0.8 transfer, which ADR 0013 D5 replaced (3101 is a reuse; the transfer test is São Pedro da União, see the source-facts note).

---
by: Architecture

Architecture positions on committee D6-D8 (round 12), with the wording to record.

**D6 (C9.1 threshold on small regions): option (a), threshold inclusive.** For small regions Jaccard measures size, not identity: one swap in an 8-member region gives 0.778, and 147 of 439 health regions have 8 or fewer municipalities. Option (b) would turn one-municipality transfers into `~YYYY` ids and break every id that depends on them. An unchanged name and parent is the institutional signal that the region is the same. The threshold is inclusive, so 31087 at exactly 0.800 keeps its id. Wording (REQ-49 and ADR 0005 C9.1): "A region keeps its identity when the Jaccard index of its member sets is at least 0.8 (inclusive, >= 0.8), or when its name (casefold NFC) and its parent are unchanged and the symmetric difference of its member sets has at most 2 municipalities. Otherwise it is a reuse, and the build fails until ids.csv has a ~YYYY row." AT-29 gains: "BR-CIR:31030 (Formiga, 8 municipalities) swapping one municipality with name and parent unchanged keeps its id; BR-CIR:31087 at Jaccard exactly 0.800 keeps its id."

**D7 (name_key stability): neither option; name_key is never stored.** A stored key is a second copy of a function of `name`. Both options only manage the drift between the two copies, and mundi-spine accepts a range of cores, so a core upgrade would compare keys written by an older table. The core computes `name_key(name)` itself when it builds its in-memory name index on the first name lookup: a few tens of thousands of names in phase 1, built once per process. Id lookups are unaffected. The answers of `code()` stay stable because the transliteration table is frozen within a core major. Wording (spec REQ-40, Tables; ADR 0010 name matching): "name_key is never stored in a data file. Step (3) compares name_key(x) with name_key(name), both computed by the installed core. The transliteration table is part of the core's contract and changes only in a core major." Tables: drop the `region.name_key` row; `region.parent_id` moves from "derived" to "generated and committed", and the build checks that it equals the default parent.

**D8 (column names): unique per (provider, universe).** Mandatory distinct names (`population` and `population_series`) would push the storage layout into the names users type. The universe already separates the two reads: region-universe reads take no year, historic reads take one. Wording (ADR 0009, spec): "Within one provider a column name is unique per universe (region, historic). <provider>.<column> reads the region-universe column unless the call selects the historic universe (the historic read API, RFC drafted in round 12)." The core's import check (m1-core-reads, merged) already enforces this; the validator rule column_unique_per_universe comes with the spine branch.

---
by: Architecture

Round 12 (Architecture): launched on branch `m1-spine-data` from 9b8bf18 with the wave 4 brief and its corrections (name_key not stored, isolated in mundi/_text.py; parent_id generated and checked; writer indexes key; spine-only validator rules; column_unique_per_universe; edge_hash in hatch for provider mundi). The round 11-12 spec body edits are prepared as a patch for the coordinator (/tmp/claude-1000/spec-round-11-12.patch; r2 spec check passes on it), not applied, since dev/ files change only through r2 or by the coordinator.

---
by: Architecture

Round 12 (Architecture): `m1-spine-data` accepted (10 commits from d5de87d; 1cb6aca is the isolated packages/mundi-spine/pyproject.toml commit, 06c1b79 the isolated mundi/_text.py commit for the name_key decision). Real build from pycountry 26.2.16 and the UNSD M49 overview table (fetched through mundi_build.sources, sha256 pinned): 5,339 regions (250 current countries), 5,865 edges, 214 aliases, 3,452 level_coverage rows (47 for JP at level 2), wheel 0.88 MiB installed, byte-identical rebuilds. Main + m1-core-names + this branch: check.sh 904 passed, pandas 2.2.3 903 passed. Spot-checked by Architecture: BR/PR/XK parents XX, RU in XEU and XAS, PR sovereignty US, US-PR dual alias, IN-OR former code, spine_version and edge_hash in _mundi_meta. Follow-ups in issue spine-first-release-follow-ups.
