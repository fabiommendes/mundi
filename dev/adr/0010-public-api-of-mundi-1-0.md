---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Public API of mundi 1.0

Source: RFC D5, revision 2 R9, revision 3 S6, revision 4 N10. Breaker findings F2, F18, F19, R9, R10.

Amended in committee round 5 (Breaker B7, B8, B9, B13, B15).

Amended in committee round 7 (Breaker C0010.1-C0010.4; round 7 rule B2).

Amended in committee round 8 (ruling on B2 with the vote recorded; spec O17, O20, S12).

Amended in committee round 9 (Breaker C9.2, C9.6; head grammar aligned with spec REQ-58).

Amended in committee round 12 (D7: `name_key` is never stored in a data file).

Amended on acceptance of RFC `reading-historic-id-year-columns` (the `year=` argument, `skipna=` in `aggregate`, `select` public).

Amended on 2026-12-15, with the M2 issues: nested members in `aggregate`, missing markers per dtype, the signature of `provenance`, errors of wrong arguments, and quotes and spaces in names.

## Context

The legacy `code()` resolves by substring match and row order: `code("Ira")` returns `AE`, and `code("Brazil/35")` returns a non-existent id (F2). Per-region attribute access is about 95 times slower than a batch read (F18). `hasattr` raises `ValueError` (F19). Names are not unique inside a country (5473 in Brazil), and accent folding merges distinct names (R9, R10).

## Options considered

For `code()` paths:

- (a) a documented type-preference order;
- (b) a mandatory code-system tag below the spine;
- (c) move paths to `search()`.

## Decision

- Public 1.0 surface:
  - `region`, `code`, `regions`, `countries`, `select`, `search`, `providers`, `provenance`, `verify`, `bind`, `close`;
  - `Region`, `RegionSet`, the `DataFrame.mundi` accessor;
  - `RegionSet.to_geodataframe()` and `df.mundi.geometry(...)` with `mundi[geo]`.
  The version becomes 1.0.0.
- Dropped: `mundi.db`, `mundi.pipeline`, `mundi.plugins.*`, `regions_dataframe`, `countries_dataframe`, `country_id`, the `.demography` accessor (it may come back as an optional helper of a provider), and the stub methods.
- Filter DSL operators form a closed set: `eq ne gt ge lt le in isnull`, with no chaining. `regions(valid_at=...)` reaches retired regions. `regions(admin_level=k, country=C, cover=True)` returns L(C, k) plus the leaves listed in `level_coverage`, a complete partition of C (round 9, C9.2). Countries are `default` children of `XX`, so `region("BR").parent` is `XX` (0.x said `XSA`), and `regions(parent_id=<continent or M49 id>)` raises `ValueError` with a hint to use `continent=` or `m49=` instead of returning an empty set; the README lists this among the 0.x breaking changes (C9.6).
- `code()` accepts:
  - an id;
  - ISO alpha-2, alpha-3 and numeric codes, and M49 codes. Numeric codes are accepted as strings of 1 to 3 digits, zero-padded to 3, or as integers: `code("076")`, `code("76")` and `code(76)` all give `BR` (C0010.4);
  - an alias, which always resolves to the canonical id (`US-PR` and `US/PR` give `PR`, B8);
  - a single untyped name, which resolves only the world, continents and countries (M49 areas only by code, see the bare-name rule below). A subdivision always needs its country in front: `code("Niger")` is the country, `code("Nigeria/Niger")` is the state (B7). Bare-name rule (round 8, B2): (i) M49 areas resolve only by code (`"002"`, `"XX-M49:002"`) or by the typed head `"M49:Africa"`, never by bare name; (ii) among the world, continents and countries, a bare name that matches several types resolves by the fixed precedence country, then continent, then world. It reads only the spine. Two matches of the same type still raise `AmbiguousRegion`. So `code("Africa") == "XAF"`, `code("Antarctica") == "AQ"`, `code("CONTINENT:Antarctica") == "XAN"`, `code("XAN") == "XAN"`, and `code("M49:Africa") == "XX-M49:002"`. `CONTINENT` and `M49` are spine tags for typed heads only; continent ids stay `X??`. Vote recorded: Architecture voted for a precedence over all four types, Breaker voted for raising on ambiguity, and the coordinator broke the 1-1 tie with this synthesis;
  - codes and system tags are case-insensitive and are upper-cased before matching, so `code("br") == "BR"` and `code("br-mun:5300108") == "BR-MUN:5300108"`. Names keep the casefold rules (spec O17);
  - a path (option (b), B9 grammar):
    ```
    path := head ("/" seg)*
    head := [("CONTINENT" | "M49") ":"] name | code | alias   (world, continent, M49 area or country; precedence as above when untyped; no other system is allowed in a head, spec REQ-58)
    seg  := [SYSTEM ":"] name
    ```
    An untyped `seg` may only name an ISO 3166-2 subdivision among the ISO descendants of the previous segment, at any depth, so `France/Ain` (parent FR-ARA) and `France/Bas-Rhin` (under FR-6AE, under FR-GES) resolve; an ambiguous name still raises (C0010.1). Every segment below the spine must be typed, middle segments included: `Brazil/PI/MUN:Bom Jesus/DIST:Bom Jesus`. Each typed segment resolves among the descendants of the previous one, through a partition relation in which that system appears. An ambiguous segment raises with the candidates.
  An untyped segment below the spine raises an error that hints at the systems where the name exists. With a type, a provider that is not installed raises an error naming its distribution. Untyped answers come from the spine only, so they do not change when packages are installed. There is no type preference below the spine.
