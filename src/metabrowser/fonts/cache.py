"""Content-addressed local font cache (`application_cache() / "fonts"`).

Layout under `<application_cache()>/fonts/`:

- `blobs/<64-hex-sha256>.woff2` — immutable, content-addressed, deduplicated font binaries
  (`0600` owner-only, written atomically via :class:`FontCacheStorage`).
- `installed/<id>.fontset.yml` — editable fontset definitions (overrides packaged
  `builtin/<id>.fontset.yml` when present so users can tune weights/headings/URLs live).
- `manifests/<id>.yml` — resolved blob mapping and `sources_digest` per pulled fontset.
- `locks/<id>.lock` — per-fontset `flock` single-flight locks coalescing concurrent pulls.
- `locks/_store.lock` — short cache-wide lock serializing manifest commits and blob sweeps.

All filesystem primitives go through :class:`FontCacheStorage`, defaulting to
:class:`MetaBrowserFontCacheStorage` (which delegates directly to :mod:`metabrowser.home`'s
owner-only verified storage helpers). Downstream callers outside Metabrowser can inject
:class:`StdlibFontCacheStorage` or any custom :class:`FontCacheStorage` implementation.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import logging
import os
import secrets
import stat
import threading
from collections.abc import Generator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal, Protocol, runtime_checkable

import yaml
from pydantic import ValidationError
from softschema.validate import parse_yaml_text

from metabrowser.connectivity import is_manual_offline
from metabrowser.fonts.downloader import (
    MAX_FONT_FILE_BYTES,
    MAX_PARSED_FACES_PER_ROLE,
    WOFF2_MAGIC,
    FetchBytesFn,
    OfflineCheck,
    download_fontset_faces,
    require_font_network,
)
from metabrowser.fonts.schema import (
    BUILTIN_FONTSET_IDS,
    FONTSET_ID_RE,
    FONTSET_MAX_BYTES,
    MANIFEST_MAX_BYTES,
    SHA256_HEX_RE,
    Fontset,
    FontsetManifest,
    ResolvedFontFace,
    parse_fontset_text,
)
from metabrowser.home import (
    CACHEDIR_TAG_CONTENT,
    CACHEDIR_TAG_PATH,
    CACHEDIR_TAG_SIGNATURE,
    MAX_READ_OPENS,
    PrivateDirectory,
    PrivateFileTooLargeError,
    PrivateStorageError,
    application_cache,
    ensure_cachedir_tag,
    ensure_private_directory,
    open_private_file,
    private_directory,
    read_private_file_bounded,
    write_private_file_atomic,
)

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None

try:
    import msvcrt  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None

# Matches `metabrowser.cache.paths.FONTS` without importing `metabrowser.cache.*`, so
# ordinary local folder browsing keeps repository-cache modules unloaded.
FONTS_DIRNAME: Final = "fonts"
BLOBS_DIRNAME: Final = "blobs"
INSTALLED_DIRNAME: Final = "installed"
MANIFESTS_DIRNAME: Final = "manifests"
LOCKS_DIRNAME: Final = "locks"
# A full installed directory can cost at most one maximum-size font in YAML.
MAX_FONTSET_FILES: Final = MAX_FONT_FILE_BYTES // FONTSET_MAX_BYTES
# Bound binary metadata independently, allowing a full stylesheet per built-in.
MAX_BLOB_FILES: Final = MAX_PARSED_FACES_PER_ROLE * len(BUILTIN_FONTSET_IDS)
INSTALLED_SUFFIXES: Final[tuple[str, ...]] = (".fontset.yml", ".fontset.yaml", ".fontset.json")
_STORE_LOCK_NAME: Final = "_store.lock"
_PRIVATE_DIR_MODE: Final = 0o700
_PRIVATE_FILE_MODE: Final = 0o600
_SHARED_BITS: Final = stat.S_IRWXG | stat.S_IRWXO
_BINARY_FLAG: Final[int] = getattr(os, "O_BINARY", 0)
_STDLIB_CACHE_DIR_ENV: Final = "METABROWSER_CACHE_DIR"

type SharedStoragePolicy = Literal["repair", "keep", "refuse"]

STORAGE_REFUSAL_ERRORS: Final[tuple[type[BaseException], ...]] = (
    OSError,
    ValueError,
    PrivateStorageError,
    PrivateFileTooLargeError,
)

_IN_PROCESS_LOCKS_GUARD = threading.Lock()
_IN_PROCESS_LOCKS: dict[tuple[str, str], threading.Lock] = {}
log = logging.getLogger(__name__)


@runtime_checkable
class FontCacheDirectory(Protocol):
    """Minimal verified-directory handle yielded by :meth:`FontCacheStorage.open_directory`."""

    def open(self, name: str, flags: int) -> int:
        """Open regular file *name* inside this directory, returning a file descriptor."""
        ...

    def list_regular_names(self) -> list[str]:
        """List sorted regular-file names inside this directory without following symlinks."""
        ...

    def unlink_regular(self, name: str) -> bool:
        """Unlink regular file *name* inside this directory without following symlinks."""
        ...

    def stat_entry(self, name: str) -> os.stat_result:
        """Stat *name* inside this directory without following symlinks."""
        ...


@runtime_checkable
class FontCacheStorage(Protocol):
    """Narrow filesystem-storage contract used by the font cache and registry."""

    def default_cache_root(self) -> Path:
        """Return the default application cache root (parent of `fonts/`)."""
        ...

    def ensure_directory(self, base: Path, relative_path: str = "") -> Path:
        """Create or verify private directory *relative_path* below *base*."""
        ...

    def open_directory(
        self,
        base: Path,
        relative_path: str,
        *,
        shared: SharedStoragePolicy = "repair",
    ) -> AbstractContextManager[FontCacheDirectory]:
        """Verify and open *relative_path* below *base* for entry operations."""
        ...

    def open_file(
        self,
        base: Path,
        relative_path: str,
        flags: int,
        *,
        shared: SharedStoragePolicy = "repair",
    ) -> int:
        """Open regular file *relative_path* below *base* with POSIX *flags*."""
        ...

    def read_file_bounded(
        self,
        base: Path,
        relative_path: str,
        *,
        max_bytes: int,
        shared: SharedStoragePolicy = "repair",
    ) -> bytes:
        """Read at most *max_bytes* from regular file *relative_path* below *base*."""
        ...

    def write_file_atomic(
        self, base: Path, relative_path: str, data: bytes, *, replace: bool = True
    ) -> None:
        """Publish completed bytes, atomically refusing collisions when *replace* is false."""
        ...

    def ensure_cachedir_tag(self, base: Path) -> None:
        """Ensure `CACHEDIR.TAG` exists at *base*."""
        ...


class MetaBrowserFontCacheStorage:
    """Default :class:`FontCacheStorage` delegating to :mod:`metabrowser.home`."""

    def default_cache_root(self) -> Path:
        return application_cache()

    def ensure_directory(self, base: Path, relative_path: str = "") -> Path:
        return ensure_private_directory(base, relative_path)

    def open_directory(
        self,
        base: Path,
        relative_path: str,
        *,
        shared: SharedStoragePolicy = "repair",
    ) -> AbstractContextManager[FontCacheDirectory]:
        return private_directory(base, relative_path, shared=shared)

    def open_file(
        self,
        base: Path,
        relative_path: str,
        flags: int,
        *,
        shared: SharedStoragePolicy = "repair",
    ) -> int:
        return open_private_file(base, relative_path, flags, shared=shared)

    def read_file_bounded(
        self,
        base: Path,
        relative_path: str,
        *,
        max_bytes: int,
        shared: SharedStoragePolicy = "repair",
    ) -> bytes:
        return read_private_file_bounded(base, relative_path, max_bytes=max_bytes, shared=shared)

    def write_file_atomic(
        self, base: Path, relative_path: str, data: bytes, *, replace: bool = True
    ) -> None:
        write_private_file_atomic(base, relative_path, data, replace=replace)

    def ensure_cachedir_tag(self, base: Path) -> None:
        ensure_cachedir_tag(base)


def _validate_relative_path(relative_path: str, *, allow_root: bool) -> tuple[str, ...]:
    if not relative_path:
        if allow_root:
            return ()
        raise ValueError("relative path must not be empty")
    if (
        relative_path.startswith("/")
        or relative_path.endswith("/")
        or "\\" in relative_path
        or "\x00" in relative_path
    ):
        raise ValueError("relative path must be a canonical POSIX relative path")
    parts = tuple(relative_path.split("/"))
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("relative path must not contain empty, '.', or '..' segments")
    return parts


def _resolve_under_base(base: Path, relative_path: str, *, allow_root: bool) -> Path:
    parts = _validate_relative_path(relative_path, allow_root=allow_root)
    return base.joinpath(*parts) if parts else base


def _write_all_fd(fd: int, data: bytes) -> None:
    view = memoryview(data)
    written = 0
    while written < len(view):
        written += os.write(fd, view[written:])


def _validate_entry_name(name: str) -> None:
    if "/" in name or "\\" in name or "\x00" in name or name in ("", ".", ".."):
        raise ValueError("directory entry name must be a single path component")


def _posix_owner_checks() -> bool:
    return os.name == "posix" and hasattr(os, "getuid") and hasattr(os, "fchmod")


def _verify_fd_mode(
    fd: int,
    st: os.stat_result,
    *,
    shared: SharedStoragePolicy,
    kind: str,
) -> None:
    if not _posix_owner_checks():
        return
    if st.st_uid != os.getuid():
        raise PermissionError(f"cache {kind} is not owned by the current user")
    if kind == "file" and st.st_nlink > 1:
        raise OSError("cache file must not have multiple hard links")
    mode = stat.S_IMODE(st.st_mode)
    if mode & _SHARED_BITS:
        if shared == "refuse":
            raise PermissionError(f"cache {kind} has permissive mode {oct(mode)}")
        if shared == "repair":
            os.fchmod(fd, mode & ~_SHARED_BITS)


def _open_dir_chain(
    base: Path,
    parts: tuple[str, ...],
    *,
    create: bool,
    shared: SharedStoragePolicy,
) -> int | None:
    """Open *base* / *parts* via pinned POSIX `dir_fd` traversal (`O_DIRECTORY | O_NOFOLLOW`).

    Returns an open directory descriptor on POSIX (caller must close) or ``None`` on
    platforms without `O_DIRECTORY` / `dir_fd` support after verifying path components.
    """

    has_dir_fd = (
        hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd
    )
    if not has_dir_fd:
        current = base
        if create:
            if not current.exists():
                current.mkdir(mode=_PRIVATE_DIR_MODE, parents=True, exist_ok=True)
            elif current.is_symlink() or not current.is_dir():
                raise OSError("cache root must be a real directory")
        else:
            st = os.lstat(current)
            if not stat.S_ISDIR(st.st_mode):
                raise NotADirectoryError(str(current))
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise OSError("cache directory path must not traverse a symlink")
            if create:
                if not current.exists():
                    current.mkdir(mode=_PRIVATE_DIR_MODE, exist_ok=True)
                elif not current.is_dir():
                    raise NotADirectoryError(str(current))
            else:
                st = os.lstat(current)
                if not stat.S_ISDIR(st.st_mode):
                    raise NotADirectoryError(str(current))
        return None

    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    if create:
        try:
            st_base = os.lstat(base)
        except FileNotFoundError:
            base.mkdir(mode=_PRIVATE_DIR_MODE, parents=True, exist_ok=True)
        else:
            if stat.S_ISLNK(st_base.st_mode) or not stat.S_ISDIR(st_base.st_mode):
                raise OSError("cache root must be a real directory")
    dfd = os.open(base, dir_flags)
    try:
        st_cur = os.fstat(dfd)
        if not stat.S_ISDIR(st_cur.st_mode):
            raise NotADirectoryError(str(base))
        _verify_fd_mode(
            dfd,
            st_cur,
            shared="repair" if create else shared,
            kind="directory",
        )
        for part in parts:
            if create:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(part, _PRIVATE_DIR_MODE, dir_fd=dfd)
            next_fd = os.open(part, dir_flags, dir_fd=dfd)
            os.close(dfd)
            dfd = next_fd
            st_next = os.fstat(dfd)
            if not stat.S_ISDIR(st_next.st_mode):
                raise NotADirectoryError(part)
            _verify_fd_mode(
                dfd,
                st_next,
                shared="repair" if create else shared,
                kind="directory",
            )
    except BaseException:
        os.close(dfd)
        raise
    return dfd


def _open_regular_in_dir(
    dfd: int | None,
    dir_path: Path,
    name: str,
    flags: int,
    *,
    shared: SharedStoragePolicy,
) -> int:
    _validate_entry_name(name)
    wants_trunc = bool(flags & getattr(os, "O_TRUNC", 0))
    open_flags = (flags & ~getattr(os, "O_TRUNC", 0)) | _BINARY_FLAG
    if hasattr(os, "O_NOFOLLOW"):
        open_flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        open_flags |= os.O_NONBLOCK
    if dfd is not None and os.open in os.supports_dir_fd:
        fd = os.open(name, open_flags, _PRIVATE_FILE_MODE, dir_fd=dfd)
    else:
        target = dir_path / name
        if not hasattr(os, "O_NOFOLLOW"):
            try:
                lst = os.lstat(target)
            except FileNotFoundError:
                pass
            else:
                if not stat.S_ISREG(lst.st_mode):
                    raise OSError(f"{name!r} is not a regular file")
        fd = os.open(target, open_flags, _PRIVATE_FILE_MODE)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f"{name!r} is not a regular file")
        _verify_fd_mode(fd, st, shared=shared, kind="file")
        if wants_trunc:
            os.ftruncate(fd, 0)
    except BaseException:
        os.close(fd)
        raise
    return fd


class _StdlibFontCacheDirectory:
    """POSIX directory-descriptor handle for :class:`StdlibFontCacheStorage`."""

    __slots__ = ("_closed", "_dfd", "_dir_path", "_shared")

    def __init__(self, dfd: int | None, dir_path: Path, shared: SharedStoragePolicy) -> None:
        self._dfd: int | None = dfd
        self._dir_path = dir_path
        self._shared: SharedStoragePolicy = shared
        self._closed = False

    def _require_open(self) -> int | None:
        if self._closed:
            raise ValueError("directory handle was used after its context exited")
        return self._dfd

    def _close(self) -> None:
        self._closed = True
        if self._dfd is not None:
            fd = self._dfd
            self._dfd = None
            os.close(fd)

    def open(self, name: str, flags: int) -> int:
        dfd = self._require_open()
        return _open_regular_in_dir(dfd, self._dir_path, name, flags, shared=self._shared)

    def list_regular_names(self) -> list[str]:
        dfd = self._require_open()
        names: list[str] = []
        if dfd is not None and os.stat in os.supports_dir_fd:
            for entry_name in sorted(os.listdir(dfd)):
                st = os.stat(entry_name, dir_fd=dfd, follow_symlinks=False)
                if stat.S_ISREG(st.st_mode):
                    names.append(entry_name)
        else:
            for entry_name in sorted(os.listdir(self._dir_path)):
                st = os.lstat(self._dir_path / entry_name)
                if stat.S_ISREG(st.st_mode):
                    names.append(entry_name)
        return names

    def unlink_regular(self, name: str) -> bool:
        dfd = self._require_open()
        _validate_entry_name(name)
        try:
            if (
                dfd is not None
                and os.stat in os.supports_dir_fd
                and os.unlink in os.supports_dir_fd
            ):
                st = os.stat(name, dir_fd=dfd, follow_symlinks=False)
                if not stat.S_ISREG(st.st_mode):
                    return False
                os.unlink(name, dir_fd=dfd)
            else:
                target = self._dir_path / name
                st = os.lstat(target)
                if not stat.S_ISREG(st.st_mode):
                    return False
                os.unlink(target)
        except FileNotFoundError:
            return False
        return True

    def stat_entry(self, name: str) -> os.stat_result:
        dfd = self._require_open()
        _validate_entry_name(name)
        if dfd is not None and os.stat in os.supports_dir_fd:
            return os.stat(name, dir_fd=dfd, follow_symlinks=False)
        return os.lstat(self._dir_path / name)


def _validate_env_cache_path(raw: str, env_name: str) -> Path:
    stripped = raw.strip()
    if not stripped:
        raise ValueError(f"{env_name} must not be empty")
    path = Path(stripped).expanduser()
    if not path.is_absolute():
        raise ValueError(f"{env_name} must be an absolute path: {raw!r}")
    if ".." in path.parts:
        raise ValueError(f"{env_name} must not contain '..' segments: {raw!r}")
    return path


class StdlibFontCacheStorage:
    """Lightweight stdlib-only :class:`FontCacheStorage` with no `metabrowser.home` dependency.

    Uses owner-only modes (`0o700` directories, `0o600` files), pinned POSIX `dir_fd`
    traversal (`O_DIRECTORY | O_NOFOLLOW`), bounded descriptor reads, and atomic
    temporary-file replacement.
    """

    def __init__(self, default_root: Path | None = None) -> None:
        self._default_root = default_root

    def default_cache_root(self) -> Path:
        if self._default_root is not None:
            return self._default_root
        if _STDLIB_CACHE_DIR_ENV in os.environ:
            return _validate_env_cache_path(
                os.environ[_STDLIB_CACHE_DIR_ENV], _STDLIB_CACHE_DIR_ENV
            )
        if "XDG_CACHE_HOME" in os.environ:
            return _validate_env_cache_path(os.environ["XDG_CACHE_HOME"], "XDG_CACHE_HOME") / (
                "metabrowser"
            )
        return Path.home() / ".cache" / "metabrowser"

    def ensure_directory(self, base: Path, relative_path: str = "") -> Path:
        parts = _validate_relative_path(relative_path, allow_root=True)
        dfd = _open_dir_chain(base, parts, create=True, shared="repair")
        if dfd is not None:
            os.close(dfd)
        return base.joinpath(*parts) if parts else base

    @contextlib.contextmanager
    def open_directory(
        self,
        base: Path,
        relative_path: str,
        *,
        shared: SharedStoragePolicy = "repair",
    ) -> Generator[FontCacheDirectory]:
        parts = _validate_relative_path(relative_path, allow_root=True)
        target = base.joinpath(*parts) if parts else base
        dfd = _open_dir_chain(base, parts, create=False, shared=shared)
        handle = _StdlibFontCacheDirectory(dfd, target, shared)
        try:
            yield handle
        finally:
            handle._close()

    def open_file(
        self,
        base: Path,
        relative_path: str,
        flags: int,
        *,
        shared: SharedStoragePolicy = "repair",
    ) -> int:
        parts = _validate_relative_path(relative_path, allow_root=False)
        parent_parts, leaf = parts[:-1], parts[-1]
        parent_path = base.joinpath(*parent_parts) if parent_parts else base
        dfd = _open_dir_chain(base, parent_parts, create=False, shared=shared)
        try:
            return _open_regular_in_dir(dfd, parent_path, leaf, flags, shared=shared)
        finally:
            if dfd is not None:
                os.close(dfd)

    def read_file_bounded(
        self,
        base: Path,
        relative_path: str,
        *,
        max_bytes: int,
        shared: SharedStoragePolicy = "repair",
    ) -> bytes:
        fd = self.open_file(base, relative_path, os.O_RDONLY, shared=shared)
        try:
            if os.fstat(fd).st_size > max_bytes:
                raise ValueError("the file is larger than its reader allows")
            chunks: list[bytes] = []
            remaining = max_bytes + 1
            while remaining > 0:
                chunk = os.read(fd, remaining)
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
        finally:
            os.close(fd)
        data = b"".join(chunks)
        if len(data) > max_bytes:
            raise ValueError("the file is larger than its reader allows")
        return data

    def write_file_atomic(
        self, base: Path, relative_path: str, data: bytes, *, replace: bool = True
    ) -> None:
        parts = _validate_relative_path(relative_path, allow_root=False)
        parent_parts, leaf = parts[:-1], parts[-1]
        parent_path = base.joinpath(*parent_parts) if parent_parts else base
        tmp_name = f".{leaf}.{secrets.token_hex(8)}.tmp"
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | _BINARY_FLAG
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        dfd = _open_dir_chain(base, parent_parts, create=False, shared="repair")
        try:
            use_dir_fd = (
                dfd is not None
                and os.open in os.supports_dir_fd
                and (os.rename if replace else os.link) in os.supports_dir_fd
                and os.unlink in os.supports_dir_fd
            )
            if use_dir_fd:
                assert dfd is not None
                fd = os.open(tmp_name, flags, _PRIVATE_FILE_MODE, dir_fd=dfd)
            else:
                fd = os.open(parent_path / tmp_name, flags, _PRIVATE_FILE_MODE)
            try:
                try:
                    if _posix_owner_checks():
                        os.fchmod(fd, _PRIVATE_FILE_MODE)
                    _write_all_fd(fd, data)
                    os.fsync(fd)
                finally:
                    os.close(fd)
                if use_dir_fd:
                    assert dfd is not None
                    if replace:
                        os.replace(tmp_name, leaf, src_dir_fd=dfd, dst_dir_fd=dfd)
                    else:
                        os.link(
                            tmp_name, leaf, src_dir_fd=dfd, dst_dir_fd=dfd, follow_symlinks=False
                        )
                        os.unlink(tmp_name, dir_fd=dfd)
                    with contextlib.suppress(OSError):
                        os.fsync(dfd)
                elif replace:
                    os.replace(parent_path / tmp_name, parent_path / leaf)
                else:
                    os.link(parent_path / tmp_name, parent_path / leaf, follow_symlinks=False)
                    os.unlink(parent_path / tmp_name)
            except BaseException:
                with contextlib.suppress(OSError):
                    if use_dir_fd:
                        assert dfd is not None
                        os.unlink(tmp_name, dir_fd=dfd)
                    else:
                        os.unlink(parent_path / tmp_name)
                raise
        finally:
            if dfd is not None:
                os.close(dfd)

    def ensure_cachedir_tag(self, base: Path) -> None:
        self.ensure_directory(base, "")
        try:
            fd = self.open_file(base, CACHEDIR_TAG_PATH, os.O_RDONLY, shared="repair")
        except FileNotFoundError:
            self.write_file_atomic(base, CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT)
            return
        try:
            existing = os.read(fd, len(CACHEDIR_TAG_SIGNATURE))
        finally:
            os.close(fd)
        if existing != CACHEDIR_TAG_SIGNATURE:
            self.write_file_atomic(base, CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT)


DEFAULT_FONT_CACHE_STORAGE: Final[FontCacheStorage] = MetaBrowserFontCacheStorage()


@dataclass(frozen=True, slots=True)
class PullResult:
    """Outcome of :func:`pull_fontset`."""

    fontset_id: str
    status: str
    downloaded_bytes: int
    total_bytes: int
    face_count: int
    manifest_path: Path | None
    installed_path: Path | None
    swept_blobs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RemoveResult:
    """Outcome of :func:`remove_fontset`."""

    fontset_id: str
    removed_manifest: bool
    removed_installed: bool
    swept_blobs: tuple[str, ...]


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resolve_storage(storage: FontCacheStorage | None) -> FontCacheStorage:
    return storage if storage is not None else DEFAULT_FONT_CACHE_STORAGE


def _resolve_cache_root(
    cache_root: Path | None, *, storage: FontCacheStorage | None = None
) -> Path:
    return cache_root if cache_root is not None else _resolve_storage(storage).default_cache_root()


def write_font_cache_file(
    cache_root: Path | None,
    relative_path: str,
    data: bytes,
    *,
    storage: FontCacheStorage | None = None,
) -> Path:
    """Ensure parent directories exist under *cache_root* and atomically write *data*."""

    backend = _resolve_storage(storage)
    base = _resolve_cache_root(cache_root, storage=backend)
    directory, _, _ = relative_path.rpartition("/")
    backend.ensure_directory(base, directory)
    backend.write_file_atomic(base, relative_path, data)
    return base / relative_path


def _ensure_cache_root_tag(
    cache_root: Path | None, *, storage: FontCacheStorage | None = None
) -> Path:
    backend = _resolve_storage(storage)
    base = _resolve_cache_root(cache_root, storage=backend)
    backend.ensure_cachedir_tag(base)
    return base


def font_cache_root(
    cache_root: Path | None = None, *, storage: FontCacheStorage | None = None
) -> Path:
    """Return `<application_cache()>/fonts` without creating it on disk."""

    return _resolve_cache_root(cache_root, storage=storage) / FONTS_DIRNAME


def blobs_dir(cache_root: Path | None = None, *, storage: FontCacheStorage | None = None) -> Path:
    return font_cache_root(cache_root, storage=storage) / BLOBS_DIRNAME


def installed_dir(
    cache_root: Path | None = None, *, storage: FontCacheStorage | None = None
) -> Path:
    return font_cache_root(cache_root, storage=storage) / INSTALLED_DIRNAME


def manifests_dir(
    cache_root: Path | None = None, *, storage: FontCacheStorage | None = None
) -> Path:
    return font_cache_root(cache_root, storage=storage) / MANIFESTS_DIRNAME


def installed_fontset_path(
    cache_root: Path | None,
    fontset_id: str,
    *,
    storage: FontCacheStorage | None = None,
) -> Path:
    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        raise ValueError(f"invalid fontset id: {fontset_id!r}")
    return installed_dir(cache_root, storage=storage) / f"{fontset_id}.fontset.yml"


def manifest_path(
    cache_root: Path | None,
    fontset_id: str,
    *,
    storage: FontCacheStorage | None = None,
) -> Path:
    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        raise ValueError(f"invalid fontset id: {fontset_id!r}")
    return manifests_dir(cache_root, storage=storage) / f"{fontset_id}.yml"


def blob_path(
    cache_root: Path | None,
    sha256: str,
    *,
    storage: FontCacheStorage | None = None,
) -> Path:
    """Return `fonts/blobs/<sha256>.woff2` after validating the 64-hex digest."""

    if SHA256_HEX_RE.fullmatch(sha256) is None:
        raise ValueError("blob digest must be 64 lowercase hexadecimal characters")
    return blobs_dir(cache_root, storage=storage) / f"{sha256}.woff2"


def _directory_exists(base: Path, rel_dir: str, *, storage: FontCacheStorage) -> bool:
    """Return True when verified *rel_dir* below *base* exists via *storage*."""

    try:
        with storage.open_directory(base, rel_dir, shared="keep"):
            return True
    except FileNotFoundError:
        return False


def _unlink_regular_in_dir(
    base: Path, rel_dir: str, name: str, *, storage: FontCacheStorage
) -> bool:
    """Unlink *name* inside verified *rel_dir* only if it is a regular file (never a symlink)."""

    try:
        with storage.open_directory(base, rel_dir, shared="keep") as directory:
            return directory.unlink_regular(name)
    except STORAGE_REFUSAL_ERRORS:
        return False


def _list_regular_names(base: Path, rel_dir: str, *, storage: FontCacheStorage) -> list[str]:
    """List regular file names in verified *rel_dir* without following symlinks."""

    try:
        with storage.open_directory(base, rel_dir, shared="keep") as directory:
            return directory.list_regular_names()
    except STORAGE_REFUSAL_ERRORS:
        return []


def open_regular_retry(directory: FontCacheDirectory, name: str, flags: int) -> int:
    """Open *name* inside *directory*, retrying bounded atomic-replacement races."""

    for attempt in range(MAX_READ_OPENS):
        try:
            return directory.open(name, flags)
        except PrivateStorageError as error:
            if not error.replaced or attempt + 1 == MAX_READ_OPENS:
                raise
    raise AssertionError("unreachable")  # pragma: no cover


def _acquire_file_lock(fd: int) -> None:
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_EX)
    elif msvcrt is not None:  # pragma: no cover - Windows
        while True:
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
                return
            except OSError as error:
                if error.errno != errno.EDEADLK:
                    raise


def _release_file_lock(fd: int) -> None:
    if fcntl is not None:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
    elif msvcrt is not None:  # pragma: no cover - Windows
        with contextlib.suppress(OSError):
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


@contextlib.contextmanager
def _named_lock(
    cache_root: Path | None, lock_name: str, *, storage: FontCacheStorage
) -> Generator[None]:
    """Thread + cross-process file lock on `fonts/locks/<lock_name>` using *storage*."""

    base = _resolve_cache_root(cache_root, storage=storage)
    locks_rel = f"{FONTS_DIRNAME}/{LOCKS_DIRNAME}"
    locks_root = storage.ensure_directory(base, locks_rel)
    key = (str(locks_root.resolve()), lock_name)
    with _IN_PROCESS_LOCKS_GUARD:
        thread_lock = _IN_PROCESS_LOCKS.setdefault(key, threading.Lock())
    with thread_lock:
        lock_rel = f"{locks_rel}/{lock_name}"
        fd: int | None = None
        last_error: OSError | None = None
        for _ in range(3):
            storage.ensure_directory(base, locks_rel)
            candidate_fd = storage.open_file(base, lock_rel, os.O_CREAT | os.O_RDWR)
            locked = False
            try:
                _acquire_file_lock(candidate_fd)
                locked = True
                with storage.open_directory(base, locks_rel, shared="keep") as locks_dir:
                    path_st = locks_dir.stat_entry(lock_name)
                fd_st = os.fstat(candidate_fd)
            except FileNotFoundError as error:
                last_error = error
                if locked:
                    _release_file_lock(candidate_fd)
                os.close(candidate_fd)
                continue
            except BaseException:
                if locked:
                    _release_file_lock(candidate_fd)
                os.close(candidate_fd)
                raise
            if path_st.st_dev == fd_st.st_dev and path_st.st_ino == fd_st.st_ino:
                fd = candidate_fd
                break
            _release_file_lock(candidate_fd)
            os.close(candidate_fd)
        if fd is None:
            raise OSError(f"could not stabilize font cache lock {lock_name!r}") from last_error
        try:
            yield
        finally:
            _release_file_lock(fd)
            os.close(fd)


@contextlib.contextmanager
def _fontset_pull_lock(
    cache_root: Path | None, fontset_id: str, *, storage: FontCacheStorage
) -> Generator[None]:
    """Single-flight per-fontset lock coalescing concurrent pulls of *fontset_id*."""

    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        raise ValueError(f"invalid fontset id: {fontset_id!r}")
    with _named_lock(cache_root, f"{fontset_id}.lock", storage=storage):
        yield


@contextlib.contextmanager
def font_store_lock(
    cache_root: Path | None, *, storage: FontCacheStorage = DEFAULT_FONT_CACHE_STORAGE
) -> Generator[None]:
    """Short cache-wide lock serializing blob writes, manifest commits, removals, and sweeps.

    Always acquired *after* any per-fontset pull lock to preserve strict lock ordering.
    """

    with _named_lock(cache_root, _STORE_LOCK_NAME, storage=storage):
        yield


def read_manifest(
    cache_root: Path | None,
    fontset_id: str,
    *,
    storage: FontCacheStorage | None = None,
) -> FontsetManifest | None:
    """Read and validate `fonts/manifests/<id>.yml`, or return `None` if absent/invalid."""

    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        return None
    backend = _resolve_storage(storage)
    base = _resolve_cache_root(cache_root, storage=backend)
    try:
        data = _manifest_bytes(base, fontset_id, storage=backend)
    except STORAGE_REFUSAL_ERRORS:
        return None
    return parse_manifest_bytes(data, fontset_id) if data is not None else None


def _manifest_bytes(base: Path, fontset_id: str, *, storage: FontCacheStorage) -> bytes | None:
    """Preserve the exact previous manifest for rollback, distinguishing absence from refusal."""

    rel = f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}/{fontset_id}.yml"
    try:
        return storage.read_file_bounded(base, rel, max_bytes=MANIFEST_MAX_BYTES, shared="keep")
    except FileNotFoundError:
        return None


def parse_manifest_bytes(data: bytes, fontset_id: str) -> FontsetManifest | None:
    """Validate the exact bounded bytes used to compute a fontset's ETag."""

    try:
        parsed = parse_yaml_text(data.decode("utf-8"))
        if not isinstance(parsed, dict):
            return None
        manifest = FontsetManifest.model_validate(parsed)
    except (ValueError, ValidationError):
        return None
    if manifest.fontset_id != fontset_id:
        return None
    return manifest


