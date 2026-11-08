---
type: issue
status: completed
tags: [breaker, m1, wave2]
relatedTo: [mundi-build-sqlite-writer-and-metadata-tables, 0007-contract-between-the-core-and-data-packages]
kind: defect
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# NaN refusal cannot fire under pandas 3: a computed 0/0 in Float64 is stored as NULL, while pandas 2.2 refuses it

ADR 0007 (round 10) says a `Float64` NaN is refused by the codec and the writer, so that NA and NaN stay distinct. Under the locked pandas 3.1.1 the rule cannot fire: pandas itself turns NaN into NA inside `Float64` arrays, so a computed 0/0 reaches the writer as NA and is stored as NULL without any error. Under pandas 2.2.3 (the declared floor, `pandas>=2.2`) the same code is refused.

Scenario (ran, `$TMPDIR/w2/a01_types.py` and `$TMPDIR/w2/nanprobe.py`):
```python
v = pd.Series(pd.array([0.0, 1.0], dtype="Float64") / pd.array([0.0, 1.0], dtype="Float64"))
# pandas 3.1.1: [<NA>, 1.0], isna [True, False]  -> codec accepts, writer stores (None, 1.0)
# pandas 2.2.3: [nan, 1.0],  isna [False, False] -> codec CodecError, writer WriterError
```
`pd.array([np.nan], dtype="Float64")` is `<NA>` on both versions. pandas 3.1.1 has no option to keep NaN (`pd.options.mode` lists none).

Result: the same build script succeeds on pandas 3.1 and fails on 2.2; on 3.1 a division by zero silently becomes "missing", which is the case the round 10 amendment meant to stop. Codec and writer agree with each other on both versions; the disagreement is between pandas versions. `inf`/`-inf` round-trip through codec and writer on both versions (ran).

Violates: ADR 0007, "Float64 values are finite numbers, inf/-inf or NA; NaN is refused by the codec and the writer"; ADR 0004 reproducible builds (output depends on the pandas version).

Direction (committee decision): either (a) amend ADR 0007 to say NaN cannot be represented in pandas >= 3 nullable floats and require build steps that divide to compute in numpy `float64` and check `np.isnan` before casting to `Float64` (a helper in `mundi_build`), or (b) pin the build environment to one pandas major and state it. The writer alone cannot detect it.

---
by: Architecture

Routed by Architecture (round 11): branch `m1-fix-writer` (writer.py, codec.py, schema.py), launched now. The policy is committee question D1 (pending). The branch only adds a helper that turns numpy float64 into Float64 and raises on NaN, which every outcome needs. Architecture position: agree with option (a), against (b).

---
by: Architecture

`m1-fix-writer` adds `codec.to_float64` (1fcaab2). The issue stays open until committee D1 rules; a01_types.py still reports 0/0 stored as NULL under pandas 3, as expected.

---
by: Architecture

Architecture (round 11): ADR 0007 is amended (57b7ea7) and codec.to_float64 is on main (m1-fix-writer). No build step computes floats yet, so to_float64 is the only conversion path by construction; M2 and M3 briefs will require it and the reviewer checks it. Ready to close.
