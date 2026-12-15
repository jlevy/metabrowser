"""Exercise resume and reset across reads of a changing byte source."""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import cast

import pytest

from metabrowser import follow_file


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

    def read(self, after: str | None = None) -> follow_file.FollowPage:
        cursor = follow_file._Cursor.decode(after) if after is not None else None
        return follow_file._read_page(4, "0123456789abcdef", cursor)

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
    file.put(original + b"eta\r\nfinal\n")
    resumed = file.read(first.resume)
    assert [line.text for line in resumed.lines] == ["βeta", "final"]
    assert [line.start for line in resumed.lines] == [6, 13]
    assert file.read(resumed.resume).lines == []
    assert not resumed.reset


def test_restart_marks_rewrites_and_replacement(monkeypatch: pytest.MonkeyPatch) -> None:
    file = memory_file(monkeypatch, b"old\n")
    first = file.read()
    file.put(b"new\n")
    rewritten = file.read(first.resume)
    assert rewritten.reset
    assert [line.text for line in rewritten.lines] == ["new"]
    file.inode += 1
    replaced = file.read(rewritten.resume)
    assert replaced.reset


def test_resume_bounds_backlog_and_reports_gaps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(follow_file, "PAGE_LINES", 2)
    monkeypatch.setattr(follow_file, "PAGE_BYTES", 16)
    monkeypatch.setattr(follow_file, "LINE_BYTES", 8)
    file = memory_file(monkeypatch, b"a\nb\nc\n")
    first = file.read()
    assert first.earlier
    assert [line.text for line in first.lines] == ["b", "c"]
    file.put(file.contents + b"d\ne\nf\n")
    page = file.read(first.resume)
    assert page.more
    assert [line.text for line in page.lines] == ["d", "e"]
    tail = file.read(page.resume)
    assert [line.text for line in tail.lines] == ["f"]
    start = len(file.contents)
    file.put(file.contents + b"x" * 20 + b"\nkept\n")
    oversized = file.read(tail.resume)
    assert oversized.lines == []
    assert oversized.more
    recovered = file.read(oversized.resume)
    assert recovered.lines[0] == follow_file.FollowLine(start, start + 21, None)
    assert [line.text for line in recovered.lines[1:]] == ["kept"]


@pytest.mark.parametrize("rewrite", [False, True])
def test_a_concurrent_append_preserves_its_unread_generation(
    monkeypatch: pytest.MonkeyPatch, rewrite: bool
) -> None:
    file = MemoryFile(b"before\n")
    sampled = cast(os.stat_result, file.stat(4))
    reads = 0

    def stat(fd: int) -> SimpleNamespace:
        nonlocal reads
        reads += 1
        if reads == 2:
            file.put((b"edited\n" if rewrite else file.contents) + b"append\n")
        return file.stat(fd)

    monkeypatch.setattr(follow_file, "os", SimpleNamespace(fstat=stat, pread=file.pread))
    if rewrite:
        with pytest.raises(follow_file.FollowChangedError):
            file.read()
        return

    initial = file.read()
    assert [line.text for line in initial.lines] == ["before"]
    assert initial.generation == follow_file.stat_result_generation(sampled)
    assert [line.text for line in file.read(initial.resume).lines] == ["append"]


def test_dense_continuations_stop_reading_when_the_page_is_full(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    file = MemoryFile(b"a\n")
    bytes_read = 0

    def read(fd: int, count: int, offset: int) -> bytes:
        nonlocal bytes_read
        bytes_read += count
        return file.pread(fd, count, offset)

    monkeypatch.setattr(follow_file, "os", SimpleNamespace(fstat=file.stat, pread=read))
    initial = file.read()
    file.put(b"a\n" * follow_file.PAGE_BYTES)
    bytes_read = 0
    page = file.read(initial.resume)
    assert len(page.lines) == follow_file.PAGE_LINES
    assert page.more
    assert bytes_read < follow_file.PAGE_BYTES // 10


def test_growth_rechecks_the_boundary_of_an_existing_continuation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    file = memory_file(monkeypatch, b"old\n")
    initial = file.read()
    file.put(b"old\nsame\n")

    def rewrite_before_read(fd: int, count: int, offset: int) -> bytes:
        if offset == 4 and count == 5:
            file.put(b"new\nsame\nlate\n")
        return file.pread(fd, count, offset)

    monkeypatch.setattr(
        follow_file, "os", SimpleNamespace(fstat=file.stat, pread=rewrite_before_read)
    )
    with pytest.raises(follow_file.FollowChangedError):
        file.read(initial.resume)


def test_growth_rechecks_the_byte_before_a_recent_suffix(monkeypatch: pytest.MonkeyPatch) -> None:
    original = b"123\nabc\n"
    file = memory_file(monkeypatch, original)
    monkeypatch.setattr(follow_file, "PAGE_BYTES", 4)

    def rewrite_after_boundary(fd: int, count: int, offset: int) -> bytes:
        data = file.pread(fd, count, offset)
        if offset == 3 and count == 1 and file.contents == original:
            file.put(b"1234abc\nnext\n")
        return data

    monkeypatch.setattr(
        follow_file, "os", SimpleNamespace(fstat=file.stat, pread=rewrite_after_boundary)
    )
    with pytest.raises(follow_file.FollowChangedError):
        file.read()