def read_verified_blob(directory: FontCacheDirectory, digest: str, size: int) -> bytes | None:
    """Return only the exact bounded bytes that match the manifest and immutable URL."""

    if not SHA256_HEX_RE.fullmatch(digest) or not 0 < size <= MAX_FONT_FILE_BYTES:
        return None
    try:
        flags = os.O_RDONLY | _BINARY_FLAG | getattr(os, "O_NONBLOCK", 0)
        fd = open_regular_retry(directory, f"{digest}.woff2", flags)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        if os.fstat(fd).st_size != size:
            return None
        data = stream.read(size + 1)
    if len(data) != size or not data.startswith(WOFF2_MAGIC):
        return None
    return data if hashlib.sha256(data).hexdigest() == digest else None


def manifest_blobs_present(
    cache_root: Path | None,
    manifest: FontsetManifest,
    *,
    storage: FontCacheStorage | None = None,
) -> bool:
    """Require a nonempty set of verified faces with the recorded length and digest."""

    if not manifest.faces:
        return False
    backend = _resolve_storage(storage)
    base = _resolve_cache_root(cache_root, storage=backend)
    blobs_rel = f"{FONTS_DIRNAME}/{BLOBS_DIRNAME}"
    try:
        with backend.open_directory(base, blobs_rel, shared="keep") as pdir:
            checked: set[tuple[str, int]] = set()
            for face in manifest.faces:
                key = (face.sha256, face.size_bytes)
                if key not in checked:
                    if read_verified_blob(pdir, *key) is None:
                        return False
                    checked.add(key)
    except STORAGE_REFUSAL_ERRORS:
        return False
    return True


