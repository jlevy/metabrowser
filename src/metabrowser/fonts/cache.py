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
import hashlib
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

from metabrowser.fonts.downloader import FetchBytesFn, download_fontset_faces
from metabrowser.fonts.schema import (
    FONTSET_ID_RE,
    FONTSET_MAX_BYTES,
    MANIFEST_MAX_BYTES,
    SHA256_HEX_RE,
    Fontset,
    FontsetManifest,
    ResolvedFontFace,
)
from metabrowser.home import (
    CACHEDIR_TAG_CONTENT,
    CACHEDIR_TAG_PATH,
    PrivateFileTooLargeError,
    PrivateStorageError,
    application_cache,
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

# Matches `metabrowser.cache.paths.FONTS` without importing `metabrowser.cache.*`, so
# ordinary local folder browsing keeps repository-cache modules unloaded.
FONTS_DIRNAME: Final = "fonts"
BLOBS_DIRNAME: Final = "blobs"
INSTALLED_DIRNAME: Final = "installed"
MANIFESTS_DIRNAME: Final = "manifests"
LOCKS_DIRNAME: Final = "locks"
INSTALLED_SUFFIXES: Final[tuple[str, ...]] = (".fontset.yml", ".fontset.yaml", ".fontset.json")
_STORE_LOCK_NAME: Final = "_store.lock"
_PRIVATE_DIR_MODE: Final = 0o700
_PRIVATE_FILE_MODE: Final = 0o600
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


@runtime_checkable
class FontCacheDirectory(Protocol):
    """Minimal verified-directory handle yielded by :meth:`FontCacheStorage.open_directory`."""

    def open(self, name: str, flags: int) -> int:
        """Open regular file *name* inside this directory, returning a file descriptor."""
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

    def write_file_atomic(self, base: Path, relative_path: str, data: bytes) -> None:
        """Atomically publish *data* to *relative_path* below *base*."""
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

    def write_file_atomic(self, base: Path, relative_path: str, data: bytes) -> None:
        write_private_file_atomic(base, relative_path, data)

    def ensure_cachedir_tag(self, base: Path) -> None:
        ensure_private_directory(base, "")
        try:
            read_private_file_bounded(
                base, CACHEDIR_TAG_PATH, max_bytes=len(CACHEDIR_TAG_CONTENT) + 64, shared="keep"
            )
        except FileNotFoundError:
            write_private_file_atomic(base, CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT)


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


class _StdlibFontCacheDirectory:
    """POSIX directory-descriptor handle for :class:`StdlibFontCacheStorage`."""

    __slots__ = ("_dfd", "_dir_path")

    def __init__(self, dfd: int | None, dir_path: Path) -> None:
        self._dfd = dfd
        self._dir_path = dir_path

    def open(self, name: str, flags: int) -> int:
        if "/" in name or "\\" in name or "\x00" in name or name in ("", ".", ".."):
            raise ValueError("directory entry name must be a single path component")
        open_flags = flags
        if hasattr(os, "O_NOFOLLOW"):
            open_flags |= os.O_NOFOLLOW
        if self._dfd is not None and os.open in os.supports_dir_fd:
            fd = os.open(name, open_flags, _PRIVATE_FILE_MODE, dir_fd=self._dfd)
        else:
            fd = os.open(self._dir_path / name, open_flags, _PRIVATE_FILE_MODE)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise OSError(f"{name!r} is not a regular file")
        except BaseException:
            os.close(fd)
            raise
        return fd


class StdlibFontCacheStorage:
    """Lightweight stdlib-only :class:`FontCacheStorage` with no `metabrowser.home` dependency.

    Uses owner-only modes (`0o700` directories, `0o600` files), `O_NOFOLLOW` where available,
    bounded descriptor reads, and atomic temporary-file replacement.
    """

    def __init__(self, default_root: Path | None = None) -> None:
        self._default_root = default_root

    def default_cache_root(self) -> Path:
        if self._default_root is not None:
            return self._default_root
        override = os.environ.get(_STDLIB_CACHE_DIR_ENV, "").strip()
        if override:
            return Path(override).expanduser()
        xdg = os.environ.get("XDG_CACHE_HOME", "").strip()
        if xdg:
            return Path(xdg).expanduser() / "metabrowser"
        return Path.home() / ".cache" / "metabrowser"

    def ensure_directory(self, base: Path, relative_path: str = "") -> Path:
        parts = _validate_relative_path(relative_path, allow_root=True)
        current = base
        if not current.exists():
            current.mkdir(mode=_PRIVATE_DIR_MODE, parents=True, exist_ok=True)
            with contextlib.suppress(OSError):
                os.chmod(current, _PRIVATE_DIR_MODE)
        elif current.is_symlink() or not current.is_dir():
            raise OSError("cache root must be a real directory")
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise OSError("cache directory path must not traverse a symlink")
            if not current.exists():
                current.mkdir(mode=_PRIVATE_DIR_MODE, exist_ok=True)
                with contextlib.suppress(OSError):
                    os.chmod(current, _PRIVATE_DIR_MODE)
            elif not current.is_dir():
                raise OSError("cache directory path component is not a directory")
        return current

    @contextlib.contextmanager
    def open_directory(
        self,
        base: Path,
        relative_path: str,
        *,
        shared: SharedStoragePolicy = "repair",
    ) -> Generator[FontCacheDirectory]:
        del shared
        target = _resolve_under_base(base, relative_path, allow_root=True)
        flags = os.O_RDONLY
        if hasattr(os, "O_DIRECTORY"):
            flags |= os.O_DIRECTORY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        if hasattr(os, "O_DIRECTORY"):
            dfd = os.open(target, flags)
            try:
                yield _StdlibFontCacheDirectory(dfd, target)
            finally:
                os.close(dfd)
        else:
            st = os.lstat(target)
            if not stat.S_ISDIR(st.st_mode):
                raise NotADirectoryError(str(target))
            yield _StdlibFontCacheDirectory(None, target)

    def open_file(
        self,
        base: Path,
        relative_path: str,
        flags: int,
        *,
        shared: SharedStoragePolicy = "repair",
    ) -> int:
        del shared
        target = _resolve_under_base(base, relative_path, allow_root=False)
        open_flags = flags
        if hasattr(os, "O_NOFOLLOW"):
            open_flags |= os.O_NOFOLLOW
        fd = os.open(target, open_flags, _PRIVATE_FILE_MODE)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise OSError("cache entry is not a regular file")
        except BaseException:
            os.close(fd)
            raise
        return fd

    def read_file_bounded(
        self,
        base: Path,
        relative_path: str,
        *,
        max_bytes: int,
        shared: SharedStoragePolicy = "repair",
    ) -> bytes:
        flags = os.O_RDONLY
        if hasattr(os, "O_NONBLOCK"):
            flags |= os.O_NONBLOCK
        fd = self.open_file(base, relative_path, flags, shared=shared)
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

    def write_file_atomic(self, base: Path, relative_path: str, data: bytes) -> None:
        target = _resolve_under_base(base, relative_path, allow_root=False)
        parent = target.parent
        tmp_name = f".{target.name}.{secrets.token_hex(8)}.tmp"
        tmp_path = parent / tmp_name
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(tmp_path, flags, _PRIVATE_FILE_MODE)
        try:
            try:
                _write_all_fd(fd, data)
                os.fsync(fd)
            finally:
                os.close(fd)
            os.replace(tmp_path, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)
            raise

    def ensure_cachedir_tag(self, base: Path) -> None:
        self.ensure_directory(base, "")
        try:
            self.read_file_bounded(
                base, CACHEDIR_TAG_PATH, max_bytes=len(CACHEDIR_TAG_CONTENT) + 64, shared="keep"
            )
        except FileNotFoundError:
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


@contextlib.contextmanager
def _open_verified_dir_fd(base: Path, rel_dir: str, *, storage: FontCacheStorage) -> Generator[int]:
    """Open *rel_dir* below *base* after verifying directory trust via *storage*."""

    with storage.open_directory(base, rel_dir, shared="keep"):
        target = base / rel_dir
        flags = os.O_RDONLY
        if hasattr(os, "O_DIRECTORY"):
            flags |= os.O_DIRECTORY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        dfd = os.open(target, flags)
        try:
            yield dfd
        finally:
            os.close(dfd)


def _unlink_regular_in_dir(
    base: Path, rel_dir: str, name: str, *, storage: FontCacheStorage
) -> bool:
    """Unlink *name* inside verified *rel_dir* only if it is a regular file (never a symlink)."""

    try:
        with _open_verified_dir_fd(base, rel_dir, storage=storage) as dfd:
            st = os.stat(name, dir_fd=dfd, follow_symlinks=False)
            if not stat.S_ISREG(st.st_mode):
                return False
            os.unlink(name, dir_fd=dfd)
            return True
    except STORAGE_REFUSAL_ERRORS:
        return False


def _list_regular_names(base: Path, rel_dir: str, *, storage: FontCacheStorage) -> list[str]:
    """List regular file names in verified *rel_dir* without following symlinks."""

    try:
        with _open_verified_dir_fd(base, rel_dir, storage=storage) as dfd:
            names: list[str] = []
            for entry_name in sorted(os.listdir(dfd)):
                try:
                    st = os.stat(entry_name, dir_fd=dfd, follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode):
                    names.append(entry_name)
            return names
    except STORAGE_REFUSAL_ERRORS:
        return []


@contextlib.contextmanager
def _named_lock(
    cache_root: Path | None, lock_name: str, *, storage: FontCacheStorage
) -> Generator[None]:
    """Thread + POSIX `flock` lock on `fonts/locks/<lock_name>` using *storage*."""

    base = _resolve_cache_root(cache_root, storage=storage)
    locks_rel = f"{FONTS_DIRNAME}/{LOCKS_DIRNAME}"
    locks_root = storage.ensure_directory(base, locks_rel)
    key = (str(locks_root.resolve()), lock_name)
    with _IN_PROCESS_LOCKS_GUARD:
        thread_lock = _IN_PROCESS_LOCKS.setdefault(key, threading.Lock())
    with thread_lock:
        lock_rel = f"{locks_rel}/{lock_name}"
        fd: int | None = None
        for _ in range(3):
            storage.ensure_directory(base, locks_rel)
            candidate_fd = storage.open_file(base, lock_rel, os.O_CREAT | os.O_RDWR)
            if fcntl is not None:
                fcntl.flock(candidate_fd, fcntl.LOCK_EX)
            try:
                path_st = os.lstat(base / lock_rel)
                fd_st = os.fstat(candidate_fd)
            except OSError:
                if fcntl is not None:
                    with contextlib.suppress(OSError):
                        fcntl.flock(candidate_fd, fcntl.LOCK_UN)
                os.close(candidate_fd)
                continue
            if path_st.st_dev == fd_st.st_dev and path_st.st_ino == fd_st.st_ino:
                fd = candidate_fd
                break
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(candidate_fd, fcntl.LOCK_UN)
            os.close(candidate_fd)
        if fd is None:
            raise OSError(f"could not stabilize font cache lock {lock_name!r}")
        try:
            yield
        finally:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(fd, fcntl.LOCK_UN)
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
def _store_lock(cache_root: Path | None, *, storage: FontCacheStorage) -> Generator[None]:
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
    rel = f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}/{fontset_id}.yml"
    try:
        raw_bytes = backend.read_file_bounded(
            base, rel, max_bytes=MANIFEST_MAX_BYTES, shared="keep"
        )
        raw = raw_bytes.decode("utf-8")
    except (*STORAGE_REFUSAL_ERRORS, UnicodeDecodeError):
        return None
    try:
        parsed = parse_yaml_text(raw)
        if not isinstance(parsed, dict):
            return None
        manifest = FontsetManifest.model_validate(parsed)
    except (ValueError, ValidationError):
        return None
    if manifest.fontset_id != fontset_id:
        return None
    return manifest


