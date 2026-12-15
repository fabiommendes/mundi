---
type: issue
status: completed
tags: [m2, tests]
kind: defect
priority: low
milestone: M2
created: 2026-12-15
creator: Coordinator
closed: 2026-12-15
---

# The 200 ms select test fails on a loaded machine

`tests/test_reads_performance.py::test_select_of_50k_ids_takes_under_200_ms` measures wall time against a fixed limit. With other jobs running (load average 45 on 2026-12-15) it took 0.21-0.28 s and failed, on `main` as well as on a branch that does not touch the core. It passes on an idle machine. `scripts/check.sh` stops at the first failure, so the README doctests and the data checks do not run either. A shared CI runner can hit the same problem.

Options: measure CPU time (`time.process_time`) instead of wall time, or compare with a reference read timed in the same run. Raising the limit only moves the problem.

---
by: Coordinator

Decided: measure CPU time (`time.process_time`) in the three tests of the file and keep the limits.

---
by: Coordinator

Done in 46d2b14: the tests measure CPU time, limits unchanged.
