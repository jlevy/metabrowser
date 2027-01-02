"""A folder's published collection snapshot. Reads and refreshes run in a worker."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import sqlite3
import stat
import threading
import time
from collections import OrderedDict, defaultdict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from dataclasses import field as dc_field
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal, cast

from metabrowser.home import PrivateStorageError
from metabrowser.ignore_filter import IgnoreFilter
from metabrowser.plugin_api import (
    PluginCacheUnavailableError,
    plugin_cache_directory,
    register_root_callback,
)
from metabrowser.storage_lease import bound_cache_worker

from .offer import (
    _SCOPED_NOISE_DIRS,
    IGNORED_DOT_DIRS,
    POINTER_BYTES,
    SNIFF_BYTES,
    has_schema_marker,
    is_data_filename,
    is_schema_filename,
    is_valid_external_markdown_path,
    is_valid_relative_posix_path,
    make_collection_ignore_filter,
    may_be_record_bytes,
    pointer_enters_denied_dir,
    pointer_has_hidden_segment,
    prefix_may_have_hidden_schema_pointer,
    relative_schema_pointer,
)

if TYPE_CHECKING:
    from softschema.collection import (
        CollectionFile,
        CollectionListing,
        CollectionRecord,
        CollectionScan,
        CollectionSchema,
    )

    from metabrowser.cache.local_sqlite import LocalSqlitePool

LOG = logging.getLogger(__name__)
_FORMAT: Final = "softschema-collection-v4"
SOFTSCHEMA_CACHE_SCHEMA_VERSION: Final = 1
_REFRESH_SECONDS = 3.0
INDEX_LIMIT = 4
# Leave time for the CLI's 30-second request deadline to return the index state.
INDEX_WAIT_SECONDS = 20.0

# Tight per-cell payload limits for the normalized SoftSchema SQLite cache
# (`docs/project/architecture/arch-sqlite.md` §6). Measured 2026-12-31 on macOS (arm64,
# Python 3.14): structured record JSON (`values_json`, `metadata_json`, `host_json`) is
# typically 0.3–8 KiB and compiled schemas are 2–50 KiB; 256 KiB admits large schemas and
# dense records while retiring the former 16 MiB single-row JSON snapshot cliff. Markdown
# prose bodies above 64 KiB stay authoritative on disk (`body_external = 1`) and are read
# on demand in `CollectionSource.record()` rather than duplicated inside SQLite B-trees.
SOFTSCHEMA_CELL_MAX_BYTES: Final = 256 * 1024
SOFTSCHEMA_BODY_INLINE_MAX_BYTES: Final = 64 * 1024

# Maintenance thresholds for `passive_checkpoint` and bounded `VACUUM` under `DirLock`.
# Measured 2026-12-31 on macOS (arm64, Python 3.14, SQLite 3.53.1, normalized v4 rows):
# - Fresh bulk build (0 freelist pages): `PASSIVE` checkpoint took 26.4 ms at 1,000 rows,
#   192.7 ms at 5,000 rows (20.68 MiB), and 1,381.1 ms at 20,000 rows (82.62 MiB), whereas
#   `VACUUM` took 167.6 ms / 713.1 ms / 4,433.9 ms (3.0x-6.3x slower) to save < 0.4% space.
# Initial bulk builds therefore flush WAL via `passive_checkpoint` (triggered once writes
# reach `SOFTSCHEMA_PASSIVE_CHECKPOINT_MIN_WRITES`), and one-shot `VACUUM` runs only after
# real deletion churn >= `SOFTSCHEMA_VACUUM_DELETE_MIN_ROWS`, recording `vacuumed_gen` in
# `meta` so it never repeats on routine saves.
SOFTSCHEMA_VACUUM_DELETE_MIN_ROWS: Final = 500
SOFTSCHEMA_PASSIVE_CHECKPOINT_MIN_WRITES: Final = 250
# Read opcode ceiling for loading normalized rows up to `_DEFAULT_MAX_ENTRIES` (50,000 files).
# At ~25 opcodes per file+record row (~125k opcodes for 5,000 rows), 5,000,000 opcodes
# comfortably loads 50,000-file collections while bounding runaway queries.
_CACHE_READ_OPCODES: Final = 5_000_000
# Defensive bounds for JSON deserialization inside `_load()` (matches `routes.py` /
# `frontmatter_yaml.YAML_MAX_DEPTH`), preventing pathological nesting from triggering
# `RecursionError` in `copy.deepcopy()` or exhausting memory on tampered caches.
_CACHE_JSON_MAX_DEPTH: Final = 64
_CACHE_JSON_MAX_NODES: Final = 65_536

# Bound cumulative pre-reads during explicit schema discovery before `max_total_bytes`
# applies, and cache small prefetched files (up to 4 MiB) so `read_file` never re-opens
# files already read during discovery.
_DISCOVERY_READ_MAX_BYTES: Final = 16 * 1024 * 1024
_PREFETCH_TOTAL_MAX_BYTES: Final = 4 * 1024 * 1024
_DEFAULT_MAX_ENTRIES: Final = 50_000
_DEFAULT_MAX_FILE_BYTES: Final = 1024 * 1024
_DEFAULT_MAX_TOTAL_BYTES: Final = 64 * 1024 * 1024
_SOFTSCHEMA_SNAPSHOT_VERSION: Final = 4
_ARTIFACT_SUFFIX_TUPLE: Final = (".md", ".yaml", ".yml", ".json")
_SCHEMA_FOLDERS: Final = ("_schemas", "schemas")
COLLECTION_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="softschema-collection")
_LOCK = threading.Lock()

type CollectionPhase = Literal["discovering", "indexing", "ready", "failed"]
type _SchemaEntry = tuple[str, str, str, str | None]

# Exact normalized schema (zero SQL triggers, views, or virtual tables). Initialization
# and admission share these exact definitions so neither can drift independently.
_COLLECTION_SCHEMA: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "meta",
        "meta",
        "CREATE TABLE meta("
        "id INTEGER PRIMARY KEY CHECK (id = 1), "
        "generation TEXT NOT NULL, "
        "complete INTEGER NOT NULL, "
        "reader_identity TEXT NOT NULL, "
        "ignore_id TEXT NOT NULL, "
        "saved_at REAL NOT NULL, "
        "vacuumed_gen TEXT)",
    ),
    (
        "table",
        "files",
        "files",
        "CREATE TABLE files("
        "path TEXT PRIMARY KEY, "
        "stamp TEXT NOT NULL, "
        "size INTEGER NOT NULL, "
        "kind TEXT NOT NULL, "
        "schema_digest TEXT, "
        "bound_contract TEXT)",
    ),
    ("index", "sqlite_autoindex_files_1", "files", None),
    (
        "index",
        "files_bound_contract",
        "files",
        "CREATE INDEX files_bound_contract ON files(bound_contract)",
    ),
    (
        "table",
        "schemas",
        "schemas",
        "CREATE TABLE schemas("
        "path TEXT PRIMARY KEY, "
        "digest TEXT NOT NULL, "
        "contract TEXT, "
        "document_json TEXT NOT NULL)",
    ),
    ("index", "sqlite_autoindex_schemas_1", "schemas", None),
    (
        "table",
        "records",
        "records",
        "CREATE TABLE records("
        "path TEXT PRIMARY KEY, "
        "profile TEXT NOT NULL, "
        "state TEXT NOT NULL, "
        "metadata_json TEXT, "
        "values_json TEXT, "
        "host_json TEXT NOT NULL, "
        "body_text TEXT NOT NULL, "
        "body_external INTEGER NOT NULL DEFAULT 0, "
        "schema_path TEXT, "
        "errors_json TEXT NOT NULL, "
        "repairs_json TEXT NOT NULL, "
        "envelope TEXT, "
        "execution_json TEXT NOT NULL)",
    ),
    ("index", "sqlite_autoindex_records_1", "records", None),
    (
        "index",
        "records_schema_path",
        "records",
        "CREATE INDEX records_schema_path ON records(schema_path)",
    ),
    (
        "table",
        "problems",
        "problems",
        "CREATE TABLE problems("
        "seq INTEGER PRIMARY KEY, "
        "path TEXT NOT NULL, "
        "code TEXT NOT NULL, "
        "detail_json TEXT NOT NULL)",
    ),
)
_EXPECTED_SCHEMA: Final[frozenset[_SchemaEntry]] = frozenset(_COLLECTION_SCHEMA)
# SQLite's own internal query-planner statistics table created by `PRAGMA optimize` on
# clean pool shutdown. Matched by exact 4-tuple only, never a wildcard.
_SQLITE_INTERNAL_SCHEMA: Final[frozenset[_SchemaEntry]] = frozenset(
    {("table", "sqlite_stat1", "sqlite_stat1", "CREATE TABLE sqlite_stat1(tbl,idx,stat)")}
)
_SCHEMA_QUERY_LIMIT: Final = len(_COLLECTION_SCHEMA) + len(_SQLITE_INTERNAL_SCHEMA) + 1

_DAMAGED_SQLITE_CODES: Final = frozenset({sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB})
_TRANSIENT_SQLITE_CODES: Final = frozenset(
    {
        sqlite3.SQLITE_BUSY,
        sqlite3.SQLITE_LOCKED,
        sqlite3.SQLITE_NOMEM,
        sqlite3.SQLITE_IOERR,
        sqlite3.SQLITE_CANTOPEN,
        sqlite3.SQLITE_PERM,
        sqlite3.SQLITE_READONLY,
        sqlite3.SQLITE_FULL,
    }
)
_VALID_RECORD_STATES: Final = frozenset(
    {"valid", "repaired", "invalid", "unbound", "unreadable", "malformed"}
)
_VALID_EXECUTIONS: Final = frozenset({"not_run", "completed", "errored"})
_VALID_FILE_KINDS: Final = frozenset({"schema", "record", "schema_invalid", "plain", "other"})
# Non-deterministic or truncated-walk problems that should re-attempt on subsequent refreshes
# instead of reusing the prior snapshot via the warm no-op fast path.
_TRANSIENT_PROBLEM_CODES: Final = frozenset(
    {
        "file_unreadable",
        "entry_limit",
        "entry_unreadable",
        "directory_unreadable",
        "problem_limit",
    }
)


def _is_transient_temp_name(name: str) -> bool:
    """True for transient atomic-write and editor swap/backup filenames."""
    lower = name.lower()
    return lower.endswith((".tmp", "~")) or name.startswith(".#")


class _SoftSchemaCacheIncompatibleError(ValueError):
    """The SQLite cache header, ``user_version``, or ``sqlite_schema`` does not match."""


def _sqlite_pool() -> LocalSqlitePool:
    """Import ``LOCAL_SQLITE_POOL`` lazily so local folder browsing loads no cache modules."""
    from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL

    return LOCAL_SQLITE_POOL


def _database_location(path: Path) -> tuple[Path, str]:
    """Split a plugin cache database *path* into ``(home, relative_path)`` for ``home.py``."""
    if path.parent.name == "softschema" and path.parent.parent.name == "plugins":
        return path.parents[2], f"plugins/softschema/{path.name}"
    return path.parent, path.name


def _ddl(entries: Sequence[_SchemaEntry]) -> tuple[str, ...]:
    return tuple(sql for _, _, _, sql in entries if sql is not None)


def _empty_collection_db() -> bytes:
    with sqlite3.connect(":memory:") as db:
        db.executescript(
            ";".join(_ddl(_COLLECTION_SCHEMA))
            + f";PRAGMA user_version = {SOFTSCHEMA_CACHE_SCHEMA_VERSION};"
        )
        return db.serialize()


def _inspect_softschema_header(header: bytes) -> None:
    """Validate SQLite journal format and ``PRAGMA user_version`` from the 100-byte header."""
    if header[18:20] not in (b"\x01\x01", b"\x02\x02"):
        raise _SoftSchemaCacheIncompatibleError(
            "unsupported SQLite journal format in SoftSchema cache"
        )
    user_version = int.from_bytes(header[60:64], "big")
    if user_version != SOFTSCHEMA_CACHE_SCHEMA_VERSION:
        raise _SoftSchemaCacheIncompatibleError(
            f"unexpected SoftSchema cache user_version {user_version}"
        )


def _verify_softschema_schema(db: sqlite3.Connection) -> None:
    """Verify exact ``PRAGMA main.user_version`` and ``main.sqlite_schema`` (zero triggers)."""
    row = db.execute("PRAGMA main.user_version").fetchone()
    version_found: object = row[0] if row is not None else None
    if version_found != SOFTSCHEMA_CACHE_SCHEMA_VERSION:
        raise _SoftSchemaCacheIncompatibleError(
            f"unexpected SoftSchema cache user_version {version_found!r}"
        )
    schema_rows = db.execute(
        "SELECT type, name, tbl_name, sql FROM main.sqlite_schema LIMIT ?",
        (_SCHEMA_QUERY_LIMIT,),
    ).fetchall()
    user_schema = frozenset(schema_rows) - _SQLITE_INTERNAL_SCHEMA
    if user_schema != _EXPECTED_SCHEMA:
        raise _SoftSchemaCacheIncompatibleError("unexpected SoftSchema cache sqlite_schema")


def _admit_softschema_write(db: sqlite3.Connection) -> None:
    """Read-only admission preflight run before a cold writer opens RW or switches to WAL."""
    _verify_softschema_schema(db)


def _is_recoverable_cache_error(exc: BaseException) -> bool:
    """Whether *exc* indicates a damaged, non-SQLite, empty, or schema-mismatched cache file.

    Never treats privacy, permission, non-local-mount, or transient I/O errors as damage.
    """
    from metabrowser.cache.local_sqlite import EmptyDatabaseError, NotSqliteDatabaseError

    if isinstance(
        exc,
        (_SoftSchemaCacheIncompatibleError, NotSqliteDatabaseError, EmptyDatabaseError),
    ):
        return True
    if isinstance(exc, sqlite3.DatabaseError):
        code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
        if code in _DAMAGED_SQLITE_CODES:
            return True
        if code in _TRANSIENT_SQLITE_CODES:
            return False
        text = str(exc).lower()
        return (
            "malformed" in text
            or "not a database" in text
            or "no such table" in text
            or "no such column" in text
            or "file is encrypted" in text
        )
    return False


def _json_encode(value: object) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    except TypeError:
        return json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, default=str
        )


def _fits_cell(text: str | None) -> bool:
    return text is None or len(text.encode("utf-8")) <= SOFTSCHEMA_CELL_MAX_BYTES


def _text_byte_bound(text: str | None) -> int:
    if not text:
        return 0
    return len(text) if text.isascii() else len(text.encode("utf-8"))


def _truncate_utf8(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore")


def _should_externalize_body(body: str) -> bool:
    """True when *body* contains non-whitespace Markdown prose larger than the inline cap."""
    return bool(
        body and body.strip() and len(body.encode("utf-8")) > SOFTSCHEMA_BODY_INLINE_MAX_BYTES
    )


def _error_may_conform(err: Mapping[str, Any]) -> bool:
    """Whether a validation error dict can trigger ``softschema._conform_text`` scalar repair."""
    if err.get("validator") != "type":
        return False
    expected = err.get("validator_value")
    if expected != "string" and not (isinstance(expected, list) and "string" in expected):
        return False
    if "value" in err:
        return isinstance(err["value"], (bool, int, float))
    return True


@dataclass(frozen=True, slots=True)
class _EncodedRecord:
    row: tuple[
        str,
        str,
        str | None,
        str | None,
        str,
        str,
        int,
        str | None,
        str,
        str,
        str | None,
        str,
    ]
    fits_cells: bool
    digest: bytes


class _NeedRecordEncoding(Exception):
    """Internal rollback signal when SQLite needs rows that were skipped during incremental prep."""

    def __init__(self, missing_paths: tuple[str, ...]) -> None:
        super().__init__()
        self.missing_paths = missing_paths


def _encode_record(rec: CollectionRecord, *, is_external: bool) -> _EncodedRecord:
    """Serialize one record's SQLite columns and SHA-256 digest in a single pass."""
    meta_json = (
        rec.metadata.model_dump_json(by_alias=True, exclude_none=True)
        if rec.metadata is not None
        else None
    )
    values_json = _json_encode(rec.values) if rec.values is not None else None
    host_json = _json_encode(rec.host)
    errors_json = _json_encode(list(rec.errors))
    repairs_json = _json_encode(list(rec.repairs))
    execution_json = json.dumps(rec.execution)
    body_text = "" if (is_external or not rec.body.strip()) else rec.body
    body_ext_int = 1 if is_external else 0
    profile_str = str(rec.profile)
    fits = (
        _fits_cell(rec.path)
        and _fits_cell(profile_str)
        and _fits_cell(rec.state)
        and _fits_cell(meta_json)
        and _fits_cell(values_json)
        and _fits_cell(host_json)
        and _fits_cell(body_text)
        and _fits_cell(rec.schema)
        and _fits_cell(errors_json)
        and _fits_cell(repairs_json)
        and _fits_cell(rec.envelope)
        and _fits_cell(execution_json)
    )
    hasher = hashlib.sha256()
    hasher.update(b"R\0")
    hasher.update(rec.path.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(profile_str.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(rec.state.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update((rec.schema or "").encode("utf-8"))
    hasher.update(b"\0")
    hasher.update((rec.envelope or "").encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(rec.execution.encode("utf-8"))
    hasher.update(b"\0")
    if meta_json is not None:
        hasher.update(meta_json.encode("utf-8"))
    hasher.update(b"\0")
    if values_json is not None:
        hasher.update(values_json.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(host_json.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(errors_json.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(repairs_json.encode("utf-8"))
    hasher.update(b"\0")
    if is_external:
        hasher.update(b"ext")
    else:
        hasher.update(b"inl:")
        hasher.update(hashlib.sha256(body_text.encode("utf-8")).digest())
    hasher.update(b"\n")
    return _EncodedRecord(
        row=(
            profile_str,
            rec.state,
            meta_json,
            values_json,
            host_json,
            body_text,
            body_ext_int,
            rec.schema,
            errors_json,
            repairs_json,
            rec.envelope,
            execution_json,
        ),
        fits_cells=fits,
        digest=hasher.digest(),
    )


def _size_from_stamp(stamp: str) -> int:
    parts = stamp.split(":")
    if len(parts) == 5:
        try:
            value = int(parts[2])
        except ValueError:
            return 0
        if value >= 0:
            return value
    return 0


def _stat_fingerprint(status: os.stat_result) -> tuple[int, ...]:
    return (status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns, status.st_ctime_ns)


def _stamp_text(status: os.stat_result) -> str:
    return ":".join(map(str, _stat_fingerprint(status)))


def _read_verified(path: Path, status: os.stat_result, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or _stat_fingerprint(status) != _stat_fingerprint(
            before
        ):
            raise OSError("file changed during scan")
        data = stream.read(limit + 1)
        if len(data) > limit or _stat_fingerprint(before) != _stat_fingerprint(
            os.fstat(stream.fileno())
        ):
            raise OSError("file changed during scan")
    return data


def _read_prefix(path: Path, status: os.stat_result, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or _stat_fingerprint(status) != _stat_fingerprint(
            before
        ):
            raise OSError("file changed during scan")
    except BaseException:
        os.close(fd)
        raise
    with os.fdopen(fd, "rb") as stream:
        data = stream.read(limit)
        if _stat_fingerprint(before) != _stat_fingerprint(os.fstat(stream.fileno())):
            raise OSError("file changed during scan")
    return data


def _has_candidate_dot_dir(directory: Path) -> bool:
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if (
                    entry.name.startswith(".")
                    and entry.name not in IGNORED_DOT_DIRS
                    and not entry.is_symlink()
                    and entry.is_dir(follow_symlinks=False)
                ):
                    return True
    except OSError:
        return False
    return False


def _snapshot_indices(
    snapshot: CollectionScan,
) -> tuple[frozenset[str], dict[str, CollectionRecord]]:
    """Precompute O(1) ancestor folder prefixes and record-by-path lookup for *snapshot*."""
    folders: set[str] = set()
    by_path: dict[str, CollectionRecord] = {}
    for record in snapshot.records:
        by_path[record.path] = record
        if record.metadata is None or record.values is None:
            continue
        folders.add("")
        parent = record.path.rpartition("/")[0]
        while parent:
            if parent in folders:
                break
            folders.add(parent)
            parent = parent.rpartition("/")[0]
    return frozenset(folders), by_path


def _compute_generation_and_encoded(
    snapshot: CollectionScan,
    *,
    external_body_paths: frozenset[str] = frozenset(),
    prior_digests: Mapping[str, tuple[tuple[object, ...], bytes]] | None = None,
    unchanged_paths: frozenset[str] = frozenset(),
) -> tuple[str, dict[str, tuple[tuple[object, ...], bytes]], dict[str, _EncodedRecord]]:
    """Compute a deterministic 24-hex generation digest, per-record digests, and encoded rows."""
    hasher = hashlib.sha256()
    hasher.update(b"softschema-gen-v4\0")
    hasher.update(b"1\0" if snapshot.complete else b"0\0")

    known_stamps_raw = getattr(snapshot, "_known_stamps", None)
    known_stamps: Mapping[str, str] = (
        known_stamps_raw if isinstance(known_stamps_raw, Mapping) else {}
    )
    for rel, stamp in sorted(known_stamps.items()):
        hasher.update(b"F\0")
        hasher.update(str(rel).encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(str(stamp).encode("utf-8"))
        hasher.update(b"\n")

    schema_digests: dict[str, str] = {}
    for schema in sorted(snapshot.schemas, key=lambda item: item.path):
        schema_digests[schema.path] = schema.digest
        hasher.update(b"S\0")
        hasher.update(schema.path.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(schema.digest.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update((schema.contract or "").encode("utf-8"))
        hasher.update(b"\n")

    new_digests: dict[str, tuple[tuple[object, ...], bytes]] = {}
    encoded_records: dict[str, _EncodedRecord] = {}
    for rec in sorted(snapshot.records, key=lambda item: item.path):
        is_external = rec.path in external_body_paths or _should_externalize_body(rec.body)
        rec_key: tuple[object, ...] = (
            known_stamps.get(rec.path),
            rec.state,
            rec.schema,
            schema_digests.get(rec.schema) if rec.schema else None,
            is_external,
            (
                (snapshot.complete, tuple(str(err.get("kind", "")) for err in rec.errors))
                if rec.state == "unbound"
                else None
            ),
        )
        cached = (
            prior_digests.get(rec.path)
            if prior_digests is not None and rec.path in unchanged_paths
            else None
        )
        if cached is not None and cached[0] == rec_key:
            new_digests[rec.path] = cached
            hasher.update(cached[1])
        else:
            enc = _encode_record(rec, is_external=is_external)
            new_digests[rec.path] = (rec_key, enc.digest)
            encoded_records[rec.path] = enc
            hasher.update(enc.digest)

    for problem in snapshot.problems:
        hasher.update(b"P\0")
        hasher.update(_json_encode(problem).encode("utf-8"))
        hasher.update(b"\n")

    return hasher.hexdigest()[:24], new_digests, encoded_records


def _compute_generation(
    snapshot: CollectionScan,
    *,
    external_body_paths: frozenset[str] = frozenset(),
) -> str:
    """Compute a deterministic 24-hex generation digest without allocating one huge JSON string."""
    generation, _, _ = _compute_generation_and_encoded(
        snapshot,
        external_body_paths=external_body_paths,
    )
    return generation


def _strip_external_bodies(
    snapshot: CollectionScan,
    external_paths: frozenset[str],
) -> CollectionScan:
    """Clear oversized Markdown bodies on local snapshots so prose stays authoritative on disk."""
    if not external_paths:
        return snapshot

    def trim(rec: CollectionRecord) -> CollectionRecord:
        if rec.path in external_paths and rec.body:
            return replace(rec, body="")
        return rec

    trimmed_records = tuple(trim(rec) for rec in snapshot.records)
    bound = getattr(snapshot, "_bound_records", ())
    trimmed_bound = tuple(trim(rec) for rec in bound)
    files = getattr(snapshot, "_files", None)
    if isinstance(files, dict):
        trimmed_files = {
            rel: (
                replace(entry, record=trim(entry.record))
                if rel in external_paths and entry.record is not None and entry.record.body
                else entry
            )
            for rel, entry in files.items()
        }
        return replace(
            snapshot,
            records=trimmed_records,
            _bound_records=trimmed_bound,
            _files=trimmed_files,
        )
    return replace(snapshot, records=trimmed_records, _bound_records=trimmed_bound)


def _invalidate_repaired_on_schema_change(
    previous: CollectionScan,
    listing: CollectionListing,
) -> CollectionScan:
    """Force raw disk re-reads for cached ``repaired`` records when any schema changes.

    Non-repaired records (`valid`, `invalid`, `unbound`) already carry exact parsed values
    so `softschema.collection._bind` revalidates only records affected by the edited schema
    without re-reading their source files. A previously `repaired` record holds post-repair
    values, so dropping it from `_files` only when a schema changes lets `_conform_text`
    re-run cleanly from disk.
    """
    prior_files = getattr(previous, "_files", None)
    if not isinstance(prior_files, dict) or not prior_files:
        return previous
    prior_schema_stamps = {
        rel: entry.stamp
        for rel, entry in prior_files.items()
        if entry.schema is not None or entry.problem == "schema_invalid"
    }
    listed_schema_stamps = {
        item.path: item.fingerprint for item in listing.files if is_schema_filename(item.path)
    }
    if prior_schema_stamps == listed_schema_stamps:
        return previous
    repaired_paths = {rec.path for rec in previous.records if rec.state == "repaired"}
    if not repaired_paths:
        return previous
    updated_files = {rel: entry for rel, entry in prior_files.items() if rel not in repaired_paths}
    return replace(previous, _files=updated_files)


def _ensure_schemas_scanned_and_bound(
    reader: _LocalReader,
    listing: CollectionListing,
    snapshot: CollectionScan,
    *,
    previous: CollectionScan | None,
) -> CollectionScan:
    """Load schemas starved by ``total_byte_limit`` and re-bind scanned ``unbound`` records.

    ``softschema==0.11.0`` scans ``listing.files`` strictly in alphabetical path order and
    breaks once ``remaining`` hits zero, so ``schemas/`` is starved whenever earlier data
    directories exceed ``_DEFAULT_MAX_TOTAL_BYTES``. Running a bounded schemas-only pass on
    the missed compiled schema files binds all already-scanned records while preserving
    ``complete=False`` and the ``total_byte_limit`` problem accurately.
    """
    from softschema.collection import CollectionListing, _bind, scan_collection_reader

    if reader.stop.is_set() or not any(
        problem.get("code") == "total_byte_limit" for problem in snapshot.problems
    ):
        return snapshot
    scanned_files = getattr(snapshot, "_files", None)
    if not isinstance(scanned_files, dict):
        return snapshot
    non_budget_problem_paths = {
        problem.get("path")
        for problem in snapshot.problems
        if problem.get("code") != "total_byte_limit"
    }
    missed_schemas = [
        item
        for item in listing.files
        if is_schema_filename(item.path)
        and item.path not in scanned_files
        and item.path not in non_budget_problem_paths
    ]
    if not missed_schemas:
        return snapshot

    prior_files = getattr(previous, "_files", None) if previous is not None else None
    reused_schemas: dict[str, Any] = {}
    to_scan: list[CollectionFile] = []
    for item in missed_schemas:
        prior_entry = prior_files.get(item.path) if isinstance(prior_files, dict) else None
        if (
            prior_entry is not None
            and prior_entry.stamp == item.fingerprint
            and (prior_entry.schema is not None or prior_entry.problem == "schema_invalid")
        ):
            reused_schemas[item.path] = prior_entry
        else:
            to_scan.append(item)

    new_schema_files: dict[str, Any] = {}
    schema_problems: tuple[dict[str, str], ...] = ()
    schemas_pass_complete = True
    if to_scan:
        schema_listing = CollectionListing(tuple(to_scan), True, ())
        schema_scan = scan_collection_reader(
            _PrelistedReader(reader, schema_listing),
            max_entries=_DEFAULT_MAX_ENTRIES,
            max_file_bytes=_DEFAULT_MAX_FILE_BYTES,
            max_total_bytes=_DEFAULT_MAX_TOTAL_BYTES,
        )
        if reader.stop.is_set():
            return snapshot
        raw_new = getattr(schema_scan, "_files", None)
        if isinstance(raw_new, dict):
            new_schema_files = raw_new
        schema_problems = schema_scan.problems
        schemas_pass_complete = schema_scan.complete

    merged_files = {**scanned_files, **reused_schemas, **new_schema_files}
    recovered_schema_paths = set(reused_schemas) | set(new_schema_files)
    extra_problems: list[dict[str, str]] = list(schema_problems)
    for rel, entry in reused_schemas.items():
        if entry.problem is not None:
            extra_problems.append({"path": rel, "code": entry.problem})
    extra_problems.sort(
        key=lambda problem: (str(problem.get("path", "")), str(problem.get("code", "")))
    )

    schema_problem_paths = {problem.get("path") for problem in schema_problems}
    excluded_paths = non_budget_problem_paths | schema_problem_paths
    first_unread = next(
        (
            item.path
            for item in listing.files
            if not is_schema_filename(item.path)
            and item.path not in merged_files
            and item.path not in excluded_paths
        ),
        None,
    )
    extra_problem_keys = {(problem.get("path"), problem.get("code")) for problem in extra_problems}
    has_pass2_budget_problem = any(
        problem.get("code") == "total_byte_limit" for problem in extra_problems
    )
    base_problems: list[dict[str, str]] = []
    replaced_schema_budget_problem = False
    for problem in snapshot.problems:
        if (
            problem.get("code") == "total_byte_limit"
            and problem.get("path") in recovered_schema_paths
            and (first_unread is not None or has_pass2_budget_problem)
        ):
            replaced_schema_budget_problem = True
            continue
        base_problems.append(problem)
    if (
        replaced_schema_budget_problem
        and first_unread is not None
        and (first_unread, "total_byte_limit") not in extra_problem_keys
    ):
        base_problems.append({"path": first_unread, "code": "total_byte_limit"})

    merged_schemas: dict[str, tuple[CollectionSchema, str]] = {}
    merged_by_contract: dict[str, dict[str, str]] = defaultdict(dict)
    for rel in sorted(merged_files):
        entry = merged_files[rel]
        if entry.schema is not None and entry.schema_text is not None:
            merged_schemas[rel] = (entry.schema, entry.schema_text)
            if entry.schema.contract is not None:
                merged_by_contract[entry.schema.contract].setdefault(entry.schema.digest, rel)

    prior_schema_incomplete = any(
        is_schema_filename(str(problem.get("path", "")))
        and problem.get("code") in ("file_too_large", "file_unreadable")
        for problem in snapshot.problems
    )
    all_schemas_complete = (
        listing.complete and schemas_pass_complete and not prior_schema_incomplete
    )
    prior_records = {rec.path: rec for rec in previous.records} if previous is not None else {}
    rebound_records: list[CollectionRecord] = []
    for rec in snapshot.records:
        if rec.state != "unbound" or rec.metadata is None or rec.values is None:
            rebound_records.append(rec)
            continue
        entry = merged_files.get(rec.path)
        if entry is None or entry.record is None:
            rebound_records.append(rec)
            continue
        prior_pair: tuple[CollectionRecord, str | None] | None = None
        if (
            isinstance(prior_files, dict)
            and entry is prior_files.get(rec.path)
            and (prior_rec := prior_records.get(rec.path)) is not None
        ):
            old_schema = prior_files.get(prior_rec.schema or "")
            old_digest = (
                old_schema.schema.digest
                if old_schema is not None and old_schema.schema is not None
                else None
            )
            prior_pair = (prior_rec, old_digest)
        rebound_records.append(
            _bind(
                entry.record,
                entry.record_yaml,
                merged_schemas,
                merged_by_contract,
                all_schemas_complete,
                prior_pair,
            )
        )

    prior_known_raw = getattr(previous, "_known_stamps", None) if previous is not None else None
    prior_known: Mapping[str, str] = prior_known_raw if isinstance(prior_known_raw, Mapping) else {}
    merged_known = dict(getattr(snapshot, "_known_stamps", {}))
    added_set = set(snapshot.added)
    changed_set = set(snapshot.changed)
    for rel, entry in (*reused_schemas.items(), *new_schema_files.items()):
        merged_known[rel] = entry.stamp
        if listing.complete and rel not in prior_known:
            added_set.add(rel)
        elif rel in prior_known and prior_known[rel] != entry.stamp:
            changed_set.add(rel)
    changed_set -= added_set

    schemas_tuple = tuple(merged_schemas[rel][0] for rel in sorted(merged_schemas))
    records_tuple = tuple(rebound_records)
    return replace(
        snapshot,
        records=records_tuple,
        schemas=schemas_tuple,
        problems=(*base_problems, *extra_problems),
        added=tuple(sorted(added_set)),
        changed=tuple(sorted(changed_set)),
        _files=merged_files,
        _known_stamps=merged_known,
        _bound_records=records_tuple,
    )


def _scan_with_warm_conform_retry(
    reader: _LocalReader,
    listing: CollectionListing,
    previous: CollectionScan,
) -> CollectionScan:
    """Run incremental scan and re-read warm-reloaded records that need ``_conform_text``.

    SQLite v4 stores parsed ``values_json`` without duplicating raw ``record_yaml``. When a
    schema edit or addition causes a warm-loaded record (``record_yaml == ""``) to fail with
    a string-type mismatch on a coercible scalar, re-reading only those candidate files from
    disk lets ``softschema.collection._bind()`` run ``_conform_text`` and produce the exact
    same ``repaired`` verdict as a cold scan.
    """
    from softschema.collection import scan_collection_reader

    seed = _invalidate_repaired_on_schema_change(previous, listing)
    snapshot = scan_collection_reader(
        _PrelistedReader(reader, listing),
        max_entries=_DEFAULT_MAX_ENTRIES,
        max_file_bytes=_DEFAULT_MAX_FILE_BYTES,
        max_total_bytes=_DEFAULT_MAX_TOTAL_BYTES,
        previous=seed,
    )
    if reader.stop.is_set():
        return snapshot
    snapshot = _ensure_schemas_scanned_and_bound(reader, listing, snapshot, previous=seed)
    if reader.stop.is_set():
        return snapshot
    scanned_files = getattr(snapshot, "_files", None)
    if not isinstance(scanned_files, dict) or not scanned_files:
        return snapshot
    prior_by_path = {rec.path: rec for rec in previous.records}
    retry_paths: set[str] = set()
    for rec in snapshot.records:
        if rec.state != "invalid" or rec.execution != "completed":
            continue
        entry = scanned_files.get(rec.path)
        if entry is None or entry.record is None or getattr(entry, "record_yaml", ""):
            continue
        if not any(_error_may_conform(err) for err in rec.errors):
            continue
        prior_rec = prior_by_path.get(rec.path)
        if (
            prior_rec is not None
            and prior_rec.state == "invalid"
            and prior_rec.schema == rec.schema
            and prior_rec.errors == rec.errors
        ):
            continue
        retry_paths.add(rec.path)
    if not retry_paths:
        return snapshot
    retry_files = {rel: entry for rel, entry in scanned_files.items() if rel not in retry_paths}
    retried = scan_collection_reader(
        _PrelistedReader(reader, listing),
        max_entries=_DEFAULT_MAX_ENTRIES,
        max_file_bytes=_DEFAULT_MAX_FILE_BYTES,
        max_total_bytes=_DEFAULT_MAX_TOTAL_BYTES,
        previous=replace(snapshot, _files=retry_files),
    )
    if not reader.stop.is_set():
        retried = _ensure_schemas_scanned_and_bound(reader, listing, retried, previous=snapshot)
    merged_added = tuple(sorted(set(snapshot.added) | set(retried.added)))
    merged_added_set = set(merged_added)
    merged_changed = tuple(
        sorted((set(snapshot.changed) | set(retried.changed)) - merged_added_set)
    )
    return replace(
        retried,
        added=merged_added,
        changed=merged_changed,
        removed=snapshot.removed,
    )


@dataclass(frozen=True, slots=True)
class _LoadedSnapshot:
    snapshot: CollectionScan
    generation: str
    external_body_paths: frozenset[str] = dc_field(default_factory=frozenset)
    file_sizes: Mapping[str, int] = dc_field(default_factory=dict)
    other_stamps: Mapping[str, str] = dc_field(default_factory=dict)
    reader_identity: str = ""
    ignore_id: str = ""


@dataclass(frozen=True, slots=True)
class _SaveStats:
    had_existing_meta: bool
    rows_written: int
    rows_deleted: int
    total_rows: int
    vacuumed_gen: str | None
    oversized_paths: frozenset[str] = dc_field(default_factory=frozenset)


class _LocalReader:
    """Local filesystem ``CollectionReader`` with unified ignore, hidden schema pointers,
    and optional focused-folder-first discovery."""

    def __init__(
        self,
        root: Path,
        served_root: Path,
        *,
        ignore: IgnoreFilter,
        ignore_id: str,
        stop: threading.Event,
        on_check: Callable[[], None],
        on_listed: Callable[[int, int], None] | None = None,
        on_record: Callable[[], None] | None = None,
        focus_prefix: str = "",
        scoped_subdir: str = "",
        previous: CollectionScan | None = None,
        prior_other_stamps: Mapping[str, str] | None = None,
        prior_admitted_stamps: Mapping[str, str] | None = None,
    ) -> None:
        self.root = root
        self.served_root = served_root
        self.ignore = ignore
        self.ignore_id = ignore_id
        self.stop = stop
        self.on_check = on_check
        self.on_listed = on_listed
        self.on_record = on_record
        self.focus_prefix = focus_prefix
        self.scoped_subdir = scoped_subdir
        self.statuses: dict[str, os.stat_result] = {}
        self.other_stamps: dict[str, str] = {}
        self.other_sizes: dict[str, int] = {}
        self.last_listing: CollectionListing | None = None
        self._prefetched: dict[str, tuple[tuple[int, ...], bytes]] = {}
        self._prefetched_bytes = 0
        self._prior_stamps: dict[str, str] = {}
        self._prior_admitted_stamps: dict[str, str] = (
            dict(prior_admitted_stamps) if prior_admitted_stamps is not None else {}
        )
        self._prior_other_stamps: dict[str, str] = (
            dict(prior_other_stamps) if prior_other_stamps is not None else {}
        )
        self._prior_schema_refs: dict[str, str] = {}
        self._prior_schema_stamps: dict[str, str] = {}
        self._prior_repaired_paths: frozenset[str] = frozenset()
        if previous is not None:
            known = getattr(previous, "_known_stamps", None)
            if isinstance(known, dict):
                self._prior_stamps = dict(known)
            prior_files = getattr(previous, "_files", None)
            if isinstance(prior_files, dict):
                self._prior_schema_stamps = {
                    rel: entry.stamp
                    for rel, entry in prior_files.items()
                    if entry.schema is not None or entry.problem == "schema_invalid"
                }
            repaired: set[str] = set()
            for rec in previous.records:
                if rec.metadata is not None and rec.metadata.schema_ref:
                    self._prior_schema_refs[rec.path] = rec.metadata.schema_ref
                if rec.state == "repaired":
                    repaired.add(rec.path)
            self._prior_repaired_paths = frozenset(repaired)

    @property
    def identity(self) -> str:
        # Keep one stable identity for focused and full passes under the same root & ignore
        # scope so `scan_collection_reader(full_reader, previous=focused_snapshot)` reuses
        # every already-parsed/bound record without scanning focused files twice.
        return f"local-v3:{self.root}:{self.ignore_id}"

    def _resolve_explicit_schema(
        self, record_rel: str, ref: str
    ) -> tuple[str, os.stat_result] | None:
        if pointer_enters_denied_dir(ref.split("/")):
            return None
        try:
            target = Path(os.path.normpath((self.root / record_rel).parent / ref))
            if (
                not is_schema_filename(target.name)
                or not target.is_relative_to(self.root)
                or not target.is_relative_to(self.served_root)
                or pointer_enters_denied_dir(target.relative_to(self.served_root).parts)
                or target.resolve(strict=True) != target
                or not target.is_file()
            ):
                return None
            return target.relative_to(self.root).as_posix(), target.stat()
        except (OSError, ValueError):
            return None

    def _store_prefetch(self, relative: str, fingerprint: tuple[int, ...], data: bytes) -> None:
        existing = self._prefetched.get(relative)
        existing_len = len(existing[1]) if existing is not None else 0
        delta = len(data) - existing_len
        if self._prefetched_bytes + delta <= _PREFETCH_TOTAL_MAX_BYTES:
            self._prefetched[relative] = (fingerprint, data)
            self._prefetched_bytes += delta

    def _sniff_data_candidate(
        self, path: Path, relative: str, status: os.stat_result
    ) -> tuple[bool | None, bytes | None]:
        """Classify a new or changed data candidate soundly against ``softschema._read_record``.

        Files larger than ``_DEFAULT_MAX_FILE_BYTES`` are admitted directly without reading so
        ``scan_collection_reader`` reports ``file_too_large`` accurately. Normal ``> 4 KiB``
        records whose leading ``SNIFF_BYTES`` already match ``has_schema_marker`` are admitted
        after a single 4 KiB read; all other ``<= 1 MiB`` candidates are verified over their
        full bytes by ``may_be_record_bytes`` before ever classifying as ``other``. Returns
        ``(True, prefix)`` to admit, ``(False, None)`` to classify as ``other``, or
        ``(None, None)`` when the file disappeared mid-scan.
        """
        if status.st_size > _DEFAULT_MAX_FILE_BYTES:
            return True, None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(path, flags)
        except FileNotFoundError:
            return None, None
        except OSError:
            # Keep unreadable/raced files in the listing so `scan_collection_reader`
            # reports `file_unreadable` faithfully instead of silently hiding them.
            return True, None
        try:
            with os.fdopen(fd, "rb") as stream:
                before = os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode) or _stat_fingerprint(
                    status
                ) != _stat_fingerprint(before):
                    return True, None
                prefix = stream.read(SNIFF_BYTES)
                if status.st_size > SNIFF_BYTES and has_schema_marker(path.suffix, prefix):
                    return True, prefix
                rest = stream.read(_DEFAULT_MAX_FILE_BYTES - len(prefix) + 1)
                raw = prefix + rest
                if len(raw) > _DEFAULT_MAX_FILE_BYTES or _stat_fingerprint(
                    before
                ) != _stat_fingerprint(os.fstat(stream.fileno())):
                    return True, None
        except FileNotFoundError:
            return None, None
        except OSError:
            return True, None
        if not may_be_record_bytes(path.suffix, raw):
            return False, None
        self._store_prefetch(relative, _stat_fingerprint(status), raw)
        return True, raw[:SNIFF_BYTES]

    def _discover_explicit_schemas(
        self,
        files_by_path: dict[str, os.stat_result],
        *,
        max_entries: int,
        include_visible_pointers: bool,
        has_hidden_dirs: bool,
        sniffed_prefixes: Mapping[str, bytes] = {},
    ) -> None:
        if not include_visible_pointers and not has_hidden_dirs:
            return
        checked_refs: set[tuple[str, str]] = set()
        discovery_bytes = 0
        for rel, status in list(files_by_path.items()):
            if (
                self.stop.is_set()
                or len(files_by_path) >= max_entries
                or discovery_bytes >= _DISCOVERY_READ_MAX_BYTES
            ):
                break
            if not is_data_filename(rel):
                continue
            stamp = _stamp_text(status)
            ref: str | None = None
            if self._prior_stamps.get(rel) == stamp:
                ref = self._prior_schema_refs.get(rel)
                if ref is None:
                    continue
            else:
                path = self.root / rel
                cached_entry = self._prefetched.get(rel)
                if cached_entry is not None and cached_entry[0] == _stat_fingerprint(status):
                    prefix = cached_entry[1]
                elif rel in sniffed_prefixes:
                    prefix = sniffed_prefixes[rel]
                else:
                    try:
                        # Cache full bytes for small files read during discovery so `read_file`
                        # skips a redundant open/read immediately afterward.
                        existing_len = len(cached_entry[1]) if cached_entry is not None else 0
                        if (
                            status.st_size <= SNIFF_BYTES
                            and self._prefetched_bytes - existing_len + status.st_size
                            <= _PREFETCH_TOTAL_MAX_BYTES
                        ):
                            prefix = _read_verified(path, status, SNIFF_BYTES)
                            self._store_prefetch(rel, _stat_fingerprint(status), prefix)
                        else:
                            prefix = _read_prefix(path, status, SNIFF_BYTES)
                        discovery_bytes += len(prefix)
                    except OSError:
                        continue
                if not include_visible_pointers and not prefix_may_have_hidden_schema_pointer(
                    prefix
                ):
                    continue
                if include_visible_pointers and b"softschema" not in prefix:
                    continue
                try:
                    if (
                        len(prefix) == status.st_size
                        or len(prefix) < SNIFF_BYTES
                        or status.st_size <= SNIFF_BYTES
                    ):
                        raw = prefix
                    else:
                        existing_raw = self._prefetched.get(rel)
                        existing_raw_len = len(existing_raw[1]) if existing_raw is not None else 0
                        if (
                            status.st_size <= POINTER_BYTES
                            and self._prefetched_bytes - existing_raw_len + status.st_size
                            <= _PREFETCH_TOTAL_MAX_BYTES
                        ):
                            raw = _read_verified(path, status, POINTER_BYTES)
                            self._store_prefetch(rel, _stat_fingerprint(status), raw)
                        else:
                            raw = _read_prefix(path, status, POINTER_BYTES + 1)
                        discovery_bytes += len(raw)
                except OSError:
                    continue
                ref = relative_schema_pointer(path.name, raw)
            if not ref:
                continue
            if not include_visible_pointers and not pointer_has_hidden_segment(ref):
                continue
            parent_key = (rel.rpartition("/")[0], ref)
            if parent_key in checked_refs:
                continue
            checked_refs.add(parent_key)
            resolved = self._resolve_explicit_schema(rel, ref)
            if resolved is not None:
                schema_rel, schema_stat = resolved
                if schema_rel not in files_by_path and len(files_by_path) < max_entries:
                    files_by_path[schema_rel] = schema_stat

    def list_files(self, *, max_entries: int) -> CollectionListing:
        from softschema.collection import CollectionFile, CollectionListing

        files_by_path: dict[str, os.stat_result] = {}
        self.other_stamps = {}
        self.other_sizes = {}
        self.last_listing = None
        sniffed_prefixes: dict[str, bytes] = {}
        sniffed_prefix_bytes = 0
        problems: list[dict[str, str]] = []
        directories: list[tuple[Path, str]] = []
        seen_dirs: set[Path] = set()
        has_hidden_dirs = False

        if self.focus_prefix:
            focus_dir = self.root / self.focus_prefix
            if focus_dir.is_dir() and not focus_dir.is_symlink():
                directories.append((focus_dir, self.focus_prefix))
                seen_dirs.add(focus_dir)
            # Check root and ancestors along focus_prefix for schema folders and dot-dirs.
            ancestor = focus_dir.parent
            while ancestor.is_relative_to(self.root):
                if _has_candidate_dot_dir(ancestor):
                    has_hidden_dirs = True
                for name in _SCHEMA_FOLDERS:
                    candidate = ancestor / name
                    if (
                        candidate not in seen_dirs
                        and candidate.is_dir()
                        and not candidate.is_symlink()
                    ):
                        rel = candidate.relative_to(self.root).as_posix()
                        if not self.ignore(rel, is_dir=True):
                            directories.append((candidate, rel))
                            seen_dirs.add(candidate)
                if ancestor == self.root:
                    break
                ancestor = ancestor.parent
        elif self.scoped_subdir:
            scoped_dir = self.root / self.scoped_subdir
            if scoped_dir.is_dir() and not scoped_dir.is_symlink():
                directories.append((scoped_dir, self.scoped_subdir))
                seen_dirs.add(scoped_dir)
        else:
            directories.append((self.root, ""))
            seen_dirs.add(self.root)

        scoped_prefix = f"{self.scoped_subdir}/" if self.scoped_subdir else ""

        walked = 0
        complete = True
        while directories:
            if self.stop.is_set():
                return CollectionListing((), False, ())
            directory, dir_rel = directories.pop()
            try:
                if directory.resolve(strict=True) != directory:
                    raise OSError("directory changed during scan")
                with os.scandir(directory) as listing:
                    entries: list[os.DirEntry[str]] = []
                    for entry in listing:
                        walked += 1
                        if walked > max_entries:
                            problems.append({"path": dir_rel or ".", "code": "entry_limit"})
                            complete = False
                            break
                        entries.append(entry)
                    if not complete:
                        break
                    for entry in sorted(entries, key=lambda item: item.name, reverse=True):
                        if self.stop.is_set():
                            return CollectionListing((), False, ())
                        name = entry.name
                        if _is_transient_temp_name(name):
                            continue
                        try:
                            if entry.is_symlink():
                                continue
                        except FileNotFoundError:
                            continue
                        except OSError:
                            relative = f"{dir_rel}/{name}" if dir_rel else name
                            problems.append({"path": relative, "code": "entry_unreadable"})
                            continue
                        if name.startswith("."):
                            if name not in IGNORED_DOT_DIRS:
                                try:
                                    if entry.is_dir(follow_symlinks=False):
                                        has_hidden_dirs = True
                                except OSError:
                                    pass
                            continue
                        if name in _SCOPED_NOISE_DIRS:
                            continue
                        relative = f"{dir_rel}/{name}" if dir_rel else name
                        self.on_check()
                        try:
                            is_directory = entry.is_dir(follow_symlinks=False)
                            ignore_rel = (
                                relative[len(scoped_prefix) :]
                                if scoped_prefix and relative.startswith(scoped_prefix)
                                else relative
                            )
                            if self.ignore(ignore_rel, is_dir=is_directory):
                                continue
                            if is_directory:
                                dir_path = Path(entry.path)
                                if dir_path not in seen_dirs:
                                    seen_dirs.add(dir_path)
                                    directories.append((dir_path, relative))
                            elif name.lower().endswith(_ARTIFACT_SUFFIX_TUPLE) and entry.is_file(
                                follow_symlinks=False
                            ):
                                status = entry.stat(follow_symlinks=False)
                                if is_schema_filename(name):
                                    files_by_path[relative] = status
                                else:
                                    stamp = _stamp_text(status)
                                    if self._prior_other_stamps.get(relative) == stamp:
                                        self.other_stamps[relative] = stamp
                                        self.other_sizes[relative] = status.st_size
                                    elif (
                                        self._prior_stamps.get(relative) == stamp
                                        or self._prior_admitted_stamps.get(relative) == stamp
                                    ):
                                        files_by_path[relative] = status
                                    else:
                                        admit, prefix = self._sniff_data_candidate(
                                            Path(entry.path), relative, status
                                        )
                                        if admit is True:
                                            files_by_path[relative] = status
                                            if (
                                                prefix is not None
                                                and relative not in self._prefetched
                                                and sniffed_prefix_bytes + len(prefix)
                                                <= _PREFETCH_TOTAL_MAX_BYTES
                                            ):
                                                sniffed_prefixes[relative] = prefix
                                                sniffed_prefix_bytes += len(prefix)
                                        elif admit is False:
                                            self.other_stamps[relative] = stamp
                                            self.other_sizes[relative] = status.st_size
                        except FileNotFoundError:
                            continue
                        except OSError:
                            problems.append({"path": relative, "code": "entry_unreadable"})
            except OSError as error:
                if directory == self.root and not self.focus_prefix:
                    raise ValueError("collection root cannot be opened") from error
                problems.append({"path": dir_rel or ".", "code": "directory_unreadable"})

        if complete and not self.stop.is_set():
            self._discover_explicit_schemas(
                files_by_path,
                max_entries=max_entries,
                include_visible_pointers=bool(self.focus_prefix) or bool(self.scoped_subdir),
                has_hidden_dirs=has_hidden_dirs,
                sniffed_prefixes=sniffed_prefixes,
            )

        self.statuses = files_by_path
        ordered = tuple(
            CollectionFile(rel, _stamp_text(status), status.st_size)
            for rel, status in sorted(files_by_path.items())
        )
        if not self.stop.is_set() and self.on_listed is not None:
            listed_schema_stamps = {
                item.path: item.fingerprint for item in ordered if is_schema_filename(item.path)
            }
            invalidated_repaired = (
                self._prior_repaired_paths
                if self._prior_repaired_paths and listed_schema_stamps != self._prior_schema_stamps
                else frozenset()
            )
            reused = sum(
                1
                for item in ordered
                if item.path not in invalidated_repaired
                and self._prior_stamps.get(item.path) == item.fingerprint
            )
            self.on_listed(len(ordered), reused)
        result = CollectionListing(ordered, complete and not problems, tuple(problems))
        self.last_listing = result
        return result

    def read_file(self, file: CollectionFile, *, max_bytes: int) -> bytes | None:
        if self.stop.is_set():
            return None
        if self.on_record is not None:
            self.on_record()
        status = self.statuses.get(file.path)
        if status is None:
            return None
        cached = self._prefetched.pop(file.path, None)
        if cached is not None:
            fp, data = cached
            self._prefetched_bytes = max(0, self._prefetched_bytes - len(data))
            if (
                fp == _stat_fingerprint(status)
                and len(data) <= max_bytes
                and len(data) == file.size
            ):
                return data
        path = Path(os.path.normpath(self.root / file.path))
        try:
            if not path.is_relative_to(self.served_root):
                return None
            if self.ignore_id != "scoped-default" and not path.is_relative_to(self.root):
                return None
            if path.resolve(strict=True) != path:
                return None
            return _read_verified(path, status, max_bytes)
        except OSError:
            return None


class _PrelistedReader:
    """Thin wrapper handing an already-computed ``CollectionListing`` to ``scan_collection_reader``."""

    def __init__(self, inner: _LocalReader, listing: CollectionListing) -> None:
        self._inner = inner
        self._listing = listing

    @property
    def identity(self) -> str:
        return self._inner.identity

    def list_files(self, *, max_entries: int) -> CollectionListing:
        return self._listing

    def read_file(self, file: CollectionFile, *, max_bytes: int) -> bytes | None:
        return self._inner.read_file(file, max_bytes=max_bytes)


@dataclass(frozen=True, slots=True)
class CollectionVersion:
    snapshot: CollectionScan | None = None
    generation: str = "indexing"
    indexing: bool = True
    cache_available: bool | None = None
    failed: bool = False
    paths_checked: int = 0
    ignore_scope: str = "default"
    provisional: bool = False
    record_folders: frozenset[str] = frozenset()
    records_by_path: Mapping[str, CollectionRecord] = dc_field(default_factory=dict)
    records_processed: int = 0
    files_total: int = 0
    phase: CollectionPhase = "discovering"
    external_body_paths: frozenset[str] = dc_field(default_factory=frozenset)
    other_stamps: Mapping[str, str] = dc_field(default_factory=dict)
    listing_stamps: Mapping[str, str] | None = None

    def __post_init__(self) -> None:
        if self.failed and self.phase != "failed":
            object.__setattr__(self, "phase", "failed")
        elif not self.indexing and not self.failed and self.phase in ("discovering", "indexing"):
            object.__setattr__(self, "phase", "ready")


class CollectionIndex:
    def __init__(self, root: Path, served_root: Path, *, scoped_subdir: str = "") -> None:
        self.root = root.resolve()
        self.served_root = served_root.resolve()
        self.scoped_subdir = scoped_subdir
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._started = 0.0
        self._paths_checked = 0
        self._records_processed = 0
        self._files_total = 0
        self._phase: CollectionPhase = "discovering"
        self._database_path: Path | None = None
        self._persisted_key: tuple[Path, str] | None = None
        self._persisted_paths: frozenset[str] = frozenset()
        self._persisted_oversized: frozenset[str] = frozenset()
        self._record_digests: dict[str, tuple[tuple[object, ...], bytes]] = {}
        self._view = CollectionVersion()

    def request(self, *, wait: float | None = None, focus_prefix: str = "") -> CollectionVersion:
        with self._lock:
            now = time.monotonic()
            if not self._stop.is_set() and (
                self._started == 0.0
                or (self._ready.is_set() and now - self._started >= _REFRESH_SECONDS)
            ):
                self._started = now
                self._ready.clear()
                self._paths_checked = 0
                self._records_processed = 0
                self._files_total = 0
                self._phase = "discovering"
                is_cold = self._view.snapshot is None or self._view.provisional or self._view.failed
                if is_cold:
                    self._view = replace(
                        self._view,
                        indexing=True,
                        failed=False,
                        phase="discovering",
                    )
                # Disable focused-folder provisional pass when `wait is not None` because the
                # caller blocks until the full scan finishes (zero provisional-UX gain).
                cold_focus = focus_prefix if (wait is None and self._view.snapshot is None) else ""
                COLLECTION_WORKER.submit(
                    bound_cache_worker(
                        lambda: self._refresh(focus_prefix=cold_focus), cancel=self.stop
                    )
                )
            stopped = self._stop.is_set()
        if wait is not None and not stopped:
            self._ready.wait(wait)
        with self._lock:
            phase: CollectionPhase = (
                "failed" if self._view.failed else (self._phase if self._view.indexing else "ready")
            )
            return replace(
                self._view,
                paths_checked=self._paths_checked,
                records_processed=self._records_processed,
                files_total=self._files_total,
                phase=phase,
            )

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
            self._persisted_key = None
            self._persisted_paths = frozenset()
            self._persisted_oversized = frozenset()
            self._record_digests.clear()
            if self._view.indexing:
                self._view = replace(self._view, indexing=False)
            self._ready.set()
        self._close_database()

    def _close_database(self, target: Path | None = None) -> None:
        if target is None:
            with self._lock:
                path = self._database_path
                self._database_path = None
        else:
            path = target
        if path is not None:
            from metabrowser.cache.local_sqlite import PoolCloseTimeoutError

            home, relative = _database_location(path)
            try:
                _sqlite_pool().close_database(home, relative)
            except PoolCloseTimeoutError:
                # A stop neither waits without end for a refresh that is still reading
                # or writing the snapshot, nor fails for it: the pool closes what is
                # left open when this process's use of the cache ends.
                LOG.debug("a SoftSchema snapshot was still in use when its index stopped")

    def _on_check(self) -> None:
        with self._lock:
            self._paths_checked += 1

    def _on_listed(self, total: int, reused: int = 0) -> None:
        with self._lock:
            self._files_total = total
            self._records_processed = reused
            self._phase = "indexing"

    def _on_record(self) -> None:
        with self._lock:
            if self._files_total > 0:
                self._records_processed = min(self._files_total, self._records_processed + 1)
            else:
                self._records_processed += 1
            if self._phase == "discovering":
                self._phase = "indexing"

    def _refresh(self, *, focus_prefix: str = "") -> None:
        from softschema.collection import scan_collection_reader

        with self._lock:
            if self._stop.is_set():
                return
            prior = self._view
            prior_persisted_key = self._persisted_key
            prior_persisted_paths = self._persisted_paths
            prior_persisted_oversized = self._persisted_oversized
            prior_digests = dict(self._record_digests)
        database: Path | None = None
        try:
            if self.scoped_subdir:
                ignore, base_ignore_id = make_collection_ignore_filter(
                    self.root / self.scoped_subdir, self.served_root
                )
                ignore_id = f"{base_ignore_id}:{self.scoped_subdir}"
                focus_prefix = ""
            else:
                ignore, ignore_id = make_collection_ignore_filter(self.root, self.served_root)
            expected_reader_id = f"local-v3:{self.root}:{ignore_id}"
            database = self._database(ignore_id)
            old_database: Path | None = None
            with self._lock:
                if self._stop.is_set():
                    return
                if database != self._database_path:
                    old_database = self._database_path
                    self._database_path = database
                    self._persisted_key = None
                    self._persisted_paths = frozenset()
                    self._persisted_oversized = frozenset()
                    prior_persisted_key = None
                    prior_persisted_paths = frozenset()
                    prior_persisted_oversized = frozenset()
            if old_database is not None:
                self._close_database(old_database)
            previous = prior.snapshot if not prior.provisional else None
            generation = prior.generation if not prior.provisional else "indexing"
            prior_external: frozenset[str] = (
                prior.external_body_paths if not prior.provisional else frozenset()
            )
            prior_other_stamps: dict[str, str] = (
                dict(prior.other_stamps) if not prior.provisional else {}
            )
            prior_listing_stamps: Mapping[str, str] | None = (
                prior.listing_stamps if not prior.provisional else None
            )
            if previous is None and database is not None:
                if self._stop.is_set():
                    return
                saved = self._load(
                    database,
                    expected_reader_identity=expected_reader_id,
                    expected_ignore_id=ignore_id,
                )
                if self._stop.is_set():
                    return
                if saved is not None:
                    previous = saved.snapshot
                    generation = saved.generation
                    prior_external = saved.external_body_paths
                    prior_other_stamps = dict(saved.other_stamps)
                    prior_listing_stamps = None
                    if saved.snapshot.complete:
                        prior_persisted_key = (database, generation)
                        prior_persisted_paths = frozenset(
                            rec.path for rec in saved.snapshot.records
                        )
                        prior_persisted_oversized = frozenset()
                    folders, by_path = _snapshot_indices(previous)
                    with self._lock:
                        if self._stop.is_set():
                            return
                        if saved.snapshot.complete:
                            self._persisted_key = prior_persisted_key
                            self._persisted_paths = prior_persisted_paths
                            self._persisted_oversized = prior_persisted_oversized
                        self._view = CollectionVersion(
                            previous,
                            generation,
                            indexing=True,
                            cache_available=True,
                            ignore_scope=ignore_id,
                            provisional=False,
                            record_folders=folders,
                            records_by_path=by_path,
                            phase=self._phase,
                            external_body_paths=prior_external,
                            other_stamps=prior_other_stamps,
                        )

            # Focused-folder-first cold publication: when no full snapshot is cached yet
            # and the reader opened a subfolder inside the collection root, publish the
            # opened subfolder's records immediately with `indexing=True` before running
            # the full collection scan in the same worker pass (reusing focused scan files).
            focused_snapshot: CollectionScan | None = None
            focused_external: frozenset[str] = frozenset()
            focused_other_stamps: dict[str, str] = {}
            if (
                previous is None
                and focus_prefix
                and not self._stop.is_set()
                and (self.root / focus_prefix).is_dir()
            ):
                focused_reader = _LocalReader(
                    self.root,
                    self.served_root,
                    ignore=ignore,
                    ignore_id=ignore_id,
                    stop=self._stop,
                    on_check=self._on_check,
                    on_listed=self._on_listed,
                    on_record=self._on_record,
                    focus_prefix=focus_prefix,
                )
                focused_snapshot = scan_collection_reader(
                    focused_reader,
                    max_entries=_DEFAULT_MAX_ENTRIES,
                    max_file_bytes=_DEFAULT_MAX_FILE_BYTES,
                    max_total_bytes=_DEFAULT_MAX_TOTAL_BYTES,
                )
                if not self._stop.is_set() and focused_reader.last_listing is not None:
                    focused_snapshot = _ensure_schemas_scanned_and_bound(
                        focused_reader,
                        focused_reader.last_listing,
                        focused_snapshot,
                        previous=None,
                    )
                focused_other_stamps = dict(focused_reader.other_stamps)
                if not self._stop.is_set() and focused_snapshot.records:
                    focused_external = frozenset(
                        rec.path
                        for rec in focused_snapshot.records
                        if _should_externalize_body(rec.body)
                    )
                    focused_snapshot = _strip_external_bodies(focused_snapshot, focused_external)
                    known_stamps = getattr(focused_snapshot, "_known_stamps", {})
                    stamp_digest = "\n".join(
                        f"{rel}:{stamp}" for rel, stamp in sorted(known_stamps.items())
                    )
                    provisional_gen = (
                        "p-" + hashlib.sha256(stamp_digest.encode("utf-8")).hexdigest()[:22]
                    )
                    folders, by_path = _snapshot_indices(focused_snapshot)
                    with self._lock:
                        if self._stop.is_set():
                            return
                        self._view = CollectionVersion(
                            focused_snapshot,
                            provisional_gen,
                            indexing=True,
                            cache_available=database is not None,
                            ignore_scope=ignore_id,
                            provisional=True,
                            record_folders=folders,
                            records_by_path=by_path,
                            records_processed=self._records_processed,
                            files_total=self._files_total,
                            phase="indexing",
                            external_body_paths=focused_external,
                            other_stamps=focused_other_stamps,
                        )
                with self._lock:
                    self._records_processed = 0
                    self._files_total = 0
                    self._phase = "discovering"

            if self._stop.is_set():
                return

            scan_seed = focused_snapshot if focused_snapshot is not None else previous
            seed_external = focused_external if focused_snapshot is not None else prior_external
            seed_other_stamps = (
                focused_other_stamps if focused_snapshot is not None else prior_other_stamps
            )
            expected_admitted: Mapping[str, str] | None = None
            if previous is not None and focused_snapshot is None:
                if prior_listing_stamps is not None:
                    expected_admitted = prior_listing_stamps
                elif previous.complete:
                    known_raw = getattr(previous, "_known_stamps", None)
                    if isinstance(known_raw, Mapping):
                        expected_admitted = known_raw

            full_reader = _LocalReader(
                self.root,
                self.served_root,
                ignore=ignore,
                ignore_id=ignore_id,
                stop=self._stop,
                on_check=self._on_check,
                on_listed=self._on_listed,
                on_record=self._on_record,
                scoped_subdir=self.scoped_subdir,
                previous=scan_seed,
                prior_other_stamps=seed_other_stamps,
                prior_admitted_stamps=expected_admitted,
            )

            # Warm no-op fast path: walk directory entries once and compare stat stamps
            # against the prior admitted and `kind = 'other'` sets to skip
            # `scan_collection_reader()` and its full-collection `copy.deepcopy()` whenever
            # nothing changed on disk. Only fire when either `previous.complete` is True
            # (meaning `_known_stamps` covers every listed file, including invalid/malformed
            # records and `schema_invalid` files) or an authoritative in-memory
            # `prior_listing_stamps` (including skipped byte-limit/oversized files) exists.
            snapshot: CollectionScan | None = None
            changed = False
            expected_scope = (
                full_reader.identity,
                False,
                None,
                _DEFAULT_MAX_ENTRIES,
                _DEFAULT_MAX_FILE_BYTES,
                _DEFAULT_MAX_TOTAL_BYTES,
            )
            if (
                previous is not None
                and focused_snapshot is None
                and generation != "indexing"
                and (previous.complete or prior_listing_stamps is not None)
                and expected_admitted is not None
                and getattr(previous, "_scope", None) == expected_scope
                and not any(
                    problem.get("code") in _TRANSIENT_PROBLEM_CODES for problem in previous.problems
                )
            ):
                listing = full_reader.list_files(max_entries=_DEFAULT_MAX_ENTRIES)
                if self._stop.is_set():
                    return
                if (
                    listing.complete
                    and not listing.problems
                    and len(listing.files) == len(expected_admitted)
                    and all(
                        expected_admitted.get(item.path) == item.fingerprint
                        for item in listing.files
                    )
                ):
                    snapshot = previous
                    changed = False
                else:
                    snapshot = _scan_with_warm_conform_retry(full_reader, listing, previous)
                    changed = (
                        bool(snapshot.added)
                        or bool(snapshot.changed)
                        or bool(snapshot.removed)
                        or snapshot.problems != previous.problems
                        or snapshot.complete != previous.complete
                        or snapshot.records != previous.records
                        or snapshot.schemas != previous.schemas
                    )

            if snapshot is None:
                if scan_seed is not None:
                    listing = full_reader.list_files(max_entries=_DEFAULT_MAX_ENTRIES)
                    if self._stop.is_set():
                        return
                    snapshot = _scan_with_warm_conform_retry(full_reader, listing, scan_seed)
                else:
                    snapshot = scan_collection_reader(
                        full_reader,
                        max_entries=_DEFAULT_MAX_ENTRIES,
                        max_file_bytes=_DEFAULT_MAX_FILE_BYTES,
                        max_total_bytes=_DEFAULT_MAX_TOTAL_BYTES,
                        previous=None,
                    )
                    if not self._stop.is_set() and full_reader.last_listing is not None:
                        snapshot = _ensure_schemas_scanned_and_bound(
                            full_reader,
                            full_reader.last_listing,
                            snapshot,
                            previous=None,
                        )
                if self._stop.is_set():
                    return
                changed = (
                    previous is None
                    or focused_snapshot is not None
                    or bool(snapshot.added)
                    or bool(snapshot.changed)
                    or bool(snapshot.removed)
                    or snapshot.problems != previous.problems
                    or snapshot.complete != previous.complete
                    or snapshot.records != previous.records
                    or snapshot.schemas != previous.schemas
                )

            if self._stop.is_set():
                return

            next_other_stamps = dict(full_reader.other_stamps)
            other_changed = next_other_stamps != prior_other_stamps
            last_listing = full_reader.last_listing
            next_listing_stamps: Mapping[str, str] | None = None
            if (
                last_listing is not None
                and last_listing.complete
                and not last_listing.problems
                and not any(
                    problem.get("code") in _TRANSIENT_PROBLEM_CODES for problem in snapshot.problems
                )
            ):
                next_listing_stamps = {item.path: item.fingerprint for item in last_listing.files}

            # Compute externalized Markdown body paths and trim >64 KiB bodies from RAM.
            changed_or_added = set(snapshot.added) | set(snapshot.changed)
            if snapshot is previous:
                next_external = prior_external
            else:
                next_external_set: set[str] = set()
                for rec in snapshot.records:
                    if (
                        rec.path in seed_external
                        and rec.path not in changed_or_added
                        and not rec.body
                    ) or _should_externalize_body(rec.body):
                        next_external_set.add(rec.path)
                next_external = frozenset(next_external_set)
                snapshot = _strip_external_bodies(snapshot, next_external)

            unchanged_record_paths: frozenset[str] = frozenset()
            if snapshot is previous:
                unchanged_record_paths = (
                    frozenset(rec.path for rec in snapshot.records) - prior_persisted_oversized
                )
            elif previous is not None:
                prior_known_raw = getattr(previous, "_known_stamps", None)
                curr_known_raw = getattr(snapshot, "_known_stamps", None)
                prior_known: Mapping[str, str] = (
                    prior_known_raw if isinstance(prior_known_raw, Mapping) else {}
                )
                curr_known: Mapping[str, str] = (
                    curr_known_raw if isinstance(curr_known_raw, Mapping) else {}
                )
                prior_schema_map = {s.path: (s.digest, s.contract) for s in previous.schemas}
                curr_schema_map = {s.path: (s.digest, s.contract) for s in snapshot.schemas}
                schemas_same = prior_schema_map == curr_schema_map
                prior_rec_map = {rec.path: rec for rec in previous.records}
                reusable: set[str] = set()
                for rec in snapshot.records:
                    if rec.path in changed_or_added or rec.path in prior_persisted_oversized:
                        continue
                    prev_rec = prior_rec_map.get(rec.path)
                    if prev_rec is None:
                        continue
                    if (
                        prior_known.get(rec.path) != curr_known.get(rec.path)
                        or rec.state != prev_rec.state
                        or rec.schema != prev_rec.schema
                        or rec.execution != prev_rec.execution
                        or rec.errors != prev_rec.errors
                        or rec.repairs != prev_rec.repairs
                        or (rec.path in next_external) != (rec.path in prior_external)
                    ):
                        continue
                    if rec.schema is not None:
                        if prior_schema_map.get(rec.schema) != curr_schema_map.get(rec.schema):
                            continue
                    elif not schemas_same or previous.complete != snapshot.complete:
                        continue
                    reusable.add(rec.path)
                unchanged_record_paths = frozenset(reusable)

            cache_available = database is not None
            encoded_records: dict[str, _EncodedRecord] | None = None
            new_digests: dict[str, tuple[tuple[object, ...], bytes]] | None = None
            if changed or generation == "indexing":
                generation, new_digests, encoded_records = _compute_generation_and_encoded(
                    snapshot,
                    external_body_paths=next_external,
                    prior_digests=prior_digests if prior_digests else None,
                    unchanged_paths=unchanged_record_paths,
                )

            needs_save = database is not None and (
                changed or other_changed or prior_persisted_key != (database, generation)
            )
            if needs_save and database is not None:
                if self._stop.is_set():
                    return
                file_sizes = {
                    **full_reader.other_sizes,
                    **{rel: status.st_size for rel, status in full_reader.statuses.items()},
                }
                db_matches_prior = (
                    prior_persisted_key is not None and prior_persisted_key[0] == database
                )
                persisted_unchanged = (
                    unchanged_record_paths & prior_persisted_paths
                    if db_matches_prior
                    else frozenset()
                )
                try:
                    save_stats = self._save(
                        database,
                        snapshot,
                        generation,
                        reader_identity=full_reader.identity,
                        ignore_id=ignore_id,
                        external_body_paths=next_external,
                        file_sizes=file_sizes,
                        other_stamps=next_other_stamps,
                        encoded_records=encoded_records,
                        persisted_unchanged_paths=persisted_unchanged,
                    )
                except (sqlite3.Error, PrivateStorageError, OSError, ValueError) as exc:
                    LOG.warning(
                        "SoftSchema SQLite cache unavailable; serving collection from memory (%s: %s)",
                        type(exc).__name__,
                        exc,
                    )
                    cache_available = False
                    prior_persisted_key = None
                    prior_persisted_paths = frozenset()
                    prior_persisted_oversized = frozenset()
                else:
                    prior_persisted_key = (database, generation)
                    prior_persisted_oversized = save_stats.oversized_paths
                    prior_persisted_paths = frozenset(
                        rec.path
                        for rec in snapshot.records
                        if rec.path not in save_stats.oversized_paths
                    )

            if self._stop.is_set():
                return

            folders, by_path = (
                (prior.record_folders, dict(prior.records_by_path))
                if snapshot is previous and prior.record_folders
                else _snapshot_indices(snapshot)
            )
            with self._lock:
                if self._stop.is_set():
                    return
                self._persisted_key = prior_persisted_key
                self._persisted_paths = prior_persisted_paths
                self._persisted_oversized = prior_persisted_oversized
                if new_digests is not None:
                    self._record_digests = new_digests
                self._phase = "ready"
                self._view = CollectionVersion(
                    snapshot,
                    generation,
                    indexing=False,
                    cache_available=cache_available,
                    ignore_scope=ignore_id,
                    provisional=False,
                    record_folders=folders,
                    records_by_path=by_path,
                    paths_checked=self._paths_checked,
                    records_processed=self._records_processed,
                    files_total=self._files_total,
                    phase="ready",
                    external_body_paths=next_external,
                    other_stamps=next_other_stamps,
                    listing_stamps=next_listing_stamps,
                )
        except Exception:
            LOG.exception("SoftSchema collection refresh failed")
            with self._lock:
                if not self._stop.is_set():
                    self._phase = "failed"
                    self._view = replace(self._view, indexing=False, failed=True, phase="failed")
        finally:
            if self._stop.is_set() and database is not None:
                self._close_database(database)
            with self._lock:
                self._started = time.monotonic()
                self._ready.set()

    def _database(self, ignore_id: str = "default") -> Path | None:
        key = "\0".join(
            (_FORMAT, version("softschema"), str(self.served_root), str(self.root), ignore_id)
        )
        try:
            cache = plugin_cache_directory("softschema")
            return cache / (hashlib.sha256(key.encode()).hexdigest() + ".sqlite")
        except PluginCacheUnavailableError:
            return None

    @staticmethod
    def _load(
        path: Path,
        *,
        expected_reader_identity: str | None = None,
        expected_ignore_id: str | None = None,
    ) -> _LoadedSnapshot | None:
        from softschema.collection import (
            CollectionRecord,
            CollectionScan,
            CollectionSchema,
            RecordState,
            _ScannedFile,
        )
        from softschema.models import SchemaMetadata, SchemaProfile, ValidationExecution

        from metabrowser.builtin_plugins.structured.parser import (
            StructuredBudgetError,
            StructuredDepthError,
            _count_nodes_and_depth,
        )

        home, relative = _database_location(path)
        row_limit = _DEFAULT_MAX_ENTRIES + 1

        def query(
            db: sqlite3.Connection,
        ) -> (
            tuple[
                tuple[object, ...],
                list[tuple[object, ...]],
                list[tuple[object, ...]],
                list[tuple[object, ...]],
                list[tuple[object, ...]],
            ]
            | None
        ):
            db.execute("BEGIN")
            _verify_softschema_schema(db)
            meta_row = db.execute(
                "SELECT generation, complete, reader_identity, ignore_id, saved_at, vacuumed_gen "
                "FROM meta WHERE id = 1"
            ).fetchone()
            if meta_row is None:
                return None
            file_rows = db.execute(
                "SELECT path, stamp, size, kind, schema_digest, bound_contract FROM files LIMIT ?",
                (row_limit,),
            ).fetchall()
            if len(file_rows) > _DEFAULT_MAX_ENTRIES:
                return None
            schema_rows = db.execute(
                "SELECT path, digest, contract, document_json FROM schemas LIMIT ?",
                (row_limit,),
            ).fetchall()
            if len(schema_rows) > _DEFAULT_MAX_ENTRIES:
                return None
            record_rows = db.execute(
                "SELECT path, profile, state, metadata_json, values_json, host_json, "
                "body_text, body_external, schema_path, errors_json, repairs_json, "
                "envelope, execution_json FROM records LIMIT ?",
                (row_limit,),
            ).fetchall()
            if len(record_rows) > _DEFAULT_MAX_ENTRIES:
                return None
            problem_rows = db.execute(
                "SELECT path, code, detail_json FROM problems ORDER BY seq LIMIT ?",
                (row_limit,),
            ).fetchall()
            if len(problem_rows) > _DEFAULT_MAX_ENTRIES:
                return None
            return (meta_row, file_rows, schema_rows, record_rows, problem_rows)

        try:
            loaded = _sqlite_pool().read(
                home,
                relative,
                query,
                read_opcodes=_CACHE_READ_OPCODES,
                value_max_bytes=SOFTSCHEMA_CELL_MAX_BYTES,
                inspect_header=_inspect_softschema_header,
            )
        except (
            FileNotFoundError,
            PrivateStorageError,
            OSError,
            sqlite3.Error,
            ValueError,
        ):
            return None

        if loaded is None:
            return None

        meta_row, file_rows, schema_rows, record_rows, problem_rows = loaded
        generation, complete_int, reader_identity, ignore_id, _saved_at, _vacuumed_gen = meta_row
        if (
            not isinstance(generation, str)
            or not generation
            or type(complete_int) is not int
            or complete_int not in (0, 1)
            or not isinstance(reader_identity, str)
            or not reader_identity
            or not isinstance(ignore_id, str)
        ):
            return None
        if expected_reader_identity is not None and reader_identity != expected_reader_identity:
            return None
        if expected_ignore_id is not None and ignore_id != expected_ignore_id:
            return None

        total_bytes = 0

        def _charge_text(*values: str | None) -> bool:
            nonlocal total_bytes
            for text in values:
                total_bytes += _text_byte_bound(text)
            return total_bytes <= _DEFAULT_MAX_TOTAL_BYTES

        try:
            schemas_by_path: dict[str, tuple[CollectionSchema, str]] = {}
            for s_path, digest, contract, document_json in schema_rows:
                if (
                    not isinstance(s_path, str)
                    or not is_valid_relative_posix_path(s_path)
                    or not is_schema_filename(s_path.rsplit("/", 1)[-1])
                    or pointer_enters_denied_dir(s_path.split("/"))
                    or not isinstance(digest, str)
                    or (contract is not None and not isinstance(contract, str))
                    or not isinstance(document_json, str)
                ):
                    return None
                if not _charge_text(s_path, digest, contract, document_json):
                    return None
                document = json.loads(document_json)
                if not isinstance(document, dict):
                    return None
                _count_nodes_and_depth(
                    document,
                    max_depth=_CACHE_JSON_MAX_DEPTH,
                    max_nodes=_CACHE_JSON_MAX_NODES,
                )
                schemas_by_path[s_path] = (
                    CollectionSchema(s_path, digest, contract, document),
                    document_json,
                )

            bound_records: list[CollectionRecord] = []
            unbound_by_path: dict[str, CollectionRecord] = {}
            external_body_paths: set[str] = set()
            for (
                r_path,
                profile_raw,
                state_raw,
                metadata_json,
                values_json,
                host_json,
                body_text,
                body_external,
                schema_path,
                errors_json,
                repairs_json,
                envelope,
                execution_json,
            ) in record_rows:
                if (
                    not isinstance(r_path, str)
                    or not is_valid_relative_posix_path(r_path)
                    or not isinstance(profile_raw, str)
                    or not isinstance(state_raw, str)
                    or state_raw not in _VALID_RECORD_STATES
                    or (metadata_json is not None and not isinstance(metadata_json, str))
                    or (values_json is not None and not isinstance(values_json, str))
                    or not isinstance(host_json, str)
                    or not isinstance(body_text, str)
                    or type(body_external) is not int
                    or body_external not in (0, 1)
                    or (
                        schema_path is not None
                        and (
                            not isinstance(schema_path, str)
                            or not is_valid_relative_posix_path(schema_path)
                            or not is_schema_filename(schema_path.rsplit("/", 1)[-1])
                            or pointer_enters_denied_dir(schema_path.split("/"))
                        )
                    )
                    or not isinstance(errors_json, str)
                    or not isinstance(repairs_json, str)
                    or (envelope is not None and not isinstance(envelope, str))
                    or not isinstance(execution_json, str)
                ):
                    return None
                if body_external and not is_valid_external_markdown_path(r_path):
                    return None
                if not _charge_text(
                    r_path,
                    profile_raw,
                    state_raw,
                    metadata_json,
                    values_json,
                    host_json,
                    body_text,
                    schema_path,
                    errors_json,
                    repairs_json,
                    envelope,
                    execution_json,
                ):
                    return None
                profile = SchemaProfile(profile_raw)
                state = cast(RecordState, state_raw)
                metadata = (
                    SchemaMetadata.model_validate_json(metadata_json)
                    if metadata_json is not None
                    else None
                )
                values = json.loads(values_json) if values_json is not None else None
                if values is not None:
                    if not isinstance(values, dict):
                        return None
                    _count_nodes_and_depth(
                        values,
                        max_depth=_CACHE_JSON_MAX_DEPTH,
                        max_nodes=_CACHE_JSON_MAX_NODES,
                    )
                host = json.loads(host_json)
                if not isinstance(host, dict):
                    return None
                _count_nodes_and_depth(
                    host,
                    max_depth=_CACHE_JSON_MAX_DEPTH,
                    max_nodes=_CACHE_JSON_MAX_NODES,
                )
                errors_raw = json.loads(errors_json)
                repairs_raw = json.loads(repairs_json)
                if not isinstance(errors_raw, list) or not isinstance(repairs_raw, list):
                    return None
                _count_nodes_and_depth(
                    errors_raw,
                    max_depth=_CACHE_JSON_MAX_DEPTH,
                    max_nodes=_CACHE_JSON_MAX_NODES,
                )
                _count_nodes_and_depth(
                    repairs_raw,
                    max_depth=_CACHE_JSON_MAX_DEPTH,
                    max_nodes=_CACHE_JSON_MAX_NODES,
                )
                execution_raw = json.loads(execution_json)
                if not isinstance(execution_raw, str) or execution_raw not in _VALID_EXECUTIONS:
                    return None
                execution = cast(ValidationExecution, execution_raw)
                errors_tuple = tuple(
                    cast(dict[str, Any], item) for item in errors_raw if isinstance(item, dict)
                )
                repairs_tuple = tuple(
                    cast(dict[str, Any], item) for item in repairs_raw if isinstance(item, dict)
                )
                if body_external:
                    external_body_paths.add(r_path)
                bound_rec = CollectionRecord(
                    path=r_path,
                    profile=profile,
                    state=state,
                    metadata=metadata,
                    values=values,
                    host=host,
                    body="" if body_external else body_text,
                    schema=schema_path,
                    errors=errors_tuple,
                    repairs=repairs_tuple,
                    envelope=envelope,
                    execution=execution,
                )
                bound_records.append(bound_rec)
                # Reconstruct the pre-bind record for `_ScannedFile.record` so schema edits
                # or deletions re-bind cleanly via `softschema.collection._bind()`.
                if metadata is not None and values is not None:
                    unbound_by_path[r_path] = CollectionRecord(
                        path=r_path,
                        profile=profile,
                        state="unbound",
                        metadata=metadata,
                        values=values,
                        host=host,
                        body="" if body_external else body_text,
                        schema=None,
                        errors=(),
                        repairs=repairs_tuple if state != "repaired" else (),
                        envelope=envelope,
                        execution="not_run",
                    )
                else:
                    unbound_by_path[r_path] = bound_rec

            scanned_files: dict[str, _ScannedFile] = {}
            known_stamps: dict[str, str] = {}
            other_stamps: dict[str, str] = {}
            file_sizes: dict[str, int] = {}
            schema_file_paths: set[str] = set()
            record_file_paths: set[str] = set()
            for f_path, stamp, size, kind, _schema_digest, _bound_contract in file_rows:
                if (
                    not isinstance(f_path, str)
                    or not is_valid_relative_posix_path(f_path)
                    or not isinstance(stamp, str)
                    or type(size) is not int
                    or size < 0
                    or not isinstance(kind, str)
                    or kind not in _VALID_FILE_KINDS
                ):
                    return None
                if not _charge_text(f_path, stamp, kind):
                    return None
                file_sizes[f_path] = size
                if kind == "other":
                    other_stamps[f_path] = stamp
                    continue
                known_stamps[f_path] = stamp
                if kind == "schema":
                    schema_entry = schemas_by_path.get(f_path)
                    if schema_entry is None:
                        return None
                    schema_obj, schema_text = schema_entry
                    scanned_files[f_path] = _ScannedFile(
                        stamp=stamp,
                        schema=schema_obj,
                        schema_text=schema_text,
                    )
                    schema_file_paths.add(f_path)
                elif kind == "record":
                    unbound_rec = unbound_by_path.get(f_path)
                    if unbound_rec is None:
                        return None
                    scanned_files[f_path] = _ScannedFile(
                        stamp=stamp,
                        record=unbound_rec,
                    )
                    record_file_paths.add(f_path)
                elif kind == "schema_invalid":
                    scanned_files[f_path] = _ScannedFile(stamp=stamp, problem="schema_invalid")
                else:
                    # kind == "plain": admitted conservatively during sniffing, scanned by
                    # `scan_collection_reader` as non-SoftSchema (`record=None, schema=None`).
                    scanned_files[f_path] = _ScannedFile(stamp=stamp)

            if (
                not external_body_paths.issubset(record_file_paths)
                or set(unbound_by_path) != record_file_paths
                or set(schemas_by_path) != schema_file_paths
            ):
                return None

            problems: list[dict[str, str]] = []
            for p_path, p_code, detail_json in problem_rows:
                if (
                    not isinstance(p_path, str)
                    or not isinstance(p_code, str)
                    or not isinstance(detail_json, str)
                ):
                    return None
                if not _charge_text(p_path, p_code, detail_json):
                    return None
                detail = json.loads(detail_json)
                _count_nodes_and_depth(
                    detail,
                    max_depth=_CACHE_JSON_MAX_DEPTH,
                    max_nodes=_CACHE_JSON_MAX_NODES,
                )
                if isinstance(detail, dict):
                    entry_dict = {str(k): str(v) for k, v in detail.items()}
                    entry_dict.setdefault("path", p_path)
                    entry_dict.setdefault("code", p_code)
                    problems.append(entry_dict)
                else:
                    problems.append({"path": p_path, "code": p_code})
        except (
            ValueError,
            TypeError,
            KeyError,
            RecursionError,
            StructuredDepthError,
            StructuredBudgetError,
        ):
            return None

        bound_records.sort(key=lambda rec: rec.path)
        scope = (
            reader_identity,
            False,
            None,
            _DEFAULT_MAX_ENTRIES,
            _DEFAULT_MAX_FILE_BYTES,
            _DEFAULT_MAX_TOTAL_BYTES,
        )
        bound_tuple = tuple(bound_records)
        schemas_tuple = tuple(schema_obj for _, (schema_obj, _) in sorted(schemas_by_path.items()))
        scan = CollectionScan(
            records=bound_tuple,
            schemas=schemas_tuple,
            problems=tuple(problems),
            complete=bool(complete_int),
            added=(),
            changed=(),
            removed=(),
            _version=_SOFTSCHEMA_SNAPSHOT_VERSION,
            _scope=scope,
            _files=scanned_files,
            _known_stamps=known_stamps,
            _bound_records=bound_tuple,
        )
        return _LoadedSnapshot(
            snapshot=scan,
            generation=generation,
            external_body_paths=frozenset(external_body_paths),
            file_sizes=file_sizes,
            other_stamps=other_stamps,
            reader_identity=reader_identity,
            ignore_id=ignore_id,
        )

    @staticmethod
    def _save(
        path: Path,
        snapshot: CollectionScan,
        generation: str,
        *,
        reader_identity: str | None = None,
        ignore_id: str = "default",
        external_body_paths: frozenset[str] = frozenset(),
        file_sizes: Mapping[str, int] | None = None,
        other_stamps: Mapping[str, str] | None = None,
        encoded_records: Mapping[str, _EncodedRecord] | None = None,
        persisted_unchanged_paths: frozenset[str] = frozenset(),
    ) -> _SaveStats:
        home, relative = _database_location(path)
        pool = _sqlite_pool()

        scope = getattr(snapshot, "_scope", None)
        resolved_reader_id = (
            reader_identity
            if reader_identity is not None
            else (
                str(scope[0])
                if isinstance(scope, tuple) and scope and isinstance(scope[0], str)
                else "local-v3"
            )
        )
        if not (_fits_cell(resolved_reader_id) and _fits_cell(ignore_id)):
            raise _SoftSchemaCacheIncompatibleError("SoftSchema cache metadata exceeds cell cap")
        known_stamps_raw = getattr(snapshot, "_known_stamps", None)
        known_stamps: Mapping[str, str] = (
            known_stamps_raw if isinstance(known_stamps_raw, Mapping) else {}
        )
        resolved_other_stamps: Mapping[str, str] = other_stamps if other_stamps is not None else {}
        scanned_files_raw = getattr(snapshot, "_files", None)
        scanned_files: Mapping[str, Any] = (
            scanned_files_raw if isinstance(scanned_files_raw, Mapping) else {}
        )

        # Prepare normalized rows before opening any SQLite write transaction so zero
        # Python serialization work runs while `BEGIN IMMEDIATE` holds the writer lock.
        oversized_paths: set[str] = set()
        schema_rows: dict[str, tuple[str, str | None, str]] = {}
        schema_digests: dict[str, str] = {}
        for schema in snapshot.schemas:
            # Record every schema's digest before checking cell limits so bound records
            # detect edits even on >256 KiB schemas that are omitted from `schemas`.
            schema_digests[schema.path] = schema.digest
            doc_json = _json_encode(schema.document)
            if not (
                _fits_cell(schema.path)
                and _fits_cell(schema.digest)
                and _fits_cell(schema.contract)
                and _fits_cell(doc_json)
            ):
                oversized_paths.add(schema.path)
                continue
            schema_rows[schema.path] = (schema.digest, schema.contract, doc_json)

        records_by_path: dict[str, CollectionRecord] = {rec.path: rec for rec in snapshot.records}
        encoded_map: dict[str, _EncodedRecord] = (
            dict(encoded_records) if encoded_records is not None else {}
        )
        record_summary: dict[str, tuple[str, str | None, int, str | None]] = {}
        record_meta_index: dict[str, tuple[str | None, str | None]] = {}
        for rec in snapshot.records:
            is_external = rec.path in external_body_paths or _should_externalize_body(rec.body)
            body_ext_int = 1 if is_external else 0
            bound_digest = schema_digests.get(rec.schema) if rec.schema else None
            bound_contract = rec.metadata.contract_id if rec.metadata is not None else None
            if not (
                _fits_cell(rec.path) and _fits_cell(bound_digest) and _fits_cell(bound_contract)
            ):
                oversized_paths.add(rec.path)
                encoded_map.pop(rec.path, None)
                continue
            if rec.path in encoded_map:
                enc = encoded_map[rec.path]
                if not enc.fits_cells:
                    oversized_paths.add(rec.path)
                    encoded_map.pop(rec.path, None)
                    continue
            elif rec.path not in persisted_unchanged_paths:
                enc = _encode_record(rec, is_external=is_external)
                if not enc.fits_cells:
                    oversized_paths.add(rec.path)
                    continue
                encoded_map[rec.path] = enc
            unbound_errors_json = (
                (
                    encoded_map[rec.path].row[8]
                    if rec.path in encoded_map
                    else _json_encode(list(rec.errors))
                )
                if rec.state == "unbound"
                else None
            )
            record_summary[rec.path] = (rec.state, rec.schema, body_ext_int, unbound_errors_json)
            record_meta_index[rec.path] = (bound_digest, bound_contract)

        def build_file_rows() -> dict[str, tuple[str, int, str, str | None, str | None]]:
            rows_out: dict[str, tuple[str, int, str, str | None, str | None]] = {}
            # Never derive file rows from unscanned `known_stamps`: on incomplete scans
            # (`total_byte_limit`, `file_too_large`, `file_unreadable`, `directory_unreadable`,
            # `entry_limit`), `softschema` preserves previously known paths in `_known_stamps`
            # without scanning them into `_files`. Persisting those as `kind = 'other'` would
            # permanently hide untouched valid records across restarts.
            all_file_paths = sorted(
                (
                    set(scanned_files)
                    | set(schema_rows)
                    | set(record_summary)
                    | set(resolved_other_stamps)
                )
                - oversized_paths
            )
            for rel in all_file_paths:
                entry = scanned_files.get(rel)
                entry_stamp = (
                    entry.stamp if entry is not None and isinstance(entry.stamp, str) else None
                )
                if rel in schema_rows:
                    stamp = entry_stamp or known_stamps.get(rel) or "unknown"
                    kind = "schema"
                    digest, contract, _ = schema_rows[rel]
                    extra_meta: tuple[str | None, str | None] = (digest, contract)
                elif rel in record_summary:
                    stamp = entry_stamp or known_stamps.get(rel) or "unknown"
                    kind = "record"
                    extra_meta = record_meta_index[rel]
                elif entry is not None and getattr(entry, "problem", None) == "schema_invalid":
                    stamp = entry_stamp or known_stamps.get(rel) or "unknown"
                    kind = "schema_invalid"
                    extra_meta = (None, None)
                elif (
                    entry is not None
                    and entry.record is None
                    and entry.schema is None
                    and getattr(entry, "problem", None) is None
                ):
                    stamp = entry_stamp or known_stamps.get(rel) or "unknown"
                    kind = "plain"
                    extra_meta = (None, None)
                elif rel in resolved_other_stamps:
                    stamp = resolved_other_stamps[rel]
                    kind = "other"
                    extra_meta = (None, None)
                else:
                    continue
                if not (_fits_cell(rel) and _fits_cell(stamp)):
                    oversized_paths.add(rel)
                    schema_rows.pop(rel, None)
                    record_summary.pop(rel, None)
                    encoded_map.pop(rel, None)
                    continue
                size = (
                    file_sizes[rel]
                    if file_sizes is not None and rel in file_sizes
                    else _size_from_stamp(stamp)
                )
                rows_out[rel] = (stamp, size, kind, extra_meta[0], extra_meta[1])
            return rows_out

        file_rows = build_file_rows()

        problem_rows: list[tuple[int, str, str, str]] = []
        for idx, problem in enumerate(snapshot.problems, start=1):
            p_path = _truncate_utf8(str(problem.get("path", ".")), 4096)
            p_code = _truncate_utf8(str(problem.get("code", "unknown")), 256)
            detail_json = _json_encode(problem)
            if not _fits_cell(detail_json):
                detail_json = _json_encode({"path": p_path, "code": p_code})
            problem_rows.append((idx, p_path, p_code, detail_json))

        def effective_meta() -> tuple[int, str]:
            complete_flag = 1 if (snapshot.complete and not oversized_paths) else 0
            non_other_paths = {rel for rel, row in file_rows.items() if row[2] != "other"}
            omitted_known = (set(known_stamps) - non_other_paths) - oversized_paths
            if oversized_paths:
                persisted_gen = hashlib.sha256(f"partial:{generation}".encode()).hexdigest()[:24]
            elif omitted_known:
                persisted_known = {
                    rel: stamp for rel, stamp in known_stamps.items() if rel in non_other_paths
                }
                persisted_gen = _compute_generation(
                    replace(snapshot, _known_stamps=persisted_known),
                    external_body_paths=external_body_paths,
                )
            else:
                persisted_gen = generation
            return complete_flag, persisted_gen

        complete_int, persisted_generation = effective_meta()
        saved_at = time.time()

        def write(db: sqlite3.Connection) -> _SaveStats:
            _verify_softschema_schema(db)

            existing_meta = db.execute(
                "SELECT generation, complete, vacuumed_gen FROM meta WHERE id = 1"
            ).fetchone()
            had_existing_meta = existing_meta is not None
            complete_changed = existing_meta is not None and existing_meta[1] != complete_int
            vacuumed_gen: str | None = (
                existing_meta[2]
                if existing_meta is not None and isinstance(existing_meta[2], str)
                else None
            )

            existing_files: dict[str, tuple[str, int, str, str | None, str | None]] = {
                row[0]: (row[1], row[2], row[3], row[4], row[5])
                for row in db.execute(
                    "SELECT path, stamp, size, kind, schema_digest, bound_contract FROM files"
                ).fetchall()
            }
            existing_schemas: dict[str, tuple[str, str | None]] = {
                row[0]: (row[1], row[2])
                for row in db.execute("SELECT path, digest, contract FROM schemas").fetchall()
            }
            existing_records: dict[str, tuple[str, str | None, int, str | None]] = {
                row[0]: (row[1], row[2], row[3], row[4])
                for row in db.execute(
                    "SELECT path, state, schema_path, body_external, "
                    "CASE WHEN state = 'unbound' THEN errors_json ELSE NULL END "
                    "FROM records"
                ).fetchall()
            }
            existing_problems = db.execute(
                "SELECT seq, path, code, detail_json FROM problems ORDER BY seq"
            ).fetchall()
            problems_changed = existing_problems != problem_rows

            removed_schemas = sorted(existing_schemas.keys() - schema_rows.keys())
            upserted_schemas = [
                (rel, digest, contract, doc_json)
                for rel, (digest, contract, doc_json) in schema_rows.items()
                if existing_schemas.get(rel) != (digest, contract)
            ]
            schemas_changed = bool(removed_schemas or upserted_schemas)

            # Determine record paths needing upsert before mutating anything so any deferred
            # encoding can run cleanly outside `BEGIN IMMEDIATE`.
            needed_record_paths = [
                rel
                for rel, summary in record_summary.items()
                if (
                    rel not in existing_records
                    or existing_files.get(rel) != file_rows.get(rel)
                    or existing_records[rel] != summary
                    or (
                        (schemas_changed or complete_changed or problems_changed)
                        and summary[0] == "unbound"
                    )
                )
            ]
            missing_encoded = tuple(rel for rel in needed_record_paths if rel not in encoded_map)
            if missing_encoded:
                raise _NeedRecordEncoding(missing_encoded)

            rows_written = 0
            rows_deleted = 0

            # 1. Diff `files`.
            removed_files = sorted(existing_files.keys() - file_rows.keys())
            if removed_files:
                db.executemany("DELETE FROM files WHERE path = ?", ((p,) for p in removed_files))
                rows_deleted += len(removed_files)
            upserted_files = [
                (rel, *vals) for rel, vals in file_rows.items() if existing_files.get(rel) != vals
            ]
            if upserted_files:
                db.executemany(
                    "INSERT INTO files(path, stamp, size, kind, schema_digest, bound_contract) "
                    "VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(path) DO UPDATE SET "
                    "stamp = excluded.stamp, size = excluded.size, kind = excluded.kind, "
                    "schema_digest = excluded.schema_digest, bound_contract = excluded.bound_contract",
                    upserted_files,
                )
                rows_written += len(upserted_files)

            # 2. Diff `schemas`.
            if removed_schemas:
                db.executemany(
                    "DELETE FROM schemas WHERE path = ?", ((p,) for p in removed_schemas)
                )
                rows_deleted += len(removed_schemas)
            if upserted_schemas:
                db.executemany(
                    "INSERT INTO schemas(path, digest, contract, document_json) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(path) DO UPDATE SET "
                    "digest = excluded.digest, contract = excluded.contract, "
                    "document_json = excluded.document_json",
                    upserted_schemas,
                )
                rows_written += len(upserted_schemas)

            # 3. Diff `records`: update only new/edited records, records whose bound schema
            #    digest/state/path changed, or fallback-unbound records when schemas or
            #    `meta.complete` changed.
            removed_records = sorted(existing_records.keys() - record_summary.keys())
            if removed_records:
                db.executemany(
                    "DELETE FROM records WHERE path = ?", ((p,) for p in removed_records)
                )
                rows_deleted += len(removed_records)
            upserted_records = [(rel, *encoded_map[rel].row) for rel in needed_record_paths]
            if upserted_records:
                db.executemany(
                    "INSERT INTO records("
                    "path, profile, state, metadata_json, values_json, host_json, "
                    "body_text, body_external, schema_path, errors_json, repairs_json, "
                    "envelope, execution_json"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(path) DO UPDATE SET "
                    "profile = excluded.profile, state = excluded.state, "
                    "metadata_json = excluded.metadata_json, values_json = excluded.values_json, "
                    "host_json = excluded.host_json, body_text = excluded.body_text, "
                    "body_external = excluded.body_external, schema_path = excluded.schema_path, "
                    "errors_json = excluded.errors_json, repairs_json = excluded.repairs_json, "
                    "envelope = excluded.envelope, execution_json = excluded.execution_json",
                    upserted_records,
                )
                rows_written += len(upserted_records)

            # 4. Diff `problems`.
            if problems_changed:
                if existing_problems:
                    db.execute("DELETE FROM problems")
                    rows_deleted += len(existing_problems)
                if problem_rows:
                    db.executemany(
                        "INSERT INTO problems(seq, path, code, detail_json) VALUES (?, ?, ?, ?)",
                        problem_rows,
                    )
                    rows_written += len(problem_rows)

            # 5. Advance `meta` atomically with all row updates.
            db.execute(
                "INSERT INTO meta("
                "id, generation, complete, reader_identity, ignore_id, saved_at, vacuumed_gen"
                ") VALUES (1, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "generation = excluded.generation, complete = excluded.complete, "
                "reader_identity = excluded.reader_identity, ignore_id = excluded.ignore_id, "
                "saved_at = excluded.saved_at, vacuumed_gen = excluded.vacuumed_gen",
                (
                    persisted_generation,
                    complete_int,
                    resolved_reader_id,
                    ignore_id,
                    saved_at,
                    vacuumed_gen,
                ),
            )
            return _SaveStats(
                had_existing_meta=had_existing_meta,
                rows_written=rows_written,
                rows_deleted=rows_deleted,
                total_rows=len(file_rows),
                vacuumed_gen=vacuumed_gen,
                oversized_paths=frozenset(oversized_paths),
            )

        def encode_missing(paths: Sequence[str]) -> None:
            nonlocal file_rows, complete_int, persisted_generation
            added_oversized = False
            for rel in paths:
                if rel in encoded_map:
                    continue
                rec = records_by_path.get(rel)
                if rec is None:
                    continue
                is_external = rel in external_body_paths or _should_externalize_body(rec.body)
                enc = _encode_record(rec, is_external=is_external)
                if not enc.fits_cells:
                    oversized_paths.add(rel)
                    record_summary.pop(rel, None)
                    added_oversized = True
                else:
                    encoded_map[rel] = enc
            if added_oversized:
                file_rows = build_file_rows()
                complete_int, persisted_generation = effective_meta()

        def run_once() -> _SaveStats:
            pool.ensure_initialized(home, relative, _empty_collection_db)
            for _ in range(2):
                try:
                    return pool.write_transaction(
                        home,
                        relative,
                        write,
                        value_max_bytes=SOFTSCHEMA_CELL_MAX_BYTES,
                        inspect_header=_inspect_softschema_header,
                        admit_write=_admit_softschema_write,
                    )
                except _NeedRecordEncoding as needed:
                    encode_missing(needed.missing_paths)
            raise _SoftSchemaCacheIncompatibleError("unable to complete incremental cache save")

        try:
            stats = run_once()
        except Exception as exc:
            if not _is_recoverable_cache_error(exc):
                raise
            LOG.warning(
                "Replacing damaged or incompatible SoftSchema SQLite cache (%s: %s)",
                type(exc).__name__,
                exc,
            )
            pool.replace_database(home, relative, _empty_collection_db)
            encode_missing(tuple(rel for rel in record_summary if rel not in encoded_map))
            stats = run_once()

        CollectionIndex._maybe_maintain_database(
            home,
            relative,
            generation=persisted_generation,
            stats=stats,
        )
        return stats

    @staticmethod
    def _maybe_maintain_database(
        home: Path,
        relative: str,
        *,
        generation: str,
        stats: _SaveStats,
    ) -> None:
        """Run bounded `VACUUM` or `passive_checkpoint` under `DirLock` after bulk churn."""
        from metabrowser.cache.local_sqlite import (
            WAL_FALLBACK_CHECKPOINT_BYTES,
            DirLockTimeoutError,
        )

        pool = _sqlite_pool()
        need_vacuum = (
            stats.vacuumed_gen != generation
            and stats.rows_deleted >= SOFTSCHEMA_VACUUM_DELETE_MIN_ROWS
        )
        if need_vacuum:

            def should_vacuum(db: sqlite3.Connection) -> bool:
                _verify_softschema_schema(db)
                row = db.execute(
                    "SELECT generation, vacuumed_gen FROM meta WHERE id = 1"
                ).fetchone()
                return row is not None and row[0] == generation and row[1] != generation

            def on_vacuumed(db: sqlite3.Connection) -> None:
                db.execute("UPDATE meta SET vacuumed_gen = generation WHERE id = 1")

            with contextlib.suppress(
                DirLockTimeoutError,
                PrivateStorageError,
                OSError,
                sqlite3.Error,
                ValueError,
            ):
                if pool.vacuum(
                    home,
                    relative,
                    value_max_bytes=SOFTSCHEMA_CELL_MAX_BYTES,
                    inspect_header=_inspect_softschema_header,
                    admit_write=_admit_softschema_write,
                    should_vacuum=should_vacuum,
                    on_vacuumed=on_vacuumed,
                ):
                    return

        wal_path = Path(f"{home / relative}-wal")
        wal_large = False
        with contextlib.suppress(OSError):
            wal_large = os.stat(wal_path, follow_symlinks=False).st_size >= (
                WAL_FALLBACK_CHECKPOINT_BYTES
            )
        if wal_large or (
            stats.rows_written + stats.rows_deleted >= SOFTSCHEMA_PASSIVE_CHECKPOINT_MIN_WRITES
        ):
            with contextlib.suppress(
                DirLockTimeoutError,
                PrivateStorageError,
                OSError,
                sqlite3.Error,
                ValueError,
            ):
                pool.passive_checkpoint(
                    home,
                    relative,
                    value_max_bytes=SOFTSCHEMA_CELL_MAX_BYTES,
                    inspect_header=_inspect_softschema_header,
                    admit_write=_admit_softschema_write,
                )


_INDEXES: OrderedDict[tuple[Path, Path, str], CollectionIndex] = OrderedDict()


def index_for(root: Path, served_root: Path, *, scoped_subdir: str = "") -> CollectionIndex:
    resolved_root = root.resolve()
    resolved_served = served_root.resolve()
    evicted: CollectionIndex | None = None
    with _LOCK:
        key = (resolved_served, resolved_root, scoped_subdir)
        index = _INDEXES.get(key)
        if index is None:
            index = CollectionIndex(resolved_root, resolved_served, scoped_subdir=scoped_subdir)
            _INDEXES[key] = index
            if len(_INDEXES) > INDEX_LIMIT:
                _, evicted = _INDEXES.popitem(last=False)
        else:
            _INDEXES.move_to_end(key)
    if evicted is not None:
        evicted.stop()
    return index


def peek_index(root: Path, served_root: Path, *, scoped_subdir: str = "") -> CollectionIndex | None:
    """Return an existing ``CollectionIndex`` without creating or refreshing one."""
    key = (served_root.resolve(), root.resolve(), scoped_subdir)
    with _LOCK:
        return _INDEXES.get(key)


def has_collection(folder: Path) -> bool:
    """O(1) check whether an already-indexed snapshot holds at least one record under *folder*."""
    resolved = folder.resolve()
    with _LOCK:
        indexes = list(_INDEXES.values())
    for index in indexes:
        scope_root = index.root / index.scoped_subdir if index.scoped_subdir else index.root
        if not resolved.is_relative_to(scope_root):
            continue
        with index._lock:
            folders = index._view.record_folders
        if not folders:
            continue
        rel = "" if resolved == index.root else resolved.relative_to(index.root).as_posix()
        if rel in folders:
            return True
    return False


def _reset() -> None:
    with _LOCK:
        indexes = list(_INDEXES.values())
        _INDEXES.clear()
    for index in indexes:
        index.stop()


register_root_callback(_reset)
