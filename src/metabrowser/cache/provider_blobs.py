"""Consumer-agnostic Model 3 (Write-Ahead Blob, Pointer-Last) Tier 2 blob store.

Medium and large provider payloads (``>= 4`` to ``16 KiB``) live as lock-free,
content-addressed private files under ``<blobs_relative>/<sha256[:2]>/<sha256>.json``
paired with pointer/CAS rows in a SQLite WAL ``blob_meta`` table owned by the caller's
database (opened through :data:`~metabrowser.cache.local_sqlite.LOCAL_SQLITE_POOL`).

Three invariants govern every write and read:

1. **Write-ahead blob (lock-free, outside any SQLite transaction).** :func:`stage_blob`
   computes SHA-256 ``h`` of the serialized bytes, writes and ``fsync``\\ s an exclusive
   ``0600`` temporary file under ``blobs/.tmp/<uuid>.tmp``, and publishes it atomically
   into ``blobs/<h[:2]>/<h>.json`` without replacing an existing entry (via
   :func:`~metabrowser.home.rename_without_replacing` on platforms with kernel no-replace
   rename, keeping ``st_nlink == 1`` at every instant, or ``os.link`` + ``os.unlink`` as
   fallback), followed by parent-directory ``fsync``. On ``FileExistsError`` (identical
   content already present), the **ABA dedup guard** opens the verified private target,
   refreshes its ``mtime`` with ``os.utime(fd, None)`` (``futimens`` / ``utimensat``), and
   re-``stat``\\ s the path so deferred garbage collection cannot unlink a resurrected hash
   before step 2 commits.
2. **Pointer-last CAS commit (short SQLite ``BEGIN IMMEDIATE``).** Inside the caller's
   ``BEGIN IMMEDIATE`` transaction, the caller verifies preconditions, checks that the
   staged blob path still names the verified inode (retrying step 1 if a concurrent sweep
   removed it), upserts ``blob_meta`` (plus any paired operational rows in the same
   transaction), and commits.
3. **Post-commit cleanup, orphan GC, and zero-side-effect ``GET``.** After ``COMMIT``, a
   replaced ``blob_sha256`` with zero remaining ``blob_meta`` references whose ``mtime``
   was not bumped by a concurrent dedup resurrection is unlinked best-effort. Explicit
   maintenance/write sweeps (:meth:`ProviderBlobStore.sweep_orphans`) move unreferenced
   blobs and stale ``.tmp/`` files older than :data:`ORPHAN_GRACE_S` through
   ``blobs/.trash/`` and unlink them — never on ``GET``. Reads verify owner-only privacy
   via :func:`~metabrowser.home.read_private_file_bounded` (default ``shared="refuse"``)
   and SHA-256 digest equality, downgrading missing or invalid blobs cleanly to a miss or
   unreadable result with zero disk mutations.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import secrets
import sqlite3
import stat
import time
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal, Protocol

from metabrowser.cache.atomic import sync_directory
from metabrowser.home import (
    PrivateDirectory,
    PrivateFileTooLargeError,
    PrivateStorageError,
    SharedEntryPolicy,
    ensure_private_directory,
    no_replace_rename_available,
    open_private_file,
    private_directory,
    read_private_file_bounded,
    rename_without_replacing,
    require_private_directory_writable,
)

# Relative directory names beneath a source's ``blobs`` root.
BLOBS_DIRECTORY: Final = "blobs"
TMP_SUBDIR: Final = ".tmp"
TRASH_SUBDIR: Final = ".trash"

# Lowercase hex SHA-256 content digest used as every blob's filename stem.
BLOB_SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")
_BUCKET_RE: Final = re.compile(r"^[0-9a-f]{2}$")

# Grace period before sweeping unreferenced blobs or stale ``.tmp/`` files. Set to 10
# minutes so any in-flight Step 1 writer between staging and Step 2 commit — including
# slow retries under contention — finishes well inside the window while abandoned crash
# orphans are still reclaimed promptly on later maintenance/write sweeps.
ORPHAN_GRACE_S: Final = 600.0

# Maximum attempts to stage a blob when concurrent GC unlinks a resurrected hash mid-dedup.
_STAGE_MAX_ATTEMPTS: Final = 4
# Maximum optimistic CAS retries when a staged blob vanishes before Step 2 checks it.
_COMMIT_MAX_ATTEMPTS: Final = 4
# Maximum read retries when a concurrent Step 3 unlinks a replaced blob between reading
# ``blob_meta`` and opening the blob file.
_READ_MAX_ATTEMPTS: Final = 2
# Cap synchronous unlinks performed by one maintenance/write orphan sweep.
GC_MAX_UNLINKS_PER_SWEEP: Final = 256

# Exact ``sqlite_schema`` 4-tuples for ``blob_meta`` and its indexes so every database
# hosting a :class:`ProviderBlobStore` shares one canonical schema definition.
BLOB_META_SCHEMA: Final[tuple[tuple[str, str, str, str | None], ...]] = (
    (
        "table",
        "blob_meta",
        "blob_meta",
        "CREATE TABLE blob_meta("
        "kind TEXT NOT NULL, "
        "entity_key TEXT NOT NULL, "
        "revision TEXT NOT NULL, "
        "blob_sha256 TEXT NOT NULL, "
        "byte_size INTEGER NOT NULL, "
        "reader TEXT NOT NULL, "
        "observed_at TEXT NOT NULL, "
        "meta_json TEXT NOT NULL DEFAULT '{}', "
        "PRIMARY KEY(kind, entity_key))",
    ),
    ("index", "sqlite_autoindex_blob_meta_1", "blob_meta", None),
    ("index", "blob_meta_sha", "blob_meta", "CREATE INDEX blob_meta_sha ON blob_meta(blob_sha256)"),
)


type BlobStamp = tuple[str, str, int]


@dataclass(frozen=True, slots=True)
class BlobMeta:
    """One committed pointer row in ``blob_meta``."""

    kind: str
    entity_key: str
    revision: str
    blob_sha256: str
    byte_size: int
    reader: str
    observed_at: str
    meta_json: str = "{}"

    @property
    def stamp(self) -> BlobStamp:
        """Content- and revision-keyed memo/ETag stamp ``(revision, sha256, byte_size)``."""
        return (self.revision, self.blob_sha256, self.byte_size)


@dataclass(frozen=True, slots=True)
class StagedBlob:
    """Result of Step 1 write-ahead staging for one content-addressed blob."""

    blob_sha256: str
    byte_size: int
    dev: int
    ino: int
    mtime_ns: int
    created_new: bool


@dataclass(frozen=True, slots=True)
class BlobRead:
    """Outcome of a lock-free, zero-side-effect blob read."""

    status: Literal["ok", "missing", "unreadable"]
    meta: BlobMeta | None = None
    data: bytes | None = None


@dataclass(frozen=True, slots=True)
class BlobTxResult[T]:
    """Structured result returned from a Step 2 ``BEGIN IMMEDIATE`` callback."""

    committed: bool
    value: T
    replaced_sha256: str | None = None
    replaced_mtime_ns: int | None = None
    retry_stage: bool = False


class _ReadRunner(Protocol):
    def __call__[T](self, fn: Callable[[sqlite3.Connection], T]) -> T: ...


class _WriteTxRunner(Protocol):
    def __call__[T](self, fn: Callable[[sqlite3.Connection], T]) -> T: ...


def blob_relative_path(blobs_relative: str, blob_sha256: str) -> str:
    """Return ``<blobs_relative>/<h[:2]>/<h>.json`` after validating *blob_sha256*."""
    if not BLOB_SHA256_RE.fullmatch(blob_sha256):
        raise ValueError("invalid blob SHA-256 digest")
    return f"{blobs_relative}/{blob_sha256[:2]}/{blob_sha256}.json"


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]


def _sha256_of_fd(fd: int, max_bytes: int) -> tuple[str, int]:
    hasher = hashlib.sha256()
    total = 0
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise PrivateFileTooLargeError("the file is larger than its reader allows")
        hasher.update(chunk)
    return hasher.hexdigest(), total


def stage_blob(home: Path, blobs_relative: str, data: bytes) -> StagedBlob:
    """Step 1 (lock-free): write and fsync *data* into ``<blobs_relative>/<h[:2]>/<h>.json``.

    Never holds any SQLite transaction or application lock. On ``FileExistsError``
    (content already present), applies the ABA dedup guard: opens the existing verified
    private file, refreshes its ``mtime`` via ``os.utime(fd, None)`` (``futimens``), and
    re-``stat``\\ s the path to confirm the same inode survived concurrent GC (retrying
    the write if unlinked in the meantime).
    """
    digest = hashlib.sha256(data).hexdigest()
    byte_size = len(data)
    tmp_relative = f"{blobs_relative}/{TMP_SUBDIR}"
    bucket_relative = f"{blobs_relative}/{digest[:2]}"
    target_relative = f"{bucket_relative}/{digest}.json"

    parent_relative, _, _ = blobs_relative.rpartition("/")
    ensure_private_directory(home, blobs_relative)
    if parent_relative:
        require_private_directory_writable(home, parent_relative)
    require_private_directory_writable(home, blobs_relative)
    ensure_private_directory(home, tmp_relative)
    bucket_dir = ensure_private_directory(home, bucket_relative)
    target_path = home / target_relative

    use_noreplace_rename = no_replace_rename_available()

    for _ in range(_STAGE_MAX_ATTEMPTS):
        tmp_name = f"{uuid.uuid4().hex}.tmp"
        tmp_rel = f"{tmp_relative}/{tmp_name}"
        tmp_path = home / tmp_rel
        fd = open_private_file(home, tmp_rel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC)
        try:
            _write_all(fd, data)
            os.fsync(fd)
            staged_stat = os.fstat(fd)
        except BaseException:
            os.close(fd)
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)
            raise
        os.close(fd)

        try:
            if use_noreplace_rename:
                rename_without_replacing(tmp_path, target_path)
            else:
                os.link(tmp_path, target_path)
                os.unlink(tmp_path)
        except FileExistsError:
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)
            # ABA dedup guard: verify private regular file, touch mtime via futimens,
            # verify digest, and re-stat to defeat concurrent GC unlink.
            deduped = _guard_existing_blob(home, target_relative, target_path, digest, byte_size)
            if deduped is not None:
                return deduped
            continue
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)
            raise

        sync_directory(bucket_dir)
        return StagedBlob(
            blob_sha256=digest,
            byte_size=byte_size,
            dev=staged_stat.st_dev,
            ino=staged_stat.st_ino,
            mtime_ns=staged_stat.st_mtime_ns,
            created_new=True,
        )

    raise OSError("could not stage content-addressed blob after concurrent removals")


def _guard_existing_blob(
    home: Path,
    target_relative: str,
    target_path: Path,
    digest: str,
    byte_size: int,
) -> StagedBlob | None:
    """Apply the ABA dedup guard to an existing content-addressed target.

    Returns a :class:`StagedBlob` when the existing file is verified, matches *digest*
    and *byte_size*, has a freshly bumped ``mtime``, and is still present at
    *target_path* with the same inode. Returns ``None`` when the caller should retry
    staging (e.g., concurrent GC removed it, or a corrupted disposable blob was cleared).
    Raises :class:`PrivateStorageError` on untrusted entries (symlinks, shared modes,
    foreign ownership, hard links, or foreign ACLs).
    """
    try:
        existing_fd = open_private_file(
            home, target_relative, os.O_RDONLY | os.O_CLOEXEC, shared="refuse"
        )
    except FileNotFoundError:
        return None
    touched_mtime_ns: int | None = None
    corrupt = False
    opened: os.stat_result | None = None
    try:
        opened = os.fstat(existing_fd)
        if opened.st_size != byte_size:
            corrupt = True
        else:
            actual_digest, actual_size = _sha256_of_fd(existing_fd, byte_size)
            corrupt = actual_size != byte_size or actual_digest != digest
        if not corrupt:
            os.utime(existing_fd, None)
            touched_mtime_ns = os.fstat(existing_fd).st_mtime_ns
    except PrivateFileTooLargeError:
        corrupt = True
    finally:
        os.close(existing_fd)

    if opened is None:
        return None
    if corrupt:
        # Disposable content-addressed file whose bytes no longer match its SHA-256 name:
        # remove only if it is still the same regular inode, then retry staging.
        with contextlib.suppress(OSError):
            current = os.stat(target_path, follow_symlinks=False)
            if (current.st_dev, current.st_ino) == (opened.st_dev, opened.st_ino):
                os.unlink(target_path)
        return None

    try:
        after = os.stat(target_path, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(after.st_mode) or (after.st_dev, after.st_ino) != (
        opened.st_dev,
        opened.st_ino,
    ):
        return None
    assert touched_mtime_ns is not None
    return StagedBlob(
        blob_sha256=digest,
        byte_size=byte_size,
        dev=after.st_dev,
        ino=after.st_ino,
        mtime_ns=max(after.st_mtime_ns, touched_mtime_ns),
        created_new=False,
    )


def carry_blobs(
    home: Path, source_relative: str, blobs_relative: str, wanted: Iterable[tuple[str, int]]
) -> set[str]:
    """Copy the blobs *wanted* names from another blob directory into this one. Blocking.

    *wanted* gives each blob's SHA-256 and byte size, and the answer is the digests that
    are in ``<blobs_relative>`` when this returns: each written whole and flushed, and
    its directory flushed, so a pointer to it may be committed. For a provider store
    that is born from another's (:mod:`metabrowser.builtin_plugins.github.provider_seed`).

    A blob is left out when its file in ``<source_relative>`` is missing, is not an
    owner-only regular file with one link, or does not hold the bytes its name and size
    say. Nothing in ``<source_relative>`` is created, changed, or removed, no permission
    there is tightened, and nothing is opened for writing.

    The files are all written first and flushed afterwards: a flush as each is written
    commits the file system's journal once a blob, and flushed together they share a
    commit. Until the flush a crash can leave a file under its final name with other
    bytes, which is why a file found there is verified before it counts
    (:func:`_guard_existing_blob`) and why a pointer is committed only after this
    returns. Each directory is verified once for its entries, not once a blob.
    """

    by_bucket: dict[str, dict[str, int]] = {}
    for digest, byte_size in wanted:
        if BLOB_SHA256_RE.fullmatch(digest) and byte_size >= 0:
            by_bucket.setdefault(digest[:2], {}).setdefault(digest, byte_size)
    if not by_bucket:
        return set()
    parent_relative, _, _ = blobs_relative.rpartition("/")
    ensure_private_directory(home, blobs_relative)
    if parent_relative:
        require_private_directory_writable(home, parent_relative)
    require_private_directory_writable(home, blobs_relative)
    tmp_relative = f"{blobs_relative}/{TMP_SUBDIR}"
    ensure_private_directory(home, tmp_relative)
    use_noreplace_rename = no_replace_rename_available()

    placed: dict[str, list[str]] = {}
    for bucket, entries in sorted(by_bucket.items()):
        bucket_relative = f"{blobs_relative}/{bucket}"
        with contextlib.ExitStack() as held:
            try:
                source = held.enter_context(
                    private_directory(home, f"{source_relative}/{bucket}", shared="refuse")
                )
            except (OSError, PrivateStorageError):
                continue
            staging = held.enter_context(private_directory(home, tmp_relative))
            for digest, byte_size in entries.items():
                data = _read_blob_entry(source, digest, byte_size)
                if data is None:
                    continue
                if bucket not in placed:
                    ensure_private_directory(home, bucket_relative)
                    placed[bucket] = []
                tmp_name = f"{uuid.uuid4().hex}.tmp"
                tmp_path = home / tmp_relative / tmp_name
                target_relative = f"{bucket_relative}/{digest}.json"
                fd = staging.open(tmp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC)
                try:
                    try:
                        _write_all(fd, data)
                    finally:
                        os.close(fd)
                    if use_noreplace_rename:
                        rename_without_replacing(tmp_path, home / target_relative)
                    else:
                        os.link(tmp_path, home / target_relative)
                        os.unlink(tmp_path)
                except FileExistsError:
                    with contextlib.suppress(OSError):
                        os.unlink(tmp_path)
                    # A file is there under this name: it counts only with these bytes.
                    found = _guard_existing_blob(
                        home, target_relative, home / target_relative, digest, byte_size
                    )
                    if found is None:
                        continue
                except BaseException:
                    with contextlib.suppress(OSError):
                        os.unlink(tmp_path)
                    raise
                placed[bucket].append(digest)

    arrived: set[str] = set()
    for bucket, digests in placed.items():
        if not digests:
            continue
        bucket_relative = f"{blobs_relative}/{bucket}"
        with private_directory(home, bucket_relative) as kept:
            for digest in digests:
                try:
                    fd = kept.open(f"{digest}.json", os.O_RDONLY | os.O_CLOEXEC)
                except FileNotFoundError:
                    continue
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
                arrived.add(digest)
        sync_directory(home / bucket_relative)
    sync_directory(home / blobs_relative)
    return arrived


def _read_blob_entry(source: PrivateDirectory, digest: str, byte_size: int) -> bytes | None:
    """The bytes of the blob *digest* in *source*, or ``None`` unless they are exactly it."""

    try:
        fd = source.open(f"{digest}.json", os.O_RDONLY | os.O_CLOEXEC)
    except (OSError, PrivateStorageError):
        return None
    try:
        if os.fstat(fd).st_size != byte_size:
            return None
        chunks: list[bytes] = []
        remaining = byte_size + 1
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 1 << 20))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    except OSError:
        return None
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if len(data) != byte_size or hashlib.sha256(data).hexdigest() != digest:
        return None
    return data


def blob_still_staged(home: Path, blobs_relative: str, staged: StagedBlob) -> bool:
    """Fast FD-free verification that *staged* is still present before Step 2 commits."""
    try:
        info = os.stat(
            home / blob_relative_path(blobs_relative, staged.blob_sha256), follow_symlinks=False
        )
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and (info.st_dev, info.st_ino) == (staged.dev, staged.ino)


def stat_blob_mtime_ns(home: Path, blobs_relative: str, blob_sha256: str) -> int | None:
    """Read *blob_sha256*'s current ``st_mtime_ns`` without opening a descriptor."""
    if not BLOB_SHA256_RE.fullmatch(blob_sha256):
        return None
    try:
        info = os.stat(
            home / blob_relative_path(blobs_relative, blob_sha256), follow_symlinks=False
        )
    except OSError:
        return None
    return info.st_mtime_ns if stat.S_ISREG(info.st_mode) else None


