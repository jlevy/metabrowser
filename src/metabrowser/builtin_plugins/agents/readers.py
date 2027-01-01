"""Bounded readers shared by the providers: JSONL files and read-only SQLite.

Nothing here reads past a byte budget, and every SQLite database opens read-only. A
provider checks a table's columns with :func:`check_table` instead of assuming them,
because both agents' schemas change faster than Metabrowser releases.
"""

from __future__ import annotations

import errno
import json
import os
import re
import sqlite3
import stat
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from metabrowser.plugin_api import (
    ArtifactCompressionError,
    ArtifactPath,
    GuestSqliteError,
    GuestSqliteResult,
    GuestSqliteStatement,
    query_guest_sqlite,
)

from .model import DriftCollector

# The most bytes of one transcript or rollout a summary or stream reads. A transcript
# line is read whole, so a budget is checked between lines. Measured on the maintainer's
# machine (see `catalog.py`, "Measurements"): the largest of 2,404 real Claude Code
# transcripts is 144,197,868 bytes (137.5 MiB; the median is 1.9 MB and the 99th
# percentile 20 MB) and none was cut. Summarizing the largest ones ran at 20 to 36 MB/s
# under heavy load, so a read at this limit takes at most about 13 s. The limit is 256 MiB,
# 1.8 times the largest transcript, which leaves room to grow while keeping one read to
# seconds. A Codex rollout read only when its history store has no rows can exceed it (the
# largest real rollout is 514 MB, which the history store replaces); that read is cut and
# reported as truncated.
MAX_READ_BYTES: Final = 256 * 1024 * 1024

# How much of each end of a file the fast pass reads for its first and last records.
EDGE_BYTES: Final = 64 * 1024

# Hardening limits applied to every guest SQLite read executed in the isolated
# ``metabrowser.sqlite_readers`` subprocess pool. Value max admits Codex's 1 MiB UTF-8
# item cap with margin; opcode and wall-clock budgets admit the largest measured Codex
# store (22k threads / 27k items) while stopping adversarial schemas or runaway queries.
SQLITE_VALUE_MAX_BYTES: Final = 8 * 1024 * 1024
_SQLITE_OPCODE_BUDGET: Final = 50_000_000
_SQLITE_DEADLINE_SECONDS: Final = 15.0
_SQLITE_SIDECARS: Final = ("-wal", "-shm", "-journal")


def open_regular(path: Path) -> int:
    """Open *path* read-only without following symlinks or blocking on a FIFO.

    Refuses anything other than a regular file. The caller owns the returned descriptor.
    """

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(path))
    except BaseException:
        os.close(fd)
        raise
    return fd


# The longest single line a reader materializes. A longer line is skipped, counted as an
# invalid record, and still counts against the byte budget, so one huge line or a gzip
# stream with no newline cannot grow memory past the budget.
MAX_LINE_BYTES: Final = 16 * 1024 * 1024

# What a summary must not carry. Each pattern replaces a secret-looking value, applied
# before a summary is clipped so a cut cannot leave half of a token behind.
_REDACTIONS: Final = (
    (re.compile(r"(?i)\b(authorization\s*[:=]\s*)(?:bearer\s+)?[^\s\"']+"), r"\1[redacted]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [redacted]"),
    (
        re.compile(
            r"(?i)\b([\w-]*(?:key|token|password|passwd|secret))\s*[=:]\s*(\"[^\"]*\"|'[^']*'|[^\s\"']+)"
        ),
        r"\1=[redacted]",
    ),
    (
        re.compile(r"(?i)(--[\w-]*(?:token|password|passwd|secret|key))[ =]+[^\s\"']+"),
        r"\1 [redacted]",
    ),
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), "[redacted]"),
    (
        re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{40,}\b"),
        "[redacted]",
    ),
    (
        re.compile(
            r"(?<![A-Za-z0-9+/])(?=[A-Za-z0-9+/]*\d)(?=[A-Za-z0-9+/]*[A-Za-z])[A-Za-z0-9+/]{40,}={0,2}"
        ),
        "[redacted]",
    ),
)


def redact(text: str) -> str:
    """*text* with credential-looking values replaced by ``[redacted]``."""

    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def clip(text: str, limit: int = 120) -> str:
    """The first line of *text*, redacted, cut to *limit* characters."""

    first = text.strip().split("\n", 1)[0]
    line = redact(first)
    return line if len(line) <= limit else line[: limit - 1] + "…"


def as_dict(value: object) -> dict[str, object] | None:
    return {str(k): v for k, v in value.items()} if isinstance(value, dict) else None  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType, reportUnknownMemberType]


def as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]


def as_str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def as_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def read_small_json(path: Path, limit: int = 64 * 1024) -> dict[str, object] | None:
    """A small JSON object file, or ``None`` when absent, large, or not an object."""

    try:
        fd = open_regular(path)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as handle:
            raw = handle.read(limit + 1)
    except OSError:
        return None
    if len(raw) > limit:
        return None
    try:
        return as_dict(json.loads(raw))
    except ValueError:
        return None


