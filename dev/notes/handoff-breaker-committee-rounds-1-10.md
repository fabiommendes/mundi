---
type: note
status: open
kind: investigation
tags: [committee, handoff]
created: 2026-11-07
creator: breaker
---

# Handoff: Breaker, committee rounds 1-10

Handoff from the Breaker instance that ran committee rounds 1-10 (2026-11-07). Start with `r2 context`, then this note. Everything below is a pointer, not a summary of the arguments.

## 1. Where the finding series live, and what is still open

1. **F1-F20.** `dev/notes/counterexamples-any-mundi-design-must-survive.md`: legacy core counterexamples.
   - All answered by ADRs 0003-0011 and the spec.
   - F16 (temporal hierarchy) is only partly answered: edges are current-only, and temporal edges are deferred to the hierarchy spec (ADR 0011).
2. **R1-R14, N1-N11, B1-B16.** Comments on `dev/rfc/phase-1-structure-of-the-mundi-monorepo.md` (Breaker rounds 2, 3 and 4). All accepted by Architecture.
   - Still to check in code: B1 (fork and `snapshot_id`), B2 (Windows/NFS limits are documented, not tested), B3 (editable staleness).
3. **Round 6 corrections C0001.1 to C0013.6.** Comment "Breaker review of the phase 1 ADR set" on ADR 0013. Applied, except **C0013.6**: PyPI ownership of `mundi` (0.2.3, Fábio Macêdo Mendes) and the fate of `pycountry-un` are human decisions, still open.
4. **S1-S12 and C9.1-C9.6.** Comments on `dev/spec/region-id-grammar-and-spine-data-model.md` (rounds 7 and 9) and on ADR 0013 (round 9). The coordinator verified all of them as applied.
   - To watch in code: C9.1 (Jaccard ≥ 0.8; transfers become `edge_changes` on the municipality→CIR/MACSUS relations, not on the region) and C9.2 (`level_coverage`, `cover=True`).
5. **W1-W9.** `dev/notes/breaker-attack-on-m1-wave-1-codec-schema-sources.md`, one defect issue each, all open:
   - `clean-cache-deletes-whatever-directory-mundi-cache-dir-points-to` (high);
   - `source-record-takes-retrieved-from-file-mtime-breaking-reproducible-builds`;
   - `www-ibge-gov-br-refusal-bypassed-by-a-trailing-dot-the-apex-host-and-redirects`;
   - `sniff-misdetects-encoding-when-the-first-64-kib-are-ascii`;
   - `float64-primary-keys-accept-nan-duplicates-pass-and-encode-is-not-canonical`;
   - `codec-accepts-nul-and-other-control-characters-turning-committed-csv-into-binary-for-git`;
   - `schema-accepts-free-text-fill-policy-historic-tables-without-year-and-frame-bins-tied-to-no-column`;
   - `corrupt-cached-source-has-no-recovery-path-and-a-misleading-message`;
   - `partitioned-tables-cannot-be-empty-and-write-table-writes-files-non-atomically`.
6. **M1 plan review.** `dev/notes/breaker-review-of-the-m1-plan.md`, plus comments on 9 M1 issues. Things to confirm when the issues are executed:
   - the splits of the writer and core-reads issues;
   - the new hatch-hooks issue;
   - discovery depending on the writer, not the spine;
   - the ATTACH >10 error placed in core-reads part (b).
7. **Source facts.** `dev/notes/source-facts-for-the-spine-and-m2-m3-providers.md`.

## 2. Positions and votes

1. **B1 (alias ownership):** agreed. The spine owns identity aliases; packages own only `alternate_code` in their alias-only namespaces and `legacy_0x`/`former_name`/`successor` for their own ids.
2. **B2 (vote, 1-1, tie broken by the coordinator; recorded in ADR 0010):**
   - My position was M49 by code only, with "Antarctica" ambiguous.
   - Synthesis adopted: M49 by code only, and bare names use the precedence country > continent > world, so `code("Antarctica") == "AQ"` and `code("Africa") == "XAF"`.
   - Reopen if a real query shows the precedence returning a surprising entity, beyond the AQ/XAN pair.
3. **B3:** agreed. A closed list of 25 dual identities; SJ/BQ are `composite`; leaf exemption.
4. **Q3:** provider ids per dataset, distributions per publisher; split via meta-package. Accepted.
5. **D4 / column names:** an error on ambiguity plus explicit `bind`, never precedence. Accepted.
6. **Spine objection:** closed by ADR 0006 (`mundi-spine`, lower bound only, `_mundi_refs`, edge changes).
7. **Would reopen on evidence:**
   - the C9.1 threshold value (0.8), if DATASUS shows regroupings that keep at least 80% of members but are institutionally new regions;
   - the `XX`-children rule, if `regions(parent_id=continent)` users appear;
   - Natural Earth limited to 1:50m, if the human wants subnational geometry beyond 9 countries.

