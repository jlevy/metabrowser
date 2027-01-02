"""Parameterized five-codec transparency, safety, and boundary tests.

Covers every registered single-file codec in :data:`metabrowser.gz_io.CODECS`
(``.gz``, ``.zst``, ``.zlib``, ``.bz2``, ``.xz``) across stream bounds,
malformed streams, container-archive exclusions, multi-viewer ``/api/file``
parity, non-eager large previews, ``/raw`` passthrough + ``?raw=1``,
``TableHandle._local_path`` safety, single-file SoftSchema, and ``JsonlReader``.
"""

from __future__ import annotations

import asyncio
import bz2
import gzip
import json
import lzma
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from starlette.responses import FileResponse, StreamingResponse
from starlette.testclient import TestClient

from metabrowser import gz_io, server, table_source
from metabrowser.builtin_plugins.agents.readers import JsonlReader
from metabrowser.file_extensions import syntax_language_for_path
from metabrowser.gz_io import (
    CODECS,
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ArtifactDecompressionTimeoutError,
    ArtifactPath,
    compress_zstd,
)
from metabrowser.source import resolve_content

_COMPRESSORS: dict[str, Callable[[bytes], bytes]] = {
    ".gz": lambda data: gzip.compress(data, mtime=0),
    ".zst": compress_zstd,
    ".zlib": zlib.compress,
    ".bz2": bz2.compress,
    ".xz": lzma.compress,
}

_ALL_SUFFIXES = tuple(CODECS)
_MULTI_STREAM_SUFFIXES = (".gz", ".zst", ".bz2", ".xz")

_VOLATILE_FIELDS = {
    "path",
    "size",
    "mtime",
    "mtime_hash",
    "size_uncompressed",
    "logical_ext",
    "compressed",
    "compression",
}


class _Params:
    def __init__(self, data: dict[str, str]) -> None:
        self._data = data

    def get(self, key: str, default: str = "") -> str:
        return self._data.get(key, default)


class _Headers:
    def __init__(self, data: dict[str, str] | None = None) -> None:
        self._data = {k.lower(): v for k, v in (data or {}).items()}

    def get(self, key: str, default: str = "") -> str:
        return self._data.get(key.lower(), default)


class _Request:
    def __init__(
        self,
        path: str,
        *,
        accept_encoding: str = "",
        extra_params: dict[str, str] | None = None,
    ) -> None:
        self.query_params = _Params({"path": path, **(extra_params or {})})
        self.path_params: dict[str, str] = {}
        self.headers = _Headers({"accept-encoding": accept_encoding})
        self.app: object | None = None


def _json_body(response: Any) -> dict[str, Any]:
    return json.loads(bytes(response.body).decode())


def _strip_volatile(envelope: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in envelope.items() if k not in _VOLATILE_FIELDS}


def _drain_stream(response: StreamingResponse) -> bytes:
    chunks: list[bytes] = []

    async def _run() -> None:
        async for chunk in response.body_iterator:
            assert isinstance(chunk, (bytes, bytearray, memoryview))
            chunks.append(bytes(chunk))

    asyncio.run(_run())
    return b"".join(chunks)


def test_every_registered_codec_is_covered_by_matrix() -> None:
    assert set(_COMPRESSORS) == set(CODECS)


@pytest.mark.parametrize("suffix", _ALL_SUFFIXES)
def test_codec_round_trip_identity_and_exact_output_bound(tmp_path: Path, suffix: str) -> None:
    codec = CODECS[suffix]
    payload = "alpha\nβeta\nline three\n".encode()
    source = tmp_path / f"notes.txt{suffix}"
    source.write_bytes(_COMPRESSORS[suffix](payload))

    artifact = ArtifactPath(source)
    assert artifact.is_compressed is True
    assert artifact.codec == codec
    assert artifact.compression == codec.name
    assert artifact.logical_name == "notes.txt"
    assert artifact.logical_ext == ".txt"
    assert artifact.logical_size == len(payload)
    if codec.http_encoding is not None:
        assert artifact.passthrough_headers() == {
            "Content-Encoding": codec.http_encoding,
            "Vary": "Accept-Encoding",
        }
    else:
        assert artifact.passthrough_headers() == {}

    # Exact output ceiling must succeed; one byte below must fail closed with 413.
    with artifact.open_binary(max_output_bytes=len(payload)) as stream:
        assert stream.read() == payload
    with artifact.open_text(errors="strict") as text_stream:
        assert text_stream.read() == payload.decode()
    with (
        pytest.raises(ArtifactDecompressionLimitError, match="decompressed content"),
        artifact.open_binary(max_output_bytes=len(payload) - 1) as stream,
    ):
        stream.read()


