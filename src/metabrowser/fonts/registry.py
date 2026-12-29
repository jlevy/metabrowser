"""Live-reloading registry merging curated built-in fontsets with editable cache files.

Lookup precedence:

1. `application_cache() / "fonts/installed/<id>.fontset.{yml,yaml,json}"` (user-edited
   override of a curated built-in OR a custom user-pulled fontset; `.fontset.yml` takes
   precedence over `.fontset.yaml` and `.fontset.json`)
2. Packaged built-in `src/metabrowser/data/fontsets/builtin/<id>.fontset.yml`

Every read checks `(mtime_ns, size, ino, ctime_ns)` on `fonts/installed/` and reads
through `metabrowser.home`'s bounded no-follow helpers so editing a weight, size,
heading, OpenType feature, or URL in a cached `.fontset.yml` takes effect on the very
next browser reload without restarting the server.
"""

from __future__ import annotations

import hashlib
import logging
import os
import stat
import threading
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final, Literal

from metabrowser.fonts.cache import (
    FONTS_DIRNAME,
    INSTALLED_DIRNAME,
    INSTALLED_SUFFIXES,
    MANIFESTS_DIRNAME,
    installed_dir,
    manifest_blobs_present,
    read_manifest,
)
from metabrowser.fonts.schema import (
    BUILTIN_FONTSETS_DIR,
    FONTSET_ID_RE,
    FONTSET_MAX_BYTES,
    MANIFEST_MAX_BYTES,
    Fontset,
    FontsetManifest,
    parse_fontset_text,
    validate_fontset_text,
)
from metabrowser.home import (
    PrivateFileTooLargeError,
    PrivateStorageError,
    application_cache,
    private_directory,
    read_private_file_bounded,
)

log = logging.getLogger(__name__)

# Unchanged default fontset so default Metabrowser rendering stays identical.
DEFAULT_FONTSET_ID: Final = "kpress"
BUILTIN_FONTSET_IDS: Final[tuple[str, ...]] = (
    "kpress",
    "hyperlegible",
    "noto",
    "public",
    "hanken",
    "system",
)
_SUFFIX_RANK: Final[dict[str, int]] = {
    suffix: index for index, suffix in enumerate(INSTALLED_SUFFIXES)
}

type FontsetStatus = Literal["system", "cached", "stale", "not_cached", "invalid"]


@dataclass(frozen=True, slots=True)
class _ParsedCacheEntry:
    mtime_ns: int
    size: int
    ino: int
    ctime_ns: int
    raw_bytes: bytes
    fontset: Fontset | None
    errors: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FontsetEntry:
    """Resolved state of one fontset in the registry."""

    id: str
    label: str
    description: str
    builtin: bool
    edited: bool
    status: FontsetStatus
    fontset: Fontset | None
    fallback: Fontset | None
    manifest: FontsetManifest | None
    installed_path: Path | None
    cached_bytes: int
    etag: str
    errors: tuple[str, ...] = ()

    @property
    def effective_fontset(self) -> Fontset | None:
        """Return the validated fontset, falling back to stock built-in if an edit is invalid."""

        return self.fontset if self.fontset is not None else self.fallback

    @property
    def css_url(self) -> str:
        return f"/api/fonts/fontsets/{self.id}.css?v={self.etag}"

    def to_api_dict(self) -> dict[str, object]:
        active = self.effective_fontset
        return {
            "id": self.id,
            "label": self.label,
            "description": self.description,
            "builtin": self.builtin,
            "edited": self.edited,
            "status": self.status,
            "delivery": active.delivery if active is not None else "cached",
            "cachedBytes": self.cached_bytes,
            "etag": self.etag,
            "cssUrl": self.css_url,
            "installedPath": str(self.installed_path) if self.installed_path is not None else None,
            "errors": list(self.errors),
            "fontset": active.model_dump(mode="json") if active is not None else None,
        }


