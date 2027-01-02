"""Transparent bounded compression support for browser artifact reads.

Provides :class:`ArtifactPath`, a thin wrapper that exposes both a
file's on-disk identity (``disk_path``, ``disk_size``) and its logical
identity (``logical_ext``, ``logical_size``, text/binary opens).
Browser endpoints construct one per request and key classification, sizing,
and read behavior off it instead of branching on individual suffixes.

Single-file codecs (``.gz``, ``.zst``, ``.zlib``, ``.bz2``, ``.xz``) are
registered in :data:`CODECS`. Transparent unwrapping applies only to stacked
single-file names (for example ``notes.md.zst`` or ``Makefile.gz``) and leaves
multi-file container archives (``.tar.gz``, ``.tar.zst``, ``.zip.gz``),
bare single-suffix files (``blob.zst``), and double-compressed names
(``notes.md.zst.zst``) opaque on disk.
"""

from __future__ import annotations

import bz2
import gzip
import importlib
import io
import lzma
import mimetypes
import os
import sys
import time
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import IO, Any, Final, Protocol, cast

from metabrowser.content_errors import ContentReadError
from metabrowser.file_extensions import SYNTAX_LANGUAGE_BY_BASENAME

# Single source of truth for supported on-disk compression suffixes.
GZIP_SUFFIX: Final[str] = ".gz"
GZIP_PARTIAL_SUFFIX: Final[str] = GZIP_SUFFIX + ".partial"
ZLIB_SUFFIX: Final[str] = ".zlib"
ZSTD_SUFFIX: Final[str] = ".zst"
BZIP2_SUFFIX: Final[str] = ".bz2"
XZ_SUFFIX: Final[str] = ".xz"

# Shared resource defaults bound every supported decompressor even when a small
# input expands adversarially.
ARTIFACT_MAX_COMPRESSED_BYTES: Final = 64 * 1024 * 1024
ARTIFACT_MAX_DECOMPRESSED_BYTES: Final = 256 * 1024 * 1024
ARTIFACT_MAX_CPU_SECONDS: Final = 5.0
# Admits every standard `xz -0` through `xz -9` stream (`xz -9` uses a 64 MiB
# dictionary and ~65 MiB decoder RAM) while stopping hostile 1+ GiB dictionary bombs.
ARTIFACT_MAX_LZMA_MEMLIMIT_BYTES: Final = 128 * 1024 * 1024
_INPUT_CHUNK_BYTES: Final = 64 * 1024
_DECOMPRESSED_CHUNK_BYTES: Final = 64 * 1024
_COMPRESSED_SIZE_CACHE_ENTRIES: Final = 256

# Inner extensions that represent multi-file container archives or another
# compression layer and therefore must NOT be transparently unwrapped as a
# single-file compressed artifact (keeps `.tar.gz`, `.tar.zst`, `.md.zst.zst`,
# etc. opaque for future archive browsing).
_NON_STREAMABLE_INNER_EXTS: Final[frozenset[str]] = frozenset(
    {
        # Multi-file container / filesystem archives
        ".tar",
        ".cpio",
        ".pax",
        ".ar",
        ".zip",
        ".jar",
        ".war",
        ".ear",
        ".aar",
        ".apk",
        ".ipa",
        ".whl",
        ".egg",
        ".nupkg",
        ".vsix",
        ".xpi",
        ".epub",
        ".docx",
        ".xlsx",
        ".pptx",
        ".odt",
        ".ods",
        ".odp",
        ".kmz",
        ".7z",
        ".rar",
        ".iso",
        ".dmg",
        ".cab",
        ".deb",
        ".rpm",
        ".asar",
        # Single-file compression layers (prevent double-unwrapping)
        ".gz",
        ".zst",
        ".zlib",
        ".bz2",
        ".xz",
        ".br",
        ".lz4",
        ".lz",
        ".lzma",
        ".z",
        ".tgz",
        ".tbz2",
        ".txz",
        ".tzst",
    }
)


class ArtifactCompressionError(ContentReadError, OSError):
    """A compressed artifact is malformed or violates its stream contract."""

    code = "content_unreadable"
    http_status = 422
    reader_message = "This compressed file is damaged."


class ArtifactDecompressionLimitError(ArtifactCompressionError):
    """A compressed artifact exceeded a configured resource bound."""

    code = "content_too_large"
    http_status = 413
    reader_message = "This compressed file is too large to read here."


