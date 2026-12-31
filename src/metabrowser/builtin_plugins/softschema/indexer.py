"""A folder's published collection snapshot. Reads and refreshes run in a worker."""

from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import stat
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from dataclasses import field as dc_field
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Final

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
    is_data_filename,
    is_schema_filename,
    make_collection_ignore_filter,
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
    )

    from metabrowser.cache.local_sqlite import LocalSqlitePool

LOG = logging.getLogger(__name__)
_FORMAT: Final = "softschema-collection-v3"
_REFRESH_SECONDS = 3.0
INDEX_LIMIT = 4
# Leave time for the CLI's 30-second request deadline to return the index state.
INDEX_WAIT_SECONDS = 20.0
# Bounded SQLite value limit for one serialized CollectionScan JSON snapshot.
_SNAPSHOT_VALUE_MAX_BYTES: Final = 16 * 1024 * 1024
# Bound cumulative pre-reads during explicit schema discovery before `max_total_bytes`
# applies, and cache small prefetched files (up to 4 MiB) so `read_file` never re-opens
# files already read during discovery.
_DISCOVERY_READ_MAX_BYTES: Final = 16 * 1024 * 1024
_PREFETCH_TOTAL_MAX_BYTES: Final = 4 * 1024 * 1024
_DEFAULT_MAX_ENTRIES: Final = 50_000
_SNAPSHOT_SCHEMA: Final = (
    "CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY, contents TEXT, generation TEXT)"
)
_ARTIFACT_SUFFIX_TUPLE: Final = (".md", ".yaml", ".yml", ".json")
_SCHEMA_FOLDERS: Final = ("_schemas", "schemas")
COLLECTION_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="softschema-collection")
_LOCK = threading.Lock()


def _sqlite_pool() -> LocalSqlitePool:
    """Import ``LOCAL_SQLITE_POOL`` lazily so local folder browsing loads no cache modules."""
    from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL

    return LOCAL_SQLITE_POOL


def _database_location(path: Path) -> tuple[Path, str]:
    """Split a plugin cache database *path* into ``(home, relative_path)`` for ``home.py``."""
    if path.parent.name == "softschema" and path.parent.parent.name == "plugins":
        return path.parents[2], f"plugins/softschema/{path.name}"
    return path.parent, path.name


def _empty_snapshot_db() -> bytes:
    with sqlite3.connect(":memory:") as db:
        db.execute(_SNAPSHOT_SCHEMA)
        return db.serialize()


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


