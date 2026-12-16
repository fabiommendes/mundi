"""The data checks of `scripts/check.sh` (ADR 0001): build, codec, reproducibility, verify.

Run with `uv run python scripts/data_checks.py [--out DIR] [STEP ...]`. Without steps it
runs all of them, in this order. A failing step prints why and the script exits 1 after
the other steps ran (a failed `build` stops the steps that need the built files).

roundtrip
    The CSV codec round trip (ADR 0004) of every committed table of every package.
build
    Build `data.sqlite` of every workspace member that has `[tool.mundi]` from its committed
    tables, with a fixed SOURCE_DATE_EPOCH. Build errors fail the step.
stale-editable
    The editable `data.sqlite` in the tree (what `uv sync` built) records the same input
    hashes as the committed files; otherwise uv's cache keys missed a change.
wheels
    Build the wheel of the root project and of every data package; the data wheels pass
    `check_metadata` (C0006.1, recorded inputs equal the committed files), have no
    runtime dependency beyond `mundi` and `mundi-spine`, no wheel exceeds 25 MiB
    unpacked, and the root `[project.dependencies]` equal `runtime-dependencies.txt` (C0002.2).
double-build
    Build every data package twice in separate processes and compare the bytes. Under
    libfaketime at two distant dates when `faketime` is installed. Without it, a message says
    the clock part was skipped (the builds still differ if they read the clock with
    sub-second resolution), except when the environment variable `CI` is set: then the step
    fails.
verify
    `mundi.verify()` over the freshly built files.
hashes
    Print `sha256(canonical_dump)` per package. CI compares them across the matrix jobs.

Nothing here downloads data.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from collections.abc import Callable, Mapping, Sequence
from email.parser import BytesParser
from pathlib import Path

from mundi_build import codec
from mundi_build.hatch import PackageConfig, PackageError, check_metadata, read_configs
from mundi_build.schema import BUILTIN_SCHEMAS, TableSchema, load_schema
from mundi_build.writer import canonical_dump, read_meta
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent.parent
EPOCH = 1_767_225_600
"""SOURCE_DATE_EPOCH of every build here (2026-01-01T00:00:00Z)."""
SIZE_BUDGET = 25 * 1024 * 1024
"""Installed size of a wheel, in bytes (ADR 0004)."""
ALLOWLIST = Path(__file__).with_name("runtime-dependencies.txt")
FAKE_DATES = ("2001-02-03 04:05:06", "2035-11-12 13:14:15")
DATA_DEPENDENCIES = frozenset({"mundi", "mundi-spine"})
STEPS = ("roundtrip", "build", "stale-editable", "wheels", "double-build", "verify", "hashes")
BUILD_ONE = "build-one"


class CheckFailed(Exception):
    """A data check failed; the message says what and where."""


# ------------------------------------------------------------------- discovery


def data_packages(root: Path) -> list[PackageConfig]:
    """One config per provider of every workspace member of `root` with `[tool.mundi]`."""
    with (root / "pyproject.toml").open("rb") as handle:
        patterns: list[str] = (
            tomllib.load(handle)
            .get("tool", {})
            .get("uv", {})
            .get("workspace", {})
            .get("members", [])
        )
    found: list[PackageConfig] = []
    for directory in sorted({d for pattern in patterns for d in root.glob(pattern)}):
        pyproject = directory / "pyproject.toml"
        if not pyproject.is_file():
            continue
        with pyproject.open("rb") as handle:
            if "mundi" in tomllib.load(handle).get("tool", {}):
                found.extend(read_configs(directory))
    return found


def built_path(out: Path, config: PackageConfig) -> Path:
    return out / "build" / config.package / config.provider / "data.sqlite"


# ----------------------------------------------------------------- the steps


def roundtrip(packages: Sequence[PackageConfig]) -> None:
    """Byte round trip of every committed CSV through the codec."""
    checked = 0
    for config in packages:
        schemas: list[TableSchema] = [
            load_schema(p) for p in sorted(config.schema_dir.glob("*.schema.toml"))
        ]
        schemas += [
            s for s in BUILTIN_SCHEMAS.values() if (config.data_dir / f"{s.name}.csv").is_file()
        ]
        for schema in schemas:
            files = [config.data_dir / f"{schema.name}.csv"]
            files += sorted(config.data_dir.glob(f"{schema.name}--*.csv"))
            for path in files:
                if not path.is_file():
                    continue
                try:
                    codec.check_roundtrip(path, schema)
                except codec.CodecError as exc:
                    raise CheckFailed(f"codec round trip: {exc}") from exc
                checked += 1
    print(f"{checked} committed files round-trip")


def build(packages: Sequence[PackageConfig], out: Path) -> dict[str, Path]:
    """Build every provider of every package into `out`; return `{provider: data.sqlite}`."""
    files: dict[str, Path] = {}
    os.environ["SOURCE_DATE_EPOCH"] = str(EPOCH)
    for config in sorted(packages, key=lambda c: c.provider != "mundi"):
        target = built_path(out, config)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            build_one(config.root, target, config.provider)
        except PackageError as exc:
            raise CheckFailed(f"{config.package}: build failed: {exc}") from exc
        files[config.provider] = target
        print(f"built {config.package} {config.provider} ({target.stat().st_size} bytes)")
    return files


def build_one(root: Path, target: Path, provider: str | None = None) -> None:
    from mundi_build.hatch import build_package

    build_package(root, provider=provider, output=target)


def stale_editable(packages: Sequence[PackageConfig], out: Path) -> None:
    """The in-tree `data.sqlite` records the inputs of the files committed now."""
    for config in packages:
        editable = config.data_path
        label = f"{config.package} {config.provider}"
        if not editable.is_file():
            print(f"{label}: no editable data.sqlite in the tree")
            continue
        fresh = read_meta(built_path(out, config))["inputs"]
        recorded = read_meta(editable)["inputs"]
        if recorded != fresh:
            names = sorted(_input_diff(recorded, fresh))
            raise CheckFailed(
                f"{label}: the editable {editable} was built from other inputs than "
                f"the committed files (differ: {', '.join(names[:5])}); run "
                f"`uv sync --all-packages --reinstall-package {config.package}`"
            )
        print(f"{label}: editable data.sqlite is current")


def _input_diff(old: object, new: object) -> set[str]:
    left = {r["path"]: r["sha256"] for r in old}  # pyright: ignore[reportGeneralTypeIssues, reportUnknownVariableType]
    right = {r["path"]: r["sha256"] for r in new}  # pyright: ignore[reportGeneralTypeIssues, reportUnknownVariableType]
    return {p for p in left.keys() | right.keys() if left.get(p) != right.get(p)}


def wheels(root: Path, packages: Sequence[PackageConfig], out: Path) -> None:
    """Build the wheels and check metadata, dependencies and installed size."""
    check_allowlist(root / "pyproject.toml", ALLOWLIST)
    projects = [
        root,
        *dict.fromkeys(p.root for p in packages),
    ]  # a root once, however many providers
    for project in projects:
        wheel = build_wheel(project, out / "wheels")
        size = installed_size(wheel)
        print(f"{wheel.name}: {size / 1024 / 1024:.2f} MiB installed")
        if size > SIZE_BUDGET:
            raise CheckFailed(
                f"{wheel.name}: {size} bytes installed exceed the budget of {SIZE_BUDGET}"
            )
        if project == root:
            continue
        try:
            check_metadata(wheel, root=project)
        except PackageError as exc:
            raise CheckFailed(str(exc)) from exc
        declared = {
            canonicalize_name(dist)
            for config in packages
            if config.root == project
            for dist in config.dependency_roots
        }
        extra = sorted(runtime_dependencies(wheel) - DATA_DEPENDENCIES - declared)
        if extra:
            raise CheckFailed(
                f"{wheel.name}: runtime dependencies beyond mundi, mundi-spine and "
                f"dependency_roots: {extra} (ADR 0002)"
            )


def build_wheel(project: Path, directory: Path) -> Path:
    """Build the wheel of `project` with hatchling in a subprocess; return its path."""
    directory.mkdir(parents=True, exist_ok=True)
    snippet = "import sys, hatchling.build as b; print(b.build_wheel(sys.argv[1]))"
    env = {**os.environ, "SOURCE_DATE_EPOCH": str(EPOCH)}
    run = subprocess.run(
        [sys.executable, "-c", snippet, str(directory)],
        cwd=project,
        env=env,
        capture_output=True,
        check=False,
        text=True,
    )
    if run.returncode != 0:
        raise CheckFailed(f"wheel build of {project} failed:\n{run.stdout}{run.stderr}")
    return directory / run.stdout.strip().splitlines()[-1]


def installed_size(wheel: Path) -> int:
    """Bytes the wheel takes once unpacked."""
    with zipfile.ZipFile(wheel) as archive:
        return sum(i.file_size for i in archive.infolist() if not i.is_dir())


def runtime_dependencies(wheel: Path) -> set[str]:
    """Canonical names of the wheel's `Requires-Dist` entries that are not extras."""
    with zipfile.ZipFile(wheel) as archive:
        name = next(n for n in archive.namelist() if n.endswith(".dist-info/METADATA"))
        message = BytesParser().parsebytes(archive.read(name))
    names: set[str] = set()
    for text in message.get_all("Requires-Dist", []):
        requirement = Requirement(str(text))
        if requirement.marker is None or "extra" not in str(requirement.marker):
            names.add(canonicalize_name(requirement.name))
    return names


