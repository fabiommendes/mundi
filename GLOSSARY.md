---
type: glossary
status: active
---

# Glossary

The vocabulary of the project, one term per concept. Add a term with
`r2 glossary add "Name: definition"`.

---

## Admin level

The administrative order of a region within its country: 0 country, 1 first-order ISO subdivision, 2 the next order, NULL for regions that are not administrative. It comes from admin_levels by subdivision type, or from the owning provider for non-ISO systems, never from depth.

- avoid: level, depth
- related: Partition
- code: dev/adr/0011-hierarchies-admin-levels-and-build-time-fill-policies.md

## Alias

A string that resolves to a canonical region id. Its kind is former_code, former_name, successor, iso3166_2_dual, legacy_0x or alternate_code, and it belongs to the provider that owns the target id.

- avoid: synonym
- related: Region id, Former code
- code: dev/adr/0005-region-id-grammar-and-stability-code-system-tags-append-only-ids-retire-never-delete.md

## City

an urban centre by the Degree of Urbanization, a dense cluster of at least 50,000 people drawn from a population grid, which ignores administrative borders (region type city, id XX-WUP:<code>, source WUP). It has no partition parent (REQ-55 exemption) and its country is linked through the overlay wup_country.

- avoid: municipality, agglomeration
- related: Country group, Overlay, Region
- code: packages/mundi-data-un/wup/prepare.py

## Code system

A set of codes issued by one authority for one kind of region, identified in region ids by its tag (MUN, CIR, M49). ISO 3166 is the code system of the spine and uses the bare CC-suffix form.

- avoid: code type, id type
- related: Namespace, Region id
- code: dev/spec/region-id-grammar-and-spine-data-model.md

## Country group

a region of type country_group (for example a WESP group, id XX-WESP:LDC) that is a set of countries, not an area. It has no partition parent (REQ-55 exemption) and its members are linked through an overlay relation of the owning package.

## Distribution

A PyPI package that ships one or more providers (mundi-data-un ships wpp and wesp). Distributions start per publisher and may split without renaming any provider.

- avoid: plugin
- related: Provider
- code: dev/adr/0008-provider-ids-per-dataset-distributions-per-publisher.md

## Former code

An alias of kind former_code: a code an authority used for a region before recoding it (IN-OR for IN-OD). The spine curates these by hand in former_codes.csv, with a cited source per row.

- related: Alias, Retired region
- code: dev/spec/region-id-grammar-and-spine-data-model.md

## Namespace

The literal prefix plus fixed shape that holds the ids of one code system (BR-MUN: followed by 7 digits). Each namespace is owned by exactly one provider, and two namespaces overlap only when their prefixes are equal.

- avoid: id pattern, regex
- related: Code system, Provider
- code: dev/adr/0005-region-id-grammar-and-stability-code-system-tags-append-only-ids-retire-never-delete.md

## Overlay

A relation in which a child may have several parents or the children do not cover the parent (continent, sovereignty). Aggregating an additive column over an overlay raises an error.

- related: Partition
- code: dev/adr/0011-hierarchies-admin-levels-and-build-time-fill-policies.md

## Partition

A relation in which every child has exactly one parent and the children cover the parent, so additive values may be summed over it (default, municipality to CIR).

- related: Overlay, Admin level
- code: dev/adr/0011-hierarchies-admin-levels-and-build-time-fill-policies.md

## Provenance record

A row of _mundi_prov holding source_id, reference date and method (observed, projected, estimated, derived). Every data row points to one through its integer _prov column.

- avoid: source columns
- related: Reference date
- code: dev/adr/0007-contract-between-the-core-and-data-packages.md

## Provider

A dataset exposed to mundi under a fixed provider id (wpp, dtb, mundi for the spine). It owns its columns, its namespaces and the aliases of its ids, and its id never changes when it moves between distributions.

- avoid: plugin, source
- related: Distribution, Namespace
- code: dev/adr/0008-provider-ids-per-dataset-distributions-per-publisher.md

## Reference date

The date a value describes, recorded in the value's provenance record. It is an explicit build input, never the clock of the machine that builds.

- avoid: current value, now
- related: Provenance record
- code: dev/adr/0007-contract-between-the-core-and-data-packages.md

## Region

An area of the world that has a region id: the world, a continent, an M49 area, a country, an ISO subdivision, or a unit of another code system such as a municipality or a health region.

- avoid: place, locality
- related: Region id, Code system
- code: dev/adr/0005-region-id-grammar-and-stability-code-system-tags-append-only-ids-retire-never-delete.md

## Region id

The canonical string that identifies one region forever, following the grammar of ADR 0005 (BR, BR-DF, BR-MUN:5300108, XX-M49:002). It is never reused and never derived from row order.

- avoid: mundi code, key
- related: Region, Alias, Namespace
- code: dev/spec/region-id-grammar-and-spine-data-model.md

## Retired region

A region with valid_to set. It keeps its id forever, is hidden from default queries, and stays reachable by id or by regions(valid_at=...).

- avoid: deleted region, obsolete region
- related: Region id, Former code
- code: dev/adr/0005-region-id-grammar-and-stability-code-system-tags-append-only-ids-retire-never-delete.md

## Snapshot

The set of provider files a process opens on first use and keeps reading for the rest of its life, so one process never mixes data versions.

- avoid: cache, session
- related: Provider
- code: dev/adr/0003-processed-data-ships-as-read-only-sqlite-per-distribution-with-a-snapshot-connection-policy.md

## Spine

The identity data every install has, shipped in the distribution mundi-spine under provider id mundi: the world, continents, M49 areas, ISO 3166-1/2/3, user-assigned codes, the default hierarchy, admin levels and identity aliases.

- avoid: core data, base table
- related: Provider, Region id
- code: dev/adr/0006-mundi-spine-is-its-own-distribution-with-its-own-version.md

## Universe

The key a provider table is indexed by: region (id) or historic (id, year), declared per column in _mundi_columns.

- related: Reference date
- code: dev/adr/0007-contract-between-the-core-and-data-packages.md