# ── SQLite ``blob_meta`` row helpers (run inside caller's transaction) ──────────


def _row_to_meta(row: tuple[object, ...]) -> BlobMeta | None:
    kind, entity_key, revision, blob_sha256, byte_size, reader, observed_at, meta_json = row
    if (
        not isinstance(kind, str)
        or not isinstance(entity_key, str)
        or not isinstance(revision, str)
        or not isinstance(blob_sha256, str)
        or not BLOB_SHA256_RE.fullmatch(blob_sha256)
        or type(byte_size) is not int
        or byte_size < 0
        or not isinstance(reader, str)
        or not isinstance(observed_at, str)
        or not isinstance(meta_json, str)
    ):
        return None
    return BlobMeta(
        kind=kind,
        entity_key=entity_key,
        revision=revision,
        blob_sha256=blob_sha256,
        byte_size=byte_size,
        reader=reader,
        observed_at=observed_at,
        meta_json=meta_json,
    )


def select_blob_meta(db: sqlite3.Connection, kind: str, entity_key: str) -> BlobMeta | None:
    """Read one ``blob_meta`` row inside an open transaction."""
    row = db.execute(
        "SELECT kind, entity_key, revision, blob_sha256, byte_size, reader, observed_at, meta_json "
        "FROM blob_meta WHERE kind = ? AND entity_key = ?",
        (kind, entity_key),
    ).fetchone()
    return None if row is None else _row_to_meta(row)


