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
    un = "mundi_data_un"

    [tool.mundi]
    provider = "un"                  # required
    import_package = "mundi_data_un"  # required: where data.sqlite goes
    schema_dir = "data"              # default "data", relative to the project root
    data_dir = "data"                # default "data"
    sources = "build/sources.toml"   # default; may be absent when nothing is downloaded
    spine_version = "2026.11.0"      # CalVer of the spine it was built against; omit for the spine
    spine_root = "../mundi-spine"    # spine package to validate against; required with spine_version
    dependencies = ["mundi>=1.0.0a0,<2"]   # static dependencies, merged with the spine bound

    [tool.mundi.built_against]       # optional: dist -> version, stored in _mundi_meta
    mundi-spine = "2026.11.0"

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
``spine_version`` (``_mundi_meta`` records one spine version). Other ``built_against``
entries are recorded but not loaded: M3 adds ``dependency_roots`` for them. A wheel built
from an sdist needs the spine directory at the same relative path, so data package sdists
build only inside the monorepo.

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
from dataclasses import dataclass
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
    "MundiBuildHook",
    "MundiBuildWarning",
    "MundiMetadataHook",
    "PackageConfig",
    "PackageError",
    "build_package",
    "check_metadata",
    "edge_hash",
    "read_config",
]

DATA_FILE = "data.sqlite"
"""Name of the built file inside the import package."""

SPINE_DIST = "mundi-spine"

_KEYS = {
    "provider",
    "import_package",
    "schema_dir",
    "data_dir",
    "sources",
    "spine_version",
    "spine_root",
    "built_against",
    "dependencies",
}
SPINE_PROVIDER = "mundi"
_SDIST_EXCLUDES = ("**/*.tmp", "**/*-journal", "data.sqlite")
_WHEEL_EXCLUDES = ("**/*.csv", "**/*.schema.toml", *_SDIST_EXCLUDES)
_DEFAULT_DATA_DIR = "data"
_DEFAULT_SOURCES = "build/sources.toml"


class PackageError(Exception):
    """The package configuration, its build or its built metadata is wrong."""


class MundiBuildWarning(UserWarning):
    """A validation warning (``not_checked``): the build went on, a check did not fully run."""


@dataclass(frozen=True)
class PackageConfig:
    """A data package's ``pyproject.toml`` read for the build. Paths are absolute."""

    root: Path
    package: str
    data_version: str
    provider: str
    import_package: str
    schema_dir: Path
    data_dir: Path
    sources: Path | None
    """The sources file, or ``None`` when the default file is absent."""
    spine_version: str | None
    spine_root: Path | None
    """The spine package directory, or ``None`` for the spine itself."""
    built_against: dict[str, str]
    dependencies: tuple[str, ...]


# ------------------------------------------------------------------------ config


def read_config(root: Path) -> PackageConfig:
    """Read and validate ``[project]`` and ``[tool.mundi]`` of ``root/pyproject.toml``."""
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

    provider = _text(path, table, "provider", required=True)
    import_package = _text(path, table, "import_package", required=True)
    assert provider is not None and import_package is not None
    if not import_package.isidentifier():
        raise PackageError(f"{path}: import_package {import_package!r} is not a package name")
    schema_dir = _inside(path, root, _text(path, table, "schema_dir") or _DEFAULT_DATA_DIR)
    data_dir = _inside(path, root, _text(path, table, "data_dir") or _DEFAULT_DATA_DIR)
    explicit_sources = _text(path, table, "sources")
    sources = _inside(path, root, explicit_sources or _DEFAULT_SOURCES)
    if not sources.is_file():
        if explicit_sources is not None:
            raise PackageError(f"{path}: sources file {explicit_sources!r} not found")
        sources = None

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
    if provider == SPINE_PROVIDER:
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
    return PackageConfig(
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
        built_against=built_against,
        dependencies=tuple(dependencies),
    )


def _text(path: Path, table: Mapping[str, Any], key: str, *, required: bool = False) -> str | None:
    value = table.get(key)
    if value is None:
        if required:
            raise PackageError(f"{path}: [tool.mundi] {key} is required")
        return None
    if not isinstance(value, str) or not value:
        raise PackageError(f"{path}: [tool.mundi] {key} must be a non-empty string")
    return value


def _string_table(path: Path, table: Mapping[str, Any], key: str) -> dict[str, str]:
    value = table.get(key, {})
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str)
        for k, v in value.items()  # pyright: ignore[reportUnknownVariableType]
    ):
        raise PackageError(f"{path}: [tool.mundi.{key}] must map names to version strings")
    return dict(value)  # pyright: ignore[reportUnknownArgumentType]


def _string_list(path: Path, table: Mapping[str, Any], key: str) -> list[str]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):  # pyright: ignore[reportUnknownVariableType]
        raise PackageError(f"{path}: [tool.mundi] {key} must be a list of strings")
    return list(value)  # pyright: ignore[reportUnknownArgumentType]


