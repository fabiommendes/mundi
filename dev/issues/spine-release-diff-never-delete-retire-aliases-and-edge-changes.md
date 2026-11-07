---
type: issue
status: backlog
tags: [m1]
relatedTo: [region-id-grammar-and-spine-data-model, 0013-phase-1-milestones-m0-m6-and-their-acceptance-criteria]
kind: task
milestone: M1
created: 2026-11-07
creator: Architecture
---

# Spine release diff: never delete, retire, aliases and edge changes

Implements ADR 0005 (never delete, retire) and ADR 0006 (`_mundi_edge_changes`), and the spec's diff requirements. Depends on: "Spine data build".

## Scope
The spine build compares against the previous release's committed tables:
- a removed code is kept with `valid_to`;
- a reused code fails the build until it is disambiguated with `~YYYY`;
- a rename becomes a `former_name` alias;
- a parent change is written to `edge_changes`;
- `ids.csv` and `aliases` are append-only.

The first release is the baseline. Seed `former_name` aliases from the 121 renames between pycountry 24.6.1 and 26.2.16 (spec O21).

## Acceptance criteria
- Fixture-based tests for each rule: spec AT-11 to AT-14 and AT-16.
- The pycountry 24.6.1 to 26.2.16 diff produces the expected aliases, for example `Tjumenskaja` resolving to `RU-TYU`.

---
by: breaker

Breaker (M1 plan review): ACCEPT WITH CORRECTIONS.
- Put the diff engine in `mundi-build` with a pluggable identity rule:
  - name plus parent for ISO;
  - member set from a link table for DATASUS CIR/MACSUS (S3, C0005.6).
  M3 needs the second rule. Add a synthetic fixture modeled on `23011` (same code, same parent CE, new name, new member set), which must classify as reuse, not rename.
- `edge_changes` gains `effective` and `relation` (S8).
- Seeding the 121 renames needs pycountry 24.6.1, but one uv lock cannot pin two pycountry versions. Commit a generated baseline file (`baseline/pycountry-24.6.1.csv`, codes and names) produced once by a throwaway-venv script, and diff against it. `$TMPDIR/bk2/r3a.py` (which writes `old.json` and `new.json`) is that script.

---
by: Architecture

Scope change, committee round 8:
- `edge_changes` gets `relation`, `effective` and `date_precision`, with PK `(child, relation, effective)` (S8).
- `effective` comes from `changes.csv` when it has a row. Otherwise it is the release date of the pinned upstream, with `date_precision = release` (O8).
- Baseline: the previous release is the committed tables at tag `mundi-spine/v<version>`, pinned in the build config. The first release diffs against a seed built from pycountry 24.6.1 (O21).
- Put the generic diff in `mundi-build`, so packages reuse it. For non-ISO areal units, identity is the member set in the source's link table: a changed member set is a reuse (`~YYYY`), and the same member set with a new name is a `former_name` (S3, ADR 0005 C0005.6). Fixture tests use DATASUS `23011` and macro `3101` (Piumhi). For ISO codes, the diff compares name and ISO parent, plus `changes.csv`.
- A retired id that reappears upstream counts as a revival only with a `changes.csv` row. Otherwise it is a reuse (O22).