@dataclass(slots=True)
class JsonlReader:
    """Iterate a JSONL file as (line number, object or ``None``), within a byte budget.

    ``None`` stands for a line that is not a JSON object. ``truncated`` is set when the
    budget ended the read. Compressed ``.gz`` and ``.zst`` files are decompressed on the
    fly through :class:`ArtifactPath` and the budget counts decompressed bytes.
    """

    path: Path
    budget: int = MAX_READ_BYTES
    truncated: bool = False

    def __iter__(self) -> Iterator[tuple[int, dict[str, object] | None]]:
        spent = 0
        number = 0
        try:
            fd = open_regular(self.path)
            with os.fdopen(fd, "rb") as raw_handle:
                artifact = ArtifactPath(self.path)
                stream = (
                    artifact.open_binary(
                        source=raw_handle,
                        max_output_bytes=self.budget,
                    )
                    if artifact.is_compressed
                    else raw_handle
                )
                with stream as handle:
                    while True:
                        line = handle.readline(MAX_LINE_BYTES + 1)
                        if not line:
                            return
                        number += 1
                        spent += len(line)
                        oversize = len(line) > MAX_LINE_BYTES and not line.endswith(b"\n")
                        while oversize:
                            rest = handle.readline(MAX_LINE_BYTES)
                            spent += len(rest)
                            if spent > self.budget:
                                self.truncated = True
                                return
                            oversize = bool(rest) and not rest.endswith(b"\n")
                        if spent > self.budget:
                            self.truncated = True
                            return
                        if len(line) > MAX_LINE_BYTES:
                            yield number, None
                            continue
                        text = line.strip()
                        if text:
                            yield number, _decode_line(text)
        except (OSError, EOFError, ArtifactCompressionError):
            self.truncated = True


def _decode_line(text: bytes) -> dict[str, object] | None:
    try:
        return as_dict(json.loads(text))
    except (ValueError, RecursionError):
        return None


def edge_records(path: Path) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The records in the first and last :data:`EDGE_BYTES` of a plain JSONL file.

    A partial line at a cut is dropped, so a record is returned only whole. The two lists
    may overlap on a small file. Returns empty lists for an unreadable file.
    """

    try:
        fd = open_regular(path)
        with os.fdopen(fd, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            head = handle.read(EDGE_BYTES)
            tail_lines: list[bytes] = []
            if size > EDGE_BYTES:
                start = size - EDGE_BYTES
                handle.seek(start - 1)
                tail = handle.read(EDGE_BYTES + 1)
                # The tail starts mid-line unless the byte before it ends a line.
                tail_lines = tail[1:].split(b"\n") if tail[:1] == b"\n" else tail.split(b"\n")[1:]
    except OSError:
        return [], []
    head_lines = head.split(b"\n")
    if size > EDGE_BYTES:
        head_lines = head_lines[:-1]  # the last line is cut, or empty after a newline
    else:
        tail_lines = head_lines
    return _decode(head_lines), _decode(tail_lines)


def _decode(lines: list[bytes]) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        record = _decode_line(text)
        if record is not None:
            records.append(record)
    return records


class GuestCursor:
    """In-memory row cursor returned by :class:`GuestSqliteConnection`."""

    __slots__ = ("_index", "_rows")

    def __init__(self, rows: tuple[tuple[object, ...], ...]) -> None:
        self._rows = rows
        self._index = 0

    def fetchone(self) -> tuple[object, ...] | None:
        if self._index >= len(self._rows):
            return None
        row = self._rows[self._index]
        self._index += 1
        return row

    def fetchall(self) -> list[tuple[object, ...]]:
        remaining = list(self._rows[self._index :])
        self._index = len(self._rows)
        return remaining

    def fetchmany(self, size: int = 1) -> list[tuple[object, ...]]:
        end = min(len(self._rows), self._index + max(0, size))
        chunk = list(self._rows[self._index : end])
        self._index = end
        return chunk

    def __iter__(self) -> Iterator[tuple[object, ...]]:
        while self._index < len(self._rows):
            row = self._rows[self._index]
            self._index += 1
            yield row

    def close(self) -> None:
        self._index = len(self._rows)


class GuestSqliteConnection:
    """Read-only handle over an external SQLite database executed in ``sqlite_readers``.

    Every statement runs in a short transaction inside an isolated ``python -I`` reader
    subprocess through :func:`metabrowser.plugin_api.query_guest_sqlite`, so the server
    process never holds an open SQLite handle or POSIX lock on another application's
    database.
    """

    __slots__ = ("_deadline_seconds", "path")

    def __init__(self, path: Path, *, deadline_seconds: float = _SQLITE_DEADLINE_SECONDS) -> None:
        self.path = path
        self._deadline_seconds = deadline_seconds

    def batch(
        self,
        statements: Sequence[GuestSqliteStatement],
        *,
        deadline_seconds: float | None = None,
        opcodes: int = _SQLITE_OPCODE_BUDGET,
    ) -> tuple[GuestSqliteResult, ...]:
        """Run *statements* inside one isolated read transaction."""
        try:
            return query_guest_sqlite(
                self.path,
                statements,
                timeout_seconds=(
                    self._deadline_seconds if deadline_seconds is None else deadline_seconds
                ),
                value_max_bytes=SQLITE_VALUE_MAX_BYTES,
                opcodes=opcodes,
            )
        except GuestSqliteError as exc:
            raise sqlite3.DatabaseError(f"{exc.state}: {exc.detail or exc}") from exc

    def execute(
        self,
        sql: str,
        parameters: Sequence[object] = (),
        *,
        max_rows: int | None = None,
    ) -> GuestCursor:
        """Execute one read-only SQL statement in the isolated reader pool."""
        stmt = (
            GuestSqliteStatement(sql, tuple(parameters), max_rows=max_rows)
            if max_rows is not None
            else GuestSqliteStatement(sql, tuple(parameters))
        )
        results = self.batch((stmt,))
        return GuestCursor(results[0].rows if results else ())

    def close(self) -> None:
        """No-op: each query closes its isolated reader transaction before returning."""


def refresh_progress(
    conn: GuestSqliteConnection, *, deadline_seconds: float = _SQLITE_DEADLINE_SECONDS
) -> None:
    """Set *conn*'s per-query wall-clock deadline for subsequent isolated reader calls."""

    conn._deadline_seconds = deadline_seconds


