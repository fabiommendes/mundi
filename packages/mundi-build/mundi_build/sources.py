"""Downloaded-sources cache (ADR 0012).

Only ``mundi-build`` downloads anything. Raw inputs are listed in a provider's
``build/sources.toml``, fetched into a per-user cache keyed by sha256 and read back
with sniffed encoding and separator. This module produces the input for the
``_mundi_sources`` rows (ADR 0007); it does not write SQLite.

A ``sources.toml`` file is an array of ``[[source]]`` tables. Every value is reviewed
text: nothing is read from the filesystem or the clock when the ``_mundi_sources`` rows
are built, so a wheel builds offline and identically on every machine::

    [[source]]
    name = "wpp-2024"
    url = "https://example.org/wpp.csv"
    sha256 = "<64 hex digits>"
    retrieved = "2026-11-07"                  # ISO date, updated with the hash
    license = "CC BY 3.0 IGO"
    license_status = "attribution-required"   # "open", "attribution-required" or
                                              # "restricted-risk"
    attribution = "..."      # required when license_status is "attribution-required"
    kind = "http"            # "http", "ftp", "manual" or "curated"
    # optional: publisher, dataset, revision
    # optional, for text sources, filled from `python -m mundi_build sources sniff FILE`
    # when the hash is updated:
    encoding = "utf-8"       # "utf-8", "cp1252" or "iso-8859-1"
    separator = ","          # "," or ";"
    quoting = "none"         # "none" or "quoted"

A ``curated`` source is a table kept in the repository itself: it has neither ``url`` nor
``sha256`` (a placeholder hash would be false provenance), ``retrieved`` is the date of the
last curation review, and the bytes are pinned by the ``_mundi_inputs`` of the built file.
"""

from __future__ import annotations

import codecs
import csv
import datetime as dt
import ftplib
import hashlib
import io
import os
import re
import tempfile
import tomllib
import urllib.request
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, fields
from pathlib import Path, PurePosixPath
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

__all__ = [
    "ENCODINGS",
    "LICENSE_STATUSES",
    "QUOTINGS",
    "SEPARATORS",
    "HashMismatchError",
    "LayoutMismatchError",
    "ManualSourceMissingError",
    "SniffResult",
    "SourceEntry",
    "SourceError",
    "cache_dir",
    "check_layout",
    "check_source_row",
    "clean_cache",
    "fetch",
    "load_sources",
    "sniff",
    "sniff_toml_lines",
    "source_record",
]

Kind = Literal["http", "ftp", "manual", "curated"]
_KINDS = ("http", "ftp", "manual", "curated")
LICENSE_STATUSES = ("open", "attribution-required", "restricted-risk")
ENCODINGS = ("utf-8", "cp1252", "iso-8859-1")
SEPARATORS = (",", ";")
QUOTINGS = ("none", "quoted")
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_IBGE_REFUSED_HOSTS = ("www.ibge.gov.br", "ibge.gov.br")
_IBGE_ALLOWED_HOSTS = ("geoftp.ibge.gov.br", "ftp.ibge.gov.br", "servicodados.ibge.gov.br")
_SCHEMES = {
    "http": ("http", "https"),
    "ftp": ("ftp",),
    "manual": ("http", "https", "ftp", ""),
}
_PINNED = ("url", "sha256")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_SHA_PREFIX_LEN = 12
_CACHE_MARKER = ".mundi-cache"
_CACHED_NAME_RE = re.compile(r"[0-9a-f]{12}-.+")
_TIMEOUT = 60
_CHUNK = 1 << 20
_SNIFF_BYTES = 1 << 16


class SourceError(Exception):
    """Base class for every error raised by this module."""


class HashMismatchError(SourceError):
    """A file does not have the sha256 pinned in ``sources.toml``."""


class ManualSourceMissingError(SourceError):
    """A ``kind = "manual"`` file is not in the cache yet."""


class LayoutMismatchError(SourceError):
    """A file header differs from its declared layout."""


@dataclass(frozen=True)
class SourceEntry:
    """One raw input listed in ``build/sources.toml``.

    ``url`` and ``sha256`` are ``None`` exactly for ``kind = "curated"``.
    """

    name: str
    license: str
    kind: Kind
    retrieved: str
    license_status: str
    url: str | None = None
    sha256: str | None = None
    attribution: str | None = None
    publisher: str | None = None
    dataset: str | None = None
    revision: str | None = None
    encoding: str | None = None
    separator: str | None = None
    quoting: str | None = None


