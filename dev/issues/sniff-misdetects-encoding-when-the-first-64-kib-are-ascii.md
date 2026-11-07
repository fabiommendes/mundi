---
type: issue
status: backlog
tags: [breaker, m1, wave1]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
---

# sniff misdetects encoding when the first 64 KiB are ASCII

`sniff()` reads only the first 64 KiB. A file whose first 64 KiB are ASCII and which later holds ISO-8859-1 bytes is sniffed as `utf-8`. Reading it with that encoding then fails, or with `errors="replace"` silently corrupts names.

```python
Path("late.csv").write_bytes(b"id;name\n" + b"1;abc\n" * 12000 + "2;São\n".encode("latin-1"))
S.sniff("late.csv")  # SniffResult(encoding='utf-8', ...)  -- wrong
```

DATASUS tables (ISO-8859-1 in 2015, cp1252 in 2023) put codes in the first columns. Long ASCII stretches are plausible.

Expected: when the sample decodes as ASCII-only UTF-8, validate the whole file as UTF-8 (streaming) before answering `utf-8`. Otherwise fall back to the cp1252/latin-1 rule.
