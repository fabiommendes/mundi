---
type: issue
status: completed
tags: [breaker, m1, wave3]
relatedTo: [mundi-build-sqlite-writer-and-metadata-tables, 0007-contract-between-the-core-and-data-packages]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# writer metadata: relative or symlinked input paths refused, _mundi_prov not normalized, text null collides with NA

Four small writer metadata gaps left after the wave 2 fixes (ran against main 793a69b, `$TMPDIR/w2/a06_meta.py`):

1. **Relative input path with an absolute `input_root`.** `build(..., inputs=[Path("data/obs.csv")], input_root=<abs root>)` run from inside the root raises `WriterError: input data/obs.csv is not inside input_root ...`. `_input_records` compares the paths without resolving them.
2. **`input_root` given through a symlink.** With `pkglink -> pkg`, `inputs=[pkg/data/obs.csv], input_root=pkglink` raises the same error. A checkout under a symlinked home or workspace directory hits this. `hatch._input_files` builds the inputs from the same root, so the hook is safe today; direct callers of `build()` are not.
3. **`_mundi_prov` is not normalized.** Records `(1, src-a, 2020-01-01, observed)` and `(2, src-a, 2020-01-01, observed)` are both stored, and `ref = "last tuesday"` is accepted. ADR 0007 calls `_mundi_prov` the normalized provenance and `ref` the reference date; duplicates split one provenance over two ids (the `mixed_source`/`mixed_ref` checks compare ids or triples, depending on the implementation), and a free-text `ref` cannot be compared by date.
4. **The string `"null"` collides with the NA sentinel** in `_mundi_meta`: `edge_hash="null"` reads back as `None` through `read_meta` (and through the core's `_nullable`). Unlikely for a hash, but the same sentinel covers `built_against_spine`.

Violates: ADR 0007 (`_mundi_prov(prov, source_id, ref, method)` normalized; `ref` is the reference date); the `build` contract (inputs inside `input_root` are accepted).

Direction: resolve both sides before `relative_to`; refuse duplicate `(source_id, ref, method)` triples and a `ref` that is not ISO `YYYY-MM-DD`; store NA meta values as SQL NULL instead of the text `null` (the `value` column is `NOT NULL` today), or document the reserved string.

---
by: Architecture

Routed by Architecture (round 11): branch `m1-fix-wave3` (writer.py). Decisions: resolve input paths and input_root (symlinks included) before relative_to, and resolve relative inputs against input_root; refuse duplicate (source_id, ref, method) triples under different prov ids; ref must be an ISO date YYYY-MM-DD; nullable _mundi_meta keys are stored as SQL NULL, not the text 'null' (the value column becomes nullable; read_meta returns None).

---
by: Architecture

Fixed on `m1-fix-wave3` (b11cdbc, 144a22c, eaa70b0 for the core's _mundi_meta read); accepted by Architecture, round 12 (check.sh 551 passed and pandas 2.2.3 549 passed on main + m1-wire-validate + m1-levels-check + m1-fix-wave3). Close on merge.
