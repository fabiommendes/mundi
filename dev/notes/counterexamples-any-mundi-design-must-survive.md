---
type: note
status: open
kind: investigation
tags: [committee]
created: 2026-11-07
creator: breaker
---

# Counterexamples any mundi design must survive

Written by the Breaker member of the steering committee, phase 1, before the structural RFC exists. Every finding is a case that ANY design for mundi must answer. "Ran" means it was executed against a scratch build of the legacy core (Python 3.8, pandas 1.5, sqlalchemy 1.4, pycountry 24.6.1) at `/tmp/claude-1000/breaker`, with 4 minimal patches needed just to build (`Data.cli` calling `save()` with no argument; pycountry 24 adds a `flag` column; `fill_levels` crashing on a NaN parent level; `Universe.query` calling `join()` with no models). "Traced" means it was followed through the code by hand.

Severity: high = a false premise or a collision that makes an idea fail as stated; medium = changes the shape of the design; low = the RFC must answer it.

## F1. Region ids from different code systems collide in one namespace (high)

- Scenario: IBGE municipalities have a 7-digit code and a 6-digit code (DATASUS uses the 6-digit one). Micro-regions get the id `BR-<state><meso><micro>`, which is also 6 digits. `mundi/helpers/br.py:ibge_city_code` checks `code in ibge_city_codes()`, but that function returns the 6->7 mapping dict, so every 6-digit code counts as "valid" and comes back unchanged.
- Result: 5502 of the 5570 `sus_region` rows in `region_m2m` point to ids that do not exist (`BR-110001`...). The other 68 resolve to micro-regions: `BR-230210` "Uruburetama" (micro-region) is filed as a city of `BR-SUS:2301`. `numeric_code` is also shared: `BR-1101` (meso-region) and `BR-SUS:1101` (healthcare region) both have numeric_code `1101`. SQLite does not enforce foreign keys, so nothing failed.
- Confirmed by: ran.
- Direction: each id must say which code system it comes from (or carry a type), and every build must check referential integrity (fail on orphans). Treat a numeric code as a code within a stated system, never as a bare value.

## F2. Code resolution returns wrong ids without error, or crashes (high)

- Scenario and result (ran):
  - `code("Brazil/Brasilia")` (no accent) -> `BR-292665710`, the district "Nova Brasilia" in Bahia (substring `ilike` + `first()`).
  - `code("Ira")` -> `AE` ("United Arab Em*ira*tes"). `code("United")` -> `AE`. `code("Korea")` -> `KR`, picked by row order.
  - `code("Brazil/35")` and `code("Brazil/3550308")` -> `'BR-São Paulo'`, an id that does not exist (`_subdivision_code` returns `f"{country}-{res.name}"`). `code("Japan/13")` -> `'JP-Tokyo'`. `code("Brazil/5")` -> `'BR-Sul'`.
  - `code("BR-355030")` (6-digit DATASUS code) -> `AttributeError: 'NoneType' object has no attribute 'name'`.
  - `code("an")`, `code("EU")`, `code("XK")` (Kosovo, used by the World Bank) -> `AttributeError` instead of `LookupError`.
  - `code("BRAZIL/SÃO PAULO")` -> `KeyError: "None of ['id'] are in the columns"` (SQLite `LIKE` folds ASCII case only).
  - `code("Russia/Mosk")` -> `ValueError: 'administrative_region' is not in list` (`TYPES_HIERARCHY` only knows 4 types).
  - `code("xeu")` -> `LookupError`, while `code("br")` works.
  - `code("Democratic Republic of the Congo")` -> `LookupError` (pycountry keeps the name "Congo, The Democratic Republic of the").
- Also: names are not unique within a country (`São José` appears 18 times in BR, `Santo Antônio` 15 times), so resolving a name can never be total.
- Direction: the resolution contract must be exact match on normalized names (case and accents folded), plus a declared alias table. Ambiguity raises an error listing the candidates. No substring match that picks one silently. Numeric codes resolve only within a stated code system.

## F3. The ISO code "NA" is read as missing (high)

- Scenario: `countries-to-continents.csv` uses continent id `NA` for North America, and Namibia's ISO alpha-2 code is `NA`. `read_csv` turns both into NaN by default.
- Result: 43 countries have no continent parent, among them US, CA, MX, all of the Caribbean, and Namibia (`NA|Namibia|` with a NULL parent). `XNA` has no children. A world total aggregated through continents leaves out 619.6M people.
- Confirmed by: ran.
- Direction: read every source with `keep_default_na=False` and explicit dtypes. Add build invariants: every country has a continent, and every continent has children.

