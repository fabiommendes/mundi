---
type: issue
status: todo
tags: [m8, data]
relatedTo: [recipe-packages-data-built-on-the-machine-of-the-user]
kind: task
milestone: M8
created: 2026-12-17
creator: Coordinator
---

# mundi-data-china: nbs recipe from the 2020 census

The first recipe package. Needs the issue on building a provider on the machine of the user.

## Acceptance criteria
- Population by sex and age of China and its provinces, from the tables of the 2020 census, read from the xls files of the National Bureau of Statistics.
- Neither git nor the wheel contains a figure of the source, tests included.
- The terms of the source are read again before the release, and the README says what the user may do with the result.
- The maintainer runs the real build and compares it with the source before a release.