- Names are compared after removing the white space around them (NBSP included) and mapping the quotes U+2018, U+2019 and U+02BC to `'`, so `code("Côte d’Ivoire")` is `CI`. White space around codes and ids is removed too. Name matching then runs in this order:
  1. exact match on `casefold(NFC(name))`, which is accent-sensitive;
  2. declared aliases;
  3. `name_key` (NFKD, marks stripped, plus a transliteration table), which only yields candidates.
  More than one candidate raises `AmbiguousRegion`. Error classes live in `mundi.errors`, all subclasses of `LookupError` through `RegionLookupError`: `UnknownRegion`, `AmbiguousRegion` (carries the candidates), `UntypedSegmentError` (carries the systems where the name exists, counting only systems with a region valid today), `ProviderNotInstalled` (carries the distribution) and `LegacyIdError` (spec O20). Fuzzy matching lives in `search(text, *, country=None, types=None, providers=None)`. It returns candidates ordered by score descending, then `admin_level`, then id ascending, with a `provider` column. Its results depend on the installed providers, and its documentation says so. `code()` never calls `search()` (B15).
- Reads go batch-first through one primitive, `select(cols, ids, *, bind=None, year=None)`:
  - one statement per provider table, with ids bound through `json_each`;
  - non-`str` ids raise `TypeError`;
  - the result is reindexed to the input order, with duplicates kept and NA where there is no value.
  `RegionSet` and the accessor call it once per call. `Region.__getitem__` is a single indexed lookup. `RegionSet.prefetch(cols)` serves loops.