@pytest.mark.parametrize("suffix", _MULTI_STREAM_SUFFIXES)
def test_multi_stream_codecs_read_concatenated_frames(tmp_path: Path, suffix: str) -> None:
    first = b"frame one\n"
    second = b"frame two\n"
    compress = _COMPRESSORS[suffix]
    source = tmp_path / f"concat.txt{suffix}"
    source.write_bytes(compress(first) + compress(second))

    artifact = ArtifactPath(source)
    assert artifact.logical_size == len(first) + len(second)
    with artifact.open_binary() as stream:
        assert stream.read() == first + second


@pytest.mark.parametrize("suffix", _ALL_SUFFIXES)
def test_codec_enforces_input_output_and_cpu_bounds(
    tmp_path: Path, suffix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    compress = _COMPRESSORS[suffix]
    bomb = tmp_path / f"bomb.txt{suffix}"
    bomb.write_bytes(compress(b"x" * 20_000))

    with (
        pytest.raises(ArtifactDecompressionLimitError, match="decompressed content"),
        ArtifactPath(bomb).open_binary(max_output_bytes=128) as stream,
    ):
        stream.read()

    big_input = tmp_path / f"big.txt{suffix}"
    big_input.write_bytes(compress(bytes(range(256)) * 16))
    with pytest.raises(ArtifactDecompressionLimitError, match="compressed content"):
        ArtifactPath(big_input).open_binary(max_compressed_bytes=8)

    slow = tmp_path / f"slow.txt{suffix}"
    slow.write_bytes(compress(b"hello world\n" * 64))
    ticks = iter((1.0, 2.5))
    monkeypatch.setattr(gz_io.time, "thread_time", lambda: next(ticks))
    with (
        pytest.raises(ArtifactDecompressionTimeoutError, match="CPU seconds"),
        ArtifactPath(slow).open_binary(max_cpu_seconds=0.5) as stream,
    ):
        stream.read(16)


@pytest.mark.parametrize("suffix", _ALL_SUFFIXES)
def test_codec_rejects_corrupt_truncated_and_trailing_streams(tmp_path: Path, suffix: str) -> None:
    valid = _COMPRESSORS[suffix](b"payload line\n" * 16)
    cases: dict[str, bytes] = {
        f"corrupt.txt{suffix}": b"not a valid compressed stream at all",
        f"truncated.txt{suffix}": valid[:-4],
    }
    if suffix != ".gz":
        # Gzip permits trailing NUL padding in standard members; non-gzip codecs fail closed
        # on empty streams and non-stream trailing garbage.
        cases[f"empty.txt{suffix}"] = b""
        cases[f"trailing.txt{suffix}"] = valid + b"unexpected trailing bytes"

    for name, raw in cases.items():
        source = tmp_path / name
        source.write_bytes(raw)
        with (
            pytest.raises(ArtifactCompressionError),
            ArtifactPath(source).open_binary() as stream,
        ):
            stream.read()


@pytest.mark.parametrize(
    "name",
    [
        "release.tar.gz",
        "release.tar.zst",
        "release.tar.bz2",
        "release.tar.xz",
        "release.tar.zlib",
        "ARCHIVE.TAR.ZST",
        "bundle.zip.gz",
        "app.jar.zst",
        "book.epub.xz",
        "blob.gz",
        "blob.zst",
        "blob.bz2",
        "blob.xz",
        "blob.zlib",
        "notes.md.zst.zst",
        "notes.md.gz.zst",
        "notes.md.bz2.xz",
        "notes.md.lz4.gz",
    ],
)
def test_container_archives_bare_files_and_double_compression_stay_opaque(
    tmp_path: Path, name: str
) -> None:
    target = tmp_path / name
    # Deliberately invalid bytes for every codec: api_file must NOT try to decompress.
    target.write_bytes(b"\x00\x01\x02\x03opaque archive bytes")
    artifact = ArtifactPath(target)

    assert artifact.is_compressed is False
    assert artifact.codec is None
    assert artifact.compression is None
    assert artifact.logical_name == name

    server._set_root_dir(tmp_path)
    body = _json_body(
        asyncio.run(server.api_file(_Request(name)))  # pyright: ignore[reportArgumentType]
    )
    assert body["type"] == "binary"
    assert body["kind"] == "binary"
    assert "compressed" not in body
    assert "compression" not in body


@pytest.mark.parametrize(
    ("name", "expected_lang"),
    [
        ("Makefile.zst", "makefile"),
        ("Gemfile.gz", "ruby"),
        ("Rakefile.bz2", "ruby"),
        ("script.py.xz", "python"),
        ("config.yaml.zst", "yaml"),
    ],
)
def test_extensionless_source_basenames_and_syntax_languages_unwrap(
    tmp_path: Path, name: str, expected_lang: str
) -> None:
    path = tmp_path / name
    artifact = ArtifactPath(path)
    assert artifact.is_compressed is True
    assert syntax_language_for_path(name) == expected_lang


@pytest.mark.parametrize("suffix", _ALL_SUFFIXES)
@pytest.mark.parametrize(
    ("filename", "payload", "expected_kind"),
    [
        ("doc.md", b"---\ntitle: Hello\n---\n\n# Heading\n\nBody.\n", "markdown"),
        ("data.json", b'{"name": "metabrowser", "count": 5}\n', "structured"),
        ("config.yaml", b"name: metabrowser\nitems:\n  - one\n  - two\n", "structured"),
        ("table.csv", b"id,name\n1,ada\n2,bob\n", "delimited"),
        (
            "events.jsonl",
            b'{"type":"result","subtype":"success","is_error":false}\n',
            "unknown-jsonl",
        ),
        (
            "change.patch",
            b"--- a/a.txt\n+++ b/a.txt\n@@ -1 +1 @@\n-old\n+new\n",
            "diff",
        ),
        ("page.html", b"<!doctype html><html><body><h1>Hi</h1></body></html>\n", "html"),
        ("flow.mmd", b"flowchart LR\n  A --> B\n", "mermaid"),
        (
            "icon.svg",
            b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"></svg>\n',
            "image",
        ),
        ("report.pdf", b"%PDF-1.4\n%fake-pdf\n", "pdf"),
    ],
)
def test_api_file_equivalence_across_all_codecs_and_viewers(
    tmp_path: Path,
    suffix: str,
    filename: str,
    payload: bytes,
    expected_kind: str,
) -> None:
    plain = tmp_path / filename
    plain.write_bytes(payload)
    compressed_name = f"{filename}{suffix}"
    compressed = tmp_path / compressed_name
    compressed.write_bytes(_COMPRESSORS[suffix](payload))
    server._set_root_dir(tmp_path)

    plain_env = _json_body(
        asyncio.run(server.api_file(_Request(filename)))  # pyright: ignore[reportArgumentType]
    )
    comp_env = _json_body(
        asyncio.run(server.api_file(_Request(compressed_name)))  # pyright: ignore[reportArgumentType]
    )

    assert plain_env["kind"] == expected_kind
    assert comp_env["kind"] == expected_kind
    assert _strip_volatile(comp_env) == _strip_volatile(plain_env)
    assert comp_env["compressed"] is True
    assert comp_env["compression"] == CODECS[suffix].name
    assert comp_env["logical_ext"] == Path(filename).suffix


@pytest.mark.parametrize("suffix", _ALL_SUFFIXES)
def test_raw_identity_passthrough_and_raw_download_across_codecs(
    tmp_path: Path, suffix: str
) -> None:
    codec = CODECS[suffix]
    payload = b"hello compressed world\n" * 64
    encoded = _COMPRESSORS[suffix](payload)
    name = f"notes.txt{suffix}"
    target = tmp_path / name
    target.write_bytes(encoded)
    server._set_root_dir(tmp_path)

    # Identity decompression always returns the exact logical bytes.
    identity = asyncio.run(
        server.raw_file(_Request(name, accept_encoding="identity"))  # pyright: ignore[reportArgumentType]
    )
    assert isinstance(identity, StreamingResponse)
    assert _drain_stream(identity) == payload

    # ?raw=1&download=1 always returns the exact unmodified on-disk bytes.
    raw_req = _Request(
        name, accept_encoding="gzip, zstd", extra_params={"raw": "1", "download": "1"}
    )
    raw_resp = asyncio.run(server.raw_file(raw_req))  # pyright: ignore[reportArgumentType]
    assert isinstance(raw_resp, FileResponse)
    assert raw_resp.headers.get("content-encoding") is None
    assert raw_resp.media_type == codec.raw_mime_type
    assert f'filename="{name}"' in raw_resp.headers["content-disposition"]
    assert Path(raw_resp.path).read_bytes() == encoded

    # HTTP passthrough applies when the codec has a Content-Encoding token.
    if codec.http_encoding is not None:
        pass_req = _Request(name, accept_encoding=codec.http_encoding)
        pass_resp = asyncio.run(server.raw_file(pass_req))  # pyright: ignore[reportArgumentType]
        assert isinstance(pass_resp, FileResponse)
        assert pass_resp.headers["content-encoding"] == codec.http_encoding
        assert Path(pass_resp.path).read_bytes() == encoded

    # Sealed compressed JSONL files stay rejected on /api/stream.
    jsonl_name = f"events.jsonl{suffix}"
    (tmp_path / jsonl_name).write_bytes(_COMPRESSORS[suffix](b'{"type":"result"}\n'))
    stream_resp = asyncio.run(
        server.api_stream(_Request(jsonl_name))  # pyright: ignore[reportArgumentType]
    )
    assert stream_resp.status_code == 400


def test_large_compressed_preview_streams_without_eager_full_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A compressed file expanding past the preview limit opens immediately in one pass."""
    # Set a small disk threshold so the test file skips the exact-size tail probe and
    # demonstrates non-eager bounded streaming without writing hundreds of megabytes.
    monkeypatch.setattr(server, "_COMPRESSED_EXACT_SIZE_DISK_MAX_BYTES", 16)
    payload = b"log line 0123456789abcdef\n" * 4_000
    target = tmp_path / "huge.log.zst"
    target.write_bytes(compress_zstd(payload))
    server._set_root_dir(tmp_path)

    seen_bounds: list[int] = []
    real_open = ArtifactPath.open_binary

    def _counted_open(self: ArtifactPath, *args: Any, **kwargs: Any) -> Any:
        bound = kwargs.get("max_output_bytes", gz_io.ARTIFACT_MAX_DECOMPRESSED_BYTES)
        seen_bounds.append(int(bound))
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(ArtifactPath, "open_binary", _counted_open)

    body = _json_body(
        asyncio.run(
            server.api_file(  # pyright: ignore[reportArgumentType]
                _Request("huge.log.zst", extra_params={"limit": "128"})
            )
        )
    )
    assert body["type"] == "text"
    assert body["content"] == payload[:128].decode()
    assert body["content_truncated"] is True
    assert body["compression"] == "zstd"
    assert "size_uncompressed" not in body
    assert seen_bounds
    assert max(seen_bounds) < len(payload)


def test_table_source_local_path_is_none_for_compressed_files(tmp_path: Path) -> None:
    target = tmp_path / "packed.sqlite.zst"
    target.write_bytes(compress_zstd(b"not sqlite"))
    server._set_root_dir(tmp_path)

    ref = asyncio.run(resolve_content("packed.sqlite.zst"))
    assert ref is not None
    assert table_source._local_path(ref) is None


def test_single_file_softschema_describe_supports_compressed_records_and_schemas(
    tmp_path: Path,
) -> None:
    schemas = tmp_path / "_schemas"
    schemas.mkdir()
    schema_text = (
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
    (schemas / "note.schema.yaml").write_text(schema_text, encoding="utf-8")
    (schemas / "note.schema.yaml.zst").write_bytes(compress_zstd(schema_text.encode("utf-8")))

    record_md = (
        "---\n"
        "softschema:\n"
        "  contract: example.note:Note/v1\n"
        "  envelope: note\n"
        "  schema: _schemas/note.schema.yaml\n"
        "note:\n"
        "  title: Compressed Note\n"
        "---\n\n"
        "Body paragraph.\n"
    )
    (tmp_path / "note.md.zst").write_bytes(compress_zstd(record_md.encode("utf-8")))
    server._set_root_dir(tmp_path)

    with TestClient(server.app) as client:
        rec = client.get("/api/plugin/softschema/describe", params={"path": "note.md.zst"})
        assert rec.status_code == 200
        rec_body = rec.json()
        assert rec_body["scope"] == "record"
        assert rec_body["path"] == "note.md.zst"
        assert rec_body["contract"] == "example.note:Note/v1"
        assert rec_body["state"] == "valid"

        sch = client.get(
            "/api/plugin/softschema/describe", params={"path": "_schemas/note.schema.yaml.zst"}
        )
        assert sch.status_code == 200
        sch_body = sch.json()
        assert sch_body["scope"] == "schema"
        assert sch_body["contract"] == "example.note:Note/v1"


@pytest.mark.parametrize("suffix", _ALL_SUFFIXES)
def test_agents_jsonl_reader_decodes_all_five_codecs(tmp_path: Path, suffix: str) -> None:
    rows = [{"type": "user", "n": 1}, {"type": "assistant", "n": 2}]
    payload = ("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8")
    target = tmp_path / f"session.jsonl{suffix}"
    target.write_bytes(_COMPRESSORS[suffix](payload))

    reader = JsonlReader(target)
    parsed = [obj for _, obj in reader]
    assert parsed == rows
    assert reader.truncated is False
