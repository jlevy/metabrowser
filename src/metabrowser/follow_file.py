"""Bounded recent, forward (``after``), and backward (``before``) reads of complete lines in a live file."""

from __future__ import annotations

import asyncio
import hashlib
import os
from collections import deque
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from metabrowser.gz_io import ArtifactPath
from metabrowser.line_framing import LineFrame, LineFramer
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


class FollowChangedError(RuntimeError):
    """The file changed in place while a follow page was being sampled."""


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
    earlier_cursor: str | None = None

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
        return (
            f"v1.{self.scope}.{self.incarnation}.{self.size}.{self.mtime}"
            f".{self.offset}.{self.anchor}.{skip}"
        )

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
        ):
            raise ValueError("Invalid follow cursor.")
        return cursor


def _key(material: bytes) -> str:
    return hashlib.sha256(material).hexdigest()[:16]


def _incarnation(sample: os.stat_result) -> str:
    return _key(f"{sample.st_dev}:{sample.st_ino}".encode())


def _anchor(fd: int, offset: int) -> str:
    head = os.pread(fd, min(offset, ANCHOR_BYTES), 0)
    tail_start = max(0, offset - ANCHOR_BYTES)
    tail = os.pread(fd, offset - tail_start, tail_start)
    return _key(head + b"\x00" + tail)


def _read_exact(fd: int, start: int, length: int) -> bytes:
    chunks: list[bytes] = []
    remaining = length
    pos = start
    while remaining > 0:
        piece = os.pread(fd, remaining, pos)
        if not piece:
            break
        chunks.append(piece)
        pos += len(piece)
        remaining -= len(piece)
    return b"".join(chunks)


def _read_batch(fd: int, start: int, requested: int, *, recent: bool) -> bytes:
    if recent or requested <= FIRST_READ_BYTES:
        return _read_exact(fd, start, requested)
    # Dense continuation reads finish in one small block; larger records double up to PAGE_BYTES.
    chunks: list[bytes] = []
    pos = start
    remaining = requested
    step = FIRST_READ_BYTES
    newlines = 0
    while remaining > 0 and newlines < PAGE_LINES:
        want = min(step, remaining)
        piece = os.pread(fd, want, pos)
        if not piece:
            break
        chunks.append(piece)
        newlines += piece.count(b"\n")
        pos += len(piece)
        remaining -= len(piece)
        step = min(step * 2, PAGE_BYTES)
    return b"".join(chunks)


def _recent_start(block: bytes, previous_byte: bytes | None) -> tuple[int, bool]:
    """Return ``(first_line_offset, cut_mid_line)`` inside *block*."""
    if previous_byte is None or previous_byte == b"\n":
        return 0, False
    newline = block.find(b"\n")
    if newline == -1:
        return len(block), True
    return newline + 1, False


def _decode_frames(frames: deque[LineFrame]) -> list[FollowLine]:
    out: list[FollowLine] = []
    for frame in frames:
        data = frame.data
        text = None if data is None else data.removesuffix(b"\r").decode("utf-8", errors="replace")
        out.append(FollowLine(start=frame.start, end=frame.end, text=text))
    return out


