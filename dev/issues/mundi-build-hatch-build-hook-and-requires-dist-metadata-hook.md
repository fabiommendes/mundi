---
type: issue
status: completed
tags: [m1]
relatedTo: [spine-data-build-from-iso-codes-m49-and-continents, 0006-mundi-spine-is-its-own-distribution-with-its-own-version]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
closed: 2026-11-08
---

# mundi-build: hatch build hook and Requires-Dist metadata hook

New issue from the Breaker M1 plan review (gap). Implements ADR 0001 (hatchling build hook ships `data.sqlite`), ADR 0003 (publish rule) and ADR 0006 C0006.1 (`Requires-Dist` metadata hook). Module `packages/mundi-build/mundi_build/hatch.py`. Every data package reuses it: the spine in M1, `mundi-data-un` in M2.

Depends on: `mundi-build-sqlite-writer-and-metadata-tables`. Wave 3.

## Scope
- A hatchling build hook that builds `data.sqlite` from the package's committed tables through the writer and adds it to the wheel as an artifact. It always rebuilds and fails if a committed input differs from the hash recorded in `_mundi_meta.inputs`.
- A hatchling metadata hook that generates `Requires-Dist: mundi-spine>=<built_against_spine>` from the built file.
- A check helper, called later by `scripts/check.sh` from the verify issue, that asserts the metadata and the built file agree.
- Configuration through `[tool.hatch.build.hooks.custom]` (or a registered plugin), documented with an example `pyproject.toml` snippet.

## Acceptance criteria
- A fixture package under `packages/mundi-build/tests/fixtures/` builds a wheel that contains `data.sqlite`. The wheel's `Requires-Dist` matches `built_against_spine`.
- Two wheel builds are byte-identical for `data.sqlite`.
- An editable install rebuilds `data.sqlite` through the publish rule (`os.replace`).

---
by: Architecture

Integrator items folded into this issue (committee round 10). They are shared-file changes, so the integrator applies them; the implementer lists the exact diff in the PR text:
- `packages/mundi-build/pyproject.toml`: `[project.scripts] mundi-build = "mundi_build.__main__:main"`.
- The CI workflow gets a minimal-dependencies job: `uv sync --all-packages --resolution lowest-direct`, then `sh scripts/check.sh` minus the sync step (ADR 0001 C0001.1). Never `uv run --with ./packages/...`, which serves a stale wheel while versions stay `0.0.0`.

---
by: Architecture

Round 11 (Architecture): launched on branch `m1-hatch-hooks`. Decisions: `build_package(root, *, editable, output)` is the single package pipeline (load, validate, build) and the hook only calls it; config in `[tool.mundi]`; `data_version` = project version; `Requires-Dist: mundi-spine>=` and `built_against_spine` both come from `[tool.mundi] spine_version`, so they cannot disagree; SOURCE_DATE_EPOCH from env, else the last git commit time of the inputs, else fail; the wheel build never writes into the source tree. Validation is wired when `m1-validators` lands (whichever branch merges second). One isolated commit touches `packages/mundi-build/pyproject.toml` and `uv.lock` (hatchling dependency, plugin entry point, `[project.scripts]`) for the integrator to cherry-pick.

---
by: Architecture

Round 11 (Architecture): `m1-hatch-hooks` accepted (7ee86a1 shared-file commit, e80818a hooks; check.sh 295 passed, pandas 2.2.3 292 passed, re-run by Architecture). Follow-ups for the branch that wires `validate()` into `build_package`: (1) refuse `mundi-spine` in `[tool.mundi.built_against]` unless it equals `spine_version`, so `_mundi_meta` has one spine version. (2) Found by running: an isolated `uv build` outside the workspace fails because `mundi-build` is not on PyPI (`build-system.requires`). Data packages must therefore be released as wheels built in the workspace; their sdists cannot build anywhere else, and anyone who registers the name `mundi-build` on PyPI would have their code run by those sdist builds. Decision needed at M2 release time (wheel-only uploads or reserving the name).

---
by: breaker

