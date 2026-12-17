"""Checks on the artifacts of one release (`.github/workflows/release.yml`, ADR 0004, 0006, 0013).

Run with:

    uv run python scripts/release_check.py DIST_DIR --package NAME --tag TAG --rebuild-dir DIR
    uv run python scripts/release_check.py --plan [TAG]

The first form checks the files in `DIST_DIR`, built from the tag `TAG`; `DIR` holds a second
build of the same tag. Every check that fails is reported and the exit status is 1:

files
    `mundi-spine` and the `mundi-data-*` packages ship one wheel and no sdist (the sdist of
    a data distribution needs the unpublished `mundi-build` and a sibling `spine_root`). `mundi`
    ships one wheel and one sdist. The wheel is named after the package.
tag
    The tag is `<package>/v<version>` and the version of every artifact equals it (PEP 440
    equality, so `2026.11.0` and `2026.11` are the same).
contents
    No file ending in `.csv`, `.schema.toml`, `-journal` or `.tmp` inside any artifact.
size
    A wheel unpacks to at most 25 MiB.
metadata
    Data wheels pass `mundi_build.hatch.check_metadata` (name, version and the exact
    `mundi-spine>=<built_against_spine>` floor against `data.sqlite`; with `--source`, also the
    recorded inputs against the committed files). Every `METADATA` and the `PKG-INFO` of the
    sdist are valid core metadata (what `twine check` would verify without the README render).
floors
    A distribution other than `mundi-spine` has a `mundi-spine>=<floor>` requirement and
    no exact pin (ADR 0006). A data wheel (any distribution but `mundi` and `mundi-spine`)
    also has a `mundi>=<floor>` requirement; an upper bound is allowed.
reproducibility
    The files of `--rebuild-dir` are the files of `DIST_DIR`, byte for byte (ADR 0004).

`--plan [TAG]` prints the build matrix of the workflow as JSON: the package, the tag and the
build flags. With a TAG it holds that package only, and fails when the tag version differs
from the `pyproject.toml` version. Without a TAG (a dry run) it holds every
distribution, each with the tag its current version would get. This form needs only `packaging`.

Release order: `mundi-spine`, then `mundi`, then the `mundi-data-*` packages, which
depend on the first two; `mundi-data-datasus` also depends on `mundi-data-ibge`.
"""

from __future__ import annotations

import argparse
import email.parser
import hashlib
import json
import re
import sys
import tarfile
import tomllib
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from email.message import Message
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIZE_BUDGET = 25 * 1024 * 1024
"""Unpacked size of a wheel, in bytes (ADR 0004)."""
FORBIDDEN_SUFFIXES = (".csv", ".schema.toml", "-journal", ".tmp")
SPINE = "mundi-spine"
CORE = "mundi"
CONTENT_TYPES = ("text/plain", "text/x-rst", "text/markdown")


class ReleaseError(Exception):
    """The artifacts are not fit to be published; the message says why."""


@dataclass(frozen=True)
class Distribution:
    """A distribution that may be released."""

    name: str
    directory: str
    """Source directory, relative to the repository root."""
    wheel_only: bool
    data: bool
    """Whether the wheel carries a `data.sqlite` (and so passes `check_metadata`)."""


DISTRIBUTIONS = (
    Distribution(SPINE, "packages/mundi-spine", wheel_only=True, data=True),
    Distribution("mundi", ".", wheel_only=False, data=False),
    Distribution("mundi-data-un", "packages/mundi-data-un", wheel_only=True, data=True),
    Distribution("mundi-data-ibge", "packages/mundi-data-ibge", wheel_only=True, data=True),
    Distribution("mundi-data-datasus", "packages/mundi-data-datasus", wheel_only=True, data=True),
    Distribution(
        "mundi-data-naturalearth", "packages/mundi-data-naturalearth", wheel_only=True, data=True
    ),
    Distribution(
        "mundi-data-worldbank", "packages/mundi-data-worldbank", wheel_only=True, data=True
    ),
    Distribution("mundi-data-factbook", "packages/mundi-data-factbook", wheel_only=True, data=True),
    Distribution("mundi-data-unicode", "packages/mundi-data-unicode", wheel_only=True, data=True),
)
"""In release order. `mundi-build` is deliberately absent: it is never published."""


def distribution(name: str) -> Distribution:
    for dist in DISTRIBUTIONS:
        if dist.name == name:
            return dist
    raise ReleaseError(f"{name!r} is not a releasable distribution")


# ------------------------------------------------------------------------ tags


def parse_tag(tag: str) -> tuple[Distribution, str]:
    """Split `<package>/v<version>` into the distribution and the version text."""
    package, slash, rest = tag.partition("/")
    if not slash or not rest.startswith("v") or not rest[1:]:
        raise ReleaseError(f"tag {tag!r} is not '<package>/v<version>'")
    version = rest[1:]
    from packaging.version import InvalidVersion, Version

    try:
        Version(version)
    except InvalidVersion as exc:
        raise ReleaseError(f"tag {tag!r}: {version!r} is not a PEP 440 version") from exc
    return distribution(package), version