@dataclass(frozen=True)
class SniffResult:
    """Detected text format: ``encoding`` is ``utf-8``, ``cp1252`` or ``iso-8859-1``."""

    encoding: str
    separator: str
    quoting: Literal["none", "quoted"]


def cache_dir() -> Path:
    """Return the cache root: ``$MUNDI_CACHE_DIR``, ``$XDG_CACHE_HOME/mundi/sources`` or
    ``~/.cache/mundi/sources`` (empty variables count as unset)."""
    explicit = os.environ.get("MUNDI_CACHE_DIR")
    if explicit:
        return Path(explicit).expanduser()
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg).expanduser() / "mundi" / "sources"
    return Path.home() / ".cache" / "mundi" / "sources"


def load_sources(path: str | Path) -> list[SourceEntry]:
    """Read and validate ``build/sources.toml``.

    Raises ``SourceError`` for a missing field, a malformed or missing sha256, an
    unknown kind, a kind that does not match the URL scheme, a duplicate name, a
    ``retrieved`` that is not an ISO date, a missing or unknown ``license_status``,
    a missing ``attribution`` for ``attribution-required``, an ``encoding``,
    ``separator`` or ``quoting`` that ``sniff`` cannot return, or a
    ``www.ibge.gov.br`` URL, or a ``curated`` entry that has a ``url`` or a ``sha256``
    (the other kinds need both).
    """
    path = Path(path)
    with path.open("rb") as handle:
        try:
            data = tomllib.load(handle)
        except tomllib.TOMLDecodeError as exc:
            raise SourceError(f"{path}: invalid TOML: {exc}") from exc
    raw_entries = data.get("source", [])
    if not isinstance(raw_entries, list):
        raise SourceError(f"{path}: 'source' must be an array of tables ([[source]])")
    entries: list[SourceEntry] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_entries):
        entry = _parse_entry(path, index, raw)
        if entry.name in seen:
            raise SourceError(f"{path}: duplicate source name {entry.name!r}")
        seen.add(entry.name)
        entries.append(entry)
    return entries


def _parse_entry(path: Path, index: int, raw: Any) -> SourceEntry:
    if not isinstance(raw, dict):
        raise SourceError(f"{path}: source #{index + 1} is not a table")
    label = raw.get("name", f"#{index + 1}")
    if isinstance(raw.get("retrieved"), dt.date) and not isinstance(raw["retrieved"], dt.datetime):
        raw = {**raw, "retrieved": raw["retrieved"].isoformat()}  # unquoted TOML date
    known = {f.name for f in fields(SourceEntry)}
    kind = raw.get("kind")
    curated = kind == "curated"
    _check_fields(
        raw,
        f"{path}: source {label!r}",
        known,
        ("name", *_ROW_REQUIRED, "kind"),
        pinned=not curated,
    )
    if kind not in _KINDS:
        raise SourceError(
            f"{path}: source {label!r} has unknown kind {kind!r} (expected one of {_KINDS})"
        )
    if curated:
        return SourceEntry(**raw)
    parts = urlsplit(raw["url"])
    if parts.scheme not in _SCHEMES[kind]:
        raise SourceError(
            f"{path}: source {label!r}: kind {kind!r} does not match URL scheme {parts.scheme!r}"
        )
    return SourceEntry(**raw)


_ROW_REQUIRED = ("license", "retrieved", "license_status")
_ROW_FIELDS = frozenset(
    {
        "source_id", "publisher", "dataset", "revision", "url", "license", "attribution",
        "license_status", "retrieved", "sha256", "encoding", "separator", "quoting",
    }
)  # fmt: skip


