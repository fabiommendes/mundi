---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Contract between the core and data packages

Source: RFC D4, revision 2 R2/R3/R5, revision 3 S2/S5, revision 4 N5, N6, N10. Breaker findings F3, F4, F5, F6, F13, F14, F15, F17, R14.

Amended in committee round 5 (Breaker B3, B6).

Amended in committee round 7 (Breaker C0007.1, C0007.2, C0007.3).

Amended in committee round 10 (NaN refused, wave 2 finding).

Amended in committee round 11 (D1: NaN under pandas 3; builds compute in numpy float64 and convert through `to_float64`).

## Context

Legacy plugins are discovered through hard imports plus a misspelled entry point group (`mundi_plugin` against `mundi_plugins`). Their builds read the installed database and the wall clock (F4, F15). Population mixes sources without saying so (F5). Fill policies are no-ops (F13). One bad package breaks `import mundi` (F6).

## Options considered

- Python plugin classes executed at import (the legacy approach), or declarative data files read by the core.
- A separate manifest file, or metadata stored inside the data file.

## Decision

- Discovery uses the entry point group `mundi.data`. The value is the import package that contains `data.sqlite`, read with `importlib.resources`. No code from a data package runs inside the user's process. Optional helpers are imported by the user explicitly.
- Every `data.sqlite` describes itself:
  - `_mundi_meta`: `package`, `data_version`, `schema_version`, `built_against`, `built_against_spine`, the edge hash, `inputs` (path, size and sha256 of each committed input, B3; no mtime, which git does not preserve and which would break byte reproducibility across clones, C0007.1), and the build time from `SOURCE_DATE_EPOCH`.
  - `_mundi_columns`: derived from `schema.toml`, with dtype, kind, universe, unit, doc, `fill_policy`, `mixed_source` and `mixed_ref`.
  - `_mundi_sources`: one row per upstream dataset, with `source_id`, publisher, dataset, `revision`, URL, license, `attribution` (the exact text the licence requires), `license_status` (`open`, `attribution-required` or `restricted-risk`), retrieval date and sha256 (C0007.3). Examples: WPP is CC BY 3.0 IGO and `attribution-required`; `wesp` is a transcription of an all-rights-reserved publication and `restricted-risk`; DATASUS states CC BY-ND 3.0 and is `restricted-risk`, the risk recorded by the human's ruling.
  - `_mundi_prov`, `_mundi_namespaces`, `_mundi_relations` (`partition` or `overlay`), `_mundi_refs`, `_mundi_dropped`.
- Provenance per row is mandatory and stored normalized (B6). Each file has `_mundi_prov(prov INTEGER PRIMARY KEY, source_id, ref, method)`, where `ref` is the reference date and `method` is `observed`, `projected`, `estimated` or `derived:<policy>`. Every data row carries one integer `_prov`. Three text columns would push the BR municipal projection from 17.0 to 28.5 MiB; `_prov` keeps it at 17.4 MiB.
  - A column whose rows carry more than one source fails the build unless it declares `mixed_source`; the same goes for more than one reference date and `mixed_ref`.
  - `mundi.provenance(col, regions)` exposes all three columns.
- Allowed dtypes: `Int64`, `Float64`, `string`, `boolean`, `category` (with declared levels), `date`, `wkb`. Counts are `Int64`. Unsigned types, narrow integers and sentinel values are banned (F9). `Float64` values are finite numbers, `inf`/`-inf` or NA; NaN is refused by the codec and the writer, because SQLite stores a bound NaN as NULL and would erase the NA/NaN distinction (verified; committee round 10, wave 2 review). Since pandas 3 turns a computed NaN into NA inside `Float64` before the codec can see it, builds compute in numpy `float64` and convert through `mundi_build.codec.to_float64`, which raises on NaN and takes the NA mask as an explicit argument; a build that converts to `Float64` any other way is not reproducible across pandas majors (committee D1, round 11).
- Builds are hermetic. They read the spine and their dependencies from committed tables at pinned versions, never from an installed database. The reference date is an explicit input, and the banned-api lint forbids clock reads under `build/` (F4, N5).
- Build-time checks are fatal:
  - unique keys;
  - ids inside the provider's own namespaces or known to the spine or a declared dependency;
  - no orphan parents, m2m endpoints or data ids;
  - no cycles in `default`;
  - dtypes and nullability as declared;
  - rows dropped for lack of an id go to `_mundi_dropped`, with a threshold per source;
  - declared invariants, for example every country has a continent (F3) and additivity within one `(_source, _ref)`;
  - `PRAGMA foreign_key_check`.
- Import-time checks are cheap and run once per process: `schema_version` is supported, the spine is recent enough, `_mundi_refs` resolve, and namespaces do not overlap. A failure disables that provider and nothing else. `mundi.providers()` lists the reason, and using any of the provider's columns raises an error with that reason. `import mundi` never fails because of installed data.
- `mundi.verify()` runs the full cross-package scan on demand. `r2 check` runs it on the workspace.
- Versions:
  - The package version is the CalVer of the data release.
  - `schema_version` versions the file format.
  - Each package declares `Requires-Dist: mundi>=X,<Y` and `mundi-spine>=Z`, where `Y` is the next core major. The core never drops support for a data `schema_version` within a major (C0007.2).
- Shared build helpers (source cache, codec, fill policies, validators, writer) live in the workspace package `mundi-build`, which is not published in phase 1. The pipeline leaves the core.

## Consequences

- Every value can answer where it came from and for what date.
- A broken package costs only its own columns.
- Third parties cannot write data packages with supported tooling until `mundi-build` is published, which needs a later decision.