class ArtifactDecompressionTimeoutError(ArtifactDecompressionLimitError):
    """A compressed artifact exceeded its decompression CPU-time budget."""

    code = "content_timeout"
    http_status = 504
    reader_message = "This compressed file took too long to read."


class _BinaryOpener(Protocol):
    def __call__(
        self,
        path: Path | IO[bytes],
        *,
        max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
        max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
        max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
    ) -> IO[bytes]: ...


@dataclass(frozen=True, slots=True)
class CompressionCodec:
    """Metadata and bounded stream opener for one single-file compression codec."""

    suffix: str
    name: str
    glyph: str
    label: str
    http_encoding: str | None
    raw_mime_type: str
    opener: _BinaryOpener


def _check_initial_disk_size(source: IO[bytes], max_compressed_bytes: int) -> None:
    """Reject regular files whose physical size already exceeds *max_compressed_bytes*."""
    fileno_fn = getattr(source, "fileno", None)
    if fileno_fn is None:
        return
    try:
        fd = fileno_fn()
    except (OSError, io.UnsupportedOperation):
        return
    if os.fstat(fd).st_size > max_compressed_bytes:
        source.close()
        raise ArtifactDecompressionLimitError(
            f"compressed content exceeds {max_compressed_bytes} bytes"
        )


class _BoundedCompressedReader(io.RawIOBase):
    """Limit physical bytes read from a compressed artifact."""

    def __init__(self, path: Path | IO[bytes], max_compressed_bytes: int) -> None:
        super().__init__()
        if max_compressed_bytes <= 0:
            raise ValueError("compressed input bound must be positive")
        self._source = path.open("rb") if isinstance(path, Path) else path
        _check_initial_disk_size(self._source, max_compressed_bytes)
        self._max_compressed_bytes = max_compressed_bytes
        self._bytes_read = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def readinto(self, buffer: Any) -> int:
        if self.closed:
            raise ValueError("I/O operation on closed compressed input")
        target = memoryview(buffer).cast("B")
        if not target:
            return 0
        remaining = self._max_compressed_bytes - self._bytes_read
        chunk = self._source.read(min(len(target), remaining + 1))
        self._bytes_read += len(chunk)
        if self._bytes_read > self._max_compressed_bytes:
            raise ArtifactDecompressionLimitError(
                f"compressed content exceeds {self._max_compressed_bytes} bytes"
            )
        target[: len(chunk)] = chunk
        return len(chunk)

    def close(self) -> None:
        try:
            self._source.close()
        finally:
            super().close()


class _BoundedStreamReader(io.RawIOBase):
    """Limit decoded output and decompression CPU around a file-like decompressor."""

    def __init__(
        self,
        source: IO[bytes],
        *,
        codec_name: str,
        error_types: tuple[type[BaseException], ...],
        max_output_bytes: int,
        max_cpu_seconds: float,
        owned_source: io.IOBase | None = None,
    ) -> None:
        super().__init__()
        if max_output_bytes <= 0:
            source.close()
            if owned_source is not None:
                owned_source.close()
            raise ValueError("decompressed output bound must be positive")
        if max_cpu_seconds <= 0:
            source.close()
            if owned_source is not None:
                owned_source.close()
            raise ValueError("decompression CPU bound must be positive")
        self._source = source
        self._codec_name = codec_name
        self._error_types = error_types
        self._owned_source = owned_source
        self._max_output_bytes = max_output_bytes
        self._max_cpu_seconds = max_cpu_seconds
        self._bytes_read = 0
        self._cpu_seconds = 0.0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def _read_decoded(self, size: int) -> bytes:
        started_at = time.thread_time()
        try:
            try:
                return self._source.read(size)
            except ArtifactCompressionError:
                raise
            except self._error_types as exc:
                raise ArtifactCompressionError(f"invalid {self._codec_name} stream: {exc}") from exc
        finally:
            self._cpu_seconds += time.thread_time() - started_at
            if self._cpu_seconds > self._max_cpu_seconds:
                raise ArtifactDecompressionTimeoutError(
                    f"{self._codec_name} decompression exceeded"
                    f" {self._max_cpu_seconds:g} CPU seconds"
                )

    def readinto(self, buffer: Any) -> int:
        if self.closed:
            raise ValueError("I/O operation on closed compressed stream")
        target = memoryview(buffer).cast("B")
        if not target:
            return 0
        remaining = self._max_output_bytes - self._bytes_read
        if remaining <= 0:
            if self._read_decoded(1):
                raise ArtifactDecompressionLimitError(
                    f"decompressed content exceeds {self._max_output_bytes} bytes"
                )
            return 0
        chunk = self._read_decoded(min(len(target), remaining))
        count = len(chunk)
        target[:count] = chunk
        self._bytes_read += count
        return count

    def close(self) -> None:
        try:
            self._source.close()
        finally:
            try:
                if self._owned_source is not None:
                    self._owned_source.close()
            finally:
                super().close()


