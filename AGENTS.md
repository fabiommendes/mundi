# mundi

Mundi is a Python library that exposes data about countries and sub-regions of
the world (identity, hierarchy, demography, healthcare, geography and more)
through a convenient pandas-based interface. This repository is a monorepo: the
`mundi` core lives at the root, and the data packages (`mundi-data-*`) and the
legacy siblings being absorbed live under `packages/`.

## Language

Level 3 (general-purpose public library, see
`~/git/tools/tooling-root/dev/adr/0002-idioma-dos-repositorios.md`): every file
in the repository is written in English, including `dev/`, ADRs, RFCs, specs,
issues, notes, code comments and user docs. The conversation with the human is
in Portuguese (pt-BR).

## Commands

- `r2 check`: the one command that says a change is done (tests, lint, types),
  declared as `[commands.check]` in `r2.toml`. Not configured yet: the
  committee defines it with the first ADR on tooling.

## Rules

- State lives in r2 files (`dev/adr`, `dev/rfc`, `dev/spec`, `dev/issues`,
  `dev/notes`, `GLOSSARY.md`) and is changed through the `r2` commands, never
  by editing those files directly.
- Raw data sources (CIA Factbook HTML, census dumps, shapefiles) never enter
  git nor a PyPI package. They are downloaded on demand into an ignored folder.
  Only processed, versioned data ships in `mundi-data-*` packages.
- Before naming a new concept, run `r2 glossary find` and use the term it
  gives back; propose new domain terms instead of adding them silently.

## Standing orders

- Keep `.gitignore` covering build artifacts, venvs and downloaded sources.
- The placeholder dotfiles at the root (`.bashrc`, `.gitmodules`, ...) are
  sandbox artifacts, not part of the project: ignore them, never edit them.