def font_area_limit(area: str) -> int:
    """Use the same directory budget when publishing a pull and reading the registry."""

    return MAX_BLOB_FILES if area == BLOBS_DIRNAME else MAX_FONTSET_FILES


def font_regular_stats(directory: FontCacheDirectory, limit: int) -> dict[str, os.stat_result]:
    """Return a bounded listing, propagating errors instead of skipping unreadable entries."""

    if isinstance(directory, PrivateDirectory):
        return directory.list_regular_stats(max_entries=limit)
    # Injected stores implement the narrower FontCacheDirectory protocol.
    names = directory.list_regular_names()
    if len(names) > limit:
        raise ValueError(f"font directory exceeds the limit of {limit} entries")
    return {name: directory.stat_entry(name) for name in names}


def _require_capacity(base: Path, area: str, names: set[str], *, storage: FontCacheStorage) -> None:
    """Reserve space for new names under the store lock, counting replacements once."""

    relative = f"{FONTS_DIRNAME}/{area}"
    limit = font_area_limit(area)
    remaining = limit
    with storage.open_directory(base, relative, shared="keep") as directory:
        for name in names:
            try:
                directory.stat_entry(name)
            except FileNotFoundError:
                remaining -= 1
        try:
            if remaining < 0:
                raise ValueError("the pull alone exceeds the directory limit")
            # The underlying bound includes nonregular entries too, even though
            # the registry never opens them. Reserve additions before scanning.
            font_regular_stats(directory, remaining)
        except ValueError as error:
            remedy = (
                "Run 'metab cache clean --fonts --apply' to clear downloads, then retry."
                if area == BLOBS_DIRNAME
                else "Back up edits and run 'metab font remove <id>' for an unused set, then retry."
            )
            raise OSError(
                f"{relative} would exceed its limit of {limit} entries. {remedy}"
            ) from error


