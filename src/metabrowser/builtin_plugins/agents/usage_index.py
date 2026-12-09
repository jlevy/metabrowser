"""Private source-generation checkpoints and metering evidence for historical windows."""

from __future__ import annotations

import gzip
import hashlib
import os
import sqlite3
import threading
import zlib
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import IO, Final, Protocol, cast
from uuid import uuid4

from metabrowser.plugin_api import (
    PluginCacheUnavailableError,
    open_source_file,
    plugin_cache_directory,
)

from .model import Agent
from .readers import MAX_LINE_BYTES
from .usage import Observation, Response
from .usage_sources import parse_meter_lines


class _Zstd(Protocol):
    ZstdFile: Callable[[IO[bytes], str], IO[bytes]]
    ZstdError: type[Exception]
    compress: Callable[[bytes], bytes]


def _native_zstd() -> _Zstd | None:
    try:
        return cast("_Zstd", import_module("compression.zstd"))
    except ImportError:
        # Python before 3.14 and builds without the codec use partial coverage.
        return None


zstd = _native_zstd()

# The largest measured Codex rollout was 514 MB (catalog.py); allow a GiB of
# decoded output per compressed stream. A plain file is already bounded by its
# observed size. An oversized record is skipped with an explicit coverage note.
ARCHIVE_BYTES: Final = 1024**3
BATCH_BYTES: Final = 1024**2


class Interrupted(Exception):
    """The source root or its request lifetime ended."""


class UnsupportedArchive(Exception):
    """This source needs a decoder unavailable on this runtime."""


@dataclass(frozen=True, slots=True)
class Source:
    path: str
    home: str
    agent: Agent
    activity: float


@dataclass(slots=True)
class Scan:
    invalid: int = 0
    legacy: bool = False
    primary: bool = False
    limited: bool = False
    offset: int = 0


# The six-hour Codex qualification indexed 152 active sources in 35 MiB before
# normalizing path references. Keep the per-root database within 512 MiB on
# disk and within 128 MiB when private storage is unavailable.
DISK_INDEX_BYTES: Final = 512 * 1024**2
MEMORY_INDEX_BYTES: Final = 128 * 1024**2


class Index:
    """Private disk cache, or a shared memory cache for this served root."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.memory: sqlite3.Connection | None = None
        self.uri = f"file:meter-{uuid4().hex}?mode=memory&cache=shared"
        self.lock = threading.Lock()

    def close(self) -> None:
        with self.lock:
            if self.memory is not None:
                self.memory.close()
                self.memory = None

    def connect(self) -> sqlite3.Connection:
        try:
            directory = plugin_cache_directory("agents")
            key = hashlib.sha256(os.fsencode(self.root)).hexdigest()[:24]
            # v3 includes final archive records without a line terminator.
            path = directory / f"meter-history-v3-{key}.sqlite"
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            os.close(fd)
            db = sqlite3.connect(path, timeout=3)
            budget = DISK_INDEX_BYTES
        except (OSError, PluginCacheUnavailableError):
            with self.lock:
                if self.memory is None:
                    self.memory = sqlite3.connect(self.uri, uri=True, check_same_thread=False)
                db = sqlite3.connect(self.uri, uri=True)
            budget = MEMORY_INDEX_BYTES
        _initialize(db, budget)
        return db


def _initialize(db: sqlite3.Connection, budget: int) -> None:
    try:
        page = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={budget // page}")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY,path TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS sources(path INTEGER PRIMARY KEY, dev INTEGER, ino INTEGER, size INTEGER, stamp INTEGER,
            offset INTEGER, anchor BLOB, invalid INTEGER, legacy INTEGER, primary_seen INTEGER, limited INTEGER);
        CREATE TABLE IF NOT EXISTS facts(path INTEGER, home TEXT, agent TEXT, id TEXT, at REAL, model TEXT,
            input INTEGER, output INTEGER, cached INTEGER, written INTEGER, reasoning INTEGER, turn TEXT);
        CREATE INDEX IF NOT EXISTS source_facts ON facts(path);
        CREATE TABLE IF NOT EXISTS turns(path INTEGER, turn TEXT, model TEXT, PRIMARY KEY(path,turn));
        CREATE TEMP TABLE selected(path INTEGER PRIMARY KEY);
        """)
    except sqlite3.Error:
        db.close()
        raise


@contextmanager
def _stream(fd: int, suffix: str) -> Generator[IO[bytes]]:
    with os.fdopen(os.dup(fd), "rb") as raw:
        if suffix == ".gz":
            with gzip.GzipFile(fileobj=raw, mode="rb") as gz:
                yield cast("IO[bytes]", gz)
        elif suffix == ".zst":
            if zstd is None:
                raise UnsupportedArchive
            with zstd.ZstdFile(raw, "rb") as zs:
                yield zs
        else:
            yield raw


def _lines(
    stream: IO[bytes], scan: Scan, limit: int, stopped: threading.Event, *, finalized: bool
) -> Iterator[list[bytes]]:
    batch: list[bytes] = []
    used = 0
    while scan.offset < limit:
        if stopped.is_set():
            raise Interrupted
        raw = stream.readline(min(MAX_LINE_BYTES + 1, limit - scan.offset))
        if not raw:
            break
        if len(raw) > MAX_LINE_BYTES:
            scan.invalid += 1
            scan.offset += len(raw)
            while not raw.endswith(b"\n") and scan.offset < limit:
                if stopped.is_set():
                    raise Interrupted
                raw = stream.readline(min(BATCH_BYTES, limit - scan.offset))
                scan.offset += len(raw)
                if not raw:
                    break
            continue
        if not raw.endswith(b"\n") and (not finalized or scan.offset + len(raw) >= limit):
            # Mutable files resume this record after an append. Archives may end
            # without LF, but reaching the byte cap is not evidence of EOF.
            break
        scan.offset += len(raw)
        batch.append(raw)
        used += len(raw)
        if used >= BATCH_BYTES:
            yield batch
            batch = []
            used = 0
    if batch:
        yield batch


