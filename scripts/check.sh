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

# Data checks from ADR 0001 that do not exist yet (they arrive with M1 and M2):
#   - build every package from its committed tables
#   - byte round-trip of the CSV codec
#   - reproducibility double build
#   - mundi.verify() across the workspace
#   - wheel installed-size budget

printf '\ncheck: ok\n'
