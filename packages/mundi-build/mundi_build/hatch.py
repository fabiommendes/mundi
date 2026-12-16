"""Hatchling hooks that build ``data.sqlite`` for a mundi data package (ADR 0001, 0003, 0006).

Two plugins are registered under the ``hatch`` entry point group by ``mundi-build``, both
named ``mundi``: a build hook that writes ``data.sqlite`` from the committed tables and
ships it in the wheel, and a metadata hook that sets
``Requires-Dist: mundi-spine>=<spine_version>``. Every data package reuses them. A package
``pyproject.toml`` looks like this::

    [build-system]
    requires = ["hatchling", "mundi-build"]
    build-backend = "hatchling.build"

    [project]
    name = "mundi-data-un"
    version = "2026.11.0"            # the data CalVer (ADR 0007), static
    requires-python = ">=3.12"
    dynamic = ["dependencies"]       # filled by the metadata hook

    [tool.hatch.build.targets.wheel]
    packages = ["mundi_data_un"]
    dev-mode-dirs = ["."]            # editable installs add the project dir to sys.path
    exclude = [                      # required, see "Required excludes" below
        "/mundi_data_un/**/*.csv",
        "/mundi_data_un/**/*.schema.toml",
        "/mundi_data_un/**/*.tmp",
        "/mundi_data_un/**/*-journal",
        "/mundi_data_un/data.sqlite",
    ]

    [tool.hatch.build.targets.sdist]
    exclude = [                      # required
        "/mundi_data_un/**/*.tmp",
        "/mundi_data_un/**/*-journal",
        "/mundi_data_un/data.sqlite",
    ]

    [tool.hatch.build.hooks.mundi]   # enables the build hook, no options here
    [tool.hatch.metadata.hooks.mundi]  # enables the metadata hook

    [project.entry-points."mundi.data"]
    wesp = "mundi_data_un"

    [tool.mundi]
    provider = "wesp"                # required
    import_package = "mundi_data_un"  # required: where data.sqlite goes
    schema_dir = "data"              # default "data", relative to the project root
    data_dir = "data"                # default "data"
    sources = "build/sources.toml"   # default; may be absent when nothing is downloaded
    spine_version = "2026.11.0"      # CalVer of the spine it was built against; omit for the spine
    spine_root = "../mundi-spine"    # spine package to validate against; required with spine_version
    dependencies = ["mundi>=1.0.0a0,<2"]   # static dependencies, merged with the spine bound

    [tool.mundi.built_against]       # optional: dist -> version, stored in _mundi_meta
    mundi-spine = "2026.11.0"

    [tool.mundi.dependency_roots]    # optional: dist -> path, see "Dependencies"
    mundi-data-ibge = "../mundi-data-ibge"

    [tool.mundi.dropped_thresholds]  # optional: source -> largest fraction of dropped rows
    datasus-2026-06 = 0.01           # see "Dropped rows"; a provider key

Several providers in one distribution (ADR 0007, 0008). The distribution-wide keys
(``spine_version``, ``spine_root``, ``built_against``, ``dependency_roots``,
``dependencies``) stay in ``[tool.mundi]`` and each provider is a ``[[tool.mundi.providers]]`` entry with its own
``provider``, ``import_package`` (dotted, e.g. ``mundi_data_un.wesp``), ``schema_dir``,
``data_dir`` and ``sources``::

    [project.entry-points."mundi.data"]
    wpp = "mundi_data_un.wpp"
    wesp = "mundi_data_un.wesp"

    [tool.mundi]
    spine_version = "2026.11.0"
    spine_root = "../mundi-spine"

    [[tool.mundi.providers]]
    provider = "wpp"
    import_package = "mundi_data_un.wpp"
    schema_dir = "wpp/schema"
    data_dir = "wpp/data"
    sources = "wpp/sources.toml"

    [[tool.mundi.providers]]
    provider = "wesp"
    import_package = "mundi_data_un.wesp"
    schema_dir = "wesp/schema"
    data_dir = "wesp/data"
    sources = "wesp/sources.toml"

The single form above stays valid (the spine uses it); mixing the two in one file is an
error. ``read_configs`` returns one ``PackageConfig`` per provider and ``read_config(root,
provider=None)`` the one that is named (or the only one). The build hook writes one
``data.sqlite`` per provider at ``<import_package path>/data.sqlite``, each through the
same pipeline (``build_package(root, provider=...)``; ``build_distribution`` builds all).
Two providers cannot share an id, an import package or a ``data_dir``. Every provider
needs a ``mundi.data`` entry point named after it whose value is its ``import_package``.
The wheel has one ``Requires-Dist: mundi-spine>=<spine_version>``; ``check_metadata``
checks every provider file in it. For the required excludes a recursive pattern declared
for a parent package (``/mundi_data_un/**/*.csv``) covers its subpackages, while
``data.sqlite`` is excluded recursively from the top-level package.

``[tool.mundi]`` rejects unknown keys. ``package`` and ``data_version`` come from
``[project]``. ``spine_version`` becomes both ``_mundi_meta.built_against_spine`` and the
``Requires-Dist`` bound, so the two cannot disagree. ``mundi-spine`` must not be listed in
``dependencies``. The spine itself (``provider = "mundi"``) omits ``spine_version`` and
gets no bound.

``spine_root`` is the path, relative to the package root, of the spine package whose
committed tables this package is built against. It is required when ``spine_version`` is
set (a package cannot be built without the spine data it claims) and forbidden for the
spine itself. The build reads the spine's own ``pyproject.toml`` with ``read_config``;
its ``[project] version`` must equal ``spine_version``. It loads the spine's committed
tables and hands the spine ids, namespaces, relations, reserved tags and the ``region``
and ``relation`` frames to ``validate``. ``mundi-spine`` in ``built_against`` must equal
``spine_version`` (``_mundi_meta`` records one spine version). A wheel built from an sdist
needs the spine directory at the same relative path, so data package sdists build only
inside the monorepo.

Dependencies. A package whose rows use ids of another data package declares it in two
tables: ``built_against`` gives the version and ``dependency_roots`` the path, relative to
the package root. Each needs the other, and the version must equal the ``[project]
version`` found at the path. Every provider there that has a ``region`` table is loaded
with the spine: its ids, namespaces, relations, regions and edges become known to
``validate`` and to the fills. The metadata hook adds ``Requires-Dist: <dist>>=<version>``,
so the distribution must not be listed in ``dependencies``.

A provider that uses ids of another provider of its own distribution lists it in the
provider key ``depends_on`` (``depends_on = ["dtb"]``). Its ``_mundi_meta.built_against``
then also records its own distribution, which is where the core looks for the ids.

``_mundi_refs`` gets the foreign region ids of the identity and data tables: every
``id``, ``child``, ``parent`` and ``country_id`` value that is not a region of the
provider. The core disables a provider whose refs do not resolve (ADR 0006).

Dropped rows. ``_dropped.csv`` in ``data_dir`` (``schema.DROPPED_SCHEMA``) lists the source
rows left out for lack of an id; they go to ``_mundi_dropped``. ``dropped_thresholds`` is a
provider key that gives, per source, the largest fraction of its rows that may be dropped.
A source without an entry tolerates none (ADR 0007).

Validation. ``build_package`` runs read config, ``load_tables``, ``validate``,
``Report.raise_for_errors``, ``fill.apply_fills``, ``validate`` again when a fill added rows,
``writer.build``. Errors abort the build with a
``PackageError`` carrying the ``ValidationError`` message, which names the rule ids.
Warnings (``not_checked``) are emitted as ``MundiBuildWarning`` through
``warnings.warn``, so hatch shows them. ``spine=True`` when ``provider == "mundi"``.

``_mundi_meta.edge_hash`` is ``edge_hash`` of the spine's ``relation`` table: the spine
computes it from its own loaded table, a package from the table of ``spine_root`` (the
spine it is built against). It is NULL when that table does not exist.

``SOURCE_DATE_EPOCH`` sets the build time. Wheel builds require it and fail without it;
the build reads neither git history (a shallow clone and a full checkout would give
different wheels) nor the clock. An editable build uses it when set and otherwise the
fixed epoch 0 (``1970-01-01T00:00:00Z``): it runs on every ``uv sync`` and is never
distributed. Wheel builds write ``data.sqlite`` into a temporary directory and add it to
the wheel at ``<import_package>/data.sqlite``; editable builds publish it into the source
tree through the writer (temporary file plus ``os.replace``, ADR 0003). Both always
rebuild.

What is compared with what: the build never compares anything. It always rebuilds, and
the hashes it records in ``_mundi_meta.inputs`` are those of the files it just read. The
comparison is ``check_metadata(wheel, root=...)``, which checks the committed files in
``root`` (file set, size, sha256) against the ``inputs`` recorded in the built file, and
the wheel ``Requires-Dist`` against ``built_against_spine``. A CSV with CRLF line endings
(a ``core.autocrlf`` checkout) fails the build with an error naming the file.

The wheel ships only the freshly built ``data.sqlite``.

Required excludes. Plain hatchling would add to the wheel everything in the import
package: the committed ``*.csv`` and ``*.schema.toml`` files, the leftovers of a killed
build (``*.tmp``, ``*-journal``) and a stale ``data.sqlite``. The package excludes them
in its own ``pyproject.toml`` (snippet above; the import package name replaces
``mundi_data_un``). The build hook injects nothing: at initialize it reads the effective
excludes of the target through ``build_config.target_config`` and
``build_config.build_config`` (the target's ``exclude``, else the one of
``[tool.hatch.build]``) and fails with a ``PackageError`` that prints the TOML to add when
a pattern is missing. The wheel needs all five patterns, the sdist the last three. A
hatchling upgrade therefore cannot silently ship CSV files.
``prepare_metadata_for_build_wheel`` runs before any build hook, so ``Requires-Dist``
comes from ``pyproject.toml`` alone, never from the built file.
"""

