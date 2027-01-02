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
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from metabrowser.plugin_api import (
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

PLUGIN_NAME: Final = "agents"

# Fail-closed schema version stored in PRAGMA user_version. A database written by a newer
# Metabrowser build raises FutureLedgerFormatError before any RW open and is never mutated.
LEDGER_SCHEMA: Final = 1

# Tail byte anchor verified before trusting a persisted byte_offset for incremental append.
ANCHOR_BYTES: Final = 256

# Maximum bytes read per incremental source ingestion slice so one huge file never stalls
# the hot lane or holds the GIL.
DEFAULT_INGEST_SLICE_BYTES: Final = 2 * 1024 * 1024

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
        self.agent = agent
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
            raw_rows = self._store.read(_query)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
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
                changed=False, reset=False, bytes_read=0, new_offset=0, facts_written=0, more=False
            )
        existing = self.get_source(rel_path)
        try:
            fd = open_regular(path)
        except OSError:
            return IngestResult(
                changed=False, reset=False, bytes_read=0, new_offset=0, facts_written=0, more=False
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
            else:
                consumed = last_nl + 1
                complete = chunk[:consumed]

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

        ok = self._commit_source_slice(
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
            more=more,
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
        return self._commit_source_slice(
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
    ) -> bool:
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
                    "at = excluded.at, "
                    "model = COALESCE(excluded.model, usage_facts.model), "
                    "input_tokens = excluded.input_tokens, "
                    "output_tokens = excluded.output_tokens, "
                    "cached_input = excluded.cached_input, "
                    "cache_write_input = excluded.cache_write_input, "
                    "reasoning_output = excluded.reasoning_output, "
                    "turn_id = COALESCE(excluded.turn_id, usage_facts.turn_id), "
                    "revision = CASE WHEN "
                    "usage_facts.input_tokens != excluded.input_tokens OR "
                    "usage_facts.output_tokens != excluded.output_tokens "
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
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
            self._add_write_errors(1)
            return False
        return True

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
            return self._store.read(_query)
        except (FutureLedgerFormatError, OSError, sqlite3.Error):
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
            return self._store.read(_query)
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
    "ledger_filename",
]
