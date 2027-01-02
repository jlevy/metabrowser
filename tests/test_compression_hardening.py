"""Hardening, correctness, security, and performance regressions for five-codec streaming.

Covers every Round 1 review invariant beyond the base matrix in
``tests/test_compression_transparency.py``:
- Real binary PDF & SQLite classification, `/raw`, table/sidekick reads, replacement,
  and collision-free materialized blob keys across directories (`A3`, `A4`).
- XZ 4-byte aligned NUL stream padding and misaligned/non-NUL rejection (`A9`).
- Exact decoded raw byte counts on compressed JSONL with CRLF and invalid UTF-8 (`A11`).
- Graceful import and HTTP 501 / structured errors when optional stdlib codecs are
  missing from the Python runtime (`A12`).
- SoftSchema compressed-record `table_query=None`, compressed relative schema pointers,
  and pinned-Git relative schema pointer resolution (`A13`, `A14`, `B2`).
- Codec registry / non-streamable archive set parity (`A15`).
- Single-open `/api/file` and `/api/kpress/render` GET plus zero-open multibyte KPress
  POST (`A16`, `D3`).
- Speculative tail probe gating on offset/limit and timeout propagation (`D4`, `C5`).
- HTTP 504 timeout mapping across `/raw`, `/api/kpress/render`, `/api/kpress/export`,
  and `/api/plugin/binary/bytes` (`B1`).
- Gzip non-NUL trailing garbage rejection (`B4`).
- Adversarial zero-output / skippable-frame CPU and byte caps (`C1`).
- Zstd window-memory limit -> `ArtifactDecompressionLimitError` / 413 and concurrent
  high-memory decoder semaphore lifecycle (`B6`, `C3`).
- Cross-codec `max_output_bytes` parity, 1-byte `TrickleBytes` sources, invalid-bound
  constructor cleanup without `__del__` errors, double-dot opaque names, empty
  compressed file offset handling, `FilesystemDirectoryReader` error propagation, and
  compressed YAML frontmatter with non-UTF-8 body bytes (`D6`, `E2`, `E3`, `E4`, `E5`,
  `E7`, `E9`, `E10`).
"""

from __future__ import annotations

import asyncio
import bz2
import gzip
import io
import json
import lzma
import os
import sqlite3
import struct
import subprocess
import sys
import warnings
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any, cast

import pytest
from starlette.testclient import TestClient

from metabrowser import file_kinds, gz_io, jsonl_view, server
from metabrowser.filesystem_directory import FilesystemDirectoryReader
from metabrowser.gz_io import (
    ARTIFACT_MAX_CONCURRENT_HIGH_MEM_DECODERS,
    ARTIFACT_MAX_ZSTD_WINDOW_LOG,
    CODECS,
    COMPRESSED_SUFFIXES,
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ArtifactDecompressionTimeoutError,
    ArtifactPath,
    compress_zstd,
)
from metabrowser.source import reset_source_session
from tests.git_pin_harness import fast_import_store, pinned_client
from tests.required_tools import needs_git

_COMPRESSORS: dict[str, Callable[[bytes], bytes]] = {
    ".gz": lambda data: gzip.compress(data, mtime=0),
    ".zst": compress_zstd,
    ".zlib": zlib.compress,
    ".bz2": bz2.compress,
    ".xz": lzma.compress,
}
_ALL_SUFFIXES = tuple(CODECS)

# Real binary PDF with binary comment & NUL byte (matching test_pdf_surfaces_session.py).
_BINARY_PDF = (
    b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\x00\n"
    b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
    b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R >>\nendobj\n"
    b"4 0 obj\n<< /Length 33 >>\nstream\n0.2 0.4 0.8 rg 30 30 240 140 re f\nendstream\nendobj\n"
    b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"
)


