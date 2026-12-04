"""Bounded recent and continuation reads of complete lines in a live file."""

from __future__ import annotations

import asyncio
import hashlib
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from metabrowser.filesystem_directory import FilesystemDirectoryReader
from metabrowser.gz_io import ArtifactPath
from metabrowser.line_framing import LineFramer
from metabrowser.source import UnsupportedSourceCapabilityError, get_source_session
from metabrowser.table_source import stat_result_generation

# Match the existing SSE read batch. One request can return at most one batch of
# bytes and one page of records even if a file consists entirely of empty lines.
PAGE_BYTES = 256 * 1024
PAGE_LINES = 200
LINE_BYTES = 64 * 1024
ANCHOR_BYTES = 256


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
    skipping: bool

    def encode(self) -> str:
        return f"v1.{self.scope}.{self.incarnation}.{self.size}.{self.mtime}.{self.offset}.{self.anchor}.{int(self.skipping)}"

    @classmethod
    def decode(cls, value: str) -> _Cursor:
        if len(value) > 160:
            raise ValueError("Invalid follow cursor.")
        try:
            version, scope, incarnation, size, mtime, offset, anchor, skip = value.split(".")
            cursor = cls(
                scope, incarnation, int(size), int(mtime), int(offset), anchor, skip == "1"
            )
        except ValueError as exc:
            raise ValueError("Invalid follow cursor.") from exc
        if (
            version != "v1"
            or skip not in ("0", "1")
            or not 0 <= cursor.offset <= cursor.size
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


def _recent_start(fd: int, data: bytes, offset: int) -> tuple[int, bool]:
    """Keep at most one recent page, dropping an initial cut line."""
    first = 0
    if offset and os.pread(fd, 1, offset - 1) != b"\n":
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
        offset, skipping = max(0, size - PAGE_BYTES), False
    else:
        assert cursor is not None
        offset, skipping = cursor.offset, cursor.skipping
    requested = min(PAGE_BYTES, size - offset)
    block = os.pread(fd, requested, offset)
    if len(block) != requested:
        raise FollowChangedError
    earlier = False
    if recent:
        first, skipping = _recent_start(fd, block, offset)
        earlier = offset + first > 0
        offset += first
        block = block[first:]
    elif skipping:
        newline = block.find(b"\n")
        first = len(block) if newline == -1 else newline + 1
        offset += first
        block = block[first:]
        skipping = newline == -1

    lines: list[FollowLine] = []
    omitted = False
    end = offset + len(block)
    framer = LineFramer(offset=offset, max_line_bytes=LINE_BYTES)
    for frame in framer.push(block):
        data = frame.data
        text = None if data is None else data.removesuffix(b"\r").decode("utf-8", errors="replace")
        lines.append(FollowLine(start=frame.start, end=frame.end, text=text))
        if len(lines) == PAGE_LINES:
            break
    offset = framer.committed
    if len(lines) < PAGE_LINES and end - offset > LINE_BYTES:
        # Continue seeking the terminator in later bounded pages.
        omitted = True
        offset, skipping = end, True
    key = _anchor(fd, offset)
    verified = os.fstat(fd)
    if sample.st_ctime_ns != verified.st_ctime_ns or generation != stat_result_generation(verified):
        raise FollowChangedError
    next_cursor = _Cursor(scope, incarnation, size, sample.st_mtime_ns, offset, key, skipping)
    return FollowPage(
        generation,
        next_cursor.encode(),
        lines,
        end < size or (len(lines) == PAGE_LINES and offset < end),
        earlier,
        reset,
        omitted,
    )


def _read_live_file(
    directory: FilesystemDirectoryReader, identity: str, token: str | None
) -> FollowPage:
    parts = directory.parse(identity)
    if not parts or ArtifactPath(Path(os.fsdecode(parts[-1]))).is_compressed:
        raise FileNotFoundError(identity)
    scope = _key(repr((directory.root_identity, identity)).encode("utf-8", errors="surrogatepass"))
    cursor = _Cursor.decode(token) if token is not None else None
    if cursor is not None and cursor.scope != scope:
        raise ValueError("The follow cursor belongs to a different file.")
    with directory.open_regular(parts) as fd:
        return _read_page(fd, scope, cursor)


async def read_live_file(identity: str, *, after: str | None = None) -> FollowPage:
    """Read recent lines or resume on the current filesystem subject's path."""
    session = get_source_session()
    directory = session.content.directory_reader()
    if not isinstance(directory, FilesystemDirectoryReader):
        raise UnsupportedSourceCapabilityError("filesystem")
    return await session.lease.read(asyncio.to_thread(_read_live_file, directory, identity, after))
