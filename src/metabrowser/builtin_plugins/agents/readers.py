"""Bounded readers shared by the providers: JSONL files and read-only SQLite.

Nothing here reads past a byte budget, and every SQLite database opens read-only. A
provider checks a table's columns with :func:`check_table` instead of assuming them,
because both agents' schemas change faster than Metabrowser releases.
"""

from __future__ import annotations

import contextlib
import errno
import gzip
import json
import os
import re
import sqlite3
import stat
import time
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from urllib.parse import quote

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

# A SQLite read waits at most this long for a writer's lock, in seconds, so a read never
# holds a WAL checkpoint back for long.
SQLITE_BUSY_SECONDS: Final = 1.0

# Hardening limits applied to every guest SQLite connection before any query reads the
# schema. Value max admits Codex's 1 MiB UTF-8 item cap with margin; opcode and wall-clock
# budgets admit the largest measured Codex store (22k threads / 27k items) while stopping
# adversarial schemas or runaway queries.
SQLITE_VALUE_MAX_BYTES: Final = 8 * 1024 * 1024
_SQLITE_SQL_MAX_BYTES: Final = 100_000
_SQLITE_COLUMN_LIMIT: Final = 2000
_SQLITE_EXPR_DEPTH_LIMIT: Final = 1000
_SQLITE_COMPOUND_SELECT_LIMIT: Final = 500
_SQLITE_LIKE_PATTERN_LIMIT: Final = 50_000
_SQLITE_PROGRESS_STEP: Final = 10_000
_SQLITE_OPCODE_BUDGET: Final = 50_000_000
_SQLITE_DEADLINE_SECONDS: Final = 15.0
_SQLITE_ALLOWED_FUNCTIONS: Final = frozenset(
    {
        "substr",
        "length",
        "octet_length",
        "coalesce",
        "ifnull",
        "lower",
        "upper",
        "typeof",
        "count",
    }
)
_SQLITE_ALLOWED_PRAGMAS: Final = frozenset({"table_info", "table_list", "index_list", "index_info"})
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
    budget ended the read. A ``.gz`` file is decompressed on the fly and the budget counts
    decompressed bytes.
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
                stream = (
                    gzip.GzipFile(fileobj=raw_handle, mode="rb")
                    if self.path.suffix == ".gz"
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
        except (OSError, EOFError, zlib.error):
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


def _decode_text(raw: bytes) -> str:
    return raw.decode("utf-8", "replace")


def _sqlite_authorizer(
    action: int, arg1: str | None, arg2: str | None, _db: str | None, _inside: str | None
) -> int:
    """Admit only the read-only operations provider queries use."""

    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_TRANSACTION):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA:
        return (
            sqlite3.SQLITE_OK
            if (arg1 or "").lower() in _SQLITE_ALLOWED_PRAGMAS
            else sqlite3.SQLITE_DENY
        )
    if action == sqlite3.SQLITE_FUNCTION:
        return (
            sqlite3.SQLITE_OK
            if (arg2 or "").lower() in _SQLITE_ALLOWED_FUNCTIONS
            else sqlite3.SQLITE_DENY
        )
    return sqlite3.SQLITE_DENY


def _sqlite_progress_guard(deadline_seconds: float = _SQLITE_DEADLINE_SECONDS) -> Callable[[], int]:
    """Interrupt a query once it exceeds the opcode budget or wall-clock deadline."""

    deadline = time.monotonic() + deadline_seconds
    opcodes = 0

    def check() -> int:
        nonlocal opcodes
        opcodes += _SQLITE_PROGRESS_STEP
        return 1 if opcodes > _SQLITE_OPCODE_BUDGET or time.monotonic() > deadline else 0

    return check


def refresh_progress(
    conn: sqlite3.Connection, *, deadline_seconds: float = _SQLITE_DEADLINE_SECONDS
) -> None:
    """Reset *conn*'s per-query opcode and wall-clock progress guard.

    Streaming callers invoke this around each query or ``fetchmany`` batch so Python work
    between batches does not consume SQLite's query deadline while every individual step
    stays bounded.
    """

    conn.set_progress_handler(_sqlite_progress_guard(deadline_seconds), _SQLITE_PROGRESS_STEP)