def check_allowlist(pyproject: Path, allowlist: Path) -> None:
    """`[project.dependencies]` of `pyproject` equal the allowlist, as requirements (C0002.2)."""
    with pyproject.open("rb") as handle:
        declared = tomllib.load(handle).get("project", {}).get("dependencies", [])
    allowed = [
        line.strip()
        for line in allowlist.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    have, want = {str(Requirement(d)) for d in declared}, {str(Requirement(a)) for a in allowed}
    if have != want:
        raise CheckFailed(
            f"{pyproject}: runtime dependencies differ from {allowlist.name}: "
            f"not allowed {sorted(have - want)}, missing {sorted(want - have)}. "
            "Adding one needs a new ADR (ADR 0002, C0002.2)"
        )
    print(f"runtime dependencies match the allowlist: {sorted(want)}")


def find_faketime() -> str | None:
    """The path of `faketime`; `None` outside CI when it is missing, an error in CI."""
    found = shutil.which("faketime")
    if found is None and os.environ.get("CI"):
        raise CheckFailed("faketime is required in CI (install libfaketime): none found on PATH")
    return found


def double_build(
    packages: Sequence[PackageConfig],
    out: Path,
    *,
    faketime: str | None,
    command: Callable[[PackageConfig, Path], Sequence[str]] | None = None,
) -> None:
    """Build each package twice in separate processes; the two files must be equal bytes.

    With `faketime` (the path of the executable) the first build runs at `FAKE_DATES[0]`
    and the second at `FAKE_DATES[1]`. `command(config, target)` is the build command, by
    default `build-one` of this script.
    """
    if faketime is None:
        print("faketime not found: the clock part of the double build is skipped")
    for config in packages:
        paths: list[Path] = []
        for turn in (0, 1):
            target = out / "double" / config.package / config.provider / str(turn) / "data.sqlite"
            target.parent.mkdir(parents=True, exist_ok=True)
            argv = list(
                command(config, target)
                if command
                else [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    BUILD_ONE,
                    str(config.root),
                    str(target),
                    config.provider,
                ]
            )
            if faketime is not None:
                argv = [faketime, FAKE_DATES[turn], *argv]
            run = subprocess.run(
                argv,
                env={**os.environ, "SOURCE_DATE_EPOCH": str(EPOCH)},
                capture_output=True,
                check=False,
                text=True,
            )
            if run.returncode != 0:
                raise CheckFailed(
                    f"{config.package} {config.provider}: build {turn + 1} failed:\n"
                    f"{run.stdout}{run.stderr}"
                )
            paths.append(target)
        first, second = (p.read_bytes() for p in paths)
        if first != second:
            raise CheckFailed(
                f"{config.package} {config.provider}: two builds differ{_first_difference(*paths)}"
            )
        print(
            f"{config.package} {config.provider}: two builds are byte-identical"
            + (" under two clocks" if faketime else "")
        )


def _first_difference(first: Path, second: Path) -> str:
    one, two = canonical_dump(first).splitlines(), canonical_dump(second).splitlines()
    for number, (a, b) in enumerate(zip(one, two, strict=False), 1):
        if a != b:
            return (
                f"; first difference in the content, dump line {number}: {a[:120]!r} != {b[:120]!r}"
            )
    return "; the content is equal, so only the file layout differs"


def verify(files: Mapping[str, Path]) -> None:
    """`mundi.verify()` over `files` (`{provider: data.sqlite}`) as the discovered providers."""
    os.environ["MUNDI_PROVIDERS_PATH"] = os.pathsep.join(f"{k}={v}" for k, v in files.items())
    from mundi import _providers
    from mundi._verify import verify as run_verify

    _providers.close()
    try:
        report = run_verify()
    finally:
        _providers.close()
    print(report)
    if not report.ok:
        raise CheckFailed("mundi.verify() reported findings")


def hashes(packages: Sequence[PackageConfig], out: Path) -> None:
    """Print the canonical-dump hash of every built package."""
    for config in packages:
        digest = hashlib.sha256(canonical_dump(built_path(out, config))).hexdigest()
        print(f"canonical-dump sha256 {config.package} {config.provider} {digest}")


# ------------------------------------------------------------------------ main


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="data_checks")
    parser.add_argument("--out", type=Path, help="work directory (default: a temporary one)")
    parser.add_argument("--root", type=Path, default=ROOT, help="workspace root")
    parser.add_argument("steps", nargs="*", help=f"any of: {', '.join(STEPS)}")
    args = parser.parse_args(argv)
    if args.steps[:1] == [BUILD_ONE]:
        os.environ.setdefault("SOURCE_DATE_EPOCH", str(EPOCH))
        build_one(Path(args.steps[1]), Path(args.steps[2]), *args.steps[3:4])
        return 0
    unknown = [s for s in args.steps if s not in STEPS]
    if unknown:
        parser.error(f"unknown steps: {unknown}")
    steps = args.steps or list(STEPS)
    if "build" not in steps and {"stale-editable", "verify", "hashes"} & set(steps):
        steps.insert(0, "build")  # these read the built files
    root: Path = args.root.resolve()
    packages = data_packages(root)
    scratch = None if args.out else tempfile.TemporaryDirectory(prefix="mundi-checks-")
    out = args.out or Path(scratch.name if scratch else ".")
    files: dict[str, Path] = {}
    failures: list[str] = []
    try:
        for step in steps:
            print(f"\n--> data check: {step}")
            try:
                if step == "roundtrip":
                    roundtrip(packages)
                elif step == "build":
                    files = build(packages, out)
                elif step == "stale-editable":
                    stale_editable(packages, out)
                elif step == "wheels":
                    wheels(root, packages, out)
                elif step == "double-build":
                    double_build(packages, out, faketime=find_faketime())
                elif step == "verify":
                    verify(files)
                elif step == "hashes":
                    hashes(packages, out)
            except CheckFailed as exc:
                print(f"FAILED {step}: {exc}", file=sys.stderr)
                failures.append(step)
                if step == "build":
                    break
    finally:
        if scratch is not None:
            scratch.cleanup()
    if failures:
        print(f"\ndata checks failed: {', '.join(failures)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