def _sidecar_stat(path: Path) -> tuple[bool, os.stat_result | None]:
    """``(ok, stat)`` for one sidecar: False if it exists as a symlink or non-regular file."""

    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return True, None
    except OSError:
        return False, None
    return stat.S_ISREG(info.st_mode), info


def open_readonly(path: Path, drift: DriftCollector | None = None) -> GuestSqliteConnection | None:
    """Validate *path* and return an isolated read-only :class:`GuestSqliteConnection`.

    Refuses symlinks and non-regular files on the database and its sidecars (``-wal``,
    ``-shm``, ``-journal``), and refuses any non-empty rollback ``-journal`` before
    dispatching queries to the ``metabrowser.sqlite_readers`` subprocess pool. Returns
    ``None`` when the file is absent or cannot be opened; an open that refuses an
    indirect path or live journal is a read error in *drift*.
    """

    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError:
        if drift is not None:
            drift.read_error(f"open.{path.name}")
        return None
    if stat.S_ISDIR(info.st_mode):
        return None
    if not stat.S_ISREG(info.st_mode):
        if drift is not None:
            drift.read_error(f"open.{path.name}")
        return None

    sidecars: dict[str, os.stat_result | None] = {}
    for suffix in _SQLITE_SIDECARS:
        ok, sinfo = _sidecar_stat(path.with_name(path.name + suffix))
        if not ok:
            if drift is not None:
                drift.read_error(f"open.{path.name}")
            return None
        sidecars[suffix] = sinfo

    journal = sidecars["-journal"]
    if journal is not None and journal.st_size > 0:
        if drift is not None:
            drift.read_error(f"open.{path.name}")
        return None
    return GuestSqliteConnection(path)


def table_columns(
    conn: GuestSqliteConnection, table: str, *, strict: bool = False
) -> frozenset[str] | None:
    """The columns of *table* from ``PRAGMA table_info``, or ``None`` if it is absent.

    Verifies *table* is a real base table in ``main`` (never a view, virtual table, or
    shadow table) via ``PRAGMA table_list`` first. Both pragmas execute in one isolated
    reader transaction. A failed read is ``None`` too, unless *strict*, which lets the
    error through.
    """

    quoted_table = table.replace('"', '""')
    try:
        results = conn.batch(
            (
                GuestSqliteStatement("PRAGMA table_list"),
                GuestSqliteStatement(
                    f'PRAGMA table_info("{quoted_table}")', continue_on_error=True
                ),
            )
        )
    except sqlite3.Error:
        if strict:
            raise
        return None
    listed = results[0].rows
    is_base_table = any(
        len(row) >= 3 and row[0] == "main" and row[1] == table and row[2] == "table"
        for row in listed
    )
    if not is_base_table:
        return None
    if not results[1].ok:
        if strict:
            raise sqlite3.DatabaseError(results[1].error or "PRAGMA table_info failed")
        return None
    names = frozenset(str(row[1]) for row in results[1].rows if len(row) >= 2)
    return names or None


def check_table(
    conn: GuestSqliteConnection,
    db: str,
    table: str,
    expected: frozenset[str],
    required: frozenset[str],
    drift: DriftCollector,
) -> frozenset[str] | None:
    """The actual columns of *table*, with drift recorded.

    A column outside *expected* is unexpected; a column in *required* but absent is
    missing, and so is the whole table when it is absent (one count per required column).
    """

    try:
        actual = table_columns(conn, table, strict=True)
    except sqlite3.Error:
        drift.read_error(f"{db}.{table}")
        return None
    if actual is None:
        for column in sorted(required):
            drift.missing(f"{db}.{table}.{column}")
        return None
    for column in sorted(actual - expected):
        drift.unexpected(f"{db}.{table}.{column}")
    for column in sorted(required - actual):
        drift.missing(f"{db}.{table}.{column}")
    return actual