def select_blob_metas(
    db: sqlite3.Connection, kind: str, entity_keys: Sequence[str]
) -> dict[str, BlobMeta]:
    """Read a bounded batch of ``blob_meta`` rows for *kind* inside an open transaction."""
    if not entity_keys:
        return {}
    placeholders = ",".join("?" for _ in entity_keys)
    found: dict[str, BlobMeta] = {}
    for row in db.execute(
        "SELECT kind, entity_key, revision, blob_sha256, byte_size, reader, observed_at, meta_json "
        f"FROM blob_meta WHERE kind = ? AND entity_key IN ({placeholders})",
        (kind, *entity_keys),
    ):
        meta = _row_to_meta(row)
        if meta is not None:
            found[meta.entity_key] = meta
    return found


def upsert_blob_meta(db: sqlite3.Connection, meta: BlobMeta) -> str | None:
    """Upsert *meta* inside an open ``BEGIN IMMEDIATE`` transaction; return replaced sha256."""
    if not BLOB_SHA256_RE.fullmatch(meta.blob_sha256):
        raise ValueError("invalid blob SHA-256 digest")
    previous = db.execute(
        "SELECT blob_sha256 FROM blob_meta WHERE kind = ? AND entity_key = ?",
        (meta.kind, meta.entity_key),
    ).fetchone()
    old_sha = previous[0] if previous is not None and isinstance(previous[0], str) else None
    db.execute(
        "INSERT INTO blob_meta("
        "kind, entity_key, revision, blob_sha256, byte_size, reader, observed_at, meta_json"
        ") VALUES(?,?,?,?,?,?,?,?) "
        "ON CONFLICT(kind, entity_key) DO UPDATE SET "
        "revision=excluded.revision, "
        "blob_sha256=excluded.blob_sha256, "
        "byte_size=excluded.byte_size, "
        "reader=excluded.reader, "
        "observed_at=excluded.observed_at, "
        "meta_json=excluded.meta_json",
        (
            meta.kind,
            meta.entity_key,
            meta.revision,
            meta.blob_sha256,
            meta.byte_size,
            meta.reader,
            meta.observed_at,
            meta.meta_json,
        ),
    )
    return old_sha if old_sha != meta.blob_sha256 else None