def _open_gzip_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    compressed_source = _BoundedCompressedReader(path, max_compressed_bytes)
    try:
        decoded_source = cast(
            IO[bytes],
            cast(object, gzip.GzipFile(fileobj=compressed_source, mode="rb")),
        )
        return cast(
            IO[bytes],
            _BoundedStreamReader(
                decoded_source,
                codec_name="gzip",
                error_types=(gzip.BadGzipFile, EOFError, zlib.error),
                max_output_bytes=max_output_bytes,
                max_cpu_seconds=max_cpu_seconds,
                owned_source=compressed_source,
            ),
        )
    except Exception:
        compressed_source.close()
        raise


def _zstd_module() -> Any:
    """Return the PEP 784 zstd module (stdlib on >=3.14, backports.zstd on <3.14)."""
    if sys.version_info >= (3, 14):
        from compression import zstd as mod

        return mod
    return importlib.import_module("backports.zstd")


def compress_zstd(data: bytes) -> bytes:
    """Compress *data* into one Zstandard frame using the active PEP 784 module."""
    return cast(bytes, _zstd_module().compress(data))


def _open_zstd_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    zstd_mod = _zstd_module()
    compressed_source = _BoundedCompressedReader(path, max_compressed_bytes)
    try:
        decoded_source = cast(
            IO[bytes],
            cast(object, zstd_mod.ZstdFile(compressed_source, mode="rb")),
        )
        return cast(
            IO[bytes],
            _BoundedStreamReader(
                decoded_source,
                codec_name="zstd",
                error_types=(cast(type[BaseException], zstd_mod.ZstdError), EOFError),
                max_output_bytes=max_output_bytes,
                max_cpu_seconds=max_cpu_seconds,
                owned_source=compressed_source,
            ),
        )
    except Exception:
        compressed_source.close()
        raise


