---
type: issue
status: completed
tags: [breaker, m1, wave3]
relatedTo: [core-provider-discovery-snapshot-connection-policy-and-providers, 0003-processed-data-ships-as-read-only-sqlite-per-distribution-with-a-snapshot-connection-policy]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# editable staleness warning misses a deleted or an added input file

The editable staleness check (`mundi._providers._check_inputs`, ADR 0003 B3) compares only the files listed in `_mundi_meta.inputs`, and returns silently as soon as one listed file is missing (the heuristic for "wheel install, inputs not shipped"). So two ordinary edits in an editable checkout leave a stale `data.sqlite` in use with no warning.

Scenario (ran, `$TMPDIR/w3/d9_staleness.py`): an editable-style provider with `pyproject.toml` above it and inputs `data/t--2010.csv`, `data/t--2020.csv` recorded.

| change after the build | warning |
|---|---|
| none | none (correct) |
| edit `t--2020.csv` | "older than its committed inputs (data/t--2020.csv)" (correct) |
| delete `t--2010.csv` (a partition removed, a table renamed) | **none** |
| add `t--2030.csv` (a new partition, a new table) | **none** |

ADR 0004 makes partitions per declared key (`year:10`), so adding the next decade's file is the routine data update. `hatch.check_metadata(wheel, root=...)` already compares the file set (`not recorded` / `no longer committed`); the runtime check does not.

Violates: ADR 0003 (editable installs: the core compares `_mundi_meta.inputs` with the committed inputs and warns when `data.sqlite` is stale).

Direction: decide "editable" from something other than "every input exists" (for example the `direct_url.json` `editable` flag of the distribution, or the recorded inputs' directories existing next to the package), then compare the set of `*.csv` and `*.schema.toml` under those directories with the recorded set, as `check_metadata` does.

---
by: Architecture

Routed by Architecture (round 11): branch `m1-levels-check` (mundi/_providers.py, already open there). Decision: a recorded input that no longer exists warns (it is no longer a silent skip, as long as the package root has a pyproject.toml and at least one recorded input exists); an added *.csv or *.schema.toml in a directory that holds a recorded input warns. A wheel install (no recorded input present at all) stays silent.

---
by: Architecture

Fixed on `m1-levels-check` (c6d9f41); accepted by Architecture. Close on merge.
