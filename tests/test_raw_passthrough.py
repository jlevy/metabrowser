"""Tests for the ``/raw`` endpoint's gzip passthrough + identity fallback.

Mirrors the duck-typed handler-call pattern used in ``test_api_resources``
(no httpx dep). Exercises:
  * non-gzip files keep the existing FileResponse shape
  * ``Accept-Encoding: gzip`` → passthrough FileResponse with
    ``Content-Encoding: gzip`` (browser decompresses)
  * ``Accept-Encoding: identity`` → StreamingResponse whose body iterator
    yields the *decompressed* bytes (no Content-Encoding header)
  * The ``_accepts_gzip`` parser handles the RFC 7231 cases we care about

The opaque-origin sandbox headers are not asserted here. They belong to the
``/raw`` transport layer rather than to any handler return value, so they are
asserted on the wire, for every branch and every status, in
``tests/test_content_trust.py``.
"""

from __future__ import annotations

import asyncio
import gzip
import os
from pathlib import Path
from typing import Any

import pytest
from starlette.responses import FileResponse, StreamingResponse
from starlette.testclient import TestClient

from metabrowser import gz_io
from metabrowser import server as proc_browser
from metabrowser.capabilities import UNTRUSTED_CAPABILITIES, get_capabilities, set_capabilities
from metabrowser.gz_io import ArtifactPath, compress_zstd
from metabrowser.server import _accepts_encoding, _accepts_gzip, _attachment_disposition
from metabrowser.source import reset_source_session

_SAMPLE_BYTES = b'{"event": "init"}\n{"event": "message", "text": "hello"}\n' * 100


class _Params:
    def __init__(self, data: dict[str, str]) -> None:
        self._data = data

    def get(self, key: str, default: str = "") -> str:
        return self._data.get(key, default)


class _Headers:
    def __init__(self, data: dict[str, str]) -> None:
        # Header lookup in Starlette is case-insensitive; mirror that.
        self._data = {k.lower(): v for k, v in data.items()}

    def get(self, key: str, default: str = "") -> str:
        return self._data.get(key.lower(), default)


class _FakeRequest:
    def __init__(
        self,
        path: str,
        accept_encoding: str = "",
        extra_params: dict[str, str] | None = None,
    ) -> None:
        params = {"path": path, **(extra_params or {})}
        self.query_params = _Params(params)
        self.path_params: dict[str, str] = {}
        self.headers = _Headers({"accept-encoding": accept_encoding})


def _setup(tmp_path: Path) -> tuple[Path, Path]:
    """Write events.jsonl + events.jsonl.gz with identical content."""
    plain = tmp_path / "events.jsonl"
    plain.write_bytes(_SAMPLE_BYTES)
    gz = tmp_path / "events.jsonl.gz"
    with gzip.open(gz, "wb") as fh:
        fh.write(_SAMPLE_BYTES)
    proc_browser._set_root_dir(tmp_path)
    return plain, gz


def _call(
    path: str,
    accept_encoding: str = "",
    extra_params: dict[str, str] | None = None,
) -> Any:
    fake = _FakeRequest(path, accept_encoding=accept_encoding, extra_params=extra_params)
    return asyncio.run(proc_browser.raw_file(fake))  # pyright: ignore[reportArgumentType]


# ── _accepts_gzip parser ──────────────────────────────────────────


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("", False),
        ("gzip", True),
        ("gzip, deflate, br", True),
        ("identity", False),
        ("deflate", False),
        ("*", True),
        ("gzip;q=0", False),
        ("gzip;q=0, *", False),
        ("*;q=0, gzip", True),
        ("gzip;q=0.5", True),
        ("br, gzip;q=0", False),
    ],
)
def test_accepts_gzip_parser(header: str, expected: bool) -> None:
    assert _accepts_gzip(header) is expected


# ── /raw endpoint: non-gzip files unchanged ────────────────────────


def test_raw_plain_file_returns_file_response_without_content_encoding(
    tmp_path: Path,
) -> None:
    plain, _ = _setup(tmp_path)
    response = _call("events.jsonl", accept_encoding="gzip")
    assert isinstance(response, FileResponse)
    assert response.headers.get("content-encoding") is None
    # FileResponse points at the on-disk file, not a temporary copy.
    assert Path(response.path) == plain