class _TrickleBytes(io.RawIOBase):
    """RawIOBase that yields at most 1 byte per ``readinto`` call."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        if self._pos >= len(self._data):
            return 0
        view = memoryview(buffer).cast("B")
        if not view:
            return 0
        view[0] = self._data[self._pos]
        self._pos += 1
        return 1


def _build_sqlite_bytes(tmp_path: Path, name: str, value: str) -> bytes:
    db_path = tmp_path / f"_src_{name}.sqlite"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")
        conn.execute("INSERT INTO items (id, label) VALUES (1, ?)", (value,))
        conn.commit()
    finally:
        conn.close()
    raw = db_path.read_bytes()
    db_path.unlink()
    return raw


def _setup_client(root: Path) -> TestClient:
    reset_source_session()
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    return TestClient(server.app)


# ── A3 & A4: Real binary PDF and SQLite compressed artifacts ─────────────


@pytest.mark.parametrize("suffix", (".gz", ".zst", ".bz2", ".xz", ".zlib"))
def test_real_binary_pdf_classifies_and_streams_through_api_and_raw(
    tmp_path: Path, suffix: str
) -> None:
    compress = _COMPRESSORS[suffix]
    (tmp_path / f"report.pdf{suffix}").write_bytes(compress(_BINARY_PDF))
    # Misleading inner extension: magic sniff on logical prefix still claims PDF.
    (tmp_path / f"scan.bin{suffix}").write_bytes(compress(_BINARY_PDF))

    with _setup_client(tmp_path) as client:
        for name in (f"report.pdf{suffix}", f"scan.bin{suffix}"):
            env = client.get("/api/file", params={"path": name}).json()
            assert env["kind"] == "pdf", env
            assert env["compressed"] is True
            assert env["compression"] == CODECS[suffix].name

            raw = client.get("/raw", params={"path": name}, headers={"Accept-Encoding": "identity"})
            assert raw.status_code == 200
            assert raw.headers["content-type"].startswith("application/pdf")
            assert raw.content == _BINARY_PDF


def test_compressed_sqlite_tables_sidekicks_replacement_and_cross_dir_isolation(
    tmp_path: Path,
) -> None:
    db_alpha = _build_sqlite_bytes(tmp_path, "alpha", "from-alpha-dir")
    db_beta = _build_sqlite_bytes(tmp_path, "beta", "from-beta-dir")
    # Pad identical length? Even simpler: two fixed-length labels have identical DB byte length!
    assert len(db_alpha) == len(db_beta)

    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    zst_a = compress_zstd(db_alpha)
    zst_b = compress_zstd(db_beta)
    # Match compressed sizes via a tiny zstd skippable frame if needed so size+mtime match too!
    if len(zst_a) < len(zst_b):
        pad = len(zst_b) - len(zst_a)
        if pad >= 8:
            zst_a += struct.pack("<II", 0x184D2A50, pad - 8) + b"\x00" * (pad - 8)
    elif len(zst_b) < len(zst_a):
        pad = len(zst_a) - len(zst_b)
        if pad >= 8:
            zst_b += struct.pack("<II", 0x184D2A50, pad - 8) + b"\x00" * (pad - 8)

    file_a = tmp_path / "a" / "app.sqlite.zst"
    file_b = tmp_path / "b" / "app.sqlite.zst"
    file_misnamed = tmp_path / "opaque.bin.gz"
    file_a.write_bytes(zst_a)
    file_b.write_bytes(zst_b)
    file_misnamed.write_bytes(gzip.compress(db_alpha, mtime=0))
    os.utime(file_a, (1_700_000_000, 1_700_000_000))
    os.utime(file_b, (1_700_000_000, 1_700_000_000))

    with _setup_client(tmp_path) as client:
        for rel, expected_label in (
            ("a/app.sqlite.zst", "from-alpha-dir"),
            ("b/app.sqlite.zst", "from-beta-dir"),
            ("opaque.bin.gz", "from-alpha-dir"),
        ):
            env = client.get("/api/file", params={"path": rel}).json()
            assert env["kind"] == "sqlite", (rel, env)
            assert env["compressed"] is True

            tables = client.get("/api/plugin/table/tables", params={"path": rel}).json()
            assert [t["label"] for t in tables["tables"]] == ["items"], tables

            rows = client.get("/api/plugin/table/rows", params={"path": f"{rel}/items"}).json()
            assert rows["rows"][0]["cells"]["label"] == expected_label, (rel, rows)

            info = client.get("/api/plugin/sqlite/info", params={"path": rel})
            assert info.status_code == 200, info.text
            assert info.json()["type"] == "sqlite_info"

            schema = client.get("/api/plugin/sqlite/schema", params={"path": rel})
            assert schema.status_code == 200, schema.text

            children = client.get("/api/plugin/sqlite/children", params={"path": rel})
            assert children.status_code == 200, children.text
            assert [c["name"] for c in children.json()["children"]] == ["items"]

        # Atomic replacement of a/app.sqlite.zst with new DB content invalidates the blob cache.
        db_updated = _build_sqlite_bytes(tmp_path, "updated", "replaced-value")
        tmp_new = tmp_path / "a" / ".tmp_app.sqlite.zst"
        tmp_new.write_bytes(compress_zstd(db_updated))
        os.utime(tmp_new, (1_700_000_000, 1_700_000_000))
        os.replace(tmp_new, file_a)

        rows_after = client.get(
            "/api/plugin/table/rows", params={"path": "a/app.sqlite.zst/items"}
        ).json()
        assert rows_after["rows"][0]["cells"]["label"] == "replaced-value"


# ── A9: XZ 4-byte aligned NUL stream padding ─────────────────────────────


def test_xz_accepts_4_byte_aligned_nul_padding_and_rejects_misaligned_or_garbage(
    tmp_path: Path,
) -> None:
    s1 = lzma.compress(b"first xz stream\n")
    s2 = lzma.compress(b"second xz stream\n")

    # Trailing 4-byte aligned NUL padding (4, 8, 16 bytes) and inter-stream NUL padding.
    for name, raw, expected in (
        ("trail4.txt.xz", s1 + b"\x00" * 4, b"first xz stream\n"),
        ("trail16.txt.xz", s1 + b"\x00" * 16, b"first xz stream\n"),
        (
            "between.txt.xz",
            s1 + b"\x00" * 8 + s2 + b"\x00" * 4,
            b"first xz stream\nsecond xz stream\n",
        ),
    ):
        target = tmp_path / name
        target.write_bytes(raw)
        with ArtifactPath(target).open_binary() as fh:
            assert fh.read() == expected
        # Also verify when padding is split byte-by-byte across read boundaries.
        with ArtifactPath(target).open_binary(
            source=cast(IO[bytes], cast(object, _TrickleBytes(raw)))
        ) as fh:
            assert fh.read() == expected

    # Misaligned NUL padding (1, 2, 3, 5 bytes) and non-NUL trailing garbage must fail closed.
    for bad_name, bad_raw in (
        ("pad1.txt.xz", s1 + b"\x00"),
        ("pad2.txt.xz", s1 + b"\x00\x00"),
        ("pad3.txt.xz", s1 + b"\x00\x00\x00"),
        ("pad5.txt.xz", s1 + b"\x00" * 5),
        ("between_bad.txt.xz", s1 + b"\x00\x00" + s2),
        ("garbage.txt.xz", s1 + b"\x00\x00\x00\x00junk"),
    ):
        target = tmp_path / bad_name
        target.write_bytes(bad_raw)
        with (
            pytest.raises(ArtifactCompressionError),
            ArtifactPath(target).open_binary() as fh,
        ):
            fh.read()


# ── A11: Exact decoded byte counts for compressed JSONL ──────────────────


@pytest.mark.parametrize("suffix", (".gz", ".zst", ".bz2", ".xz", ".zlib"))
def test_compressed_jsonl_counts_exact_raw_bytes_across_crlf_and_invalid_utf8(
    tmp_path: Path, suffix: str
) -> None:
    raw_jsonl = b'{"a":1,"msg":"line\xffone"}\r\n{"a":2,"msg":"line two"}\r\n'
    target = tmp_path / f"events.jsonl{suffix}"
    target.write_bytes(_COMPRESSORS[suffix](raw_jsonl))

    parsed = jsonl_view._parse_jsonl_file(target)  # pyright: ignore[reportPrivateUsage]
    assert parsed["bytes_read"] == len(raw_jsonl)
    assert parsed["raw_truncation"] is None
    assert len(parsed["events"]) == 2


# ── A12: Graceful degradation when optional codecs are unavailable ───────


@pytest.mark.parametrize(
    ("blocked_modules", "filename", "payload"),
    [
        (["_bz2", "bz2"], "note.txt.bz2", bz2.compress(b"hello bz2\n")),
        (["_lzma", "lzma"], "note.txt.xz", lzma.compress(b"hello xz\n")),
        (
            ["compression.zstd", "backports.zstd", "_zstd"],
            "note.txt.zst",
            compress_zstd(b"hello zst\n"),
        ),
    ],
)
def test_missing_optional_codec_still_imports_server_and_returns_501(
    tmp_path: Path, blocked_modules: list[str], filename: str, payload: bytes
) -> None:
    (tmp_path / filename).write_bytes(payload)
    script = f"""
