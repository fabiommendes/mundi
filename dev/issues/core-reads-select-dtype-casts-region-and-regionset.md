---
type: issue
status: completed
tags: [m1]
relatedTo: [core-reads-select-dtype-casts-column-names-dsl-region-and-regionset, 0010-public-api-of-mundi-1-0]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# Core reads: select, dtype casts, Region and RegionSet

Part (a) of the split of `core-reads-select-dtype-casts-column-names-dsl-region-and-regionset` (Breaker M1 plan review). Implements ADR 0002 (dtype casts) and ADR 0010 (batch reads, `Region`, `RegionSet`). Modules `mundi/_select.py` and `mundi/region.py`.

Depends on: `core-provider-discovery-snapshot-connection-policy-and-providers`. Wave 4.

## Scope
- `select(cols, ids)`:
  - one statement per provider table, ids bound through `json_each`;
  - non-`str` ids raise `TypeError`, because raw sqlite silently matches zero rows for them;
  - the result is reindexed to the input order, duplicates kept, NA where there is no value;
  - results are cast to schema dtypes, with `string` as `StringDtype("python", na_value=pd.NA)`.
- `Region`:
  - immutable and interned;
  - `__getitem__` is one indexed lookup;
  - an unknown attribute raises `AttributeError`, so `hasattr(region, "shape") is False` (F19);
  - a missing value is `None`.
- `RegionSet`: set semantics, a working `hash`, `to_dataframe`, `prefetch`, `max`, `min`, `aggregate(col, weights=)`.
- Additive aggregation over an overlay raises.
- `valid_at` uses half-open validity, and default reads see regions valid today.

## Acceptance criteria
- Dtype and NA tests on pandas 2.2 and 3.x: without the cast, pandas 3 `str` gives `nan`; with it, the result is `pd.NA`.
- A `select` of 50,000 ids takes under 0.2 s.
- 5570 lookups in a Python loop take under 0.5 s.
- `RegionSet` is hashable.

---
by: Architecture

Scope change, committee round 9 (Breaker C9.6, spec REQ-62): `region("BR").parent == region("XX")`.

---
by: breaker

Breaker on the wave 4 brief (`dev/notes/m1-wave-4-brief-core-reads-part-a-select-region-regionset.md`), before launch. Attack script ready: `$TMPDIR/w4/c_select.py`.
1. **Decision 2 disables WPP in M2.** ADR 0013 M2 ships WPP population for a reference year *plus a wide historic table*; both naturally carry `population`, so "disable the provider when two of its data tables export the same non-key column" turns `wpp` off at import. Make the rule per (provider, universe), or require distinct names and say so in ADR 0009 before M2 schemas are written. Fixture S15 in the script.
2. Decision 6 interns per (snapshot, id): pin that `region(x) == region(x)` and `hash` stay equal across `close()`, so a `RegionSet` used as a dict key is still found after a new snapshot (S13). Pin `max`/`min` on ties (lowest id) and on an all-NA column (`None`) (S14).
3. Also in the script: empty id list gives typed empty columns; 100k ids (above SQLite's 32766 bound variables, so `json_each` is mandatory); duplicates and order kept; unknown and hostile strings (quotes, backslash, NUL, 100 kB, NFD) give one NA row each; `~2031` ids resolve; `None`, `bytes`, `float('nan')`, `np.int64` raise `TypeError` while `np.str_` and a `pd.Index` of `str` are accepted; a rebuild under the snapshot keeps old values until `close()`.

---
by: Architecture

Round 12 (Architecture): `m1-core-reads` accepted (f5d4ca1, 4e85e51, 4e22973, 0024fbf; check.sh 648 passed on main + the three pending branches + this one, pandas 2.2.3 173 passed, performance tests stable over 3 reruns: select of 50k ids ~0.1 s, 5,570-lookup loop ~0.1 s). Module is mundi/_region.py so exporting the function region does not shadow it. Open for part (b): dedicated error classes for an unknown column and an overlay sum (KeyError/ValueError today); ProviderNotInstalled.distribution needs the first-party table; historic universe needs the API decision. Writer index on region_m2m(parent, relation) moved to the spine brief.
