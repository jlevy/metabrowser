"""Live-reloading registry merging curated built-in fontsets with editable cache files.

Lookup precedence:

1. `application_cache() / "fonts/installed/<id>.fontset.{yml,yaml,json}"` (user-edited
   override of a curated built-in OR a custom user-pulled fontset)
2. Packaged built-in `src/metabrowser/data/fontsets/builtin/<id>.fontset.yml`

Every read checks `(mtime_ns, size)` on `fonts/installed/` and `fonts/manifests/` so
editing a weight, size, heading, OpenType feature, or URL in a cached `.fontset.yml`
takes effect on the very next browser reload without restarting the server.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final, Literal

from metabrowser.fonts.cache import (
    installed_dir,
    manifest_blobs_present,
    manifest_path,
    read_manifest,
)
from metabrowser.fonts.schema import (
    BUILTIN_FONTSETS_DIR,
    FONTSET_ID_RE,
    Fontset,
    FontsetManifest,
    parse_fontset_text,
    validate_fontset_text,
)
from metabrowser.home import application_cache

log = logging.getLogger(__name__)

# Unchanged default fontset so default Metabrowser rendering stays identical.
DEFAULT_FONTSET_ID: Final = "clean"
BUILTIN_FONTSET_IDS: Final[tuple[str, ...]] = ("clean", "system", "noto")
_INSTALLED_SUFFIXES: Final[tuple[str, ...]] = (".fontset.yml", ".fontset.yaml", ".fontset.json")

type FontsetStatus = Literal["system", "cached", "stale", "not_cached", "invalid"]


@dataclass(frozen=True, slots=True)
class _ParsedCacheEntry:
    mtime_ns: int
    size: int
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
    """Read the raw YAML of a packaged built-in fontset (`clean`, `system`, `noto`)."""

    if fontset_id not in BUILTIN_FONTSET_IDS:
        raise KeyError(f"unknown built-in fontset: {fontset_id!r}")
    path = BUILTIN_FONTSETS_DIR / f"{fontset_id}.fontset.yml"
    return path.read_text(encoding="utf-8")


@cache
def load_builtin_fontset(fontset_id: str) -> Fontset:
    """Parse and return a packaged built-in fontset."""

    return parse_fontset_text(load_builtin_fontset_text(fontset_id))


def _strip_installed_suffix(filename: str) -> str | None:
    for suffix in _INSTALLED_SUFFIXES:
        if filename.endswith(suffix):
            stem = filename[: -len(suffix)]
            if FONTSET_ID_RE.fullmatch(stem) is not None:
                return stem
    return None


def _compute_etag(definition_bytes: bytes, manifest_bytes: bytes) -> str:
    digest = hashlib.sha256()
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

    def _read_installed_file(self, path: Path) -> _ParsedCacheEntry | None:
        try:
            st = path.stat()
        except OSError:
            with self._lock:
                self._file_cache.pop(path, None)
            return None
        with self._lock:
            cached = self._file_cache.get(path)
            if (
                cached is not None
                and cached.mtime_ns == st.st_mtime_ns
                and cached.size == st.st_size
            ):
                return cached
        try:
            raw_bytes = path.read_bytes()
            text = raw_bytes.decode("utf-8-sig")
        except (OSError, UnicodeDecodeError) as error:
            entry = _ParsedCacheEntry(
                mtime_ns=st.st_mtime_ns,
                size=st.st_size,
                raw_bytes=b"",
                fontset=None,
                errors=(f"cannot read fontset file: {error}",),
            )
        else:
            fontset, errors = validate_fontset_text(text, allow_loopback=self._allow_loopback)
            entry = _ParsedCacheEntry(
                mtime_ns=st.st_mtime_ns,
                size=st.st_size,
                raw_bytes=raw_bytes,
                fontset=fontset,
                errors=tuple(errors),
            )
        with self._lock:
            self._file_cache[path] = entry
        return entry

    def _discover_installed(self) -> dict[str, Path]:
        root = installed_dir(self.cache_root)
        if not root.is_dir():
            return {}
        found: dict[str, Path] = {}
        for entry in sorted(root.iterdir()):
            if not entry.is_file():
                continue
            stem = _strip_installed_suffix(entry.name)
            if stem is not None and stem not in found:
                found[stem] = entry
        return found

    def _build_entry(
        self,
        fontset_id: str,
        *,
        builtin_model: Fontset | None,
        builtin_bytes: bytes | None,
        inst_path: Path | None,
    ) -> FontsetEntry:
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
            assert builtin_model is not None and builtin_bytes is not None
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
                installed_path=inst_path,
                cached_bytes=0,
                etag=_compute_etag(def_bytes, b""),
                errors=errors,
            )

        manifest = read_manifest(self.cache_root, fontset.id)
        m_path = manifest_path(self.cache_root, fontset.id)
        manifest_bytes = b""
        if manifest is not None and m_path.is_file():
            try:
                manifest_bytes = m_path.read_bytes()
            except OSError:
                manifest_bytes = b""

        status: FontsetStatus
        cached_bytes = 0
        if manifest is None or not manifest_blobs_present(self.cache_root, manifest):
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
            installed_path=inst_path,
            cached_bytes=cached_bytes,
            etag=_compute_etag(def_bytes, manifest_bytes),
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
        m_bytes = b""
        m_path = manifest_path(self.cache_root, fontset_id)
        if manifest is not None and m_path.is_file():
            try:
                m_bytes = m_path.read_bytes()
            except OSError:
                m_bytes = b""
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
            etag=_compute_etag(def_bytes, m_bytes),
            errors=errors,
        )

    def list_entries(self) -> tuple[FontsetEntry, ...]:
        """Return curated built-ins (`clean`, `system`, `noto`) followed by custom installed sets."""

        installed = self._discover_installed()
        entries: list[FontsetEntry] = []
        seen: set[str] = set()

        for builtin_id in BUILTIN_FONTSET_IDS:
            raw_text = load_builtin_fontset_text(builtin_id)
            model = load_builtin_fontset(builtin_id)
            entries.append(
                self._build_entry(
                    builtin_id,
                    builtin_model=model,
                    builtin_bytes=raw_text.encode("utf-8"),
                    inst_path=installed.get(builtin_id),
                )
            )
            seen.add(builtin_id)

        for custom_id in sorted(installed):
            if custom_id in seen:
                continue
            entries.append(
                self._build_entry(
                    custom_id,
                    builtin_model=None,
                    builtin_bytes=None,
                    inst_path=installed[custom_id],
                )
            )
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
_DEFAULT_REGISTRY_LOCK = threading.Lock()


def fontset_registry(
    cache_root: Path | None = None,
    *,
    allow_loopback: bool = False,
) -> FontsetRegistry:
    """Return a :class:`FontsetRegistry` for *cache_root* (or the shared default registry)."""

    global _default_registry
    if cache_root is not None or allow_loopback:
        return FontsetRegistry(cache_root=cache_root, allow_loopback=allow_loopback)
    with _DEFAULT_REGISTRY_LOCK:
        if _default_registry is None:
            _default_registry = FontsetRegistry()
        return _default_registry