def source_version(dist: Distribution, root: Path = ROOT) -> str:
    """The `[project] version` of the distribution's `pyproject.toml`."""
    with (root / dist.directory / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def plan(tag: str | None, root: Path = ROOT) -> dict[str, list[dict[str, object]]]:
    """The build matrix: one entry for `tag`, or every distribution without a tag."""
    if tag is None:
        entries = [(dist, source_version(dist, root)) for dist in DISTRIBUTIONS]
    else:
        dist, version = parse_tag(tag)
        found = source_version(dist, root)
        if _version(found) != _version(version):
            raise ReleaseError(
                f"tag {tag!r} says {version}, but {dist.directory}/pyproject.toml says {found}"
            )
        entries = [(dist, version)]
    return {
        "include": [
            {
                "package": dist.name,
                "tag": f"{dist.name}/v{version}",
                "version": version,
                "wheel_only": dist.wheel_only,
            }
            for dist, version in entries
        ]
    }


def _version(text: str) -> object:
    from packaging.version import Version

    return Version(text)


# ----------------------------------------------------------------------- files


def check_release(
    dist_dir: Path,
    package: str,
    tag: str,
    rebuild_dir: Path,
    *,
    source: Path | None = None,
) -> list[str]:
    """Every problem found in `dist_dir` (empty when it is fit to publish).

    `source` is the package source directory; with it, data wheels also have their recorded
    inputs compared with the committed files.
    """
    dist = distribution(package)
    problems: list[str] = []
    try:
        tag_dist, version = parse_tag(tag)
    except ReleaseError as exc:
        return [str(exc)]
    if tag_dist != dist:
        return [f"tag {tag!r} is for {tag_dist.name}, not for {package}"]

    files = sorted(_files(dist_dir)) if dist_dir.is_dir() else []
    wheels = [p for p in files if p.suffix == ".whl"]
    sdists = [p for p in files if p.name.endswith(".tar.gz")]
    others = [p for p in files if p not in wheels and p not in sdists]
    if len(wheels) != 1:
        problems.append(f"expected one wheel in {dist_dir}, found {[p.name for p in wheels]}")
    if dist.wheel_only and sdists:
        problems.append(f"{package} ships wheels only, found {[p.name for p in sdists]}")
    if not dist.wheel_only and len(sdists) != 1:
        problems.append(f"expected one sdist in {dist_dir}, found {[p.name for p in sdists]}")
    if others:
        problems.append(f"unexpected files in {dist_dir}: {[p.name for p in others]}")

    for wheel in wheels:
        problems += _check_wheel(wheel, dist, version, source)
    for sdist in sdists:
        problems += _check_sdist(sdist, dist, version)
    problems += _check_reproducible(dist_dir, rebuild_dir)
    return problems


def _check_wheel(wheel: Path, dist: Distribution, version: str, source: Path | None) -> list[str]:
    try:
        archive = zipfile.ZipFile(wheel)
    except (OSError, zipfile.BadZipFile) as exc:
        return [f"{wheel.name}: not a readable wheel: {exc}"]
    problems: list[str] = []
    with archive:
        infos = [i for i in archive.infolist() if not i.is_dir()]
        problems += _forbidden(wheel.name, [i.filename for i in infos])
        size = sum(i.file_size for i in infos)
        if size > SIZE_BUDGET:
            problems.append(
                f"{wheel.name}: {size} bytes unpacked exceed the budget of {SIZE_BUDGET}"
            )
        metadata = [
            i.filename for i in infos if re.fullmatch(r"[^/]+\.dist-info/METADATA", i.filename)
        ]
        if len(metadata) != 1:
            return [*problems, f"{wheel.name}: expected one dist-info/METADATA, found {metadata}"]
        message = email.parser.BytesParser().parsebytes(archive.read(metadata[0]))
    problems += _check_message(wheel.name, message, dist, version)
    if dist.data:
        from mundi_build.hatch import PackageError, check_metadata

        try:
            check_metadata(wheel, root=source)
        except PackageError as exc:
            problems.append(str(exc))
    return problems


def _check_sdist(sdist: Path, dist: Distribution, version: str) -> list[str]:
    try:
        with tarfile.open(sdist, "r:gz") as archive:
            members = [m for m in archive.getmembers() if m.isfile()]
            info = [m for m in members if re.fullmatch(r"[^/]+/PKG-INFO", m.name)]
            handle = archive.extractfile(info[0]) if len(info) == 1 else None
            text = handle.read() if handle is not None else b""
    except (OSError, tarfile.TarError) as exc:
        return [f"{sdist.name}: not a readable sdist: {exc}"]
    problems = _forbidden(sdist.name, [m.name for m in members])
    if len(info) != 1:
        return [*problems, f"{sdist.name}: expected one PKG-INFO, found {[m.name for m in info]}"]
    message = email.parser.BytesParser().parsebytes(text)
    return problems + _check_message(sdist.name, message, dist, version)


def _forbidden(artifact: str, names: Sequence[str]) -> list[str]:
    bad = sorted(n for n in names if n.endswith(FORBIDDEN_SUFFIXES))
    return [f"{artifact}: contains {n}" for n in bad]


def _check_message(artifact: str, message: Message, dist: Distribution, version: str) -> list[str]:
    """Core metadata is valid (twine check, minus the README render) and agrees with the tag."""
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.specifiers import InvalidSpecifier, SpecifierSet
    from packaging.utils import canonicalize_name
    from packaging.version import InvalidVersion, Version

    problems: list[str] = []
    for field in ("Metadata-Version", "Name", "Version"):
        if not message.get(field):
            problems.append(f"{artifact}: metadata has no {field}")
    name = message.get("Name", "")
    if name and canonicalize_name(name) != canonicalize_name(dist.name):
        problems.append(f"{artifact}: Name {name!r} is not {dist.name!r}")
    try:
        built = Version(message.get("Version", ""))
    except InvalidVersion:
        problems.append(f"{artifact}: Version {message.get('Version')!r} is not PEP 440")
    else:
        if built != Version(version):
            problems.append(f"{artifact}: Version {built} differs from the tag version {version}")
    kind = message.get("Description-Content-Type")
    if kind is not None and kind.split(";")[0].strip().lower() not in CONTENT_TYPES:
        problems.append(
            f"{artifact}: Description-Content-Type {kind!r} is not one of {CONTENT_TYPES}"
        )
    python = message.get("Requires-Python")
    if python is not None:
        try:
            SpecifierSet(python)
        except InvalidSpecifier:
            problems.append(f"{artifact}: Requires-Python {python!r} is invalid")

    spine: list[Requirement] = []
    core: list[Requirement] = []
    for text in message.get_all("Requires-Dist", []):
        try:
            requirement = Requirement(str(text))
        except InvalidRequirement as exc:
            problems.append(f"{artifact}: invalid Requires-Dist {text!r}: {exc}")
            continue
        if canonicalize_name(requirement.name) == SPINE:
            spine.append(requirement)
        elif canonicalize_name(requirement.name) == CORE:
            core.append(requirement)
    if dist.name != SPINE:
        operators = [s.operator for r in spine for s in r.specifier]
        if ">=" not in operators:
            problems.append(f"{artifact}: no '{SPINE}>=<floor>' in Requires-Dist (ADR 0006)")
        if "==" in operators or "===" in operators:
            problems.append(f"{artifact}: {SPINE} must have a floor, not an exact pin (ADR 0006)")
    core_operators = [s.operator for r in core for s in r.specifier]
    if dist.name not in (CORE, SPINE) and ">=" not in core_operators:
        problems.append(f"{artifact}: no '{CORE}>=<floor>' in Requires-Dist (data wheel)")
    return problems


def _check_reproducible(dist_dir: Path, rebuild_dir: Path) -> list[str]:
    first, second = _digests(dist_dir), _digests(rebuild_dir)
    problems = [f"{n}: missing from the second build" for n in sorted(first.keys() - second.keys())]
    problems += [f"{n}: missing from the first build" for n in sorted(second.keys() - first.keys())]
    problems += [
        f"{n}: the second build of the same tag differs (ADR 0004)"
        for n in sorted(first.keys() & second.keys())
        if first[n] != second[n]
    ]
    return problems


def _digests(directory: Path) -> dict[str, str]:
    if not directory.is_dir():
        return {}
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in _files(directory)}


