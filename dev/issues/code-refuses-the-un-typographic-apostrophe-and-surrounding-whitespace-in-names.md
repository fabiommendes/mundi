---
type: issue
status: completed
tags: [m1, api, breaker, spec]
relatedTo: [region-id-grammar-and-spine-data-model]
kind: defect
priority: low
milestone: M2
created: 2026-11-08
creator: Breaker
closed: 2026-12-15
---

# code() refuses the UN typographic apostrophe and surrounding whitespace in names

Found by the Breaker, committee round 14. Severity: low (loud failure, but on the names UN sources actually use). Spec gap, not an implementation bug: the code follows REQ-40 literally.

## Reproduction (ran, main c2ff74c)
Scripts: `/tmp/claude-1000/m1-surface/probe_code.py`, `/tmp/claude-1000/m1-surface/probe_acc.py`.
- `code("Côte d'Ivoire") == "CI"` but `code("Côte d’Ivoire")` (U+2019, the form in UN M49 and the WESP annex) raises `UnknownRegion`. `df.mundi.code` on such a column fails on the first row.
- `code("Brazil ")`, `code(" Brazil")`, `code("Brazil ")`, `code("BR ")` raise `UnknownRegion`. Spreadsheets and PDF transcriptions often carry these.
- `search("Côte d’Ivoire")` finds CI with score 0.55 only.
- Also refused (expected by spec, reported for the REQ-47 common-name list): "Holy See", "Vatican", "Macau", "Burma", "Swaziland", "Ivory Coast", "Korea", "The Netherlands", "St. Lucia".

## Expected (proposal)
REQ-40 step 1 and `name_key` strip leading/trailing whitespace (including NBSP) and map U+2018/U+2019/U+02BC to `'`. This changes the frozen `name_key` table (D7), so it has to be decided before 1.0. Add "Holy See" (the UN M49 short name) and "Macau" as `common_name` aliases (REQ-47).

## Clause
Spec REQ-40, REQ-47; ADR 0010 name matching.

---
by: Coordinator

Decided: normalize as proposed, in the three steps and in `name_key` (ADR 0010, REQ-40), so `search()` benefits too. No pair of spine names may become ambiguous because of it: add a test over the whole spine. "Holy See" becomes a common name if a citable source says so (UN M49 or FCDO). "Macau" only with a citation; otherwise leave it out and say so.

---
by: Coordinator

Done in bc49999. "Holy See" was added from UN M49. "Macau" was left out: no citable source for that spelling was found.