def _inside(path: Path, root: Path, relative: str) -> Path:
    """``root / relative``, which must stay inside ``root``."""
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise PackageError(f"{path}: {relative!r} is outside the project root")
    return target


# ------------------------------------------------------------------------- build


def build_package(root: Path, *, editable: bool = False, output: Path | None = None) -> Path:
    """Build ``data.sqlite`` for the package at ``root`` and return its path.

    The single build pipeline: read ``[tool.mundi]``, load the committed tables, write
    the file through ``writer.build`` (which publishes with ``os.replace``). It always
    rebuilds. ``output`` is the published path. Without it, ``editable=True`` writes
    ``<root>/<import_package>/data.sqlite`` in the source tree; ``editable=False``
    needs an explicit ``output`` (a wheel build must not write into the source tree).
    """
    return _build(read_config(root), editable=editable, output=output)


def _build(config: PackageConfig, *, editable: bool, output: Path | None) -> Path:
    if output is None:
        if not editable:
            raise PackageError("a non-editable build needs an explicit output path")
        output = config.root / config.import_package / DATA_FILE
    if not (config.root / config.import_package).is_dir():
        raise PackageError(f"import package directory {config.import_package!r} not found")
    inputs = _input_files(config)
    _refuse_crlf(config, inputs)
    epoch = _source_date_epoch(editable=editable)
    loaded = writer.load_tables(config.schema_dir, config.data_dir)
    sources = [source_record(e) for e in load_sources(config.sources)] if config.sources else []
    context = _spine_context(config)
    if config.provider == SPINE_PROVIDER:
        spine_edges = next((t.frame for t in loaded.tables if t.schema.name == "relation"), None)
    else:
        spine_edges = context.get("known_tables", {}).get("relation")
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
        # Stacked by hand: concatenating date columns of different units is deprecated.
        frames[name] = pd.DataFrame(
            {
                c: [v for f in parts for v in (f[c] if c in f.columns else [None] * len(f))]
                for c in names
            },
            dtype=object,
        )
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


def _spine_context(config: PackageConfig) -> dict[str, Any]:
    """The ``validate`` keywords that come from the spine package, or none for the spine itself.

    Only the spine is loaded. The other ``built_against`` entries are recorded in
    ``_mundi_meta`` but their tables are not read: M3 adds ``dependency_roots``.
    """
    if config.spine_root is None:
        return {}
    spine = read_config(config.spine_root)
    if spine.provider != SPINE_PROVIDER:
        raise PackageError(
            f"{config.spine_root}: spine_root must be the spine package (provider "
            f"{SPINE_PROVIDER!r}), found provider {spine.provider!r}"
        )
    try:
        same = Version(spine.data_version) == Version(str(config.spine_version))
    except InvalidVersion:
        same = spine.data_version == config.spine_version
    if not same:
        raise PackageError(
            f"{config.root / 'pyproject.toml'}: spine_version {config.spine_version!r} but the "
            f"spine at {config.spine_root} is version {spine.data_version!r}"
        )
    loaded = writer.load_tables(spine.schema_dir, spine.data_dir)
    frames = {t.schema.name: t.frame for t in loaded.tables}
    context: dict[str, Any] = {
        "known_namespaces": loaded.namespaces,
        "known_relations": loaded.relations,
        "known_tables": {n: frames[n] for n in ("region", "relation") if n in frames},
    }
    region = frames.get("region")
    context["known_ids"] = (
        region["id"].dropna().astype(object).tolist()
        if region is not None and "id" in region.columns
        else []
    )
    tags = frames.get("reserved_tags")
    if tags is not None and "tag" in tags.columns:
        context["reserved_tags"] = tags["tag"].dropna().astype(object).tolist()
    return context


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
        config = read_config(Path(self.root))
        if self.target_name == "sdist":
            self._require_excludes(config.import_package, _SDIST_EXCLUDES)
            return
        if self.target_name != "wheel":
            return
        self._require_excludes(config.import_package, _WHEEL_EXCLUDES)
        if version == "editable":
            _build(config, editable=True, output=None)
            return
        self._scratch = Path(tempfile.mkdtemp(prefix="mundi-build-"))
        try:
            built = _build(config, editable=False, output=self._scratch / DATA_FILE)
        except BaseException:
            self._cleanup()
            raise
        build_data["force_include"][str(built)] = f"{config.import_package}/{DATA_FILE}"

    def _require_excludes(self, import_package: str, patterns: tuple[str, ...]) -> None:
        """Fail unless the target excludes ``patterns`` (scoped to the import package).

        Reads the effective ``exclude`` the way hatchling does: the target's own list when
        it has one, else the one of ``[tool.hatch.build]``. Nothing is injected.
        """
        target = self.build_config.target_config
        declared: object = target.get("exclude", self.build_config.build_config.get("exclude", []))
        have = {p for p in declared if isinstance(p, str)} if isinstance(declared, list) else set()  # pyright: ignore[reportUnknownVariableType]
        required = [f"/{import_package}/{p}" for p in patterns]
        missing = [p for p in required if p not in have]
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
    """Set ``dependencies`` to ``[tool.mundi] dependencies`` plus ``mundi-spine>=<spine_version>``."""

    PLUGIN_NAME = "mundi"

    def update(self, metadata: dict[str, Any]) -> None:
        config = read_config(Path(self.root))
        dependencies = list(config.dependencies)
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

