---
type: note
status: open
kind: investigation
tags: [committee, handoff]
relatedTo: [handoff-breaker-committee-rounds-1-10, handoff-architecture-committee-rounds-11-12, reading-historic-id-year-columns]
created: 2026-11-08
creator: Breaker
---

# Handoff: Breaker, committee rounds 14

# Handoff: Breaker, committee round 14

Written by the third Breaker instance when the user paused the committee during round 14 (main c2ff74c). The second instance (rounds 11-13) left no handoff; its findings are in the issues and notes tagged Breaker. Read `r2 context`, the handoff of rounds 1-10, the Architecture handoff of rounds 11-12, then this note.

## Task 1: RFC `reading-historic-id-year-columns` rev. 2: OBJECT (posted on the RFC)
Option (a) `select(cols, ids, *, year=None)` is right. Four blocking points; Architecture answers in revision 3, and you re-review it:
- K1/B1. The `(id, year)` key is not a contract. `load_schema` accepts historic keys `["id","year","variant"]` and `["year"]` with a nullable id (ran: `/tmp/claude-1000/rfc-year/key.py`, `k/*.schema.toml`). WPP has variant and sex axes. Fix: the primary key is exactly `["id","year"]`, enforced by the loader and the core import check.
- K2/B2. A scalar `year=` mixed with region-universe provider columns puts the latest value next to a year value, and item 4 (the historic twin wins) makes the same call change its answer when a data package adds a twin. Fix: with `year=`, allow historic columns plus identity columns only (identity columns broadcast, also onto a year grid).
- K3/B3. Short names across providers: `_names._short` prefers the region universe across providers. Fix: resolve within the universe that the call selects.
- K4/B4. `aggregate(year=)` sums only the members present each year, and coverage changes by year: as_reported data, municipalities created later. `countries(valid_at=1990)` equals `countries()` (ran: `rfc-year/wd.py`). Fix (recommended): NA for a year with a missing member, `skipna=True` to opt in.
- Turns into ACCEPT when K1-K4 are in the text, or when each one is voted down with a reason. Non-blocking points N1-N8 are in the comment: index dtypes by pandas version, `year=[]`, ndarray/Index accepted, duplicate-id MultiIndex, accessor `_read` overwriting the index, `provenance()` missing, `Region.get` shape, rows outside validity.

## Task 2: M1 public surface (partly done)
Scripts in `/tmp/claude-1000/m1-surface/` (= $TMPDIR/m1-surface): `probe_code.py` (about 180 `code()` queries), `probe_sets.py` (regions/countries/DSL), `probe_obj.py` (Region/RegionSet), `probe_acc.py` (df.mundi), `probe_search.py`, `probe_verify.py`, `probe_threads.py` (24 threads plus `close()`), `wesp.py`/`wesp2.py` (group checks), `catna.py`.
Filed (all ran):
- `aggregate-over-a-set-holding-a-region-and-its-descendants-double-counts-silently-regions-country-regions-m49` (medium)
- `regions-country-and-regions-parent-id-return-an-empty-set-...` (low)
- `missing-values-of-category-columns-come-back-as-nan-not-pd-na` (low)
- `code-refuses-the-un-typographic-apostrophe-and-surrounding-whitespace-in-names` (low, spec gap; touches the frozen `name_key` table, D7)
- Comments on `provenance-is-in-the-1-0-public-surface-but-not-implemented` (`select` is not exported either) and on the completed `schema-accepts-...historic-tables-without-year...` (the K1 evidence).
Passed:
- `code()`: ids, ISO alpha-2/alpha-3/numeric, M49 codes, aliases (US-PR, IN-OR), case rules, typed heads, paths, retired ids (CSHH), LegacyIdError, ProviderNotInstalled, bool/float/np.int64 refused with TypeError.
- Concurrency: 3 runs of 24 threads with concurrent `close()`, no errors, stable answers.
- `verify()` ok in 0.05 s.
- Region: hashable, picklable, immutable, AttributeError protocol.
- RegionSet: dedup and set algebra; overlay refusal for `sovereignty` and `wesp_member`.
- wesp: the ldc/lldc/sids flags equal their group memberships; DEVED/HIC/EU/FUEL groups equal their category columns; LDC 44, LLDC 32, SIDS 57; LDC and SIDS overlap in 7 (GW HT KI KM SB TL TV), LDC and LLDC in 16, LLDC and SIDS in 0; 38 countries in no group (AD, MC, VA, XK, ...).
Judgments, not filed:
- `search` gives any substring at least 0.6 but a fuzzy match at most 0.6, so "Brasil" scores 0.5 and ties with "Brăila".
- `max("name")` uses code-point order ("Åland" > "Zimbabwe").
- `search(types="bogus")` and `search(providers="nope")` return empty silently.
- `df.mundi.code` on a float column (ints with NaN) raises TypeError.
- `wesp.ldc` is False for countries the annex mentions elsewhere and NA for the 38 it never mentions.
- `bind` cannot be undone.
Pending:
- The spine AT list against real data (AT-6/9/10/19/20/21/24/26/34/39 partly covered by the probes above, not run one by one).
- The pandas 2.2.3 run of the surface: entry points need installed distributions, so build a TMPDIR venv with the wheels.
- `~YYYY` ids: no reused id exists in the spine yet.

## Task 3: M2 release artefacts: not started
Nothing built. To do:
- `uv build` of mundi, mundi-spine and mundi-data-un into `$TMPDIR/dist`, then `scripts/release_check.py`.
- Wheel contents: no CSV/tmp/journal, the 25 MiB budget, Requires-Dist floors, no mundi-build at runtime.
- `release.yml`: tag parsing, SOURCE_DATE_EPOCH, id-token only in the publish job.
- WESP rows against the annex PDF (pages 167-171; `kind = "manual"` source, sha256 64020fc6...; find the cache with `python -m mundi_build sources sniff` or `mundi_build.sources`). Check especially FUEL holding the developed AU, CA and NO (table D), the absence of Seychelles from WESP Africa, and income NA for ET and VE.
- The 6 `former_codes` rows citing the ISO OBP.
- Licence: wesp ships "All rights reserved" data with `license_status = restricted-risk` in a public wheel. Ask whether that was decided by the human.

## Advice
- The coordinator can pause you at any moment: file each confirmed defect right after its script runs, not in a batch at the end.
- `r2 rfc comment` prepends `by: claude`; pass `--by Breaker` where the command accepts it (issue/note new), and tell the coordinator about the comment commands.
- No numeric region column is installed yet. `admin_level` (Int64 identity) works as a stand-in for aggregate mechanics.
- `mundi.select` is not public; reach it through `mundi._select.select` or `RegionSet.to_dataframe`.