@cache
def load_builtin_fontset_text(fontset_id: str) -> str:
    """Read the raw YAML of a packaged built-in fontset (`kpress`, `hyperlegible`, `noto`, `public`, `hanken`, `system`)."""

    if fontset_id not in BUILTIN_FONTSET_IDS:
        raise KeyError(f"unknown built-in fontset: {fontset_id!r}")
    path = BUILTIN_FONTSETS_DIR / f"{fontset_id}.fontset.yml"
    return path.read_text(encoding="utf-8")


@cache
def load_builtin_fontset(fontset_id: str) -> Fontset:
    """Parse and return a packaged built-in fontset."""

    return parse_fontset_text(load_builtin_fontset_text(fontset_id))


def _strip_installed_suffix(filename: str) -> tuple[str, str] | None:
    for suffix in INSTALLED_SUFFIXES:
        if filename.endswith(suffix):
            stem = filename[: -len(suffix)]
            if FONTSET_ID_RE.fullmatch(stem) is not None:
                return stem, suffix
    return None


def _compute_etag(definition_bytes: bytes, manifest_bytes: bytes, status: FontsetStatus) -> str:
    digest = hashlib.sha256()
    digest.update(status.encode("ascii"))
    digest.update(b"\0")
    digest.update(definition_bytes)
    digest.update(b"\0")
    digest.update(manifest_bytes)
    return digest.hexdigest()[:16]