def _check_fields(
    raw: Mapping[str, Any],
    where: str,
    known: Collection[str],
    required: Sequence[str],
    *,
    pinned: bool,
) -> None:
    """The rules every source record obeys, whether read from TOML or built for SQLite.

    ``pinned`` says the record has a ``url`` and a ``sha256``; otherwise it has neither.
    """
    unknown = sorted(set(raw) - set(known))
    if unknown:
        raise SourceError(f"{where} has unknown keys: {', '.join(unknown)}")
    if not pinned:
        extra = [key for key in _PINNED if raw.get(key) is not None]
        if extra:
            raise SourceError(
                f"{where}: a curated source has no {' or '.join(extra)}; "
                f"the bytes are pinned by the _mundi_inputs of the built file"
            )
    for key in (*required, *(_PINNED if pinned else ())):
        if not isinstance(raw.get(key), str) or not raw[key]:
            raise SourceError(f"{where} is missing required string {key!r}")
    for key in ("attribution", "publisher", "dataset", "revision"):
        if raw.get(key) is not None and not isinstance(raw[key], str):
            raise SourceError(f"{where}: {key!r} must be a string")
    for key, allowed in (
        ("encoding", ENCODINGS),
        ("separator", SEPARATORS),
        ("quoting", QUOTINGS),
    ):
        if raw.get(key) is not None and raw[key] not in allowed:
            raise SourceError(f"{where}: {key} {raw[key]!r} not in {allowed}")
    if not _valid_date(raw["retrieved"]):
        raise SourceError(
            f"{where}: retrieved {raw['retrieved']!r} is not an ISO date (YYYY-MM-DD)"
        )
    if pinned and not _SHA256_RE.fullmatch(raw["sha256"]):
        raise SourceError(f"{where}: sha256 must be 64 lowercase hex digits")
    status = raw["license_status"]
    if status not in LICENSE_STATUSES:
        raise SourceError(f"{where}: license_status {status!r} not in {LICENSE_STATUSES}")
    if status == "attribution-required" and not raw.get("attribution"):
        raise SourceError(
            f"{where}: license_status 'attribution-required' needs a non-empty 'attribution'"
        )
    if pinned and _refused_host(raw["url"]):
        raise SourceError(f"{where}: {_refusal(raw['url'])}")


def check_source_row(row: Mapping[str, Any]) -> None:
    """Check one ``_mundi_sources`` row against the rules of ``load_sources``.

    ``row`` has the keys of ``source_record`` output. A row with neither ``url`` nor
    ``sha256`` is a curated source; any other row needs both. Raises ``SourceError`` on an
    unknown key, a missing or empty ``source_id``, ``license``, ``license_status``,
    ``retrieved``, ``url`` or ``sha256`` (unless the row is curated), a row with only one
    of ``url`` and ``sha256``, a malformed ``sha256`` or
    ``retrieved``, a ``license_status`` outside ``LICENSE_STATUSES``, a missing
    ``attribution`` for ``attribution-required``, an ``encoding``, ``separator`` or
    ``quoting`` outside ``ENCODINGS``, ``SEPARATORS`` and ``QUOTINGS``, or a refused
    ``www.ibge.gov.br`` URL. ``publisher``, ``dataset``, ``revision``, ``encoding``,
    ``separator`` and ``quoting`` may be ``None``. ``load_sources`` applies the same
    checks to each ``[[source]]`` entry.
    """
    source_id = row.get("source_id")
    label = source_id if isinstance(source_id, str) and source_id else repr(dict(row))
    pinned = row.get("url") is not None or row.get("sha256") is not None
    _check_fields(
        row, f"source {label!r}", _ROW_FIELDS, ("source_id", *_ROW_REQUIRED), pinned=pinned
    )


def _normalize_host(url: str) -> str:
    """Lowercase host of ``url`` without one trailing dot (``"WWW.IBGE.GOV.BR."`` -> ``"www.ibge.gov.br"``)."""
    host = (urlsplit(url).hostname or "").lower()
    return host.removesuffix(".")


def _refused_host(url: str) -> bool:
    return _normalize_host(url) in _IBGE_REFUSED_HOSTS


def _refusal(url: str) -> str:
    return (
        f"{_normalize_host(url)} answers scripts with a Cloudflare 403 ({url}); "
        f"use {', '.join(_IBGE_ALLOWED_HOSTS)} instead"
    )


def _valid_date(text: str) -> bool:
    if not _DATE_RE.fullmatch(text):
        return False
    try:
        dt.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _filename(entry: SourceEntry, url: str) -> str:
    candidate = PurePosixPath(unquote(urlsplit(url).path)).name or entry.name
    if candidate in (".", "..") or "/" in candidate or "\\" in candidate:
        raise SourceError(f"{entry.name}: cannot derive a safe file name from {url!r}")
    return candidate