## F4. "Current" values have no reference year, and the build reads the clock (high)

- Scenario A: the XX demography script computes `groupby("id").max("year")`. In pandas, the positional argument is `numeric_only`, so this takes each age group's maximum over 1950-2020 instead of the 2020 row.
- Result A: Brazil's population is 226,817,000. The WPP 2019 value for 2020 is 212,559,000 (+6.7%). The world sum of countries is inflated in the same way.
- Scenario B: the BR demography script uses `.demography.now()`, which is `datetime.now().year`.
- Result B: built in 2026, it gives the 2026 projection. Built in 2031, the source (2010-2030) has no row for that year, so every Brazilian municipality ends up empty. The same build gives different data depending on the date.
- Confirmed by: A ran, B traced.
- Direction: every value carries a reference year (or the dataset declares one). No wall clock in builds. A REGION-universe column must be documented as "value for year Y from source S".

## F5. One column mixes sources, so a parent is not the sum of its children (high)

- Scenario: the BR row of `demography` comes from the UN chunk (XX). Brazilian municipalities come from the IBGE-based projection.
- Result: BR = 226,817,000, while the sum of the 5 Brazilian macro-regions aggregated from municipalities is 220,316,625. A user who sums states or regions disagrees with the country, and nothing tells them why.
- Confirmed by: ran.
- Direction: record provenance per value (or per column and region set). Precedence between sources must be declared, not derived from chunk order. Aggregation must say which source it uses. A test for "parent equals the sum of its children, within one source" is the invariant to keep.

## F6. Two data packages that declare the same column break `import mundi` (high)

- Scenario: `mundi-data-un` and a Brazilian package both provide `population` (realistic: WPP and IBGE).
- Result: `register_column` raises `AttributeError: 'SqlColumn' object has no attribute 'info'` (it reads `.info` instead of `.table`). Even with that fixed, the design rejects the second package. The registry is global and keyed by bare column name, and the check uses `column.name` while storage uses `universe_key`.
- Confirmed by: ran.
- Direction: columns need a namespace (source or package) plus an explicit rule for which one answers `region.population`. Installing a package must never break the import of the core.

## F7. One local database shared by every environment, with no schema version (high)

- Scenario: the path is fixed at `~/.local/lib/mundi/db.sqlite3` (and `db.h5`) for every venv. A database written by an older mundi lacks the `level` column. The newer core calls `create_tables()`, which uses `create_all` and only creates missing tables.
- Result: `mundi.region("BR")` -> `OperationalError: no such column: region.level`. Also traced: `create_tables(force=True)` unlinks the file while another process reads it, and `HDFStore(mode="r")` in one process races `to_hdf(mode="a")` in another.
- Confirmed by: ran (old schema), traced (concurrency).
- Direction: key the database by schema version (path or recorded version), and make a mismatch trigger a rebuild, not a crash. Decide whether the database lives per environment or per user. Readers and the builder must not share a file being rewritten.

## F8. Import is not atomic (high)

- Scenario: `SQLImporter.save` commits `DELETE FROM table`, then inserts chunks of 2048 rows, committing each chunk. The process is killed during the second chunk.
- Result: `demography` drops from 5770 rows to 2048 and stays that way. Readers in other processes see the half-filled table during any import.
- Confirmed by: ran.
- Direction: build into a new file (or a transaction per table set) and swap it in atomically. A failed import must leave the previous state intact.

## F9. Population stored as uint32 overflows at world scale (high)

- Scenario: `DemographyData.dtype = "uint32"` (max 4,294,967,295, with `2**32-1` reserved as an NA sentinel). `sum_children` casts back to the input dtypes.
- Result: the world total 7,794,328,161 cast to uint32 gives 3,499,360,865, with no error. The aggregation over the built data (7,944,956,000) wraps to 3,649,988,704.
- Confirmed by: ran.
- Direction: use int64 for counts, a real missing value (nullable dtype), and no sentinel numbers.

## F10. Synthetic ids depend on ordering and change with each data revision (high)