def referenced_blob_digests(
    cache_root: Path | None = None, *, storage: FontCacheStorage | None = None
) -> set[str] | None:
    """Return all manifest references, or None if any part of the scan failed."""

    backend = _resolve_storage(storage)
    base = _resolve_cache_root(cache_root, storage=backend)
    digests: set[str] = set()
    try:
        with backend.open_directory(
            base, f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}", shared="keep"
        ) as directory:
            names = font_regular_stats(directory, MAX_FONTSET_FILES)
    except STORAGE_REFUSAL_ERRORS:
        return None
    for name in names:
        if not name.endswith(".yml"):
            continue
        stem = name[:-4]
        if FONTSET_ID_RE.fullmatch(stem) is None:
            continue
        manifest = read_manifest(base, stem, storage=backend)
        if manifest is None:
            return None
        for face in manifest.faces:
            digests.add(face.sha256)
    return digests


def _sweep_unreferenced_blobs_unlocked(base: Path, *, storage: FontCacheStorage) -> tuple[str, ...]:
    blobs_rel = f"{FONTS_DIRNAME}/{BLOBS_DIRNAME}"
    keep = referenced_blob_digests(base, storage=storage)
    if keep is None:
        log.warning(
            "Kept cached fonts because some manifests could not be verified. "
            "Restore access and run 'metab font pull <id> --force' to retry cleanup."
        )
        return ()
    swept: list[str] = []
    for name in _list_regular_names(base, blobs_rel, storage=storage):
        if not name.endswith(".woff2"):
            continue
        digest = name[:-6]
        if SHA256_HEX_RE.fullmatch(digest) is None or digest in keep:
            continue
        if _unlink_regular_in_dir(base, blobs_rel, name, storage=storage):
            swept.append(digest)
    return tuple(swept)