class _BoundedDecompressorReader(io.RawIOBase):
    """Incrementally decode a ``decompressobj`` stream under input, output, and CPU bounds.

    Shared by ``zlib`` (single-stream, trailing bytes forbidden), ``bzip2``
    (multi-stream), and ``xz`` (multi-stream with explicit decoder memory cap).
    """

    def __init__(
        self,
        path: Path | IO[bytes],
        *,
        codec_name: str,
        factory: Callable[[], Any],
        error_types: tuple[type[BaseException], ...],
        multi_stream: bool,
        max_compressed_bytes: int,
        max_output_bytes: int,
        max_cpu_seconds: float,
    ) -> None:
        super().__init__()
        if max_compressed_bytes <= 0 or max_output_bytes <= 0 or max_cpu_seconds <= 0:
            raise ValueError(f"{codec_name} resource bounds must be positive")
        self._source = path.open("rb") if isinstance(path, Path) else path
        _check_initial_disk_size(self._source, max_compressed_bytes)
        self._codec_name = codec_name
        self._factory = factory
        self._error_types = error_types
        self._multi_stream = multi_stream
        self._decompressor = factory()
        self._pending_input = b""
        self._buffer = bytearray()
        self._compressed_read = 0
        self._decompressed_read = 0
        self._max_compressed_bytes = max_compressed_bytes
        self._max_output_bytes = max_output_bytes
        self._max_cpu_seconds = max_cpu_seconds
        self._cpu_seconds = 0.0
        self._finished = False

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def _check_time_budget(self) -> None:
        if self._cpu_seconds > self._max_cpu_seconds:
            raise ArtifactDecompressionTimeoutError(
                f"{self._codec_name} decompression exceeded {self._max_cpu_seconds:g} CPU seconds"
            )

    def _read_source(self, limit: int) -> bytes:
        remaining = self._max_compressed_bytes - self._compressed_read
        chunk = self._source.read(min(limit, remaining + 1))
        self._compressed_read += len(chunk)
        if self._compressed_read > self._max_compressed_bytes:
            raise ArtifactDecompressionLimitError(
                f"compressed content exceeds {self._max_compressed_bytes} bytes"
            )
        return chunk

    def _next_compressed_chunk(self) -> bytes | None:
        """Return input bytes for the next ``decompress`` call, or ``None`` on physical EOF."""
        if not getattr(self._decompressor, "needs_input", True):
            return b""
        unconsumed = cast(bytes, getattr(self._decompressor, "unconsumed_tail", b""))
        if unconsumed:
            return unconsumed
        if self._pending_input:
            chunk = self._pending_input
            self._pending_input = b""
            return chunk
        chunk = self._read_source(_INPUT_CHUNK_BYTES)
        return chunk if chunk else None

    def _handle_stream_eof(self) -> None:
        unused = cast(bytes, self._decompressor.unused_data)
        if not self._multi_stream:
            if unused or self._pending_input:
                raise ArtifactCompressionError(f"{self._codec_name} file contains trailing data")
            if self._read_source(1):
                raise ArtifactCompressionError(f"{self._codec_name} file contains trailing data")
            self._finished = True
            return

        trailing = unused + self._pending_input
        self._pending_input = b""
        if not trailing:
            trailing = self._read_source(_INPUT_CHUNK_BYTES)
        if not trailing:
            self._finished = True
            return
        self._decompressor = self._factory()
        self._pending_input = trailing

    def _pump(self) -> None:
        chunk = self._next_compressed_chunk()
        if chunk is None:
            if not self._decompressor.eof:
                raise ArtifactCompressionError(f"truncated {self._codec_name} stream")
            self._finished = True
            return

        remaining = self._max_output_bytes - self._decompressed_read
        # Probe at most one byte when the output ceiling has already been reached so
        # trailing checksum/EOF frames producing zero output bytes still finish cleanly.
        probing_limit = remaining <= 0
        output_limit = 1 if probing_limit else min(_DECOMPRESSED_CHUNK_BYTES, remaining)

        started_at = time.thread_time()
        try:
            output = cast(bytes, self._decompressor.decompress(chunk, max_length=output_limit))
        except self._error_types as exc:
            if isinstance(exc, lzma.LZMAError) and "memory" in str(exc).lower():
                raise ArtifactDecompressionLimitError(
                    f"{self._codec_name} memory limit exceeded: {exc}"
                ) from exc
            raise ArtifactCompressionError(f"invalid {self._codec_name} stream: {exc}") from exc
        self._cpu_seconds += time.thread_time() - started_at
        self._check_time_budget()

        if probing_limit and output:
            raise ArtifactDecompressionLimitError(
                f"decompressed content exceeds {self._max_output_bytes} bytes"
            )
        self._decompressed_read += len(output)
        self._buffer.extend(output)
        if self._decompressor.eof:
            self._handle_stream_eof()

    def readinto(self, buffer: Any) -> int:
        if self.closed:
            raise ValueError(f"I/O operation on closed {self._codec_name} stream")
        target = memoryview(buffer).cast("B")
        while len(self._buffer) < len(target) and not self._finished:
            self._pump()
        count = min(len(target), len(self._buffer))
        target[:count] = self._buffer[:count]
        del self._buffer[:count]
        return count

    def close(self) -> None:
        try:
            self._source.close()
        finally:
            super().close()


def _open_zlib_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    return cast(
        IO[bytes],
        _BoundedDecompressorReader(
            path,
            codec_name="zlib",
            factory=zlib.decompressobj,
            error_types=(zlib.error,),
            multi_stream=False,
            max_compressed_bytes=max_compressed_bytes,
            max_output_bytes=max_output_bytes,
            max_cpu_seconds=max_cpu_seconds,
        ),
    )


def _open_bzip2_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    return cast(
        IO[bytes],
        _BoundedDecompressorReader(
            path,
            codec_name="bzip2",
            factory=bz2.BZ2Decompressor,
            error_types=(OSError,),
            multi_stream=True,
            max_compressed_bytes=max_compressed_bytes,
            max_output_bytes=max_output_bytes,
            max_cpu_seconds=max_cpu_seconds,
        ),
    )


def _new_xz_decompressor() -> lzma.LZMADecompressor:
    return lzma.LZMADecompressor(
        format=lzma.FORMAT_XZ,
        memlimit=ARTIFACT_MAX_LZMA_MEMLIMIT_BYTES,
    )