- Scenario: SUS macro-region ids are `BR-SUS:<uf><nn>`, where `nn` is the position of the macro-region name in alphabetical order within the state. BR macro-regions are `BR-1..BR-5` by list position, and the table gives Sul and Centro-Oeste the same code `5` (IBGE: Sul = 4).
- Result: when a source revision adds or renames one macro-region, every later id in that state shifts, so `BR-SUS:3103` silently means another region. User dataframes and other data packages keyed by the old id now join to the wrong region. `code("Brazil/5")` returns the made-up `'BR-Sul'`.
- Confirmed by: traced (ordering), ran (code 5).
- Direction: ids come from the source, or from a mapping table kept under version control that only grows. An id is never reused nor derived from order.

## F11. `level` does not compare across countries; subtypes are wrong (medium)

- Scenario: pycountry states get level 3. Brazilian states, overridden by the BR chunk, get level 4 (macro-regions take level 3).
- Result: `region("BR-SP").level == 4`, `region("US-CA").level == 3`, and `regions(level=3, country_id="BR")` returns `BR-1..BR-5`. `SUBDIVISION_TYPES["state"] = ("state", "federal_district")`, so `US-CA.subtype == "federal_district"` (and so is every ISO state).
- Confirmed by: ran.
- Direction: `level` is either a per-hierarchy depth (documented as such and never queried across countries), or it is replaced by an admin level (admin0/1/2) that does not depend on optional intermediate layers.

## F12. A parallel hierarchy holds only the exceptions; aggregation depends on order (medium)

- Scenario: the `continent` relation holds only the 9 secondary memberships of transcontinental countries. Primary membership lives in `default`.
- Result: `XAS.children("continent")` = {AM, CY, EG, GE, RU}. Aggregating over relation `continent` gives XAS = 301.8M. `agg_children(..., "*")` loops over relations in a fixed order, and the result depends on that order (XAS is filled in the `default` pass and then skipped). A deep traversal over all relations walks Russia twice. Its memo stores `ref` instead of `child_ref`, and it crashes with `ValueError: region does not exist` on the orphans from F1.
- Confirmed by: ran.
- Direction: each relation is a complete hierarchy, or it is declared as an overlay with defined semantics. Summing over a DAG (Russia in two continents) must be defined or forbidden per column.

## F13. Fill policies do not do what their names say (medium)

- Scenario and result: `SUM_CHILDREN` is a no-op, because the second `agg_children` (debug prints) shadows the first. As a result, after a full build `region("BR-SP").population is None` and `region("XX").population is None`. The first definition only fills parents absent from the data; a parent present with NaN is never filled. `INHERIT` has no entry in `POLICY_FUNCTIONS` (ValueError). Two policies in one table raise `NotImplementedError`. `max_size` truncates chunks before the sum.
- Confirmed by: ran (None values), traced (the rest).
- Direction: specify fill semantics per column (when to fill, which relation, which source, how missing children count) and test them.

## F14. Chunk precedence, file naming and stale chunks (medium)

- Scenario and result (traced):
  - The chunk file is `build/chunks/{table}-{region}.pkl.gz`, with no plugin name, so two plugins that write the same table for the same region overwrite each other.
  - A chunk from a deleted `prepare.py` is still collected (glob over `chunks/`).
  - Precedence is row-level (`drop_duplicates(keep="last")`), so an NA in a more specific chunk erases a real value from the XX chunk.
  - Order is by mean `level`. Ties fall back to filename length, then to `iterdir` order, which varies by filesystem.
  - `chunk_level` reads `data.mundi["level"]` from the installed database when the chunk has no `level` column.
  - `Collector.load` reports "chunks of different types" via a wrong `except IndexError`.
- Direction: precedence is declared per source and column and resolved cell by cell. Build directories are namespaced per package or source and start clean. Collect does not depend on the installed database.

## F15. Builds are not hermetic (medium)