from __future__ import annotations

import email.parser
import hashlib
import os
import re
import shutil
import tempfile
import tomllib
import warnings
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from hatchling.builders.hooks.plugin.interface import BuildHookInterface
from hatchling.metadata.plugin.interface import MetadataHookInterface
from hatchling.plugin import hookimpl
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from mundi_build import writer
from mundi_build.fill import apply_fills
from mundi_build.sources import load_sources, source_record
from mundi_build.validate import Report, ValidationError, validate

__all__ = [
    "DATA_FILE",
    "ENTRY_POINT_GROUP",
    "MundiBuildHook",
    "MundiBuildWarning",
    "MundiMetadataHook",
    "PackageConfig",
    "PackageError",
    "build_distribution",
    "build_package",
    "check_metadata",
    "edge_hash",
    "read_config",
    "read_configs",
]

DATA_FILE = "data.sqlite"
"""Name of the built file inside the import package."""

SPINE_DIST = "mundi-spine"

ENTRY_POINT_GROUP = "mundi.data"
_PROVIDER_KEYS = frozenset(
    {
        "provider",
        "import_package",
        "schema_dir",
        "data_dir",
        "sources",
        "depends_on",
        "dropped_thresholds",
    }
)
_DISTRIBUTION_KEYS = frozenset(
    {
        "providers",
        "spine_version",
        "spine_root",
        "built_against",
        "dependency_roots",
        "dependencies",
    }
)
_KEYS = _PROVIDER_KEYS | _DISTRIBUTION_KEYS
SPINE_PROVIDER = "mundi"
_SDIST_EXCLUDES = ("**/*.tmp", "**/*-journal", "data.sqlite")
_WHEEL_EXCLUDES = ("**/*.csv", "**/*.schema.toml", *_SDIST_EXCLUDES)
_DEFAULT_DATA_DIR = "data"
_DEFAULT_SOURCES = "build/sources.toml"
_REGION_COLUMNS = ("id", "child", "parent", "country_id")
"""The columns of the committed tables that hold region ids checked by ``validate``."""


class PackageError(Exception):
    """The package configuration, its build or its built metadata is wrong."""


class MundiBuildWarning(UserWarning):
    """A validation warning (``not_checked``): the build went on, a check did not fully run."""


