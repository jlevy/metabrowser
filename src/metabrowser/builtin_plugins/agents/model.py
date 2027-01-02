"""The shared model every provider maps its files onto.

A :class:`SessionSummary` carries the same fields for Claude Code, Codex, Antigravity,
and Gemini CLI, an
:class:`Event` is the unit every tally counts, a :class:`DriftSummary` says what a
provider did not recognize, and a :class:`LiveSession` is one session a liveness check
vouched for. Each has a ``to_json`` that returns plain JSON types in a fixed key order.

Times are Unix seconds as floats, ``None`` where the source does not say.
"""

from __future__ import annotations

import contextlib
import ctypes
import dataclasses
import functools
import math
import os
import struct
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

Agent = Literal["claude", "codex", "antigravity", "gemini"]
Status = Literal["running", "finished", "failed", "interrupted", "unknown"]

# The origins a session can have; a provider picks the one its files support.
ORIGINS: Final = ("human", "scheduled", "subagent", "review", "automation")

# The largest pid `os.kill` accepts; a larger one is not a process.
_MAX_PID: Final = 2**31 - 1

# Maximum allowed drift (in seconds) between a pid file's second-granularity UTC `lstart`
# string and the kernel's sub-second process start timestamp. Accommodates integer-second
# truncation/rounding on macOS (`proc_pidinfo`) and Linux (`/proc/stat` `btime` + jiffies)
# while rejecting reused PIDs started two or more seconds later.
_PID_START_TOLERANCE_SECONDS: Final = 1.5

_WEEKDAYS: Final = frozenset({"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"})
_MONTHS: Final[dict[str, int]] = {
    "Jan": 1,
    "Feb": 2,
    "Mar": 3,
    "Apr": 4,
    "May": 5,
    "Jun": 6,
    "Jul": 7,
    "Aug": 8,
    "Sep": 9,
    "Oct": 10,
    "Nov": 11,
    "Dec": 12,
}


@dataclass(frozen=True, slots=True)
class Home:
    """An agent's home directory: ``~/.claude``, ``~/.codex``, ``~/.gemini/antigravity``, or ``~/.gemini``."""

    agent: Agent
    path: Path

    def to_json(self) -> dict[str, object]:
        return {"agent": self.agent, "path": str(self.path)}


@dataclass(frozen=True, slots=True)
class SessionSummary:
    """One session (a Claude Code transcript, Codex thread, Antigravity conversation, or Gemini chat).

    ``records`` and ``turns`` are ``None`` until the summary pass has read the session;
    the fast pass leaves them out. ``replayed_records`` counts records copied in from
    another session on resume or fork. ``family_versions`` names the measure families
    this summary holds (see the plan's "Engines and the Catalog").
    """

    agent: Agent
    session_id: str
    title: str | None = None
    parent_id: str | None = None
    child_ids: tuple[str, ...] = ()
    origin: str = "human"
    cwd: str | None = None
    git_branch: str | None = None
    started_at: float | None = None
    ended_at: float | None = None
    last_activity: float | None = None
    size_bytes: int = 0
    records: int | None = None
    replayed_records: int = 0
    turns: int | None = None
    models: tuple[str, ...] = ()
    status: Status = "unknown"
    source_paths: tuple[str, ...] = ()
    family_versions: Mapping[str, int] = field(default_factory=lambda: {})

    def to_json(self) -> dict[str, object]:
        return {
            "agent": self.agent,
            "session_id": self.session_id,
            "title": self.title,
            "parent_id": self.parent_id,
            "child_ids": list(self.child_ids),
            "origin": self.origin,
            "cwd": self.cwd,
            "git_branch": self.git_branch,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "last_activity": self.last_activity,
            "size_bytes": self.size_bytes,
            "records": self.records,
            "replayed_records": self.replayed_records,
            "turns": self.turns,
            "models": list(self.models),
            "status": self.status,
            "source_paths": list(self.source_paths),
            "family_versions": dict(sorted(self.family_versions.items())),
        }


@dataclass(frozen=True, slots=True)
class DriftSummary:
    """What a provider read but did not recognize.

    ``unknown_types`` counts events no mapping rule matched, keyed by raw type (and
    subtype). ``unexpected_columns`` and ``missing_columns`` count SQLite columns outside
    or absent from the schema the provider was written against, keyed ``db.table.column``.
    ``read_errors`` counts reads that failed (a locked or malformed database, an
    unreadable file), keyed by what was being read. ``truncated`` is true when a read
    stopped early, at its byte budget or at an error.
    """

    unknown_types: Mapping[str, int] = field(default_factory=lambda: {})
    unexpected_columns: Mapping[str, int] = field(default_factory=lambda: {})
    missing_columns: Mapping[str, int] = field(default_factory=lambda: {})
    read_errors: Mapping[str, int] = field(default_factory=lambda: {})
    truncated: bool = False

    @property
    def is_clean(self) -> bool:
        return not (
            self.unknown_types or self.unexpected_columns or self.missing_columns or self.truncated
        )

    def to_json(self) -> dict[str, object]:
        return {
            "unknown_types": dict(sorted(self.unknown_types.items())),
            "unexpected_columns": dict(sorted(self.unexpected_columns.items())),
            "missing_columns": dict(sorted(self.missing_columns.items())),
            "read_errors": dict(sorted(self.read_errors.items())),
            "truncated": self.truncated,
        }


