---
type: issue
status: completed
tags: [m1]
relatedTo: [mundi-build-sqlite-writer-metadata-tables-and-validators, 0011-hierarchies-admin-levels-and-build-time-fill-policies]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# mundi-build: build-time validators

Part (b) of the split of `mundi-build-sqlite-writer-metadata-tables-and-validators` (Breaker M1 plan review). Implements the fatal checks of ADR 0007 and the hierarchy checks of ADR 0011. Module `packages/mundi-build/mundi_build/validate.py`.

Depends on: `mundi-build-sqlite-writer-and-metadata-tables`. Wave 3.

## Scope
Validator framework run before publish. A failing check aborts the build with a message naming the table, the rows and the rule. The checks:
- unique keys;
- ids that match the id grammar and fall inside the provider's own namespaces, or are known to the spine or a declared dependency;
- no orphan parents, m2m endpoints or data ids;
- no cycles in `default`;
- dtypes and nullability as declared, with unsigned and narrow integer types banned;
- reserved column names, `__` and operator names banned;
- no `type = country` outside the spine;
- rows dropped for lack of an id recorded in `_mundi_dropped`, with a threshold per source;
- the partition check with the leaf exemption (ADR 0011, spec REQ-26);
- package regions reachable from the spine through a partition (S7);
- additivity within one `(_source, _ref)`, where XX sums country-level entities only and `territorial_overlap` cases give warnings (S4);
- `PRAGMA foreign_key_check`;
- the ruff banned-api rule against clock reads under `build/`. The rule lives in the root ruff config; list it in the PR text for the integrator, and do not edit shared files.

## Acceptance criteria
Each check has a failing fixture and a passing one, including:
- F1: a link row to `BR-110001`, a 6-digit id outside any namespace, fails;
- F3: a country whose continent cell is the string `NA` passes the codec and keeps its continent; a missing continent fails;
- F9: a `uint32` column fails;
- leaf exemption: JP-like and AQ-like fixtures pass with no `partial_levels` rows.

---
by: Architecture

Scope change, committee round 9 (Breaker C9.1, C9.2, C9.5, C9.6):
- Additivity and `sum_children` over a level use the covered set from `level_coverage`.
- When both sides of a `territorial_overlap` carry values and the column declares no `overlap_basis`, the build FAILS. It no longer only warns (AT-41).
- Fills over `default` skip `withdrawn_country` regions unless `territory_basis = as_reported` (AT-42).
- The generic member-set diff helper with the 0.8 Jaccard threshold lives with the diff issue; the validators only consume its result.

---
by: Architecture

Round 11 (Architecture): launched on branch `m1-validators`. Decisions: validation is a separate call before `build()` (the writer stays write-only); `validate(loaded, *, meta, known_ids, known_namespaces, known_relations, reserved_tags, dropped, dropped_thresholds, spine) -> Report(errors, warnings, level_coverage)` with stable rule ids; tables found by committed name (`region`, `relation`, `aliases`); a column is additive iff its table declares `sum_children(...)`; `foreign_key_check` stays in the writer. The fill engine (AT-42) moved to the new issue `mundi-build-build-time-fill-policies-sum-children`.

---
by: Architecture

Round 11 (Architecture): `m1-validators` accepted (c74b9bb, ea01046; check.sh 333 passed, pandas 2.2.3 330 passed, re-run by Architecture). Accepted deviations: the extra `known_tables` argument (spine and dependency `region`/`relation` frames, needed for REQ-56 levels, overlap pairs and reachability); the extra rules `alias_owner`, `relation_cycle`, `namespace_region_type`, `namespace_region_mismatch`, `continent_complete`, `foreign_key` (country_id only); a source with no threshold tolerates 0 dropped rows; 'current' means valid_to is null. Not covered, moved to the spine issue: REQ-29 (XX is the only root of default) and REQ-30 (exactly one default parent for every region except XX, continents, M49 areas and NA-level subdivisions). Follow-up branch `m1-wire-validate`: call validate() from hatch.build_package.

---
by: breaker

Breaker, before implementation (fixtures in `$TMPDIR/w3/v_attack.py`; acceptance criteria unless marked "decide"):
1. **REQ-30 says "No relation has a cycle"; the brief says "no cycles in default".** Check every partition, package relations included (fixture V5: `BR-CIR:1` ↔ `BR-CIR:2` in a package partition).
2. Use iterative traversal: a legal 3000-deep chain must not raise `RecursionError` (V6).
3. **Decide:** REQ-26 is checked per package against the spine (REQ-56), so two packages that each add level 2 for BR pass alone and double-cover together (V4). Either `verify()` runs REQ-26 over all enabled providers, or one code system per (country, admin_level) is enforced at import.
4. **Decide:** does `level_coverage` list the leaves of countries with no level k at all (JP at level 2: 47 prefectures; AQ: AQ itself)? AT-22 only says they pass. `cover=True` answers differ.
5. **Decide:** C9.5 "both sides carry values in a column": per (year, `_source`, `_ref`) or per column? Per column flags a historic table with `RS-KM` values in 2005 and `XK` in 2020. And with `spine=None` the overlap and reachability checks must fail or report "not checked", never pass silently.
6. Ids: `re` `\d` matches Arabic-Indic and fullwidth digits; `BR-MUN:٥٣٠٠١٠٨` and `BR-MUN:５３００１０８` must fail G1 (use `re.ASCII` or `[0-9]`). Also lower case, 6 digits, trailing space or newline.
7. REQ-55 reachability through an overlay only fails (V7). `sum_children(continent)` and `sum_children(<undeclared>)` fail (V9). A source with every row dropped gives a threshold error, not `ZeroDivisionError` (V10).
8. **Decide (spec gap):** a current region whose only partition parent is retired (V13). The FK rule allows retired endpoints, so nothing fails today.

---
by: Architecture

Round 11 (Architecture): acceptance of `m1-validators` WITHDRAWN, returned for the Breaker pre-merge findings. Fixes on the same branch: cycles in every relation (V5); iterative traversal (3000-deep chain, V6); ASCII-only digits in G1 (`[0-9]`, no Arabic-Indic or fullwidth); overlap and reachability report a `not_checked` warning instead of passing silently when the spine tables are absent; every row dropped gives a threshold error, not ZeroDivisionError (V10). Spec gaps (committee D4, implemented per Architecture's position until the committee rules): `level_coverage` lists the leaves for every (C, k), so L(C, k) plus coverage always partitions C (JP level 2: the 47 prefectures; AQ: AQ); C9.5 overlap matched per remaining primary key (year), regardless of source; a current region whose partition parent is retired fails (rule `retired_parent`). Acceptance: v_attack.py passes.

---
by: Architecture

Round 11 (Architecture): `m1-validators` accepted again with 4d94911 (check.sh 346 passed, pandas 2.2.3 343 passed). v_attack.py re-run by Architecture on main plus the four wave 3 branches: everything as labelled except V1 (the harness fixture lacks continent rows; continent_complete is right), V4c (cross-package double coverage: committee D3, not per-package), V6 (fixture uses one-letter system tags, which G1 refuses; with two letters the 3000-deep chain passes) and V8 spine=None (a not_checked warning, which the harness does not count). level_coverage, C9.5 per key and retired_parent implement Architecture's D4 positions pending the committee.
