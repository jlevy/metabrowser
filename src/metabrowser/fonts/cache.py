"""Content-addressed local font cache (`application_cache() / "fonts"`).

Layout under `<application_cache()>/fonts/`:

- `blobs/<64-hex-sha256>.woff2` — immutable, content-addressed, deduplicated font binaries
  (`0600` owner-only, written atomically via temp file + `os.replace`).
- `installed/<id>.fontset.yml` — editable fontset definitions (overrides packaged
  `builtin/<id>.fontset.yml` when present so users can tune weights/headings/URLs live).
- `manifests/<id>.yml` — resolved blob mapping and `sources_digest` per pulled fontset.
- `locks/<id>.lock` — per-fontset `flock` single-flight locks coalescing concurrent pulls.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import threading
from collections.abc import Generator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import yaml
from pydantic import ValidationError
from softschema.validate import parse_yaml_text

from metabrowser.fonts.downloader import FetchBytesFn, download_fontset_faces
from metabrowser.fonts.schema import (
    FONTSET_ID_RE,
    SHA256_HEX_RE,
    Fontset,
    FontsetManifest,
    ResolvedFontFace,
)
from metabrowser.home import (
    CACHEDIR_TAG_CONTENT,
    CACHEDIR_TAG_PATH,
    PRIVATE_DIRECTORY_MODE,
    PRIVATE_FILE_MODE,
    application_cache,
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

_IN_PROCESS_LOCKS_GUARD = threading.Lock()
_IN_PROCESS_LOCKS: dict[tuple[str, str], threading.Lock] = {}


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


@dataclass(frozen=True, slots=True)
class CleanFontsResult:
    """Outcome of :func:`clean_font_cache`."""

    removed_blobs: int
    removed_manifests: int
    removed_installed: int
    reclaimed_bytes: int


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ensure_private_dir(path: Path) -> Path:
    missing: list[Path] = []
    current = path
    while not current.exists() and current != current.parent:
        missing.append(current)
        current = current.parent
    for directory in reversed(missing):
        directory.mkdir(mode=PRIVATE_DIRECTORY_MODE, exist_ok=True)
        with contextlib.suppress(OSError):
            os.chmod(directory, PRIVATE_DIRECTORY_MODE)
    if path.exists():
        with contextlib.suppress(OSError):
            os.chmod(path, PRIVATE_DIRECTORY_MODE)
    return path


def _atomic_write_private_bytes(path: Path, data: bytes) -> None:
    _ensure_private_dir(path.parent)
    token = secrets.token_hex(8)
    tmp_path = path.parent / f".{path.name}.{token}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(tmp_path, flags, PRIVATE_FILE_MODE)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def _ensure_cache_root_tag(cache_root: Path | None) -> Path:
    base = cache_root if cache_root is not None else application_cache()
    _ensure_private_dir(base)
    tag_path = base / CACHEDIR_TAG_PATH
    if not tag_path.exists():
        _atomic_write_private_bytes(tag_path, CACHEDIR_TAG_CONTENT)
    return base


def font_cache_root(cache_root: Path | None = None) -> Path:
    """Return `<application_cache()>/fonts` without creating it on disk."""

    base = cache_root if cache_root is not None else application_cache()
    return base / FONTS_DIRNAME


def blobs_dir(cache_root: Path | None = None) -> Path:
    return font_cache_root(cache_root) / BLOBS_DIRNAME


def installed_dir(cache_root: Path | None = None) -> Path:
    return font_cache_root(cache_root) / INSTALLED_DIRNAME


def manifests_dir(cache_root: Path | None = None) -> Path:
    return font_cache_root(cache_root) / MANIFESTS_DIRNAME


def installed_fontset_path(cache_root: Path | None, fontset_id: str) -> Path:
    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        raise ValueError(f"invalid fontset id: {fontset_id!r}")
    return installed_dir(cache_root) / f"{fontset_id}.fontset.yml"


def manifest_path(cache_root: Path | None, fontset_id: str) -> Path:
    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        raise ValueError(f"invalid fontset id: {fontset_id!r}")
    return manifests_dir(cache_root) / f"{fontset_id}.yml"


def blob_path(cache_root: Path | None, sha256: str) -> Path:
    """Return `fonts/blobs/<sha256>.woff2` after validating the 64-hex digest."""

    if SHA256_HEX_RE.fullmatch(sha256) is None:
        raise ValueError("blob digest must be 64 lowercase hexadecimal characters")
    return blobs_dir(cache_root) / f"{sha256}.woff2"


@contextlib.contextmanager
def _fontset_pull_lock(cache_root: Path | None, fontset_id: str) -> Generator[None]:
    """Single-flight per-fontset lock (thread + POSIX flock) coalescing concurrent pulls."""

    root = _ensure_private_dir(font_cache_root(cache_root))
    locks_root = _ensure_private_dir(root / LOCKS_DIRNAME)
    key = (str(root.resolve()), fontset_id)
    with _IN_PROCESS_LOCKS_GUARD:
        thread_lock = _IN_PROCESS_LOCKS.setdefault(key, threading.Lock())
    with thread_lock:
        lock_file = locks_root / f"{fontset_id}.lock"
        fd = os.open(lock_file, os.O_CREAT | os.O_RDWR, PRIVATE_FILE_MODE)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)


def read_manifest(cache_root: Path | None, fontset_id: str) -> FontsetManifest | None:
    """Read and validate `fonts/manifests/<id>.yml`, or return `None` if absent/invalid."""

    path = manifest_path(cache_root, fontset_id)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        parsed = parse_yaml_text(raw)
        if not isinstance(parsed, dict):
            return None
        return FontsetManifest.model_validate(parsed)
    except (ValueError, ValidationError):
        return None


def manifest_blobs_present(cache_root: Path | None, manifest: FontsetManifest) -> bool:
    """Return True when every `.woff2` blob referenced by *manifest* exists on disk."""

    for face in manifest.faces:
        path = blob_path(cache_root, face.sha256)
        if not path.is_file():
            return False
    return True


def referenced_blob_digests(cache_root: Path | None = None) -> set[str]:
    """Return every blob SHA-256 referenced by any valid manifest in `fonts/manifests/`."""

    root = manifests_dir(cache_root)
    if not root.is_dir():
        return set()
    digests: set[str] = set()
    for path in root.iterdir():
        if path.suffix != ".yml" or not path.is_file():
            continue
        stem = path.stem
        if FONTSET_ID_RE.fullmatch(stem) is None:
            continue
        manifest = read_manifest(cache_root, stem)
        if manifest is None:
            continue
        for face in manifest.faces:
            digests.add(face.sha256)
    return digests


def sweep_unreferenced_blobs(cache_root: Path | None = None) -> tuple[str, ...]:
    """Remove any `.woff2` file in `fonts/blobs/` no longer referenced by a manifest."""

    root = blobs_dir(cache_root)
    if not root.is_dir():
        return ()
    keep = referenced_blob_digests(cache_root)
    swept: list[str] = []
    for entry in sorted(root.iterdir()):
        if entry.suffix != ".woff2" or not entry.is_file():
            continue
        digest = entry.stem
        if SHA256_HEX_RE.fullmatch(digest) is None or digest in keep:
            continue
        with contextlib.suppress(OSError):
            entry.unlink()
            swept.append(digest)
    return tuple(swept)


def _dump_fontset_yaml(fontset: Fontset) -> str:
    payload = fontset.model_dump(mode="json", exclude_none=True)
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


def _dump_manifest_yaml(manifest: FontsetManifest) -> str:
    payload = manifest.model_dump(mode="json", exclude_none=True)
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


def pull_fontset(
    fontset: Fontset,
    *,
    cache_root: Path | None = None,
    source_yaml_text: str | None = None,
    materialize_installed: bool = True,
    overwrite_installed: bool = False,
    force: bool = False,
    allow_loopback: bool = False,
    fetch_bytes: FetchBytesFn | None = None,
) -> PullResult:
    """Download `.woff2` blobs for *fontset* into `fonts/blobs/`, write manifest & editable YAML.

    Idempotent: when an existing manifest matches ``fontset.sources_digest()`` and every
    referenced blob is already present on disk (and *force* is False), no network request
    is issued.
    """

    if fontset.delivery == "system":
        return PullResult(
            fontset_id=fontset.id,
            status="system",
            downloaded_bytes=0,
            total_bytes=0,
            face_count=0,
            manifest_path=None,
            installed_path=None,
        )

    _ensure_cache_root_tag(cache_root)
    with _fontset_pull_lock(cache_root, fontset.id):
        _ensure_private_dir(blobs_dir(cache_root))
        _ensure_private_dir(installed_dir(cache_root))
        _ensure_private_dir(manifests_dir(cache_root))

        inst_path = installed_fontset_path(cache_root, fontset.id)
        if materialize_installed and (overwrite_installed or not inst_path.exists()):
            yaml_body = (
                source_yaml_text if source_yaml_text is not None else _dump_fontset_yaml(fontset)
            )
            _atomic_write_private_bytes(inst_path, yaml_body.encode("utf-8"))

        expected_digest = fontset.sources_digest()
        existing = read_manifest(cache_root, fontset.id)
        if (
            not force
            and existing is not None
            and existing.sources_digest == expected_digest
            and manifest_blobs_present(cache_root, existing)
        ):
            total = sum(face.size_bytes for face in existing.faces)
            return PullResult(
                fontset_id=fontset.id,
                status="cached",
                downloaded_bytes=0,
                total_bytes=total,
                face_count=len(existing.faces),
                manifest_path=manifest_path(cache_root, fontset.id),
                installed_path=inst_path if inst_path.is_file() else None,
            )

        downloaded = download_fontset_faces(
            fontset,
            allow_loopback=allow_loopback,
            fetch_bytes=fetch_bytes,
        )
        new_bytes = 0
        resolved: list[ResolvedFontFace] = []
        for face in downloaded:
            target = blob_path(cache_root, face.sha256)
            if not target.is_file():
                _atomic_write_private_bytes(target, face.data)
                new_bytes += len(face.data)
            resolved.append(
                ResolvedFontFace(
                    role=face.role,
                    weight=face.weight,
                    style=face.style,
                    unicode_range=face.unicode_range,
                    stretch=face.stretch,
                    sha256=face.sha256,
                    size_bytes=len(face.data),
                    source_url=face.source_url,
                )
            )

        new_manifest = FontsetManifest(
            fontset_id=fontset.id,
            sources_digest=expected_digest,
            pulled_at=_utc_now(),
            faces=resolved,
        )
        m_path = manifest_path(cache_root, fontset.id)
        _atomic_write_private_bytes(m_path, _dump_manifest_yaml(new_manifest).encode("utf-8"))
        swept = sweep_unreferenced_blobs(cache_root)
        total_bytes = sum(face.size_bytes for face in resolved)
        return PullResult(
            fontset_id=fontset.id,
            status="cached",
            downloaded_bytes=new_bytes,
            total_bytes=total_bytes,
            face_count=len(resolved),
            manifest_path=m_path,
            installed_path=inst_path if inst_path.is_file() else None,
            swept_blobs=swept,
        )


def remove_fontset(fontset_id: str, *, cache_root: Path | None = None) -> RemoveResult:
    """Remove a fontset's manifest and installed YAML, sweeping unreferenced blobs."""

    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        raise ValueError(f"invalid fontset id: {fontset_id!r}")
    removed_manifest = False
    removed_installed = False
    m_path = manifest_path(cache_root, fontset_id)
    if m_path.is_file():
        m_path.unlink()
        removed_manifest = True
    for suffix in (".fontset.yml", ".fontset.yaml", ".fontset.json"):
        candidate = installed_dir(cache_root) / f"{fontset_id}{suffix}"
        if candidate.is_file():
            candidate.unlink()
            removed_installed = True
    swept = sweep_unreferenced_blobs(cache_root)
    return RemoveResult(
        fontset_id=fontset_id,
        removed_manifest=removed_manifest,
        removed_installed=removed_installed,
        swept_blobs=swept,
    )


