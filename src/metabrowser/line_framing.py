"""Frame complete lines from incremental byte reads before interpreting their content."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LineFrame:
    """One complete line and its half-open byte range including the newline.

    ``data`` contains the bytes before the newline, including any carriage return.
    ``None`` records a skipped oversized line with the same exact byte range.
    """

    start: int
    end: int
    data: bytes | None


class LineFramer:
    """Consume contiguous blocks, retaining at most one bounded partial line."""

    def __init__(self, *, offset: int, max_line_bytes: int) -> None:
        self.offset = offset
        self.committed = offset
        self._limit = max_line_bytes
        self._pending = bytearray()
        self._oversized = False

    def push(self, block: bytes) -> Iterator[LineFrame]:
        """Yield completed lines in byte order. Drain each block before the next."""
        cursor = 0
        while cursor < len(block):
            newline = block.find(b"\n", cursor)
            end = len(block) if newline == -1 else newline
            if not self._oversized:
                if len(self._pending) + end - cursor > self._limit:
                    self._pending.clear()
                    self._oversized = True
                else:
                    self._pending.extend(block[cursor:end])
            if newline == -1:
                break
            cursor = newline + 1
            boundary = self.offset + cursor
            data = None if self._oversized else bytes(self._pending)
            start = self.committed
            self.committed = boundary
            self._pending.clear()
            self._oversized = False
            yield LineFrame(start=start, end=boundary, data=data)
        self.offset += len(block)