def _read_before_page(
    fd: int,
    scope: str,
    cursor: _Cursor,
    sample: os.stat_result,
    generation: str,
    incarnation: str,
) -> FollowPage:
    size = sample.st_size
    if (
        cursor.incarnation != incarnation
        or size < cursor.size
        or cursor.offset > size
        or _anchor(fd, cursor.offset) != cursor.anchor
    ):
        return _read_page(fd, scope, None, forced_reset=True)

    if cursor.offset == 0:
        resume_cursor = _Cursor(
            scope, incarnation, size, sample.st_mtime_ns, 0, _anchor(fd, 0), None
        )
        return FollowPage(
            generation=generation,
            resume=resume_cursor.encode(),
            lines=[],
            more=size > 0,
            earlier=False,
            reset=False,
            omitted=False,
            earlier_cursor=None,
        )

    read_start = max(0, cursor.offset - PAGE_BYTES)
    requested = cursor.offset - read_start
    previous_byte = os.pread(fd, 1, read_start - 1) if read_start > 0 else None
    read_block = _read_exact(fd, read_start, requested)

    lines: list[FollowLine] = []
    omitted = False
    next_skipping: int | None = None

    if cursor.skipping_start == UNKNOWN_LINE_START:
        # Continuing backward across a single line larger than PAGE_BYTES. Find the
        # newline that ended the preceding line; anything after it belongs to the
        # oversized line already reported once.
        last_nl = read_block.rfind(b"\n")
        if last_nl == -1:
            earliest = read_start
            next_skipping = UNKNOWN_LINE_START if earliest > 0 else None
        else:
            prefix = read_block[: last_nl + 1]
            first, cut = _recent_start(prefix, previous_byte)
            aligned_start = read_start + first
            block = prefix[first:]
            if cut or not block:
                # Immediately preceded by another oversized line (> PAGE_BYTES).
                earliest = read_start
                lines.append(FollowLine(start=read_start, end=read_start + last_nl + 1, text=None))
                next_skipping = UNKNOWN_LINE_START if earliest > 0 else None
            else:
                framer = LineFramer(offset=aligned_start, max_line_bytes=LINE_BYTES)
                retained = deque(framer.push(block), maxlen=PAGE_LINES)
                lines = _decode_frames(retained)
                earliest = lines[0].start if lines else aligned_start
    else:
        first, cut = _recent_start(read_block, previous_byte)
        aligned_start = read_start + first
        block = read_block[first:]
        if cut or not block:
            # The entire preceding PAGE_BYTES window sat inside one oversized line
            # (ending at cursor.offset's trailing newline). Emit one gap marker and
            # advance earliest to read_start so backward paging never wedges.
            lines.append(FollowLine(start=read_start, end=cursor.offset, text=None))
            earliest = read_start
            next_skipping = UNKNOWN_LINE_START if earliest > 0 else None
        else:
            framer = LineFramer(offset=aligned_start, max_line_bytes=LINE_BYTES)
            retained = deque(framer.push(block), maxlen=PAGE_LINES)
            lines = _decode_frames(retained)
            earliest = lines[0].start if lines else aligned_start

    earliest_key = _anchor(fd, earliest)
    end_offset = lines[-1].end if lines else cursor.offset
    end_key = _anchor(fd, end_offset)
    verified = os.fstat(fd)
    changed = sample.st_ctime_ns != verified.st_ctime_ns or generation != stat_result_generation(
        verified
    )
    if changed and (
        verified.st_size <= size
        or os.pread(fd, len(read_block), read_start) != read_block
        or _anchor(fd, cursor.offset) != cursor.anchor
        or _anchor(fd, earliest) != earliest_key
        or (previous_byte is not None and os.pread(fd, 1, read_start - 1) != previous_byte)
    ):
        raise FollowChangedError

    earlier = earliest > 0
    earlier_cursor = (
        _Cursor(
            scope, incarnation, size, sample.st_mtime_ns, earliest, earliest_key, next_skipping
        ).encode()
        if earlier
        else None
    )
    resume_cursor = _Cursor(scope, incarnation, size, sample.st_mtime_ns, end_offset, end_key, None)
    return FollowPage(
        generation=generation,
        resume=resume_cursor.encode(),
        lines=lines,
        more=end_offset < size,
        earlier=earlier,
        reset=False,
        omitted=omitted,
        earlier_cursor=earlier_cursor,
    )


