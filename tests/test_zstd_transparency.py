"""End-to-end transparency and safety contracts for ``*.zst`` artifacts."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from metabrowser import gz_io, server
from metabrowser.file_kinds import FileContext
from metabrowser.gz_io import (
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ArtifactDecompressionTimeoutError,
    ArtifactPath,
    compress_zstd,
)


class _Params:
    def __init__(self, data: dict[str, str]) -> None:
        self._data = data

    def get(self, key: str, default: str = "") -> str:
        return self._data.get(key, default)


class _Headers:
    def get(self, key: str, default: str = "") -> str:
        del key
        return default


class _Request:
    def __init__(self, **params: str) -> None:
        self.query_params = _Params(params)
        self.headers = _Headers()
        self.app: object | None = None


def _json_response(response: Any) -> dict[str, Any]:
    return json.loads(bytes(response.body).decode())


def test_zstd_artifact_preserves_logical_identity_and_streams(tmp_path: Path) -> None:
    payload = "alpha\nβeta\n".encode()
    source = tmp_path / "notes.txt.zst"
    source.write_bytes(compress_zstd(payload))

    artifact = ArtifactPath(source)

    assert artifact.is_compressed is True
    assert artifact.is_gzip is False
    assert artifact.is_zlib is False
    assert artifact.is_zstd is True
    assert artifact.logical_ext == ".txt"
    assert artifact.logical_name == "notes.txt"
    assert artifact.compression == "zstd"
    assert artifact.logical_size == len(payload)
    assert artifact.passthrough_headers() == {}
    with artifact.open_binary() as stream:
        assert stream.read() == payload
    with artifact.open_text(errors="strict") as stream:
        assert stream.read() == payload.decode()


def test_zstd_artifact_reads_concatenated_frames(tmp_path: Path) -> None:
    first = b"frame one\n"
    second = b"frame two\n"
    source = tmp_path / "multi.txt.zst"
    source.write_bytes(compress_zstd(first) + compress_zstd(second))

    artifact = ArtifactPath(source)
    assert artifact.logical_size == len(first) + len(second)
    with artifact.open_binary() as stream:
        assert stream.read() == first + second


def test_zstd_reader_enforces_decompressed_output_limit(tmp_path: Path) -> None:
    source = tmp_path / "bomb.txt.zst"
    source.write_bytes(compress_zstd(b"x" * 20_000))

    with (
        pytest.raises(ArtifactDecompressionLimitError, match="decompressed content"),
        ArtifactPath(source).open_binary(max_output_bytes=128) as stream,
    ):
        stream.read()


def test_zstd_reader_enforces_compressed_input_limit(tmp_path: Path) -> None:
    source = tmp_path / "large.txt.zst"
    source.write_bytes(compress_zstd(bytes(range(256)) * 16))

    with pytest.raises(ArtifactDecompressionLimitError, match="compressed content"):
        ArtifactPath(source).open_binary(max_compressed_bytes=8)


def test_zstd_reader_enforces_cpu_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "slow.txt.zst"
    source.write_bytes(compress_zstd(b"hello world\n" * 64))
    ticks = iter((1.0, 2.5))
    monkeypatch.setattr(gz_io.time, "thread_time", lambda: next(ticks))

    with (
        pytest.raises(ArtifactDecompressionTimeoutError, match="CPU seconds"),
        ArtifactPath(source).open_binary(max_cpu_seconds=0.5) as stream,
    ):
        stream.read(16)


def test_zstd_reader_rejects_empty_truncated_and_trailing_streams(tmp_path: Path) -> None:
    valid = compress_zstd(b"payload\n" * 16)
    malformed = {
        "empty.txt.zst": b"",
        "truncated.txt.zst": valid[:-4],
        "trailing.txt.zst": valid + b"unexpected",
    }

    for name, encoded in malformed.items():
        source = tmp_path / name
        source.write_bytes(encoded)
        with (
            pytest.raises(ArtifactCompressionError),
            ArtifactPath(source).open_binary() as stream,
        ):
            stream.read()


def test_zstd_markdown_and_jsonl_open_transparently_through_api_file(tmp_path: Path) -> None:
    md_path = tmp_path / "readme.md.zst"
    md_path.write_bytes(compress_zstd(b"# Hello zstd\n\nBody.\n"))
    log_path = tmp_path / "session.jsonl.zst"
    log_path.write_bytes(
        compress_zstd(
            (
                json.dumps(
                    {
                        "type": "session_meta",
                        "timestamp": "2026-12-30T00:00:00Z",
                        "payload": {"id": "00000000-0000-4000-8000-000000000099"},
                    }
                )
                + "\n"
            ).encode()
        )
    )

    server._set_root_dir(tmp_path)
    md_resp = _json_response(
        asyncio.run(server.api_file(_Request(path="readme.md.zst")))  # pyright: ignore[reportArgumentType]
    )
    log_resp = _json_response(
        asyncio.run(server.api_file(_Request(path="session.jsonl.zst")))  # pyright: ignore[reportArgumentType]
    )
    assert md_resp["kind"] == "markdown"
    assert md_resp["compression"] == "zstd"
    assert "# Hello zstd" in md_resp["content"]
    assert log_resp["kind"] == "agent-log"
    assert log_resp["compression"] == "zstd"

    ctx = FileContext(md_path, ArtifactPath(md_path).logical_ext)
    assert ctx.ext == ".md"


def test_zstd_claude_log_opens_transparently_and_damaged_fails_closed(tmp_path: Path) -> None:
    good = tmp_path / "claude.jsonl.zst"
    good.write_bytes(
        compress_zstd(
            (
                json.dumps(
                    {
                        "type": "user",
                        "sessionId": "11111111-1111-4111-8111-111111111111",
                        "uuid": "u1",
                        "parentUuid": None,
                        "timestamp": "2026-12-30T00:00:00Z",
                        "message": {"role": "user", "content": "hi"},
                    }
                )
                + "\n"
            ).encode()
        )
    )
    damaged = tmp_path / "damaged.jsonl.zst"
    damaged.write_bytes(b"\x28\xb5\x2f\xfd" + b"corrupt")

    server._set_root_dir(tmp_path)
    ok_resp = _json_response(
        asyncio.run(server.api_file(_Request(path="claude.jsonl.zst")))  # pyright: ignore[reportArgumentType]
    )
    assert ok_resp["kind"] == "agent-log"
    assert ok_resp["compression"] == "zstd"
    assert ok_resp["summary"]["adapter"] == "claude"

    bad_resp = _json_response(
        asyncio.run(server.api_file(_Request(path="damaged.jsonl.zst")))  # pyright: ignore[reportArgumentType]
    )
    assert bad_resp["kind"] == "error"
    assert bad_resp["compression"] == "zstd"
    assert "damaged" in bad_resp["error"].lower()