def _files(directory: Path) -> Iterator[Path]:
    """The artifacts in `directory`; `uv build` also drops a `.gitignore` there, which is not one."""
    return (p for p in directory.iterdir() if p.is_file() and p.name != ".gitignore")


# -------------------------------------------------------------------------- CLI


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("dist_dir", nargs="?", type=Path)
    parser.add_argument("--package")
    parser.add_argument("--tag")
    parser.add_argument("--rebuild-dir", type=Path)
    parser.add_argument("--source", type=Path, help="package source directory (committed inputs)")
    parser.add_argument(
        "--plan", nargs="?", const="", metavar="TAG", help="print the build matrix and exit"
    )
    args = parser.parse_args(argv)

    if args.plan is not None:
        try:
            print(json.dumps(plan(args.plan or None), separators=(",", ":")))
        except ReleaseError as exc:
            print(f"release_check: {exc}", file=sys.stderr)
            return 1
        return 0

    if args.dist_dir is None or not args.package or not args.tag or args.rebuild_dir is None:
        parser.error("DIST_DIR, --package, --tag and --rebuild-dir are required")
    try:
        source = args.source
        if source is None:
            source = ROOT / distribution(args.package).directory
        problems = check_release(
            args.dist_dir, args.package, args.tag, args.rebuild_dir, source=source
        )
    except ReleaseError as exc:
        problems = [str(exc)]
    for problem in problems:
        print(f"release_check: FAIL {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"release_check: {args.package} {args.tag}: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