def _sidecar_stat(path: Path) -> tuple[bool, os.stat_result | None]:
    """``(ok, stat)`` for one sidecar: False if it exists as a symlink or non-regular file."""

    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return True, None
    except OSError:
        return False, None
    return stat.S_ISREG(info.st_mode), info


def open_readonly(path: Path, drift: DriftCollector | None = None) -> sqlite3.Connection | None:
    """Open a SQLite database for reading without creating or changing any file.

    Refuses symlinks and non-regular files on the database and its sidecars (``-wal``,
    ``-shm``, ``-journal``) before SQLite opens anything. Applies defensive connection
    settings, a read-only authorizer, and an opcode/deadline progress handler before the
    first query parses the schema.

    Codex's databases are WAL. A read-only connection to an idle WAL database creates
    ``-wal`` and ``-shm`` beside it, so those are used only when both already exist as
    regular files and no non-empty rollback ``-journal`` is present, which means a writer
    has the database open and ``mode=ro`` is the safe way to see its latest commits. When
    neither exists no process has it open and ``immutable=1`` reads the file as it is and
    touches nothing.

    Text is decoded tolerantly, so one undecodable value cannot fail a query. Returns
    ``None`` when the file is absent or cannot be opened; an open that fails or refuses an
    indirect path is a read error in *drift*.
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
        # A non-empty rollback journal means a writer is active or crashed mid-transaction;
        # opening with `immutable=1` would ignore the journal and read torn pages.
        if drift is not None:
            drift.read_error(f"open.{path.name}")
        return None
    wal = sidecars["-wal"]
    shm = sidecars["-shm"]
    live = wal is not None and shm is not None and shm.st_size > 0
    mode = "mode=ro" if live else "mode=ro&immutable=1"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(
            f"file:{quote(str(path))}?{mode}", uri=True, timeout=SQLITE_BUSY_SECONDS
        )
        conn.text_factory = _decode_text
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, SQLITE_VALUE_MAX_BYTES)
        conn.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, _SQLITE_SQL_MAX_BYTES)
        conn.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, _SQLITE_COLUMN_LIMIT)
        conn.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, _SQLITE_EXPR_DEPTH_LIMIT)
        conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        conn.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, _SQLITE_COMPOUND_SELECT_LIMIT)
        conn.setlimit(sqlite3.SQLITE_LIMIT_LIKE_PATTERN_LENGTH, _SQLITE_LIKE_PATTERN_LIMIT)
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
        conn.execute("PRAGMA query_only = 1")
        conn.execute("PRAGMA trusted_schema = OFF")
        conn.execute("PRAGMA cell_size_check = ON")
        conn.execute("PRAGMA mmap_size = 0")
        with contextlib.suppress(sqlite3.DatabaseError):
            conn.execute("PRAGMA cache_size = -2000")
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.set_authorizer(_sqlite_authorizer)
        refresh_progress(conn)
        return conn
    except sqlite3.Error:
        if conn is not None:
            conn.close()
        if drift is not None:
            drift.read_error(f"open.{path.name}")
        return None


def table_columns(
    conn: sqlite3.Connection, table: str, *, strict: bool = False
) -> frozenset[str] | None:
    """The columns of *table* from ``PRAGMA table_info``, or ``None`` if it is absent.

    Verifies *table* is a real base table in ``main`` (never a view, virtual table, or
    shadow table) via ``PRAGMA table_list`` first. A failed read is ``None`` too, unless
    *strict*, which lets the error through.
    """

    try:
        refresh_progress(conn)
        listed = conn.execute("PRAGMA table_list").fetchall()
        is_base_table = any(
            row[0] == "main" and row[1] == table and row[2] == "table"  # pyright: ignore[reportAny]
            for row in listed
        )
        if not is_base_table:
            return None
        rows = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    except sqlite3.Error:
        if strict:
            raise
        return None
    names = frozenset(str(row[1]) for row in rows)  # pyright: ignore[reportAny]
    return names or None


def check_table(
    conn: sqlite3.Connection,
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
