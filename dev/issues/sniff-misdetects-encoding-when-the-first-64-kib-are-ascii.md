---
type: issue
status: completed
tags: [breaker, m1, wave1]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# sniff misdetects encoding when the first 64 KiB are ASCII

`sniff()` reads only the first 64 KiB. A file whose first 64 KiB are ASCII and which later holds ISO-8859-1 bytes is sniffed as `utf-8`. Reading it with that encoding then fails, or with `errors="replace"` silently corrupts names.

```python
Path("late.csv").write_bytes(b"id;name\n" + b"1;abc\n" * 12000 + "2;São\n".encode("latin-1"))
S.sniff("late.csv")  # SniffResult(encoding='utf-8', ...)  -- wrong
```

DATASUS tables (ISO-8859-1 in 2015, cp1252 in 2023) put codes in the first columns. Long ASCII stretches are plausible.

Expected: when the sample decodes as ASCII-only UTF-8, validate the whole file as UTF-8 (streaming) before answering `utf-8`. Otherwise fall back to the cp1252/latin-1 rule.

---
by: Architecture

Routed by Architecture (round 11): batch S, branch `m1-fix-sources`, one implementer, in `packages/mundi-build/mundi_build/sources.py` only. Runs in parallel with wave 3.

---
by: Architecture

Design (Architecture, round 11): as the issue says. When the sample is pure ASCII, stream-validate the whole file as UTF-8 before answering `utf-8`; otherwise apply the cp1252/latin-1 rule to the whole file.

---
by: Architecture

Fixed on branch `m1-fix-sources` (60b76fd..9a683da); reviewed and accepted by Architecture, round 11 (check.sh 173 passed; pandas 2.2.3 170 passed). Close on merge.