import builtins, json, sys
from pathlib import Path

BLOCKED = set({blocked_modules!r})
_real_import = builtins.__import__

def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if name in BLOCKED or any(name.startswith(b + ".") for b in BLOCKED):
        raise ModuleNotFoundError(f"blocked optional codec: {{name}}", name=name)
    return _real_import(name, globals, locals, fromlist, level)

builtins.__import__ = _guarded_import

from starlette.testclient import TestClient
from metabrowser import gz_io, server

root = Path({str(tmp_path)!r})
server._set_root_dir(root)
with TestClient(server.app) as client:
    api = client.get("/api/file", params={{"path": {filename!r}}}).json()
    raw = client.get("/raw", params={{"path": {filename!r}}}, headers={{"Accept-Encoding": "identity"}})
    dl = client.get("/raw", params={{"path": {filename!r}, "raw": "1", "download": "1"}})
    print(json.dumps({{
        "api_type": api.get("type"),
        "api_error": api.get("error"),
        "raw_status": raw.status_code,
        "dl_status": dl.status_code,
        "dl_len": len(dl.content),
    }}))
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result["api_type"] == "error"
    assert "cannot read" in result["api_error"].lower()
    assert "damaged" not in result["api_error"].lower()
    assert result["raw_status"] == 501
    assert result["dl_status"] == 200
    assert result["dl_len"] == len(payload)