_DATA_MEMBER = re.compile(r"[^/]+/data\.sqlite")
_METADATA_MEMBER = re.compile(r"[^/]+\.dist-info/METADATA")


def check_metadata(wheel: Path, *, root: Path | None = None) -> None:
    """Assert that a built wheel agrees with the ``data.sqlite`` inside it.

    Raises ``PackageError`` when the wheel has no single ``<package>/data.sqlite``, when
    its name or version differ from ``_mundi_meta``, or when its ``Requires-Dist`` for
    ``mundi-spine`` is not exactly ``>=built_against_spine`` (and absent when that is
    null). With ``root`` (the package source directory), it also raises when the inputs
    recorded in ``_mundi_meta.inputs`` differ from the committed files: a different file
    set, size or sha256 (ADR 0001, B3).
    """
    wheel = Path(wheel)
    try:
        archive = zipfile.ZipFile(wheel)
    except (OSError, zipfile.BadZipFile) as exc:
        raise PackageError(f"{wheel}: not a readable wheel: {exc}") from exc
    with archive, tempfile.TemporaryDirectory(prefix="mundi-check-") as scratch:
        names = archive.namelist()
        data = [n for n in names if _DATA_MEMBER.fullmatch(n)]
        if len(data) != 1:
            raise PackageError(f"{wheel}: expected one <package>/{DATA_FILE}, found {data}")
        metadata_files = [n for n in names if _METADATA_MEMBER.fullmatch(n)]
        if len(metadata_files) != 1:
            raise PackageError(f"{wheel}: expected one dist-info/METADATA, found {metadata_files}")
        extracted = Path(scratch) / DATA_FILE
        extracted.write_bytes(archive.read(data[0]))
        message = email.parser.BytesParser().parsebytes(archive.read(metadata_files[0]))
        try:
            meta = writer.read_meta(extracted)
        except Exception as exc:  # sqlite3 errors and the like: the file is unusable
            raise PackageError(f"{wheel}: {DATA_FILE} is not a readable mundi file: {exc}") from exc

    package, data_version = str(meta["package"]), str(meta["data_version"])
    if canonicalize_name(message.get("Name", "")) != canonicalize_name(package):
        raise PackageError(f"{wheel}: Name {message.get('Name')!r} != _mundi_meta {package!r}")
    try:
        same_version = Version(message.get("Version", "")) == Version(data_version)
    except InvalidVersion:
        same_version = False
    if not same_version:
        raise PackageError(
            f"{wheel}: Version {message.get('Version')!r} != _mundi_meta data_version "
            f"{data_version!r}"
        )

    spine = meta["built_against_spine"]
    bounds: list[str] = []
    for text in message.get_all("Requires-Dist", []):
        try:
            requirement = Requirement(str(text))
        except InvalidRequirement as exc:
            raise PackageError(f"{wheel}: invalid Requires-Dist {text!r}: {exc}") from exc
        if canonicalize_name(requirement.name) == SPINE_DIST:
            bounds.append(str(text))
    if spine is None:
        if bounds:
            raise PackageError(f"{wheel}: built_against_spine is null but requires {bounds}")
    elif not (len(bounds) == 1 and _is_lower_bound(bounds[0], str(spine))):
        raise PackageError(
            f"{wheel}: Requires-Dist for {SPINE_DIST} is {bounds}, expected "
            f"'{SPINE_DIST}>={spine}' (built_against_spine)"
        )
    if root is not None:
        _check_inputs(wheel, Path(root), meta["inputs"])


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


def _check_inputs(wheel: Path, root: Path, recorded: object) -> None:
    root = root.resolve()
    config = read_config(root)
    committed = {p.relative_to(root).as_posix() for p in _input_files(config)}
    records: dict[str, Any] = {
        r["path"]: r
        for r in recorded  # pyright: ignore[reportGeneralTypeIssues, reportUnknownVariableType]
    }
    if set(records) != committed:
        added = sorted(committed - set(records))
        removed = sorted(set(records) - committed)
        raise PackageError(
            f"{wheel}: inputs differ from the committed files in {root} "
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
