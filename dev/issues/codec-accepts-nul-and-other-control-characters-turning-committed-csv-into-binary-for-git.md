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

# codec accepts NUL and other control characters, turning committed CSV into binary for git

The codec accepts control characters in strings, NUL included. A committed CSV with a NUL is treated by git as binary, so the diff that ADR 0004 relies on disappears ("Binary files differ"). Other C0 controls (U+0001..U+001F except the escaped CR/LF, plus U+007F) make diffs unreadable.

```python
encode(pd.DataFrame({"id": pd.array(["a"], dtype=string_dtype()),
                     "v": pd.array(["x\x00y"], dtype=string_dtype())}), s)
# b'id,v\na,x\x00y\n'  accepted; decode returns it unchanged
```

Expected: `_format_string` and `_parse_text` refuse C0 controls other than CR/LF (which are escaped) and DEL, with the table, row and column in the error. Tab can stay allowed if wanted, but decide it explicitly.
