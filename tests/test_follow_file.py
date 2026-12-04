"""Exercise resume and reset across reads of a changing byte source."""

from __future__ import annotations

from types import SimpleNamespace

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
    resumed = file.read(first.cursor)
    assert [line.text for line in resumed.lines] == ["βeta", "final"]
    assert [line.start for line in resumed.lines] == [6, 13]
    assert file.read(resumed.cursor).lines == []
    assert not resumed.reset


def test_restart_marks_rewrites_and_replacement(monkeypatch: pytest.MonkeyPatch) -> None:
    file = memory_file(monkeypatch, b"old\n")
    first = file.read()
    file.put(b"new\n")
    rewritten = file.read(first.cursor)
    assert rewritten.reset
    assert [line.text for line in rewritten.lines] == ["new"]
    file.inode += 1
    replaced = file.read(rewritten.cursor)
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
    page = file.read(first.cursor)
    assert page.more
    assert [line.text for line in page.lines] == ["d", "e"]
    tail = file.read(page.cursor)
    assert [line.text for line in tail.lines] == ["f"]
    file.put(file.contents + b"x" * 20 + b"\nkept\n")
    oversized = file.read(tail.cursor)
    assert oversized.omitted
    assert oversized.more
    recovered = file.read(oversized.cursor)
    assert [line.text for line in recovered.lines] == ["kept"]