def manifest_blobs_present(
    cache_root: Path | None,
    manifest: FontsetManifest,
    *,
    storage: FontCacheStorage | None = None,
) -> bool:
    """Return True when every `.woff2` blob referenced by *manifest* is a verified regular file."""

    backend = _resolve_storage(storage)
    base = _resolve_cache_root(cache_root, storage=backend)
    blobs_rel = f"{FONTS_DIRNAME}/{BLOBS_DIRNAME}"
    read_flags = os.O_RDONLY
    if hasattr(os, "O_NONBLOCK"):
        read_flags |= os.O_NONBLOCK
    try:
        with backend.open_directory(base, blobs_rel, shared="keep") as pdir:
            for face in manifest.faces:
                fd = pdir.open(f"{face.sha256}.woff2", read_flags)
                os.close(fd)
    except STORAGE_REFUSAL_ERRORS:
        return False
    return True


def referenced_blob_digests(
    cache_root: Path | None = None, *, storage: FontCacheStorage | None = None
) -> set[str]:
    """Return every blob SHA-256 referenced by any valid manifest in `fonts/manifests/`."""

    backend = _resolve_storage(storage)
    base = _resolve_cache_root(cache_root, storage=backend)
    digests: set[str] = set()
    for name in _list_regular_names(base, f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}", storage=backend):
        if not name.endswith(".yml"):
            continue
        stem = name[:-4]
        if FONTSET_ID_RE.fullmatch(stem) is None:
            continue
        manifest = read_manifest(base, stem, storage=backend)
        if manifest is None:
            continue
        for face in manifest.faces:
            digests.add(face.sha256)
    return digests


