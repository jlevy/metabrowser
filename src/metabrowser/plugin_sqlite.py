"""Consumer-agnostic local SQLite WAL store wrapper for built-in and installed plugins.

Plugins that persist private state inside ``plugin_cache_directory(<name>)`` open their
databases through :func:`open_plugin_sqlite` instead of calling ``sqlite3.connect``
directly. That gives every plugin database the hardened WAL profile, single write/read
connection pooling per ``(dev, ino)``, explicit ``BEGIN IMMEDIATE`` retry semantics,
four-case read-only GET matrix, pre-open header/admission guards, and deterministic
``cache_use_scope`` teardown owned by
:data:`metabrowser.cache.local_sqlite.LOCAL_SQLITE_POOL` without exposing private cache
internals across the plugin import boundary.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Final, TypeVar

if TYPE_CHECKING:
    import sqlite3

    from metabrowser.cache.local_sqlite import LocalSqlitePool

_LOG = logging.getLogger(__name__)
_T = TypeVar("_T")

_PLUGIN_NAME: Final = re.compile(r"[a-z][a-z0-9_-]*")
_DATABASE_NAME: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.sqlite3?")
DEFAULT_PLUGIN_SQLITE_VALUE_MAX_BYTES: Final = 16 * 1024 * 1024
# Hard upper bound on VDBE opcodes a plugin read may request so no plugin can disable
# SQLite DoS protection while bulk analytical rollups (135k+ WAL rows) remain reliable.
MAX_PLUGIN_SQLITE_READ_OPCODES: Final = 20_000_000


def _pool() -> LocalSqlitePool:
    """Import ``LOCAL_SQLITE_POOL`` lazily so CLI startup loads no cache modules."""

    from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL

    return LOCAL_SQLITE_POOL


class PluginSqliteStore:
    """A plugin-owned WAL SQLite database backed by :data:`LOCAL_SQLITE_POOL`."""

    def __init__(
        self,
        *,
        home: Path,
        relative_path: str,
        path: Path,
        value_max_bytes: int = DEFAULT_PLUGIN_SQLITE_VALUE_MAX_BYTES,
        inspect_header: Callable[[bytes], None] | None = None,
        admit_write: Callable[[sqlite3.Connection], None] | None = None,
    ) -> None:
        self._home = home
        self._relative_path = relative_path
        self.path = path
        self._value_max_bytes = value_max_bytes
        self._inspect_header = inspect_header
        self._admit_write = admit_write

    def ensure_initialized(self, build_bytes: Callable[[], bytes]) -> None:
        """Atomically create the database from *build_bytes* if it does not yet exist."""

        _pool().ensure_initialized(self._home, self._relative_path, build_bytes)

    def read(
        self,
        query: Callable[[sqlite3.Connection], _T],
        *,
        value_max_bytes: int | None = None,
        read_opcodes: int | None = None,
        inspect_header: Callable[[bytes], None] | None = None,
        in_place: bool = False,
    ) -> _T:
        """Run a read-only *query* through the pool's four-case WAL read matrix."""

        limit = self._value_max_bytes if value_max_bytes is None else value_max_bytes
        header_guard = self._inspect_header if inspect_header is None else inspect_header
        if read_opcodes is None:
            return _pool().read(
                self._home,
                self._relative_path,
                query,
                value_max_bytes=limit,
                inspect_header=header_guard,
                in_place=in_place,
            )
        if isinstance(read_opcodes, bool) or read_opcodes <= 0:
            raise ValueError("read_opcodes must be a positive integer")
        if read_opcodes > MAX_PLUGIN_SQLITE_READ_OPCODES:
            raise ValueError(f"read_opcodes exceeds limit {MAX_PLUGIN_SQLITE_READ_OPCODES}")
        return _pool().read(
            self._home,
            self._relative_path,
            query,
            read_opcodes=read_opcodes,
            value_max_bytes=limit,
            inspect_header=header_guard,
            in_place=in_place,
        )

    def write(
        self,
        transaction: Callable[[sqlite3.Connection], _T],
        *,
        value_max_bytes: int | None = None,
        inspect_header: Callable[[bytes], None] | None = None,
        admit_write: Callable[[sqlite3.Connection], None] | None = None,
    ) -> _T:
        """Run a write *transaction* under ``BEGIN IMMEDIATE`` with bounded busy retries.

        Cold ``0 -> 1`` opens check *inspect_header* and *admit_write* read-only before
        opening the file read-write or switching to WAL mode, so a database written by a
        newer release is refused without mutating on-disk bytes or creating WAL sidecars.
        """

        limit = self._value_max_bytes if value_max_bytes is None else value_max_bytes
        header_guard = self._inspect_header if inspect_header is None else inspect_header
        admission = self._admit_write if admit_write is None else admit_write
        return _pool().write_transaction(
            self._home,
            self._relative_path,
            transaction,
            value_max_bytes=limit,
            inspect_header=header_guard,
            admit_write=admission,
        )

    def passive_checkpoint(self) -> None:
        """Request a non-blocking passive WAL checkpoint when supported."""

        _pool().passive_checkpoint(self._home, self._relative_path)

    def close(self) -> None:
        """Close pooled connections for this database; never raises on a busy handle."""

        from metabrowser.cache.local_sqlite import PoolCloseTimeoutError

        try:
            _pool().close_database(self._home, self._relative_path)
        except PoolCloseTimeoutError:
            _LOG.debug("plugin SQLite store %s still busy on close", self._relative_path)


