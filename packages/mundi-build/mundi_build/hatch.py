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
    dependencies = ["mundi>=1.0.0a0,<2"]   # static dependencies, merged with the spine bound

    [tool.mundi.built_against]       # optional: dist -> version, stored in _mundi_meta
    mundi-spine = "2026.11.0"

``[tool.mundi]`` rejects unknown keys. ``package`` and ``data_version`` come from
``[project]``. ``spine_version`` becomes both ``_mundi_meta.built_against_spine`` and the
``Requires-Dist`` bound, so the two cannot disagree. ``mundi-spine`` must not be listed in
``dependencies``. The spine itself omits ``spine_version`` and gets no bound.

``SOURCE_DATE_EPOCH`` sets the build time. Without it, the hook uses the commit time of
the last commit touching the schema, data and sources paths. It never reads the wall
clock, so building from an sdist (no git history) needs ``SOURCE_DATE_EPOCH`` in the
environment. Wheel builds write ``data.sqlite`` into a temporary directory and add it to
the wheel at ``<import_package>/data.sqlite``; editable builds publish it into the source
tree through the writer (temporary file plus ``os.replace``, ADR 0003). Both always
rebuild.

What is compared with what: the build never compares anything. It always rebuilds, and
the hashes it records in ``_mundi_meta.inputs`` are those of the files it just read. The
comparison is ``check_metadata(wheel, root=...)``, which checks the committed files in
``root`` (file set, size, sha256) against the ``inputs`` recorded in the built file, and
the wheel ``Requires-Dist`` against ``built_against_spine``. A CSV with CRLF line endings
(a ``core.autocrlf`` checkout) fails the build with an error naming the file.

The wheel ships only the freshly built ``data.sqlite``. The build hook excludes from the
import package everything that plain hatchling would otherwise add: ``*.csv``,
``*.schema.toml``, ``*.tmp``, ``*-journal`` and any ``data.sqlite`` in the source tree.
The sdist drops the last three. ``prepare_metadata_for_build_wheel`` runs before any build
hook, so ``Requires-Dist`` comes from ``pyproject.toml`` alone, never from the built file.
"""

from __future__ import annotations

import email.parser
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface
from hatchling.metadata.plugin.interface import MetadataHookInterface
from hatchling.plugin import hookimpl
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from mundi_build import writer
from mundi_build.sources import load_sources, source_record

__all__ = [
    "DATA_FILE",
    "MundiBuildHook",
    "MundiMetadataHook",
    "PackageConfig",
    "PackageError",
    "build_package",
    "check_metadata",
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
    "built_against",
    "dependencies",
}
_LEFTOVERS = ("data.sqlite", "**/*.tmp", "**/*-journal")
_INPUTS = ("**/*.csv", "**/*.schema.toml")
_DEFAULT_DATA_DIR = "data"
_DEFAULT_SOURCES = "build/sources.toml"


class PackageError(Exception):
    """The package configuration, its build or its built metadata is wrong."""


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
    epoch = _source_date_epoch(config)
    loaded = writer.load_tables(config.schema_dir, config.data_dir)
    sources = [source_record(e) for e in load_sources(config.sources)] if config.sources else []
    # validation: wired when mundi_build.validate lands
    meta = writer.PackageMeta(
        package=config.package,
        provider=config.provider,
        data_version=config.data_version,
        built_against=config.built_against,
        built_against_spine=config.spine_version,
        edge_hash=None,
    )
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


def _source_date_epoch(config: PackageConfig) -> int:
    """``SOURCE_DATE_EPOCH``, else the last commit time of the input paths. Never the clock."""
    text = os.environ.get("SOURCE_DATE_EPOCH")
    if text:
        try:
            return int(text)
        except ValueError as exc:
            raise PackageError(f"SOURCE_DATE_EPOCH must be an integer, got {text!r}") from exc
    paths = {config.schema_dir, config.data_dir}
    if config.sources is not None:
        paths.add(config.sources)
    relative = sorted(p.relative_to(config.root).as_posix() or "." for p in paths)
    message = (
        "no build time: set SOURCE_DATE_EPOCH, or build inside a git checkout whose history "
        f"has a commit touching {', '.join(relative)} (the build never reads the clock)"
    )
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%ct", "--", *relative],
            cwd=config.root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise PackageError(f"{message}; git failed: {exc}") from exc
    stamp = result.stdout.strip()
    if result.returncode != 0 or not stamp.isdigit():
        detail = result.stderr.strip()
        raise PackageError(message + (f"; git said: {detail}" if detail else ""))
    return int(stamp)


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
            self._exclude(config.import_package, _LEFTOVERS)
            return
        if self.target_name != "wheel":
            return
        self._exclude(config.import_package, _LEFTOVERS + _INPUTS)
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

    def _exclude(self, import_package: str, patterns: tuple[str, ...]) -> None:
        """Add patterns, scoped to the import package, to the target's excludes."""
        target = self.build_config.target_config
        existing = target.get("exclude", self.build_config.build_config.get("exclude", []))
        target["exclude"] = [*existing, *(f"/{import_package}/{p}" for p in patterns)]
        self.build_config.__dict__.pop("exclude_spec", None)  # a cached_property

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