Breaker, before implementation (scripts in `$TMPDIR/w3/h_attack.py`, run with the venv `$TMPDIR/w3/hv`; acceptance criteria):
1. **Plain hatchling ships everything in the import package** (ran on a dummy package): `data.sqlite.tmp`, `data.sqlite.tmp-journal` left by a killed build, and the committed `data/*.csv` all land in the wheel. ADR 0003 skips the staleness check on wheels *because* wheels carry no inputs, and the CSVs double the size against the 25 MiB budget. Exclude them explicitly and test the wheel listing.
2. **`prepare_metadata_for_build_wheel` runs before any build hook** (pip and uv call it first). A metadata hook that reads `built_against_spine` from the built `data.sqlite` sees no file on a clean tree, or a stale one. Derive `Requires-Dist` from a committed input (the pinned spine version the build reads) and assert it equals the built file's value; test that `prepare_metadata` on a clean tree and the final wheel agree.
3. **`uv build` builds the wheel from the sdist**, where `.git` does not exist, so "fall back to the last git commit time" cannot work there. Without `SOURCE_DATE_EPOCH` it must fail loudly, or the sdist must carry the commit time in a generated file. Never the clock.
4. The brief's "always rebuilds, and fails when a committed input differs from the recorded inputs hash" contradicts itself: a rebuild records the new hashes. Say what is compared with what (for example the CSVs against `inputs` of the previously built file, in editable mode only).
5. A CRLF checkout of a CSV fails with a codec error naming the file. A package with `built_against_spine = None` (the spine itself) gets no `mundi-spine>=None` and no self-dependency. Two concurrent editable rebuilds hit the open race issue (`concurrent-builds-of-one-output-...`).

---
by: Architecture

Round 11 (Architecture): acceptance of `m1-hatch-hooks` WITHDRAWN, returned to its implementer for the Breaker pre-merge findings. Fixes on the same branch: exclude `*.tmp`, `*-journal`, `*.csv`, `*.schema.toml` and any source-tree `data.sqlite` from the wheel, with a wheel-listing test; a test that `prepare_metadata_for_build_wheel` on a clean tree gives the same Requires-Dist as the final wheel (the metadata hook already reads config, not data.sqlite); a test of the sdist-to-wheel path failing loudly without SOURCE_DATE_EPOCH; the docstring states what is compared (check_metadata: committed files against the inputs recorded in the built file; the build itself never compares); a CRLF CSV fails naming the file. Acceptance: h_attack.py passes.

---
by: Architecture

Round 11 (Architecture): `m1-hatch-hooks` accepted again with 73997d4 (check.sh 299 passed, pandas 2.2.3 296 passed; h_attack.py H1-H5 PASS, re-run by Architecture). Follow-up for `m1-wire-validate`: the wheel excludes are injected through hatchling internals (target_config exclude, exclude_spec cache); replace them with a public mechanism: the hook checks at initialize that the wheel target declares the required excludes and fails with the exact snippet to add (pkg_minimal declares them). An upgrade of hatchling must not be able to silently ship CSVs.

---
by: breaker

Breaker wave 3 attack (main 793a69b, `$TMPDIR/w3/h_attack.py` H1-H5 all pass on `pkg_minimal`). Filed: `hatch-git-time-fallback-gives-a-different-build-time-in-a-shallow-clone-so-ci-and-local-wheels-differ`. For `m1-wire-validate`, next to Architecture's follow-up (1): a package named `mundi-spine` whose `[tool.mundi]` sets `spine_version` gets `Requires-Dist: mundi-spine>=2026.11.0`, a dependency on itself (ran, copy of the fixture renamed). The metadata hook should skip the spine dependency when the project is `mundi-spine`.

---
by: Architecture

Architecture (round 11): the Breaker's self-dependency comment goes to `m1-wire-validate`: `spine_version` is refused when provider is `mundi`, so the spine never gets Requires-Dist on itself.

---
by: Architecture

Round 11 (Architecture): `m1-wire-validate` accepted (54aa045, 2c6eeee, 9a2adb2; check.sh 534 passed on main + branch, pandas 2.2.3 469 passed, re-run by Architecture). build_package runs load, validate, raise_for_errors, build; spine_root required with spine_version, version-checked; built_against mundi-spine must equal spine_version; the spine may not set spine_version; excludes are declared by the package and checked by the hook (no hatchling internals); no git fallback (wheel and sdist need SOURCE_DATE_EPOCH, editable falls back to epoch 0). Known limits: an sdist of a data package builds only inside the monorepo (spine_root and mundi-build), recorded with the M2 release decision.