def sweep_unreferenced_blobs(
    cache_root: Path | None = None, *, storage: FontCacheStorage | None = None
) -> tuple[str, ...]:
    """Remove any `.woff2` file in `fonts/blobs/` no longer referenced by a manifest."""

    backend = _resolve_storage(storage)
    base = _resolve_cache_root(cache_root, storage=backend)
    if not _directory_exists(base, f"{FONTS_DIRNAME}/{BLOBS_DIRNAME}", storage=backend):
        return ()
    with font_store_lock(base, storage=backend):
        return _sweep_unreferenced_blobs_unlocked(base, storage=backend)


def _dump_fontset_yaml(fontset: Fontset) -> str:
    payload = fontset.model_dump(mode="json", exclude_none=True)
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


def _dump_manifest_yaml(manifest: FontsetManifest) -> str:
    payload = manifest.model_dump(mode="json", exclude_none=True)
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


def _encode_manifest(manifest: FontsetManifest) -> bytes:
    """Check the exact bytes both verification and rollback must be able to read."""

    data = _dump_manifest_yaml(manifest).encode("utf-8")
    if len(data) > MANIFEST_MAX_BYTES:
        raise PrivateFileTooLargeError(
            f"Resolved manifest for {manifest.fontset_id!r} exceeds {MANIFEST_MAX_BYTES} bytes. "
            "Reduce the number of faces or shorten the Unicode ranges and retry."
        )
    return data


