---
type: issue
status: backlog
tags: [data]
relatedTo: [ids-and-place-in-the-hierarchy-for-the-cities-of-the-world-urbanization-prospects]
kind: task
priority: low
created: 2026-12-17
creator: Coordinator
---

# wup: match the city codes of a new edition with the published ids

Item 5 of the RFC is not implemented, because there is only one edition. To do before the source of `wup` is replaced by the next one.

## Acceptance criteria
- `prepare.py` compares the new file with the committed `region` table: a code keeps its id only if country, name and position (within 10 km) agree.
- A code that now refers to another city gets `~YYYY`, and one that disappears is retired.
- The build fails until a curated table answers each difference.