def blob_is_referenced(db: sqlite3.Connection, blob_sha256: str) -> bool:
    """Whether any ``blob_meta`` row currently points to *blob_sha256*."""
    row = db.execute(
        "SELECT 1 FROM blob_meta WHERE blob_sha256 = ? LIMIT 1", (blob_sha256,)
    ).fetchone()
    return row is not None


def all_referenced_blobs(db: sqlite3.Connection) -> set[str]:
    """Every ``blob_sha256`` currently referenced by ``blob_meta``."""
    return {
        sha
        for (sha,) in db.execute("SELECT DISTINCT blob_sha256 FROM blob_meta").fetchall()
        if isinstance(sha, str) and BLOB_SHA256_RE.fullmatch(sha)
    }


# ── Step 3 cleanup & orphan GC (write / maintenance paths only; NEVER GET) ─────


def unlink_unreferenced_blob_best_effort(
    home: Path,
    blobs_relative: str,
    blob_sha256: str,
    *,
    expected_mtime_ns: int | None,
    is_referenced: Callable[[str], bool],
) -> bool:
    """Step 3 post-commit unlink of a replaced blob if still unreferenced and untouched.

    If a concurrent writer resurrected *blob_sha256* via the Step 1 ABA ``utimensat``
    guard, either *is_referenced* returns ``True`` or ``st_mtime_ns`` advanced past
    *expected_mtime_ns*; in both cases the file is left intact for deferred GC.
    """
    if not BLOB_SHA256_RE.fullmatch(blob_sha256):
        return False
    try:
        if is_referenced(blob_sha256):
            return False
    except (OSError, PrivateStorageError, sqlite3.Error, ValueError):
        return False
    target = home / blob_relative_path(blobs_relative, blob_sha256)
    try:
        info = os.stat(target, follow_symlinks=False)
    except OSError:
        return False
    if not stat.S_ISREG(info.st_mode):
        return False
    if expected_mtime_ns is not None and info.st_mtime_ns != expected_mtime_ns:
        # Another writer touched mtime via ABA dedup guard; leave for grace-period GC.
        return False
    with contextlib.suppress(OSError):
        os.unlink(target)
        return True
    return False


