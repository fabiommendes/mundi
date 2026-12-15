---
type: note
status: open
kind: research
created: 2026-12-15
creator: Coordinator
---

# Handoff after the first release: where M3 starts

State on 2026-12-15. M2 is released.

On PyPI, each installed from there and tested: `mundi` 1.0.0a1, `mundi-spine` 2026.11.0, `mundi-data-un` 2026.11.0 (`wpp`, `wesp`). `pip install mundi` still gives 0.2.3, because 1.0.0a1 is a pre-release.

How a release works now:

- The repository is `fabiommendes/mundi`. `pydemic/mundi` and `pydemic/mundi-demography` are archived and point to it.
- Pushing a tag `<package>/v<version>` publishes it, with no manual approval (the human's decision). CI runs the full check first. Dry run: `gh workflow run release.yml`.
- PyPI accepts one pending publisher per (owner, repository, workflow, environment). A new distribution, such as `mundi-data-ibge`, has to be registered by the human, one at a time, each published before the next is registered. The environment `pypi` accepts only the tags of the three current packages: add the pattern of the new one there and in `release.yml`.

First steps of M3 (ADR 0013: `mundi-data-ibge` with `dtb`, `ibgepop`, `censo2022`; `mundi-data-datasus` with `susterr`):

1. Set `previous_release = "2026.11.0"` in `packages/mundi-spine/build/config.toml` before the next spine version.
2. Raise with the human the DATASUS licence risk (CC BY-ND, C0013.3) before shipping `susterr`.
3. Write the M3 issues, then start with `dtb`: the other three need its municipalities.

After M3, the order is M4 (maps), M5 (World Bank), M6 (Factbook). The raw Factbook (291 MB) is only in the `development` branch of the archived `pydemic/mundi`; its page for Brazil is dated December 2018, so M6 starts by looking for the last archived edition.
