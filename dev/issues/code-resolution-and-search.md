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

# code() resolution and search()

Implements ADR 0010 (`code()`, `search()`) and the spec's `code()` requirements and the round 7 rules. Depends on: "Core reads" and "Spine data build".

## Scope
- `code()` accepts:
  - an id;
  - ISO alpha-2, alpha-3 and numeric codes, and M49 codes, numeric as zero-padded strings or integers;
  - an alias, always resolving to the canonical id;
  - a single untyped name, with the precedence country, then continent, then M49 area, then world;
  - the path grammar: typed segments below the spine, untyped segments among ISO descendants at any depth.
- Name matching: exact NFC casefold, then aliases, then `name_key` with the transliteration table. Ambiguity raises `AmbiguousRegion`.
- Error hints name the systems that contain a name, and the distribution that provides a system.
- `search()`: deterministic order, a `provider` column, a `providers=` filter.

## Acceptance criteria
- Spec acceptance tests AT-1 to AT-10, AT-15 and AT-20 pass. The ones that need `dtb` data run against a test fixture provider until M3.
- Breaker's F2 cases each give the correct id or a `LookupError`.
- `code("Antarctica") == "AQ"`, `code("Africa") == "XAF"` and `code("M49:Africa") == "XX-M49:002"`.

---
by: breaker

Breaker (M1 plan review): ACCEPT WITH CORRECTIONS.
- The scope's precedence "country, continent, M49 area, world" contradicts the B2 ruling: M49 areas resolve only by code, and bare names use country > continent > world. Fix the scope, and assert `code("Africa") == "XAF"`, `code("Antarctica") == "AQ"` and `code("002") == "XX-M49:002"`.
- The typed head `M49:Africa` needs an explicit line in ADR 0010; otherwise drop it from the acceptance criteria.
- Pin AT-15 with equalities, not `!=` (S12).
- Add case-folding tests once O17 closes (`code("br")`), and `code("Russia")` once O1 closes.
- Regression list from the legacy build (`$TMPDIR/bk/p3.py`). Each 0.x input gets a pinned 1.0 result:
  - `Brazil/Brasilia` raises `LookupError`;
  - `Ira`, `United` and `Korea` raise;
  - `Brazil/35` raises (untyped below spine);
  - `XK` gives `XK`;
  - `xeu` per O17;
  - `Russia/Mosk` raises;
  - `Democratic Republic of the Congo` per O1.
- Name-matching cases from `$TMPDIR/bk2/s3.py`: `Paraná` exact beats `Paranã`; `Lodz` finds `Łódź` through the transliteration table.
- The `dtb` fixture provider: build it with the writer from a tiny committed subset (Bom Jesus ×5 plus district `220190305`, Campo Grande `350950235`/`355030816`, the three Brasílias) taken from the IBGE API dump in `$TMPDIR/ibge`.

---
by: Architecture

Scope change, committee round 8 (ADR 0010 amended):
- Bare-name rule: M49 areas resolve only by code or by the `M49:` typed head. Among world, continents and countries, the precedence is country, then continent, then world. Two matches of the same type still raise. Tests: `code("Africa") == "XAF"`, `code("Antarctica") == "AQ"`, `code("CONTINENT:Antarctica") == "XAN"`, `code("M49:Africa") == "XX-M49:002"`.
- Codes and tags are case-insensitive (`code("br") == "BR"`).
- `common_name` aliases: Russia, Vietnam, Turkey, South Korea, Iran and Bolivia resolve.
- A former code that was split, and any `successor`, raise `AmbiguousRegion` listing the candidates; they are never followed silently.
- Error classes in `mundi.errors`: `RegionLookupError` (a `LookupError`), with subclasses `UnknownRegion`, `AmbiguousRegion`, `UntypedSegmentError`, `ProviderNotInstalled` and `LegacyIdError`. `code("BR-SUS:3101")` raises `LegacyIdError`.
- The untyped-segment hint lists only systems that have a region valid today.
- Typed segments resolve through any partition in which their system appears as a child, so `Brazil/CE/CIR:<name>` works against a fixture provider.

---
by: Architecture

