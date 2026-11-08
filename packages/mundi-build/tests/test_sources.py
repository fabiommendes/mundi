"""Offline tests for the downloaded-sources cache (ADR 0012)."""

from __future__ import annotations

import ftplib
import hashlib
import http.server
import inspect
import os
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, ClassVar, Self

import pytest
from mundi_build import sources
from mundi_build.__main__ import main
from mundi_build.sources import (
    HashMismatchError,
    LayoutMismatchError,
    ManualSourceMissingError,
    SniffResult,
    SourceEntry,
    SourceError,
    check_source_row,
    source_record,
)

FIXTURES = Path(__file__).parent / "fixtures" / "sources"
PAYLOAD = b"id,value\n1,2\n"
PAYLOAD_SHA = hashlib.sha256(PAYLOAD).hexdigest()


@pytest.fixture(autouse=True)
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "cache"
    monkeypatch.setenv("MUNDI_CACHE_DIR", str(root))
    return root


@pytest.fixture
def server() -> Iterator[Callable[[str], str]]:
    """A local HTTP server; returns a function mapping a path to its URL and counts hits."""
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(PAYLOAD)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_port}"

    def make_url(path: str) -> str:
        return url + path

    make_url.hits = hits  # type: ignore[attr-defined]
    try:
        yield make_url
    finally:
        httpd.shutdown()
        httpd.server_close()


def entry(url: str, sha256: str = PAYLOAD_SHA, kind: Any = "http") -> SourceEntry:
    return SourceEntry(
        name="demo",
        url=url,
        sha256=sha256,
        license="CC0",
        kind=kind,
        retrieved="2026-11-07",
        license_status="open",
    )


