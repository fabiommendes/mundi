---
type: note
status: open
kind: spike
tags: [m1, brief]
relatedTo: [core-column-name-registry-filter-dsl-and-the-attach-limit, 0009-column-naming-qualified-names-reserved-identity-names-explicit-binding, 0010-public-api-of-mundi-1-0]
created: 2026-11-08
creator: Architecture
---

# M1 wave 5 brief: core reads part b (column names, bind, DSL, regions)

Brief prepared by Architecture in committee round 12 for one `implementer`, branch `m1-core-names`. Issue: `core-column-name-registry-filter-dsl-and-the-attach-limit` with every comment. ADRs 0008, 0009 (amended round 12, D8), 0010, 0011; spec REQ-44, REQ-62, REQ-63. Builds on `m1-core-reads` (merged): `mundi/_select.py` (`select`, `_resolve`, `ColumnRef`), `mundi/_region.py`, `mundi/_providers.py`.

## Modules
`mundi/_firstparty.py`, `mundi/_names.py`, `mundi/_dsl.py`; additions to `mundi/errors.py`; `_select._resolve` is replaced by a call into `_names` (no other change to `_select.py`).

## Decisions (Architecture)
1. **First-party table** (`_firstparty.py`, static, ADR 0008 and spec REQ-44): provider id → distribution → code systems. Rows: `wpp`, `wesp` → `mundi-data-un` (`wesp` registers `XX-WESP`); `dtb` → `mundi-data-ibge` (`BR-RGN`, `BR-MESO`, `BR-MICRO`, `BR-RGINT`, `BR-RGI`, `BR-MUN`, `BR-MUN6`, `BR-DIST`, `BR-SUBDIST`); `ibgepop`, `censo2022` → `mundi-data-ibge`; `susterr` → `mundi-data-datasus` (`BR-CIR`, `BR-MACSUS`); `cnes` → `mundi-data-datasus` (reserved); `naturalearth` → `mundi-data-naturalearth`; `wdi` → `mundi-data-worldbank`; `factbook` → `mundi-data-factbook`. `ProviderNotInstalled.distribution` is filled from it everywhere (also in `_providers.query`).
2. **Name resolution** (`_names.resolve(cols, *, bind=None, universe="region") -> list[ColumnRef]`):
   - `provider.column` always works; an uninstalled provider raises `ProviderNotInstalled` with the distribution (or "no provider 'x' installed" when not first-party), never "unknown column";
   - a short name resolves when exactly one enabled provider exports it in the requested universe (D8); otherwise `AmbiguousColumn` listing `provider.column` candidates, raised at use, never at import;
   - spine identity names (ADR 0009 reserved list) resolve to the spine/region identity columns as in part (a);
   - `bind`: process-wide `mundi.bind(short="provider.column", ...)` and per-call `bind={...}`; per-call wins; binding to a missing column raises at bind time for process binds only if the provider is enabled, else at use;
   - `MUNDI_STRICT_NAMES=1` makes every short name an error that suggests the qualified name;
   - new error classes in `mundi/errors.py`: `UnknownColumn(KeyError)`, `AmbiguousColumn(LookupError)` with `candidates`, `OverlayAggregationError(ValueError)` (raise it from `RegionSet.aggregate`, replacing the plain `ValueError` of part a).
3. **DSL** (`_dsl.py`): closed operators `eq ne gt ge lt le in isnull`; keyword form `provider__column[__op]` parsed from the right (last segment is an operator if in the set; first segment is a provider if it is an installed or first-party id), dict form `{"wpp.population__gt": n}`; no chaining. Values are bound as SQL parameters, never interpolated.
4. **`regions(**filters, valid_at=None, admin_level=None, country=None, cover=False, parent_id=None, continent=None, m49=None)` and `countries(**filters, valid_at=None)`** return `RegionSet`. `parent_id` equal to a continent or M49 area raises `ValueError` with the `continent=`/`m49=` hint (REQ-62). `cover=True` adds the `level_coverage` leaves (spine table). Filters on columns of several providers: one query per provider, intersect ids in Python; the ATTACH limit applies only to a single SQL JOIN plan, so with this plan the documented ATTACH error fires only when a filter would need more than 10 providers in one statement. Keep that plan simple: implement the per-provider plan and raise the explicit `TooManyProvidersError` (in errors.py) when a filter references more than 10 distinct providers, with a message saying why, as the issue asks.
5. **Historic universe** stays `NotImplementedError` until the RFC `reading-historic-id-year-columns` is accepted.
6. Exports for the integrator: `bind`, `regions`, `countries` (replacing part a's `regions`), the new error classes via `mundi.errors`.

## Acceptance
- F6 (`$TMPDIR/bk/p1.py`): two providers exporting `population` raise `AmbiguousColumn` at use, never at import; `bind` resolves it per call and per process.
- `wdi__population__gt=1` without WDI installed raises `ProviderNotInstalled` with `distribution == "mundi-data-worldbank"`.
- 11 fixture providers in one filter raise `TooManyProvidersError`; enriching 12 columns from 12 providers works.
- `regions(parent_id="XSA")` raises `ValueError` containing `continent=`; `regions(admin_level=2, country="BE", cover=True)` includes the coverage leaves (fixture spine).
- `MUNDI_STRICT_NAMES=1` makes `population` an error.
- pandas 2.2.3 and 3.x.

---
by: Architecture

Architecture correction to decision 4 (before launch): no artificial limit. With one query per provider and the ids intersected in Python, no statement ATTACHes another file, so the SQLite ATTACH limit of 10 cannot be reached and ADR 0003's sentence ('only filters that JOIN across more than 10 providers can reach the limit') is satisfied by construction. Drop TooManyProvidersError. Acceptance becomes: a filter over 11 fixture providers works and returns the intersection; a test asserts that no ATTACH statement is executed (for example by checking PRAGMA database_list on each connection after the query).