# ── /raw endpoint: gzip passthrough ────────────────────────────────


def test_raw_gz_with_accept_gzip_passes_bytes_through(tmp_path: Path) -> None:
    _, gz = _setup(tmp_path)
    response = _call("events.jsonl.gz", accept_encoding="gzip, deflate, br")
    assert isinstance(response, FileResponse)
    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["vary"] == "Accept-Encoding"
    # Crucially, the file streamed IS the .gz on disk — not a decompressed
    # copy. That's the whole point of passthrough.
    assert Path(response.path) == gz


def test_raw_gz_mime_type_uses_logical_extension(tmp_path: Path) -> None:
    _, _ = _setup(tmp_path)
    response = _call("events.jsonl.gz", accept_encoding="gzip")
    # Inner ext drives mime; ``application/octet-stream`` is the fallback
    # so any *non-binary* mime confirms we stripped the .gz before lookup.
    assert response.media_type != "application/x-gzip"
    assert response.media_type != "application/gzip"


# ── /raw endpoint: identity fallback (decompresses on the fly) ─────


def test_raw_gz_with_identity_streams_decompressed_bytes(tmp_path: Path) -> None:
    _, _ = _setup(tmp_path)
    response = _call("events.jsonl.gz", accept_encoding="identity")
    assert isinstance(response, StreamingResponse)
    assert response.headers.get("content-encoding") is None
    assert response.headers["vary"] == "Accept-Encoding"

    # Drain the streaming body and assert it equals the original bytes.
    chunks: list[bytes] = []

    async def _drain() -> None:
        async for chunk in response.body_iterator:
            # The handler yields bytes; this just narrows the type for
            # basedpyright.
            assert isinstance(chunk, (bytes, bytearray, memoryview))
            chunks.append(bytes(chunk))

    asyncio.run(_drain())
    assert b"".join(chunks) == _SAMPLE_BYTES


def test_raw_gz_with_no_accept_encoding_streams_decompressed(tmp_path: Path) -> None:
    """No ``Accept-Encoding`` header at all: be conservative, decompress."""
    _, _ = _setup(tmp_path)
    response = _call("events.jsonl.gz", accept_encoding="")
    assert isinstance(response, StreamingResponse)
    assert response.headers.get("content-encoding") is None


def test_raw_gz_identity_rejects_malformed_stream_before_response(tmp_path: Path) -> None:
    source = tmp_path / "malformed.txt.gz"
    source.write_bytes(b"not a gzip stream")
    proc_browser._set_root_dir(tmp_path)

    response = _call(source.name, accept_encoding="identity")

    assert response.status_code == 400
    assert not isinstance(response, StreamingResponse)


def test_raw_gz_identity_rejects_limit_before_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "oversized.txt.gz"
    source.write_bytes(gzip.compress(b"payload exceeding small test limit", mtime=0))
    proc_browser._set_root_dir(tmp_path)
    monkeypatch.setattr(gz_io, "ARTIFACT_MAX_DECOMPRESSED_BYTES", 8)

    response = _call(source.name, accept_encoding="identity")

    assert response.status_code == 413
    assert not isinstance(response, StreamingResponse)