def font_cache_bytes(cache_root: Path | None = None) -> int:
    """Return total apparent bytes stored under `application_cache() / 'fonts'`."""

    root = font_cache_root(cache_root)
    if not root.is_dir():
        return 0
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            with contextlib.suppress(OSError):
                total += (Path(dirpath) / name).stat().st_size
    return total


def clean_font_cache(cache_root: Path | None = None) -> CleanFontsResult:
    """Remove all cached font blobs, manifests, and installed definitions cleanly."""

    removed_blobs = 0
    removed_manifests = 0
    removed_installed = 0
    reclaimed = 0
    for sub, counter in (
        (blobs_dir(cache_root), "blobs"),
        (manifests_dir(cache_root), "manifests"),
        (installed_dir(cache_root), "installed"),
    ):
        if not sub.is_dir():
            continue
        for entry in sub.iterdir():
            if not entry.is_file():
                continue
            with contextlib.suppress(OSError):
                size = entry.stat().st_size
                entry.unlink()
                reclaimed += size
                if counter == "blobs":
                    removed_blobs += 1
                elif counter == "manifests":
                    removed_manifests += 1
                else:
                    removed_installed += 1
    return CleanFontsResult(
        removed_blobs=removed_blobs,
        removed_manifests=removed_manifests,
        removed_installed=removed_installed,
        reclaimed_bytes=reclaimed,
    )