class DriftCollector:
    """A mutable accumulator that freezes into a :class:`DriftSummary`."""

    def __init__(self) -> None:
        self.unknown_types: dict[str, int] = {}
        self.unexpected_columns: dict[str, int] = {}
        self.missing_columns: dict[str, int] = {}
        self.read_errors: dict[str, int] = {}
        self.truncated = False

    def unknown(self, key: str) -> None:
        self.unknown_types[key] = self.unknown_types.get(key, 0) + 1

    def unexpected(self, key: str) -> None:
        self.unexpected_columns[key] = self.unexpected_columns.get(key, 0) + 1

    def missing(self, key: str) -> None:
        self.missing_columns[key] = self.missing_columns.get(key, 0) + 1

    def read_error(self, key: str) -> None:
        self.read_errors[key] = self.read_errors.get(key, 0) + 1
        self.truncated = True

    def freeze(self) -> DriftSummary:
        return DriftSummary(
            unknown_types=dict(self.unknown_types),
            unexpected_columns=dict(self.unexpected_columns),
            missing_columns=dict(self.missing_columns),
            read_errors=dict(self.read_errors),
            truncated=self.truncated,
        )


def merge_drift(parts: Iterable[DriftSummary]) -> DriftSummary:
    """Add drift summaries together, counts summed."""

    collector = DriftCollector()
    for part in parts:
        for key, count in part.unknown_types.items():
            collector.unknown_types[key] = collector.unknown_types.get(key, 0) + count
        for key, count in part.unexpected_columns.items():
            collector.unexpected_columns[key] = collector.unexpected_columns.get(key, 0) + count
        for key, count in part.missing_columns.items():
            collector.missing_columns[key] = collector.missing_columns.get(key, 0) + count
        for key, count in part.read_errors.items():
            collector.read_errors[key] = collector.read_errors.get(key, 0) + count
        collector.truncated = collector.truncated or part.truncated
    return collector.freeze()


@dataclass(frozen=True, slots=True)
class Event:
    """One normalized event: the unit every tally, color, and latency report counts.

    ``tool_name`` is the raw tool name, or ``mcp:<server>.<tool>`` for an MCP tool, and
    ``tool_family`` is its family from :mod:`.kinds`. ``ordinal`` and ``locator`` find
    the event in its source: a line number or item ordinal, and a string that is unique
    within the session. ``replay`` marks an event copied in from another session.
    """

    session_id: str
    ordinal: int
    locator: str
    timestamp: float | None
    kind: str
    raw_type: str
    raw_subtype: str | None = None
    tool_name: str | None = None
    tool_family: str | None = None
    summary: str = ""
    replay: bool = False

    def to_json(self) -> dict[str, object]:
        return {
            "session_id": self.session_id,
            "ordinal": self.ordinal,
            "locator": self.locator,
            "timestamp": self.timestamp,
            "kind": self.kind,
            "raw_type": self.raw_type,
            "raw_subtype": self.raw_subtype,
            "tool_name": self.tool_name,
            "tool_family": self.tool_family,
            "summary": self.summary,
            "replay": self.replay,
        }


@dataclass(frozen=True, slots=True)
class LiveSession:
    """A session something currently vouches for, and what vouched.

    ``source`` is ``pid-file`` (Claude Code, pid alive), ``active-chat-turn`` (Codex
    desktop store, observed recently), ``recent-update`` (Codex thread updated within
    the recent window), or ``presence-lock`` (Antigravity, advisory flock held).
    """

    agent: Agent
    session_id: str
    source: str
    status: str | None = None
    cwd: str | None = None
    name: str | None = None
    pid: int | None = None
    updated_at: float | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "agent": self.agent,
            "session_id": self.session_id,
            "source": self.source,
            "status": self.status,
            "cwd": self.cwd,
            "name": self.name,
            "pid": self.pid,
            "updated_at": self.updated_at,
        }


def apply_live(
    sessions: Iterable[SessionSummary], live: Iterable[LiveSession]
) -> list[SessionSummary]:
    """Mark the sessions a liveness check vouched for as running; touch no others."""

    running = {(item.agent, item.session_id) for item in live}
    return [
        dataclasses.replace(session, status="running")
        if (session.agent, session.session_id) in running
        else session
        for session in sessions
    ]


@dataclass(frozen=True, slots=True)
class UsageFactRecord:
    """One deduplicated response-level metering observation extracted from a source."""

    response_id: str
    at: float
    model: str | None
    input_tokens: int
    output_tokens: int
    cached_input: int | None = None
    cache_write_input: int | None = None
    reasoning_output: int | None = None
    turn_id: str | None = None