class FontsetRegistry:
    """Live-reloading fontset registry backed by packaged built-ins and `fonts/installed/`."""

    def __init__(
        self,
        cache_root: Path | None = None,
        *,
        allow_loopback: bool = False,
    ) -> None:
        self._cache_root = cache_root
        self._allow_loopback = allow_loopback
        self._lock = threading.Lock()
        self._file_cache: dict[Path, _ParsedCacheEntry] = {}

    @property
    def cache_root(self) -> Path:
        return self._cache_root if self._cache_root is not None else application_cache()

    def _read_manifest_bytes(self, fontset_id: str) -> bytes:
        rel = f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}/{fontset_id}.yml"
        try:
            return read_private_file_bounded(
                self.cache_root, rel, max_bytes=MANIFEST_MAX_BYTES, shared="keep"
            )
        except (OSError, PrivateStorageError, PrivateFileTooLargeError):
            return b""

    def _read_installed_file(self, path: Path) -> _ParsedCacheEntry | None:
        try:
            st = os.lstat(path)
        except OSError:
            with self._lock:
                self._file_cache.pop(path, None)
            return None
        if not stat.S_ISREG(st.st_mode):
            with self._lock:
                self._file_cache.pop(path, None)
            return None
        with self._lock:
            cached = self._file_cache.get(path)
            if (
                cached is not None
                and cached.mtime_ns == st.st_mtime_ns
                and cached.size == st.st_size
                and cached.ino == st.st_ino
                and cached.ctime_ns == st.st_ctime_ns
            ):
                return cached
        if st.st_size > FONTSET_MAX_BYTES:
            entry = _ParsedCacheEntry(
                mtime_ns=st.st_mtime_ns,
                size=st.st_size,
                ino=st.st_ino,
                ctime_ns=st.st_ctime_ns,
                raw_bytes=b"",
                fontset=None,
                errors=(f"fontset file exceeds maximum size ({FONTSET_MAX_BYTES} bytes)",),
            )
        else:
            rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}/{path.name}"
            try:
                raw_bytes = read_private_file_bounded(
                    self.cache_root, rel, max_bytes=FONTSET_MAX_BYTES, shared="keep"
                )
                text = raw_bytes.decode("utf-8-sig")
            except FileNotFoundError:
                with self._lock:
                    self._file_cache.pop(path, None)
                return None
            except (
                OSError,
                UnicodeDecodeError,
                PrivateStorageError,
                PrivateFileTooLargeError,
            ) as error:
                entry = _ParsedCacheEntry(
                    mtime_ns=st.st_mtime_ns,
                    size=st.st_size,
                    ino=st.st_ino,
                    ctime_ns=st.st_ctime_ns,
                    raw_bytes=b"",
                    fontset=None,
                    errors=(f"cannot read fontset file: {error}",),
                )
            else:
                fontset, errors = validate_fontset_text(text, allow_loopback=self._allow_loopback)
                entry = _ParsedCacheEntry(
                    mtime_ns=st.st_mtime_ns,
                    size=st.st_size,
                    ino=st.st_ino,
                    ctime_ns=st.st_ctime_ns,
                    raw_bytes=raw_bytes if fontset is not None else b"",
                    fontset=fontset,
                    errors=tuple(errors),
                )
        with self._lock:
            self._file_cache[path] = entry
        return entry

    def _discover_installed(self) -> dict[str, Path]:
        base = self.cache_root
        rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"
        root = installed_dir(base)
        found: dict[str, tuple[int, Path]] = {}
        try:
            with private_directory(base, rel, shared="keep"):
                flags = os.O_RDONLY
                if hasattr(os, "O_DIRECTORY"):
                    flags |= os.O_DIRECTORY
                if hasattr(os, "O_NOFOLLOW"):
                    flags |= os.O_NOFOLLOW
                dfd = os.open(root, flags)
                try:
                    for name in sorted(os.listdir(dfd)):
                        parsed = _strip_installed_suffix(name)
                        if parsed is None:
                            continue
                        stem, suffix = parsed
                        try:
                            st = os.stat(name, dir_fd=dfd, follow_symlinks=False)
                        except OSError:
                            continue
                        if not stat.S_ISREG(st.st_mode):
                            continue
                        rank = _SUFFIX_RANK[suffix]
                        prev = found.get(stem)
                        if prev is None or rank < prev[0]:
                            found[stem] = (rank, root / name)
                finally:
                    os.close(dfd)
        except (OSError, PrivateStorageError):
            return {}
        return {stem: path for stem, (_rank, path) in found.items()}

    def _build_entry(
        self,
        fontset_id: str,
        *,
        builtin_model: Fontset | None,
        builtin_bytes: bytes | None,
        inst_path: Path | None,
    ) -> FontsetEntry | None:
        parsed_inst = self._read_installed_file(inst_path) if inst_path is not None else None
        is_builtin = builtin_model is not None

        if parsed_inst is not None and parsed_inst.fontset is not None:
            fontset = parsed_inst.fontset
            if fontset.id != fontset_id:
                errors = (
                    f"id: file is named {fontset_id!r} in cache but declares id {fontset.id!r}",
                )
                return self._invalid_entry(
                    fontset_id,
                    builtin_model=builtin_model,
                    builtin_bytes=builtin_bytes,
                    inst_path=inst_path,
                    errors=errors,
                )
            def_bytes = parsed_inst.raw_bytes
            edited = is_builtin and (
                builtin_bytes is None or def_bytes.strip() != builtin_bytes.strip()
            )
            errors: tuple[str, ...] = ()
        elif parsed_inst is not None and parsed_inst.errors:
            log.warning(
                "Invalid cached fontset %s at %s: %s",
                fontset_id,
                inst_path,
                "; ".join(parsed_inst.errors),
            )
            return self._invalid_entry(
                fontset_id,
                builtin_model=builtin_model,
                builtin_bytes=builtin_bytes,
                inst_path=inst_path,
                errors=parsed_inst.errors,
            )
        else:
            if builtin_model is None or builtin_bytes is None:
                # Custom installed file disappeared between discovery and read (TOCTOU).
                return None
            fontset = builtin_model
            def_bytes = builtin_bytes
            edited = False
            errors = ()

        if fontset.delivery == "system":
            return FontsetEntry(
                id=fontset.id,
                label=fontset.label,
                description=fontset.description,
                builtin=is_builtin,
                edited=edited,
                status="system",
                fontset=fontset,
                fallback=builtin_model,
                manifest=None,
                installed_path=inst_path if parsed_inst is not None else None,
                cached_bytes=0,
                etag=_compute_etag(def_bytes, b"", "system"),
                errors=errors,
            )

        manifest = read_manifest(self.cache_root, fontset.id)
        if manifest is not None and not manifest_blobs_present(self.cache_root, manifest):
            manifest = None
        manifest_bytes = self._read_manifest_bytes(fontset.id) if manifest is not None else b""

        status: FontsetStatus
        cached_bytes = 0
        if manifest is None:
            status = "not_cached"
        elif manifest.sources_digest != fontset.sources_digest():
            status = "stale"
            cached_bytes = sum(face.size_bytes for face in manifest.faces)
        else:
            status = "cached"
            cached_bytes = sum(face.size_bytes for face in manifest.faces)

        return FontsetEntry(
            id=fontset.id,
            label=fontset.label,
            description=fontset.description,
            builtin=is_builtin,
            edited=edited,
            status=status,
            fontset=fontset,
            fallback=builtin_model,
            manifest=manifest,
            installed_path=inst_path if parsed_inst is not None else None,
            cached_bytes=cached_bytes,
            etag=_compute_etag(def_bytes, manifest_bytes, status),
            errors=errors,
        )

    def _invalid_entry(
        self,
        fontset_id: str,
        *,
        builtin_model: Fontset | None,
        builtin_bytes: bytes | None,
        inst_path: Path | None,
        errors: tuple[str, ...],
    ) -> FontsetEntry:
        manifest = read_manifest(self.cache_root, fontset_id)
        if manifest is not None and not manifest_blobs_present(self.cache_root, manifest):
            manifest = None
        m_bytes = self._read_manifest_bytes(fontset_id) if manifest is not None else b""
        label = builtin_model.label if builtin_model is not None else fontset_id
        desc = builtin_model.description if builtin_model is not None else ""
        def_bytes = builtin_bytes if builtin_bytes is not None else fontset_id.encode("utf-8")
        return FontsetEntry(
            id=fontset_id,
            label=label,
            description=desc,
            builtin=builtin_model is not None,
            edited=True,
            status="invalid",
            fontset=None,
            fallback=builtin_model,
            manifest=manifest,
            installed_path=inst_path,
            cached_bytes=sum(f.size_bytes for f in manifest.faces) if manifest is not None else 0,
            etag=_compute_etag(def_bytes, m_bytes, "invalid"),
            errors=errors,
        )

    def list_entries(self) -> tuple[FontsetEntry, ...]:
        """Return curated built-ins (`kpress`, `hyperlegible`, `noto`, `public`, `hanken`, `system`) followed by custom sets."""

        installed = self._discover_installed()
        entries: list[FontsetEntry] = []
        seen: set[str] = set()

        for builtin_id in BUILTIN_FONTSET_IDS:
            raw_text = load_builtin_fontset_text(builtin_id)
            model = load_builtin_fontset(builtin_id)
            entry = self._build_entry(
                builtin_id,
                builtin_model=model,
                builtin_bytes=raw_text.encode("utf-8"),
                inst_path=installed.get(builtin_id),
            )
            if entry is not None:
                entries.append(entry)
            seen.add(builtin_id)

        for custom_id in sorted(installed):
            if custom_id in seen:
                continue
            entry = self._build_entry(
                custom_id,
                builtin_model=None,
                builtin_bytes=None,
                inst_path=installed[custom_id],
            )
            if entry is not None:
                entries.append(entry)
        return tuple(entries)

    def get(self, fontset_id: str) -> FontsetEntry | None:
        """Return the resolved :class:`FontsetEntry` for *fontset_id*, or `None`."""

        if FONTSET_ID_RE.fullmatch(fontset_id) is None:
            return None
        for entry in self.list_entries():
            if entry.id == fontset_id:
                return entry
        return None

    def known_blob_digests(self) -> set[str]:
        """Return every SHA-256 digest referenced by a manifest in this registry's cache."""

        digests: set[str] = set()
        for entry in self.list_entries():
            if entry.manifest is not None:
                for face in entry.manifest.faces:
                    digests.add(face.sha256)
        return digests


_default_registry: FontsetRegistry | None = None


def fontset_registry() -> FontsetRegistry:
    """Return the process-wide live-reloading :class:`FontsetRegistry`."""

    global _default_registry
    if _default_registry is None:
        _default_registry = FontsetRegistry()
    return _default_registry