def _sweep_unreferenced_blobs_unlocked(base: Path, *, storage: FontCacheStorage) -> tuple[str, ...]:
    blobs_rel = f"{FONTS_DIRNAME}/{BLOBS_DIRNAME}"
    keep = referenced_blob_digests(base, storage=storage)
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
    if not blobs_dir(base, storage=backend).exists():
        return ()
    with _store_lock(base, storage=backend):
        return _sweep_unreferenced_blobs_unlocked(base, storage=backend)


def _dump_fontset_yaml(fontset: Fontset) -> str:
    payload = fontset.model_dump(mode="json", exclude_none=True)
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


def _dump_manifest_yaml(manifest: FontsetManifest) -> str:
    payload = manifest.model_dump(mode="json", exclude_none=True)
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


def packaged_yaml_digest(content: str | bytes) -> str:
    """Return a canonical SHA-256 digest of a packaged built-in fontset YAML document."""

    raw = content.encode("utf-8") if isinstance(content, str) else content
    return hashlib.sha256(raw.strip()).hexdigest()


def _read_installed_digest(
    base: Path, inst_path: Path | None, *, storage: FontCacheStorage
) -> str | None:
    if inst_path is None:
        return None
    rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}/{inst_path.name}"
    try:
        raw = storage.read_file_bounded(base, rel, max_bytes=FONTSET_MAX_BYTES, shared="keep")
    except STORAGE_REFUSAL_ERRORS:
        return None
    return packaged_yaml_digest(raw)