def _open_xz_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    return cast(
        IO[bytes],
        _BoundedDecompressorReader(
            path,
            codec_name="xz",
            factory=_new_xz_decompressor,
            error_types=(lzma.LZMAError,),
            multi_stream=True,
            max_compressed_bytes=max_compressed_bytes,
            max_output_bytes=max_output_bytes,
            max_cpu_seconds=max_cpu_seconds,
        ),
    )


CODECS: Final[Mapping[str, CompressionCodec]] = MappingProxyType(
    {
        GZIP_SUFFIX: CompressionCodec(
            suffix=GZIP_SUFFIX,
            name="gzip",
            glyph="G",
            label="Gzip",
            http_encoding="gzip",
            raw_mime_type="application/gzip",
            opener=_open_gzip_binary,
        ),
        ZSTD_SUFFIX: CompressionCodec(
            suffix=ZSTD_SUFFIX,
            name="zstd",
            glyph="Z",
            label="Zstd",
            http_encoding="zstd",
            raw_mime_type="application/zstd",
            opener=_open_zstd_binary,
        ),
        ZLIB_SUFFIX: CompressionCodec(
            suffix=ZLIB_SUFFIX,
            name="zlib",
            glyph="L",
            label="Zlib",
            http_encoding=None,
            raw_mime_type="application/zlib",
            opener=_open_zlib_binary,
        ),
        BZIP2_SUFFIX: CompressionCodec(
            suffix=BZIP2_SUFFIX,
            name="bzip2",
            glyph="B",
            label="Bzip2",
            http_encoding=None,
            raw_mime_type="application/x-bzip2",
            opener=_open_bzip2_binary,
        ),
        XZ_SUFFIX: CompressionCodec(
            suffix=XZ_SUFFIX,
            name="xz",
            glyph="X",
            label="XZ",
            http_encoding=None,
            raw_mime_type="application/x-xz",
            opener=_open_xz_binary,
        ),
    }
)

COMPRESSED_SUFFIXES: Final[frozenset[str]] = frozenset(CODECS)


def serialize_compression_codecs() -> dict[str, dict[str, str]]:
    """Serialize codec metadata for ``METABROWSER_SETTINGS``."""
    return {
        codec.name: {
            "suffix": codec.suffix,
            "glyph": codec.glyph,
            "label": codec.label,
        }
        for codec in CODECS.values()
    }


def codec_for_name(path_or_name: str | Path) -> CompressionCodec | None:
    """Return the transparent single-file codec for *path_or_name*, or ``None``.

    Requires a stacked single-file name whose inner filename carries a
    non-empty extension outside multi-file container archives and compression
    suffixes, or names a known extensionless source file (such as
    ``Makefile.zst``). Multi-file archives (``.tar.gz``, ``.tar.zst``), bare
    files (``blob.zst``), and double-compressed names (``notes.md.zst.zst``)
    return ``None``.
    """
    raw = str(path_or_name)
    basename = raw.replace("\\", "/").rsplit("/", 1)[-1]
    outer = Path(basename).suffix.lower()
    codec = CODECS.get(outer)
    if codec is None:
        return None
    inner_name = basename[: -len(outer)]
    if not inner_name:
        return None
    inner_ext = Path(inner_name).suffix.lower()
    if inner_ext:
        return None if inner_ext in _NON_STREAMABLE_INNER_EXTS else codec
    if inner_name.lower() in SYNTAX_LANGUAGE_BY_BASENAME:
        return codec
    return None


def strip_compression_suffix(path_or_name: str) -> str:
    """Strip a recognized single-file compression suffix from *path_or_name*."""
    codec = codec_for_name(path_or_name)
    if codec is None:
        return path_or_name
    return path_or_name[: -len(codec.suffix)]


@lru_cache(maxsize=_COMPRESSED_SIZE_CACHE_ENTRIES)
def _uncompressed_size_cached(
    codec_suffix: str, path_str: str, mtime_ns: int, disk_size: int
) -> int:
    del mtime_ns, disk_size
    codec = CODECS[codec_suffix]
    total = 0
    with codec.opener(Path(path_str)) as source:
        while chunk := source.read(_DECOMPRESSED_CHUNK_BYTES):
            total += len(chunk)
    return total


def _uncompressed_size(codec: CompressionCodec, path: Path) -> int:
    """Validate and count a compressed stream under the global resource bounds."""
    stat_result = path.stat()
    return _uncompressed_size_cached(
        codec.suffix, str(path), stat_result.st_mtime_ns, stat_result.st_size
    )