def _anchor(fd: int, offset: int) -> bytes:
    left = max(0, offset - 128)
    return hashlib.blake2s(
        os.pread(fd, min(128, offset), 0) + os.pread(fd, offset - left, left), digest_size=16
    ).digest()


def index_source(db: sqlite3.Connection, source: Source, stopped: threading.Event) -> Scan:
    with open_source_file(source.path) as fd, db:
        st = os.fstat(fd)
        signature = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
        known = db.execute("SELECT id FROM files WHERE path=?", (source.path,)).fetchone()
        if known is None:
            db.execute("INSERT OR IGNORE INTO files(path) VALUES(?)", (source.path,))
            known = db.execute("SELECT id FROM files WHERE path=?", (source.path,)).fetchone()
        file_id = known[0]
        cached = db.execute(
            "SELECT dev,ino,size,stamp,offset,anchor,invalid,legacy,primary_seen,limited FROM sources WHERE path=?",
            (file_id,),
        ).fetchone()
        if cached and tuple(cached[:4]) == signature:
            db.execute("INSERT OR IGNORE INTO selected VALUES(?)", (file_id,))
            return Scan(cached[6], bool(cached[7]), bool(cached[8]), bool(cached[9]), cached[4])
        suffix = Path(source.path).suffix
        compressed = suffix in (".gz", ".zst")
        append = (
            cached is not None
            and not compressed
            and tuple(cached[:2]) == signature[:2]
            and st.st_size > cached[2]
            and _anchor(fd, cached[4]) == cached[5]
        )
        scan = Scan()
        models: dict[str, str] = {}
        if append and cached:
            scan = Scan(cached[6], bool(cached[7]), bool(cached[8]), False, cached[4])
            models.update(db.execute("SELECT turn,model FROM turns WHERE path=?", (file_id,)))
        else:
            db.execute("DELETE FROM facts WHERE path=?", (file_id,))
            db.execute("DELETE FROM turns WHERE path=?", (file_id,))
        with _stream(fd, suffix) as stream:
            if append:
                stream.seek(scan.offset)
            for batch in _lines(
                stream,
                scan,
                ARCHIVE_BYTES if compressed else st.st_size,
                stopped,
                finalized=compressed,
            ):
                facts, legacy, invalid = parse_meter_lines(batch, source.agent, models)
                scan.invalid += invalid
                scan.legacy |= legacy
                scan.primary |= bool(facts)
                db.executemany(
                    "INSERT INTO facts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        (
                            file_id,
                            source.home,
                            source.agent,
                            f.identity,
                            f.response.at,
                            f.response.model,
                            f.response.input,
                            f.response.output,
                            f.response.cached_input,
                            f.response.cache_write_input,
                            f.response.reasoning_output,
                            f.turn,
                        )
                        for f in facts
                    ),
                )
            if compressed and stream.tell() >= ARCHIVE_BYTES:
                scan.limited = True
        if not compressed:
            # Growing files retain the sampled EOF and resume there on the next
            # pass; a truncate or same-size rewrite invalidates the transaction.
            end = os.fstat(fd)
            if end.st_size < st.st_size or (
                end.st_size == st.st_size and end.st_mtime_ns != st.st_mtime_ns
            ):
                raise OSError("rollout changed while indexing")
        elif os.fstat(fd).st_mtime_ns != st.st_mtime_ns:
            raise OSError("archive changed while indexing")
        if stopped.is_set():
            raise Interrupted
        db.executemany(
            "INSERT OR REPLACE INTO turns VALUES(?,?,?)",
            ((file_id, t, m) for t, m in models.items()),
        )
        db.execute(
            "INSERT OR REPLACE INTO sources VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                file_id,
                *signature,
                scan.offset,
                b"" if compressed else _anchor(fd, scan.offset),
                scan.invalid,
                scan.legacy,
                scan.primary,
                scan.limited,
            ),
        )
        db.execute("INSERT OR IGNORE INTO selected VALUES(?)", (file_id,))
        return scan


def ordered(db: sqlite3.Connection) -> Iterator[tuple[str, Observation]]:
    # Disjoint homes stay disjoint. A checked source's facts can be used only
    # after it has been authorized and opened for this pass (the temp selection).
    cursor = db.execute("""
    SELECT f.home,f.id,f.at,f.agent,coalesce(f.model,t.model) AS attributed,f.input,f.output,f.cached,f.written,f.reasoning
    FROM selected s CROSS JOIN facts f INDEXED BY source_facts ON f.path=s.path LEFT JOIN turns t ON t.path=f.path AND t.turn=f.turn
    ORDER BY f.home,f.agent,f.id,f.at,coalesce(f.model,t.model,''),f.input,f.output,f.cached,f.written,f.reasoning
    """)
    for home, key, at, agent, model, inp, out, cached, written, reason in cursor:
        yield home, Observation(key, Response(at, agent, model, inp, out, cached, written, reason))


def archive_errors() -> tuple[type[BaseException], ...]:
    return (EOFError, zlib.error, zstd.ZstdError) if zstd else (EOFError, zlib.error)
