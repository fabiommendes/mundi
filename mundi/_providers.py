"""Provider discovery, the process snapshot and the import checks (ADR 0003, 0007, 0008).

Importing this module never touches a file. The first call that needs data takes the
snapshot: it opens every provider's ``data.sqlite`` once, reads its ``_mundi_meta``,
runs the import checks and keeps one connection per provider until ``close()``.

Discovery, in order of precedence:

1. the registry set by ``_set_registry`` (tests);
2. the environment variable ``MUNDI_PROVIDERS_PATH``, when it is not empty: entries
   separated by ``os.pathsep``, each ``provider=path-to-data.sqlite``. It replaces
   entry point discovery;
3. the entry point group ``mundi.data``: the name is the provider id and the value is
   the import package holding ``data.sqlite`` (located without importing it, see ``_locate``).

Import checks. Each failure disables that provider only, and the reason shows in
``providers()``. They run in this order:

* per provider: the file opens, ``_mundi_meta`` is readable, ``schema_version`` is in
  ``SUPPORTED_SCHEMA_VERSIONS`` and ``_mundi_meta.provider`` is the registered id;
* spine (provider id ``mundi``): a provider that sets ``built_against_spine`` needs the
  spine installed and ``built_against_spine <= spine data_version``. Versions are
  compared as CalVer ``YYYY.MM[.N]`` with an optional pre-release suffix (``devN``,
  ``aN``, ``bN``, ``rcN``): numeric tuples, never strings, and a pre-release sorts
  below its final release (``2026.11.0a0 < 2026.11.0``);
* ``_mundi_refs`` ids resolve in the spine's ``region`` table or in the ``region`` table
  of a provider whose distribution is a key of ``built_against``. A dependency that is
  not installed (or already disabled) resolves nothing;
* namespaces: two providers declaring an equal prefix (``<scope>-<system>``) are both
  disabled, unless one of them is the spine, which is never disabled; a system listed in
  the spine's ``_mundi_reserved_tags`` disables the provider declaring it;
* admin levels: among the enabled data packages, two or more declaring a code system for
  the same ``(scope, admin_level)`` with ``admin_level`` 1 or 2 are all disabled, whoever
  the others are (ADR 0011). The spine is never disabled and never counted; systems with a
  NULL ``admin_level`` are not considered;
* code aliases (kinds ``former_code``, ``iso3166_2_dual``, ``legacy_0x``,
  ``alternate_code``): the same string in two providers disables the data packages
  involved, never the spine;
* column names (ADR 0009): within one provider and one universe, two data tables must
  not export the same non-key column, or ``provider.column`` would not mean one thing.
  The provider is disabled. The spine is never disabled;
* table keys (ADR 0004): a data table of the ``historic`` universe has the primary key
  ``(id, year)``, one of the ``region`` universe has ``(id)``, with ``id`` a ``NOT NULL``
  ``TEXT`` column and ``year`` a ``NOT NULL`` ``INTEGER`` one. Any other key would break
  "one row per id" or "one row per (id, year)". The provider is disabled. The spine is
  never disabled.

A table that is absent from a file counts as empty. Each check only considers providers
that are still enabled when it starts.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib import metadata, util
from pathlib import Path
from typing import Any

from mundi import _firstparty
from mundi.errors import MundiStaleDataWarning, ProviderDisabled

__all__ = [
    "ProviderInfo",
    "close",
    "providers",
    "query",
    "snapshot_id",
]

ENTRY_POINT_GROUP = "mundi.data"
ENV_PROVIDERS_PATH = "MUNDI_PROVIDERS_PATH"
SPINE_PROVIDER = "mundi"
SUPPORTED_SCHEMA_VERSIONS = frozenset({1})
CODE_ALIAS_KINDS = ("former_code", "iso3166_2_dual", "legacy_0x", "alternate_code")
NON_DATA_TABLES = frozenset({"region", "region_m2m", "level_coverage", "admin_levels"})
"""Tables that carry identity and hierarchy, not columns users select by qualified name."""
KEY_COLUMNS = frozenset({"id", "year"})
"""Key columns of data tables; they are not exported as data columns."""
_REASON_LIST_LIMIT = 5
_QUERY_ATTEMPTS = 5
_REQUIRED_META = (
    "package",
    "provider",
    "data_version",
    "schema_version",
    "built_against",
    "built_against_spine",
    "inputs",
)

Params = Sequence[Any] | Mapping[str, Any]
License = tuple[str, str | None, str | None, str | None]


@dataclass(frozen=True)
class ProviderInfo:
    """What ``providers()`` reports about one provider.

    ``licenses`` holds one ``(source_id, license, attribution, license_status)`` tuple per
    row of the provider's ``_mundi_sources``. ``stale`` is true when the file on disk is no
    longer the one the snapshot opened. ``disabled_reason`` is ``None`` for an enabled
    provider.
    """

    provider: str
    distribution: str | None
    path: Path | None
    data_version: str | None
    schema_version: int | None
    built_against_spine: str | None
    licenses: tuple[License, ...]
    stale: bool
    disabled_reason: str | None


@dataclass(frozen=True)
class _Entry:
    """A discovered provider: where its file is, or why it cannot be used."""

    provider: str
    distribution: str | None
    path: Path | None
    reason: str | None = None


class _Provider:
    """Runtime state of one provider inside a snapshot."""

    def __init__(self, entry: _Entry) -> None:
        self.provider = entry.provider
        self.distribution = entry.distribution
        self.path = entry.path
        self.reason = entry.reason
        self.con: sqlite3.Connection | None = None
        self.lock = threading.Lock()
        self.meta: dict[str, str] = {}
        self.stat: tuple[int, int, int] | None = None
        self.attempted = False
        self.licenses: tuple[License, ...] = ()

    @property
    def enabled(self) -> bool:
        return self.reason is None

    @property
    def package(self) -> str | None:
        """The distribution name: from the entry point, else ``_mundi_meta.package``."""
        return self.distribution or self.meta.get("package")

    def disable(self, reason: str) -> None:
        """Disable the provider. The first reason wins."""
        if self.reason is None:
            self.reason = reason

    def run(self, sql: str, params: Params = ()) -> list[tuple[Any, ...]]:
        """Execute ``sql`` under the provider lock. A missing table gives no rows."""
        with self.lock:
            con = self.con
            if con is None:
                raise sqlite3.ProgrammingError("the provider connection is closed")
            try:
                return con.execute(sql, params).fetchall()
            except sqlite3.OperationalError as exc:
                if str(exc).startswith("no such table"):
                    return []
                raise


# ------------------------------------------------------------------------ state

_state_lock = threading.RLock()
_snapshot: dict[str, _Provider] | None = None
_registry_override: list[_Entry] | None = None
_orphans: list[dict[str, _Provider]] = []


def _after_fork_in_child() -> None:
    """Forget the parent's snapshot: no lock held at fork time survives in the child.

    The inherited connections stay referenced and are never closed: the thread that
    held a connection mutex at fork time does not exist in the child, so closing one
    could block forever.
    """
    global _state_lock, _snapshot
    if _snapshot is not None:
        _orphans.append(_snapshot)
    _state_lock = threading.RLock()
    _snapshot = None


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_in_child)


def _set_registry(paths: Mapping[str, Path | str] | None) -> None:
    """Replace discovery with ``{provider: data.sqlite path}`` (tests); ``None`` undoes it.

    Releases the current snapshot, so the next use takes a new one.
    """
    global _registry_override
    close()
    if paths is None:
        _registry_override = None
    else:
        _registry_override = [_Entry(name, None, Path(path)) for name, path in paths.items()]


def close() -> None:
    """Release the snapshot: close every connection. The next use takes a new snapshot."""
    global _snapshot
    with _state_lock:
        snap, _snapshot = _snapshot, None
    if snap is None:
        return
    for provider in snap.values():
        with provider.lock:
            if provider.con is not None:
                provider.con.close()
                provider.con = None


def _get_snapshot() -> dict[str, _Provider]:
    """The process snapshot; the first call takes it, under the module lock."""
    global _snapshot
    snap = _snapshot
    if snap is not None:
        return snap
    with _state_lock:
        if _snapshot is None:
            _snapshot = _take_snapshot()
        return _snapshot


# -------------------------------------------------------------------- public API


def providers() -> list[ProviderInfo]:
    """Describe every discovered provider, sorted by id; takes the snapshot if needed."""
    snap = _get_snapshot()
    result: list[ProviderInfo] = []
    for name in sorted(snap):
        p = snap[name]
        version = p.meta.get("schema_version")
        result.append(
            ProviderInfo(
                provider=name,
                distribution=p.package,
                path=p.path,
                data_version=p.meta.get("data_version"),
                schema_version=int(version) if version is not None and version.isdigit() else None,
                built_against_spine=p.meta.get("built_against_spine"),
                licenses=p.licenses,
                stale=_is_stale(p),
                disabled_reason=p.reason,
            )
        )
    return result


def snapshot_id() -> str:
    """Hex sha256 over the sorted ``(provider, data_version, st_ino, st_mtime_ns, st_size)`` of enabled providers.

    Two processes with the same id read the same files. A parent compares its id with
    the workers' to detect an upgrade that happened in between (ADR 0003).
    """
    snap = _get_snapshot()
    lines = [
        f"{name}\t{p.meta['data_version']}\t{p.stat or (0, 0, 0)}"
        for name, p in sorted(snap.items())
        if p.enabled
    ]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def query(provider: str, sql: str, params: Params = ()) -> list[tuple[Any, ...]]:
    """Run a read-only statement on one provider's snapshot connection; return all rows.

    Raises ``ProviderNotInstalled`` for an unknown id and ``ProviderDisabled`` for a
    disabled one. Execute and fetch happen under the provider lock.
    """
    for attempt in range(_QUERY_ATTEMPTS):
        p = _get_snapshot().get(provider)
        if p is None:
            raise _firstparty.not_installed(provider)
        if p.reason is not None:
            raise ProviderDisabled(provider, p.reason)
        try:
            return p.run(sql, params)
        except sqlite3.ProgrammingError:
            if attempt == _QUERY_ATTEMPTS - 1:  # closed by concurrent close() calls: retry
                raise
    raise AssertionError("unreachable")  # pragma: no cover


# --------------------------------------------------------------------- discovery


def _entry_points() -> Sequence[metadata.EntryPoint]:
    return metadata.entry_points(group=ENTRY_POINT_GROUP)


def _discover() -> list[_Entry]:
    if _registry_override is not None:
        return list(_registry_override)
    env = os.environ.get(ENV_PROVIDERS_PATH)
    if env:
        return _parse_env(env)
    return [_from_entry_point(ep) for ep in _entry_points()]


def _parse_env(value: str) -> list[_Entry]:
    entries: list[_Entry] = []
    for item in value.split(os.pathsep):
        if not item:
            continue
        name, sep, path = item.partition("=")
        if not sep or not name or not path:
            reason = f"malformed {ENV_PROVIDERS_PATH} entry {item!r} (expected provider=path)"
            entries.append(_Entry(item, None, None, reason))
        else:
            entries.append(_Entry(name, None, Path(path)))
    return entries


def _locate(module: str) -> tuple[Path | None, str | None]:
    """Find the directory of the package ``module`` without importing it.

    Only the top-level name goes through ``find_spec``, which reads the import system
    but does not execute the package. The rest of a dotted name is joined as
    directories, because ``find_spec("a.b")`` would import ``a``. Returns
    ``(directory, None)``, ``(directory, reason)`` when ``data.sqlite`` is missing, or
    ``(None, reason)``.
    """
    top, *rest = module.split(".")
    spec = util.find_spec(top)
    if spec is None:
        return None, f"package {module!r} not found"
    locations = [Path(loc) for loc in spec.submodule_search_locations or ()]
    if not locations:
        return None, f"{top!r} is not a package"
    dirs = [loc.joinpath(*rest) for loc in locations if loc.is_dir()]
    if not dirs:
        return None, f"zip install: {module!r} is not in a regular directory"
    for directory in dirs:
        if (directory / "data.sqlite").is_file():
            return directory, None
    return dirs[0], f"data.sqlite not found in package {module!r}"


def _from_entry_point(ep: metadata.EntryPoint) -> _Entry:
    dist = ep.dist.name if ep.dist is not None else None
    module = ep.value.partition(":")[0].partition("[")[0].strip()
    try:
        directory, reason = _locate(module)
    except Exception as exc:  # noqa: BLE001  any failure to locate disables only this provider
        return _Entry(ep.name, dist, None, f"cannot locate package {module!r}: {exc}")
    if directory is None:
        return _Entry(ep.name, dist, None, reason)
    return _Entry(ep.name, dist, directory / "data.sqlite", reason)


def _check_not_truncated(path: Path, size: int) -> None:
    """Raise ``OSError`` when the SQLite header promises more pages than the file holds."""
    with path.open("rb") as handle:
        header = handle.read(100)
    if len(header) < 100 or not header.startswith(b"SQLite format 3\x00"):
        return  # not a database header: let SQLite report it
    page_size = int.from_bytes(header[16:18], "big")
    if page_size == 1:
        page_size = 65536
    pages = int.from_bytes(header[28:32], "big")
    if pages and page_size * pages > size:
        raise OSError(f"file is truncated: {size} bytes, header expects {page_size * pages}")


# ---------------------------------------------------------------------- snapshot


def _take_snapshot() -> dict[str, _Provider]:
    by_name: dict[str, list[_Entry]] = {}
    for entry in _discover():
        by_name.setdefault(entry.provider, []).append(entry)
    snap: dict[str, _Provider] = {}
    for name, group in by_name.items():
        provider = _Provider(group[0])
        if len(group) > 1:
            where = ", ".join(str(e.distribution or e.path) for e in group)
            provider.disable(f"provider id declared more than once: {where}")
        snap[name] = provider
    for provider in snap.values():
        if provider.enabled:
            _open(provider)
    _check_spine(snap)
    _check_refs(snap)
    _check_namespaces(snap)
    _check_admin_levels(snap)
    _check_aliases(snap)
    _check_columns(snap)
    _check_table_keys(snap)
    for provider in snap.values():
        if provider.enabled:
            _check_inputs(provider)
        elif provider.con is not None:
            provider.con.close()
            provider.con = None
    return snap


def _uri(path: Path) -> str:
    return f"{path.resolve().as_uri()}?mode=ro&immutable=1"


def _open(p: _Provider) -> None:
    """Open the file, read ``_mundi_meta`` and the licences, check the schema version."""
    assert p.path is not None
    p.attempted = True
    try:
        st = os.stat(p.path)
        p.stat = (st.st_ino, st.st_mtime_ns, st.st_size)
        _check_not_truncated(p.path, st.st_size)
        p.con = sqlite3.connect(_uri(p.path), uri=True, check_same_thread=False)
        rows = [(str(k), v) for k, v in p.run("SELECT key, value FROM _mundi_meta")]
        # SQL NULL is an absent value (built_against_spine, edge_hash), the key stays present
        p.meta = {k: str(v) for k, v in rows if v is not None}
    except (OSError, sqlite3.Error) as exc:
        p.disable(f"cannot read {p.path}: {exc}")
        return
    present = {k for k, _ in rows}
    missing = [k for k in _REQUIRED_META if k not in present]
    if missing:
        p.disable(f"_mundi_meta lacks {', '.join(missing)}")
        return
    version = p.meta["schema_version"]
    if not version.isdigit() or int(version) not in SUPPORTED_SCHEMA_VERSIONS:
        supported = sorted(SUPPORTED_SCHEMA_VERSIONS)
        p.disable(f"unsupported schema_version {version!r} (this mundi reads {supported})")
        return
    if p.meta["provider"] != p.provider:
        p.disable(f"file declares provider {p.meta['provider']!r}, registered as {p.provider!r}")
        return
    try:
        built_against: object = json.loads(p.meta.get("built_against", "{}"))
    except ValueError:
        built_against = None
    if not isinstance(built_against, dict):
        p.disable("_mundi_meta.built_against is not a JSON object")
        return
    try:
        rows = p.run(
            "SELECT source_id, license, attribution, license_status FROM _mundi_sources "
            "ORDER BY source_id"
        )
    except sqlite3.Error as exc:
        p.disable(f"cannot read _mundi_sources: {exc}")
        return
    p.licenses = tuple((r[0], r[1], r[2], r[3]) for r in rows)


def _guard(p: _Provider, check: Callable[[], None]) -> None:
    try:
        check()
    except sqlite3.Error as exc:
        p.disable(f"import check failed: {exc}")


def _listing(items: Sequence[str]) -> str:
    shown = ", ".join(sorted(items)[:_REASON_LIST_LIMIT])
    extra = len(items) - _REASON_LIST_LIMIT
    return f"{shown} (+{extra} more)" if extra > 0 else shown


# ------------------------------------------------------------------------ checks

_CALVER = re.compile(r"(\d{4})\.(\d{1,2})(?:\.(\d+))?(?:\.?(dev|a|b|rc)(\d*))?")
_PRE_RANK = {"dev": 0, "a": 1, "b": 2, "rc": 3}


def _calver_key(version: str) -> tuple[int, ...] | None:
    """Sort key of a CalVer ``YYYY.MM[.N]`` with an optional pre-release suffix.

    The key is ``(year, month, n, final, phase, number)``: a pre-release has ``final``
    0, so it sorts below its release. ``None`` when ``version`` does not parse.
    """
    m = _CALVER.fullmatch(version.strip())
    if m is None:
        return None
    year, month, n, phase, num = m.groups()
    base = (int(year), int(month), int(n or 0))
    if phase is None:
        return (*base, 1, 0, 0)
    return (*base, 0, _PRE_RANK[phase], int(num or 0))


def _spine_of(snap: Mapping[str, _Provider]) -> _Provider | None:
    spine = snap.get(SPINE_PROVIDER)
    return spine if spine is not None and spine.enabled else None


def _check_spine(snap: dict[str, _Provider]) -> None:
    spine = _spine_of(snap)
    for p in snap.values():
        if p.provider == SPINE_PROVIDER or not p.enabled:
            continue
        wanted = p.meta.get("built_against_spine")
        if wanted is None:
            continue
        if spine is None:
            declared = snap.get(SPINE_PROVIDER)
            p.disable(
                "spine not installed"
                if declared is None
                else f"spine is disabled: {declared.reason}"
            )
            continue
        wanted_key = _calver_key(wanted)
        have = spine.meta["data_version"]
        have_key = _calver_key(have)
        if wanted_key is None or have_key is None:
            bad = wanted if wanted_key is None else have
            p.disable(f"cannot compare spine versions: {bad!r} is not a CalVer")
        elif wanted_key > have_key:
            p.disable(f"built against spine {wanted}, but the installed spine is {have}")


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _check_refs(snap: dict[str, _Provider]) -> None:
    spine = _spine_of(snap)
    by_dist: dict[str, list[_Provider]] = {}
    for p in snap.values():
        if p.enabled and p.package:
            by_dist.setdefault(_normalize(p.package), []).append(p)
    for p in list(snap.values()):
        if p is spine or not p.enabled:
            continue
        _guard(p, lambda p=p: _resolve_refs(p, spine, by_dist))


def _resolve_refs(
    p: _Provider, spine: _Provider | None, by_dist: Mapping[str, list[_Provider]]
) -> None:
    """Disable ``p`` when a ``_mundi_refs`` id is in no ``region`` table it may depend on."""
    refs = [r[0] for r in p.run("SELECT id FROM _mundi_refs")]
    if not refs:
        return
    targets: list[_Provider] = [spine] if spine is not None else []
    for dep in json.loads(p.meta.get("built_against", "{}")):
        for q in by_dist.get(_normalize(dep), ()):
            if q.enabled and q is not p and q not in targets:
                targets.append(q)
    missing = set(refs)
    for target in targets:
        if not missing:
            break
        found = target.run(
            "SELECT id FROM region WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(missing)),),
        )
        missing -= {row[0] for row in found}
    if missing:
        p.disable(
            "_mundi_refs ids do not resolve in the spine or its dependencies: "
            f"{_listing(sorted(missing))}"
        )


def _check_namespaces(snap: dict[str, _Provider]) -> None:
    spine = _spine_of(snap)
    reserved: set[str] = set()
    if spine is not None:
        reserved = {r[0] for r in spine.run("SELECT tag FROM _mundi_reserved_tags")}
    declared: dict[str, list[_Provider]] = {}
    for p in snap.values():
        if not p.enabled:
            continue
        try:
            rows = p.run("SELECT scope, system FROM _mundi_namespaces")
        except sqlite3.Error as exc:
            p.disable(f"import check failed: {exc}")
            continue
        prefixes = [(f"{scope}-{system}", system) for scope, system in rows]
        if p is not spine:
            tags = sorted({system for _, system in prefixes} & reserved)
            if tags:
                p.disable(f"declares the reserved system tag {_listing(tags)}")
                continue
        for prefix, _ in prefixes:
            declared.setdefault(prefix, []).append(p)
    for prefix, owners in declared.items():
        if len(owners) < 2:
            continue
        for p in owners:
            if p is spine:
                continue
            others = sorted(q.provider for q in owners if q is not p)
            p.disable(f"namespace {prefix} is also declared by {_listing(others)}")


def _check_admin_levels(snap: dict[str, _Provider]) -> None:
    """Disable every data package sharing a ``(scope, admin_level)`` of 1 or 2 with another.

    The groups are computed before any provider is disabled, so the outcome does not
    depend on discovery order.
    """
    spine = _spine_of(snap)
    declared: dict[tuple[str, int], list[_Provider]] = {}
    for p in snap.values():
        if p is spine or not p.enabled:
            continue
        try:
            rows = p.run(
                "SELECT DISTINCT scope, admin_level FROM _mundi_namespaces "
                "WHERE admin_level IN (1, 2)"
            )
        except sqlite3.Error as exc:
            p.disable(f"import check failed: {exc}")
            continue
        for scope, level in rows:
            declared.setdefault((scope, level), []).append(p)
    reasons: dict[str, str] = {}
    for (scope, level), owners in sorted(declared.items()):
        if len(owners) < 2:
            continue
        for p in owners:
            others = sorted(q.provider for q in owners if q is not p)
            reasons.setdefault(
                p.provider,
                f"admin level {level} of {scope} is also declared by {_listing(others)}",
            )
    for name, reason in reasons.items():
        snap[name].disable(reason)


def _check_aliases(snap: dict[str, _Provider]) -> None:
    spine = _spine_of(snap)
    kinds = ",".join(f"'{k}'" for k in CODE_ALIAS_KINDS)
    seen: dict[str, list[_Provider]] = {}
    for p in snap.values():
        if p is spine or not p.enabled:
            continue
        try:
            rows = p.run(f"SELECT DISTINCT alias FROM _mundi_aliases WHERE kind IN ({kinds})")
        except sqlite3.Error as exc:
            p.disable(f"import check failed: {exc}")
            continue
        for (alias,) in rows:
            seen.setdefault(alias, []).append(p)
    clashes = {a: list(owners) for a, owners in seen.items() if len(owners) > 1}
    spine_hits: set[str] = set()
    if spine is not None and seen:
        found = spine.run(
            f"SELECT alias FROM _mundi_aliases WHERE kind IN ({kinds}) "
            "AND alias IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(seen)),),
        )
        spine_hits = {row[0] for row in found}
        for alias in spine_hits:
            clashes.setdefault(alias, list(seen[alias]))
    reasons: dict[str, str] = {}
    for alias, owners in sorted(clashes.items()):
        names = {q.provider for q in owners}
        if alias in spine_hits and spine is not None:
            names.add(spine.provider)
        for p in owners:
            others = sorted(names - {p.provider})
            reasons.setdefault(
                p.provider, f"alias {alias!r} is also declared by {_listing(others)}"
            )
    for name, reason in reasons.items():
        snap[name].disable(reason)


def is_data_table(table: str) -> bool:
    """True for a table whose non-key columns are exported as ``provider.column``."""
    return table not in NON_DATA_TABLES and not table.startswith("_")


def _check_columns(snap: dict[str, _Provider]) -> None:
    """Disable a provider whose data tables of one universe export the same column."""
    for p in snap.values():
        if p.provider == SPINE_PROVIDER or not p.enabled:
            continue
        try:
            rows = p.run("SELECT table_name, column_name, universe FROM _mundi_columns")
        except sqlite3.Error as exc:
            p.disable(f"import check failed: {exc}")
            continue
        owners: dict[tuple[str, str], set[str]] = {}
        for table, column, universe in rows:
            if is_data_table(table) and column not in KEY_COLUMNS:
                owners.setdefault((universe, column), set()).add(table)
        clashes = sorted((u, c, t) for (u, c), t in owners.items() if len(t) > 1)
        if clashes:
            universe, column, tables = clashes[0]
            p.disable(
                f"column {column!r} is exported by several tables of the {universe} universe: "
                f"{_listing(sorted(tables))}"
            )


_EXPECTED_KEYS = {"region": ("id",), "historic": ("id", "year")}
_KEY_SQL_TYPES = {"id": "TEXT", "year": "INTEGER"}


def _check_table_keys(snap: dict[str, _Provider]) -> None:
    """Disable a provider with a data table whose key is not ``(id)`` or ``(id, year)``."""
    for p in snap.values():
        if p.provider == SPINE_PROVIDER or not p.enabled:
            continue
        try:
            problem = _key_problem(p)
        except sqlite3.Error as exc:
            p.disable(f"import check failed: {exc}")
            continue
        if problem is not None:
            p.disable(problem)


def _key_problem(p: _Provider) -> str | None:
    """Describe the first data table of ``p`` with a wrong key, or ``None``."""
    universes: dict[str, str] = {}
    nullable: set[tuple[str, str]] = set()
    rows = p.run("SELECT table_name, column_name, universe, nullable FROM _mundi_columns")
    for table, column, universe, is_nullable in rows:
        if is_data_table(table) and column not in KEY_COLUMNS:
            universes[table] = universe
        if is_nullable:
            nullable.add((table, column))
    for table, universe in sorted(universes.items()):
        expected = _EXPECTED_KEYS.get(universe)
        info = p.run('SELECT name, type, "notnull", pk FROM pragma_table_info(?)', (table,))
        if expected is None or not info:  # a table that is absent from the file counts as empty
            continue
        key = tuple(name for name, _, _, pk in sorted(info, key=lambda r: r[3]) if pk)
        where = f"table {table!r} of the {universe} universe"
        if key != expected:
            return (
                f"{where} must have the primary key ({', '.join(expected)}), "
                f"found ({', '.join(key)})"
            )
        for name, sql_type, notnull, _ in info:
            if name in expected and (
                not notnull or (table, name) in nullable or sql_type.upper() != _KEY_SQL_TYPES[name]
            ):
                return f"{where}: key column {name!r} must be {_KEY_SQL_TYPES[name]} NOT NULL"
    return None


def _package_root(path: Path) -> Path | None:
    for parent in path.resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    return None


def _check_inputs(p: _Provider) -> None:
    """Warn when an editable install's ``data.sqlite`` is stale against its committed inputs.

    Stale means a recorded input changed (size first; sha256 only for equal sizes), a
    recorded input no longer exists, or a ``*.csv`` or ``*.schema.toml`` that is not
    recorded sits in a directory holding a recorded input. Silent when there is no
    ``pyproject.toml`` above the file or when no recorded input exists at all (a wheel
    install does not ship the inputs).
    """
    assert p.path is not None
    try:
        records: object = json.loads(p.meta.get("inputs", "[]"))
    except ValueError:
        return
    root = _package_root(p.path)
    if root is None or not isinstance(records, list) or not records:
        return
    present: list[tuple[str, Path, int, str]] = []
    missing: list[str] = []
    recorded: set[Path] = set()
    for record in records:  # pyright: ignore[reportUnknownVariableType]
        try:
            rel, size, digest = str(record["path"]), int(record["size"]), str(record["sha256"])  # pyright: ignore[reportUnknownArgumentType]
        except (KeyError, TypeError, ValueError):
            return
        target = (root / rel).resolve()
        if not target.is_relative_to(root):
            return
        recorded.add(target)
        if target.is_file():
            present.append((rel, target, size, digest))
        else:
            missing.append(rel)
    if not present:
        return
    changed = [
        rel
        for rel, target, size, digest in present
        if target.stat().st_size != size or _sha256(target) != digest
    ]
    added: list[str] = []
    for folder in sorted({t.parent for t in recorded}):
        if not folder.is_dir():
            continue
        for pattern in ("*.csv", "*.schema.toml"):
            added.extend(
                f.relative_to(root).as_posix()
                for f in folder.glob(pattern)
                if f.is_file() and f.resolve() not in recorded
            )
    problems = [
        f"{label} ({_listing(names)})"
        for label, names in (
            ("older than its committed inputs", changed),
            ("inputs no longer exist", missing),
            ("inputs not recorded", added),
        )
        if names
    ]
    if problems:
        warnings.warn(
            f"data.sqlite of provider {p.provider!r} is stale: {'; '.join(problems)}; rebuild it",
            MundiStaleDataWarning,
            stacklevel=2,
        )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _is_stale(p: _Provider) -> bool:
    if p.path is None:
        return False
    if p.stat is None:
        return p.attempted and p.path.exists()
    try:
        st = os.stat(p.path)
    except OSError:
        return True
    return (st.st_ino, st.st_mtime_ns, st.st_size) != p.stat
