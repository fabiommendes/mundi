---
type: issue
status: todo
tags: [m8, core]
relatedTo: [recipe-packages-data-built-on-the-machine-of-the-user]
kind: task
milestone: M8
created: 2026-12-17
creator: Coordinator
---

# Core: build a provider on the machine of the user (recipe packages)

Items 2 to 4 and 6 of the accepted RFC on recipe packages. Starts after the `codps` provider is merged.

An ADR comes first, with: the data folder of the user, how discovery adds a built provider to the installed ones, what happens when the versions of the core, the recipe and the built file differ, and the licence status `local-only`.

## Acceptance criteria
- `mundi build <provider>` shows the publisher, the address and the terms, downloads, checks the hashes and writes the data file. A failed build leaves the previous file in place.
- Import and `select` never use the network.
- An installed provider wins over a built one with the same id.
- A column of a provider that was not built raises an error with the command to run.
- The release check fails when a wheel with a `local-only` source contains data.
- Tests use invented fixtures and no network. `r2 check` passes.