def _existing_installed_path(
    base: Path, fontset_id: str, *, storage: FontCacheStorage
) -> Path | None:
    installed_rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"
    names = set(_list_regular_names(base, installed_rel, storage=storage))
    for suffix in INSTALLED_SUFFIXES:
        candidate = f"{fontset_id}{suffix}"
        if candidate in names:
            return base / installed_rel / candidate
    return None


def _materialize_installed_unlocked(
    base: Path,
    fontset: Fontset,
    *,
    source_yaml_text: str | None,
    overwrite_installed: bool,
    storage: FontCacheStorage,
) -> Path:
    installed_rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"
    storage.ensure_directory(base, installed_rel)
    existing = _existing_installed_path(base, fontset.id, storage=storage)
    if existing is not None and not overwrite_installed:
        return existing
    yaml_body = source_yaml_text if source_yaml_text is not None else _dump_fontset_yaml(fontset)
    rel = f"{installed_rel}/{fontset.id}.fontset.yml"
    storage.write_file_atomic(base, rel, yaml_body.encode("utf-8"))
    # Remove sibling .yaml / .json variants so they cannot shadow the canonical .yml file.
    for suffix in INSTALLED_SUFFIXES[1:]:
        _unlink_regular_in_dir(base, installed_rel, f"{fontset.id}{suffix}", storage=storage)
    return base / rel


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
    with _fontset_pull_lock(base, fontset.id, storage=backend), _store_lock(base, storage=backend):
        return _materialize_installed_unlocked(
            base,
            fontset,
            source_yaml_text=source_yaml_text,
            overwrite_installed=True,
            storage=backend,
        )