@dataclass(frozen=True)
class ArtifactPath:
    """A path the browser may open as compressed or plain.

    Frozen: equality and hashing key off ``disk_path`` only. Compressed logical
    sizes require a bounded validation scan and are cached by path fingerprint.
    """

    disk_path: Path

    @property
    def codec(self) -> CompressionCodec | None:
        return codec_for_name(self.disk_path.name)

    @property
    def is_gzip(self) -> bool:
        codec = self.codec
        return codec is not None and codec.suffix == GZIP_SUFFIX

    @property
    def is_zlib(self) -> bool:
        codec = self.codec
        return codec is not None and codec.suffix == ZLIB_SUFFIX

    @property
    def is_zstd(self) -> bool:
        codec = self.codec
        return codec is not None and codec.suffix == ZSTD_SUFFIX

    @property
    def is_bzip2(self) -> bool:
        codec = self.codec
        return codec is not None and codec.suffix == BZIP2_SUFFIX

    @property
    def is_xz(self) -> bool:
        codec = self.codec
        return codec is not None and codec.suffix == XZ_SUFFIX

    @property
    def is_compressed(self) -> bool:
        return self.codec is not None

    @property
    def logical_ext(self) -> str:
        """Return the inner extension after a supported compression suffix."""
        return Path(self.logical_name).suffix.lower()

    @property
    def logical_name(self) -> str:
        """Display filename with the compression suffix stripped when present."""
        codec = self.codec
        if codec is not None:
            return self.disk_path.name[: -len(codec.suffix)]
        return self.disk_path.name

    @property
    def disk_size(self) -> int:
        return self.disk_path.stat().st_size

    @property
    def logical_size(self) -> int:
        """Validated uncompressed size for compressed artifacts."""
        codec = self.codec
        if codec is not None:
            return _uncompressed_size(codec, self.disk_path)
        return self.disk_size

    @property
    def compression(self) -> str | None:
        """Compression scheme tag (e.g. ``"gzip"``, ``"zstd"``). ``None`` for plain."""
        codec = self.codec
        return codec.name if codec is not None else None

    @property
    def http_encoding(self) -> str | None:
        """HTTP ``Content-Encoding`` token for verbatim passthrough, or ``None``."""
        codec = self.codec
        return codec.http_encoding if codec is not None else None

    @property
    def mime_type(self) -> str:
        """Best-guess MIME type derived from the *logical* filename."""
        mime, _ = mimetypes.guess_type(self.logical_name)
        return mime or "application/octet-stream"

    @property
    def raw_mime_type(self) -> str:
        """MIME type for the unmodified on-disk bytes (``/raw?raw=1``)."""
        codec = self.codec
        if codec is not None:
            return codec.raw_mime_type
        return self.mime_type

    def open_text(
        self,
        errors: str = "replace",
        *,
        max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
        max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
        max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
    ) -> IO[str]:
        """Open as text. Always text mode; never returns a binary handle."""
        if self.is_compressed:
            binary = self.open_binary(
                max_compressed_bytes=max_compressed_bytes,
                max_output_bytes=max_output_bytes,
                max_cpu_seconds=max_cpu_seconds,
            )
            return io.TextIOWrapper(binary, errors=errors)
        return open(self.disk_path, errors=errors)

    def open_binary(
        self,
        *,
        source: IO[bytes] | None = None,
        max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
        max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
        max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
    ) -> IO[bytes]:
        """Open as binary, taking ownership of source if it is already open."""
        codec = self.codec
        if codec is not None:
            return codec.opener(
                self.disk_path if source is None else source,
                max_compressed_bytes=max_compressed_bytes,
                max_output_bytes=max_output_bytes,
                max_cpu_seconds=max_cpu_seconds,
            )
        return self.disk_path.open("rb") if source is None else source

    def passthrough_headers(self) -> dict[str, str]:
        """Headers for serving on-disk compressed bytes verbatim to the client.

        Returns ``Content-Encoding: <token>`` + ``Vary: Accept-Encoding`` when
        the codec declares an HTTP content-encoding token (``gzip`` or
        ``zstd``); empty dict otherwise. The caller is responsible for setting
        ``Content-Type`` (typically from :attr:`mime_type`). Pair with
        :meth:`open_binary` for the stream-decompress fallback when the client
        does not accept that encoding.
        """
        encoding = self.http_encoding
        if encoding is not None:
            return {"Content-Encoding": encoding, "Vary": "Accept-Encoding"}
        return {}
