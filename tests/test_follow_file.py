"""Exercise recent, forward, backward, and reset reads of a changing byte source."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from metabrowser import follow_file
from metabrowser.source import (
    AttachedFilesystemSubject,
    source_for_read,
)


class MemoryFile:
    def __init__(self, contents: bytes) -> None:
        self.contents = contents
        self.inode = 3
        self.modified = 100

    def stat(self, _descriptor: int) -> SimpleNamespace:
        return SimpleNamespace(
            st_dev=2,
            st_ino=self.inode,
            st_size=len(self.contents),
            st_mtime_ns=self.modified,
            st_ctime_ns=self.modified,
        )

    def pread(self, _descriptor: int, count: int, offset: int) -> bytes:
        return self.contents[offset : offset + count]

    def read(
        self, *, after: str | None = None, before: str | None = None
    ) -> follow_file.FollowPage:
        return follow_file._read_fd_page(4, "0123456789abcdef", after=after, before=before)

    def put(self, data: bytes) -> None:
        self.contents = data
        self.modified += 1


def memory_file(monkeypatch: pytest.MonkeyPatch, contents: bytes) -> MemoryFile:
    file = MemoryFile(contents)
    monkeypatch.setattr(follow_file, "os", SimpleNamespace(fstat=file.stat, pread=file.pread))
    return file


def test_resume_uses_complete_byte_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    original = "alpha\nβ".encode()
    file = memory_file(monkeypatch, original)
    first = file.read()
    assert [line.text for line in first.lines] == ["alpha"]
    assert first.earlier is False
    assert first.earlier_cursor is None
    file.put(original + b"eta\r\nfinal\n")
    resumed = file.read(after=first.resume)
    assert [line.text for line in resumed.lines] == ["βeta", "final"]
    assert [line.start for line in resumed.lines] == [6, 13]
    assert file.read(after=resumed.resume).lines == []
    assert not resumed.reset


def test_restart_marks_rewrites_and_replacement(monkeypatch: pytest.MonkeyPatch) -> None:
    file = memory_file(monkeypatch, b"old\n")
    first = file.read()
    file.put(b"new\n")
    rewritten = file.read(after=first.resume)
    assert rewritten.reset
    assert [line.text for line in rewritten.lines] == ["new"]
    file.inode += 1
    replaced = file.read(after=rewritten.resume)
    assert replaced.reset


def test_resume_bounds_backlog_and_reports_gaps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(follow_file, "PAGE_LINES", 2)
    monkeypatch.setattr(follow_file, "PAGE_BYTES", 16)
    monkeypatch.setattr(follow_file, "LINE_BYTES", 8)
    file = memory_file(monkeypatch, b"a\nb\nc\n")
    first = file.read()
    assert first.earlier
    assert first.earlier_cursor is not None
    assert [line.text for line in first.lines] == ["b", "c"]
    file.put(file.contents + b"d\ne\nf\n")
    page = file.read(after=first.resume)
    assert page.more
    assert [line.text for line in page.lines] == ["d", "e"]
    tail = file.read(after=page.resume)
    assert [line.text for line in tail.lines] == ["f"]
    start = len(file.contents)
    file.put(file.contents + b"x" * 20 + b"\nkept\n")
    oversized = file.read(after=tail.resume)
    assert oversized.lines == []
    assert oversized.more
    recovered = file.read(after=oversized.resume)
    assert recovered.lines[0] == follow_file.FollowLine(start, start + 21, None)
    assert [line.text for line in recovered.lines[1:]] == ["kept"]


def test_before_cursor_pages_backward_to_start_of_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(follow_file, "PAGE_LINES", 2)
    monkeypatch.setattr(follow_file, "PAGE_BYTES", 64)
    file = memory_file(monkeypatch, b"line1\nline2\nline3\nline4\nline5\n")
    recent = file.read()
    assert [line.text for line in recent.lines] == ["line4", "line5"]
    assert recent.earlier is True
    assert recent.earlier_cursor is not None

    mid = file.read(before=recent.earlier_cursor)
    assert [line.text for line in mid.lines] == ["line2", "line3"]
    assert mid.earlier is True
    assert mid.earlier_cursor is not None
    assert mid.reset is False

    oldest = file.read(before=mid.earlier_cursor)
    assert [line.text for line in oldest.lines] == ["line1"]
    assert oldest.earlier is False
    assert oldest.earlier_cursor is None
    assert oldest.reset is False


def test_before_cursor_resets_when_file_is_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(follow_file, "PAGE_LINES", 2)
    file = memory_file(monkeypatch, b"a\nb\nc\nd\n")
    recent = file.read()
    assert recent.earlier_cursor is not None
    file.inode += 1
    file.put(b"fresh1\nfresh2\n")
    after_replace = file.read(before=recent.earlier_cursor)
    assert after_replace.reset is True
    assert [line.text for line in after_replace.lines] == ["fresh1", "fresh2"]


def test_before_cursor_crosses_oversized_lines_without_wedging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(follow_file, "PAGE_LINES", 4)
    monkeypatch.setattr(follow_file, "PAGE_BYTES", 32)
    monkeypatch.setattr(follow_file, "LINE_BYTES", 16)
    # One oversized line spanning > 3 * PAGE_BYTES between "head" and "tail".
    file = memory_file(monkeypatch, b"head\n" + b"x" * 100 + b"\ntail\n")
    recent = file.read()
    assert [line.text for line in recent.lines] == ["tail"]
    assert recent.earlier is True
    assert recent.earlier_cursor is not None

    collected: list[str | None] = []
    cursor: str | None = recent.earlier_cursor
    steps = 0
    while cursor is not None:
        steps += 1
        assert steps <= 10, "backward paging wedged on oversized line"
        page = file.read(before=cursor)
        assert page.reset is False
        collected = [line.text for line in page.lines] + collected
        cursor = page.earlier_cursor
    # Exactly one omitted gap marker for the 100-byte line, preceded by "head".
    assert collected == ["head", None]


def test_blank_line_burst_retains_only_page_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    file = memory_file(monkeypatch, b"\n" * (64 * 1024))
    page = file.read()
    assert len(page.lines) == follow_file.PAGE_LINES
    assert page.earlier is True
    assert page.earlier_cursor is not None
    prev = file.read(before=page.earlier_cursor)
    assert len(prev.lines) == follow_file.PAGE_LINES
    assert prev.lines[-1].end == page.lines[0].start


def test_rejects_both_after_and_before_or_cross_file_cursor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    file = memory_file(monkeypatch, b"a\nb\nc\n")
    first = file.read()
    with pytest.raises(ValueError, match="Cannot pass both"):
        file.read(after=first.resume, before=first.resume)

    with pytest.raises(ValueError, match="different file"):
        follow_file._read_fd_page(4, "fedcba9876543210", after=first.resume)


@pytest.mark.parametrize("rewrite", [False, True])
def test_concurrent_append_preserves_unread_generation(
    monkeypatch: pytest.MonkeyPatch, rewrite: bool
) -> None:
    file = MemoryFile(b"before\n")
    sampled = cast(os.stat_result, file.stat(4))
    reads = 0

    def pread(descriptor: int, count: int, offset: int) -> bytes:
        nonlocal reads
        reads += 1
        data = file.pread(descriptor, count, offset)
        if reads == 1:
            file.put(b"rebuilt\n" if rewrite else b"before\nafter\n")
        return data

    monkeypatch.setattr(follow_file, "os", SimpleNamespace(fstat=file.stat, pread=pread))
    if rewrite:
        with pytest.raises(follow_file.FollowChangedError):
            follow_file._read_fd_page(4, "0123456789abcdef")
    else:
        page = follow_file._read_fd_page(4, "0123456789abcdef")
        assert page.generation == follow_file.stat_result_generation(sampled)
        assert [line.text for line in page.lines] == ["before"]
        # Subsequent read sees the concurrently appended line.
        monkeypatch.setattr(follow_file, "os", SimpleNamespace(fstat=file.stat, pread=file.pread))
        next_page = file.read(after=page.resume)
        assert [line.text for line in next_page.lines] == ["after"]


def test_read_live_file_rejects_symlinks_compressed_and_fifos(tmp_path: Path) -> None:
    regular = tmp_path / "app.log"
    regular.write_text("one\ntwo\n", encoding="utf-8")
    link = tmp_path / "alias.log"
    link.symlink_to(regular)
    gz = tmp_path / "packed.log.gz"
    gz.write_bytes(b"\x1f\x8b")
    fifo = tmp_path / "pipe.log"
    os.mkfifo(fifo)

    async def exercise() -> None:
        with source_for_read(AttachedFilesystemSubject(tmp_path)):
            page = await follow_file.read_live_file("app.log")
            assert [line.text for line in page.lines] == ["one", "two"]

            with pytest.raises(OSError):
                await follow_file.read_live_file("packed.log.gz")

            with pytest.raises(OSError):
                await follow_file.read_live_file("alias.log")

            with pytest.raises(OSError):
                await follow_file.read_live_file("pipe.log")

    asyncio.run(exercise())
