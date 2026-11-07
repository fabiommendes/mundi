---
type: adr
status: proposed
tags: [phase-1, committee]
created: 2026-11-07
creator: Architecture
---

# Column naming: qualified names, reserved identity names, explicit binding

Source: RFC D4.1, revision 2 R8, revision 3 S4 (findings F6, R7).

## Context

Several providers export the same concept: `population` from `wpp` and `dtb`, `income_group` from `wesp` and `wdi`. Implicit precedence (install order, "more specific wins", a config file) makes the same line of code return different numbers on two machines, which is F5 moved to runtime. An error on ambiguity means installing a package can break code that uses short names (R7). In the kwargs DSL, `regions(un.x=...)` is not valid Python.

## Options considered

- Implicit precedence.
- Error on ambiguity.
- Error on ambiguity plus explicit binding.

## Decision

- Every column has a qualified name, `<provider>.<column>`, which always works.
- A short name resolves only when exactly one enabled provider exports it. Otherwise, using it raises an error that lists the candidates. The error happens at use time and never at import.
- Reserved identity names cannot be exported by any provider, and an attempt fails the build: `name`, `name_key`, `type`, `subtype`, `parent_id`, `country_id`, `admin_level`, `short_code`, `long_code`, `numeric_code`, `valid_from`, `valid_to`, `geometry`, plus the DSL operator names.
- An explicit binding picks a provider:
  - for the whole process: `mundi.bind(income_group="wesp.income_group")`;
  - for one call: the `bind={...}` argument.
- `MUNDI_STRICT_NAMES=1` turns every short name into an error, so libraries can use it in CI. The documentation requires qualified names in library code.
- DSL syntax is `provider__column[__operator]`, parsed from the right. The last segment is an operator when it is in the closed set. The first segment is a provider when it matches an installed provider id. The dict form `**{"wpp.population__gt": n}` is equivalent.

## Consequences

- Answers never depend silently on what is installed.
- Installing a package can turn a working short name into an error. The fix is one explicit edit.