def write_toml(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "sources.toml"
    path.write_text(body, encoding="utf-8")
    return path


GOOD = f"""
[[source]]
name = "demo"
url = "https://example.org/data/demo.csv"
sha256 = "{PAYLOAD_SHA}"
license = "CC0"
license_status = "open"
retrieved = "2026-11-07"
kind = "http"
publisher = "Example"
"""


CURATED = """
[[source]]
name = "mundi-curated"
license = "MIT"
license_status = "open"
retrieved = "2026-11-08"
kind = "curated"
"""

# cache_dir


def test_cache_dir_precedence(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MUNDI_CACHE_DIR", str(tmp_path / "explicit"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert sources.cache_dir() == tmp_path / "explicit"
    monkeypatch.delenv("MUNDI_CACHE_DIR")
    assert sources.cache_dir() == tmp_path / "xdg" / "mundi" / "sources"
    monkeypatch.delenv("XDG_CACHE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert sources.cache_dir() == tmp_path / "home" / ".cache" / "mundi" / "sources"


def test_cache_dir_empty_variable_is_unset(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MUNDI_CACHE_DIR", "")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert sources.cache_dir() == tmp_path / "xdg" / "mundi" / "sources"


# load_sources


def test_load_sources_reads_entries(tmp_path: Path) -> None:
    [loaded] = sources.load_sources(write_toml(tmp_path, GOOD))
    assert loaded.name == "demo"
    assert loaded.kind == "http"
    assert loaded.publisher == "Example"
    assert loaded.attribution is None


@pytest.mark.parametrize(
    "host",
    [
        "www.ibge.gov.br",
        "WWW.IBGE.GOV.BR:443",
        "www.ibge.gov.br.",
        "www.ibge.gov.br.:443",
        "ibge.gov.br",
        "IBGE.gov.br.",
    ],
)
def test_load_sources_rejects_www_ibge(tmp_path: Path, host: str) -> None:
    body = GOOD.replace("example.org", host)
    with pytest.raises(SourceError) as info:
        sources.load_sources(write_toml(tmp_path, body))
    message = str(info.value)
    assert "geoftp.ibge.gov.br" in message
    assert "ftp.ibge.gov.br" in message
    assert "servicodados.ibge.gov.br" in message


def test_load_sources_accepts_other_ibge_hosts(tmp_path: Path) -> None:
    body = GOOD.replace("https://example.org", "https://servicodados.ibge.gov.br")
    assert len(sources.load_sources(write_toml(tmp_path, body))) == 1


def test_load_sources_rejects_missing_hash(tmp_path: Path) -> None:
    body = GOOD.replace(f'sha256 = "{PAYLOAD_SHA}"\n', "")
    with pytest.raises(SourceError, match="sha256"):
        sources.load_sources(write_toml(tmp_path, body))


def test_load_sources_rejects_malformed_hash(tmp_path: Path) -> None:
    body = GOOD.replace(PAYLOAD_SHA, "abc123")
    with pytest.raises(SourceError, match="sha256"):
        sources.load_sources(write_toml(tmp_path, body))


def test_load_sources_rejects_unknown_kind(tmp_path: Path) -> None:
    body = GOOD.replace('kind = "http"', 'kind = "gopher"')
    with pytest.raises(SourceError, match="gopher"):
        sources.load_sources(write_toml(tmp_path, body))


def test_load_sources_rejects_kind_scheme_mismatch(tmp_path: Path) -> None:
    body = GOOD.replace('kind = "http"', 'kind = "ftp"')
    with pytest.raises(SourceError, match="scheme"):
        sources.load_sources(write_toml(tmp_path, body))


def test_load_sources_rejects_duplicates_and_unknown_keys(tmp_path: Path) -> None:
    with pytest.raises(SourceError, match="duplicate"):
        sources.load_sources(write_toml(tmp_path, GOOD + GOOD))
    with pytest.raises(SourceError, match="unknown keys"):
        sources.load_sources(write_toml(tmp_path, GOOD + 'colour = "red"\n'))


def test_load_sources_accepts_manual_and_ftp(tmp_path: Path) -> None:
    manual = (
        GOOD.replace("demo", "pdf")
        .replace("demo.pdf", "wesp.pdf")
        .replace('kind = "http"', 'kind = "manual"')
    )
    ftp = (
        GOOD.replace("demo", "ds")
        .replace("https://example.org/data/ds.csv", "ftp://ftp.datasus.gov.br/territorio/a.csv")
        .replace('kind = "http"', 'kind = "ftp"')
    )
    body = GOOD + manual + ftp
    kinds = [e.kind for e in sources.load_sources(write_toml(tmp_path, body))]
    assert kinds == ["http", "manual", "ftp"]


# fetch over http


def test_fetch_downloads_once_and_stores_by_hash_prefix(
    server: Callable[[str], str], cache: Path
) -> None:
    item = entry(server("/files/demo.csv"))
    path = sources.fetch(item, "prov")
    assert path == cache / "prov" / f"{PAYLOAD_SHA[:12]}-demo.csv"
    assert path.read_bytes() == PAYLOAD
    assert sources.fetch(item, "prov") == path
    assert server.hits == ["/files/demo.csv"]  # type: ignore[attr-defined]


def test_fetch_hash_mismatch_names_file_and_hashes_and_keeps_nothing(
    server: Callable[[str], str], cache: Path
) -> None:
    wrong = "0" * 64
    with pytest.raises(HashMismatchError) as info:
        sources.fetch(entry(server("/files/demo.csv"), sha256=wrong), "prov")
    message = str(info.value)
    assert "demo.csv" in message
    assert wrong in message
    assert PAYLOAD_SHA in message
    assert list((cache / "prov").iterdir()) == []


def test_fetch_quarantines_a_corrupt_cache_file_and_downloads_again(
    server: Callable[[str], str], cache: Path
) -> None:
    item = entry(server("/demo.csv"))
    path = sources.fetch(item, "prov")
    path.write_bytes(b"tampered")
    bad_hash = hashlib.sha256(b"tampered").hexdigest()[:12]
    assert sources.fetch(item, "prov") == path
    assert path.read_bytes() == PAYLOAD
    assert (path.parent / f"{path.name}.bad-{bad_hash}").read_bytes() == b"tampered"
    assert len(server.hits) == 2  # type: ignore[attr-defined]


def test_fetch_corrupt_cache_then_bad_download_says_to_review_the_hash(
    server: Callable[[str], str], cache: Path
) -> None:
    item = entry(server("/demo.csv"), sha256="0" * 64)
    path = cache / "prov" / f"{'0' * 12}-demo.csv"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"tampered")
    with pytest.raises(HashMismatchError, match="update the hash in sources.toml"):
        sources.fetch(item, "prov")
    assert not path.exists()  # the corrupt file stays quarantined


def test_fetch_ftp_quarantines_a_corrupt_cache_file(
    monkeypatch: pytest.MonkeyPatch, cache: Path
) -> None:
    monkeypatch.setattr(ftplib, "FTP", FakeFTP)
    item = entry("ftp://ftp.datasus.gov.br/a.csv", kind="ftp")
    path = sources.fetch(item, "datasus")
    path.write_bytes(b"tampered")
    assert sources.fetch(item, "datasus").read_bytes() == PAYLOAD
    assert len(list(path.parent.glob(f"{path.name}.bad-*"))) == 1


def test_fetch_unwritable_cache_is_a_source_error_with_the_path(
    server: Callable[[str], str], cache: Path
) -> None:
    cache.mkdir()
    (cache / "prov").write_text("a file where the provider folder should be")
    with pytest.raises(SourceError, match="prov"):
        sources.fetch(entry(server("/demo.csv")), "prov")


def test_fetch_http_error_leaves_no_partial_file(cache: Path) -> None:
    # nothing listens on port 1
    with pytest.raises(OSError):
        sources.fetch(entry("http://127.0.0.1:1/demo.csv"), "prov")
    assert list((cache / "prov").iterdir()) == []


def test_fetch_rejects_unsafe_provider(server: Callable[[str], str]) -> None:
    with pytest.raises(SourceError):
        sources.fetch(entry(server("/demo.csv")), "../escape")


@pytest.fixture
def redirector() -> Iterator[Callable[[str], str]]:
    """A local HTTP server whose every GET answers 302 to the ``to`` query value."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", self.path.split("to=", 1)[1])
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield lambda target: f"http://127.0.0.1:{httpd.server_port}/r?to={target}"
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.parametrize(
    "target",
    ["http://www.ibge.gov.br/x.csv", "http://WWW.IBGE.GOV.BR./x.csv", "http://ibge.gov.br/x"],
)
def test_fetch_refuses_a_redirect_into_a_refused_host(
    redirector: Callable[[str], str], cache: Path, target: str
) -> None:
    with pytest.raises(SourceError) as info:
        sources.fetch(entry(redirector(target)), "prov")
    assert target in str(info.value)
    assert list((cache / "prov").iterdir()) == []


def test_fetch_refuses_a_refused_host_given_directly(cache: Path) -> None:
    with pytest.raises(SourceError, match="ibge.gov.br"):
        sources.fetch(entry("https://www.ibge.gov.br./x.csv"), "prov")


def test_fetch_follows_a_redirect_to_an_allowed_host(
    server: Callable[[str], str], redirector: Callable[[str], str]
) -> None:
    path = sources.fetch(entry(redirector(server("/final.csv"))), "prov")
    assert path.read_bytes() == PAYLOAD
    assert server.hits == ["/final.csv"]  # type: ignore[attr-defined]


# fetch over ftp (stubbed)


class FakeFTP:
    instances: ClassVar[list[FakeFTP]] = []

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        FakeFTP.instances.append(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.calls.append(("close",))

    def connect(self, host: str, port: int, timeout: float) -> None:
        self.calls.append(("connect", host, port))

    def login(self, user: str, passwd: str) -> None:
        self.calls.append(("login", user))

    def retrbinary(self, cmd: str, callback: Callable[[bytes], None]) -> None:
        self.calls.append(("retr", cmd))
        callback(PAYLOAD[:5])
        callback(PAYLOAD[5:])


def test_fetch_ftp(monkeypatch: pytest.MonkeyPatch, cache: Path) -> None:
    FakeFTP.instances.clear()
    monkeypatch.setattr(ftplib, "FTP", FakeFTP)
    item = entry("ftp://ftp.datasus.gov.br/territorio/tabelas/a.csv", kind="ftp")
    path = sources.fetch(item, "datasus")
    assert path.read_bytes() == PAYLOAD
    assert path.name == f"{PAYLOAD_SHA[:12]}-a.csv"
    [ftp] = FakeFTP.instances
    assert ("connect", "ftp.datasus.gov.br", 21) in ftp.calls
    assert ("login", "anonymous") in ftp.calls
    assert ("retr", "RETR /territorio/tabelas/a.csv") in ftp.calls
    sources.fetch(item, "datasus")  # cached: no second connection
    assert len(FakeFTP.instances) == 1


def test_fetch_ftp_hash_mismatch(monkeypatch: pytest.MonkeyPatch, cache: Path) -> None:
    monkeypatch.setattr(ftplib, "FTP", FakeFTP)
    item = entry("ftp://ftp.datasus.gov.br/a.csv", sha256="1" * 64, kind="ftp")
    with pytest.raises(HashMismatchError, match="a.csv"):
        sources.fetch(item, "datasus")
    assert list((cache / "datasus").iterdir()) == []


# manual


def test_manual_missing_gives_instructions_and_never_downloads(
    server: Callable[[str], str], cache: Path
) -> None:
    item = entry(server("/wesp.pdf"), kind="manual")
    with pytest.raises(ManualSourceMissingError) as info:
        sources.fetch(item, "un")
    message = str(info.value)
    assert str(cache / "un" / f"{PAYLOAD_SHA[:12]}-wesp.pdf") in message
    assert PAYLOAD_SHA in message
    assert server.hits == []  # type: ignore[attr-defined]


def test_manual_present_is_verified(cache: Path) -> None:
    item = entry("https://example.org/wesp.pdf", kind="manual")
    target = cache / "un" / f"{PAYLOAD_SHA[:12]}-wesp.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(PAYLOAD)
    assert sources.fetch(item, "un") == target


def test_manual_corrupt_file_says_so_and_is_left_alone(cache: Path) -> None:
    item = entry("https://example.org/wesp.pdf", kind="manual")
    target = cache / "un" / f"{PAYLOAD_SHA[:12]}-wesp.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"other")
    with pytest.raises(HashMismatchError) as info:
        sources.fetch(item, "un")
    message = str(info.value)
    assert "corrupt" in message
    assert "obtain it again" in message
    assert str(target) in message
    assert "update the hash" not in message
    assert target.read_bytes() == b"other"


# sniff


def test_sniff_iso_8859_1_semicolon() -> None:
    result = sources.sniff(FIXTURES / "iso8859_semicolon.csv")
    assert result == SniffResult("iso-8859-1", ";", "none")


def test_sniff_cp1252_comma_quoted() -> None:
    result = sources.sniff(FIXTURES / "cp1252_quoted.csv")
    assert result == SniffResult("cp1252", ",", "quoted")


def test_sniff_utf8_comma_unquoted() -> None:
    result = sources.sniff(FIXTURES / "utf8_plain.csv")
    assert result == SniffResult("utf-8", ",", "none")


def test_sniff_ignores_separators_inside_quotes_and_data(tmp_path: Path) -> None:
    path = tmp_path / "q.csv"
    path.write_text('"a;b;c",d\n1;2;3,4\n', encoding="utf-8")
    assert sources.sniff(path).separator == ","


def test_sniff_utf8_bom_and_ascii(tmp_path: Path) -> None:
    path = tmp_path / "bom.csv"
    path.write_bytes(b"\xef\xbb\xbfa;b\n1;2\n")
    assert sources.sniff(path) == SniffResult("utf-8", ";", "none")


def test_sniff_sees_latin_1_after_a_long_ascii_stretch(tmp_path: Path) -> None:
    path = tmp_path / "late.csv"
    path.write_bytes(b"id;name\n" + b"1;abc\n" * 12000 + "2;S\u00e3o\n".encode("latin-1"))
    assert path.stat().st_size > sources._SNIFF_BYTES
    assert sources.sniff(path) == SniffResult("iso-8859-1", ";", "none")


def test_sniff_sees_cp1252_after_a_long_ascii_stretch(tmp_path: Path) -> None:
    path = tmp_path / "late.csv"
    path.write_bytes(b"id,name\n" + b"1,abc\n" * 12000 + b"2,\x93quoted\x94\n")
    assert sources.sniff(path).encoding == "cp1252"


def test_sniff_validates_utf8_across_chunk_boundaries(tmp_path: Path) -> None:
    path = tmp_path / "big.csv"
    body = b"id,name\n" + "1,S\u00e3o\n".encode() * 400000  # a few MiB, chunk cuts mid-character
    path.write_bytes(body)
    assert path.stat().st_size > 2 * sources._CHUNK
    assert sources.sniff(path).encoding == "utf-8"


def test_sniff_a_truncated_final_character_is_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "cut.csv"
    path.write_bytes(b"a,b\n1,\xc3")
    assert sources.sniff(path).encoding == "iso-8859-1"


def test_sniff_late_utf8_is_still_utf8(tmp_path: Path) -> None:
    path = tmp_path / "late8.csv"
    path.write_bytes(b"id,name\n" + b"1,abc\n" * 12000 + "2,S\u00e3o\n".encode())
    assert sources.sniff(path).encoding == "utf-8"


# layout


def test_check_layout_accepts_matching_header() -> None:
    path = FIXTURES / "iso8859_semicolon.csv"
    sources.check_layout(path, sources.sniff(path), ["CODMUN", "NOME", "POPULACAO"])


def test_check_layout_reports_header_that_differs() -> None:
    path = FIXTURES / "layout_mismatch.csv"
    with pytest.raises(LayoutMismatchError) as info:
        sources.check_layout(path, sources.sniff(path), ["CODMUN", "NOME", "POPULACAO"])
    message = str(info.value)
    assert "layout_mismatch.csv" in message
    assert "NOME_MUN" in message
    assert "NOME" in message


# source_record


def test_source_record_fields() -> None:
    item = SourceEntry(
        name="demo",
        url="https://example.org/demo.csv",
        sha256=PAYLOAD_SHA,
        license="CC BY 3.0 IGO",
        kind="http",
        retrieved="2026-11-07",
        license_status="attribution-required",
        attribution="Credit",
        publisher="UN",
        dataset="WPP",
        revision="2024",
        encoding="cp1252",
        separator=";",
        quoting="quoted",
    )
    assert sources.source_record(item) == {
        "source_id": "demo",
        "publisher": "UN",
        "dataset": "WPP",
        "revision": "2024",
        "url": item.url,
        "license": "CC BY 3.0 IGO",
        "attribution": "Credit",
        "license_status": "attribution-required",
        "retrieved": "2026-11-07",
        "sha256": PAYLOAD_SHA,
        "encoding": "cp1252",
        "separator": ";",
        "quoting": "quoted",
    }


def test_source_record_is_pure_and_ignores_file_times(
    server: Callable[[str], str], cache: Path
) -> None:
    item = entry(server("/demo.csv"))
    path = sources.fetch(item, "prov")
    before = sources.source_record(item)
    os.utime(path, (0, 0))
    path.unlink()  # no file at all: a wheel builds offline
    assert sources.source_record(item) == before
    assert before["retrieved"] == "2026-11-07"
    assert before["encoding"] is None
    assert list(inspect.signature(sources.source_record).parameters) == ["entry"]


def test_load_sources_reads_retrieved_and_format(tmp_path: Path) -> None:
    body = GOOD + 'encoding = "iso-8859-1"\nseparator = ";"\nquoting = "none"\n'
    [loaded] = sources.load_sources(write_toml(tmp_path, body))
    assert (loaded.retrieved, loaded.encoding, loaded.separator, loaded.quoting) == (
        "2026-11-07",
        "iso-8859-1",
        ";",
        "none",
    )
    bare = sources.load_sources(write_toml(tmp_path, GOOD))[0]
    assert (bare.encoding, bare.separator, bare.quoting) == (None, None, None)


def test_load_sources_accepts_an_unquoted_toml_date(tmp_path: Path) -> None:
    body = GOOD.replace('retrieved = "2026-11-07"', "retrieved = 2026-11-07")
    [loaded] = sources.load_sources(write_toml(tmp_path, body))
    assert loaded.retrieved == "2026-11-07"


@pytest.mark.parametrize(
    "value", ['"yesterday"', '"2026-13-01"', '"20261107"', '"2026-11-07T10:00"']
)
def test_load_sources_rejects_a_bad_retrieved(tmp_path: Path, value: str) -> None:
    body = GOOD.replace('retrieved = "2026-11-07"', f"retrieved = {value}")
    with pytest.raises(SourceError, match="retrieved"):
        sources.load_sources(write_toml(tmp_path, body))


def test_load_sources_requires_retrieved_and_license_status(tmp_path: Path) -> None:
    for key in ("retrieved", "license_status"):
        lines = [x for x in GOOD.splitlines(keepends=True) if not x.startswith(key)]
        with pytest.raises(SourceError, match=key):
            sources.load_sources(write_toml(tmp_path, "".join(lines)))


def test_load_sources_requires_attribution_when_the_licence_does(tmp_path: Path) -> None:
    body = GOOD.replace('"open"', '"attribution-required"')
    with pytest.raises(SourceError, match="attribution"):
        sources.load_sources(write_toml(tmp_path, body))
    [loaded] = sources.load_sources(write_toml(tmp_path, body + 'attribution = "Credit"\n'))
    assert loaded.attribution == "Credit"


@pytest.mark.parametrize(
    "line", ['encoding = "utf-16"', 'separator = "\\t"', 'quoting = "maybe"', "separator = 1"]
)
def test_load_sources_rejects_formats_sniff_cannot_return(tmp_path: Path, line: str) -> None:
    with pytest.raises(SourceError, match=line.split(" ")[0]):
        sources.load_sources(write_toml(tmp_path, GOOD + line + "\n"))


def test_sniff_toml_lines_roundtrips_through_load_sources(tmp_path: Path) -> None:
    lines = sources.sniff_toml_lines(FIXTURES / "cp1252_quoted.csv")
    assert lines == 'encoding = "cp1252"\nseparator = ","\nquoting = "quoted"'
    [loaded] = sources.load_sources(write_toml(tmp_path, GOOD + lines + "\n"))
    assert loaded.encoding == "cp1252"


def test_cli_sources_sniff_prints_the_toml_lines(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["sources", "sniff", str(FIXTURES / "iso8859_semicolon.csv")]) == 0
    assert capsys.readouterr().out == 'encoding = "iso-8859-1"\nseparator = ";"\nquoting = "none"\n'
    assert main(["sources", "sniff", str(FIXTURES / "missing.csv")]) == 1


# clean


def make_cache(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / ".mundi-cache").write_text("marker\n", encoding="utf-8")


def test_fetch_writes_the_marker_at_the_cache_root(
    server: Callable[[str], str], cache: Path
) -> None:
    sources.fetch(entry(server("/demo.csv")), "prov")
    assert (cache / ".mundi-cache").is_file()


def test_clean_cache_provider_and_all(cache: Path) -> None:
    make_cache(cache)
    for provider in ("a", "b"):
        (cache / provider).mkdir(parents=True)
        (cache / provider / f"{'0' * 12}-f.csv").write_bytes(b"x")
    sources.clean_cache("a")
    assert not (cache / "a").exists()
    assert (cache / "b" / f"{'0' * 12}-f.csv").exists()
    sources.clean_cache()
    assert not cache.exists()
    sources.clean_cache()  # idempotent


def test_clean_cache_deletes_only_what_the_cache_creates(
    server: Callable[[str], str], cache: Path
) -> None:
    item = entry(server("/demo.csv"))
    path = sources.fetch(item, "prov")
    (path.parent / f"{path.name}.bad-{'f' * 12}").write_bytes(b"corrupt")
    (path.parent / f"{path.name}.123.tmp").write_bytes(b"partial")
    (path.parent / "notes.txt").write_text("mine")
    (cache / "other").mkdir()
    (cache / "other" / f"{'a' * 12}-x.csv").write_bytes(b"x")
    sources.clean_cache()
    assert sorted(p.name for p in cache.rglob("*")) == ["notes.txt", "prov"]
    assert (cache / "prov" / "notes.txt").read_text() == "mine"


def test_clean_cache_refuses_a_root_without_the_marker(cache: Path) -> None:
    cache.mkdir()
    (cache / "keep.py").write_text("x")
    with pytest.raises(SourceError, match=r"\.mundi-cache"):
        sources.clean_cache()
    with pytest.raises(SourceError, match=r"\.mundi-cache"):
        sources.clean_cache("prov")
    assert (cache / "keep.py").exists()


def test_fetch_does_not_claim_a_foreign_directory(
    server: Callable[[str], str], cache: Path
) -> None:
    cache.mkdir()
    (cache / "keep.py").write_text("x")
    sources.fetch(entry(server("/demo.csv")), "prov")
    assert not (cache / ".mundi-cache").exists()
    with pytest.raises(SourceError):
        sources.clean_cache()
    assert (cache / "keep.py").exists()


def test_clean_cache_working_directory_regression(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # The issue's reproduction: MUNDI_CACHE_DIR=".", cwd holds keep.py.
    work = tmp_path / "p2"
    work.mkdir()
    (work / "keep.py").write_text("x")
    monkeypatch.chdir(work)
    monkeypatch.setenv("MUNDI_CACHE_DIR", ".")
    with pytest.raises(SourceError):
        sources.clean_cache()
    assert (work / "keep.py").exists()


def test_clean_cache_refuses_the_working_directory_even_with_a_marker(
    monkeypatch: pytest.MonkeyPatch, cache: Path
) -> None:
    make_cache(cache)
    (cache / "keep.py").write_text("x")
    monkeypatch.chdir(cache)
    with pytest.raises(SourceError, match="current directory"):
        sources.clean_cache()
    sub = cache / "sub"
    sub.mkdir()
    monkeypatch.chdir(sub)  # the root contains the cwd
    with pytest.raises(SourceError, match="current directory"):
        sources.clean_cache()
    assert (cache / "keep.py").exists()


def test_clean_cache_refuses_a_root_with_a_git_entry(cache: Path) -> None:
    make_cache(cache)
    (cache / ".git").mkdir()
    with pytest.raises(SourceError, match=r"\.git"):
        sources.clean_cache()
    assert (cache / ".git").exists()


def test_clean_cache_refuses_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MUNDI_CACHE_DIR", str(tmp_path))
    make_cache(tmp_path)
    with pytest.raises(SourceError, match="refusing"):
        sources.clean_cache()


def test_cli_cache_clean(cache: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_cache(cache)
    (cache / "a").mkdir()
    assert main(["cache", "clean", "--provider", "a"]) == 0
    assert not (cache / "a").exists()
    assert "cleaned" in capsys.readouterr().out
    assert main(["cache", "clean"]) == 0


def test_load_sources_accepts_curated_without_url_and_sha256(tmp_path: Path) -> None:
    (item,) = sources.load_sources(write_toml(tmp_path, CURATED))
    assert (item.kind, item.url, item.sha256) == ("curated", None, None)
    record = source_record(item)
    assert record["url"] is None and record["sha256"] is None
    check_source_row(record)


@pytest.mark.parametrize("line", ['url = "https://example.org/x"', f'sha256 = "{PAYLOAD_SHA}"'])
def test_load_sources_rejects_curated_with_url_or_sha256(tmp_path: Path, line: str) -> None:
    with pytest.raises(SourceError, match="curated"):
        sources.load_sources(write_toml(tmp_path, CURATED + line + "\n"))


def test_load_sources_still_requires_url_and_sha256_for_other_kinds(tmp_path: Path) -> None:
    body = CURATED.replace('"curated"', '"manual"')
    with pytest.raises(SourceError, match="url"):
        sources.load_sources(write_toml(tmp_path, body))


def test_fetch_refuses_a_curated_entry() -> None:
    item = SourceEntry(
        name="c", license="MIT", kind="curated", retrieved="2026-11-08", license_status="open"
    )
    with pytest.raises(SourceError, match="no file to fetch"):
        sources.fetch(item, "prov")


# ------------------------------------------------------------------ check_source_row


def row(**changes: Any) -> dict[str, Any]:
    base = source_record(
        SourceEntry(
            name="src-a",
            url="https://example.org/a.csv",
            sha256="ab" * 32,
            license="CC BY 4.0",
            kind="http",
            retrieved="2026-01-02",
            license_status="attribution-required",
            attribution="Pub",
        )
    )
    return {**base, **changes}


def test_check_source_row_accepts_source_record_output() -> None:
    check_source_row(row())
    check_source_row(row(url=None, sha256=None, license_status="open", attribution=None))
    check_source_row(row(license_status="open", attribution=None))
    check_source_row(row(encoding="cp1252", separator=";", quoting="none"))


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"extra": 1}, "unknown keys"),
        ({"source_id": ""}, "source_id"),
        ({"sha256": "AB" * 32}, "sha256"),
        ({"sha256": None}, "sha256"),
        ({"url": None}, "url"),
        ({"retrieved": "2026-02-30"}, "retrieved"),
        ({"license_status": "free"}, "license_status"),
        ({"attribution": None}, "attribution"),
        ({"quoting": "minimal"}, "quoting"),
        ({"url": "https://ibge.gov.br/x"}, "ibge"),
    ],
)
def test_check_source_row_refuses(changes: dict[str, Any], match: str) -> None:
    with pytest.raises(SourceError, match=match):
        check_source_row(row(**changes))