def sweep_orphan_blobs(
    home: Path,
    blobs_relative: str,
    *,
    referenced_blobs: Callable[[], set[str]],
    grace_s: float = ORPHAN_GRACE_S,
    now_s: float | None = None,
    max_unlinks: int = GC_MAX_UNLINKS_PER_SWEEP,
) -> int:
    """Remove unreferenced blobs and stale ``.tmp/`` files older than *grace_s*.

    Runs only on explicit maintenance/write paths — never on ``GET``. Unreferenced blobs
    past *grace_s* are moved into ``blobs/.trash/`` before unlinking, and any leftover
    entry in ``blobs/.trash/`` is removed. Re-checks ``st_mtime`` right before moving to
    ``.trash/`` so a concurrent Step 1 ABA ``utimensat`` resurrection is spared.
    """
    blobs_dir = home / blobs_relative
    try:
        if not stat.S_ISDIR(os.lstat(blobs_dir).st_mode):
            return 0
    except OSError:
        return 0

    try:
        referenced = referenced_blobs()
    except (OSError, PrivateStorageError, sqlite3.Error, ValueError):
        return 0

    now = time.time() if now_s is None else now_s
    removed = 0

    # 1. Sweep any leftover entries already moved into blobs/.trash/.
    trash_relative = f"{blobs_relative}/{TRASH_SUBDIR}"
    trash_dir = home / trash_relative
    try:
        if stat.S_ISDIR(os.lstat(trash_dir).st_mode):
            with os.scandir(trash_dir) as entries:
                for entry in entries:
                    if removed >= max_unlinks:
                        return removed
                    if entry.is_file(follow_symlinks=False):
                        with contextlib.suppress(OSError):
                            os.unlink(entry.path)
                            removed += 1
    except OSError:
        pass

    # 2. Sweep stale temporary files under blobs/.tmp/.
    tmp_dir = blobs_dir / TMP_SUBDIR
    try:
        if stat.S_ISDIR(os.lstat(tmp_dir).st_mode):
            with os.scandir(tmp_dir) as entries:
                for entry in entries:
                    if removed >= max_unlinks:
                        return removed
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    try:
                        age = now - entry.stat(follow_symlinks=False).st_mtime
                    except OSError:
                        continue
                    if age >= grace_s:
                        with contextlib.suppress(OSError):
                            os.unlink(entry.path)
                            removed += 1
    except OSError:
        pass

    # 3. Sweep unreferenced blobs past grace_s across 256-bucket subdirectories.
    trash_ready = False
    try:
        with os.scandir(blobs_dir) as buckets:
            bucket_entries = [
                entry
                for entry in buckets
                if entry.is_dir(follow_symlinks=False) and _BUCKET_RE.fullmatch(entry.name)
            ]
    except OSError:
        return removed

    for bucket in bucket_entries:
        if removed >= max_unlinks:
            break
        try:
            with os.scandir(bucket.path) as files:
                candidates = list(files)
        except OSError:
            continue
        for entry in candidates:
            if removed >= max_unlinks:
                break
            if not entry.is_file(follow_symlinks=False) or not entry.name.endswith(".json"):
                continue
            stem = entry.name.removesuffix(".json")
            if not BLOB_SHA256_RE.fullmatch(stem) or stem[:2] != bucket.name:
                continue
            if stem in referenced:
                continue
            try:
                info = os.stat(entry.path, follow_symlinks=False)
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode) or (now - info.st_mtime) < grace_s:
                continue
            # Re-verify current referenced set and mtime immediately before moving aside.
            try:
                if stem in referenced_blobs():
                    referenced.add(stem)
                    continue
                again = os.stat(entry.path, follow_symlinks=False)
            except (OSError, PrivateStorageError, sqlite3.Error, ValueError):
                continue
            if (again.st_dev, again.st_ino) != (info.st_dev, info.st_ino):
                continue
            if (now - again.st_mtime) < grace_s:
                continue
            if not trash_ready:
                try:
                    ensure_private_directory(home, trash_relative)
                    trash_ready = True
                except (OSError, PrivateStorageError):
                    return removed
            staged_trash = trash_dir / f"{stem}.{secrets.token_hex(6)}"
            try:
                os.rename(entry.path, staged_trash)
            except OSError:
                continue
            with contextlib.suppress(OSError):
                os.unlink(staged_trash)
            removed += 1

    return removed