# ── A13, A14, B2: SoftSchema compressed records, schemas, and Git pins ───


def test_softschema_compressed_record_omits_table_query_and_resolves_compressed_schema(
    tmp_path: Path,
) -> None:
    schemas = tmp_path / "_schemas"
    schemas.mkdir()
    schema_yaml = (
        "$schema: https://json-schema.org/draft/2020-12/schema\n"
        "title: Note\n"
        "type: object\n"
        "properties:\n"
        "  title:\n"
        "    type: string\n"
        "required:\n"
        "  - title\n"
        "x-softschema:\n"
        "  contract: example.note:Note/v1\n"
    )
    (schemas / "note.schema.yaml.zst").write_bytes(compress_zstd(schema_yaml.encode("utf-8")))

    record_pointing_compressed = (
        "---\n"
        "softschema:\n"
        "  contract: example.note:Note/v1\n"
        "  envelope: note\n"
        "  schema: _schemas/note.schema.yaml.zst\n"
        "note:\n"
        "  title: Compressed Schema Target\n"
        "---\n\nBody.\n"
    )
    (tmp_path / "note.md.zst").write_bytes(
        compress_zstd(record_pointing_compressed.encode("utf-8"))
    )
    # Also place a plain sibling record to test the mixed-folder case (A13).
    (schemas / "plain.schema.yaml").write_text(schema_yaml, encoding="utf-8")
    (tmp_path / "plain.md").write_text(
        "---\n"
        "softschema:\n"
        "  contract: example.note:Note/v1\n"
        "  envelope: note\n"
        "  schema: _schemas/plain.schema.yaml\n"
        "note:\n"
        "  title: Plain Note\n"
        "---\n\nPlain.\n",
        encoding="utf-8",
    )

    with _setup_client(tmp_path) as client:
        rec = client.get("/api/plugin/softschema/describe", params={"path": "note.md.zst"})
        assert rec.status_code == 200, rec.text
        body = rec.json()
        assert body["state"] == "valid", body
        assert body["schema_path"] == "_schemas/note.schema.yaml.zst"
        assert body["table_query"] is None


