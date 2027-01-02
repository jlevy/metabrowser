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
bare single-suffix files (``blob.zst``), single-segment dotfiles without a
second extension (``.env.zst``, ``.gitignore.gz``), trailing-dot names
(``a..gz``, ``archive.tar..zst``), and double-compressed names
(``notes.md.zst.zst``) opaque on disk.

Optional stdlib/backport compression providers (``bz2``, ``lzma``,
``compression.zstd`` / ``backports.zstd``) are imported lazily at the codec
boundary so partial Python builds still start cleanly and distinguish missing
codec support (:class:`ArtifactCodecUnavailableError`) from damaged files.
"""

from __future__ import annotations

import gzip
import importlib
import io
import mimetypes
import os
import sys
import threading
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
# Explicit Zstd window memory cap (`1 << 25` = 32 MiB). Standard `zstd -1..-19`
# uses at most `windowLog = 23` (8 MiB) and `zstd --ultra -20` uses 32 MiB;
# pinning `window_log_max = 25` cuts worst-case native ring-buffer amplification
# 4x compared to libzstd's implicit 128 MiB default (`windowLog = 27`) across
# every Python 3.12-3.14 / `backports.zstd` / system libzstd build.
ARTIFACT_MAX_ZSTD_WINDOW_LOG: Final = 25
# Cap consecutive compressed bytes consumed without producing any decoded output
# (stops hostile zstd skippable-frame, empty-frame, empty-gzip-member, and huge
# XZ padding streams well before the 64 MiB physical limit).
ARTIFACT_MAX_ZERO_OUTPUT_COMPRESSED_BYTES: Final = 4 * 1024 * 1024
# Concurrent active high-memory native decompressors (`xz`, `zstd`) allowed at
# once in one server process so parallel requests cannot multiply multi-MiB
# native dictionary/window allocations unboundedly.
ARTIFACT_MAX_CONCURRENT_HIGH_MEM_DECODERS: Final = 4
_INPUT_CHUNK_BYTES: Final = 64 * 1024
_COMPRESSED_PULL_CHUNK_BYTES: Final = 32 * 1024
_EMPTY_STREAM_SLICE_BYTES: Final = 1024
_DECOMPRESSED_CHUNK_BYTES: Final = 64 * 1024
_COMPRESSED_SIZE_CACHE_ENTRIES: Final = 256

_HIGH_MEM_DECODER_SEMAPHORE: Final = threading.BoundedSemaphore(
    ARTIFACT_MAX_CONCURRENT_HIGH_MEM_DECODERS
)

# Multi-file container / filesystem archive extensions that must stay opaque on
# disk when wrapped in a compression suffix (e.g. `.tar.gz`, `.tar.zst`).
_ARCHIVE_INNER_EXTS: Final[frozenset[str]] = frozenset(
    {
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
    }
)

# Additional compression / combined-archive suffixes beyond `CODECS` that must
# never be unwrapped as an inner extension (prevents double-unwrapping).
_EXTRA_COMPRESSION_INNER_EXTS: Final[frozenset[str]] = frozenset(
    {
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


class ArtifactCodecUnavailableError(ArtifactCompressionError):
    """This Python environment does not provide the codec for a compressed file."""

    code = "codec_unavailable"
    http_status = 501
    reader_message = "This Python environment cannot read this compressed format."

    def __init__(self, message: str, *, codec_name: str | None = None) -> None:
        super().__init__(message)
        if codec_name:
            self.reader_message = f"This Python environment cannot read {codec_name} files."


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


def _close_if_borrowed(path: Path | IO[bytes]) -> None:
    if not isinstance(path, Path):
        path.close()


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


def _acquire_high_mem_slot(codec_name: str, timeout: float) -> Callable[[], None]:
    """Acquire one slot from :data:`_HIGH_MEM_DECODER_SEMAPHORE` with an idempotent releaser."""
    if not _HIGH_MEM_DECODER_SEMAPHORE.acquire(timeout=max(0.01, timeout)):
        raise ArtifactDecompressionTimeoutError(
            f"{codec_name} decompression waited too long for a decoder slot"
        )
    released = False
    lock = threading.Lock()

    def _release() -> None:
        nonlocal released
        with lock:
            if released:
                return
            released = True
        _HIGH_MEM_DECODER_SEMAPHORE.release()

    return _release


class _DecodeBudget:
    """Shared CPU-time and consecutive zero-output compressed-byte tracker for one stream."""

    __slots__ = (
        "_span_start",
        "_timed_out",
        "codec_name",
        "cpu_seconds",
        "max_cpu_seconds",
        "zero_output_compressed_bytes",
    )

    def __init__(self, codec_name: str, max_cpu_seconds: float) -> None:
        self.codec_name = codec_name
        self.max_cpu_seconds = max_cpu_seconds
        self.cpu_seconds = 0.0
        self._span_start: float | None = None
        self._timed_out = False
        self.zero_output_compressed_bytes = 0

    def begin(self) -> float:
        now = time.thread_time()
        self._span_start = now
        return now

    def check_during_span(self) -> None:
        if self._span_start is not None:
            elapsed = self.cpu_seconds + (time.thread_time() - self._span_start)
            if elapsed > self.max_cpu_seconds:
                self._timed_out = True
                raise ArtifactDecompressionTimeoutError(
                    f"{self.codec_name} decompression exceeded {self.max_cpu_seconds:g} CPU seconds"
                )

    def end(self, started_at: float) -> None:
        self._span_start = None
        if self._timed_out:
            return
        self.cpu_seconds += time.thread_time() - started_at
        if self.cpu_seconds > self.max_cpu_seconds:
            self._timed_out = True
            raise ArtifactDecompressionTimeoutError(
                f"{self.codec_name} decompression exceeded {self.max_cpu_seconds:g} CPU seconds"
            )

    def note_compressed_bytes(self, count: int) -> None:
        if count <= 0:
            return
        self.zero_output_compressed_bytes += count
        if self.zero_output_compressed_bytes > ARTIFACT_MAX_ZERO_OUTPUT_COMPRESSED_BYTES:
            raise ArtifactDecompressionLimitError(
                f"{self.codec_name} stream consumed more than"
                f" {ARTIFACT_MAX_ZERO_OUTPUT_COMPRESSED_BYTES} compressed bytes without output"
            )

    def note_output(self) -> None:
        self.zero_output_compressed_bytes = 0


class _BoundedCompressedReader(io.RawIOBase):
    """Limit physical bytes read from a compressed artifact and enforce decode CPU/zero-output caps."""

    def __init__(
        self,
        path: Path | IO[bytes],
        max_compressed_bytes: int,
        *,
        budget: _DecodeBudget | None = None,
    ) -> None:
        self._source: IO[bytes] | None = None
        self._max_compressed_bytes = max_compressed_bytes
        self._bytes_read = 0
        self._budget = budget
        super().__init__()
        if max_compressed_bytes <= 0:
            _close_if_borrowed(path)
            raise ValueError("compressed input bound must be positive")
        self._source = path.open("rb") if isinstance(path, Path) else path
        _check_initial_disk_size(self._source, max_compressed_bytes)

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def readinto(self, buffer: Any) -> int:
        if self.closed or self._source is None:
            raise ValueError("I/O operation on closed compressed input")
        target = memoryview(buffer).cast("B")
        if not target:
            return 0
        if self._budget is not None:
            self._budget.check_during_span()
        remaining = self._max_compressed_bytes - self._bytes_read
        want = min(len(target), remaining + 1, _COMPRESSED_PULL_CHUNK_BYTES)
        chunk = self._source.read(want)
        count = len(chunk)
        self._bytes_read += count
        if self._bytes_read > self._max_compressed_bytes:
            raise ArtifactDecompressionLimitError(
                f"compressed content exceeds {self._max_compressed_bytes} bytes"
            )
        if self._budget is not None:
            self._budget.note_compressed_bytes(count)
            self._budget.check_during_span()
        target[:count] = chunk
        return count

    def close(self) -> None:
        source = self._source
        self._source = None
        try:
            if source is not None:
                source.close()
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
        budget: _DecodeBudget | None = None,
        owned_source: io.IOBase | None = None,
        on_release: Callable[[], None] | None = None,
        memory_limit_matcher: Callable[[BaseException], bool] | None = None,
    ) -> None:
        self._source: IO[bytes] | None = None
        self._owned_source: io.IOBase | None = None
        self._on_release = on_release
        super().__init__()
        if max_output_bytes <= 0:
            try:
                source.close()
                if owned_source is not None:
                    owned_source.close()
            finally:
                if on_release is not None:
                    on_release()
            raise ValueError("decompressed output bound must be positive")
        if max_cpu_seconds <= 0:
            try:
                source.close()
                if owned_source is not None:
                    owned_source.close()
            finally:
                if on_release is not None:
                    on_release()
            raise ValueError("decompression CPU bound must be positive")
        self._source = source
        self._codec_name = codec_name
        self._error_types = error_types
        self._owned_source = owned_source
        self._max_output_bytes = max_output_bytes
        self._budget = budget if budget is not None else _DecodeBudget(codec_name, max_cpu_seconds)
        self._memory_limit_matcher = memory_limit_matcher
        self._bytes_read = 0
        self._finished = False

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def _release_slot(self) -> None:
        release = self._on_release
        if release is not None:
            self._on_release = None
            release()

    def _read_decoded(self, size: int) -> bytes:
        assert self._source is not None
        read_fn = getattr(self._source, "read1", self._source.read)
        started_at = self._budget.begin()
        try:
            try:
                data = read_fn(size)
            except ArtifactCompressionError:
                raise
            except self._error_types as exc:
                if self._memory_limit_matcher is not None and self._memory_limit_matcher(exc):
                    raise ArtifactDecompressionLimitError(
                        f"{self._codec_name} memory limit exceeded: {exc}"
                    ) from exc
                raise ArtifactCompressionError(f"invalid {self._codec_name} stream: {exc}") from exc
            if data:
                self._budget.note_output()
            else:
                self._finished = True
                self._release_slot()
            return data
        finally:
            self._budget.end(started_at)

    def readinto(self, buffer: Any) -> int:
        if self.closed or self._source is None:
            raise ValueError("I/O operation on closed compressed stream")
        target = memoryview(buffer).cast("B")
        if not target or self._finished:
            return 0
        remaining = self._max_output_bytes - self._bytes_read
        if remaining <= 0:
            if self._read_decoded(1):
                raise ArtifactDecompressionLimitError(
                    f"decompressed content exceeds {self._max_output_bytes} bytes"
                )
            return 0
        want = min(len(target), remaining, _DECOMPRESSED_CHUNK_BYTES)
        chunk = self._read_decoded(want)
        count = len(chunk)
        target[:count] = chunk
        self._bytes_read += count
        return count

    def close(self) -> None:
        source = self._source
        owned = self._owned_source
        self._source = None
        self._owned_source = None
        try:
            if source is not None:
                source.close()
        finally:
            try:
                if owned is not None:
                    owned.close()
            finally:
                try:
                    self._release_slot()
                finally:
                    super().close()


# Fixed 8 KiB buffer for wrapped bounded streams (Python 3.14 raised
# `io.DEFAULT_BUFFER_SIZE` to 128 KiB, which would over-read past small
# truncated compressed prefixes before yielding valid leading records).
_STREAM_READ_BUFFER_BYTES: Final = 8 * 1024


def _wrap_buffered(raw: io.RawIOBase) -> IO[bytes]:
    """Wrap a bounded ``RawIOBase`` stream in an 8 KiB ``BufferedReader``.

    Eliminates 1-byte per-char ``readline()`` calls while still yielding valid
    prefix chunks before a late truncation/EOF inside small compressed files.
    """
    return cast(IO[bytes], io.BufferedReader(raw, buffer_size=_STREAM_READ_BUFFER_BYTES))


def _open_gzip_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    if max_cpu_seconds <= 0:
        _close_if_borrowed(path)
        raise ValueError("decompression CPU bound must be positive")
    if max_output_bytes <= 0:
        _close_if_borrowed(path)
        raise ValueError("decompressed output bound must be positive")
    budget = _DecodeBudget("gzip", max_cpu_seconds)
    compressed_source = _BoundedCompressedReader(path, max_compressed_bytes, budget=budget)
    buffered_compressed = io.BufferedReader(compressed_source, buffer_size=_INPUT_CHUNK_BYTES)
    try:
        decoded_source = cast(
            IO[bytes],
            cast(object, gzip.GzipFile(fileobj=buffered_compressed, mode="rb")),
        )
        return _wrap_buffered(
            _BoundedStreamReader(
                decoded_source,
                codec_name="gzip",
                error_types=(gzip.BadGzipFile, EOFError, zlib.error),
                max_output_bytes=max_output_bytes,
                max_cpu_seconds=max_cpu_seconds,
                budget=budget,
                owned_source=buffered_compressed,
            )
        )
    except Exception:
        buffered_compressed.close()
        raise


def _zstd_module() -> Any:
    """Return the PEP 784 zstd module (stdlib on >=3.14, backports.zstd on <3.14)."""
    try:
        if sys.version_info >= (3, 14):
            from compression import zstd as mod

            return mod
        return importlib.import_module("backports.zstd")
    except ImportError as exc:
        raise ArtifactCodecUnavailableError(
            f"zstd codec is unavailable in this Python environment: {exc}",
            codec_name="Zstd",
        ) from exc


def _bz2_module() -> Any:
    """Lazily import optional stdlib :mod:`bz2` at the codec boundary."""
    try:
        return importlib.import_module("bz2")
    except ImportError as exc:
        raise ArtifactCodecUnavailableError(
            f"bzip2 codec is unavailable in this Python environment: {exc}",
            codec_name="Bzip2",
        ) from exc


def _lzma_module() -> Any:
    """Lazily import optional stdlib :mod:`lzma` at the codec boundary."""
    try:
        return importlib.import_module("lzma")
    except ImportError as exc:
        raise ArtifactCodecUnavailableError(
            f"xz codec is unavailable in this Python environment: {exc}",
            codec_name="XZ",
        ) from exc


def compress_zstd(data: bytes) -> bytes:
    """Compress *data* into one Zstandard frame using the active PEP 784 module."""
    return cast(bytes, _zstd_module().compress(data))


def _is_zstd_memory_limit_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "memory" in text or "window" in text


def _open_zstd_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    if max_cpu_seconds <= 0:
        _close_if_borrowed(path)
        raise ValueError("decompression CPU bound must be positive")
    if max_output_bytes <= 0:
        _close_if_borrowed(path)
        raise ValueError("decompressed output bound must be positive")
    try:
        zstd_mod = _zstd_module()
    except BaseException:
        _close_if_borrowed(path)
        raise
    budget = _DecodeBudget("zstd", max_cpu_seconds)
    compressed_source = _BoundedCompressedReader(path, max_compressed_bytes, budget=budget)
    release_slot: Callable[[], None] | None = None
    try:
        release_slot = _acquire_high_mem_slot("zstd", max_cpu_seconds)
        options = {zstd_mod.DecompressionParameter.window_log_max: ARTIFACT_MAX_ZSTD_WINDOW_LOG}
        decoded_source = cast(
            IO[bytes],
            cast(object, zstd_mod.ZstdFile(compressed_source, mode="rb", options=options)),
        )
        raw_reader = _BoundedStreamReader(
            decoded_source,
            codec_name="zstd",
            error_types=(cast(type[BaseException], zstd_mod.ZstdError), EOFError),
            max_output_bytes=max_output_bytes,
            max_cpu_seconds=max_cpu_seconds,
            budget=budget,
            owned_source=compressed_source,
            on_release=release_slot,
            memory_limit_matcher=_is_zstd_memory_limit_error,
        )
        release_slot = None
        return _wrap_buffered(raw_reader)
    except Exception:
        try:
            compressed_source.close()
        finally:
            if release_slot is not None:
                release_slot()
        raise


class _BoundedDecompressorReader(io.RawIOBase):
    """Incrementally decode a ``decompressobj`` stream under input, output, and CPU bounds.

    Shared by ``zlib`` (single-stream, trailing bytes forbidden), ``bzip2``
    (multi-stream), and ``xz`` (multi-stream with explicit decoder memory cap
    and RFC / XZ section 2.2 4-byte aligned NUL stream padding).
    """

    def __init__(
        self,
        path: Path | IO[bytes],
        *,
        codec_name: str,
        factory: Callable[[], Any],
        error_types: tuple[type[BaseException], ...],
        multi_stream: bool,
        allow_xz_padding: bool = False,
        max_compressed_bytes: int,
        max_output_bytes: int,
        max_cpu_seconds: float,
        on_release: Callable[[], None] | None = None,
        memory_limit_matcher: Callable[[BaseException], bool] | None = None,
    ) -> None:
        self._source: IO[bytes] | None = None
        self._on_release = on_release
        super().__init__()
        if max_compressed_bytes <= 0 or max_output_bytes <= 0 or max_cpu_seconds <= 0:
            try:
                _close_if_borrowed(path)
            finally:
                self._release_slot()
            raise ValueError(f"{codec_name} resource bounds must be positive")
        try:
            self._source = path.open("rb") if isinstance(path, Path) else path
            _check_initial_disk_size(self._source, max_compressed_bytes)
            self._codec_name = codec_name
            self._factory = factory
            self._error_types = error_types
            self._multi_stream = multi_stream
            self._allow_xz_padding = allow_xz_padding
            self._memory_limit_matcher = memory_limit_matcher
            self._decompressor = factory()
            self._input_buf = b""
            self._input_pos = 0
            self._buffer = bytearray()
            self._compressed_read = 0
            self._decompressed_read = 0
            self._max_compressed_bytes = max_compressed_bytes
            self._max_output_bytes = max_output_bytes
            self._budget = _DecodeBudget(codec_name, max_cpu_seconds)
            self._stream_produced_output = False
            self._consecutive_empty_streams = 0
            self._finished = False
        except BaseException:
            self.close()
            raise

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def _release_slot(self) -> None:
        release = self._on_release
        if release is not None:
            self._on_release = None
            release()

    def _mark_finished(self) -> None:
        self._finished = True
        self._release_slot()

    def _read_source(self, limit: int) -> bytes:
        assert self._source is not None
        remaining = self._max_compressed_bytes - self._compressed_read
        chunk = self._source.read(min(limit, remaining + 1))
        count = len(chunk)
        self._compressed_read += count
        if self._compressed_read > self._max_compressed_bytes:
            raise ArtifactDecompressionLimitError(
                f"compressed content exceeds {self._max_compressed_bytes} bytes"
            )
        self._budget.note_compressed_bytes(count)
        return chunk

    def _refill_input(self) -> bool:
        """Ensure ``self._input_buf[self._input_pos:]`` is non-empty, or return False at EOF."""
        if self._input_pos < len(self._input_buf):
            return True
        chunk = self._read_source(_INPUT_CHUNK_BYTES)
        if not chunk:
            self._input_buf = b""
            self._input_pos = 0
            return False
        self._input_buf = chunk
        self._input_pos = 0
        return True

    def _next_compressed_chunk(self) -> tuple[bytes, int] | None:
        """Return ``(chunk, input_end_pos)`` for ``decompress()``, or ``None`` at physical EOF.

        ``input_end_pos`` is ``-1`` when bytes came from ``unconsumed_tail`` or an
        empty ``needs_input=False`` drain rather than ``self._input_buf``.
        """
        if not getattr(self._decompressor, "needs_input", True):
            return b"", -1
        unconsumed = cast(bytes, getattr(self._decompressor, "unconsumed_tail", b""))
        if unconsumed:
            return unconsumed, -1
        if not self._refill_input():
            return None
        slice_size = (
            _EMPTY_STREAM_SLICE_BYTES if self._consecutive_empty_streams > 0 else _INPUT_CHUNK_BYTES
        )
        start = self._input_pos
        end = min(len(self._input_buf), start + slice_size)
        self._input_pos = end
        return self._input_buf[start:end], end

    def _skip_xz_padding(self) -> bool:
        """Consume 4-byte-aligned NUL stream padding per XZ format section 2.2.

        Returns True when another stream begins at ``self._input_buf[self._input_pos:]``,
        or False on clean physical EOF. Raises :class:`ArtifactCompressionError` when
        padding length is not a multiple of 4.
        """
        padding_bytes = 0
        while True:
            if not self._refill_input():
                if padding_bytes % 4 != 0:
                    raise ArtifactCompressionError(
                        "invalid xz stream: stream padding is not 4-byte aligned"
                    )
                return False
            remaining = self._input_buf[self._input_pos :]
            stripped = remaining.lstrip(b"\x00")
            zeros = len(remaining) - len(stripped)
            if zeros:
                padding_bytes += zeros
                self._input_pos += zeros
                self._budget.check_during_span()
            if self._input_pos < len(self._input_buf):
                if padding_bytes % 4 != 0:
                    raise ArtifactCompressionError(
                        "invalid xz stream: stream padding is not 4-byte aligned"
                    )
                return True

    def _handle_stream_eof(self, fed: bytes, input_end: int) -> None:
        unused = cast(bytes, self._decompressor.unused_data)
        if not self._multi_stream:
            if unused or self._input_pos < len(self._input_buf):
                raise ArtifactCompressionError(f"{self._codec_name} file contains trailing data")
            if self._read_source(1):
                raise ArtifactCompressionError(f"{self._codec_name} file contains trailing data")
            self._mark_finished()
            return

        if unused:
            if input_end >= 0 and len(unused) <= len(fed):
                # Rewind O(1) inside the existing chunk without copying the remaining buffer.
                self._input_pos = input_end - len(unused)
            else:
                self._input_buf = unused + self._input_buf[self._input_pos :]
                self._input_pos = 0

        if self._stream_produced_output:
            self._consecutive_empty_streams = 0
        else:
            self._consecutive_empty_streams += 1
        self._stream_produced_output = False

        if self._allow_xz_padding:
            if not self._skip_xz_padding():
                self._mark_finished()
                return
        elif not self._refill_input():
            self._mark_finished()
            return

        self._decompressor = self._factory()

    def _pump(self) -> None:
        started_at = self._budget.begin()
        try:
            step = self._next_compressed_chunk()
            if step is None:
                if not self._decompressor.eof:
                    raise ArtifactCompressionError(f"truncated {self._codec_name} stream")
                self._mark_finished()
                return
            chunk, input_end = step

            remaining = self._max_output_bytes - self._decompressed_read
            # Probe at most one byte when the output ceiling has already been reached so
            # trailing checksum/EOF frames producing zero output bytes still finish cleanly.
            probing_limit = remaining <= 0
            output_limit = 1 if probing_limit else min(_DECOMPRESSED_CHUNK_BYTES, remaining)

            try:
                output = cast(bytes, self._decompressor.decompress(chunk, max_length=output_limit))
            except self._error_types as exc:
                if self._memory_limit_matcher is not None and self._memory_limit_matcher(exc):
                    raise ArtifactDecompressionLimitError(
                        f"{self._codec_name} memory limit exceeded: {exc}"
                    ) from exc
                raise ArtifactCompressionError(f"invalid {self._codec_name} stream: {exc}") from exc

            if probing_limit and output:
                raise ArtifactDecompressionLimitError(
                    f"decompressed content exceeds {self._max_output_bytes} bytes"
                )
            if output:
                self._budget.note_output()
                self._stream_produced_output = True
                self._consecutive_empty_streams = 0
                self._decompressed_read += len(output)
                self._buffer.extend(output)
            if self._decompressor.eof:
                self._handle_stream_eof(chunk, input_end)
        finally:
            self._budget.end(started_at)

    def readinto(self, buffer: Any) -> int:
        if self.closed or self._source is None:
            raise ValueError(f"I/O operation on closed {self._codec_name} stream")
        target = memoryview(buffer).cast("B")
        if not target:
            return 0
        # Standard io.RawIOBase.readinto semantics: pump only while the internal
        # buffer is empty so valid buffered bytes at max_output_bytes are always
        # delivered before probing byte N + 1, and peak heap stays bounded to one chunk.
        while not self._buffer and not self._finished:
            self._pump()
        if not self._buffer:
            return 0
        count = min(len(target), len(self._buffer))
        target[:count] = memoryview(self._buffer)[:count]
        del self._buffer[:count]
        return count

    def close(self) -> None:
        source = self._source
        self._source = None
        try:
            if source is not None:
                source.close()
        finally:
            try:
                self._release_slot()
            finally:
                super().close()


def _open_zlib_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    return _wrap_buffered(
        _BoundedDecompressorReader(
            path,
            codec_name="zlib",
            factory=zlib.decompressobj,
            error_types=(zlib.error,),
            multi_stream=False,
            max_compressed_bytes=max_compressed_bytes,
            max_output_bytes=max_output_bytes,
            max_cpu_seconds=max_cpu_seconds,
        )
    )


def _open_bzip2_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    try:
        bz2_mod = _bz2_module()
    except BaseException:
        _close_if_borrowed(path)
        raise
    return _wrap_buffered(
        _BoundedDecompressorReader(
            path,
            codec_name="bzip2",
            factory=bz2_mod.BZ2Decompressor,
            error_types=(OSError,),
            multi_stream=True,
            max_compressed_bytes=max_compressed_bytes,
            max_output_bytes=max_output_bytes,
            max_cpu_seconds=max_cpu_seconds,
        )
    )


def _is_lzma_memory_limit_error(exc: BaseException) -> bool:
    return "memory" in str(exc).lower()


def _open_xz_binary(
    path: Path | IO[bytes],
    *,
    max_compressed_bytes: int = ARTIFACT_MAX_COMPRESSED_BYTES,
    max_output_bytes: int = ARTIFACT_MAX_DECOMPRESSED_BYTES,
    max_cpu_seconds: float = ARTIFACT_MAX_CPU_SECONDS,
) -> IO[bytes]:
    if max_compressed_bytes <= 0 or max_output_bytes <= 0 or max_cpu_seconds <= 0:
        _close_if_borrowed(path)
        raise ValueError("xz resource bounds must be positive")
    try:
        lzma_mod = _lzma_module()
    except BaseException:
        _close_if_borrowed(path)
        raise
    release_slot = _acquire_high_mem_slot("xz", max_cpu_seconds)

    def _new_xz() -> Any:
        return lzma_mod.LZMADecompressor(
            format=lzma_mod.FORMAT_XZ,
            memlimit=ARTIFACT_MAX_LZMA_MEMLIMIT_BYTES,
        )

    return _wrap_buffered(
        _BoundedDecompressorReader(
            path,
            codec_name="xz",
            factory=_new_xz,
            error_types=(cast(type[BaseException], lzma_mod.LZMAError),),
            multi_stream=True,
            allow_xz_padding=True,
            max_compressed_bytes=max_compressed_bytes,
            max_output_bytes=max_output_bytes,
            max_cpu_seconds=max_cpu_seconds,
            on_release=release_slot,
            memory_limit_matcher=_is_lzma_memory_limit_error,
        )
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
            # HTTP Zstd (RFC 9659 section 3) caps browser decoder windows at 8 MiB,
            # while valid on-disk zstd files (e.g. level 20 single-segment frames)
            # routinely exceed 8 MiB. Disable HTTP Content-Encoding passthrough so
            # /raw serves bounded identity bytes cleanly and ?raw=1&download=1
            # returns unmodified on-disk bytes.
            http_encoding=None,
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

# Derived from registered codecs plus archive and extra compression extensions
# so adding a codec to CODECS can never accidentally allow double-wrapping.
_NON_STREAMABLE_INNER_EXTS: Final[frozenset[str]] = (
    _ARCHIVE_INNER_EXTS | _EXTRA_COMPRESSION_INNER_EXTS | COMPRESSED_SUFFIXES
)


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


def _string_suffix_lower(name: str) -> str:
    """Return the lowercased final extension of *name*, or ``""``.

    Uses pure string indexing (no :class:`Path` allocation) and rejects bare
    trailing dots (``"a."`` -> ``""``) as well as single-segment dotfiles with
    no second extension (``".env"`` -> ``""``) so suffix behavior cannot drift
    across Python ``pathlib`` versions.
    """
    dot = name.rfind(".")
    if dot <= 0 or dot == len(name) - 1:
        return ""
    return name[dot:].lower()


def codec_for_name(path_or_name: str | Path) -> CompressionCodec | None:
    """Return the transparent single-file codec for *path_or_name*, or ``None``.

    Requires a stacked single-file name whose inner filename carries a
    non-empty extension (at least one character after the dot) outside
    multi-file container archives and compression suffixes, or names a known
    extensionless source file (such as ``Makefile.zst``). Multi-file archives
    (``.tar.gz``, ``.tar.zst``), bare files (``blob.zst``), single-segment
    dotfiles without a second extension (``.env.zst``, ``.gitignore.gz``; by
    contrast ``.env.local.zst`` and ``.eslintrc.json.zst`` unwrap), trailing-dot
    names (``a..gz``, ``archive.tar..zst``), and double-compressed names
    (``notes.md.zst.zst``) return ``None``.
    """
    raw = path_or_name if isinstance(path_or_name, str) else os.fspath(path_or_name)
    slash = raw.rfind("/")
    bslash = raw.rfind("\\")
    sep = slash if slash > bslash else bslash
    basename = raw[sep + 1 :] if sep >= 0 else raw
    outer = _string_suffix_lower(basename)
    if not outer:
        return None
    codec = CODECS.get(outer)
    if codec is None:
        return None
    inner_name = basename[: -len(outer)]
    if not inner_name:
        return None
    inner_ext = _string_suffix_lower(inner_name)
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
    codec_suffix: str,
    path_str: str,
    st_dev: int,
    st_ino: int,
    mtime_ns: int,
    ctime_ns: int,
    disk_size: int,
) -> int:
    del st_dev, st_ino, mtime_ns, ctime_ns, disk_size
    codec = CODECS[codec_suffix]
    total = 0
    with codec.opener(Path(path_str)) as source:
        while chunk := source.read(_DECOMPRESSED_CHUNK_BYTES):
            total += len(chunk)
    return total


def clear_uncompressed_size_cache() -> None:
    """Clear the validated compressed-size LRU cache (called on root change)."""
    _uncompressed_size_cached.cache_clear()


def _register_root_cache_callback() -> None:
    from metabrowser import paths_safe

    paths_safe.register_root_callback(clear_uncompressed_size_cache)


_register_root_cache_callback()


def _uncompressed_size(codec: CompressionCodec, path: Path) -> int:
    """Validate and count a compressed stream under the global resource bounds."""
    stat_result = path.stat()
    return _uncompressed_size_cached(
        codec.suffix,
        str(path),
        stat_result.st_dev,
        stat_result.st_ino,
        stat_result.st_mtime_ns,
        stat_result.st_ctime_ns,
        stat_result.st_size,
    )


@dataclass(frozen=True, slots=True)
class ArtifactPath:
    """A path the browser may open as compressed or plain.

    Frozen: equality and hashing key off ``disk_path`` only. Compressed logical
    sizes require a bounded validation scan and are cached by path fingerprint
    including device, inode, mtime, ctime, and size.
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
        return _string_suffix_lower(self.logical_name)

    @property
    def logical_name(self) -> str:
        """Display filename with the compression suffix stripped when present."""
        name = self.disk_path.name
        codec = codec_for_name(name)
        if codec is not None:
            return name[: -len(codec.suffix)]
        return name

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
        max_compressed_bytes: int | None = None,
        max_output_bytes: int | None = None,
        max_cpu_seconds: float | None = None,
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
        max_compressed_bytes: int | None = None,
        max_output_bytes: int | None = None,
        max_cpu_seconds: float | None = None,
    ) -> IO[bytes]:
        """Open as binary, taking ownership of source if it is already open."""
        codec = self.codec
        if codec is not None:
            return codec.opener(
                self.disk_path if source is None else source,
                max_compressed_bytes=(
                    ARTIFACT_MAX_COMPRESSED_BYTES
                    if max_compressed_bytes is None
                    else max_compressed_bytes
                ),
                max_output_bytes=(
                    ARTIFACT_MAX_DECOMPRESSED_BYTES
                    if max_output_bytes is None
                    else max_output_bytes
                ),
                max_cpu_seconds=(
                    ARTIFACT_MAX_CPU_SECONDS if max_cpu_seconds is None else max_cpu_seconds
                ),
            )
        return self.disk_path.open("rb") if source is None else source

    def passthrough_headers(self) -> dict[str, str]:
        """Headers for serving on-disk compressed bytes verbatim to the client.

        Returns ``Content-Encoding: <token>`` + ``Vary: Accept-Encoding`` when
        the codec declares an HTTP content-encoding token (``gzip``); empty
        dict otherwise. The caller is responsible for setting ``Content-Type``
        (typically from :attr:`mime_type`). Pair with :meth:`open_binary` for
        the stream-decompress fallback when the client does not accept that
        encoding or passthrough is disabled under ``--untrusted``.
        """
        encoding = self.http_encoding
        if encoding is not None:
            return {"Content-Encoding": encoding, "Vary": "Accept-Encoding"}
        return {}