def packaged_yaml_digest(content: str | bytes) -> str:
    """Return a canonical SHA-256 digest of a packaged built-in fontset YAML document."""

    raw = content.encode("utf-8") if isinstance(content, str) else content
    normalized = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n").strip()
    return hashlib.sha256(normalized).hexdigest()


@dataclass(frozen=True, slots=True)
class _InstalledCopy:
    path: Path
    device: int
    inode: int
    changed_ns: int
    raw: bytes


def _installed_copy(
    base: Path, fontset_id: str, *, storage: FontCacheStorage
) -> _InstalledCopy | None:
    """Capture the winning override. A failed check is never permission to replace it."""

    installed_rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"
    with storage.open_directory(base, installed_rel, shared="keep") as directory:
        for suffix in INSTALLED_SUFFIXES:
            name = f"{fontset_id}{suffix}"
            try:
                before = directory.stat_entry(name)
            except FileNotFoundError:
                continue
            rel = f"{installed_rel}/{name}"
            raw = storage.read_file_bounded(base, rel, max_bytes=FONTSET_MAX_BYTES, shared="keep")
            after = directory.stat_entry(name)
            if not os.path.samestat(before, after) or before.st_ctime_ns != after.st_ctime_ns:
                raise OSError(f"fontset {fontset_id!r} changed while it was read")
            return _InstalledCopy(base / rel, after.st_dev, after.st_ino, after.st_ctime_ns, raw)
    return None


def _materialize_installed_unlocked(
    base: Path,
    fontset: Fontset,
    *,
    source_yaml_text: str | None,
    overwrite_installed: bool,
    storage: FontCacheStorage,
) -> _InstalledCopy:
    installed_rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"
    storage.ensure_directory(base, installed_rel)
    _require_capacity(base, INSTALLED_DIRNAME, {f"{fontset.id}.fontset.yml"}, storage=storage)
    yaml_body = source_yaml_text if source_yaml_text is not None else _dump_fontset_yaml(fontset)
    rel = f"{installed_rel}/{fontset.id}.fontset.yml"
    data = yaml_body.encode("utf-8")
    # Only explicit replacements own existing names, including sibling variants.
    # An editor can save even after the temporary has been synced.
    try:
        storage.write_file_atomic(base, rel, data, replace=overwrite_installed)
    except FileExistsError as error:
        raise OSError(f"fontset {fontset.id!r} changed during the pull. Retry.") from error
    installed = _installed_copy(base, fontset.id, storage=storage)
    if installed is None or installed.path != base / rel or installed.raw != data:
        raise OSError(f"fontset {fontset.id!r} changed during the pull. Retry.")
    if overwrite_installed:
        for suffix in INSTALLED_SUFFIXES[1:]:
            _unlink_regular_in_dir(base, installed_rel, f"{fontset.id}{suffix}", storage=storage)
    return installed