def test_raw_zstd_uses_bounded_identity_and_raw_escape_hatch(tmp_path: Path) -> None:
    payload = b"# Hello zstd\n" * 40
    zst = tmp_path / "doc.md.zst"
    encoded = compress_zstd(payload)
    zst.write_bytes(encoded)
    proc_browser._set_root_dir(tmp_path)

    assert _accepts_encoding("gzip, deflate, br, zstd", "zstd") is True
    assert _accepts_encoding("gzip, deflate, br", "zstd") is False
    assert _accepts_encoding("zstd;q=0, *", "zstd") is False

    # HTTP Zstd passthrough is disabled (RFC 9659 8 MiB browser window cap), so
    # even when the client advertises zstd, `/raw` serves bounded identity bytes
    # with ETag + Content-Length.
    identity = _call("doc.md.zst", accept_encoding="gzip, zstd")
    assert isinstance(identity, StreamingResponse)
    assert identity.headers.get("content-encoding") is None
    assert identity.headers["vary"] == "Accept-Encoding"
    assert identity.headers["content-length"] == str(len(payload))
    assert "etag" in identity.headers
    chunks: list[bytes] = []

    async def _drain() -> None:
        async for chunk in identity.body_iterator:
            assert isinstance(chunk, (bytes, bytearray, memoryview))
            chunks.append(bytes(chunk))

    asyncio.run(_drain())
    assert b"".join(chunks) == payload

    # ?raw=1&download=1 -> exact unmodified on-disk bytes, no Content-Encoding, attachment header
    raw_download = _call(
        "doc.md.zst",
        accept_encoding="gzip, zstd",
        extra_params={"raw": "1", "download": "1"},
    )
    assert isinstance(raw_download, FileResponse)
    assert raw_download.headers.get("content-encoding") is None
    assert raw_download.media_type == "application/zstd"
    assert 'filename="doc.md.zst"' in raw_download.headers["content-disposition"]
    assert Path(raw_download.path).read_bytes() == encoded
    assert raw_download.headers["etag"] != identity.headers["etag"]


# ── /raw endpoint: 404 path ────────────────────────────────────────


def test_raw_missing_path_returns_404(tmp_path: Path) -> None:
    _setup(tmp_path)
    response = _call("does-not-exist.jsonl")
    assert response.status_code == 404


# ── Full ASGI middleware stack: A5, A8, B6, C2, C4, D1, E1, E6, E8 ──────


def _asgi_client(root: Path) -> TestClient:
    reset_source_session()
    proc_browser._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    return TestClient(proc_browser.app)


def test_raw_zstd_high_window_and_multiframe_serve_via_bounded_identity(tmp_path: Path) -> None:
    """A5: >8 MiB window Zstd frames and multi-frame files serve as bounded identity."""
    zstd_mod = gz_io._zstd_module()  # pyright: ignore[reportPrivateUsage]
    # 9.6 MiB payload with window_log=24 (> RFC 9659 8 MiB browser cap, <= 32 MiB server cap).
    big_payload = (b"0123456789abcdef" * 64 + b"\n") * 9_400
    assert len(big_payload) > 9 * 1024 * 1024
    high_win = zstd_mod.compress(
        big_payload,
        options={zstd_mod.CompressionParameter.window_log: 24},
    )
    (tmp_path / "highwin.txt.zst").write_bytes(high_win)

    mixed = compress_zstd(b"frame-1\n") + compress_zstd(b"frame-2\n")
    (tmp_path / "mixed.txt.zst").write_bytes(mixed)

    with _asgi_client(tmp_path) as client:
        for name, expected in (
            ("highwin.txt.zst", big_payload),
            ("mixed.txt.zst", b"frame-1\nframe-2\n"),
        ):
            # Verify raw_file directly returns bounded identity (never zstd passthrough) even for gzip+zstd.
            direct = _call(name, accept_encoding="gzip, zstd")
            assert isinstance(direct, StreamingResponse)
            assert direct.headers.get("content-encoding") is None
            assert direct.headers["content-length"] == str(len(expected))

            # Through full ASGI middleware with Accept-Encoding: zstd, server serves exact identity bytes.
            resp = client.get(
                "/raw",
                params={"path": name},
                headers={"Accept-Encoding": "zstd"},
            )
            assert resp.status_code == 200
            assert resp.headers.get("content-encoding") is None
            assert resp.headers["content-length"] == str(len(expected))
            assert resp.content == expected
            assert "etag" in resp.headers