# ── Lock-free, zero-side-effect GET read path ──────────────────────────────────


def read_blob_by_meta(
    home: Path,
    blobs_relative: str,
    read_meta: Callable[[], BlobMeta | None],
    *,
    max_bytes: int,
    shared: SharedEntryPolicy = "refuse",
    initial_meta: BlobMeta | None = None,
) -> BlobRead:
    """Read and SHA-256-verify a blob using *read_meta* with zero disk side effects.

    When *initial_meta* is supplied (e.g. from a batched ``SELECT`` across many entities),
    attempt 0 reads the blob directly without re-querying SQLite, falling back to
    *read_meta* only if a concurrent Step 3 unlinked the replaced blob.

    If a concurrent Step 3 unlinks a replaced blob between reading ``blob_meta`` and
    opening the file, retries once if ``blob_meta`` now points to a newer digest.
    A missing ``blob_meta`` row or permanently missing blob downgrades cleanly to
    ``BlobRead("missing")``; a privacy refusal, size overrun, or digest mismatch
    returns ``BlobRead("unreadable", meta=...)``.
    """
    for attempt in range(_READ_MAX_ATTEMPTS):
        if attempt == 0 and initial_meta is not None:
            meta: BlobMeta | None = initial_meta
        else:
            try:
                meta = read_meta()
            except FileNotFoundError:
                return BlobRead("missing")
            except (PrivateStorageError, OSError, sqlite3.Error, ValueError):
                return BlobRead("unreadable")
        if meta is None:
            return BlobRead("missing")
        if meta.byte_size > max_bytes or not BLOB_SHA256_RE.fullmatch(meta.blob_sha256):
            return BlobRead("unreadable", meta=meta)
        relative = blob_relative_path(blobs_relative, meta.blob_sha256)
        try:
            data = read_private_file_bounded(home, relative, max_bytes=max_bytes, shared=shared)
        except FileNotFoundError:
            if attempt + 1 < _READ_MAX_ATTEMPTS:
                try:
                    latest = read_meta()
                except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
                    latest = None
                if latest is not None and latest.blob_sha256 != meta.blob_sha256:
                    continue
            return BlobRead("missing", meta=meta)
        except (PrivateFileTooLargeError, PrivateStorageError, OSError):
            return BlobRead("unreadable", meta=meta)
        if len(data) != meta.byte_size or hashlib.sha256(data).hexdigest() != meta.blob_sha256:
            return BlobRead("unreadable", meta=meta)
        return BlobRead("ok", meta=meta, data=data)
    return BlobRead("missing")