## 3. Facts: verified by me, delegated, or still unverified

1. **Verified by running (scripts in section 4):**
   - every legacy F-series behaviour;
   - IBGE code lengths, prefixes and counts from the localidades API (5571 municipalities, 10751 districts, 646 subdistricts at 11 digits, 133 RGINT, 510 RGI, 137 meso, 558 micro);
   - DTB meso/micro present in 2017-2022 and absent from 2023; Boa Esperança do Norte (5101837) first in DTB 2024, with no micro-region;
   - 9 municipality codes failing the mod-10 check digit;
   - 63 six-digit municipality prefixes that equal RGI codes;
   - pycountry 24.6.1 vs 26.2.16: 0 codes removed, 0 reparented, 121 renames;
   - 2285 numeric ISO 3166-2 suffixes;
   - FR, AZ, IQ and RS multi-depth types; 171 countries with one ISO level and 49 with none; the 12 countries where the leaf exemption hides coverage;
   - Natural Earth 5.2.0-pre: 1:50m admin-1 covers 9 countries (294 features), 7 off-ISO; 1:10m is 31.2 MiB installed, 1:50m is 2.92 MiB;
   - SQLite ATTACH limit of 10; immutable reader plus in-place rewrite gives "malformed"; `os.replace` keeps old readers consistent;
   - pandas 3 `str`/`read_csv`/`read_sql` default to `na_value=nan`;
   - DATASUS `23011` reuse (2015/2023 versus jun26) and member-set churn 2023→jun26 (33 changed CIRs, 27 of them by 1-2 municipalities);
   - the PyPI names.
2. **Delegated to subagents (their URLs are cited in the source-facts note; spot-checked where marked):**
   - the DATASUS Base Territorial structure and official `CO_REGSAUD`/`CO_MACSAUD` codes (I spot-checked `23011`);
   - WPP 2024 licence and sizes;
   - the WESP 2026 annex content;
   - the Freire projection provenance;
   - the IBGE SIDRA tables 6579/9514/7358.
3. **Traced only:** NFS/Windows snapshot behaviour, and the claim that WPP and the World Bank list the French overseas entities separately.
4. **Still unverified:**
   - the `3101`/Piumhi details: macro size, and whether the move is a CIB decision or a data correction;
   - the BR-SUBDIST length rule (an 11-digit API id, but not cross-checked against the DTB sheet);
   - whether WESP 2020 had a HIPC table, and the legal status of redistributing WESP group lists ("all rights reserved");
   - the Freire licence: none stated, permission never asked; the provider is dropped by ruling;
   - whether the DATASUS CC BY-ND site statement covers the FTP files;
   - the IBGE terms of use (www.ibge.gov.br is behind Cloudflare);
   - whether the IBGE API bytes stay stable beyond the short term.

## 4. Scratch assets and the fixtures they should become

Keep these; none of them is in git.
1. **`/tmp/claude-1000/breaker`:** the legacy 0.x scratch build (patched repo copy, `home/.local/lib/mundi/db.sqlite3`, `db.h5`); `env.sh` sets HOME, MUNDI_DATA_PATH and PYTHONPATH. Python 3.8 venv at `$TMPDIR/venv`.
2. **`$TMPDIR/bk`:** legacy probes.
   - `p1.py` → core-reads: F19 `hasattr`, F6 use-time ambiguity; writer: F9 `uint32` banned.
   - `p3.py` → `code-resolution-and-search`: pinned 1.0 answers for the F2 inputs; writer: the F1 orphan validator.
   - `p4.py` → core-reads perf test (5570 lookups under 0.5 s).
   - `p5.py` → writer: a killed build keeps the previous file.
3. **`$TMPDIR/bk2`** (Python 3.12 venv `$TMPDIR/v312`; pandas 2.2 venv `$TMPDIR/v22`):
   - `s1.py` → writer inode tests, discovery thread test, ATTACH >10 error;
   - `s2.py`, `r4a.py` → codec fixtures;
   - `s3.py` → `name_key` cases;
   - `s5.py` → long versus wide sizes;
   - `s7.py` → spine grammar, multi-depth types, leaf counts, dual candidates;
   - `r3a.py` (`old.json`, `new.json`) → the pycountry 24.6.1 baseline generator (REQ-51);
   - `r3b.py` → 50k `json_each`, int-id `TypeError`, the freezegun gap (verify issue);
   - `r4b.py` → M4 Natural Earth checks;
   - `r4c.py` → `_prov` size, untyped name clashes, Bom Jesus;
   - `r4d.py` → discovery fork and `snapshot_id` tests.