def open_plugin_sqlite(
    plugin_name: str,
    database_name: str,
    *,
    value_max_bytes: int = DEFAULT_PLUGIN_SQLITE_VALUE_MAX_BYTES,
    inspect_header: Callable[[bytes], None] | None = None,
    admit_write: Callable[[sqlite3.Connection], None] | None = None,
) -> PluginSqliteStore:
    """Return a :class:`PluginSqliteStore` under ``plugins/<plugin_name>/<database_name>``.

    Creates or verifies the plugin's owner-only cache directory (retaining the shared cache
    lease) and returns a handle backed by ``LOCAL_SQLITE_POOL``. Does not create the
    database file until :meth:`PluginSqliteStore.ensure_initialized` or
    :meth:`PluginSqliteStore.write` runs.

    Raises ``ValueError`` for an invalid plugin or database filename and
    :class:`~metabrowser.plugin_api.PluginCacheUnavailableError` when private cache
    storage is unavailable. Blocking: call off the event loop.
    """

    if not _PLUGIN_NAME.fullmatch(plugin_name):
        raise ValueError(f"not a plugin name: {plugin_name!r}")
    if not _DATABASE_NAME.fullmatch(database_name) or ".." in database_name:
        raise ValueError(f"not a safe SQLite database filename: {database_name!r}")
    if value_max_bytes <= 0:
        raise ValueError("value_max_bytes must be positive")

    from metabrowser.home import (
        PrivateStorageError,
        StorageDirectoryError,
        application_cache,
    )
    from metabrowser.plugin_api import PluginCacheUnavailableError, plugin_cache_directory

    directory = plugin_cache_directory(plugin_name)
    try:
        cache_home = application_cache()
    except (PrivateStorageError, StorageDirectoryError, OSError) as exc:
        raise PluginCacheUnavailableError("could not resolve the application cache root") from exc
    path = directory / database_name
    relative_path = f"plugins/{plugin_name}/{database_name}"
    return PluginSqliteStore(
        home=cache_home,
        relative_path=relative_path,
        path=path,
        value_max_bytes=value_max_bytes,
        inspect_header=inspect_header,
        admit_write=admit_write,
    )


def scan_plugin_sqlite_versions(
    cache_root: Path,
    plugin_name: str,
    *,
    prefix: str = "",
    suffix: str = ".sqlite",
    max_entries: int = 256,
) -> list[tuple[str, int | None, str | None]]:
    """Read-only compatibility scan of plugin SQLite stores under ``<cache_root>/plugins/<plugin_name>``.

    Lists entries safely via ``list_private_directory`` (rejecting symlinks and bounding
    entry count) and reads ``PRAGMA user_version`` through :data:`LOCAL_SQLITE_POOL` so
    active pooled databases keep their POSIX locks and uncheckpointed WAL frames are
    visible. Returns ``(filename, user_version, error_reason)`` triples.
    """

    if not _PLUGIN_NAME.fullmatch(plugin_name):
        raise ValueError(f"not a plugin name: {plugin_name!r}")

    import sqlite3

    from metabrowser.cache.listing import ListingLimitError, list_private_directory
    from metabrowser.cache.local_sqlite import EmptyDatabaseError, NotSqliteDatabaseError
    from metabrowser.home import PrivateStorageError

    rel_dir = f"plugins/{plugin_name}"
    try:
        names = list_private_directory(cache_root, rel_dir, max_entries=max_entries, shared="keep")
    except FileNotFoundError:
        return []
    except (ListingLimitError, PrivateStorageError, OSError) as exc:
        return [(rel_dir, None, str(exc))]

    pool = _pool()
    results: list[tuple[str, int | None, str | None]] = []
    for name in sorted(names):
        if not (name.startswith(prefix) and name.endswith(suffix)):
            continue
        if not _DATABASE_NAME.fullmatch(name) or ".." in name:
            continue
        relative = f"{rel_dir}/{name}"
        try:

            def _read_ver(conn: sqlite3.Connection) -> int:
                conn.execute("BEGIN")
                row = conn.execute("PRAGMA user_version").fetchone()
                return int(row[0]) if row and isinstance(row[0], int) else 0

            version = pool.read(cache_root, relative, _read_ver)
            results.append((name, version, None))
        except FileNotFoundError:
            continue
        except (NotSqliteDatabaseError, EmptyDatabaseError, sqlite3.DatabaseError) as exc:
            results.append((name, None, f"unreadable or corrupted SQLite database ({exc})"))
        except (PrivateStorageError, OSError, sqlite3.Error) as exc:
            results.append((name, None, str(exc)))
    return results


__all__ = [
    "DEFAULT_PLUGIN_SQLITE_VALUE_MAX_BYTES",
    "MAX_PLUGIN_SQLITE_READ_OPCODES",
    "PluginSqliteStore",
    "open_plugin_sqlite",
    "scan_plugin_sqlite_versions",
]