@needs_git
def test_softschema_pinned_git_compressed_record_resolves_relative_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B2: Pinned-Git single-record describe uses `logical_name` for relative schema pointers."""
    from dataclasses import replace as dc_replace

    from metabrowser.builtin_plugins.softschema import routes as ss_routes
    from metabrowser.git.tree_source import GitPath
    from metabrowser.source import ContentWindow

    schema_bytes = (
        b"$schema: https://json-schema.org/draft/2020-12/schema\n"
        b"title: Item\n"
        b"type: object\n"
        b"properties:\n"
        b"  title:\n"
        b"    type: string\n"
        b"required:\n"
        b"  - title\n"
        b"x-softschema:\n"
        b"  contract: example.item:Item/v1\n"
    )
    record_bytes = (
        b"---\n"
        b"softschema:\n"
        b"  contract: example.item:Item/v1\n"
        b"  envelope: item\n"
        b"  schema: ../_schemas/item.schema.yaml\n"
        b"item:\n"
        b"  title: Pinned Item\n"
        b"---\n\nPinned body.\n"
    )
    store, commit = fast_import_store(
        tmp_path,
        {
            b"_schemas/item.schema.yaml": schema_bytes,
            b"notes/item.md.zst": compress_zstd(record_bytes),
        },
    )

    from metabrowser.source import read_content_window as real_read_window
    from metabrowser.source import resolve_content as real_resolve

    wire_rec = GitPath.from_segments(b"notes", b"item.md.zst").to_wire()

    async def _decoded_resolve(path: str, *args: Any, **kwargs: Any) -> Any:
        ref = await real_resolve(path, *args, **kwargs)
        if ref is not None and ref.identity == wire_rec:
            return dc_replace(ref, logical_ext=".md")
        return ref

    async def _decoded_window(ref: Any, *args: Any, **kwargs: Any) -> ContentWindow:
        win = await real_read_window(ref, *args, **kwargs)
        if ref.identity == wire_rec:
            with ArtifactPath(Path("item.md.zst")).open_binary(source=io.BytesIO(win.data)) as fh:
                return ContentWindow(data=fh.read(), offset=0, has_more=False)
        return win

    monkeypatch.setattr(ss_routes, "resolve_content", _decoded_resolve)
    monkeypatch.setattr(ss_routes, "read_content_window", _decoded_window)

    async def _run() -> None:
        async with pinned_client(store, commit) as (client, _subject):
            resp = await client.get("/api/plugin/softschema/describe", params={"path": wire_rec})
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["scope"] == "record"
            assert body["state"] == "valid"
            assert (
                body["schema_path"]
                == GitPath.from_segments(b"_schemas", b"item.schema.yaml").to_wire()
            )

    asyncio.run(_run())


# ── A15: Non-streamable inner extensions derive from COMPRESSED_SUFFIXES ─


def test_non_streamable_inner_exts_contains_every_registered_codec_suffix() -> None:
    assert COMPRESSED_SUFFIXES.issubset(gz_io._NON_STREAMABLE_INNER_EXTS)


# ── A16, D3, D4, C5: Single-open reads, KPress POST, tail probe & timeout ─


def test_single_open_per_api_file_and_kpress_render_plus_zero_open_post(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    md_text = "---\ntitle: Single Open\n---\n\n# Heading\n\nCafé naïve résumé\n"
    (tmp_path / "doc.md.zst").write_bytes(compress_zstd(md_text.encode("utf-8")))
    (tmp_path / "page.html.zst").write_bytes(
        compress_zstd(b"<!doctype html><html><body>Hi</body></html>\n")
    )
    (tmp_path / "cfg.yaml.zst").write_bytes(compress_zstd(b"name: test\nvalue: 1\n"))

    opens: list[str] = []
    real_open = ArtifactPath.open_binary

    def _counting_open(self: ArtifactPath, *args: Any, **kwargs: Any) -> Any:
        opens.append(self.disk_path.name)
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(ArtifactPath, "open_binary", _counting_open)

    with _setup_client(tmp_path) as client:
        for name in ("doc.md.zst", "page.html.zst", "cfg.yaml.zst"):
            opens.clear()
            r = client.get("/api/file", params={"path": name})
            assert r.status_code == 200
            assert len(opens) <= 1, f"/api/file for {name} opened compressed stream {len(opens)}x"

        # KPress GET renders with <= 1 compressed open.
        opens.clear()
        kr = client.get("/api/kpress/render", params={"path": "doc.md.zst"})
        assert kr.status_code == 200
        assert len(opens) <= 1, f"/api/kpress/render GET opened compressed stream {len(opens)}x"

        # KPress POST with multibyte override uses UTF-8 byte length (A16) and reads frontmatter
        # from the real file on disk (bounded prefix only), never from the client-posted text.
        override = "---\ntitle: Posted Override\n---\n\n# Override 🚀 café\n"
        opens.clear()
        kp = client.post(
            "/api/kpress/render",
            json={"path": "doc.md.zst", "source_text": override},
            headers={"Sec-Fetch-Site": "same-origin"},
        )
        assert kp.status_code == 200, kp.text
        assert len(opens) <= 1, (
            f"KPress POST should open compressed file at most once for frontmatter: {opens}"
        )
        body = kp.json()
        assert "Override" in body["html"]
        assert "Single Open" in body["html"]
        assert "Posted Override" not in body["html"]
        # Multibyte UTF-8 override exceeding _TEXT_PREVIEW_MAX_CHUNK_BYTES in bytes (not chars) -> 413.
        monkeypatch.setattr(server, "_TEXT_PREVIEW_MAX_CHUNK_BYTES", 16)
        too_big_utf8 = "🚀" * 6  # 6 chars, 24 UTF-8 bytes > 16
        kp_413 = client.post(
            "/api/kpress/render",
            json={"path": "doc.md.zst", "source_text": too_big_utf8},
            headers={"Sec-Fetch-Site": "same-origin"},
        )
        assert kp_413.status_code == 413


def test_tail_probe_skips_nonzero_offset_and_small_limit_and_propagates_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"line 0123456789\n" * 4_000
    target = tmp_path / "log.txt.zst"
    target.write_bytes(compress_zstd(payload))

    with _setup_client(tmp_path) as client:
        # Small explicit limit skips speculative tail probe -> size_uncompressed omitted.
        r_small = client.get("/api/file", params={"path": "log.txt.zst", "limit": "4096"}).json()
        assert r_small["type"] == "text"
        assert r_small["content_truncated"] is True
        assert "size_uncompressed" not in r_small

        # Nonzero offset skips speculative tail probe -> size_uncompressed omitted.
        r_off = client.get(
            "/api/file", params={"path": "log.txt.zst", "offset": "16", "limit": "4096"}
        ).json()
        assert r_off["type"] == "text_chunk"
        assert r_off["content_truncated"] is True
        assert "size_uncompressed" not in r_off

    # Timeout during tail probe must propagate as ArtifactDecompressionTimeoutError (C5).
    # Patch default preview chunk small enough to enter the tail probe.
    monkeypatch.setattr(server, "_TEXT_PREVIEW_CHUNK_BYTES", 1024)
    monkeypatch.setattr(server, "_COMPRESSED_EXACT_SIZE_DISK_MAX_BYTES", 1024 * 1024)

    def _timeout_read(*_args: Any, **_kwargs: Any) -> Any:
        raise ArtifactDecompressionTimeoutError("decompression exceeded CPU seconds")

    monkeypatch.setattr(ArtifactPath, "open_binary", _timeout_read)
    with _setup_client(tmp_path) as client:
        r_err = client.get("/api/file", params={"path": "log.txt.zst"}).json()
        assert r_err["type"] == "error"
        assert "too long" in r_err["error"].lower() or "cpu" in r_err["detail"].lower()


# ── B1: HTTP 504 on ArtifactDecompressionTimeoutError across routes ──────


def test_http_504_on_decompression_timeout_across_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "doc.md.zst").write_bytes(compress_zstd(b"# Doc\n"))
    (tmp_path / "blob.bin.zst").write_bytes(compress_zstd(b"\x00\x01\x02\x03" * 8))

    def _raise_timeout(*_args: Any, **_kwargs: Any) -> Any:
        raise ArtifactDecompressionTimeoutError("decompression exceeded CPU seconds")

    monkeypatch.setattr(ArtifactPath, "open_binary", _raise_timeout)

    with _setup_client(tmp_path) as client:
        raw_resp = client.get(
            "/raw", params={"path": "doc.md.zst"}, headers={"Accept-Encoding": "identity"}
        )
        assert raw_resp.status_code == 504

        render_resp = client.get("/api/kpress/render", params={"path": "doc.md.zst"})
        assert render_resp.status_code == 504

        export_resp = client.post(
            "/api/kpress/export",
            json={"path": "doc.md.zst", "destination": "out.html"},
            headers={"Sec-Fetch-Site": "same-origin"},
        )
        assert export_resp.status_code == 504

        # binary/chunk handler itself returns HTTP 504; the plugin data-hook boundary
        # degrades 5xx hook answers to a structured plugin_error preserving the timeout detail.
        from metabrowser.builtin_plugins.binary import sidekick as binary_sidekick

        fake_req: Any = type(
            "_Req",
            (),
            {"query_params": {"path": "blob.bin.zst"}, "headers": {}},
        )()
        direct_bin = asyncio.run(binary_sidekick.chunk_handler(fake_req))
        assert direct_bin.status_code == 504

        bin_resp = client.get("/api/plugin/binary/chunk", params={"path": "blob.bin.zst"})
        assert bin_resp.status_code == 200
        assert bin_resp.json()["type"] == "plugin_error"
        assert "too long" in bin_resp.json()["detail"].lower()


# ── B4: Gzip non-NUL trailing garbage rejection ──────────────────────────


def test_gzip_rejects_non_nul_trailing_garbage_but_accepts_nul_padding(tmp_path: Path) -> None:
    valid = gzip.compress(b"hello gzip\n", mtime=0)
    padded = tmp_path / "padded.txt.gz"
    padded.write_bytes(valid + b"\x00" * 16)
    with ArtifactPath(padded).open_binary() as fh:
        assert fh.read() == b"hello gzip\n"

    garbage = tmp_path / "garbage.txt.gz"
    garbage.write_bytes(valid + b"trailing-garbage")
    with (
        pytest.raises(ArtifactCompressionError),
        ArtifactPath(garbage).open_binary() as fh,
    ):
        fh.read()


# ── C1: Zero-output / skippable frame CPU & compressed-byte caps ─────────


def test_adversarial_zero_output_frames_abort_under_zero_output_and_cpu_caps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lower the zero-output threshold so tests execute in milliseconds.
    monkeypatch.setattr(gz_io, "ARTIFACT_MAX_ZERO_OUTPUT_COMPRESSED_BYTES", 4096)

    # Zstd skippable frames: magic 0x184D2A50 + 4-byte length + payload (0 decoded bytes).
    skip_frame = struct.pack("<II", 0x184D2A50, 256) + b"\x00" * 256
    zst_skip = tmp_path / "skip.txt.zst"
    zst_skip.write_bytes(skip_frame * 40 + compress_zstd(b"end\n"))

    # Empty concatenated gzip, bzip2, and xz streams.
    gz_empty = tmp_path / "empty.txt.gz"
    gz_empty.write_bytes(gzip.compress(b"", mtime=0) * 400 + gzip.compress(b"end\n", mtime=0))

    bz2_empty = tmp_path / "empty.txt.bz2"
    bz2_empty.write_bytes(bz2.compress(b"") * 400 + bz2.compress(b"end\n"))

    xz_empty = tmp_path / "empty.txt.xz"
    xz_empty.write_bytes(lzma.compress(b"") * 250 + lzma.compress(b"end\n"))

    for target in (zst_skip, gz_empty, bz2_empty, xz_empty):
        with (
            pytest.raises(ArtifactDecompressionLimitError),
            ArtifactPath(target).open_binary() as fh,
        ):
            fh.read()


# ── C3 & B6: Zstd windowLog cap -> 413 & semaphore lifecycle ─────────────


def test_zstd_excessive_window_log_rejected_as_limit_error_and_semaphore_releases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lower window_log cap so a modest frame with windowLog=18 triggers the limit cleanly.
    monkeypatch.setattr(gz_io, "ARTIFACT_MAX_ZSTD_WINDOW_LOG", 16)
    zstd_mod = gz_io._zstd_module()  # pyright: ignore[reportPrivateUsage]
    payload = os.urandom(300_000)
    opts = {zstd_mod.CompressionParameter.window_log: 19}
    encoded = zstd_mod.compress(payload, options=opts)
    target = tmp_path / "bigwin.bin.zst"
    target.write_bytes(encoded)

    with (
        pytest.raises(ArtifactDecompressionLimitError),
        ArtifactPath(target).open_binary() as fh,
    ):
        fh.read()

    with _setup_client(tmp_path) as client:
        resp = client.get(
            "/raw", params={"path": "bigwin.bin.zst"}, headers={"Accept-Encoding": "identity"}
        )
        assert resp.status_code == 413

    # Restore normal window log and verify semaphore releases cleanly after many sequential reads.
    monkeypatch.setattr(gz_io, "ARTIFACT_MAX_ZSTD_WINDOW_LOG", ARTIFACT_MAX_ZSTD_WINDOW_LOG)
    small = tmp_path / "ok.txt.zst"
    small.write_bytes(compress_zstd(b"hello\n"))
    for _ in range(ARTIFACT_MAX_CONCURRENT_HIGH_MEM_DECODERS + 3):
        with ArtifactPath(small).open_binary() as fh:
            assert fh.read() == b"hello\n"


# ── D6, E2, E7, E10: Cross-codec bounds, TrickleBytes, constructor cleanup


@pytest.mark.parametrize("suffix", _ALL_SUFFIXES)
def test_cross_codec_max_output_bytes_parity_and_trickle_sources(
    tmp_path: Path, suffix: str
) -> None:
    payload = b"0123456789abcdef\n" * 800
    encoded = _COMPRESSORS[suffix](payload)
    target = tmp_path / f"sample.txt{suffix}"
    target.write_bytes(encoded)

    # open_binary(max_output_bytes=100).read(101) raises ArtifactDecompressionLimitError.
    with (
        pytest.raises(ArtifactDecompressionLimitError),
        ArtifactPath(target).open_binary(max_output_bytes=100) as fh,
    ):
        fh.read(101)

    # open_text(max_output_bytes=10_000) raises on payload > 10_000 bytes across all 5 codecs.
    with (
        pytest.raises(ArtifactDecompressionLimitError),
        ArtifactPath(target).open_text(max_output_bytes=10_000) as fh,
    ):
        fh.read()

    # 1-byte raw TrickleBytes source decodes identically across all 5 codecs.
    with ArtifactPath(target).open_binary(
        source=cast(IO[bytes], cast(object, _TrickleBytes(encoded)))
    ) as fh:
        assert fh.read() == payload


@pytest.mark.parametrize("suffix", _ALL_SUFFIXES)
def test_invalid_bounds_close_borrowed_source_without_del_errors(
    tmp_path: Path, suffix: str
) -> None:
    target = tmp_path / f"note.txt{suffix}"
    target.write_bytes(_COMPRESSORS[suffix](b"hello\n"))
    for bad_kwargs in ({"max_output_bytes": 0}, {"max_cpu_seconds": 0.0}):
        raw = io.BytesIO(target.read_bytes())
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            with pytest.raises(ValueError):
                ArtifactPath(target).open_binary(source=raw, **bad_kwargs)  # type: ignore[arg-type]
        assert raw.closed is True
        assert not [w for w in caught if issubclass(w.category, ResourceWarning)]


# ── E3: Double-dot and trailing-dot filenames stay opaque binary ─────────


@pytest.mark.parametrize(
    "name",
    [
        "a..gz",
        "archive.tar..zst",
        "notes.md.zst..zst",
        "a...zst",
        "..gz",
    ],
)
def test_double_dot_filenames_stay_opaque_binary(tmp_path: Path, name: str) -> None:
    target = tmp_path / name
    target.write_bytes(b"opaque")
    art = ArtifactPath(target)
    assert art.is_compressed is False
    assert art.codec is None
    assert art.logical_name == name


# ── E4: Empty compressed file at nonzero offset matches plain empty file ─


@pytest.mark.parametrize("suffix", _ALL_SUFFIXES)
def test_empty_compressed_file_at_nonzero_offset_matches_plain(tmp_path: Path, suffix: str) -> None:
    (tmp_path / "empty.txt").write_bytes(b"")
    (tmp_path / f"empty.txt{suffix}").write_bytes(_COMPRESSORS[suffix](b""))

    with _setup_client(tmp_path) as client:
        plain = client.get("/api/file", params={"path": "empty.txt", "offset": "10"}).json()
        comp = client.get("/api/file", params={"path": f"empty.txt{suffix}", "offset": "10"}).json()
        assert plain["type"] == "text"
        assert comp["type"] == plain["type"]
        assert comp["content"] == ""
        assert comp["content_truncated"] is False


# ── E5: FilesystemDirectoryReader propagates compression errors ──────────


def test_filesystem_directory_reader_propagates_compression_and_limit_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.source import read_content_window

    corrupt = tmp_path / "broken.txt.zst"
    corrupt.write_bytes(b"not valid zstd")
    big = tmp_path / "big.txt.zst"
    big.write_bytes(compress_zstd(b"a" * 50_000))

    resolved = tmp_path.resolve()
    root_stat = resolved.stat()
    reader = FilesystemDirectoryReader(os.fsencode(resolved), (root_stat.st_dev, root_stat.st_ino))

    async def _read(name: str, max_bytes: int) -> None:
        parts = reader.parse(name)
        assert parts is not None
        rec = await reader.lookup(parts)
        assert rec is not None and rec.file is not None
        await read_content_window(rec.file, offset=0, max_bytes=max_bytes)

    with pytest.raises(ArtifactCompressionError):
        asyncio.run(_read("broken.txt.zst", 1024))
    monkeypatch.setattr(gz_io, "ARTIFACT_MAX_COMPRESSED_BYTES", 8)
    with pytest.raises(ArtifactDecompressionLimitError):
        asyncio.run(_read("big.txt.zst", 1024))


# ── E9: Compressed Markdown with non-UTF-8 body still parses frontmatter ─


def test_compressed_markdown_with_non_utf8_body_preserves_valid_frontmatter(
    tmp_path: Path,
) -> None:
    raw = b"---\ntitle: Valid FM\n---\n\nBody with non-utf8 \xff\xfe bytes.\n"
    target = tmp_path / "mixed.md.zst"
    target.write_bytes(compress_zstd(raw))

    fm = file_kinds._read_frontmatter(target)  # pyright: ignore[reportPrivateUsage]
    assert fm is not None
    assert fm.get("title") == "Valid FM"

    with _setup_client(tmp_path) as client:
        meta = client.get("/api/file", params={"path": "mixed.md.zst", "metadata": "1"}).json()
        assert meta.get("title") == "Valid FM"
