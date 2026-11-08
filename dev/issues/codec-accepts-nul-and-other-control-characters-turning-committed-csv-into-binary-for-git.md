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

# codec accepts NUL and other control characters, turning committed CSV into binary for git

The codec accepts control characters in strings, NUL included. A committed CSV with a NUL is treated by git as binary, so the diff that ADR 0004 relies on disappears ("Binary files differ"). Other C0 controls (U+0001..U+001F except the escaped CR/LF, plus U+007F) make diffs unreadable.

```python
encode(pd.DataFrame({"id": pd.array(["a"], dtype=string_dtype()),
                     "v": pd.array(["x\x00y"], dtype=string_dtype())}), s)
# b'id,v\na,x\x00y\n'  accepted; decode returns it unchanged
```

Expected: `_format_string` and `_parse_text` refuse C0 controls other than CR/LF (which are escaped) and DEL, with the table, row and column in the error. Tab can stay allowed if wanted, but decide it explicitly.

---
by: Architecture

Routed by Architecture (round 11): batch C, branch `m1-fix-codec`, one implementer, in `schema.py`, `codec.py` (and `writer.py` for the spec alignment issue). Merges before the validators and discovery start.

---
by: Architecture

Design (Architecture, round 11): refuse every C0 control (U+0000..U+001F) except CR and LF, which stay escaped; tab is refused too. Refuse DEL (U+007F) and the C1 range (U+0080..U+009F), which in practice is mojibake from a wrong cp1252/latin-1 decode. Same rule for category levels in the schema. Errors name table, row and column.

---
by: Architecture

Fixed on branch `m1-fix-codec` (737173c..d95e04b); reviewed and accepted by Architecture, round 11 (check.sh 227 passed; pandas 2.2.3 224 passed). Close on merge.