def _publish_pull_unlocked(
    base: Path,
    fontset: Fontset,
    *,
    installed: _InstalledCopy | None,
    previous: bytes | None,
    manifest_bytes: bytes | None,
    materialize: bool,
    overwrite_installed: bool,
    source_yaml_text: str | None,
    storage: FontCacheStorage,
) -> Path | None:
    """Commit a hit or download under the pull and store locks, before any sweep."""

    changed = f"fontset {fontset.id!r} changed during the pull. Retry."
    if _installed_copy(base, fontset.id, storage=storage) != installed or (
        _manifest_bytes(base, fontset.id, storage=storage) != previous
    ):
        raise OSError(changed)
    if materialize:
        installed = _materialize_installed_unlocked(
            base,
            fontset,
            source_yaml_text=source_yaml_text,
            overwrite_installed=overwrite_installed,
            storage=storage,
        )
    if manifest_bytes is not None:
        name = f"{fontset.id}.yml"
        directory = f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}"
        rel = f"{directory}/{name}"
        if _manifest_bytes(base, fontset.id, storage=storage) != previous:
            raise OSError(changed)
        # Manifests have a single writer under the store lock. Definitions
        # don't. Validate after the rename, restoring the offline mapping
        # if an editor saved during the write or the directory sync failed.
        try:
            storage.write_file_atomic(base, rel, manifest_bytes, replace=previous is not None)
            if _manifest_bytes(base, fontset.id, storage=storage) != manifest_bytes or (
                _installed_copy(base, fontset.id, storage=storage) != installed
            ):
                raise OSError(changed)
        except FileExistsError as error:
            raise OSError(changed) from error
        except STORAGE_REFUSAL_ERRORS:
            if (
                previous != manifest_bytes
                and _manifest_bytes(base, fontset.id, storage=storage) == manifest_bytes
            ):
                if previous is None:
                    with storage.open_directory(base, directory, shared="keep") as handle:
                        handle.unlink_regular(name)
                else:
                    storage.write_file_atomic(base, rel, previous)
            raise
    return installed.path if installed is not None else None


def save_fontset_yaml(
    fontset: Fontset,
    *,
    cache_root: Path | None = None,
    source_yaml_text: str | None = None,
    storage: FontCacheStorage | None = None,
) -> Path:
    """Atomically write ``fonts/installed/<id>.fontset.yml`` under the cache locks.

    Removes sibling ``.fontset.yaml`` / ``.fontset.json`` files via verified ``dir_fd``
    regular-file unlinks and ensures ``CACHEDIR.TAG`` exists on the cache root.
    """

    backend = _resolve_storage(storage)
    base = _ensure_cache_root_tag(cache_root, storage=backend)
    with (
        _fontset_pull_lock(base, fontset.id, storage=backend),
        font_store_lock(base, storage=backend),
    ):
        return _materialize_installed_unlocked(
            base,
            fontset,
            source_yaml_text=source_yaml_text,
            overwrite_installed=True,
            storage=backend,
        ).path