- Scenario: `XX/demography/prepare.py` calls `mundi.countries_dataframe` (it needs the region tables already imported into the user's database). `XX/region/prepare.py` depends on whatever pycountry is installed: 24.6.1 adds `flag`, and `safe_concat` fails. `fill_levels` crashes on a parent whose level is NaN.
- Result: the output of a data package depends on the builder's local database and library versions. A `mundi-data-*` built against region set v1 may reference ids missing from v2.
- Confirmed by: ran.
- Direction: data package builds run against a pinned region snapshot (declared as a versioned dependency) and pinned source libraries. Each package declares the region-set version it was built against, and the core checks that at load.

## F16. Regions change over time and the model has no validity period (medium)

- Scenario (traced, with real cases):
  - Brazilian municipalities created after the 2013 batch (e.g. Boa Esperança do Norte, MT) are absent from the 5570-row tables.
  - IBGE replaced meso/micro-regions with immediate/intermediate regions in 2017, yet mundi stores the old layers as current.
  - ISO reused `CS` (Czechoslovakia, then Serbia and Montenegro), split `AN` (2010) and `SD`/`SS` (2011), and renamed `SZ` and `MK` without changing the code.
  - France rewrote its region codes in 2016.
  - WPP back-computes `SD` on current borders while other sources do not, so a HISTORIC table keyed by `(id, year)` mixes territories.
  - "Channel Islands" is dropped with only a printed warning (no id).
- Direction: either regions carry validity periods and ids are never reused, or the model states clearly that ids describe the current territory and historic values are restated. Rows dropped for lack of an id must fail the build or be reported in a manifest, not printed.

## F17. Package install, upgrade and uninstall leave the database inconsistent (medium)

- Scenario and result:
  - `load_external_plugins` iterates entry point group `mundi_plugin`, while `pyproject.toml` declares `mundi_plugins`, so external plugins never load (traced).
  - The `mundi_registry` table exists, but nothing writes it (0 rows after a full build, ran).
  - Uninstalling a package keeps its tables in SQLite, but the column registry no longer knows them (`br.<col>` -> ValueError).
  - `HDF5Importer` appends keys and never removes them.
  - Upgrading a package (WPP 2019 -> 2024) changes values for the same `(id, year)`, and no record says which version produced the database.
- Direction: the database records `package@version` for each table or column it holds. At load, the core reconciles that record with the installed packages (rebuild, ignore, or error, as an explicit policy). The data version must be queryable for reproducibility.

## F18. Per-id lazy fetch does not scale, and the set API is broken (medium)

- Scenario: `regions(type="city", country_id="BR")` (5570 regions). `RegionSet.to_dataframe(["name","population"])` goes through `Region.__getitem__` per region, opening a new `Session` per call.
- Result: 6.7 s for the per-id path versus 0.07 s for `SqlColumn.select` in bulk (about 95x). At the scale of world municipalities or the 10,496 Brazilian districts, it gets worse in proportion.
  - `RegionSet.aggregate` -> `NameError: uncons`.
  - `hash(RegionSet)` -> `AttributeError: id`, because `__slots__` plus `self.__dict__` gives the instance no `__dict__`.
  - `HDF5Column._read` loads a whole table to read one id.
- Confirmed by: ran.
- Direction: the API is set-oriented first, and `Region` attributes go through the bulk path (or a per-set prefetch). Sessions are scoped. Large blobs need indexed reads.

## F19. Region attribute protocol breaks Python conventions (low)

- Scenario: `hasattr(Region("BR"), "shape")`, `getattr(region, "x", default)`.
- Result: `ValueError: no column "region.shape" reference`. This breaks `getattr` defaults and the duck-typing probes pandas and IPython make. A missing value in SQL returns `None`, while a missing value in HDF5 raises `AttributeError`.
- Confirmed by: ran.
- Direction: an unknown attribute raises `AttributeError`, and a missing value has one representation.

## F20. Validation and cache gaps (low)

- `Data.validate` checks dtypes only when the table is a dict (inverted condition), so plain DataFrames are never type-checked (traced).
- Names keep trailing spaces from the source (`"Macrorregião Jequitinhonha "`, ran).
- `lru_cache` on `code`, `country_id`, `make_region` and `HDF5Column._read`, plus the value cache in `Region.__dict__`, survive a re-import in the same process, so a notebook sees old values (traced).
- `mundi_data_path()` silently picks any `./mundi-data` relative to the working directory (traced).
- Direction: normalize text at build, run the declared validations, and invalidate caches on a database version change.

## Attacks that found nothing

- Parent cycles and self-parents in `region.parent_id`: 0 rows. `level == parent.level + 1` holds for every row with a parent.
- Id length: the maximum is 12 characters, within `String(16)` (SQLite would not enforce it anyway).
- The Brazilian municipality sets agree across the territory table, the demography source and the SUS table (5570 each, same codes).
- Every ISO3 key in `pycountry_un` exists in pycountry 24.6.1.
- `MUNDI_CODE` accepts ids with `:` (`BR-SUS:3101`) and lowercase input (`br-sus:3101`).
