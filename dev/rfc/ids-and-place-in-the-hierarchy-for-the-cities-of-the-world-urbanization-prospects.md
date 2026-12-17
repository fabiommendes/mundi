---
type: rfc
status: accepted
tags: [phase-2, data]
relatedTo: [0014-phase-2-data-sources-cldr-hdr-wgi-ibgegdp-and-wup]
created: 2026-12-17
decided: 2026-12-17
creator: Coordinator
---

# Ids and place in the hierarchy for the cities of the World Urbanization Prospects

## Problem

mundi has population below the country only for Brazil. ADR 0014 accepts the World Urbanization Prospects 2025 (`wup`) as the source for the cities of the world, but mundi has no ids for cities, no region type for them, and no rule for a region that lies inside a country without covering it together with its siblings.

## The source, checked on 2026-12-17

- `WUP2025-DB-DEGURBA-Cities-Population-Surface-Data.csv.gz`, from the download page of https://population.un.org/wup/, 58.7 MB, CC BY 3.0 IGO.
- 16,828 cities in 194 countries, 1975 to 2050, one row per city and year. Population, area, built-up area, the coordinates of the centre weighted by population, a flag for capitals, and a plausibility of the population (high, moderate, low).
- A city is an urban centre by the Degree of Urbanization: a dense cluster of at least 50,000 people, drawn from a population grid. It ignores administrative borders. Earlier editions used the definition of each country, so their numbers do not compare.
- A city has rows only for the years in which it reaches 50,000 people. 12,138 cities have 2025; 4,690 have only other years, 3,637 of them only after 2025.
- Each city has one integer code, unique in the world, and one country. Codes go up to 21639.
- Names repeat inside a country: 190 names in 2025, such as Campo Grande and Planaltina in Brazil.
- The numbers differ from the administrative ones, and from the older editions. São Paulo has 18.9 million people here. The municipality has about 12 million, and São Gonçalo is a city of its own, apart from Rio de Janeiro.

## Constraints

- Ids are the codes of the authority, append-only, never reused (ADR 0005).
- Every package region needs a parent in a partition, unless its type is exempt (REQ-55). Today only `country_group` is.
- An additive column must not be summed over an overlay (ADR 0011).
- 10 MB per CSV, 25 MiB installed and 50 MB committed per distribution.

## Proposal

1. **Id.** `XX-WUP:<code>`, 1 to 5 digits, the code of the source verbatim: `XX-WUP:7303` is São Paulo. The scope is `XX` because the codes are unique in the world. `country_id` is the country, so `regions(country="BR", type="city")` works.
2. **Type.** A new region type `city`, with `admin_level` null. The glossary gets the term City: "an urban centre by the Degree of Urbanization, which ignores administrative borders. Avoid: municipality, agglomeration".
3. **Place in the hierarchy.** An overlay `wup_country` from city to country, declared by `wup`. REQ-55 exempts `city` from the partition, as it does `country_group`: cities do not cover their country. The relation is an overlay, so `aggregate` refuses to present the sum of the cities as the population of the country.
4. **No link to Brazilian municipalities.** A city crosses municipal borders and the source gives no table of members. A link needs the geometry and belongs to another proposal.
5. **Next editions.** The source does not promise stable codes. When a new edition comes, a code keeps its id only if country, name and position (within 10 km) agree. A code that now refers to another city gets `~YYYY`, and one that disappears is retired. The build fails until a curated table answers each difference.
6. **Cities that are not in the present.** A city that reaches 50,000 people only in a projection is a region like the others, without a value in the region universe. It has values in the historic universe.
7. **Columns.** Region universe, 2025: `population`, `area`, `density`, `built_up_area`, `latitude`, `longitude`, `is_capital`, `population_plausibility`. Historic universe: `population` and `area`.

## Decision for the human: which rows to ship

Measured with id, year, population and area, in one SQLite table:

| Option | Cities | Rows | CSV | SQLite |
| --- | --- | --- | --- | --- |
| (a) All cities, every year, 1975-2050 | 16,828 | 779,718 | 22.9 MB | 25.6 MiB |
| (b) All cities, every year, 1975-2025 | 13,191 | 439,711 | 12.9 MB | 14.4 MiB |
| (c) All cities, every five years, 1975-2050 | 16,828 | 169,406 | 4.9 MB | 5.6 MiB |
| (d) Cities that reached 300,000, every year | 2,009 | 147,934 | 4.5 MB | 4.9 MiB |

The recommendation is (c). It fits in `mundi-data-un` next to `wpp`, `wesp` and `hdr`, keeps the small cities, which no other provider has, and keeps the projections. The years between are smooth: population between two steps can be interpolated with little error. (a) alone breaks the budget of the distribution. (b) and (d) fit, but lose the projections or the small cities.

## Open questions

- Q1 (human). Option (a), (b), (c) or (d).
- Q2 (human). Ship projections of cities that do not exist yet as cities (3,637)? The proposal says yes, through item 6.
- Q3. Does the method of the source estimate only every five years and interpolate the rest? If so, (c) loses nothing. To check in the methodology report before the implementation.

---
by: Coordinator

The human accepted the recommendations on 2026-12-17.

- Q1: option (c), all cities, every five years, 1975 to 2050.
- Q2: yes, the cities that reach 50,000 people only in a projection are shipped, as item 6 says.
- Q3: checked on the file. For 610,312 city-years between two five-year steps, the linear interpolation of population and of area gives the value of the source (largest relative difference 0.00001 at the 99th percentile, 0.0000 when rounded at the maximum). So option (c) loses no information, except for the years between the first or last row of a city and the next step.