def _check_provider(provider: str) -> None:
    if not provider or provider in (".", "..") or "/" in provider or "\\" in provider:
        raise SourceError(f"invalid provider name {provider!r}")


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _mismatch(entry: SourceEntry, name: str, actual: str) -> HashMismatchError:
    """A fresh download that does not have the pinned hash."""
    return HashMismatchError(
        f"sha256 mismatch for {name} (source {entry.name!r}, {entry.url}): "
        f"expected {entry.sha256}, got {actual}. If upstream changed on purpose, "
        f"update the hash in sources.toml as a reviewed diff."
    )


def _corrupt_manual(entry: SourceEntry, target: Path, actual: str) -> HashMismatchError:
    return HashMismatchError(
        f"the cached file {target} is corrupt or is not the file pinned for manual source "
        f"{entry.name!r}: expected sha256 {entry.sha256}, got {actual}. Delete it and obtain "
        f"it again (see {entry.url or 'the publisher'}), then copy it to the same path."
    )


def fetch(entry: SourceEntry, provider: str) -> Path:
    """Return the cached file for ``entry``, downloading it only when missing.

    The file lives at ``<cache>/<provider>/<sha256-prefix>-<filename>``. The sha256 is
    verified on every call. A cached file with the wrong hash is corrupt: for ``http`` and
    ``ftp`` it is moved to ``<name>.bad-<hash12>`` (``hash12``: the first 12 digits of its
    actual sha256) and downloaded again; for ``manual`` a ``HashMismatchError`` asks for
    the file to be obtained again. A download goes to a temporary name in the same
    directory and is moved into place only after the hash matches, so a failure leaves no
    partial file; a fresh download that mismatches raises ``HashMismatchError`` telling
    the maintainer to review the hash in ``sources.toml``. ``kind = "manual"`` entries are
    never downloaded. File system errors in the cache are ``SourceError`` with the path.
    A ``curated`` entry has no file to fetch and raises ``SourceError``.
    """
    if entry.url is None or entry.sha256 is None:
        raise SourceError(f"{entry.name}: a {entry.kind} source has no file to fetch")
    _check_provider(provider)
    filename = _filename(entry, entry.url)
    root = cache_dir()
    _ensure_root(root)
    target = root / provider / f"{entry.sha256[:_SHA_PREFIX_LEN]}-{filename}"
    try:
        if target.is_file():
            actual = _sha256_of(target)
            if actual == entry.sha256:
                return target
            if entry.kind == "manual":
                raise _corrupt_manual(entry, target, actual)
            os.replace(target, target.with_name(f"{target.name}.bad-{actual[:_SHA_PREFIX_LEN]}"))
        elif entry.kind == "manual":
            raise ManualSourceMissingError(
                f"manual source {entry.name!r} is not in the cache. Obtain it by hand "
                f"(see {entry.url or 'the publisher'}), then copy it to:\n  {target}\n"
                f"The file must have sha256 {entry.sha256}."
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f"{target.name}.", suffix=".tmp", dir=target.parent)
    except OSError as exc:
        raise SourceError(f"{target}: cache file system error: {exc}") from exc
    tmp = Path(tmp_name)
    try:
        digest = hashlib.sha256()
        with os.fdopen(fd, "wb") as handle:

            def write(chunk: bytes) -> None:
                digest.update(chunk)
                try:
                    handle.write(chunk)
                except OSError as exc:
                    raise SourceError(f"{tmp}: cannot write the download: {exc}") from exc

            if entry.kind == "ftp":
                _download_ftp(entry.url, write)
            else:
                _download_http(entry.url, write)
        actual = digest.hexdigest()
        if actual != entry.sha256:
            raise _mismatch(entry, filename, actual)
        try:
            os.replace(tmp, target)
        except OSError as exc:
            raise SourceError(f"{target}: cannot move the download into place: {exc}") from exc
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return target


