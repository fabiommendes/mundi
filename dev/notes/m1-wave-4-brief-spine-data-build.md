---
type: note
status: open
kind: spike
tags: [m1, brief]
relatedTo: [spine-data-build-from-iso-codes-m49-and-continents, region-id-grammar-and-spine-data-model]
created: 2026-11-07
creator: Architecture
---

# M1 wave 4 brief: spine data build

Brief prepared by Architecture in committee round 11 for one `implementer` in a worktree, branch `m1-spine-data`. Written before launch so the Breaker can prepare its attack. Issue: `spine-data-build-from-iso-codes-m49-and-continents` with every comment. Spec: `region-id-grammar-and-spine-data-model` (Tables, REQ-1 to REQ-63, the ATs marked as spine-only). ADRs 0004, 0005, 0006, 0007, 0011, 0012, 0013 (M1 criteria), as amended in round 11.

## What already exists (main)
- `mundi_build`: schema, codec (`to_float64`, `check_string`), sources (`load_sources`, `source_record`, `check_source_row`), writer (`build`, `load_tables`, `SQLITE_NAMES`: `relation`→`region_m2m`, `aliases`→`_mundi_aliases`, `territorial_overlaps`→`_mundi_territorial_overlaps`, `edge_changes`→`_mundi_edge_changes`, `reserved_tags`→`_mundi_reserved_tags`; `spine_version` written for provider `mundi`), validate (rule ids, `known_tables`, `level_coverage`), hatch (`build_package`, `[tool.mundi]`, required excludes, SOURCE_DATE_EPOCH rules from `m1-wire-validate`).
- `packages/mundi-build/tests/fixtures/spine_minimal/` shows the package layout the hook expects.

## Layout and the two steps
1. **Prepare (maintainer step, not run by the hook or by `r2 check`):** `packages/mundi-spine/build/prepare.py` reads the pinned pycountry 26.2.16, the UN M49 table (listed in `build/sources.toml`, fetched through `mundi_build.sources`) and the curated tables, and writes the **generated committed** tables with `codec.write_table`: `region`, `relation`, `aliases`, `edge_changes` (empty in the first release), `level_coverage`, `_prov`. Same inputs give the same bytes. No clock: the reference date and `retrieved` are explicit inputs. pycountry is a maintainer-only dependency (list it for the integrator as an optional extra or a dependency group of `mundi-spine`; never a runtime dependency).
2. **Build (the hatch hook):** reads only `data/` (generated plus shipped curated tables) and builds `data.sqlite`. Hermetic.
- Curated tables that are read by prepare and not shipped (`ids`, `former_codes`, `dual_identities`, `common_names`, `changes`, `admin_level_overrides`, `partial_levels`, `iso_subdivision_types`) live in `packages/mundi-spine/build/curated/` with their `schema.toml`, outside the hook's `schema_dir`/`data_dir`. Shipped curated tables (`admin_levels`, `reserved_tags`, `territorial_overlaps`, `code_systems`, `relations`) live in `data/`.

## Decisions (Architecture)
1. **Derived columns `name_key` and `parent_id`:** the spec says they exist only in `data.sqlite`, but the writer has no derived-column step and adding one means running package code inside the hook. Decision: prepare writes them as generated columns of `region.csv`, and a spine-only validator rule `derived_consistent` checks `name_key == name_key(name)` and `parent_id ==` the `default` parent. 🟡 This changes the spec Tables section (from "derived" to "generated and committed"); the coordinator records it with the round.
2. **`name_key` lives in the core**, `mundi/_text.py` (pure function, REQ-40: NFKD, marks removed, transliteration `ł→l ø→o đ→d æ→ae œ→oe ß→ss þ→th ı→i`, then casefold). Prepare and the validator import it from `mundi`, so build and runtime cannot disagree. The core never imports `mundi_build`.
3. **`edge_hash`** (open since the Breaker's wave 2 comment): hex sha256 of the UTF-8 lines `child\tparent\n` of the current `default` edges, sorted. Prepare computes it; the spine's `[tool.mundi]` cannot carry it, so the hook computes it from the loaded `relation` table when provider is `mundi` (small addition in `hatch.py`, in scope). Packages copy the spine's `edge_hash` from `spine_root`. Nothing checks it at import in M1.
4. **Spine-only validator rules** added to `validate.py`: REQ-29 (`XX` is the only root of `default`), REQ-30 exactly one `default` parent for every region except `XX`, continents, M49 areas and NA-level subdivisions, REQ-48 (`dual_identities` and `territorial_overlaps` agree), REQ-52 overrides against upstream (in prepare, since upstream is only visible there), REQ-61 (every M49 area has an `m49` child), `derived_consistent`.
5. **First release:** no previous release, so the REQ-20 diff is not run (the diff engine is wave 5); `ids.csv` and the append-only tables start here, and `edge_changes` is empty.
6. **Entry point** `mundi.data`: `mundi = "mundi_spine"`; `[tool.mundi] provider = "mundi"`, no `spine_version`; the required excludes. These are shared files (`packages/mundi-spine/pyproject.toml`): put them in one isolated commit for the integrator to cherry-pick, as the hatch branch did.

## Acceptance
- Spine ATs, checked against the built `data.sqlite` (not through `code()`, which is wave 6): AT-7, AT-8, AT-19, AT-22, AT-23, AT-24 (tables part), AT-25, AT-34, AT-37 (spine part), AT-38 (spine part), AT-39, AT-40 (with a fixture upstream), and the REQ-16 former codes.
- Every country has a continent; every continent and M49 area has children; `level_coverage` has `(BE, 2, BE-BRU)` and `(IT, 2, IT-23)` and the JP/AQ rows of round 11 D4.
- Wheel installed size under 25 MiB; two builds byte-identical in one environment.
- `prepare.py` run twice gives identical committed files (test with a tiny fixture upstream; the real run is done once by the implementer and its output committed).
- Breaker scripts to port: `$TMPDIR/bk2/s7.py` (grammar lists, multi-depth types, depth-1 counts 171/49, dual candidates), `$TMPDIR/bk2/r3a.py` (the pycountry 24.6.1 baseline is the diff issue's, not this one).

## Out of scope
The diff engine (`spine-release-diff-...`), `code()` and `search()`, the fill engine, `mundi.verify()`.

---
by: Architecture

Architecture correction (round 12, after the Breaker's brief attack): decisions 1-2 change. name_key is NOT stored: the installed core computes it from name (D7 position: one function, in the core, applied at runtime; a stored key written by an older core would disagree after a core upgrade, since mundi-spine accepts a range of cores). prepare.py does not write name_key; the derived_consistent rule checks only parent_id, which stays a generated committed column of region.csv. Acceptance adds AT-6, AT-10, AT-18, AT-20, REQ-31 and REQ-14, checked on the built file (code()-based parts through the committed alias and region tables, not through code()).

---
by: Architecture

Architecture addition (round 12, from m1-core-reads): (a) children() scans region_m2m because its only index is the primary key (child, parent, relation); add an optional schema.toml key `indexes = [["parent", "relation"]]` read by the writer (CREATE INDEX after the inserts, deterministic names), and declare it on the spine's relation table. (b) add the validator rule column_unique_per_universe (a non-key column name appears once per (provider, universe) across data tables), mirroring the core's import check from m1-core-reads.