def _read_page(
    fd: int, scope: str, cursor: _Cursor | None, *, forced_reset: bool = False
) -> FollowPage:
    sample = os.fstat(fd)
    generation = stat_result_generation(sample)
    incarnation = _incarnation(sample)
    size = sample.st_size
    reset = forced_reset
    recent = cursor is None
    if cursor is not None and (
        cursor.incarnation != incarnation
        or size < cursor.size
        or (size == cursor.size and sample.st_mtime_ns != cursor.mtime)
        or _anchor(fd, cursor.offset) != cursor.anchor
    ):
        reset = True
        recent = True

    if recent:
        offset = max(0, size - PAGE_BYTES)
        requested = size - offset
        skipping_start: int | None = None
    else:
        assert cursor is not None
        offset = cursor.offset
        requested = min(size - offset, PAGE_BYTES)
        skipping_start = cursor.skipping_start

    read_start = offset
    previous_byte = os.pread(fd, 1, read_start - 1) if recent and read_start else None
    read_block = _read_batch(fd, read_start, requested, recent=recent)
    block = read_block
    earlier = False
    omitted = False
    lines: list[FollowLine] = []
    first_start = read_start
    if recent:
        first, cut = _recent_start(block, previous_byte)
        if cut:
            skipping_start = UNKNOWN_LINE_START
        first_start = offset + first
        earlier = first_start > 0
        offset = first_start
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
        first_start = offset

    end = offset + len(block)
    framer = LineFramer(offset=offset, max_line_bytes=LINE_BYTES)
    if recent:
        retained: deque[LineFrame] = deque(maxlen=PAGE_LINES)
        total_frames = 0
        for frame in framer.push(block):
            total_frames += 1
            retained.append(frame)
            offset = frame.end
        lines = _decode_frames(retained)
        if total_frames > PAGE_LINES:
            earlier = True
    else:
        for frame in framer.push(block):
            if len(lines) == PAGE_LINES:
                break
            data = frame.data
            text = (
                None if data is None else data.removesuffix(b"\r").decode("utf-8", errors="replace")
            )
            lines.append(FollowLine(start=frame.start, end=frame.end, text=text))
            offset = frame.end
    if (recent or len(lines) < PAGE_LINES) and end - offset > LINE_BYTES:
        # Continue seeking the terminator in later bounded pages.
        skipping_start, offset = offset, end
    key = _anchor(fd, offset)
    earlier_cursor: str | None = None
    if earlier:
        earliest = lines[0].start if lines else first_start
        if earliest > 0:
            earlier_cursor = _Cursor(
                scope,
                incarnation,
                size,
                sample.st_mtime_ns,
                earliest,
                _anchor(fd, earliest),
                None,
            ).encode()
        else:
            earlier = False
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
        generation=generation,
        resume=next_cursor.encode(),
        lines=lines,
        more=end < size or (not recent and len(lines) == PAGE_LINES and offset < end),
        earlier=earlier,
        reset=reset,
        omitted=omitted,
        earlier_cursor=earlier_cursor,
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


def _read_fd_page(
    fd: int,
    scope: str,
    *,
    after: str | None = None,
    before: str | None = None,
    decoded_cursor: _Cursor | None = None,
) -> FollowPage:
    if after is not None and before is not None:
        raise ValueError("Cannot pass both 'after' and 'before' follow cursors.")
    cursor = decoded_cursor
    if cursor is None:
        token = before if before is not None else after
        cursor = _Cursor.decode(token) if token is not None else None
        if cursor is not None and cursor.scope != scope:
            raise ValueError("The follow cursor belongs to a different file.")
    if before is not None:
        assert cursor is not None
        sample = os.fstat(fd)
        return _read_before_page(
            fd,
            scope,
            cursor,
            sample,
            stat_result_generation(sample),
            _incarnation(sample),
        )
    return _read_page(fd, scope, cursor)


def _read_live_file(
    directory: FilesystemDirectoryReader,
    identity: str,
    after: str | None,
    before: str | None,
) -> FollowPage:
    if after is not None and before is not None:
        raise ValueError("Cannot pass both 'after' and 'before' follow cursors.")
    scope = _key(repr((directory.root_identity, identity)).encode("utf-8", errors="surrogatepass"))
    token = before if before is not None else after
    cursor = _Cursor.decode(token) if token is not None else None
    if cursor is not None and cursor.scope != scope:
        raise ValueError("The follow cursor belongs to a different file.")
    with _descriptor(directory, identity) as fd:
        return _read_fd_page(fd, scope, after=after, before=before, decoded_cursor=cursor)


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


async def read_live_file(
    identity: str, *, after: str | None = None, before: str | None = None
) -> FollowPage:
    """Read recent, appended (``after``), or preceding (``before``) lines on the active root."""
    directory = _directory_reader()
    session = get_source_session()
    return await session.lease.read(
        asyncio.to_thread(_read_live_file, directory, identity, after, before)
    )


@contextmanager
def open_source_file(identity: str) -> Generator[int]:
    """Open the exact on-disk bytes of a regular file under the active root."""
    with _descriptor(_directory_reader(), identity, raw=True) as fd:
        yield fd