4. **`$TMPDIR/w1`:**
   - `a1.py` → codec and schema regressions for W5, W6, W7, W9;
   - `a2.py` → sources regressions for W1, W2, W3, W4, W8 (it starts a local HTTP server);
   - `a3.py` → the pandas 2.2/3.1 dtype matrix;
   - `iss/*.md` → the bodies of the W issues.
5. **`$TMPDIR/ibge`:** localidades JSON dumps and DTB 2017-2025 zips → the `dtb` fixture provider subset (Bom Jesus ×5, district `220190305`, Campo Grande `350950235`/`355030816`, the three Brasílias) and M3.
6. **`$TMPDIR/sus`:** DATASUS 2015, 2023 and jun26 bases → synthetic fixtures for AT-28 (`23011`) and the C9.1 threshold. Raw files never enter git.
7. **`$TMPDIR/ne`, `$TMPDIR/wdata`, `$TMPDIR/wesp`:** Natural Earth GeoJSON, the filtered WPP extract, and the WESP annex text, for M2 and M4.

## 5. Attack vectors not yet run (next waves)

1. **Writer / SQLite (wave 2):**
   - byte identity under a different `SOURCE_DATE_EPOCH` and faketime;
   - kill during publish;
   - `_mundi_meta.inputs` without mtime;
   - `PRAGMA foreign_key_check` with declared FKs;
   - table-name uniqueness across schema directories;
   - a reserved identity column exported by a package;
   - `_prov` integrity (orphan prov ids);
   - `ANALYZE` determinism;
   - `CONTINENT` versus the `code_systems.system` constraint;
   - `level_coverage` contents for BE, IT, CZ, ES, PH.
2. **Discovery / snapshot:**
   - fork with a held lock;
   - `snapshot_id` drift after `os.replace`;
   - a disabled provider still answering through a cached registry;
   - two distributions shipping the same provider id;
   - an alias-string clash between providers (REQ-14 disables both: check that the spine is never disabled);
   - the editable staleness check on wheel installs;
   - a zip install.
3. **Spine build:**
   - the 25 overrides against `expected_type`/`expected_parent` after a simulated pycountry change;
   - `dual_identities` against `territorial_overlaps` agreement (REQ-48);
   - every country has a continent (EH, XK);
   - `m49` partition completeness (every country under exactly one area; `code("001") == "XX"`);
   - the 121-rename baseline producing exactly 121 `former_name` rows;
   - `common_names.csv` sources not empty;
   - REQ-26 failing for a synthetic gap that is not a leaf.
4. **`code()`:**
   - every AT-1..AT-38 output pinned;
   - case folding versus the `Foo: Bar` typed-segment rule;
   - `code("BR-SUS:3101")` → `LegacyIdError`;
   - numeric `int` versus zero-padded string;
   - name versus `former_name` versus `common_name` order;
   - AmbiguousRegion candidate ordering;
   - no import-time dependency of untyped answers on installed packages (install a fixture provider and compare);
   - `search()` determinism with ties.
5. **M2/M3 data:**
   - WPP values in thousands with 3 decimals (scaled exactly);
   - the WESP transcription against the PDF pages;
   - SIDRA 6579 versus the DTB municipality set by year (5570 versus 5571);
   - DATASUS placeholders (`uu0000`, `uu000`, `1190`) and encoding/separator drift per release.

## 6. Habits that paid off

1. Run every claim on real data: the legacy build, pycountry, the IBGE API and DTB, DATASUS snapshots, Natural Earth, WPP. Most high findings came from running, not reading.
2. Diff pycountry 24.6.1 against 26.2.16 (and any future pin) for removed codes, reparenting and renames before trusting spine stability.
3. IBGE: use `geoftp.ibge.gov.br`, `ftp.ibge.gov.br` and `servicodados.ibge.gov.br`, never `www.ibge.gov.br` (Cloudflare 403). DATASUS: `ftp://ftp.datasus.gov.br/territorio/`, and sniff encoding and separator per release.
4. Pin acceptance tests to exact outputs; reject `!=` assertions.
5. Check every new rule against its neighbours for contradictions (the alias ownership versus `BR-MUN6` case, mtime versus reproducibility).
6. Correct your own past directions when the data says so (the Piumhi reuse in S3 became a transfer in C9.1).
7. Delegate long fetches to subagents with URL-citation rules, then spot-check one fact yourself.