def _read_prefix(path: Path, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        return stream.read(limit)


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
        focus_prefix: str = "",
        scoped_subdir: str = "",
        previous: CollectionScan | None = None,
    ) -> None:
        self.root = root
        self.served_root = served_root
        self.ignore = ignore
        self.ignore_id = ignore_id
        self.stop = stop
        self.on_check = on_check
        self.focus_prefix = focus_prefix
        self.scoped_subdir = scoped_subdir
        self.statuses: dict[str, os.stat_result] = {}
        self._prefetched: dict[str, tuple[tuple[int, ...], bytes]] = {}
        self._prefetched_bytes = 0
        self._prior_stamps: dict[str, str] = {}
        self._prior_schema_refs: dict[str, str] = {}
        if previous is not None:
            known = getattr(previous, "_known_stamps", None)
            if isinstance(known, dict):
                self._prior_stamps = dict(known)
            for rec in previous.records:
                if rec.metadata is not None and rec.metadata.schema_ref:
                    self._prior_schema_refs[rec.path] = rec.metadata.schema_ref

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

    def _discover_explicit_schemas(
        self,
        files_by_path: dict[str, os.stat_result],
        *,
        max_entries: int,
        include_visible_pointers: bool,
        has_hidden_dirs: bool,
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
                try:
                    # Cache full bytes for small files read during discovery so `read_file`
                    # skips a redundant open/read immediately afterward.
                    if (
                        status.st_size <= SNIFF_BYTES
                        and self._prefetched_bytes + status.st_size <= _PREFETCH_TOTAL_MAX_BYTES
                    ):
                        prefix = _read_verified(path, status, SNIFF_BYTES)
                        self._prefetched[rel] = (_stat_fingerprint(status), prefix)
                        self._prefetched_bytes += len(prefix)
                    else:
                        prefix = _read_prefix(path, SNIFF_BYTES)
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
                    if len(prefix) < SNIFF_BYTES or status.st_size <= SNIFF_BYTES:
                        raw = prefix
                    else:
                        if (
                            status.st_size <= POINTER_BYTES
                            and self._prefetched_bytes + status.st_size <= _PREFETCH_TOTAL_MAX_BYTES
                        ):
                            raw = _read_verified(path, status, POINTER_BYTES)
                            self._prefetched[rel] = (_stat_fingerprint(status), raw)
                            self._prefetched_bytes += len(raw)
                        else:
                            raw = _read_prefix(path, POINTER_BYTES + 1)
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
                        if entry.is_symlink():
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
                                files_by_path[relative] = entry.stat(follow_symlinks=False)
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
            )

        self.statuses = files_by_path
        ordered = tuple(
            CollectionFile(rel, _stamp_text(status), status.st_size)
            for rel, status in sorted(files_by_path.items())
        )
        return CollectionListing(ordered, complete and not problems, tuple(problems))

    def read_file(self, file: CollectionFile, *, max_bytes: int) -> bytes | None:
        if self.stop.is_set():
            return None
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
        self._database_path: Path | None = None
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
                is_cold = self._view.snapshot is None or self._view.provisional or self._view.failed
                if is_cold:
                    self._view = replace(self._view, indexing=True, failed=False)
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
            return replace(self._view, paths_checked=self._paths_checked)

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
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

    def _refresh(self, *, focus_prefix: str = "") -> None:
        from softschema.collection import scan_collection_reader

        with self._lock:
            prior = self._view
        try:
            if self.scoped_subdir:
                ignore, base_ignore_id = make_collection_ignore_filter(
                    self.root / self.scoped_subdir, self.served_root
                )
                ignore_id = f"{base_ignore_id}:{self.scoped_subdir}"
                focus_prefix = ""
            else:
                ignore, ignore_id = make_collection_ignore_filter(self.root, self.served_root)
            database = self._database(ignore_id)
            old_database: Path | None = None
            with self._lock:
                if database != self._database_path:
                    old_database = self._database_path
                    self._database_path = database
            if old_database is not None:
                self._close_database(old_database)
            previous = prior.snapshot if not prior.provisional else None
            generation = prior.generation if not prior.provisional else "indexing"
            if previous is None and database is not None:
                saved = self._load(database)
                if saved is not None:
                    previous, generation = saved
                    folders, by_path = _snapshot_indices(previous)
                    with self._lock:
                        self._view = CollectionVersion(
                            previous,
                            generation,
                            indexing=True,
                            cache_available=True,
                            ignore_scope=ignore_id,
                            provisional=False,
                            record_folders=folders,
                            records_by_path=by_path,
                        )

            # Focused-folder-first cold publication: when no full snapshot is cached yet
            # and the reader opened a subfolder inside the collection root, publish the
            # opened subfolder's records immediately with `indexing=True` before running
            # the full collection scan in the same worker pass (reusing focused scan files).
            focused_snapshot: CollectionScan | None = None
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
                    focus_prefix=focus_prefix,
                )
                focused_snapshot = scan_collection_reader(focused_reader)
                if not self._stop.is_set() and focused_snapshot.records:
                    known_stamps = getattr(focused_snapshot, "_known_stamps", {})
                    stamp_digest = "\n".join(
                        f"{rel}:{stamp}" for rel, stamp in sorted(known_stamps.items())
                    )
                    provisional_gen = (
                        "p-" + hashlib.sha256(stamp_digest.encode("utf-8")).hexdigest()[:22]
                    )
                    folders, by_path = _snapshot_indices(focused_snapshot)
                    with self._lock:
                        self._view = CollectionVersion(
                            focused_snapshot,
                            provisional_gen,
                            indexing=True,
                            cache_available=database is not None,
                            ignore_scope=ignore_id,
                            provisional=True,
                            record_folders=folders,
                            records_by_path=by_path,
                        )

            if self._stop.is_set():
                return

            scan_seed = focused_snapshot if focused_snapshot is not None else previous
            full_reader = _LocalReader(
                self.root,
                self.served_root,
                ignore=ignore,
                ignore_id=ignore_id,
                stop=self._stop,
                on_check=self._on_check,
                scoped_subdir=self.scoped_subdir,
                previous=scan_seed,
            )

            # Warm no-op fast path: walk directory entries once and compare stat stamps
            # directly against `previous._known_stamps` to skip `scan_collection_reader()`
            # and its full-collection `copy.deepcopy()` whenever nothing changed on disk.
            snapshot: CollectionScan | None = None
            changed = False
            if (
                previous is not None
                and focused_snapshot is None
                and previous.complete
                and not previous.problems
                and generation != "indexing"
            ):
                prior_scope = getattr(previous, "_scope", None)
                known_stamps = getattr(previous, "_known_stamps", None)
                if (
                    isinstance(prior_scope, tuple)
                    and len(prior_scope) >= 1
                    and prior_scope[0] == full_reader.identity
                    and isinstance(known_stamps, dict)
                ):
                    listing = full_reader.list_files(max_entries=_DEFAULT_MAX_ENTRIES)
                    if self._stop.is_set():
                        return
                    if (
                        listing.complete
                        and not listing.problems
                        and len(listing.files) == len(known_stamps)
                        and all(
                            known_stamps.get(item.path) == item.fingerprint
                            for item in listing.files
                        )
                    ):
                        snapshot = previous
                        changed = False
                    else:
                        snapshot = scan_collection_reader(
                            _PrelistedReader(full_reader, listing), previous=previous
                        )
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
                snapshot = scan_collection_reader(full_reader, previous=scan_seed)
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
            if changed or generation == "indexing":
                raw = snapshot.snapshot_json()
                generation = hashlib.sha256(raw.encode()).hexdigest()[:24]
                if database is not None:
                    try:
                        self._save(database, raw, generation)
                    except (sqlite3.Error, PrivateStorageError, OSError):
                        database = None
            folders, by_path = (
                (prior.record_folders, dict(prior.records_by_path))
                if snapshot is previous and prior.record_folders
                else _snapshot_indices(snapshot)
            )
            with self._lock:
                self._view = CollectionVersion(
                    snapshot,
                    generation,
                    indexing=False,
                    cache_available=database is not None,
                    ignore_scope=ignore_id,
                    provisional=False,
                    record_folders=folders,
                    records_by_path=by_path,
                )
        except Exception:
            LOG.exception("SoftSchema collection refresh failed")
            with self._lock:
                self._view = replace(self._view, indexing=False, failed=True)
        finally:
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
    def _load(path: Path) -> tuple[CollectionScan, str] | None:
        from softschema.collection import CollectionScan

        home, relative = _database_location(path)

        def query(db: sqlite3.Connection) -> tuple[object, object] | None:
            db.execute("BEGIN")
            row = db.execute("SELECT contents, generation FROM snapshot WHERE id = 1").fetchone()
            return (row[0], row[1]) if row is not None else None

        try:
            found = _sqlite_pool().read(
                home,
                relative,
                query,
                value_max_bytes=_SNAPSHOT_VALUE_MAX_BYTES,
            )
            if found is None or not isinstance(found[0], str) or not isinstance(found[1], str):
                return None
            return (CollectionScan.from_snapshot_json(found[0]), found[1])
        except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
            return None

    @staticmethod
    def _save(path: Path, raw: str, generation: str) -> None:
        home, relative = _database_location(path)
        pool = _sqlite_pool()
        pool.ensure_initialized(home, relative, _empty_snapshot_db)

        def write(db: sqlite3.Connection) -> None:
            db.execute(_SNAPSHOT_SCHEMA)
            db.execute("INSERT OR REPLACE INTO snapshot VALUES (1, ?, ?)", (raw, generation))

        pool.write_transaction(
            home,
            relative,
            write,
            value_max_bytes=_SNAPSHOT_VALUE_MAX_BYTES,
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