class ProviderBlobStore:
    """Reusable Model 3 Tier 2 blob store paired with a WAL SQLite ``blob_meta`` table.

    *run_read* executes a read-only SQLite callback (typically through
    :data:`~metabrowser.cache.local_sqlite.LOCAL_SQLITE_POOL` with schema admission), and
    *run_write_tx* executes a ``BEGIN IMMEDIATE`` write transaction callback.
    """

    __slots__ = ("_blobs_relative", "_home", "_run_read", "_run_write_tx")

    def __init__(
        self,
        home: Path,
        blobs_relative: str,
        *,
        run_read: _ReadRunner,
        run_write_tx: _WriteTxRunner,
    ) -> None:
        self._home = home
        self._blobs_relative = blobs_relative
        self._run_read = run_read
        self._run_write_tx = run_write_tx

    @property
    def home(self) -> Path:
        return self._home

    @property
    def blobs_relative(self) -> str:
        return self._blobs_relative

    def stage(self, data: bytes) -> StagedBlob:
        """Step 1: lock-free write-ahead blob staging with ABA dedup guard."""
        return stage_blob(self._home, self._blobs_relative, data)

    def read_meta_strict(self, kind: str, entity_key: str) -> BlobMeta | None:
        """Read one ``blob_meta`` row, letting missing/storage/SQLite errors propagate."""
        return self._run_read(lambda db: select_blob_meta(db, kind, entity_key))

    def read_meta(self, kind: str, entity_key: str) -> BlobMeta | None:
        """Read one ``blob_meta`` pointer row with zero disk side effects."""
        try:
            return self.read_meta_strict(kind, entity_key)
        except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
            return None

    def read_metas(self, kind: str, entity_keys: Sequence[str]) -> dict[str, BlobMeta]:
        """Read a batch of ``blob_meta`` pointer rows in one read transaction."""
        if not entity_keys:
            return {}
        try:
            return self._run_read(lambda db: select_blob_metas(db, kind, entity_keys))
        except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
            return {}

    def _blob_file_verified(self, meta: BlobMeta) -> bool:
        """FD-free check that *meta*'s blob file still exists as an owner-private regular file."""
        if not BLOB_SHA256_RE.fullmatch(meta.blob_sha256):
            return False
        target = self._home / blob_relative_path(self._blobs_relative, meta.blob_sha256)
        try:
            info = os.lstat(target)
        except OSError:
            return False
        if not stat.S_ISREG(info.st_mode):
            return False
        if info.st_size != meta.byte_size or info.st_nlink != 1:
            return False
        return not (
            os.name == "posix" and (info.st_uid != os.geteuid() or (info.st_mode & 0o077) != 0)
        )

    def read_stamp(self, kind: str, entity_key: str) -> BlobStamp | None:
        """Return ``meta.stamp`` only if both ``blob_meta`` and its private blob file hold."""
        meta = self.read_meta(kind, entity_key)
        if meta is None or not self._blob_file_verified(meta):
            return None
        return meta.stamp

    def read_stamps(self, kind: str, entity_keys: Sequence[str]) -> dict[str, BlobStamp]:
        """Return verified ``BlobStamp`` values for *entity_keys* in one SQLite read."""
        metas = self.read_metas(kind, entity_keys)
        return {key: meta.stamp for key, meta in metas.items() if self._blob_file_verified(meta)}

    def read_bytes(
        self,
        kind: str,
        entity_key: str,
        *,
        max_bytes: int,
        shared: SharedEntryPolicy = "refuse",
        initial_meta: BlobMeta | None = None,
    ) -> BlobRead:
        """Read and SHA-256-verify one blob with zero filesystem side effects."""
        return read_blob_by_meta(
            self._home,
            self._blobs_relative,
            lambda: self.read_meta_strict(kind, entity_key),
            max_bytes=max_bytes,
            shared=shared,
            initial_meta=initial_meta,
        )

    def _is_referenced(self, blob_sha256: str) -> bool:
        try:
            return self._run_read(lambda db: blob_is_referenced(db, blob_sha256))
        except FileNotFoundError:
            return False

    def commit[T](
        self,
        data: bytes,
        tx_fn: Callable[[sqlite3.Connection, StagedBlob], BlobTxResult[T]],
    ) -> tuple[StagedBlob, BlobTxResult[T]]:
        """Execute Model 3 Steps 1 -> 2 -> 3 for a single payload with custom Step 2 logic.

        *tx_fn* runs inside ``BEGIN IMMEDIATE`` and may inspect/update additional tables
        (such as ``pull_ops`` or ``pull_status``) atomically alongside ``blob_meta``.
        Before invoking *tx_fn*, verifies :func:`blob_still_staged`; if a concurrent sweep
        removed the staged blob before Step 2 started, automatically retries Step 1.
        """
        for _ in range(_COMMIT_MAX_ATTEMPTS):
            staged = self.stage(data)

            def apply(
                db: sqlite3.Connection, current_staged: StagedBlob = staged
            ) -> BlobTxResult[Any]:
                if not blob_still_staged(self._home, self._blobs_relative, current_staged):
                    return BlobTxResult(committed=False, value=None, retry_stage=True)
                return tx_fn(db, current_staged)

            outcome: BlobTxResult[T] = self._run_write_tx(apply)
            if outcome.retry_stage:
                continue
            if outcome.committed:
                if (
                    outcome.replaced_sha256 is not None
                    and outcome.replaced_sha256 != staged.blob_sha256
                ):
                    unlink_unreferenced_blob_best_effort(
                        self._home,
                        self._blobs_relative,
                        outcome.replaced_sha256,
                        expected_mtime_ns=outcome.replaced_mtime_ns,
                        is_referenced=self._is_referenced,
                    )
            elif staged.created_new:
                unlink_unreferenced_blob_best_effort(
                    self._home,
                    self._blobs_relative,
                    staged.blob_sha256,
                    expected_mtime_ns=staged.mtime_ns,
                    is_referenced=self._is_referenced,
                )
            return staged, outcome
        raise OSError("could not commit staged blob after concurrent sweeps")

    def put(
        self,
        kind: str,
        entity_key: str,
        data: bytes,
        *,
        revision: str,
        reader: str,
        observed_at: str,
        meta_json: str = "{}",
        precondition: Callable[[sqlite3.Connection, BlobMeta | None], bool] | None = None,
    ) -> tuple[bool, BlobMeta | None]:
        """Stage *data*, commit ``blob_meta`` if *precondition* passes, and unlink replaced blob."""

        def tx(db: sqlite3.Connection, staged: StagedBlob) -> BlobTxResult[BlobMeta | None]:
            current = select_blob_meta(db, kind, entity_key)
            if precondition is not None and not precondition(db, current):
                return BlobTxResult(committed=False, value=current)
            old_mtime = (
                stat_blob_mtime_ns(self._home, self._blobs_relative, current.blob_sha256)
                if current is not None and current.blob_sha256 != staged.blob_sha256
                else None
            )
            new_meta = BlobMeta(
                kind=kind,
                entity_key=entity_key,
                revision=revision,
                blob_sha256=staged.blob_sha256,
                byte_size=staged.byte_size,
                reader=reader,
                observed_at=observed_at,
                meta_json=meta_json,
            )
            replaced_sha = upsert_blob_meta(db, new_meta)
            return BlobTxResult(
                committed=True,
                value=new_meta,
                replaced_sha256=replaced_sha,
                replaced_mtime_ns=old_mtime,
            )

        _, result = self.commit(data, tx)
        return result.committed, result.value

    def sweep_orphans(
        self,
        *,
        grace_s: float = ORPHAN_GRACE_S,
        now_s: float | None = None,
        max_unlinks: int = GC_MAX_UNLINKS_PER_SWEEP,
    ) -> int:
        """Sweep unreferenced blobs and stale ``.tmp/`` files older than *grace_s*."""
        return sweep_orphan_blobs(
            self._home,
            self._blobs_relative,
            referenced_blobs=lambda: self._run_read(all_referenced_blobs),
            grace_s=grace_s,
            now_s=now_s,
            max_unlinks=max_unlinks,
        )


__all__ = [
    "BLOBS_DIRECTORY",
    "BLOB_META_SCHEMA",
    "BLOB_SHA256_RE",
    "GC_MAX_UNLINKS_PER_SWEEP",
    "ORPHAN_GRACE_S",
    "TMP_SUBDIR",
    "TRASH_SUBDIR",
    "BlobMeta",
    "BlobRead",
    "BlobStamp",
    "BlobTxResult",
    "ProviderBlobStore",
    "StagedBlob",
    "all_referenced_blobs",
    "blob_is_referenced",
    "blob_relative_path",
    "blob_still_staged",
    "carry_blobs",
    "read_blob_by_meta",
    "select_blob_meta",
    "select_blob_metas",
    "stage_blob",
    "stat_blob_mtime_ns",
    "sweep_orphan_blobs",
    "unlink_unreferenced_blob_best_effort",
    "upsert_blob_meta",
]