class _RefusingRedirects(urllib.request.HTTPRedirectHandler):
    """Follow redirects, but apply the host refusal at every hop."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        if _refused_host(newurl):
            raise SourceError(
                f"{req.full_url} redirected to a refused host: {_refusal(newurl)} "
                f"(final URL: {newurl})"
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download_http(url: str, write: Callable[[bytes], None]) -> None:
    if urlsplit(url).scheme not in ("http", "https"):
        raise SourceError(f"not an http(s) URL: {url}")
    if _refused_host(url):
        raise SourceError(_refusal(url))
    opener = urllib.request.build_opener(_RefusingRedirects)
    with opener.open(url, timeout=_TIMEOUT) as response:
        while chunk := response.read(_CHUNK):
            write(chunk)


def _download_ftp(url: str, write: Callable[[bytes], None]) -> None:
    parts = urlsplit(url)
    if parts.scheme != "ftp" or not parts.hostname:
        raise SourceError(f"not an ftp URL: {url}")
    if _refused_host(url):
        raise SourceError(_refusal(url))
    user = unquote(parts.username) if parts.username else "anonymous"
    password = unquote(parts.password) if parts.password else "anonymous@"
    with ftplib.FTP() as ftp:
        ftp.connect(parts.hostname, parts.port or 21, timeout=_TIMEOUT)
        ftp.login(user, password)
        ftp.retrbinary(f"RETR {unquote(parts.path)}", write)


def sniff(path: str | Path) -> SniffResult:
    """Detect encoding, separator and quoting of a delimited text file.

    The encoding looks at the whole file, streamed: ``utf-8`` when every byte decodes as
    such (pure ASCII included, so ASCII in the first 64 KiB proves nothing), ``cp1252``
    when it holds bytes that only cp1252 defines in 0x80-0x9f (curly quotes, dashes),
    otherwise ``iso-8859-1``. Separator and quoting come from the first 64 KiB: the
    separator is the more frequent of ``;`` and ``,`` outside quotes on the header line
    (ties go to ``,``), and quoting is ``quoted`` when that sample has any double quote.
    """
    with Path(path).open("rb") as handle:
        sample = handle.read(_SNIFF_BYTES)
    encoding = _sniff_encoding(Path(path))
    text = sample.decode("utf-8-sig" if encoding == "utf-8" else encoding, errors="replace")
    lines = text.splitlines()
    header = lines[0] if lines else ""
    counts = {",": 0, ";": 0}
    in_quotes = False
    for char in header:
        if char == '"':
            in_quotes = not in_quotes
        elif not in_quotes and char in counts:
            counts[char] += 1
    separator = ";" if counts[";"] > counts[","] else ","
    quoting: Literal["none", "quoted"] = "quoted" if '"' in text else "none"
    return SniffResult(encoding=encoding, separator=separator, quoting=quoting)


_C1_RE = re.compile(rb"[\x80-\x9f]")
_CP1252_UNDEFINED_RE = re.compile(rb"[\x81\x8d\x8f\x90\x9d]")


def _sniff_encoding(path: Path) -> str:
    decoder = codecs.getincrementaldecoder("utf-8")()
    valid_utf8 = True
    has_c1 = False
    undefined = False
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            if valid_utf8:
                try:
                    decoder.decode(chunk)
                except UnicodeDecodeError:
                    valid_utf8 = False
            has_c1 = has_c1 or _C1_RE.search(chunk) is not None
            undefined = undefined or _CP1252_UNDEFINED_RE.search(chunk) is not None
    if valid_utf8:
        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            valid_utf8 = False
    if valid_utf8:
        return "utf-8"
    return "cp1252" if has_c1 and not undefined else "iso-8859-1"


def check_layout(path: str | Path, sniffed: SniffResult, expected: Sequence[str]) -> None:
    """Fail with ``LayoutMismatchError`` when the header of ``path`` is not ``expected``.

    Names are compared after stripping whitespace; order matters.
    """
    path = Path(path)
    codec = "utf-8-sig" if sniffed.encoding == "utf-8" else sniffed.encoding
    with path.open("r", encoding=codec, errors="replace", newline="") as handle:
        first = handle.readline()
    reader = csv.reader(io.StringIO(first), delimiter=sniffed.separator)
    actual = [c.strip() for c in next(reader, [])]
    wanted = [c.strip() for c in expected]
    if actual != wanted:
        missing = [c for c in wanted if c not in actual]
        extra = [c for c in actual if c not in wanted]
        raise LayoutMismatchError(
            f"{path.name}: header differs from the declared layout "
            f"(missing: {missing}, unexpected: {extra}); expected {wanted}, found {actual}"
        )


def source_record(entry: SourceEntry) -> dict[str, Any]:
    """Return the fields of one ``_mundi_sources`` row (ADR 0007) for ``entry``.

    A pure function of the ``sources.toml`` entry: it reads no file and no clock, so a
    wheel builds offline and the row is the same on every machine. ``encoding``,
    ``separator`` and ``quoting`` are ``None`` when the entry does not declare them.
    """
    return {
        "source_id": entry.name,
        "publisher": entry.publisher,
        "dataset": entry.dataset,
        "revision": entry.revision,
        "url": entry.url,
        "license": entry.license,
        "attribution": entry.attribution,
        "license_status": entry.license_status,
        "retrieved": entry.retrieved,
        "sha256": entry.sha256,
        "encoding": entry.encoding,
        "separator": entry.separator,
        "quoting": entry.quoting,
    }


def sniff_toml_lines(path: str | Path) -> str:
    """Return the ``encoding``, ``separator`` and ``quoting`` lines of ``path`` for pasting
    into its ``sources.toml`` entry when the hash is updated."""
    found = sniff(path)
    return (
        f'encoding = "{found.encoding}"\n'
        f'separator = "{found.separator}"\n'
        f'quoting = "{found.quoting}"'
    )


def _ensure_root(root: Path) -> None:
    """Create the cache root and its marker, unless the root already holds foreign files."""
    try:
        if root.exists() and any(root.iterdir()) and not (root / _CACHE_MARKER).exists():
            return  # not ours: clean_cache will refuse it
        root.mkdir(parents=True, exist_ok=True)
        try:
            with (root / _CACHE_MARKER).open("x", encoding="utf-8") as handle:
                handle.write("Downloaded-sources cache of mundi-build; `cache clean` removes it.\n")
        except FileExistsError:
            pass
    except OSError as exc:
        raise SourceError(f"{root}: cannot prepare the cache directory: {exc}") from exc


def _check_clean_root(root: Path) -> None:
    resolved = root.resolve()
    if resolved in (Path("/"), Path.home().resolve()):
        raise SourceError(f"refusing to clean {root}")
    cwd = Path.cwd().resolve()
    if cwd == resolved or resolved in cwd.parents:
        raise SourceError(f"refusing to clean {root}: it is or contains the current directory")
    if not (root / _CACHE_MARKER).is_file():
        raise SourceError(
            f"refusing to clean {root}: it has no {_CACHE_MARKER} marker, so mundi-build did "
            f"not create it. If it is a mundi cache, create the marker file by hand."
        )
    if os.path.lexists(root / ".git"):
        raise SourceError(f"refusing to clean {root}: it contains a .git entry")


def _clean_provider(folder: Path) -> None:
    """Delete the files ``fetch`` creates in ``folder``, then the folder if it is empty."""
    for item in folder.iterdir():
        if _CACHED_NAME_RE.fullmatch(item.name) and (item.is_symlink() or item.is_file()):
            item.unlink()
    try:
        folder.rmdir()
    except OSError:
        pass  # holds files the cache did not create: keep them


def clean_cache(provider: str | None = None) -> None:
    """Remove what ``fetch`` created in the cache, or only ``provider``'s part of it.

    Only the root marked by ``fetch`` (``.mundi-cache``) is touched. Deleted are the files
    ``<provider>/<12-hex>-*`` (with their ``.tmp`` and ``.bad-*`` siblings), then the
    provider folders left empty and, for a full clean, the marker and the root when empty.
    Anything else in the tree is kept. A missing root is fine. ``SourceError`` for a root
    without the marker, a root that is or contains the working directory, or one that
    contains a ``.git`` entry.
    """
    root = cache_dir()
    if provider is not None:
        _check_provider(provider)
    if not root.exists():
        return
    _check_clean_root(root)
    try:
        folders = [root / provider] if provider else sorted(p for p in root.iterdir() if p.is_dir())
        for folder in folders:
            if folder.is_dir() and not folder.is_symlink():
                _clean_provider(folder)
        if provider is None:
            (root / _CACHE_MARKER).unlink(missing_ok=True)
            try:
                root.rmdir()
            except OSError:
                pass
    except OSError as exc:
        raise SourceError(f"{root}: cannot clean the cache: {exc}") from exc