@dataclass(frozen=True, slots=True)
class RateLimitRecord:
    """One recorded rate-limit headroom observation."""

    at: float
    window: str
    used_pct: float | None = None
    reset_at: float | None = None


@dataclass(frozen=True, slots=True)
class UsageDelta:
    """Structured telemetry extracted from one JSONL record or document slice."""

    facts: tuple[UsageFactRecord, ...] = ()
    turn_models: tuple[tuple[str, str], ...] = ()
    rate_limits: tuple[RateLimitRecord, ...] = ()
    legacy: bool = False
    primary: bool = False


# A liveness probe takes a pid and the process start time a pid file recorded, if any.
PidProbe = Callable[[int, str | None], bool]


def _parse_lstart_utc(proc_start: str) -> float | None:
    """Parse a UTC ``ps -o lstart=`` string into Unix seconds without locale dependence."""

    parts = proc_start.split()
    if len(parts) != 5:
        return None
    weekday, month_name, day_s, hms, year_s = parts
    if weekday not in _WEEKDAYS:
        return None
    month = _MONTHS.get(month_name)
    if month is None:
        return None
    time_parts = hms.split(":")
    if len(time_parts) != 3:
        return None
    try:
        day = int(day_s)
        year = int(year_s)
        hour, minute, second = (int(p) for p in time_parts)
        return datetime(year, month, day, hour, minute, second, tzinfo=UTC).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


@functools.cache
def _load_darwin_libc() -> ctypes.CDLL | None:
    with contextlib.suppress(OSError, AttributeError):
        libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
        libc.proc_pidinfo.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint64,
            ctypes.c_void_p,
            ctypes.c_int,
        ]
        libc.proc_pidinfo.restype = ctypes.c_int
        return libc
    return None


@functools.cache
def _linux_boot_time_seconds() -> float | None:
    try:
        raw = Path("/proc/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    for line in raw.splitlines():
        if line.startswith("btime "):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    return float(int(parts[1]))
                except ValueError:
                    return None
    return None


def _pid_start_time_seconds(pid: int) -> float | None:
    """Kernel-reported Unix start timestamp of *pid* in-process, or ``None`` if unavailable."""

    if pid <= 0 or pid > _MAX_PID:
        return None
    if sys.platform == "darwin":
        libc = _load_darwin_libc()
        if libc is None:
            return None
        with contextlib.suppress(OSError, AttributeError):
            # struct proc_bsdinfo is 136 bytes; pbi_start_tvsec / tvusec sit at 120 / 128.
            buf = ctypes.create_string_buffer(136)
            if libc.proc_pidinfo(int(pid), 3, 0, buf, 136) >= 136:
                sec, usec = struct.unpack_from("=QQ", buf.raw, 120)
                if sec > 0:
                    return float(sec) + float(usec) / 1_000_000.0
        return None
    if sys.platform.startswith("linux"):
        btime = _linux_boot_time_seconds()
        if btime is None:
            return None
        try:
            ticks = float(os.sysconf("SC_CLK_TCK"))
            raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
        except (OSError, ValueError):
            return None
        if ticks <= 0:
            return None
        close = raw.rfind(")")
        if close < 0:
            return None
        fields = raw[close + 2 :].split()
        # Field 3 (index 0) is process state; reject zombies and dead tasks.
        # Field 22 (index 19) is starttime in clock ticks since boot.
        if len(fields) <= 19 or fields[0] in ("Z", "X"):
            return None
        try:
            start_ticks = int(fields[19])
        except ValueError:
            return None
        return btime + float(start_ticks) / ticks
    return None


def default_pid_probe(pid: int, proc_start: str | None) -> bool:
    """True only when *pid* is provably the process a pid file recorded.

    ``kill(pid, 0)`` finds a live process owned by this user (rejecting ``EPERM`` foreign
    processes) but not a reused pid, so the recorded start time (UTC, in ``ps -o lstart``
    format) must match the kernel start timestamp read in-process via ``proc_pidinfo``
    (macOS) or ``/proc/<pid>/stat`` (Linux), without forking ``ps``. A missing or
    malformed *proc_start*, or an unreadable kernel start time, cannot prove identity and
    returns False.
    """

    if pid <= 0 or pid > _MAX_PID or not proc_start:
        return False
    expected = _parse_lstart_utc(proc_start)
    if expected is None:
        return False
    try:
        os.kill(pid, 0)
    except (PermissionError, OSError, OverflowError, ValueError):
        return False
    actual = _pid_start_time_seconds(pid)
    if actual is None:
        return False
    return abs(actual - expected) <= _PID_START_TOLERANCE_SECONDS


def parse_timestamp(value: object) -> float | None:
    """Unix seconds from an ISO 8601 string or a number (seconds or milliseconds)."""

    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            number = float(value)
        except OverflowError:
            return None
        if not math.isfinite(number):
            return None
        return number / 1000.0 if number > 1e11 else number
    if isinstance(value, str) and value:
        text = value[:-1] + "+00:00" if value.endswith("Z") else value
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.timestamp()
    return None
