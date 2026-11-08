---
type: note
status: open
kind: spike
tags: [m1, brief]
relatedTo: [core-reads-select-dtype-casts-region-and-regionset, 0010-public-api-of-mundi-1-0]
created: 2026-11-07
creator: Architecture
---

# M1 wave 4 brief: core reads part a (select, Region, RegionSet)

Brief prepared by Architecture in committee round 11 for one `implementer` in a worktree, branch `m1-core-reads`. Written before launch so the Breaker can prepare its attack. Issue: `core-reads-select-dtype-casts-region-and-regionset` with every comment. ADRs 0002 (dtype casts), 0003 (snapshot), 0009 (qualified names), 0010 (API), 0011 (overlays). Runs in parallel with the spine data build: tests use fixture providers only.

## What already exists (main)
`mundi/_providers.py` (`query(provider, sql, params)`, `providers()`, snapshot, `SPINE_PROVIDER = "mundi"`), `mundi/errors.py`, `tests/fixtures/providers.py` (`make_provider`, `make_spine`; extend, never refactor), `_mundi_columns` in every file (table_name, column_name, dtype, nullable, kind, universe, levels, ...).

## Scope
Modules `mundi/_select.py`, `mundi/region.py`, plus small additions to `tests/fixtures/providers.py`.

## Decisions (Architecture)
1. **Column references in part (a):** `select` takes qualified names `provider.column` only, plus the spine identity columns by their bare reserved names (`name`, `type`, `subtype`, `country_id`, `admin_level`, `short_code`, `long_code`, `numeric_code`, `valid_from`, `valid_to`, `parent_id`; ADR 0009 reserves them, so they are unambiguous). Short names, `bind` and the DSL are part (b) (wave 5). Put the resolution behind one internal function, `_resolve(cols) -> list[ColumnRef(provider, sqlite_table, column, dtype, universe, levels)]`, read from `_mundi_columns`, so part (b) replaces only that function.
2. **Column names must be unique within a provider** for `provider.column` to mean one thing. The writer does not check it today. Add a check to discovery (disable the provider when two of its data tables export the same non-key column) and list a validator rule for the integrator. Key columns (`id`, `year`) are excluded.
3. **Universes:** `region` columns only in part (a). A `historic` column raises `NotImplementedError` naming the column and pointing to the M2 API issue; `select` over historic data needs an API decision on the year argument that ADR 0010 does not make.
4. **`select(cols, ids)`:** `ids` is a sequence of `str` (anything else raises `TypeError`, including numpy strings? no: accept `str` subclasses, refuse everything else); one statement per (provider, table) with ids bound through `json_each`; result reindexed to the input order, duplicates kept, NA for missing; casts from `_mundi_columns` (`string` as `StringDtype("python", na_value=pd.NA)` via a core copy of the dtype rule, `category` with declared levels, `date` as `datetime64[s]`, `boolean`, `Int64`, `Float64`). The core never imports `mundi_build`; duplicate the 15-line dtype map with a test that compares it with `mundi_build.schema` (tests may import both).
5. **Validity:** default reads see regions valid at today's date (the core may read the clock; the ban is on build code); `valid_at=` takes a `date` and uses half-open validity `valid_from <= R < valid_to`.
6. **`Region`:** immutable, interned per (snapshot, id) in a weak-value dict; attributes are the identity columns above plus `id`; `region[col]` is one indexed lookup through `select`; unknown attribute raises `AttributeError` (`hasattr(r, "shape") is False`, F19); a missing value is `None`; `.parent` is the `default` parent (`region("BR").parent.id == "XX"`, REQ-62); `children(relation="default") -> RegionSet`.
7. **`RegionSet`:** an immutable set of ids with set operations, `__hash__`, `__len__`, `__iter__` yielding `Region` in id order; `to_dataframe(cols)` (index = id); `prefetch(cols)` caches values for loops; `max(col)`, `min(col)` return `Region`; `aggregate(col, weights=None)`. A `RegionSet` built from `children(relation=r)` remembers `r`; a sum aggregation (weights None) raises when `r` is an overlay (ADR 0011, REQ-33). A weighted mean is allowed over an overlay.
8. **`mundi.region(id)` and `mundi.regions(ids=...)`** in part (a) accept ids only; names and paths are `code()` (wave 6). Exports go to the integrator.

## Acceptance
- Dtype and NA tests on pandas 2.2.3 and 3.x (`str` column with a missing value gives `pd.NA`, never `nan`).
- `select` of 50,000 ids under 0.2 s; 5,570 `region(id)["prov.col"]` lookups in a loop under 0.5 s (port `$TMPDIR/bk/p4.py`); `json_each` with 50k ids (`$TMPDIR/bk2/r3b.py`), int ids raise `TypeError`.
- `RegionSet` hashable and usable as a dict key; overlay sum raises; weighted mean over an overlay works.
- `region("BR").parent.id == "XX"` with a fixture spine.
- F19 `hasattr`, and F6 duplicate column within one provider disables it at import.

## Out of scope
Short names, `bind`, DSL, `regions()` filters, the ATTACH-limit error (part b); `code()` and paths (wave 6); historic universe (M2 API decision).

---
by: Architecture

Architecture correction (round 12): decision 2 changes. Column names are unique per (provider, universe), not per provider (D8 position): wpp in M2 has a current region-universe table and a historic table that both carry population. Discovery disables a provider only when two of its tables in the same universe export the same non-key column. provider.column resolves to the region-universe column in part (a); historic still raises NotImplementedError.