def pull_fontset(
    fontset: Fontset,
    *,
    cache_root: Path | None = None,
    source_yaml_text: str | None = None,
    packaged_sha256: str | None = None,
    materialize_installed: bool = True,
    overwrite_installed: bool = False,
    force: bool = False,
    allow_loopback: bool = False,
    fetch_bytes: FetchBytesFn | None = None,
    storage: FontCacheStorage | None = None,
) -> PullResult:
    """Download `.woff2` blobs for *fontset* into `fonts/blobs/`, write manifest & editable YAML.

    Idempotent: when an existing manifest matches ``fontset.sources_digest()`` and every
    referenced blob is already present on disk (and *force* is False), no network request
    is issued. Editable YAML under `fonts/installed/` is only materialized or overwritten
    after downloads succeed. When *packaged_sha256* is supplied for a built-in fontset and
    the existing file on disk still matches the previous manifest's ``packaged_sha256``
    (never edited by the user), the installed YAML auto-refreshes to the newer packaged
    built-in without requiring ``--reset``.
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
                _store_lock(base, storage=backend),
            ):
                installed = _materialize_installed_unlocked(
                    base,
                    fontset,
                    source_yaml_text=source_yaml_text,
                    overwrite_installed=True,
                    storage=backend,
                )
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
        existing = read_manifest(base, fontset.id, storage=backend)
        inst_path: Path | None = _existing_installed_path(base, fontset.id, storage=backend)
        inst_digest = _read_installed_digest(base, inst_path, storage=backend)
        is_untouched_builtin = (
            packaged_sha256 is not None
            and existing is not None
            and existing.packaged_sha256 is not None
            and inst_digest is not None
            and inst_digest == existing.packaged_sha256
        )
        should_overwrite = overwrite_installed or (
            is_untouched_builtin and inst_digest != packaged_sha256
        )
        if (
            not force
            and existing is not None
            and existing.sources_digest == expected_digest
            and manifest_blobs_present(base, existing, storage=backend)
        ):
            needs_materialize = materialize_installed and (should_overwrite or inst_path is None)
            # Record packaged_sha256 when materializing/refreshing a built-in OR when backfilling
            # a legacy manifest whose on-disk copy already matches the current packaged YAML.
            record_packaged = (
                packaged_sha256 is not None
                and existing.packaged_sha256 != packaged_sha256
                and (needs_materialize or inst_digest == packaged_sha256)
            )
            if needs_materialize or record_packaged:
                with _store_lock(base, storage=backend):
                    if needs_materialize:
                        inst_path = _materialize_installed_unlocked(
                            base,
                            fontset,
                            source_yaml_text=source_yaml_text,
                            overwrite_installed=should_overwrite,
                            storage=backend,
                        )
                    if record_packaged:
                        updated_manifest = existing.model_copy(
                            update={"packaged_sha256": packaged_sha256}
                        )
                        backend.write_file_atomic(
                            base,
                            f"{manifests_rel}/{fontset.id}.yml",
                            _dump_manifest_yaml(updated_manifest).encode("utf-8"),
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

        downloaded = download_fontset_faces(
            fontset,
            allow_loopback=allow_loopback,
            fetch_bytes=fetch_bytes,
        )

        # Serialize blob publication, manifest commit, installed YAML write, and orphan sweep
        # under the short store lock so a concurrent pull/remove of another fontset can never
        # sweep freshly written blobs before their manifest lands.
        with _store_lock(base, storage=backend):
            backend.ensure_directory(base, blobs_rel)
            backend.ensure_directory(base, installed_rel)
            backend.ensure_directory(base, manifests_rel)

            existing_blobs = set(_list_regular_names(base, blobs_rel, storage=backend))
            new_bytes = 0
            resolved: list[ResolvedFontFace] = []
            for face in downloaded:
                blob_name = f"{face.sha256}.woff2"
                if force or blob_name not in existing_blobs:
                    backend.write_file_atomic(base, f"{blobs_rel}/{blob_name}", face.data)
                    existing_blobs.add(blob_name)
                    new_bytes += len(face.data)
                resolved.append(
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
                )

            effective_packaged_sha256 = (
                packaged_sha256
                if packaged_sha256 is not None
                else (existing.packaged_sha256 if existing is not None else None)
            )
            new_manifest = FontsetManifest(
                fontset_id=fontset.id,
                sources_digest=expected_digest,
                packaged_sha256=effective_packaged_sha256,
                pulled_at=_utc_now(),
                faces=resolved,
            )
            m_rel = f"{manifests_rel}/{fontset.id}.yml"
            backend.write_file_atomic(
                base, m_rel, _dump_manifest_yaml(new_manifest).encode("utf-8")
            )

            inst_path = _existing_installed_path(base, fontset.id, storage=backend)
            if materialize_installed and (should_overwrite or inst_path is None):
                inst_path = _materialize_installed_unlocked(
                    base,
                    fontset,
                    source_yaml_text=source_yaml_text,
                    overwrite_installed=should_overwrite,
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
    if not font_cache_root(base, storage=backend).exists():
        return RemoveResult(
            fontset_id=fontset_id,
            removed_manifest=False,
            removed_installed=False,
            swept_blobs=(),
        )
    manifests_rel = f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}"
    installed_rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"
    with _fontset_pull_lock(base, fontset_id, storage=backend), _store_lock(base, storage=backend):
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
