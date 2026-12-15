---
type: adr
status: accepted
tags: [phase-1, committee]
created: 2026-11-07
decided: 2026-11-07
creator: Architecture
---

# Column naming: qualified names, reserved identity names, explicit binding

Source: RFC D4.1, revision 2 R8, revision 3 S4 (findings F6, R7).

Amended in committee round 5 (Breaker B12, B14).

Amended in committee round 7 (Breaker C0009.1, C0009.2).

Amended in committee round 12 (D8: column names unique per (provider, universe)).

Amended on acceptance of RFC `reading-historic-id-year-columns` (short names and bindings resolve within one universe).

## Context

Several providers export the same concept: `population` from `wpp` and `ibgepop`, `income_group` from `wesp` and `wdi`. Implicit precedence (install order, "more specific wins", a config file) makes the same line of code return different numbers on two machines, which is F5 moved to runtime. An error on ambiguity means installing a package can break code that uses short names (R7). In the kwargs DSL, `regions(un.x=...)` is not valid Python.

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
- Column names and provider ids may not contain `__` and may not equal an operator name. The build checks both (B14).
- A qualified name whose provider is not installed raises an error that names the distribution to install (from the core's first-party table) or says "no provider 'x' installed", never "unknown column" (B14).
- Examples in the documentation and the README use qualified names (`wpp__population__gt`) or `bind`. `population` becomes ambiguous once WDI is installed in M5 (B12).
- DSL syntax is `provider__column[__operator]`, parsed from the right. The last segment is an operator when it is in the closed set. The first segment is a provider when it matches an installed provider id or an id in the core's first-party table, so `wdi__population__gt` without WDI installed gives the "install mundi-data-worldbank" error, not a column lookup (C0009.2). The dict form `**{"wpp.population__gt": n}` is equivalent.

- Within one provider a column name is unique per universe (region, historic) (committee D8, round 12). `<provider>.<column>` reads the region-universe column unless the call selects the historic universe (`year=`, see RFC `reading-historic-id-year-columns`). The core enforces this at import; the validator rule matches.
- Short names and bindings resolve within the universe the call selects: historic with `year=`, region without it. Ambiguity and strict mode apply inside that universe. A name or a binding target that exists only in the other universe raises `ValueError` naming it, with no fallback. `mundi.bind` accepts a target that exists in either universe.

## Consequences

- Answers never depend silently on what is installed.
- Installing a package can turn a working short name into an error. The fix is one explicit edit.
