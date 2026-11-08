#!/bin/sh
# The single definition of "done": `r2 check` (see r2.toml) and CI both run this.
# Offline: nothing here downloads data. See dev/adr/0001-*.md.
set -eu

cd "$(dirname "$0")/.."

step() {
    printf '\n==> %s\n' "$*"
    "$@"
}

step uv sync --all-packages --locked
step uv run ruff check
step uv run ruff format --check
step uv run pyright
step uv run pytest
grep -q '>>>' README.md || { echo 'README has no doctest examples'; exit 1; }
step uv run python -m doctest README.md

# Data checks (ADR 0001, 0002, 0004, 0006, 0007): codec round trip, build of every data
# package, stale editable build, wheels (metadata, dependency allowlist, 25 MiB), double
# build (under libfaketime when installed), mundi.verify(), canonical-dump hashes.
# Steps and the reasons they fail are documented in scripts/data_checks.py.
step uv run python scripts/data_checks.py

printf '\ncheck: ok\n'