def test_raw_untrusted_disables_gzip_passthrough_and_enforces_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: `--untrusted` disables /raw gzip passthrough so bombs/oversized inputs fail 413."""
    payload = b"hello untrusted\n" * 64
    (tmp_path / "doc.txt.gz").write_bytes(gzip.compress(payload, mtime=0))
    (tmp_path / "bomb.txt.gz").write_bytes(gzip.compress(b"x" * 10_000, mtime=0))

    prev = get_capabilities()
    set_capabilities(UNTRUSTED_CAPABILITIES)
    decompressed_opens = 0
    real_open = ArtifactPath.open_binary

    def _spy_open(self: ArtifactPath, *args: Any, **kwargs: Any) -> Any:
        nonlocal decompressed_opens
        decompressed_opens += 1
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(ArtifactPath, "open_binary", _spy_open)
    try:
        with _asgi_client(tmp_path) as client:
            # Verify raw_file itself returns bounded identity StreamingResponse (not FileResponse passthrough).
            direct = _call("doc.txt.gz", accept_encoding="gzip, zstd")
            assert isinstance(direct, StreamingResponse)
            assert direct.headers.get("content-encoding") is None

            # Through full ASGI app: server-side decompression runs (never raw passthrough).
            decompressed_opens = 0
            ok = client.get(
                "/raw",
                params={"path": "doc.txt.gz"},
                headers={"Accept-Encoding": "gzip, zstd"},
            )
            assert ok.status_code == 200
            assert decompressed_opens == 1
            assert ok.content == payload

            monkeypatch.setattr(gz_io, "ARTIFACT_MAX_DECOMPRESSED_BYTES", 512)
            bomb = client.get(
                "/raw",
                params={"path": "bomb.txt.gz"},
                headers={"Accept-Encoding": "gzip, zstd"},
            )
            assert bomb.status_code == 413

            monkeypatch.setattr(gz_io, "ARTIFACT_MAX_DECOMPRESSED_BYTES", 256 * 1024 * 1024)
            monkeypatch.setattr(gz_io, "ARTIFACT_MAX_COMPRESSED_BYTES", 16)
            too_big = client.get(
                "/raw",
                params={"path": "doc.txt.gz"},
                headers={"Accept-Encoding": "gzip, zstd"},
            )
            assert too_big.status_code == 413
    finally:
        set_capabilities(prev)


def test_raw_download_exempt_from_outer_gzip_middleware_even_when_forwarded(
    tmp_path: Path,
) -> None:
    """A8: `?raw=1&download=1` returns exact on-disk bytes exempted from TimedGZipMiddleware."""
    # Plain compressible text >500 B so TimedGZipMiddleware WOULD gzip it on a forwarded request
    # unless NO_AUTO_GZIP_SCOPE_KEY exempts it.
    plain_bytes = b"compressible text payload line\n" * 120
    (tmp_path / "notes.txt").write_bytes(plain_bytes)
    zst_bytes = compress_zstd(plain_bytes)
    (tmp_path / "notes.txt.zst").write_bytes(zst_bytes)

    with _asgi_client(tmp_path) as client:
        for name, expected in (("notes.txt", plain_bytes), ("notes.txt.zst", zst_bytes)):
            for extra_headers in ({}, {"X-Forwarded-For": "203.0.113.10"}):
                resp = client.get(
                    "/raw",
                    params={"path": name, "raw": "1", "download": "1"},
                    headers={"Accept-Encoding": "gzip, deflate", **extra_headers},
                )
                assert resp.status_code == 200
                assert resp.headers.get("content-encoding") is None
                assert resp.headers["content-length"] == str(len(expected))
                assert resp.content == expected


def test_raw_identity_single_open_304_zero_opens_immutable_raster_and_download_etag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D1 & B6: Cold identity `/raw` opens codec once, 304 opens 0 times, versioned raster is immutable, download=1 alters ETag."""
    png_header = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    img = tmp_path / "photo.png.zst"
    img.write_bytes(compress_zstd(png_header))

    opens = 0
    real_open = ArtifactPath.open_binary

    def _counting_open(self: ArtifactPath, *args: Any, **kwargs: Any) -> Any:
        nonlocal opens
        opens += 1
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(ArtifactPath, "open_binary", _counting_open)

    with _asgi_client(tmp_path) as client:
        version = proc_browser._raw_version(img, img.stat())  # pyright: ignore[reportPrivateUsage]
        r1 = client.get(
            "/raw",
            params={"path": "photo.png.zst", "v": version},
            headers={"Accept-Encoding": "identity"},
        )
        assert r1.status_code == 200
        assert opens == 1
        assert r1.content == png_header
        assert r1.headers["content-length"] == str(len(png_header))
        assert "immutable" in r1.headers["cache-control"]
        etag = r1.headers["etag"]

        opens = 0
        r304 = client.get(
            "/raw",
            params={"path": "photo.png.zst", "v": version},
            headers={"Accept-Encoding": "identity", "If-None-Match": etag},
        )
        assert r304.status_code == 304
        assert opens == 0

        # B6: as_download changes ETag for `?raw=1` vs `?raw=1&download=1`.
        r_raw = client.get("/raw", params={"path": "photo.png.zst", "raw": "1"})
        r_dl = client.get("/raw", params={"path": "photo.png.zst", "raw": "1", "download": "1"})
        assert r_raw.status_code == 200 and r_dl.status_code == 200
        assert r_raw.headers["etag"] != r_dl.headers["etag"]


