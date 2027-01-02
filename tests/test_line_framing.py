"""Bounded line framing for live and replay readers."""

from __future__ import annotations

from metabrowser.line_framing import LineFrame, LineFramer


def test_lines_keep_offsets_and_wait_for_the_whole_utf8_record() -> None:
    reader = LineFramer(offset=11, max_line_bytes=16)
    record = "é🙂\r\n".encode()
    assert list(reader.push(record[:3])) == []
    assert reader.offset == 14
    assert reader.committed == 11

    assert list(reader.push(record[3:] + b"\nnext")) == [
        LineFrame(11, 19, record[:-1]),
        LineFrame(19, 20, b""),
    ]
    assert reader.committed == 20
    assert list(reader.push(b"\n")) == [LineFrame(20, 25, b"next")]


def test_oversized_line_reports_one_gap_and_the_following_line() -> None:
    reader = LineFramer(offset=0, max_line_bytes=4)
    assert list(reader.push(b"1234")) == []
    for _ in range(10):
        assert list(reader.push(b"1234567")) == []
        assert len(reader._pending) <= 4
        assert reader.committed == 0

    assert list(reader.push(b"\nok\n1234\n")) == [
        LineFrame(0, 75, None),
        LineFrame(75, 78, b"ok"),
        LineFrame(78, 83, b"1234"),
    ]