- An unknown attribute raises `AttributeError`. A missing value is `None` on a `Region`. In frames it is `pd.NA`, which holds because of the explicit dtype casts in ADR 0002 (C0002.1, C0010.2), except where pandas has no such marker: NaN in a `category` column and `NaT` in a `date` column. `isna()` works for every dtype and is what the documentation shows.
- `providers()` returns, per provider, the licence, `attribution` and `license_status` from `_mundi_sources`, so users can meet attribution duties (C0010.3).
- `RegionSet.aggregate(col, weights=None, *, year=None, skipna=False)` replaces the `pop-sum` and `pop-mean` modes. The result is missing when any member lacks a value; `skipna=True` aggregates the values present.
- A sum refuses sets that count a territory twice. Without `weights`, `aggregate` raises `OverlayAggregationError` when the set came from an overlay, and also when a member is an ancestor of another member through a partition relation, as in `regions(country="BR")`, which holds BR and its states. The message shows one such pair and suggests `admin_level=`. The check runs on the members, so it does not depend on how the set was built. Members linked only by an overlay in a set the caller built, such as `["XSA", "BR"]`, are not detected: `PR` and `US` are linked by an overlay too, and their populations do add.
- `provenance(col, ids, *, bind=None, year=None)` says where each value came from. It returns a frame with the index of `select` for the same arguments and the columns `provider`, `source_id`, `ref`, `method`, `publisher`, `dataset`, `revision`, `url`, `license`, `license_status` and `attribution`. The row is missing where the value is missing. `year=` selects the universe as in `select`; with it, only historic columns are accepted.
- A wrong id does not give an empty set. A region of the wrong type, such as `country="BR-SP"`, raises `ValueError`. An id that names no region raises `UnknownRegion` in `country=`, `parent_id=`, `continent=` and `m49=` alike; ids are not folded to upper case there, and the message points to `code()`. `countries()` refuses `admin_level`, `country` and `cover` with `TypeError`. An unknown DSL operator raises `ValueError` listing the closed set.
- Historic columns are read with `year=`; RFC `reading-historic-id-year-columns` has the full rules:
  - an `int` gives one row per id; an iterable of ints gives the full `(id, year)` grid, with NA where a row is missing;
  - without `year=` only region-universe columns are read, and with it only historic columns plus the identity columns, broadcast per id. There is no implicit latest year;
  - `Region.get`, `RegionSet.to_dataframe`, `RegionSet.aggregate` and `df.mundi.select` take `year=`; `region[col]` and `df.mundi[cols]` do not;
  - the accessor reads the ids from the `id` level of a `MultiIndex`; when the index also has a `year` level, a read without `year=` accepts identity columns only;
  - DSL filters on columns that exist only in the historic universe raise `ValueError`.

- `name_key` is never stored in a data file (committee D7, round 12). Name lookup compares `name_key(x)` with `name_key(name)`, both computed by the installed core when it builds its in-memory name index on the first lookup by name. The transliteration table is part of the core's contract and changes only in a core major. `region.parent_id` is generated and committed, and the build checks that it equals the `default` parent.

## Consequences

- Breaks 0.x: ids, `code("Brazil/Brasília")` (it now raises; the assertion in `tests/test_functions.py` becomes `code("Brazil/MUN:Brasília") == "BR-MUN:5300108"`), short `population` once several providers export it, and the removed functions.
- The README is rewritten in M1 against this API, and its examples run as doctests in `r2 check` (B13).
- Each of these rules gets a spec before M1 implementation. The spec carries Breaker's F2 cases as tests.

---
by: Coordinator

Geometry contract for M4 (2026-12-16), shared by the core and the geometry packages.

- A geometry column is any exported region-universe column of dtype `wkb`. Its name is free (`geometry` is reserved); Natural Earth exports `naturalearth.shape`.
- Content: 2D Polygon or MultiPolygon, little-endian WKB, valid, longitude then latitude in EPSG:4326. The core decodes with `shapely.from_wkb` and sets that CRS. Another CRS would need a schema field and is out of phase 1.
- `RegionSet.to_geodataframe(cols, *, geometry=None, bind=None)` takes the columns of `to_dataframe` and adds an active geometry column called `geometry`. `df.mundi.geometry(column=None, *, bind=None)` gives a `GeoSeries` called `geometry`, aligned to the frame as `df.mundi.select` does. A region without a shape has a missing geometry, never an error.
- Which column: the explicit argument; else the binding of `geometry` (per call, then `mundi.bind`); else the only `wkb` region column of the enabled providers. Several raise `AmbiguousColumn`; none raises `ProviderNotInstalled` for `mundi-data-naturalearth`. With `MUNDI_STRICT_NAMES=1` the automatic choice raises `StrictNameError`. A target that is not `wkb` raises `ValueError`.
- geopandas and shapely are imported at the call, never by `import mundi`. Without them the call raises `ImportError` with `pip install 'mundi[geo]'`.
