---
type: rfc
status: accepted
tags: [data, core]
relatedTo: [census-and-household-survey-sources-by-country]
created: 2026-12-17
decided: 2026-12-17
creator: Coordinator
---

# Recipe packages: data built on the machine of the user

## Problem

Some sources allow anyone to download and use the data but do not let mundi publish it. The first case is the 2020 census of China. The terms of the National Bureau of Statistics say "You are allowed to download and use the statistical data on this website", and forbid to "Allow others to continue to reprint and quote the content of this website without authorization": https://www.stats.gov.cn/english/nbs/200701/t20070104_59236.html. A wheel with the processed tables under an open licence does the second.

mundi can ship the recipe and not the data: the user runs one command, which downloads from the publisher and builds the tables on their machine.

This is a reading of the terms, not legal advice.

## What exists

- `sources.toml` pins each file by sha256, `mundi_build.sources.fetch` downloads it into the cache, `prepare.py` turns it into CSV, and `mundi-build` turns the CSV into `data.sqlite`. Today all of it runs on the machine of the maintainer.
- The core reads providers from entry points of installed packages. `MUNDI_PROVIDERS_PATH` reads a file from anywhere, but it replaces the entry points, so it cannot add one provider to the others.
- The tables of the census of China open without a key. Eight were tried on 2026-12-17 and all exist as xls. `A0101.xls` has households and population by sex for the provinces.

## Proposal

1. **Recipe package.** `mundi-data-china` ships `sources.toml`, the curated tables (codes of the provinces, columns), the schemas and the prepare code. It has no figure of the source, neither in the wheel nor in git, tests included.
2. **One explicit command.** `mundi build nbs` shows the publisher, the address and the terms, downloads, checks the hashes and writes `data.sqlite` into the data folder of the user. Nothing is downloaded on import or on `select`: the core stays offline.
3. **Discovery.** The core also looks in that folder, after the entry points. An installed provider wins over a built one with the same id. A column of a provider that was not built raises an error that says which command to run.
4. **Dependencies.** The build needs `mundi-build`, pandas and an xls reader. They are an extra, `mundi-data-china[build]`, so the core keeps its dependencies.
5. **Checks.** Tests use invented fixtures. The maintainer runs the real build by hand before a release, because CI does not download data (ADR 0001).
6. **Licence status.** A new value, `local-only`. A package with a source of this status fails the release check if its wheel contains a data file.

## Costs

- Each user depends on the site of the publisher. When an address or a file changes, the build stops with a hash error until a new version of the package.
- The result is not identical to a tested artefact: versions of pandas may differ. The hash of the canonical dump can be shipped and compared, since it reveals no data.
- The core gains a folder, a command and an error message. This is the largest part of the work, and it is done once.

## Other sources it would open

- Uruguay: the census microdata may be used but not redistributed.
- Peru, Guatemala, Bolivia and Honduras: no licence was found. The same recipe works, after reading each site again.
- Not IPUMS, LIS nor Nigeria: they need an account or a signed agreement per person. A key of the user could be supported later.

## Alternatives

- Write to the bureau and ask for permission. It costs one letter and can run in parallel.
- Ship only COD-PS. It has no dataset for China.
- Use the national totals of `wpp` and `wdi`. They exist today and have no provinces.

## Open questions

- Q1 (human). Accept the recipe packages, with the change in the core?
- Q2 (human). When: after COD-PS, or after the United States and Mexico?

---
by: Coordinator

The human accepted this RFC on 2026-12-17 (option a): recipe packages are built right after the COD-PS provider (ADR 0015) and before the packages of the United States and Mexico. China is the first one.