@dataclass(frozen=True)
class PackageConfig:
    """One provider of a data distribution, read from its ``pyproject.toml``.

    A distribution with several providers yields one ``PackageConfig`` per provider:
    ``root``, ``package``, ``data_version`` and the distribution-wide fields
    (``spine_version``, ``spine_root``, ``dependency_roots``, ``dependencies``) repeat in
    each, and the others are the provider's own. Paths are absolute.
    """

    root: Path
    package: str
    data_version: str
    provider: str
    import_package: str
    """The dotted import package that holds this provider's ``data.sqlite``."""
    schema_dir: Path
    data_dir: Path
    sources: Path | None
    """The sources file, or ``None`` when the default file is absent."""
    spine_version: str | None
    spine_root: Path | None
    """The spine package directory, or ``None`` for the spine itself."""
    built_against: dict[str, str]
    """Distribution to version. With ``depends_on`` it includes this distribution."""
    dependencies: tuple[str, ...]
    dependency_roots: dict[str, Path] = field(default_factory=dict[str, Path])
    """Distribution to directory, for every ``built_against`` entry but the spine and itself."""
    depends_on: tuple[str, ...] = ()
    """Other providers of this distribution whose ids this one uses."""
    dropped_thresholds: dict[str, float] = field(default_factory=dict[str, float])

    @property
    def import_dir(self) -> Path:
        """The directory of ``import_package`` in the source tree."""
        return self.root.joinpath(*self.import_package.split("."))

    @property
    def data_path(self) -> Path:
        """Where the editable build publishes this provider's ``data.sqlite``."""
        return self.import_dir / DATA_FILE

    @property
    def wheel_member(self) -> str:
        """The path of this provider's ``data.sqlite`` inside a wheel."""
        return f"{self.import_package.replace('.', '/')}/{DATA_FILE}"


# ------------------------------------------------------------------------ config


def read_config(root: Path, provider: str | None = None) -> PackageConfig:
    """The ``PackageConfig`` of one provider of the distribution at ``root``.

    Without ``provider`` the distribution must have exactly one; otherwise the error lists
    the provider ids. See ``read_configs`` for the validation.
    """
    configs = read_configs(root)
    if provider is None:
        if len(configs) != 1:
            raise PackageError(
                f"{Path(root) / 'pyproject.toml'}: {len(configs)} providers "
                f"({', '.join(c.provider for c in configs)}); name one"
            )
        return configs[0]
    for config in configs:
        if config.provider == provider:
            return config
    raise PackageError(
        f"{Path(root) / 'pyproject.toml'}: no provider {provider!r} "
        f"(has {', '.join(c.provider for c in configs)})"
    )