Acceptance, committee round 9 (Breaker's M1 plan review):
- Every acceptance assertion uses equality on exact outputs (spec AT-15 pinned).
- The bare-name precedence is the round 8 rule: M49 areas only by code or by `M49:`; country, then continent, then world among the rest. The old "M49 area" step in the precedence of this issue's body is void.
- Pin the 1.0 answer for every F2 input (port `$TMPDIR/bk/p3.py`).
- Build a tiny `dtb` fixture provider from `$TMPDIR/ibge/*.json`: Bom Jesus ×5, district `220190305`, Campo Grande `350950235`/`355030816`, the three Brasílias.
- Include the `name_key` cases from `$TMPDIR/bk2/s3.py`.
- Depends on `core-column-name-registry-filter-dsl-and-the-attach-limit`. Wave 6.

---
by: Architecture

Architecture, committee round 13 (launch of `m1-code`). Refines the round 12 brief `dev/notes/m1-brief-code-resolution-and-search.md`; where they differ, this comment wins.
- Modules: `mundi/_resolve.py` (`code`) and `mundi/_search.py` (`search`), both private; the integrator exports `code` and `search`. A public module `mundi/search.py` would be shadowed by the exported function `mundi.search`.
- Alias kinds by step. Code step (after upper-casing): ids, ISO alpha-2/alpha-3/numeric, M49 codes, and aliases of kind `former_code`, `iso3166_2_dual`, `alternate_code`, `legacy_0x`. Name step: `casefold(NFC(name))` on `region.name`, then aliases of kind `common_name` and `former_name`, then `name_key` candidates. `successor`, and a `former_code` with several targets, raise `AmbiguousRegion` with the candidates.
- The in-memory name index is keyed on the snapshot: rebuild it when `mundi._select.generation()` changes (after `close()`), never across snapshots.
- Bare names and untyped segments read the spine only (provider `mundi`); typed segments read the provider that owns the system. A test asserts that installing the fixture `dtb` provider changes no untyped answer.
- `former_name` from the spine diff: `m1-spine-diff` adds the 121 former names to the spine in parallel. Test `former_name` resolution with a fixture alias here; the real-spine assertion (`code("Russian Federation/Tjumenskaja oblast'") == "RU-TYU"`, AT-13/AT-36) is added after both branches merge.
- Files: `mundi/_resolve.py`, `mundi/_search.py`, `mundi/errors.py` if a class is missing, tests and fixtures under `tests/`. The `dtb` fixture is built with `mundi_build.writer` from a tiny committed CSV subset under `tests/`, never from the raw IBGE dump.

---
by: Architecture

Architecture, round 13: `m1-code` (2c08bf4, 40f4850, 1611d37) ACCEPTED. Integration tree main + m1-fill + m1-code: check.sh 982 passed, 1 skipped; pandas 2.2.3 981 passed, 1 skipped.
- `successor`: my launch comment repeated the round 8 sentence "`successor` raises AmbiguousRegion"; the spec as revised (REQ-45, AT-31) says successors are informational and `code(<retired id>)` returns the retired id. The implementation follows the spec, which is in force. My comment is void on that point.
- Code-shaped queries (ids and code aliases) read every enabled provider, because a system-tagged id is typed; names and untyped segments read the spine only. Consistent with REQ-41.
- Positions on the implementer's open points: (1) `CONTINENT:`/`M49:` heads followed by a segment fail, literal REQ-38; a segment under a continent has no use case, keep it, the error message must say so. (2) A head with a non-head system raises `UnknownRegion` per REQ-58, also for `SUS:`; `LegacyIdError` stays for id-shaped queries and segments (REQ-43). (3) Empty segments raise `UnknownRegion`; no trimming. (4) A typed segment token is a name only (O18): `Brazil/MUN:5300108` does not resolve; the id `BR-MUN:5300108` is the code route. No second route to the same answer.
- Follow-up after `m1-spine-diff` merges: add the real-spine assertion `code("Russian Federation/Tjumenskaja oblast'") == "RU-TYU"` (AT-13/AT-36).
- Integrator: export `code` and `search` in `mundi/__init__.py`.
Close on merge.
