"""Bounded recent and continuation reads of complete lines in a live file."""

from __future__ import annotations

import asyncio
import hashlib
import os
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from metabrowser.gz_io import ArtifactPath
from metabrowser.line_framing import LineFramer
from metabrowser.source import UnsupportedSourceCapabilityError, get_source_session
from metabrowser.table_source import stat_result_generation

if TYPE_CHECKING:
    from metabrowser.filesystem_directory import FilesystemDirectoryReader

# Match the existing SSE read batch. One request can return at most one batch of
# bytes and one page of records even if a file consists entirely of empty lines.
PAGE_BYTES = 256 * 1024
PAGE_LINES = 200
LINE_BYTES = 64 * 1024
ANCHOR_BYTES = 256
# Begin continuation reads at one block. The dense-record case needs one read;
# larger records grow the read size geometrically within the same page budget.
FIRST_READ_BYTES = 4 * 1024
# A suffix read found the middle of a record with no start in the retained bytes.
UNKNOWN_LINE_START = -1


@dataclass(frozen=True, slots=True)
class FollowLine:
    start: int
    end: int
    text: str | None


@dataclass(frozen=True, slots=True)
class FollowPage:
    generation: str
    resume: str
    lines: list[FollowLine]
    more: bool
    earlier: bool
    reset: bool
    omitted: bool

    def wire(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class _Cursor:
    scope: str
    incarnation: str
    size: int
    mtime: int
    offset: int
    anchor: str
    skipping_start: int | None

    def encode(self) -> str:
        skip = "-" if self.skipping_start is None else str(self.skipping_start)
        return f"v1.{self.scope}.{self.incarnation}.{self.size}.{self.mtime}.{self.offset}.{self.anchor}.{skip}"

    @classmethod
    def decode(cls, value: str) -> _Cursor:
        if len(value) > 160:
            raise ValueError("Invalid follow cursor.")
        try:
            version, scope, incarnation, size, mtime, offset, anchor, skip = value.split(".")
            cursor = cls(
                scope,
                incarnation,
                int(size),
                int(mtime),
                int(offset),
                anchor,
                None if skip == "-" else int(skip),
            )
        except ValueError as exc:
            raise ValueError("Invalid follow cursor.") from exc
        if (
            version != "v1"
            or not 0 <= cursor.offset <= cursor.size
            or (
                cursor.skipping_start is not None
                and not UNKNOWN_LINE_START <= cursor.skipping_start < cursor.offset
            )
            or any(len(part) != 16 for part in (scope, incarnation, anchor))
        ):
            raise ValueError("Invalid follow cursor.")
        return cursor


class FollowChangedError(Exception):
    """The file changed during a bounded read, so the caller can retry."""


def _key(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _anchor(fd: int, offset: int) -> str:
    head = os.pread(fd, min(offset, ANCHOR_BYTES), 0)
    start = max(0, offset - ANCHOR_BYTES)
    return _key(head + os.pread(fd, offset - start, start))


def _recent_start(data: bytes, previous_byte: bytes | None) -> tuple[int, bool]:
    """Keep at most one recent page, dropping an initial cut line."""
    first = 0
    if previous_byte is not None and previous_byte != b"\n":
        newline = data.find(b"\n")
        if newline == -1:
            return len(data), True
        first = newline + 1
    stop = len(data)
    for _ in range(PAGE_LINES + 1):
        newline = data.rfind(b"\n", first, stop)
        if newline == -1:
            return first, False
        stop = newline
    return stop + 1, False


def _read_batch(fd: int, start: int, budget: int, *, recent: bool) -> bytes:
    block = bytearray()
    step = budget if recent else FIRST_READ_BYTES
    newlines = 0
    while len(block) < budget:
        count = min(step, budget - len(block))
        chunk = os.pread(fd, count, start + len(block))
        if len(chunk) != count:
            raise FollowChangedError
        block.extend(chunk)
        if not recent:
            newlines += chunk.count(b"\n")
            if newlines >= PAGE_LINES:
                break
        step *= 2
    return bytes(block)


def _read_page(fd: int, scope: str, cursor: _Cursor | None) -> FollowPage:
    sample = os.fstat(fd)
    generation = stat_result_generation(sample)
    size = sample.st_size
    incarnation = _key(f"{sample.st_dev}:{sample.st_ino}".encode())
    reset = cursor is not None and (
        cursor.incarnation != incarnation
        or size < cursor.size
        or (size == cursor.size and cursor.mtime != sample.st_mtime_ns)
        or cursor.anchor != _anchor(fd, cursor.offset)
    )
    recent = cursor is None or reset
    if recent:
        offset, skipping_start = max(0, size - PAGE_BYTES), None
    else:
        assert cursor is not None
        offset, skipping_start = cursor.offset, cursor.skipping_start
    requested = min(PAGE_BYTES, size - offset)
    read_start = offset
    previous_byte = os.pread(fd, 1, read_start - 1) if recent and read_start else None
    read_block = _read_batch(fd, read_start, requested, recent=recent)
    block = read_block
    earlier = False
    omitted = False
    lines: list[FollowLine] = []
    if recent:
        first, cut = _recent_start(block, previous_byte)
        if cut:
            skipping_start = UNKNOWN_LINE_START
        earlier = offset + first > 0
        offset += first
        block = block[first:]
    elif skipping_start is not None:
        newline = block.find(b"\n")
        first = len(block) if newline == -1 else newline + 1
        offset += first
        block = block[first:]
        if newline != -1:
            if skipping_start == UNKNOWN_LINE_START:
                omitted = True
            else:
                lines.append(FollowLine(start=skipping_start, end=offset, text=None))
            skipping_start = None

    end = offset + len(block)
    framer = LineFramer(offset=offset, max_line_bytes=LINE_BYTES)
    for frame in framer.push(block):
        if len(lines) == PAGE_LINES:
            break
        data = frame.data
        text = None if data is None else data.removesuffix(b"\r").decode("utf-8", errors="replace")
        lines.append(FollowLine(start=frame.start, end=frame.end, text=text))
        offset = frame.end
    if len(lines) < PAGE_LINES and end - offset > LINE_BYTES:
        # Continue seeking the terminator in later bounded pages.
        skipping_start, offset = offset, end
    key = _anchor(fd, offset)
    verified = os.fstat(fd)
    changed = sample.st_ctime_ns != verified.st_ctime_ns or generation != stat_result_generation(
        verified
    )
    # Growth past the sampled EOF can coexist with a stable page. Keep the sampled
    # generation so registering its watch still asks for the unread append.
    if changed and (
        verified.st_size <= size
        or os.pread(fd, len(read_block), read_start) != read_block
        or _anchor(fd, offset) != key
        or (not recent and cursor is not None and _anchor(fd, cursor.offset) != cursor.anchor)
        or (previous_byte is not None and os.pread(fd, 1, read_start - 1) != previous_byte)
    ):
        raise FollowChangedError
    next_cursor = _Cursor(scope, incarnation, size, sample.st_mtime_ns, offset, key, skipping_start)
    return FollowPage(
        generation,
        next_cursor.encode(),
        lines,
        end < size or (len(lines) == PAGE_LINES and offset < end),
        earlier,
        reset,
        omitted,
    )


@contextmanager
def _descriptor(
    directory: FilesystemDirectoryReader, identity: str, *, raw: bool = False
) -> Generator[int]:
    parts = directory.parse(identity)
    if not parts or (not raw and ArtifactPath(Path(os.fsdecode(parts[-1]))).is_compressed):
        raise FileNotFoundError(identity)
    with directory.open_regular(parts) as fd:
        yield fd


def _read_live_file(
    directory: FilesystemDirectoryReader, identity: str, token: str | None
) -> FollowPage:
    scope = _key(repr((directory.root_identity, identity)).encode("utf-8", errors="surrogatepass"))
    cursor = _Cursor.decode(token) if token is not None else None
    if cursor is not None and cursor.scope != scope:
        raise ValueError("The follow cursor belongs to a different file.")
    with _descriptor(directory, identity) as fd:
        return _read_page(fd, scope, cursor)


def _directory_reader() -> FilesystemDirectoryReader:
    if os.name != "posix":
        raise UnsupportedSourceCapabilityError("filesystem")

    from metabrowser.filesystem_directory import FilesystemDirectoryReader

    directory = get_source_session().content.directory_reader()
    if not isinstance(directory, FilesystemDirectoryReader):
        raise UnsupportedSourceCapabilityError("filesystem")
    return directory


@contextmanager
def open_follow_file(identity: str) -> Generator[int]:
    """Open a canonical, uncompressed regular file under the served root.

    For bounded positional reads in a synchronous data hook. The descriptor is
    valid only within this context, and directory traversal never follows links.
    """
    with _descriptor(_directory_reader(), identity) as fd:
        yield fd


async def read_live_file(identity: str, *, after: str | None = None) -> FollowPage:
    """Read recent lines or resume on the current filesystem subject's path."""
    directory = _directory_reader()
    session = get_source_session()
    return await session.lease.read(asyncio.to_thread(_read_live_file, directory, identity, after))


@contextmanager
def open_source_file(identity: str) -> Generator[int]:
    """Open the exact on-disk bytes of a regular file under the active root."""
    with _descriptor(_directory_reader(), identity, raw=True) as fd:
        yield fd