def read_configs(root: Path) -> tuple[PackageConfig, ...]:
    """Read and validate ``[project]`` and ``[tool.mundi]`` of ``root/pyproject.toml``.

    Returns one ``PackageConfig`` per provider, in file order. The single form puts
    ``provider``, ``import_package`` and the other provider keys directly in
    ``[tool.mundi]``; the list form has one ``[[tool.mundi.providers]]`` entry per
    provider. Mixing both is an error. Every provider needs a ``mundi.data`` entry point
    named after it whose value is its ``import_package``.
    """
    root = Path(root).resolve()
    path = root / "pyproject.toml"
    try:
        with path.open("rb") as handle:
            document = tomllib.load(handle)
    except OSError as exc:
        raise PackageError(f"cannot read {path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise PackageError(f"{path}: invalid TOML: {exc}") from exc

    project = document.get("project", {})
    name = project.get("name")
    if not isinstance(name, str) or not name:
        raise PackageError(f"{path}: [project] name is required")
    version = project.get("version")
    if not isinstance(version, str) or "version" in project.get("dynamic", []):
        raise PackageError(f"{path}: [project] version must be a static string (the data CalVer)")
    raw: object = document.get("tool", {}).get("mundi")
    if not isinstance(raw, dict):
        raise PackageError(f"{path}: the [tool.mundi] table is missing")
    table = {str(k): v for k, v in raw.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    unknown = sorted(set(table) - _KEYS)
    if unknown:
        raise PackageError(f"{path}: unknown [tool.mundi] keys: {', '.join(unknown)}")

    entries = _provider_entries(path, table)
    ids = [_text(path, entry, "provider", required=True, where=where) for entry, where in entries]
    if "providers" in table and SPINE_PROVIDER in ids:
        raise PackageError(
            f"{path}: the spine (provider = {SPINE_PROVIDER!r}) uses the single form of "
            "[tool.mundi], not [[tool.mundi.providers]]"
        )
    is_spine = ids == [SPINE_PROVIDER]

    spine_version = _text(path, table, "spine_version")
    if spine_version is not None:
        try:
            Version(spine_version)
        except InvalidVersion as exc:
            raise PackageError(f"{path}: spine_version {spine_version!r} is not a version") from exc
    built_against = _string_table(path, table, "built_against")
    pinned = {v for k, v in built_against.items() if canonicalize_name(k) == SPINE_DIST}
    if pinned and pinned != {spine_version}:
        raise PackageError(
            f"{path}: built_against {SPINE_DIST} = {sorted(pinned)} must equal "
            f"spine_version = {spine_version!r} (_mundi_meta records one spine version)"
        )
    spine_root_text = _text(path, table, "spine_root")
    spine_root: Path | None = None
    if is_spine:
        if spine_root_text is not None or spine_version is not None:
            raise PackageError(
                f"{path}: the spine itself (provider = {SPINE_PROVIDER!r}) sets neither "
                "spine_root nor spine_version"
            )
    elif spine_version is not None:
        if spine_root_text is None:
            raise PackageError(
                f"{path}: spine_version is set, so [tool.mundi] spine_root is required "
                "(the path of the spine package the data is built against)"
            )
        spine_root = (root / spine_root_text).resolve()
    elif spine_root_text is not None:
        raise PackageError(f"{path}: spine_root needs spine_version")
    dependency_roots = _dependency_roots(path, root, table, name, built_against, is_spine)
    dependencies = _string_list(path, table, "dependencies")
    for dependency in dependencies:
        try:
            requirement = Requirement(dependency)
        except InvalidRequirement as exc:
            raise PackageError(f"{path}: dependency {dependency!r} is invalid: {exc}") from exc
        if canonicalize_name(requirement.name) == SPINE_DIST:
            raise PackageError(
                f"{path}: do not list {SPINE_DIST} in dependencies; spine_version sets its bound"
            )
        if canonicalize_name(requirement.name) in map(canonicalize_name, dependency_roots):
            raise PackageError(
                f"{path}: do not list {requirement.name} in dependencies; built_against sets "
                "its bound"
            )

    configs: list[PackageConfig] = []
    for entry, where in entries:
        provider = _text(path, entry, "provider", required=True, where=where)
        import_package = _text(path, entry, "import_package", required=True, where=where)
        assert provider is not None and import_package is not None
        if not all(part.isidentifier() for part in import_package.split(".")):
            raise PackageError(
                f"{path}: {where} import_package {import_package!r} is not a package name "
                "(identifiers separated by dots)"
            )
        schema_dir = _inside(
            path, root, _text(path, entry, "schema_dir", where=where) or _DEFAULT_DATA_DIR
        )
        data_dir = _inside(
            path, root, _text(path, entry, "data_dir", where=where) or _DEFAULT_DATA_DIR
        )
        explicit_sources = _text(path, entry, "sources", where=where)
        sources = _inside(path, root, explicit_sources or _DEFAULT_SOURCES)
        if not sources.is_file():
            if explicit_sources is not None:
                raise PackageError(f"{path}: sources file {explicit_sources!r} not found")
            sources = None
        depends_on = _string_list(path, entry, "depends_on", where=where)
        unknown = sorted(set(depends_on) - (set(ids) - {provider}))
        if unknown:
            raise PackageError(
                f"{path}: {where} depends_on {', '.join(unknown)}: not another provider of "
                "this distribution (other distributions go in built_against and dependency_roots)"
            )
        configs.append(
            PackageConfig(
                root=root,
                package=name,
                data_version=version,
                provider=provider,
                import_package=import_package,
                schema_dir=schema_dir,
                data_dir=data_dir,
                sources=sources,
                spine_version=spine_version,
                spine_root=spine_root,
                built_against={**built_against, **({name: version} if depends_on else {})},
                dependencies=tuple(dependencies),
                dependency_roots=dict(dependency_roots),
                depends_on=tuple(depends_on),
                dropped_thresholds=_thresholds(path, entry, where),
            )
        )
    _check_distinct(path, configs)
    _check_entry_points(path, project, configs)
    return tuple(configs)


def _provider_entries(path: Path, table: dict[str, Any]) -> list[tuple[dict[str, Any], str]]:
    """The provider tables with a label for messages: the single form or the list form."""
    single = sorted(set(table) & _PROVIDER_KEYS)
    if "providers" not in table:
        return [({k: table[k] for k in single}, "[tool.mundi]")]
    if single:
        raise PackageError(
            f"{path}: [tool.mundi] mixes [[tool.mundi.providers]] with the single-provider "
            f"keys {', '.join(single)}; use one form"
        )
    listed: object = table["providers"]
    if not isinstance(listed, list) or not listed:
        raise PackageError(f"{path}: [tool.mundi] providers must be a non-empty list of tables")
    entries: list[tuple[dict[str, Any], str]] = []
    for number, item in enumerate(listed, 1):  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        where = f"[[tool.mundi.providers]] #{number}"
        if not isinstance(item, dict):
            raise PackageError(f"{path}: {where} must be a table")
        entry = {str(k): v for k, v in item.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        unknown = sorted(set(entry) - _PROVIDER_KEYS)
        if unknown:
            raise PackageError(
                f"{path}: unknown {where} keys: {', '.join(unknown)} "
                f"(allowed: {', '.join(sorted(_PROVIDER_KEYS))}; the distribution-wide keys "
                "belong to [tool.mundi])"
            )
        entries.append((entry, where))
    return entries


def _dependency_roots(
    path: Path,
    root: Path,
    table: Mapping[str, Any],
    name: str,
    built_against: Mapping[str, str],
    is_spine: bool,
) -> dict[str, Path]:
    """``dependency_roots`` as absolute paths, one for each ``built_against`` distribution."""
    roots = _string_table(path, table, "dependency_roots")
    if is_spine and roots:
        raise PackageError(f"{path}: the spine itself has no dependency_roots")
    declared = {k for k in built_against if canonicalize_name(k) != SPINE_DIST}
    given = set(roots)
    if canonicalize_name(name) in map(canonicalize_name, declared | given):
        raise PackageError(
            f"{path}: {name} cannot depend on itself; a provider that uses the ids of another "
            "provider of the distribution sets depends_on"
        )
    if any(canonicalize_name(dist) == SPINE_DIST for dist in given):
        raise PackageError(f"{path}: the path of {SPINE_DIST} is spine_root, not dependency_roots")
    if declared != given:
        raise PackageError(
            f"{path}: built_against and dependency_roots must have the same distributions "
            f"(the spine aside); only one has {', '.join(sorted(declared ^ given))}"
        )
    return {dist: (root / relative).resolve() for dist, relative in roots.items()}


def _thresholds(path: Path, entry: Mapping[str, Any], where: str) -> dict[str, float]:
    value: object = entry.get("dropped_thresholds", {})
    if isinstance(value, dict):
        limits = {str(k): v for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        if all(type(v) in (int, float) and 0 <= v <= 1 for v in limits.values()):
            return {k: float(v) for k, v in limits.items()}
    raise PackageError(f"{path}: {where} dropped_thresholds must map sources to numbers in [0, 1]")


def _check_distinct(path: Path, configs: list[PackageConfig]) -> None:
    """No two providers share an id, an import package or a directory tree of inputs."""
    for label, values in (
        ("provider id", [c.provider for c in configs]),
        ("import_package", [c.import_package for c in configs]),
        ("data_dir", [str(c.data_dir) for c in configs]),
    ):
        for value in values:
            if values.count(value) > 1:
                raise PackageError(f"{path}: two providers share the {label} {value!r}")
    for config in configs:
        for other in configs:
            if other is config:
                continue
            for mine in (config.schema_dir, config.data_dir):
                for theirs in (other.schema_dir, other.data_dir):
                    if theirs.is_relative_to(mine):
                        raise PackageError(
                            f"{path}: {theirs.relative_to(config.root)} of provider "
                            f"{other.provider!r} is inside {mine.relative_to(config.root)} of "
                            f"provider {config.provider!r}, whose build reads it recursively; "
                            "use separate directories"
                        )


def _check_entry_points(
    path: Path, project: Mapping[str, Any], configs: list[PackageConfig]
) -> None:
    """The ``mundi.data`` entry points are exactly the providers, each valued ``import_package``."""
    group: object = project.get("entry-points", {}).get(ENTRY_POINT_GROUP, {})
    declared = (
        {str(k): str(v) for k, v in group.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        if isinstance(group, dict)
        else {}
    )
    for config in configs:
        value = declared.get(config.provider)
        if value is None:
            raise PackageError(
                f"{path}: provider {config.provider!r} has no entry point; add to "
                f'[project.entry-points."{ENTRY_POINT_GROUP}"]: '
                f'{config.provider} = "{config.import_package}"'
            )
        module = value.partition(":")[0].partition("[")[0].strip()
        if module != config.import_package:
            raise PackageError(
                f"{path}: entry point {config.provider} = {value!r} differs from the "
                f"import_package {config.import_package!r} of the provider"
            )
    orphans = sorted(set(declared) - {c.provider for c in configs})
    if orphans:
        raise PackageError(
            f"{path}: {ENTRY_POINT_GROUP} entry points without a provider in [tool.mundi]: "
            f"{', '.join(orphans)}; add the provider or remove the entry point"
        )


def _text(
    path: Path,
    table: Mapping[str, Any],
    key: str,
    *,
    required: bool = False,
    where: str = "[tool.mundi]",
) -> str | None:
    value = table.get(key)
    if value is None:
        if required:
            raise PackageError(f"{path}: {where} {key} is required")
        return None
    if not isinstance(value, str) or not value:
        raise PackageError(f"{path}: {where} {key} must be a non-empty string")
    return value


def _string_table(path: Path, table: Mapping[str, Any], key: str) -> dict[str, str]:
    value = table.get(key, {})
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str)
        for k, v in value.items()  # pyright: ignore[reportUnknownVariableType]
    ):
        raise PackageError(f"{path}: [tool.mundi.{key}] must map names to version strings")
    return dict(value)  # pyright: ignore[reportUnknownArgumentType]


def _string_list(
    path: Path, table: Mapping[str, Any], key: str, *, where: str = "[tool.mundi]"
) -> list[str]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):  # pyright: ignore[reportUnknownVariableType]
        raise PackageError(f"{path}: {where} {key} must be a list of strings")
    return list(value)  # pyright: ignore[reportUnknownArgumentType]


def _inside(path: Path, root: Path, relative: str) -> Path:
    """``root / relative``, which must stay inside ``root``."""
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise PackageError(f"{path}: {relative!r} is outside the project root")
    return target


# ------------------------------------------------------------------------- build


def build_package(
    root: Path,
    *,
    provider: str | None = None,
    editable: bool = False,
    output: Path | None = None,
) -> Path:
    """Build the ``data.sqlite`` of one provider of the package at ``root``; return its path.

    The single build pipeline: read ``[tool.mundi]``, load the committed tables, write
    the file through ``writer.build`` (which publishes with ``os.replace``). It always
    rebuilds. ``provider`` names the provider; it may be omitted when the distribution has
    only one (``build_distribution`` builds all). ``output`` is the published path. Without
    it, ``editable=True`` writes ``<root>/<import_package path>/data.sqlite`` in the source
    tree; ``editable=False`` needs an explicit ``output`` (a wheel build must not write
    into the source tree).
    """
    return _build(read_config(root, provider), editable=editable, output=output)


def build_distribution(
    root: Path, *, editable: bool = False, output_dir: Path | None = None
) -> dict[str, Path]:
    """Build every provider of the package at ``root``; return ``{provider: data.sqlite}``.

    Each file goes through ``build_package``. With ``output_dir`` the files are
    ``<output_dir>/<provider>/data.sqlite``; without it ``editable=True`` publishes each
    into its import package, and ``editable=False`` is an error.
    """
    built: dict[str, Path] = {}
    for config in read_configs(root):
        target = None if output_dir is None else Path(output_dir) / config.provider / DATA_FILE
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
        built[config.provider] = _build(config, editable=editable, output=target)
    return built


def _build(config: PackageConfig, *, editable: bool, output: Path | None) -> Path:
    if output is None:
        if not editable:
            raise PackageError("a non-editable build needs an explicit output path")
        output = config.data_path
    if not config.import_dir.is_dir():
        raise PackageError(f"import package directory {config.import_package!r} not found")
    inputs = _input_files(config)
    _refuse_crlf(config, inputs)
    epoch = _source_date_epoch(editable=editable)
    loaded = writer.load_tables(config.schema_dir, config.data_dir)
    sources = [source_record(e) for e in load_sources(config.sources)] if config.sources else []
    spine = _load_spine(config)
    context = _known_context([spine, *_load_dependencies(config)]) if spine else {}
    spine_edges = _frame_of(loaded if config.provider == SPINE_PROVIDER else spine, "relation")
    meta = writer.PackageMeta(
        package=config.package,
        provider=config.provider,
        data_version=config.data_version,
        built_against=config.built_against,
        built_against_spine=config.spine_version,
        edge_hash=None if spine_edges is None else edge_hash(spine_edges),
    )
    report = validate(
        loaded,
        meta=meta,
        spine=config.provider == SPINE_PROVIDER,
        dropped=loaded.dropped,
        dropped_thresholds=config.dropped_thresholds,
        **context,
    )
    for finding in report.warnings:
        warnings.warn(
            f"[{finding.rule}] {finding.table}: {finding.message}",
            MundiBuildWarning,
            stacklevel=2,
        )
    _raise_for_errors(config, report)
    filled = _fill(loaded, context)
    if filled is not loaded:  # a filled parent can create an overlap pair or a new finding
        loaded = filled
        report = validate(loaded, meta=meta, spine=config.provider == SPINE_PROVIDER, **context)
        _raise_for_errors(config, report)
    return writer.build(
        Path(output),
        meta=meta,
        tables=loaded.tables,
        sources=sources,
        prov=loaded.prov,
        namespaces=loaded.namespaces,
        relations=loaded.relations,
        refs=_foreign_ids(loaded),
        dropped=loaded.dropped,
        inputs=inputs,
        input_root=config.root,
        source_date_epoch=epoch,
    )


def _raise_for_errors(config: PackageConfig, report: Report) -> None:
    try:
        report.raise_for_errors()
    except ValidationError as exc:
        raise PackageError(f"{config.package}: {exc}") from exc


def _fill(loaded: writer.LoadedTables, context: dict[str, Any]) -> writer.LoadedTables:
    """Apply the ``sum_children`` fills over the package's own and the spine's hierarchy."""
    own = {t.schema.name: t.frame for t in loaded.tables}
    known: dict[str, pd.DataFrame] = context.get("known_tables", {})
    columns = {
        "region": ("id", "type", "valid_from", "valid_to"),
        "relation": ("child", "parent", "relation"),
    }
    frames: dict[str, pd.DataFrame] = {}
    for name, names in columns.items():
        parts = [f for f in (own.get(name), known.get(name)) if f is not None]
        frames[name] = _stack(parts).reindex(columns=list(names))
    kinds = {r.relation: r.kind for r in (*context.get("known_relations", ()), *loaded.relations)}
    return apply_fills(
        loaded,
        region=frames["region"],
        relation=frames["relation"],
        relation_kinds=kinds,
    )


def edge_hash(relation: pd.DataFrame) -> str:
    """The hex sha256 of the current ``default`` edges of a spine ``relation`` table.

    The input is the UTF-8 text of the lines ``<child>\\t<parent>\\n``, one per ``default``
    row, sorted as strings. A package records the hash of the spine it was built against
    (ADR 0006) and the spine records its own, so ``built_against_spine`` can be checked
    against the edges a package aggregated over. The ids of G1 hold no tab or newline.
    """
    selected = relation[relation["relation"].astype(object) == "default"]
    lines = sorted(
        f"{child}\t{parent}\n"
        for child, parent in zip(
            selected["child"].astype(object).tolist(),
            selected["parent"].astype(object).tolist(),
            strict=True,
        )
    )
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def _load_spine(config: PackageConfig) -> writer.LoadedTables | None:
    """The committed tables of the spine at ``spine_root``; ``None`` for the spine itself."""
    if config.spine_root is None:
        return None
    spine = read_config(config.spine_root)
    if spine.provider != SPINE_PROVIDER:
        raise PackageError(
            f"{config.spine_root}: spine_root must be the spine package (provider "
            f"{SPINE_PROVIDER!r}), found provider {spine.provider!r}"
        )
    if not _same_version(spine.data_version, str(config.spine_version)):
        raise PackageError(
            f"{config.root / 'pyproject.toml'}: spine_version {config.spine_version!r} but the "
            f"spine at {config.spine_root} is version {spine.data_version!r}"
        )
    return writer.load_tables(spine.schema_dir, spine.data_dir)


def _load_dependencies(config: PackageConfig) -> list[writer.LoadedTables]:
    """The committed tables of ``depends_on`` and of the providers at ``dependency_roots``.

    A provider of another distribution without a ``region`` table defines no id, so it is
    not read.
    """
    found = [read_config(config.root, provider) for provider in config.depends_on]
    for dist, root in config.dependency_roots.items():
        providers = read_configs(root)
        package, version = providers[0].package, providers[0].data_version
        if canonicalize_name(package) != canonicalize_name(dist):
            raise PackageError(
                f"{config.root / 'pyproject.toml'}: dependency_roots {dist} = {root} is the "
                f"distribution {package!r}"
            )
        wanted = config.built_against[dist]
        if not _same_version(version, wanted):
            raise PackageError(
                f"{config.root / 'pyproject.toml'}: built_against {dist} = {wanted!r} but the "
                f"package at {root} is version {version!r}"
            )
        found += [p for p in providers if (p.schema_dir / "region.schema.toml").is_file()]
    return [writer.load_tables(p.schema_dir, p.data_dir) for p in found]


def _same_version(left: str, right: str) -> bool:
    try:
        return Version(left) == Version(right)
    except InvalidVersion:
        return left == right


def _frame_of(loaded: writer.LoadedTables | None, name: str) -> pd.DataFrame | None:
    if loaded is None:
        return None
    return next((t.frame for t in loaded.tables if t.schema.name == name), None)


def _known_context(packages: list[writer.LoadedTables]) -> dict[str, Any]:
    """The ``validate`` keywords that come from the spine (first) and the dependencies."""
    known_tables: dict[str, pd.DataFrame] = {}
    for name in ("region", "relation"):
        frames = [f for f in (_frame_of(p, name) for p in packages) if f is not None]
        if frames:
            known_tables[name] = frames[0] if len(frames) == 1 else _stack(frames)
    context: dict[str, Any] = {
        "known_namespaces": [n for p in packages for n in p.namespaces],
        "known_relations": [r for p in packages for r in p.relations],
        "known_tables": known_tables,
    }
    region = known_tables.get("region")
    context["known_ids"] = (
        region["id"].dropna().astype(object).tolist()
        if region is not None and "id" in region.columns
        else []
    )
    tags = _frame_of(packages[0], "reserved_tags")
    if tags is not None and "tag" in tags.columns:
        context["reserved_tags"] = tags["tag"].dropna().astype(object).tolist()
    return context


def _stack(frames: list[pd.DataFrame]) -> pd.DataFrame:
    """The rows of all frames as objects; a column that a frame lacks is missing in its rows.

    Stacked by hand: concatenating date columns of different units is deprecated.
    """
    columns = list(dict.fromkeys(c for f in frames for c in f.columns))
    return pd.DataFrame(
        {
            c: [v for f in frames for v in (f[c] if c in f.columns else [None] * len(f))]
            for c in columns
        },
        dtype=object,
    )


def _foreign_ids(loaded: writer.LoadedTables) -> list[str]:
    """The region ids that the tables use and the package's own ``region`` lacks."""
    region = _frame_of(loaded, "region")
    own: set[str] = set() if region is None else set(region["id"].dropna().astype(object))
    used: set[str] = set()
    for table in loaded.tables:
        for column in _REGION_COLUMNS:
            if column in table.frame.columns:
                used.update(table.frame[column].dropna().astype(object).unique())
    return sorted(used - own)


def _input_files(config: PackageConfig) -> list[Path]:
    """Every ``*.schema.toml`` and ``*.csv`` under the schema and data dirs, plus the sources."""
    found: set[Path] = set()
    for directory in (config.schema_dir, config.data_dir):
        if directory.is_dir():
            found.update(p for p in directory.rglob("*.schema.toml") if p.is_file())
            found.update(p for p in directory.rglob("*.csv") if p.is_file())
    if config.sources is not None:
        found.add(config.sources)
    return sorted(found)


def _refuse_crlf(config: PackageConfig, inputs: list[Path]) -> None:
    for path in inputs:
        if path.suffix == ".csv" and b"\r" in path.read_bytes():
            raise PackageError(
                f"{path.relative_to(config.root).as_posix()}: found CR characters, so the file "
                "has CRLF line endings (a checkout with core.autocrlf). Fix .gitattributes "
                "(`*.csv text eol=lf`) and check the file out again"
            )


def _source_date_epoch(*, editable: bool) -> int:
    """``SOURCE_DATE_EPOCH``; without it, 0 for an editable build and an error otherwise.

    No git subprocess and no clock: a commit time differs between a shallow CI clone and
    a full checkout, so the same sources would give different wheels. An editable build
    runs on every ``uv sync`` and is never distributed, so a fixed epoch is enough.
    """
    text = os.environ.get("SOURCE_DATE_EPOCH")
    if text:
        try:
            return int(text)
        except ValueError as exc:
            raise PackageError(f"SOURCE_DATE_EPOCH must be an integer, got {text!r}") from exc
    if editable:
        return 0
    raise PackageError(
        "no build time: set SOURCE_DATE_EPOCH for a wheel build (the build reads neither "
        "git history nor the clock)"
    )


# ------------------------------------------------------------------------- hooks


class MundiBuildHook(BuildHookInterface[Any]):
    """Build ``data.sqlite`` and add it to the wheel (or publish it for an editable build)."""

    PLUGIN_NAME = "mundi"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._scratch: Path | None = None

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        configs = read_configs(Path(self.root))
        if self.target_name == "sdist":
            for config in configs:
                self._require_excludes(config.import_package, _SDIST_EXCLUDES)
            return
        if self.target_name != "wheel":
            return
        for config in configs:
            self._require_excludes(config.import_package, _WHEEL_EXCLUDES)
        if version == "editable":
            for config in configs:
                _build(config, editable=True, output=None)
            return
        self._scratch = Path(tempfile.mkdtemp(prefix="mundi-build-"))
        try:
            for config in configs:
                target = self._scratch / config.provider / DATA_FILE
                target.parent.mkdir()
                built = _build(config, editable=False, output=target)
                build_data["force_include"][str(built)] = config.wheel_member
        except BaseException:
            self._cleanup()
            raise

    def _require_excludes(self, import_package: str, patterns: tuple[str, ...]) -> None:
        """Fail unless the target excludes ``patterns`` (scoped to the import package).

        Reads the effective ``exclude`` the way hatchling does: the target's own list when
        it has one, else the one of ``[tool.hatch.build]``. Nothing is injected. For a
        dotted ``import_package`` a recursive pattern (``**/...``) also counts when it is
        declared for an ancestor package, because it already matches below it.
        ``data.sqlite`` must then be excluded recursively from the top-level package: an
        earlier layout may have left one in any package of the tree.
        """
        target = self.build_config.target_config
        declared: object = target.get("exclude", self.build_config.build_config.get("exclude", []))
        have = {p for p in declared if isinstance(p, str)} if isinstance(declared, list) else set()  # pyright: ignore[reportUnknownVariableType]
        parts = import_package.split(".")
        ancestors = ["/".join(parts[:n]) for n in range(1, len(parts) + 1)]
        missing: list[str] = []
        for pattern in patterns:
            own = f"/{'/'.join(parts)}/{pattern}"
            if pattern == DATA_FILE and len(parts) > 1:
                own = f"/{parts[0]}/**/{DATA_FILE}"
            accepted = {own}
            if pattern.startswith("**/"):
                accepted.update(f"/{ancestor}/{pattern}" for ancestor in ancestors)
            if not accepted & have:
                missing.append(own)
        if missing:
            snippet = "\n".join(
                [f"[tool.hatch.build.targets.{self.target_name}]", "exclude = ["]
                + [f'    "{p}",' for p in [*sorted(have), *missing]]
                + ["]"]
            )
            raise PackageError(
                f"[tool.hatch.build.targets.{self.target_name}] exclude lacks "
                f"{', '.join(missing)}; without them the {self.target_name} would ship "
                f"committed tables or build leftovers. Set:\n{snippet}"
            )

    def finalize(self, version: str, build_data: dict[str, Any], artifact_path: str) -> None:
        self._cleanup()

    def _cleanup(self) -> None:
        if self._scratch is not None:
            shutil.rmtree(self._scratch, ignore_errors=True)
            self._scratch = None


class MundiMetadataHook(MetadataHookInterface):
    """Set ``dependencies`` to those of ``[tool.mundi]`` plus the ``built_against`` floors."""

    PLUGIN_NAME = "mundi"

    def update(self, metadata: dict[str, Any]) -> None:
        config = read_configs(Path(self.root))[0]  # the floors are distribution-wide
        dependencies = list(config.dependencies)
        dependencies += [
            f"{dist}>={version}"
            for dist, version in config.built_against.items()
            if dist in config.dependency_roots
        ]
        if config.spine_version is not None:
            dependencies.append(f"{SPINE_DIST}>={config.spine_version}")
        metadata["dependencies"] = dependencies


@hookimpl
def hatch_register_build_hook() -> type[MundiBuildHook]:
    return MundiBuildHook


@hookimpl
def hatch_register_metadata_hook() -> type[MundiMetadataHook]:
    return MundiMetadataHook


# ------------------------------------------------------------------------- check

_DATA_MEMBER = re.compile(r"[^/]+(?:/[^/]+)*/data\.sqlite")
_METADATA_MEMBER = re.compile(r"[^/]+\.dist-info/METADATA")


def check_metadata(wheel: Path, *, root: Path | None = None) -> None:
    """Assert that a built wheel agrees with every ``data.sqlite`` inside it.

    A wheel carries one ``<import package path>/data.sqlite`` per provider. Raises
    ``PackageError`` when it has none, when two files are the same provider, when its name
    or version differ from the ``_mundi_meta`` of any file, or when its single
    ``Requires-Dist`` for ``mundi-spine`` is not exactly ``>=built_against_spine`` of every
    file (and absent when that is null), or when a distribution of ``built_against`` other
    than the spine and the package itself lacks the single floor of its version. With ``root`` (the package source directory), it
    also raises when the wheel files are not exactly the providers of ``root`` at their
    ``import_package`` paths, or when the inputs recorded in a file's ``_mundi_meta.inputs``
    differ from the committed files of its provider: a different file set, size or sha256
    (ADR 0001, B3).
    """
    wheel = Path(wheel)
    try:
        archive = zipfile.ZipFile(wheel)
    except (OSError, zipfile.BadZipFile) as exc:
        raise PackageError(f"{wheel}: not a readable wheel: {exc}") from exc
    with archive, tempfile.TemporaryDirectory(prefix="mundi-check-") as scratch:
        names = archive.namelist()
        data = sorted(n for n in names if _DATA_MEMBER.fullmatch(n))
        if not data:
            raise PackageError(f"{wheel}: expected a <package>/{DATA_FILE}, found none")
        metadata_files = [n for n in names if _METADATA_MEMBER.fullmatch(n)]
        if len(metadata_files) != 1:
            raise PackageError(f"{wheel}: expected one dist-info/METADATA, found {metadata_files}")
        message = email.parser.BytesParser().parsebytes(archive.read(metadata_files[0]))
        metas: dict[str, dict[str, Any]] = {}
        for number, member in enumerate(data):
            extracted = Path(scratch) / str(number) / DATA_FILE
            extracted.parent.mkdir()
            extracted.write_bytes(archive.read(member))
            try:
                metas[member] = writer.read_meta(extracted)
            except Exception as exc:  # sqlite3 errors and the like: the file is unusable
                raise PackageError(
                    f"{wheel}: {member} is not a readable mundi file: {exc}"
                ) from exc

    providers = [str(meta["provider"]) for meta in metas.values()]
    for provider in providers:
        if providers.count(provider) > 1:
            raise PackageError(f"{wheel}: two {DATA_FILE} files are the provider {provider!r}")
    bounds: list[str] = []
    floors: dict[str, list[str]] = {}
    for text in message.get_all("Requires-Dist", []):
        try:
            requirement = Requirement(str(text))
        except InvalidRequirement as exc:
            raise PackageError(f"{wheel}: invalid Requires-Dist {text!r}: {exc}") from exc
        if canonicalize_name(requirement.name) == SPINE_DIST:
            bounds.append(str(text))
        floors.setdefault(canonicalize_name(requirement.name), []).append(str(text))
    for member, meta in metas.items():
        package, data_version = str(meta["package"]), str(meta["data_version"])
        if canonicalize_name(message.get("Name", "")) != canonicalize_name(package):
            raise PackageError(
                f"{wheel}: Name {message.get('Name')!r} != _mundi_meta {package!r} in {member}"
            )
        try:
            same_version = Version(message.get("Version", "")) == Version(data_version)
        except InvalidVersion:
            same_version = False
        if not same_version:
            raise PackageError(
                f"{wheel}: Version {message.get('Version')!r} != _mundi_meta data_version "
                f"{data_version!r} in {member}"
            )
        for dist, wanted in meta["built_against"].items():
            key = canonicalize_name(dist)
            if key in (SPINE_DIST, canonicalize_name(package)):
                continue
            found = floors.get(key, [])
            if len(found) != 1 or not _is_lower_bound(found[0], str(wanted)):
                raise PackageError(
                    f"{wheel}: Requires-Dist for {dist} is {found}, expected "
                    f"'{dist}>={wanted}' (built_against of {member})"
                )
        spine = meta["built_against_spine"]
        if spine is None:
            if bounds:
                raise PackageError(f"{wheel}: built_against_spine is null but requires {bounds}")
        elif not (len(bounds) == 1 and _is_lower_bound(bounds[0], str(spine))):
            raise PackageError(
                f"{wheel}: Requires-Dist for {SPINE_DIST} is {bounds}, expected "
                f"'{SPINE_DIST}>={spine}' (built_against_spine of {member})"
            )
    if root is not None:
        configs = read_configs(Path(root))
        expected = sorted(c.wheel_member for c in configs)
        if expected != data:
            raise PackageError(
                f"{wheel}: {DATA_FILE} files {data} differ from the providers of "
                f"{Path(root).resolve()}, expected {expected}"
            )
        for config in configs:
            meta = metas[config.wheel_member]
            if str(meta["provider"]) != config.provider:
                raise PackageError(
                    f"{wheel}: {config.wheel_member} is the provider {meta['provider']!r}, "
                    f"expected {config.provider!r}"
                )
            _check_inputs(wheel, config, meta["inputs"])


def _is_lower_bound(text: str, version: str) -> bool:
    requirement = Requirement(text)
    specifiers = list(requirement.specifier)
    return (
        len(specifiers) == 1
        and specifiers[0].operator == ">="
        and Version(specifiers[0].version) == Version(version)
        and requirement.marker is None
        and not requirement.extras
    )


def _check_inputs(wheel: Path, config: PackageConfig, recorded: object) -> None:
    root = config.root
    committed = {p.relative_to(root).as_posix() for p in _input_files(config)}
    records: dict[str, Any] = {
        r["path"]: r
        for r in recorded  # pyright: ignore[reportGeneralTypeIssues, reportUnknownVariableType]
    }
    if set(records) != committed:
        added = sorted(committed - set(records))
        removed = sorted(set(records) - committed)
        raise PackageError(
            f"{wheel}: inputs of {config.provider!r} differ from the committed files in {root} "
            f"(not recorded: {added}, no longer committed: {removed}); rebuild"
        )
    for relative, record in sorted(records.items()):
        path = root / relative
        if path.stat().st_size != record["size"] or _sha256(path) != record["sha256"]:
            raise PackageError(f"{wheel}: committed input {relative} changed since the build")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()
