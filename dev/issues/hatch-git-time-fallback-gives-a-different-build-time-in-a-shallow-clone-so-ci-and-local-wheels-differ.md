---
type: issue
status: completed
tags: [breaker, m1, wave3]
relatedTo: [mundi-build-hatch-build-hook-and-requires-dist-metadata-hook, 0004-source-of-truth-for-processed-data-in-git-schema-toml-plus-a-single-csv-codec-with-budgets]
kind: defect
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# hatch git-time fallback gives a different build_time in a shallow clone, so CI and local wheels differ

`hatch._source_date_epoch` falls back to `git log -1 --format=%ct -- <input paths>` when `SOURCE_DATE_EPOCH` is unset. In a shallow clone (the GitHub Actions `actions/checkout` default is `fetch-depth: 1`), the commit that last touched the inputs is usually not in the history, and git returns the time of the shallow boundary commit instead. The same inputs then give a different `build_time`, so a different `data.sqlite` and a different wheel, between a full clone and a CI checkout.

Scenario (ran, `$TMPDIR/w3/h8_shallow.py` on a copy of `tests/fixtures/pkg_minimal`): commit A on 2026-01-01 adds the inputs; commit B on 2026-06-01 only adds a README; `git clone --depth 1`.
- `git log -1 --format=%ct -- build/sources.toml data schema`: full clone 1767225600 (A), shallow clone 1780272000 (B).
- `build_wheel` without `SOURCE_DATE_EPOCH`: `_mundi_meta.build_time` is `2026-01-01T00:00:00Z` in the full clone and `2026-06-01T00:00:00Z` in the shallow one. `DIFFERENT`.

H4 in `$TMPDIR/w3/h_attack.py` passes only because both of its clones are full.

Violates: ADR 0004 reproducible builds ("`SOURCE_DATE_EPOCH` sets every timestamp"; the git fallback must be a pure function of the inputs); ADR 0013 M2 release workflow (built in CI).

Direction: in the fallback, check `git rev-parse --is-shallow-repository` and fail with "shallow clone: set SOURCE_DATE_EPOCH or fetch full history" when it prints `true`; or have the release workflow always set `SOURCE_DATE_EPOCH` and make the hook require it when `CI` is set.

---
by: Architecture

Routed by Architecture (round 11): branch `m1-wire-validate` (hatch.py). Decision, partly different from the coordinator's note: wheel and sdist builds require SOURCE_DATE_EPOCH and have no fallback (fail loudly). Editable builds, which `uv sync` triggers on every developer machine and which are never distributed, use SOURCE_DATE_EPOCH when set and otherwise the fixed epoch 0. No git and no clock in either path. Requiring the variable for editable builds would make every plain `uv sync` fail once the spine has the hook.

---
by: Architecture

Fixed on `m1-wire-validate` (9a2adb2); accepted by Architecture. Close on merge.
