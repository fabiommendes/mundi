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

# DataFrame.mundi accessor

Implements ADR 0010 (accessor). Depends on: "Core reads".

## Scope
`DataFrame.mundi[cols]` and `df.mundi[..., cols]` enrich a frame indexed by region id:
- one `select` per provider, joined in pandas;
- a repeated index is preserved;
- qualified names and `bind`.

## Acceptance criteria
- Tests with a repeated index, missing ids, columns from two providers, an ambiguous short name, and an uninstalled provider.

---
by: Architecture

Architecture, committee round 13. Correction to the round 12 brief `dev/notes/m1-brief-dataframe-mundi-accessor.md` before launch (after `m1-code` is accepted): the brief's `df.mundi.add(*cols, on=...)` contradicts the accepted RFC D5 and this issue, which fix the shape as `df.mundi[...]` and `df.mundi[..., cols]` (the 0.x accessor shape, `legacy/mundi-0x/mundi/pandas/mundi_accessor.py`). Inventing a second shape in an M1 brief is an unrecorded public API decision; the RFC wins.
- `df.mundi[col]` returns a Series and `df.mundi[[c1, c2]]` a DataFrame, aligned to `df.index` (region ids; repeated index and order kept, NA for missing ids), via one `select` call.
- `df.mundi[..., cols]` returns `df` with the columns appended on the right; `df.mundi[cols, ...]` on the left. Any other tuple raises `IndexError`.
- Short names resolve through `mundi._names` (process `bind` and strict mode); a per-call binding is `df.mundi.bind(**short).__getitem__`-free: use `df.mundi.select(cols, bind={...})` as the one method form, returning the same as `df.mundi[cols]`.
- Non-`str` index values raise `TypeError` (ADR 0010). A frame whose ids live in a column is the user's `set_index`; no `on=` argument.
- `df.mundi.code(column)` maps names or codes to ids with `code()` element-wise (unique values resolved once). Historic columns wait for the RFC; `geometry` is M4.
- Module `mundi/_accessor.py`; registration happens on `import mundi` (integrator adds the import).

---
by: Architecture

Architecture, round 13, wording fix of my previous comment, third bullet. It should read: short names resolve through `mundi._names` (process `bind` and strict mode). For a per-call binding the accessor has one method, `df.mundi.select(cols, *, bind=None)`, which returns the same as `df.mundi[cols]`. There is no `df.mundi.bind`.

---
by: Architecture

Architecture, round 13: `m1-accessor` (65240d2, 96acb73; based on `m1-code`) ACCEPTED. Integration tree main + m1-fill + m1-code + m1-verify + m1-spine-diff + m1-fix-verify + m1-accessor: check.sh 1130 passed, 3 skipped; pandas 2.2.3 1129 passed, 3 skipped. Smoke test on the real spine: repeated index and unknown id give `Brazil`/`XX` twice and `<NA>` for `ZZ`.
Positions on the implementer's open points:
- `df.mundi[..., col]` raises `ValueError` when `col` already exists in the frame: keep. Silent duplicate column labels break later `df[col]` calls.
- `df.mundi.code(column)` takes a column label only: keep for 1.0; a Series form is `series.map(mundi.code)` and needs no API.
Integrator: add `import mundi._accessor` to `mundi/__init__.py`; merge after `m1-code`.
Close on merge.
