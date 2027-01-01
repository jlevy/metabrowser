"""Unified per-home SQLite WAL ledger for agent sessions, source checkpoints, and usage facts.

Replaces the per-session JSON file fan-out of :mod:`.store` with one owner-only WAL SQLite
database per agent home (``plugins/agents/ledger-<agent>-<hash>.sqlite``), opened through
:func:`metabrowser.plugin_api.open_plugin_sqlite` (:data:`LOCAL_SQLITE_POOL`).

The ledger holds five tables under a single fail-closed schema version
(``PRAGMA user_version = LEDGER_SCHEMA``):

- ``sources``: per-file ``(dev, ino, size, mtime_ns, byte_offset, anchor_256b)`` append
  checkpoints so ongoing writes ingest ``O(delta)`` bytes without reparsing transcripts.
- ``sessions``: cached :class:`SessionSummary` and :class:`DriftSummary` payloads keyed by
  ``session_id`` and invalidated by ``cache_key``, enabling single-query warm-overlay
  startup in milliseconds.
- ``usage_facts``: deduplicated response-level token observations keyed by
  ``(source_id, response_id)``.
- ``turn_models``: persisted ``(source_id, turn_id) -> model`` hints for Codex rollouts.
- ``rate_limits``: timestamped rate-limit headroom samples.

All stored paths are strictly home-relative; paths outside the home root are rejected and
no absolute path is ever written to disk.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from metabrowser.plugin_api import (
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ArtifactDecompressionTimeoutError,
    ArtifactPath,
    PluginCacheUnavailableError,
    PluginSqliteStore,
    open_plugin_sqlite,
    plugin_cache_directory,
    scan_plugin_sqlite_versions,
)

from .homes import is_within
from .model import (
    Agent,
    DriftSummary,
    RateLimitRecord,
    SessionSummary,
    UsageDelta,
    UsageFactRecord,
)
from .readers import MAX_LINE_BYTES, as_dict, open_regular
from .store import _drift_from_json, _summary_from_json

_LOG = logging.getLogger(__name__)

PLUGIN_NAME: Final = "agents"

# Fail-closed schema version stored in PRAGMA user_version. A database written by a newer
# Metabrowser build raises FutureLedgerFormatError before any RW open and is never mutated.
LEDGER_SCHEMA: Final = 1

# Tail byte anchor verified before trusting a persisted byte_offset for incremental append.
ANCHOR_BYTES: Final = 256

# Maximum bytes read per incremental source ingestion slice so one huge file never stalls
# the hot lane or holds the GIL. Reduced from 2 MiB to 512 KiB after observing multi-second
# GIL contention on 24 MiB transcripts during cold background indexing.
DEFAULT_INGEST_SLICE_BYTES: Final = 512 * 1024

# VDBE opcode budget for full-range WAL rollup and warm-overlay queries.
# Measured on a real 1.59 GB Antigravity ledger (2,380 sessions, 132,174 usage_facts) using
# a single idx_usage_facts_at scan with no SQL ORDER BY or unused turn_models join:
#   24h (9,232 rows)   19.5 ms   ~147,000 opcodes
#   7d  (71,548 rows) 120.5 ms ~1,145,000 opcodes
#   all (132,174 rows) 225.7 ms ~1,850,000 opcodes
# 20,000,000 opcodes (~10x headroom above 132k rows, ~1.4M facts) replaces the 100k default
# that silently aborted real 24h/7d/all rollups with SQLITE_INTERRUPT.
BULK_READ_OPCODES: Final = 20_000_000

# Maximum decompressed bytes read when ingesting one compressed archive (.jsonl.gz / .jsonl.zst).
ARCHIVE_MAX_DECOMPRESSED_BYTES: Final = 256 * 1024 * 1024
# Chunk size used when skipping past an overlong (> MAX_LINE_BYTES) line to the next '\n'.
_SKIP_CHUNK_BYTES: Final = 256 * 1024

# Byte-substring prefilter tokens checked in C before json.loads during append ingestion.
USAGE_PREFILTER_TOKENS: Final[tuple[bytes, ...]] = (
    b'"usage"',
    b'"token_usage_record"',
    b'"input_tokens"',
    b'"output_tokens"',
    b'"turn_context"',
    b'"rate_limit"',
    b'"rate_limits"',
    b'"tokens"',
)

_DDL: Final = f"""
CREATE TABLE IF NOT EXISTS sources (
    source_id INTEGER PRIMARY KEY,
    rel_path TEXT NOT NULL UNIQUE,
    dev INTEGER NOT NULL,
    ino INTEGER NOT NULL,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    byte_offset INTEGER NOT NULL DEFAULT 0,
    anchor_256b BLOB NOT NULL DEFAULT x'',
    invalid INTEGER NOT NULL DEFAULT 0,
    legacy INTEGER NOT NULL DEFAULT 0,
    primary_seen INTEGER NOT NULL DEFAULT 0,
    limited INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    cache_key TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    drift_json TEXT NOT NULL,
    last_activity REAL,
    updated_at REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sessions_activity ON sessions(last_activity DESC);
CREATE TABLE IF NOT EXISTS usage_facts (
    source_id INTEGER NOT NULL,
    response_id TEXT NOT NULL,
    at REAL NOT NULL,
    model TEXT,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cached_input INTEGER,
    cache_write_input INTEGER,
    reasoning_output INTEGER,
    turn_id TEXT,
    revision INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (source_id, response_id)
);
CREATE INDEX IF NOT EXISTS idx_usage_facts_at ON usage_facts(at);
CREATE TABLE IF NOT EXISTS turn_models (
    source_id INTEGER NOT NULL,
    turn_id TEXT NOT NULL,
    model TEXT NOT NULL,
    PRIMARY KEY (source_id, turn_id)
);
CREATE TABLE IF NOT EXISTS rate_limits (
    source_id INTEGER NOT NULL,
    at REAL NOT NULL,
    window TEXT NOT NULL,
    used_pct REAL,
    reset_at REAL,
    PRIMARY KEY (source_id, at, window)
);
CREATE INDEX IF NOT EXISTS idx_rate_limits_at ON rate_limits(at);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
PRAGMA user_version = {LEDGER_SCHEMA};
"""


class FutureLedgerFormatError(Exception):
    """Raised when an on-disk agents ledger carries a ``user_version`` newer than supported."""

    def __init__(self, found: int, supported: int = LEDGER_SCHEMA) -> None:
        self.found = found
        self.supported = supported
        super().__init__(
            f"agents ledger schema version {found} is newer than supported version {supported}"
        )


@dataclass(frozen=True, slots=True)
class SourceCheckpoint:
    """Persisted append cursor for one source file inside a home."""

    source_id: int
    rel_path: str
    dev: int
    ino: int
    size: int
    mtime_ns: int
    byte_offset: int
    anchor_256b: bytes


@dataclass(frozen=True, slots=True)
class IngestResult:
    """Outcome of one bounded incremental append read into the ledger."""

    changed: bool
    reset: bool
    bytes_read: int
    new_offset: int
    facts_written: int
    more: bool
    failed: bool = False
    disk_full: bool = False


def _empty_ledger_bytes() -> bytes:
    with contextlib.closing(sqlite3.connect(":memory:")) as db:
        db.executescript(_DDL)
        return db.serialize()


def ledger_filename(agent: Agent, home: Path) -> str:
    """Deterministic filename for one home's ledger database."""

    digest = hashlib.sha256(str(home).encode("utf-8")).hexdigest()[:16]
    return f"ledger-{agent}-{digest}.sqlite"


def _inspect_ledger_header(header: bytes) -> None:
    """Pre-open 100-byte SQLite header check: fail closed before any RW open or WAL switch."""

    if len(header) >= 64:
        found = int.from_bytes(header[60:64], "big")
        if found > LEDGER_SCHEMA:
            raise FutureLedgerFormatError(found, LEDGER_SCHEMA)
    if len(header) >= 20 and header[18:20] not in (b"\x01\x01", b"\x02\x02"):
        raise sqlite3.DatabaseError("unsupported SQLite journal format")


def _check_schema(conn: sqlite3.Connection) -> int:
    row = conn.execute("PRAGMA user_version").fetchone()
    version = int(row[0]) if row and isinstance(row[0], int) else 0
    if version > LEDGER_SCHEMA:
        raise FutureLedgerFormatError(version, LEDGER_SCHEMA)
    return version


def _admit_ledger_write(conn: sqlite3.Connection) -> None:
    """Read-only admission guard checked before a cold writer opens RW or touches WAL."""

    _check_schema(conn)


def _strict_home_relative(path: Path, home: Path) -> str | None:
    """Return *path* relative to *home* as POSIX, or ``None`` if outside *home*."""

    if not is_within(path, home):
        return None
    try:
        rel = path.relative_to(home).as_posix()
    except ValueError:
        try:
            rel = path.resolve().relative_to(home.resolve()).as_posix()
        except (OSError, ValueError):
            return None
    if not rel or rel.startswith("/") or ".." in Path(rel).parts:
        return None
    return rel


def _read_anchor(fd: int, offset: int) -> bytes:
    if offset <= 0:
        return b""
    start = max(0, offset - ANCHOR_BYTES)
    return os.pread(fd, offset - start, start)


def _passes_prefilter(line: bytes) -> bool:
    return any(token in line for token in USAGE_PREFILTER_TOKENS)


def is_malformed_metering_line(line: bytes, agent: Agent) -> bool:
    """Return True when a prefiltered line was corrupt JSON or a broken metering record."""

    try:
        record = as_dict(json.loads(line))
    except (ValueError, RecursionError):
        return True
    if record is None:
        return True
    rtype = record.get("type")
    if rtype == "token_usage_record" or (
        rtype == "assistant"
        and not record.get("isApiErrorMessage")
        and "usage" in (as_dict(record.get("message")) or {})
    ):
        return True
    return (
        agent == "antigravity"
        and rtype in ("PLANNER_RESPONSE", "CHECKPOINT")
        and ("input_tokens" in record or "output_tokens" in record)
    )


def _skip_past_overlong_line(fd: int, start: int, size: int) -> int:
    """Advance from *start* to the byte immediately after the next ``\\n``, or *size*."""

    pos = start
    while pos < size:
        chunk = os.pread(fd, min(_SKIP_CHUNK_BYTES, size - pos), pos)
        if not chunk:
            return pos
        nl = chunk.find(b"\n")
        if nl != -1:
            return pos + nl + 1
        pos += len(chunk)
    return size


def check_ledgers_compatibility(cache_root: Path) -> tuple[str, str, str | None] | None:
    """Read-only compatibility scan of ``plugins/agents/ledger-*.sqlite`` under *cache_root*.

    Uses :func:`scan_plugin_sqlite_versions` (which reads through ``LOCAL_SQLITE_POOL``)
    so active pooled handles never lose POSIX locks and uncheckpointed WAL schema versions
    are observed. Returns ``(status, message, found_version)`` for the first incompatible
    or unreadable ledger, or ``None`` when every ledger is readable by this build.
    """

    for name, found, err in scan_plugin_sqlite_versions(
        cache_root, PLUGIN_NAME, prefix="ledger-", suffix=".sqlite"
    ):
        if err is not None:
            return ("unknown", f"agents ledger {name} cannot be read: {err}", None)
        if found is not None and found > LEDGER_SCHEMA:
            return (
                "newer",
                f"agents ledger {name} uses schema version {found} "
                f"(this build supports up to {LEDGER_SCHEMA})",
                str(found),
            )
    return None


class AgentLedger:
    """One agent home's WAL-mode SQLite ledger.

    Read and write errors never raise into request paths: failed writes increment
    :attr:`write_errors` (thread-safely) and return ``False`` so a full or read-only disk
    degrades cleanly to uncached operation.
    """

    def __init__(self, store: PluginSqliteStore, agent: Agent, home: Path) -> None:
        self._store = store
        self.agent: Agent = agent
        self.home = home
        self.path = store.path
        self._errors_lock = threading.Lock()
        self._write_errors = 0

    @property
    def write_errors(self) -> int:
        with self._errors_lock:
            return self._write_errors

    def _add_write_errors(self, count: int) -> None:
        with self._errors_lock:
            self._write_errors += count

    @classmethod
    def open(cls, agent: Agent, home: Path) -> AgentLedger | None:
        """Open and initialize *home*'s WAL ledger, or ``None`` if unavailable or incompatible.

        Refuses any ledger whose ``user_version > LEDGER_SCHEMA`` read-only before opening
        RW or creating WAL sidecars, and closes its pool slot cleanly on rejection.
        Blocking: call from a background worker, never on the event loop.
        """

        store: PluginSqliteStore | None = None
        try:
            # Ensure the private plugin directory exists via plugin_cache_directory (which
            # tests may monkeypatch on ledger to simulate unavailable cache storage).
            plugin_cache_directory(PLUGIN_NAME)
            store = open_plugin_sqlite(
                PLUGIN_NAME,
                ledger_filename(agent, home),
                inspect_header=_inspect_ledger_header,
                admit_write=_admit_ledger_write,
            )
            store.ensure_initialized(_empty_ledger_bytes)

            def _verify(conn: sqlite3.Connection) -> None:
                ver = _check_schema(conn)
                if ver < LEDGER_SCHEMA:
                    conn.executescript(_DDL)

            store.write(_verify)
        except (PluginCacheUnavailableError, FutureLedgerFormatError, OSError, sqlite3.Error):
            if store is not None:
                store.close()
            return None
        return cls(store, agent, home)

    def close(self) -> None:
        """Close pooled connections for this home's ledger."""

        self._store.close()

    # -- sessions cache -------------------------------------------------------------------

    def load_all_sessions(self) -> dict[str, tuple[str, SessionSummary, DriftSummary]]:
        """Load every valid cached session in one SQLite read for warm-overlay startup."""

        def _query(conn: sqlite3.Connection) -> list[tuple[str, str, str, str]]:
            _check_schema(conn)
            conn.execute("BEGIN")
            rows = conn.execute(
                "SELECT session_id, cache_key, summary_json, drift_json "
                "FROM sessions ORDER BY last_activity DESC"
            ).fetchall()
            return [
                (str(sid), str(key), str(sjson), str(djson))
                for sid, key, sjson, djson in rows
                if isinstance(sid, str)
                and isinstance(key, str)
                and isinstance(sjson, str)
                and isinstance(djson, str)
            ]

        try:
            raw_rows = self._store.read(_query, read_opcodes=BULK_READ_OPCODES)
        except (FutureLedgerFormatError, OSError, sqlite3.Error) as exc:
            _LOG.warning("agents ledger session load failed (%s)", type(exc).__name__)
            return {}
        loaded: dict[str, tuple[str, SessionSummary, DriftSummary]] = {}
        for session_id, key, sjson, djson in raw_rows:
            decoded = self._decode_session_pair(sjson, djson)
            if decoded is not None:
                summary, drift = decoded
                if summary.session_id == session_id:
                    loaded[session_id] = (key, summary, drift)
        return loaded

    def load(self, session_id: str, key: str) -> tuple[SessionSummary, DriftSummary] | None:
        """Return ``(summary, drift)`` if *session_id* is cached under *key*, else ``None``."""

        def _query(conn: sqlite3.Connection) -> tuple[str, str] | None:
            _check_schema(conn)
            conn.execute("BEGIN")
            row = conn.execute(
                "SELECT summary_json, drift_json FROM sessions "
                "WHERE session_id = ? AND cache_key = ?",
                (session_id, key),
            ).fetchone()
            if row is None or not isinstance(row[0], str) or not isinstance(row[1], str):
                return None
            return row[0], row[1]

        try:
            found = self._store.read(_query)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            return None
        if found is None:
            return None
        return self._decode_session_pair(found[0], found[1])

    def save(self, key: str, summary: SessionSummary, drift: DriftSummary) -> bool:
        """Persist one session summary and drift under *key*."""

        return self.save_batch(((key, summary, drift),)) == 1

    def save_batch(self, items: Sequence[tuple[str, SessionSummary, DriftSummary]]) -> int:
        """Persist a batch of ``(key, summary, drift)`` entries in one WAL transaction."""

        if not items:
            return 0
        now = time.time()
        rows: list[tuple[str, str, str, str, float | None, float]] = []
        for key, summary, drift in items:
            body = summary.to_json()
            rel_sources: list[str] = []
            for p in summary.source_paths:
                rel = _strict_home_relative(Path(p), self.home)
                if rel is not None:
                    rel_sources.append(rel)
            body["source_paths"] = rel_sources
            sjson = json.dumps(body, separators=(",", ":"))
            djson = json.dumps(drift.to_json(), separators=(",", ":"))
            rows.append((summary.session_id, key, sjson, djson, summary.last_activity, now))

        def _write(conn: sqlite3.Connection) -> None:
            _check_schema(conn)
            conn.executemany(
                "INSERT INTO sessions "
                "(session_id, cache_key, summary_json, drift_json, last_activity, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(session_id) DO UPDATE SET "
                "cache_key = excluded.cache_key, "
                "summary_json = excluded.summary_json, "
                "drift_json = excluded.drift_json, "
                "last_activity = excluded.last_activity, "
                "updated_at = excluded.updated_at",
                rows,
            )

        try:
            self._store.write(_write)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            self._add_write_errors(len(items))
            return 0
        return len(items)

    def prune_sessions(self, keep_session_ids: Iterable[str]) -> int:
        """Delete cached session rows not present in *keep_session_ids*."""

        wanted = set(keep_session_ids)

        def _write(conn: sqlite3.Connection) -> int:
            _check_schema(conn)
            existing = [
                str(r[0])
                for r in conn.execute("SELECT session_id FROM sessions").fetchall()
                if isinstance(r[0], str)
            ]
            stale = [(sid,) for sid in existing if sid not in wanted]
            if not stale:
                return 0
            conn.executemany("DELETE FROM sessions WHERE session_id = ?", stale)
            return len(stale)

        try:
            return self._store.write(_write)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            return 0

    def _decode_session_pair(
        self, summary_json: str, drift_json: str
    ) -> tuple[SessionSummary, DriftSummary] | None:
        try:
            s_obj = as_dict(json.loads(summary_json))
            d_obj = as_dict(json.loads(drift_json))
        except (ValueError, RecursionError):
            return None
        summary = _summary_from_json(s_obj, self.home)
        drift = _drift_from_json(d_obj)
        if summary is None or drift is None:
            return None
        return summary, drift

    # -- metadata key/value ---------------------------------------------------------------

    def get_meta(self, key: str) -> str | None:
        """Return persisted metadata value for *key*, or ``None``."""

        def _query(conn: sqlite3.Connection) -> str | None:
            _check_schema(conn)
            conn.execute("BEGIN")
            row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            return str(row[0]) if row and isinstance(row[0], str) else None

        try:
            return self._store.read(_query)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            return None

    def set_meta(self, key: str, value: str) -> bool:
        """Persist metadata *value* under *key*."""

        def _write(conn: sqlite3.Connection) -> None:
            _check_schema(conn)
            conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

        try:
            self._store.write(_write)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            self._add_write_errors(1)
            return False
        return True

    # -- incremental source checkpoint & usage ingestion ----------------------------------

    def get_source(self, rel_path: str) -> SourceCheckpoint | None:
        """Return the persisted append checkpoint for *rel_path*, if any."""

        def _query(conn: sqlite3.Connection) -> SourceCheckpoint | None:
            _check_schema(conn)
            conn.execute("BEGIN")
            row = conn.execute(
                "SELECT source_id, rel_path, dev, ino, size, mtime_ns, byte_offset, anchor_256b "
                "FROM sources WHERE rel_path = ?",
                (rel_path,),
            ).fetchone()
            if row is None:
                return None
            return SourceCheckpoint(
                source_id=int(row[0]),
                rel_path=str(row[1]),
                dev=int(row[2]),
                ino=int(row[3]),
                size=int(row[4]),
                mtime_ns=int(row[5]),
                byte_offset=int(row[6]),
                anchor_256b=bytes(row[7]) if isinstance(row[7], (bytes, bytearray)) else b"",
            )

        try:
            return self._store.read(_query)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            return None

    def all_source_checkpoints(self) -> dict[str, tuple[int, int, int, int, int]]:
        """Return ``{rel_path: (dev, ino, size, mtime_ns, byte_offset)}`` in one read.

        Used by :mod:`.usage_history` to fast-skip unchanged warm files without opening a
        per-file SQLite transaction on every source.
        """

        def _query(conn: sqlite3.Connection) -> dict[str, tuple[int, int, int, int, int]]:
            _check_schema(conn)
            conn.execute("BEGIN")
            out: dict[str, tuple[int, int, int, int, int]] = {}
            for row in conn.execute(
                "SELECT rel_path, dev, ino, size, mtime_ns, byte_offset FROM sources"
            ):
                out[str(row[0])] = (
                    int(row[1]),
                    int(row[2]),
                    int(row[3]),
                    int(row[4]),
                    int(row[5]),
                )
            return out

        try:
            return self._store.read(_query, read_opcodes=BULK_READ_OPCODES)
        except (FutureLedgerFormatError, OSError, sqlite3.Error) as exc:
            _LOG.warning("agents ledger checkpoint load failed (%s)", type(exc).__name__)
            return {}

    def ingest_jsonl_append(
        self,
        path: Path,
        extract_line: Callable[[bytes], UsageDelta | None],
        *,
        max_bytes: int = DEFAULT_INGEST_SLICE_BYTES,
        prefilter: bool = True,
    ) -> IngestResult:
        """Advance *path*'s append checkpoint by at most *max_bytes* and store new usage facts.

        Rejects any path outside ``self.home``. Verifies ``(dev, ino, size, mtime_ns)`` and
        the 256-byte tail anchor on the opened file descriptor so appends ingest only newly
        written bytes, while truncations or rotations reset and rebuild that source's facts
        cleanly. Lines longer than *max_bytes* up to :data:`MAX_LINE_BYTES` are read whole
        without stalling, and lines exceeding :data:`MAX_LINE_BYTES` are skipped past their
        next newline so ingestion never livelocks.
        """

        rel_path = _strict_home_relative(path, self.home)
        if rel_path is None:
            return IngestResult(
                changed=False,
                reset=False,
                bytes_read=0,
                new_offset=0,
                facts_written=0,
                more=False,
                failed=True,
            )
        existing = self.get_source(rel_path)
        try:
            fd = open_regular(path)
        except OSError:
            return IngestResult(
                changed=False,
                reset=False,
                bytes_read=0,
                new_offset=0,
                facts_written=0,
                more=False,
                failed=True,
            )
        try:
            info = os.fstat(fd)
            dev, ino, size, mtime_ns = info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
            if (
                existing is not None
                and existing.dev == dev
                and existing.ino == ino
                and existing.size == size
                and existing.mtime_ns == mtime_ns
                and existing.byte_offset == size
            ):
                return IngestResult(
                    changed=False,
                    reset=False,
                    bytes_read=0,
                    new_offset=existing.byte_offset,
                    facts_written=0,
                    more=False,
                )

            reset = False
            start_offset = 0
            if (
                existing is not None
                and existing.dev == dev
                and existing.ino == ino
                and size >= existing.byte_offset
                and _read_anchor(fd, existing.byte_offset) == existing.anchor_256b
            ):
                start_offset = existing.byte_offset
            elif existing is not None:
                reset = True

            if start_offset >= size:
                new_anchor = _read_anchor(fd, size)
                self._commit_source_slice(
                    rel_path=rel_path,
                    dev=dev,
                    ino=ino,
                    size=size,
                    mtime_ns=mtime_ns,
                    new_offset=size,
                    new_anchor=new_anchor,
                    reset=reset,
                    facts=(),
                    turn_models=(),
                    rate_limits=(),
                    invalid=0,
                    legacy=False,
                    primary=False,
                    limited=False,
                )
                return IngestResult(
                    changed=reset or existing is None,
                    reset=reset,
                    bytes_read=0,
                    new_offset=size,
                    facts_written=0,
                    more=False,
                )

            to_read = min(size - start_offset, max_bytes)
            chunk = os.pread(fd, to_read, start_offset)
            last_nl = chunk.rfind(b"\n")
            invalid = 0
            trailing_partial = False
            if last_nl == -1:
                if start_offset + len(chunk) < size:
                    # Single line exceeds max_bytes; scan up to MAX_LINE_BYTES for its '\n'
                    # so a large valid line (e.g. tool output) never stalls ingestion.
                    extended_limit = min(size - start_offset, MAX_LINE_BYTES + 1)
                    extended = (
                        chunk
                        if extended_limit <= len(chunk)
                        else chunk
                        + os.pread(fd, extended_limit - len(chunk), start_offset + len(chunk))
                    )
                    first_nl = extended.find(b"\n")
                    if first_nl != -1 and first_nl <= MAX_LINE_BYTES:
                        consumed = first_nl + 1
                        complete = extended[:consumed]
                    elif start_offset + len(extended) >= size and len(extended) <= MAX_LINE_BYTES:
                        # Trailing partial line between max_bytes and MAX_LINE_BYTES at EOF
                        # without '\n' yet: do not advance byte_offset into the partial record.
                        trailing_partial = True
                        consumed = 0
                        complete = b""
                    else:
                        # Overlong line exceeding MAX_LINE_BYTES: skip cleanly past its '\n'.
                        end_pos = _skip_past_overlong_line(fd, start_offset + len(extended), size)
                        consumed = end_pos - start_offset
                        complete = b""
                        invalid = 1
                elif len(chunk) > MAX_LINE_BYTES:
                    consumed = len(chunk)
                    complete = b""
                    invalid = 1
                else:
                    trailing_partial = True
                    consumed = 0
                    complete = b""
            else:
                consumed = last_nl + 1
                complete = chunk[:consumed]

            if trailing_partial:
                # Trailing partial line at EOF without '\n' yet. If a truncation/rotation
                # reset occurred, still wipe stale facts at offset 0 before returning.
                if reset:
                    self._commit_source_slice(
                        rel_path=rel_path,
                        dev=dev,
                        ino=ino,
                        size=size,
                        mtime_ns=mtime_ns,
                        new_offset=0,
                        new_anchor=b"",
                        reset=True,
                        facts=(),
                        turn_models=(),
                        rate_limits=(),
                        invalid=0,
                        legacy=False,
                        primary=False,
                        limited=False,
                    )
                return IngestResult(
                    changed=reset,
                    reset=reset,
                    bytes_read=0,
                    new_offset=start_offset,
                    facts_written=0,
                    more=False,
                )

            facts: list[UsageFactRecord] = []
            turn_models: list[tuple[str, str]] = []
            rate_limits: list[RateLimitRecord] = []
            legacy = False
            primary = False
            if complete:
                for raw_line in complete.splitlines():
                    if not raw_line:
                        continue
                    if len(raw_line) > MAX_LINE_BYTES:
                        invalid += 1
                        continue
                    if prefilter and not _passes_prefilter(raw_line):
                        continue
                    delta = extract_line(raw_line)
                    if delta is None:
                        if is_malformed_metering_line(raw_line, self.agent):
                            invalid += 1
                        continue
                    if delta.facts:
                        facts.extend(delta.facts)
                    if delta.turn_models:
                        turn_models.extend(delta.turn_models)
                    if delta.rate_limits:
                        rate_limits.extend(delta.rate_limits)
                    legacy = legacy or delta.legacy
                    primary = primary or delta.primary

            new_offset = start_offset + consumed
            new_anchor = _read_anchor(fd, new_offset)
            more = new_offset < size
        finally:
            os.close(fd)

        ok, disk_full = self._commit_source_slice(
            rel_path=rel_path,
            dev=dev,
            ino=ino,
            size=size,
            mtime_ns=mtime_ns,
            new_offset=new_offset,
            new_anchor=new_anchor,
            reset=reset,
            facts=facts,
            turn_models=turn_models,
            rate_limits=rate_limits,
            invalid=invalid,
            legacy=legacy,
            primary=primary,
            limited=more,
        )
        return IngestResult(
            changed=ok,
            reset=reset,
            bytes_read=consumed,
            new_offset=new_offset,
            facts_written=len(facts) if ok else 0,
            more=more and ok,
            failed=not ok,
            disk_full=disk_full,
        )

    def ingest_archive_jsonl(
        self,
        path: Path,
        extract_line: Callable[[bytes], UsageDelta | None],
        *,
        max_output_bytes: int = ARCHIVE_MAX_DECOMPRESSED_BYTES,
        prefilter: bool = True,
    ) -> IngestResult:
        """Ingest a compressed ``.jsonl.gz`` or ``.jsonl.zst`` archive once per stat generation.

        Uses :class:`ArtifactPath` bounded decompression on an ``open_regular`` file descriptor.
        Unchanged archives (matching ``(dev, ino, size, mtime_ns)`` with ``byte_offset == size``)
        return immediately without re-decompressing.
        """

        rel_path = _strict_home_relative(path, self.home)
        if rel_path is None:
            return IngestResult(
                changed=False,
                reset=False,
                bytes_read=0,
                new_offset=0,
                facts_written=0,
                more=False,
                failed=True,
            )
        existing = self.get_source(rel_path)
        try:
            fd = open_regular(path)
        except OSError:
            return IngestResult(
                changed=False,
                reset=False,
                bytes_read=0,
                new_offset=0,
                facts_written=0,
                more=False,
                failed=True,
            )
        facts: list[UsageFactRecord] = []
        turn_models: list[tuple[str, str]] = []
        rate_limits: list[RateLimitRecord] = []
        invalid = 0
        legacy = False
        primary = False
        limited = False
        spent = 0
        dev = ino = size = mtime_ns = 0
        fd_owned = True
        try:
            info = os.fstat(fd)
            dev, ino, size, mtime_ns = info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
            if (
                existing is not None
                and existing.dev == dev
                and existing.ino == ino
                and existing.size == size
                and existing.mtime_ns == mtime_ns
                and existing.byte_offset == size
            ):
                return IngestResult(
                    changed=False,
                    reset=False,
                    bytes_read=0,
                    new_offset=size,
                    facts_written=0,
                    more=False,
                )
            fd_owned = False
            with os.fdopen(fd, "rb") as raw_handle:
                artifact = ArtifactPath(path)
                stream = (
                    artifact.open_binary(
                        source=raw_handle,
                        max_output_bytes=max_output_bytes,
                    )
                    if artifact.is_compressed
                    else raw_handle
                )
                with stream as handle:
                    while True:
                        line = handle.readline(MAX_LINE_BYTES + 1)
                        if not line:
                            break
                        spent += len(line)
                        oversize = len(line) > MAX_LINE_BYTES and not line.endswith(b"\n")
                        while oversize:
                            rest = handle.readline(MAX_LINE_BYTES)
                            spent += len(rest)
                            if spent > max_output_bytes:
                                limited = True
                                break
                            oversize = bool(rest) and not rest.endswith(b"\n")
                        if spent > max_output_bytes:
                            limited = True
                            break
                        if len(line) > MAX_LINE_BYTES:
                            invalid += 1
                            continue
                        raw_line = line.strip()
                        if not raw_line:
                            continue
                        if prefilter and not _passes_prefilter(raw_line):
                            continue
                        delta = extract_line(raw_line)
                        if delta is None:
                            if is_malformed_metering_line(raw_line, self.agent):
                                invalid += 1
                            continue
                        if delta.facts:
                            facts.extend(delta.facts)
                        if delta.turn_models:
                            turn_models.extend(delta.turn_models)
                        if delta.rate_limits:
                            rate_limits.extend(delta.rate_limits)
                        legacy = legacy or delta.legacy
                        primary = primary or delta.primary
        except ArtifactDecompressionLimitError:
            limited = True
        except (ArtifactCompressionError, ArtifactDecompressionTimeoutError, OSError, EOFError):
            return IngestResult(
                changed=False,
                reset=False,
                bytes_read=0,
                new_offset=0,
                facts_written=0,
                more=False,
                failed=True,
            )
        finally:
            if fd_owned:
                os.close(fd)

        ok, disk_full = self._commit_source_slice(
            rel_path=rel_path,
            dev=dev,
            ino=ino,
            size=size,
            mtime_ns=mtime_ns,
            new_offset=size,
            new_anchor=b"",
            reset=existing is not None,
            facts=facts,
            turn_models=turn_models,
            rate_limits=rate_limits,
            invalid=invalid,
            legacy=legacy,
            primary=primary,
            limited=limited,
        )
        return IngestResult(
            changed=ok,
            reset=existing is not None,
            bytes_read=spent,
            new_offset=size,
            facts_written=len(facts) if ok else 0,
            more=False,
            failed=not ok,
            disk_full=disk_full,
        )

    def replace_source_facts(
        self,
        path: Path,
        *,
        dev: int,
        ino: int,
        size: int,
        mtime_ns: int,
        facts: Sequence[UsageFactRecord],
        turn_models: Sequence[tuple[str, str]] = (),
        rate_limits: Sequence[RateLimitRecord] = (),
        invalid: int = 0,
    ) -> bool:
        """Atomically replace all facts for a single-document source inside ``self.home``."""

        rel_path = _strict_home_relative(path, self.home)
        if rel_path is None:
            return False
        ok, _disk_full = self._commit_source_slice(
            rel_path=rel_path,
            dev=dev,
            ino=ino,
            size=size,
            mtime_ns=mtime_ns,
            new_offset=size,
            new_anchor=b"",
            reset=True,
            facts=facts,
            turn_models=turn_models,
            rate_limits=rate_limits,
            invalid=invalid,
            legacy=False,
            primary=bool(facts),
            limited=False,
        )
        return ok

    def _commit_source_slice(
        self,
        *,
        rel_path: str,
        dev: int,
        ino: int,
        size: int,
        mtime_ns: int,
        new_offset: int,
        new_anchor: bytes,
        reset: bool,
        facts: Sequence[UsageFactRecord],
        turn_models: Sequence[tuple[str, str]],
        rate_limits: Sequence[RateLimitRecord],
        invalid: int,
        legacy: bool,
        primary: bool,
        limited: bool,
    ) -> tuple[bool, bool]:
        now = time.time()

        def _write(conn: sqlite3.Connection) -> None:
            _check_schema(conn)
            row = conn.execute(
                "SELECT source_id FROM sources WHERE rel_path = ?", (rel_path,)
            ).fetchone()
            if row is None:
                cur = conn.execute(
                    "INSERT INTO sources "
                    "(rel_path, dev, ino, size, mtime_ns, byte_offset, anchor_256b, "
                    "invalid, legacy, primary_seen, limited, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        rel_path,
                        dev,
                        ino,
                        size,
                        mtime_ns,
                        new_offset,
                        new_anchor,
                        invalid,
                        int(legacy),
                        int(primary),
                        int(limited),
                        now,
                    ),
                )
                source_id = int(cur.lastrowid or 0)
            else:
                source_id = int(row[0])
                if reset:
                    conn.execute("DELETE FROM usage_facts WHERE source_id = ?", (source_id,))
                    conn.execute("DELETE FROM turn_models WHERE source_id = ?", (source_id,))
                    conn.execute("DELETE FROM rate_limits WHERE source_id = ?", (source_id,))
                    conn.execute(
                        "UPDATE sources SET dev = ?, ino = ?, size = ?, mtime_ns = ?, "
                        "byte_offset = ?, anchor_256b = ?, invalid = ?, legacy = ?, "
                        "primary_seen = ?, limited = ?, updated_at = ? WHERE source_id = ?",
                        (
                            dev,
                            ino,
                            size,
                            mtime_ns,
                            new_offset,
                            new_anchor,
                            invalid,
                            int(legacy),
                            int(primary),
                            int(limited),
                            now,
                            source_id,
                        ),
                    )
                else:
                    conn.execute(
                        "UPDATE sources SET dev = ?, ino = ?, size = ?, mtime_ns = ?, "
                        "byte_offset = ?, anchor_256b = ?, invalid = invalid + ?, "
                        "legacy = legacy | ?, primary_seen = primary_seen | ?, "
                        "limited = ?, updated_at = ? WHERE source_id = ?",
                        (
                            dev,
                            ino,
                            size,
                            mtime_ns,
                            new_offset,
                            new_anchor,
                            invalid,
                            int(legacy),
                            int(primary),
                            int(limited),
                            now,
                            source_id,
                        ),
                    )
            if facts:
                conn.executemany(
                    "INSERT INTO usage_facts "
                    "(source_id, response_id, at, model, input_tokens, output_tokens, "
                    "cached_input, cache_write_input, reasoning_output, turn_id, revision) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0) "
                    "ON CONFLICT(source_id, response_id) DO UPDATE SET "
                    "at = MIN(usage_facts.at, excluded.at), "
                    "model = COALESCE(excluded.model, usage_facts.model), "
                    "input_tokens = excluded.input_tokens, "
                    "output_tokens = excluded.output_tokens, "
                    "cached_input = excluded.cached_input, "
                    "cache_write_input = excluded.cache_write_input, "
                    "reasoning_output = excluded.reasoning_output, "
                    "turn_id = COALESCE(excluded.turn_id, usage_facts.turn_id), "
                    "revision = CASE WHEN "
                    "usage_facts.input_tokens != excluded.input_tokens OR "
                    "usage_facts.output_tokens != excluded.output_tokens OR "
                    "(usage_facts.model IS NOT NULL AND excluded.model IS NOT NULL AND "
                    "usage_facts.model != excluded.model) "
                    "THEN usage_facts.revision + 1 ELSE usage_facts.revision END",
                    [
                        (
                            source_id,
                            f.response_id,
                            f.at,
                            f.model,
                            f.input_tokens,
                            f.output_tokens,
                            f.cached_input,
                            f.cache_write_input,
                            f.reasoning_output,
                            f.turn_id,
                        )
                        for f in facts
                    ],
                )
            if turn_models:
                conn.executemany(
                    "INSERT INTO turn_models (source_id, turn_id, model) VALUES (?, ?, ?) "
                    "ON CONFLICT(source_id, turn_id) DO UPDATE SET model = excluded.model",
                    [(source_id, turn_id, model) for turn_id, model in turn_models],
                )
            if rate_limits:
                conn.executemany(
                    "INSERT INTO rate_limits (source_id, at, window, used_pct, reset_at) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(source_id, at, window) DO UPDATE SET "
                    "used_pct = excluded.used_pct, reset_at = excluded.reset_at",
                    [(source_id, r.at, r.window, r.used_pct, r.reset_at) for r in rate_limits],
                )

        try:
            self._store.write(_write)
        except sqlite3.OperationalError as exc:
            self._add_write_errors(1)
            return False, getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            self._add_write_errors(1)
            return False, False
        return True, False

    def query_usage_facts(
        self, since: float | None = None, until: float | None = None
    ) -> list[UsageFactRecord]:
        """Read stored usage facts in ``[since, until)`` joined with persisted turn models."""

        def _query(conn: sqlite3.Connection) -> list[UsageFactRecord]:
            _check_schema(conn)
            conn.execute("BEGIN")
            clauses: list[str] = []
            args: list[object] = []
            if since is not None:
                clauses.append("f.at >= ?")
                args.append(since)
            if until is not None:
                clauses.append("f.at < ?")
                args.append(until)
            where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                "SELECT f.response_id, f.at, COALESCE(f.model, t.model), "
                "f.input_tokens, f.output_tokens, f.cached_input, "
                "f.cache_write_input, f.reasoning_output, f.turn_id "
                "FROM usage_facts f "
                "LEFT JOIN turn_models t "
                "ON t.source_id = f.source_id AND t.turn_id = f.turn_id"
                f"{where} ORDER BY f.at ASC, f.response_id ASC",
                tuple(args),
            ).fetchall()
            return [
                UsageFactRecord(
                    response_id=str(r[0]),
                    at=float(r[1]),
                    model=str(r[2]) if isinstance(r[2], str) else None,
                    input_tokens=int(r[3]),
                    output_tokens=int(r[4]),
                    cached_input=int(r[5]) if isinstance(r[5], int) else None,
                    cache_write_input=int(r[6]) if isinstance(r[6], int) else None,
                    reasoning_output=int(r[7]) if isinstance(r[7], int) else None,
                    turn_id=str(r[8]) if isinstance(r[8], str) else None,
                )
                for r in rows
            ]

        try:
            return self._store.read(_query, read_opcodes=BULK_READ_OPCODES)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            return []

    def query_usage_facts_for_sources(
        self,
        rel_paths: Sequence[str],
        *,
        since: float | None = None,
        until: float | None = None,
    ) -> tuple[list[tuple[UsageFactRecord, int, str]], dict[str, int]]:
        """Read usage facts, revision counts, and source rel_paths scoped strictly to *rel_paths*.

        Returns ``(rows, source_stats)`` where each row is ``(fact, revision, rel_path)`` and
        ``source_stats`` summarizes ``invalid``, ``legacy_only``, ``limited``, and
        ``query_failed`` across the matched checkpoints.

        Uses one ``idx_usage_facts_at`` scan (avoiding both per-batch full index rescans and
        SQL temp B-tree sorting) and skips ``turn_models`` unless rows actually carry a
        missing model with a ``turn_id``.
        """

        if not rel_paths:
            return [], {"invalid": 0, "legacy_only": 0, "limited": 0, "query_failed": 0}
        unique_paths = sorted(set(rel_paths))

        def _query(
            conn: sqlite3.Connection,
        ) -> tuple[list[tuple[UsageFactRecord, int, str]], dict[str, int]]:
            _check_schema(conn)
            conn.execute("BEGIN")
            # Chunk IN-lists below SQLite's variable limit.
            source_map: dict[int, str] = {}
            invalid = 0
            legacy_only = 0
            limited = 0
            for start_i in range(0, len(unique_paths), 400):
                batch = unique_paths[start_i : start_i + 400]
                marks = ",".join("?" for _ in batch)
                for row in conn.execute(
                    f"SELECT source_id, rel_path, invalid, legacy, primary_seen, limited "
                    f"FROM sources WHERE rel_path IN ({marks})",
                    tuple(batch),
                ).fetchall():
                    source_map[int(row[0])] = str(row[1])
                    invalid += int(row[2])
                    if int(row[3]) and not int(row[4]):
                        legacy_only += 1
                    if int(row[5]):
                        limited += 1
            if not source_map:
                return [], {
                    "invalid": invalid,
                    "legacy_only": legacy_only,
                    "limited": limited,
                    "query_failed": 0,
                }
            clauses: list[str] = []
            args: list[object] = []
            if len(source_map) <= 200:
                marks = ",".join("?" for _ in source_map)
                clauses.append(f"source_id IN ({marks})")
                args.extend(sorted(source_map))
            if since is not None:
                clauses.append("at > ?")
                args.append(since)
            if until is not None:
                clauses.append("at <= ?")
                args.append(until)
            where = f" WHERE {' AND '.join(clauses)}" if clauses else ""

            # Stream via cursor iteration so unmatched sources never allocate Python tuples,
            # and load turn_models only when a matched row needs a fallback model.
            matched: list[
                tuple[
                    int,
                    str,
                    float,
                    str | None,
                    int,
                    int,
                    int | None,
                    int | None,
                    int | None,
                    str | None,
                    int,
                ]
            ] = []
            needed_sources: set[int] = set()
            for r in conn.execute(
                "SELECT source_id, response_id, at, model, input_tokens, output_tokens, "
                "cached_input, cache_write_input, reasoning_output, turn_id, revision "
                f"FROM usage_facts{where}",
                tuple(args),
            ):
                sid = int(r[0])
                if sid not in source_map:
                    continue
                model_val = r[3] if isinstance(r[3], str) else None
                tid_val = r[9] if isinstance(r[9], str) else None
                matched.append(
                    (
                        sid,
                        str(r[1]),
                        float(r[2]),
                        model_val,
                        int(r[4]),
                        int(r[5]),
                        int(r[6]) if isinstance(r[6], int) else None,
                        int(r[7]) if isinstance(r[7], int) else None,
                        int(r[8]) if isinstance(r[8], int) else None,
                        tid_val,
                        int(r[10]),
                    )
                )
                if model_val is None and tid_val is not None:
                    needed_sources.add(sid)

            turn_models: dict[tuple[int, str], str] = {}
            if needed_sources:
                needed_list = sorted(needed_sources)
                for start_i in range(0, len(needed_list), 400):
                    batch_ids = needed_list[start_i : start_i + 400]
                    marks = ",".join("?" for _ in batch_ids)
                    for sid_raw, tid_raw, mod_raw in conn.execute(
                        f"SELECT source_id, turn_id, model FROM turn_models "
                        f"WHERE source_id IN ({marks})",
                        tuple(batch_ids),
                    ).fetchall():
                        if isinstance(tid_raw, str) and isinstance(mod_raw, str):
                            turn_models[(int(sid_raw), tid_raw)] = mod_raw

            facts_out: list[tuple[UsageFactRecord, int, str]] = []
            for (
                sid,
                resp_id,
                at_val,
                model_val,
                in_tok,
                out_tok,
                cached_in,
                cw_in,
                reas_out,
                tid_val,
                rev_val,
            ) in matched:
                model = (
                    turn_models.get((sid, tid_val))
                    if model_val is None and tid_val is not None
                    else model_val
                )
                facts_out.append(
                    (
                        UsageFactRecord(
                            response_id=resp_id,
                            at=at_val,
                            model=model,
                            input_tokens=in_tok,
                            output_tokens=out_tok,
                            cached_input=cached_in,
                            cache_write_input=cw_in,
                            reasoning_output=reas_out,
                            turn_id=tid_val,
                        ),
                        rev_val,
                        source_map[sid],
                    )
                )
            return facts_out, {
                "invalid": invalid,
                "legacy_only": legacy_only,
                "limited": limited,
                "query_failed": 0,
            }

        try:
            return self._store.read(_query, read_opcodes=BULK_READ_OPCODES)
        except (FutureLedgerFormatError, OSError, sqlite3.Error) as exc:
            _LOG.warning("agents ledger usage query failed (%s)", type(exc).__name__)
            return [], {"invalid": 0, "legacy_only": 0, "limited": 0, "query_failed": 1}

    def query_latest_rate_limits(
        self,
        *,
        rel_paths: Sequence[str] | None = None,
        since: float | None = None,
        until: float | None = None,
    ) -> list[RateLimitRecord]:
        """Return the latest observed rate-limit sample per window in ``[since, until]``."""

        if rel_paths is not None and not rel_paths:
            return []
        unique_paths = sorted(set(rel_paths)) if rel_paths is not None else None

        def _query(conn: sqlite3.Connection) -> list[RateLimitRecord]:
            _check_schema(conn)
            conn.execute("BEGIN")
            allowed_ids: set[int] | None = None
            if unique_paths is not None:
                allowed_ids = set()
                for start_i in range(0, len(unique_paths), 400):
                    batch = unique_paths[start_i : start_i + 400]
                    marks = ",".join("?" for _ in batch)
                    allowed_ids.update(
                        int(r[0])
                        for r in conn.execute(
                            f"SELECT source_id FROM sources WHERE rel_path IN ({marks})",
                            tuple(batch),
                        ).fetchall()
                    )
                if not allowed_ids:
                    return []
            clauses: list[str] = []
            args: list[object] = []
            if since is not None:
                clauses.append("at >= ?")
                args.append(since)
            if until is not None:
                clauses.append("at <= ?")
                args.append(until)
            where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
            latest_by_window: dict[str, tuple[float, int, RateLimitRecord]] = {}
            for row in conn.execute(
                f"SELECT source_id, window, at, used_pct, reset_at FROM rate_limits{where}",
                tuple(args),
            ):
                sid = int(row[0])
                if allowed_ids is not None and sid not in allowed_ids:
                    continue
                win = str(row[1])
                at_val = float(row[2])
                prev = latest_by_window.get(win)
                if prev is not None and (prev[0], prev[1]) >= (at_val, sid):
                    continue
                latest_by_window[win] = (
                    at_val,
                    sid,
                    RateLimitRecord(
                        at=at_val,
                        window=win,
                        used_pct=float(row[3]) if isinstance(row[3], (int, float)) else None,
                        reset_at=float(row[4]) if isinstance(row[4], (int, float)) else None,
                    ),
                )
            return [latest_by_window[w][2] for w in sorted(latest_by_window)]

        try:
            return self._store.read(_query, read_opcodes=BULK_READ_OPCODES)
        except (FutureLedgerFormatError, OSError, sqlite3.Error) as exc:
            _LOG.warning("agents ledger rate-limits query failed (%s)", type(exc).__name__)
            return []

    def source_counts(self) -> Mapping[str, int]:
        """Lightweight table counts for diagnostics and tests."""

        def _query(conn: sqlite3.Connection) -> dict[str, int]:
            _check_schema(conn)
            conn.execute("BEGIN")
            return {
                table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in ("sources", "sessions", "usage_facts", "turn_models", "rate_limits")
            }

        try:
            return self._store.read(_query, read_opcodes=BULK_READ_OPCODES)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            return {
                "sources": 0,
                "sessions": 0,
                "usage_facts": 0,
                "turn_models": 0,
                "rate_limits": 0,
            }


__all__ = [
    "ANCHOR_BYTES",
    "DEFAULT_INGEST_SLICE_BYTES",
    "LEDGER_SCHEMA",
    "USAGE_PREFILTER_TOKENS",
    "AgentLedger",
    "FutureLedgerFormatError",
    "IngestResult",
    "RateLimitRecord",
    "SourceCheckpoint",
    "UsageDelta",
    "UsageFactRecord",
    "check_ledgers_compatibility",
    "is_malformed_metering_line",
    "ledger_filename",
]