def test_raw_identity_same_size_same_mtime_corrupt_replacement_returns_400(
    tmp_path: Path,
) -> None:
    """E1: Atomic same-size/same-mtime replacement with corrupt compressed bytes returns 400."""
    target = tmp_path / "doc.txt.zst"
    valid = compress_zstd(b"original content\n" * 16)
    target.write_bytes(valid)
    os.utime(target, (1_700_000_000, 1_700_000_000))

    with _asgi_client(tmp_path) as client:
        ok = client.get(
            "/raw", params={"path": "doc.txt.zst"}, headers={"Accept-Encoding": "identity"}
        )
        assert ok.status_code == 200

        # Replace atomically with corrupt bytes of exact same size and mtime.
        corrupt_tmp = tmp_path / ".tmp_corrupt"
        corrupt_tmp.write_bytes(b"\xde\xad\xbe\xef" + b"\x00" * (len(valid) - 4))
        os.utime(corrupt_tmp, (1_700_000_000, 1_700_000_000))
        os.replace(corrupt_tmp, target)

        bad = client.get(
            "/raw", params={"path": "doc.txt.zst"}, headers={"Accept-Encoding": "identity"}
        )
        assert bad.status_code == 400


def test_attachment_disposition_sanitizes_control_bidi_separator_and_surrogate_names() -> None:
    """C4: `_attachment_disposition` neutralizes hostile filename characters."""
    for bad in (
        'evil"\r\nX-Injected: 1',
        "dir/sub\\file.txt",
        "bidi\u202etxt.exe",
        "ctrl\x85\x9fname.bin",
        "   ",
        ".",
        "..",
        "bad\udcffname.zst",
    ):
        header = _attachment_disposition(bad)
        assert header.startswith('attachment; filename="')
        assert "\r" not in header and "\n" not in header
        assert "\u202e" not in header
        assert "/" not in header and "\\" not in header
        # Must be encodable as strict latin-1 HTTP header value.
        header.encode("latin-1")


def test_accepts_encoding_handles_invalid_and_out_of_range_q_and_multi_headers(
    tmp_path: Path,
) -> None:
    """E6: Rejects non-finite/out-of-range q-values and joins repeated Accept-Encoding headers."""
    for bad_q in ("gzip;q=abc", "gzip;q=inf", "gzip;q=nan", "gzip;q=1.5", "gzip;q=-0.5"):
        assert _accepts_encoding(bad_q, "gzip") is False

    (tmp_path / "doc.txt.gz").write_bytes(gzip.compress(b"hello\n" * 32, mtime=0))
    with _asgi_client(tmp_path) as client:
        # Starlette / HTTP clients can emit repeated Accept-Encoding headers.
        resp = client.get(
            "/raw",
            params={"path": "doc.txt.gz"},
            headers=[("accept-encoding", "br"), ("accept-encoding", "gzip")],
        )
        assert resp.status_code == 200
        assert resp.headers.get("content-encoding") == "gzip"


def test_plain_raster_raw_1_304_keeps_equal_scriptless_csp(tmp_path: Path) -> None:
    """E8: `pic.png?raw=1` keeps identical scriptless CSP across 200 and 304."""
    (tmp_path / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    with _asgi_client(tmp_path) as client:
        r200 = client.get("/raw", params={"path": "pic.png", "raw": "1"})
        assert r200.status_code == 200
        csp200 = r200.headers["content-security-policy"]
        assert "allow-scripts" not in csp200

        r304 = client.get(
            "/raw",
            params={"path": "pic.png", "raw": "1"},
            headers={"If-None-Match": r200.headers["etag"]},
        )
        assert r304.status_code == 304
        assert r304.headers["content-security-policy"] == csp200