def pull_fontset(
    fontset: Fontset,
    *,
    cache_root: Path | None = None,
    source_yaml_text: str | None = None,
    packaged_sha256: str | None = None,
    materialize_installed: bool = True,
    overwrite_installed: bool = False,
    require_installed: bool = False,
    force: bool = False,
    allow_loopback: bool = False,
    fetch_bytes: FetchBytesFn | None = None,
    is_offline: OfflineCheck = is_manual_offline,
    storage: FontCacheStorage | None = None,
) -> PullResult:
    """Download `.woff2` blobs for *fontset* into `fonts/blobs/`, write manifest & editable YAML.

    Idempotent: when an existing manifest matches ``fontset.sources_digest()`` and every
    referenced blob is already present on disk (and *force* is False), no network request
    is issued. A normal pull can create an editable definition but never replaces one.
    Set ``require_installed`` when pulling from an installed definition so a concurrent
    removal cancels the download instead of reinstalling the stale selection.
    The registry serves upgraded built-ins while the installed file still matches its
    original ``packaged_sha256``. Explicit resets and imports replace that file.
    """

    backend = _resolve_storage(storage)

    if fontset.delivery == "system":
        installed: Path | None = None
        swept: tuple[str, ...] = ()
        if materialize_installed and overwrite_installed:
            base = _ensure_cache_root_tag(cache_root, storage=backend)
            manifests_rel = f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}"
            with (
                _fontset_pull_lock(base, fontset.id, storage=backend),
                font_store_lock(base, storage=backend),
            ):
                installed = _materialize_installed_unlocked(
                    base,
                    fontset,
                    source_yaml_text=source_yaml_text,
                    overwrite_installed=True,
                    storage=backend,
                ).path
                if _unlink_regular_in_dir(
                    base, manifests_rel, f"{fontset.id}.yml", storage=backend
                ):
                    swept = _sweep_unreferenced_blobs_unlocked(base, storage=backend)
        return PullResult(
            fontset_id=fontset.id,
            status="system",
            downloaded_bytes=0,
            total_bytes=0,
            face_count=0,
            manifest_path=None,
            installed_path=installed,
            swept_blobs=swept,
        )

    base = _ensure_cache_root_tag(cache_root, storage=backend)
    blobs_rel = f"{FONTS_DIRNAME}/{BLOBS_DIRNAME}"
    manifests_rel = f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}"
    installed_rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"

    with _fontset_pull_lock(base, fontset.id, storage=backend):
        backend.ensure_directory(base, blobs_rel)
        backend.ensure_directory(base, installed_rel)
        backend.ensure_directory(base, manifests_rel)

        expected_digest = fontset.sources_digest()
        previous = _manifest_bytes(base, fontset.id, storage=backend)
        existing = parse_manifest_bytes(previous, fontset.id) if previous is not None else None
        installed_copy = _installed_copy(base, fontset.id, storage=backend)
        if require_installed and installed_copy is None:
            raise OSError(f"fontset {fontset.id!r} was removed before the pull. Retry.")
        inst_path = installed_copy.path if installed_copy else None
        inst_digest = packaged_yaml_digest(installed_copy.raw) if installed_copy else None
        is_untouched_builtin = (
            packaged_sha256 is not None
            and existing is not None
            and existing.packaged_sha256 is not None
            and inst_digest is not None
            and inst_digest == existing.packaged_sha256
        )
        # A stock selection can outlive the registry scan that chose it. If
        # there's now an override, keep its offline manifest as well as its YAML.
        if (
            packaged_sha256 is not None
            and not overwrite_installed
            and inst_digest is not None
            and inst_digest != packaged_sha256
            and not is_untouched_builtin
        ):
            raise OSError(
                f"fontset {fontset.id!r} has an installed override. "
                "Check the installed definition and retry the pull."
            )
        if packaged_sha256 is None and not overwrite_installed and installed_copy is not None:
            try:
                selected = parse_fontset_text(
                    installed_copy.raw.decode("utf-8-sig"), allow_loopback=allow_loopback
                )
            except ValueError as error:
                raise OSError(f"fontset {fontset.id!r} changed before the pull. Retry.") from error
            if selected != fontset:
                raise OSError(f"fontset {fontset.id!r} changed before the pull. Retry.")
        needs_materialize = materialize_installed and (overwrite_installed or inst_path is None)
        # The digest identifies the editable bytes we originally installed.
        # Advancing it on upgrade would turn an untouched copy into an override.
        origin = existing.packaged_sha256 if existing is not None else None
        if needs_materialize or (inst_digest is not None and inst_digest == packaged_sha256):
            origin = packaged_sha256
        if (
            not force
            and existing is not None
            and existing.sources_digest == expected_digest
            and manifest_blobs_present(base, existing, storage=backend)
        ):
            if needs_materialize or origin != existing.packaged_sha256:
                updated = None
                if origin != existing.packaged_sha256:
                    updated = _encode_manifest(
                        existing.model_copy(update={"packaged_sha256": origin})
                    )
                with font_store_lock(base, storage=backend):
                    inst_path = _publish_pull_unlocked(
                        base,
                        fontset,
                        installed=installed_copy,
                        previous=previous,
                        manifest_bytes=updated,
                        materialize=needs_materialize,
                        source_yaml_text=source_yaml_text,
                        overwrite_installed=overwrite_installed,
                        storage=backend,
                    )
            total = sum(face.size_bytes for face in existing.faces)
            return PullResult(
                fontset_id=fontset.id,
                status="cached",
                downloaded_bytes=0,
                total_bytes=total,
                face_count=len(existing.faces),
                manifest_path=manifest_path(base, fontset.id, storage=backend),
                installed_path=inst_path,
            )

        # The entry may have been a hit before we acquired the pull lock.
        require_font_network(is_offline)
        downloaded = download_fontset_faces(
            fontset,
            allow_loopback=allow_loopback,
            fetch_bytes=fetch_bytes,
            is_offline=is_offline,
        )

        # An override's Unicode range expands into every resolved face. A
        # bounded definition can therefore produce an unreadable manifest.
        # Serialize it once before publishing any part of the download.
        resolved = [
            ResolvedFontFace(
                role=face.role,
                override_index=face.override_index,
                weight=face.weight,
                style=face.style,
                unicode_range=face.unicode_range,
                stretch=face.stretch,
                sha256=face.sha256,
                size_bytes=len(face.data),
                source_url=face.source_url,
            )
            for face in downloaded
        ]
        manifest_bytes = _encode_manifest(
            FontsetManifest(
                fontset_id=fontset.id,
                sources_digest=expected_digest,
                packaged_sha256=origin,
                pulled_at=_utc_now(),
                faces=resolved,
            )
        )

        # Serialize blob publication, manifest commit, installed YAML write, and orphan sweep
        # under the short store lock so a concurrent pull/remove of another fontset can never
        # sweep freshly written blobs before their manifest lands.
        with font_store_lock(base, storage=backend):
            backend.ensure_directory(base, blobs_rel)
            backend.ensure_directory(base, installed_rel)
            backend.ensure_directory(base, manifests_rel)

            # Preflight the entire download before publishing even one new
            # blob. Another set may have claimed the last slot during the fetch.
            if needs_materialize:
                _require_capacity(
                    base, INSTALLED_DIRNAME, {f"{fontset.id}.fontset.yml"}, storage=backend
                )
            _require_capacity(base, MANIFESTS_DIRNAME, {f"{fontset.id}.yml"}, storage=backend)
            _require_capacity(
                base,
                BLOBS_DIRNAME,
                {f"{face.sha256}.woff2" for face in downloaded},
                storage=backend,
            )
            published: set[str] = set()
            new_bytes = 0
            for face in downloaded:
                blob_name = f"{face.sha256}.woff2"
                if blob_name not in published:
                    with backend.open_directory(base, blobs_rel, shared="keep") as directory:
                        valid = (
                            not force
                            and read_verified_blob(directory, face.sha256, len(face.data))
                            is not None
                        )
                    if not valid:
                        backend.write_file_atomic(base, f"{blobs_rel}/{blob_name}", face.data)
                        new_bytes += len(face.data)
                    published.add(blob_name)

            m_rel = f"{manifests_rel}/{fontset.id}.yml"
            inst_path = _publish_pull_unlocked(
                base,
                fontset,
                installed=installed_copy,
                previous=previous,
                manifest_bytes=manifest_bytes,
                materialize=needs_materialize,
                source_yaml_text=source_yaml_text,
                overwrite_installed=overwrite_installed,
                storage=backend,
            )

            swept = _sweep_unreferenced_blobs_unlocked(base, storage=backend)

        total_bytes = sum(face.size_bytes for face in resolved)
        return PullResult(
            fontset_id=fontset.id,
            status="cached",
            downloaded_bytes=new_bytes,
            total_bytes=total_bytes,
            face_count=len(resolved),
            manifest_path=base / m_rel,
            installed_path=inst_path,
            swept_blobs=swept,
        )


def remove_fontset(
    fontset_id: str,
    *,
    cache_root: Path | None = None,
    storage: FontCacheStorage | None = None,
) -> RemoveResult:
    """Remove a fontset's manifest and installed YAML, sweeping unreferenced blobs."""

    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        raise ValueError(f"invalid fontset id: {fontset_id!r}")
    backend = _resolve_storage(storage)
    base = _resolve_cache_root(cache_root, storage=backend)
    if not _directory_exists(base, FONTS_DIRNAME, storage=backend):
        return RemoveResult(
            fontset_id=fontset_id,
            removed_manifest=False,
            removed_installed=False,
            swept_blobs=(),
        )
    manifests_rel = f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}"
    installed_rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"
    with (
        _fontset_pull_lock(base, fontset_id, storage=backend),
        font_store_lock(base, storage=backend),
    ):
        removed_manifest = _unlink_regular_in_dir(
            base, manifests_rel, f"{fontset_id}.yml", storage=backend
        )
        removed_installed = False
        for suffix in INSTALLED_SUFFIXES:
            if _unlink_regular_in_dir(
                base, installed_rel, f"{fontset_id}{suffix}", storage=backend
            ):
                removed_installed = True
        swept = (
            _sweep_unreferenced_blobs_unlocked(base, storage=backend)
            if (removed_manifest or removed_installed)
            else ()
        )
    return RemoveResult(
        fontset_id=fontset_id,
        removed_manifest=removed_manifest,
        removed_installed=removed_installed,
        swept_blobs=swept,
    )
