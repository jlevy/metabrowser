"""Live-reloading registry merging curated built-in fontsets with editable cache files.

Lookup precedence:

1. `application_cache() / "fonts/installed/<id>.fontset.{yml,yaml,json}"` (user-edited
   override of a curated built-in OR a custom user-pulled fontset; `.fontset.yml` takes
   precedence over `.fontset.yaml` and `.fontset.json`)
2. Packaged built-in `src/metabrowser/data/fontsets/builtin/<id>.fontset.yml`

Every read checks `(mtime_ns, size, ino, ctime_ns)` on `fonts/installed/` and reads
through the configured :class:`~metabrowser.fonts.cache.FontCacheStorage` bounded
no-follow helpers so editing a weight, size, heading, OpenType feature, or URL in a
cached `.fontset.yml` takes effect on the very next browser reload without restarting
the server.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import stat
import threading
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final, Literal

from metabrowser.fonts.cache import (
    BLOBS_DIRNAME,
    DEFAULT_FONT_CACHE_STORAGE,
    FONTS_DIRNAME,
    INSTALLED_DIRNAME,
    INSTALLED_SUFFIXES,
    MANIFESTS_DIRNAME,
    STORAGE_REFUSAL_ERRORS,
    FontCacheStorage,
    installed_dir,
    manifest_blobs_present,
    open_regular_retry,
    packaged_yaml_digest,
    read_manifest,
    read_verified_blob,
)
from metabrowser.fonts.schema import (
    BUILTIN_FONTSETS_DIR,
    FONTSET_CONTRACT_ID,
    FONTSET_ID_RE,
    FONTSET_MAX_BYTES,
    MANIFEST_MAX_BYTES,
    Fontset,
    FontsetManifest,
    fontset_schema_sha256,
    parse_fontset_text,
    validate_fontset_text,
)

log = logging.getLogger(__name__)

# Default active fontset for new sessions without a `metabrowser.interfaceFont` cookie.
DEFAULT_FONTSET_ID: Final = "public"
BUILTIN_FONTSET_IDS: Final[tuple[str, ...]] = (
    "kpress",
    "public",
    "hanken",
    "hyperlegible",
    "noto",
    "plex",
    "system",
)
_SYSTEM_GENERIC_LABELS: Final[dict[str, str]] = {
    "-apple-system": "System sans",
    "system-ui": "System sans",
    "ui-serif": "System serif",
    "ui-monospace": "System mono",
}
_OPENTYPE_TAG_PAIR_RE: Final = re.compile(r'"([A-Za-z0-9 ]{4})"\s+([0-9]+)')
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


def _format_feature_settings(raw: str) -> str:
    tokens: list[str] = []
    for match in _OPENTYPE_TAG_PAIR_RE.finditer(raw):
        tag, val = match.group(1).strip(), match.group(2)
        tokens.append(tag if val == "1" else f"{tag}={val}")
    return ", ".join(tokens) if tokens else raw


def _format_unicode_range_label(unicode_range: str) -> str:
    if unicode_range.strip().upper() == "U+0030-0039":
        return "0–9"
    return unicode_range.strip()


def format_fontset_role_summary(
    fontset: Fontset,
    *,
    edited: bool = False,
    stock: Fontset | None = None,
) -> dict[str, str]:
    """Return compact per-role display strings (`sans`, `serif`, `mono`) including customizations."""

    summary: dict[str, str] = {}
    any_edit_note = False
    for role_name in ("sans", "serif", "mono"):
        role = fontset.roles.by_name(role_name)
        family = (
            _SYSTEM_GENERIC_LABELS.get(role.family, role.family)
            if fontset.delivery == "system"
            else role.family
        )
        notes: list[str] = []
        if fontset.delivery == "cached" and not role.has_remote_sources:
            notes.append("system")
        if role.size_adjust:
            notes.append(role.size_adjust)
        if role.stretch:
            notes.append(f"stretch {role.stretch}")
        if role.feature_settings:
            notes.append(_format_feature_settings(role.feature_settings))
        for override in role.overrides:
            parts = [override.family]
            if override.size_adjust:
                parts.append(override.size_adjust)
            if override.stretch:
                parts.append(f"stretch {override.stretch}")
            if override.feature_settings:
                parts.append(_format_feature_settings(override.feature_settings))
            range_label = _format_unicode_range_label(override.unicode_range)
            notes.append(f"{range_label}: {' '.join(parts)}")
        if role_name == "sans" and fontset.features.numerals == "proportional":
            notes.append("proportional digits")
        if role_name == "serif" and fontset.weights.prose_regular != 400:
            notes.append(f"w{fontset.weights.prose_regular}")
        if role_name == "mono" and fontset.weights.mono_regular != 400:
            notes.append(f"w{fontset.weights.mono_regular}")
        if role_name == "mono" and fontset.features.mono_ligatures:
            notes.append("ligatures")
        if edited and stock is not None:
            w, sw = fontset.weights, stock.weights
            if role_name == "sans":
                if (w.sans_light, w.sans_regular, w.sans_medium, w.sans_bold) != (
                    sw.sans_light,
                    sw.sans_regular,
                    sw.sans_medium,
                    sw.sans_bold,
                ):
                    notes.append("custom weights")
                    any_edit_note = True
                if fontset.sizes != stock.sizes:
                    notes.append("custom sizes")
                    any_edit_note = True
            elif role_name == "serif":
                if (w.prose_regular, w.prose_headings, w.prose_bold) != (
                    sw.prose_regular,
                    sw.prose_headings,
                    sw.prose_bold,
                ):
                    notes.append("custom weights")
                    any_edit_note = True
                if fontset.headings != stock.headings:
                    notes.append("custom headings")
                    any_edit_note = True
            elif role_name == "mono":
                if (w.mono_regular, w.mono_bold) != (sw.mono_regular, sw.mono_bold):
                    notes.append("custom weights")
                    any_edit_note = True
        summary[role_name] = f"{family} ({'; '.join(notes)})" if notes else family

    if edited and not any_edit_note and stock is not None and fontset.roles == stock.roles:
        # Surface local YAML customizations even if only metrics or description changed.
        sans_text = summary["sans"]
        summary["sans"] = (
            f"{sans_text[:-1]}; edited)" if sans_text.endswith(")") else f"{sans_text} (edited)"
        )
    return summary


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

    @property
    def role_summary(self) -> dict[str, str] | None:
        active = self.effective_fontset
        if active is None:
            return None
        return format_fontset_role_summary(
            active,
            edited=self.edited and self.fontset is not None,
            stock=self.fallback,
        )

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
            "roleSummary": self.role_summary,
            "installedPath": str(self.installed_path) if self.installed_path is not None else None,
            "errors": list(self.errors),
            "fontset": active.model_dump(mode="json") if active is not None else None,
        }


@cache
def load_builtin_fontset_text(fontset_id: str) -> str:
    """Read the raw YAML of a packaged built-in fontset (`kpress`, `public`, `hanken`, `hyperlegible`, `noto`, `plex`, `system`)."""

    if fontset_id not in BUILTIN_FONTSET_IDS:
        raise KeyError(f"unknown built-in fontset: {fontset_id!r}")
    path = BUILTIN_FONTSETS_DIR / f"{fontset_id}.fontset.yml"
    return path.read_text(encoding="utf-8")


@cache
def load_builtin_fontset(fontset_id: str) -> Fontset:
    """Parse and return a packaged built-in fontset."""

    return parse_fontset_text(load_builtin_fontset_text(fontset_id))


def export_builtin_fontsets() -> dict[str, object]:
    """Return a deterministic machine-readable export of all curated built-in fontsets."""

    items: list[dict[str, object]] = []
    for builtin_id in BUILTIN_FONTSET_IDS:
        raw_text = load_builtin_fontset_text(builtin_id)
        fontset = load_builtin_fontset(builtin_id)
        items.append(
            {
                "id": fontset.id,
                "sources_digest": fontset.sources_digest(),
                "packaged_sha256": packaged_yaml_digest(raw_text),
                "fontset": fontset.model_dump(mode="json", exclude_none=True),
            }
        )
    return {
        "contract": FONTSET_CONTRACT_ID,
        "default": DEFAULT_FONTSET_ID,
        "schema_sha256": fontset_schema_sha256(),
        "builtin_order": list(BUILTIN_FONTSET_IDS),
        "fontsets": items,
    }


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
        storage: FontCacheStorage | None = None,
    ) -> None:
        self._cache_root = cache_root
        self._allow_loopback = allow_loopback
        self._storage: FontCacheStorage = (
            storage if storage is not None else DEFAULT_FONT_CACHE_STORAGE
        )
        self._lock = threading.Lock()
        self._file_cache: dict[Path, _ParsedCacheEntry] = {}

    @property
    def storage(self) -> FontCacheStorage:
        return self._storage

    @property
    def cache_root(self) -> Path:
        return (
            self._cache_root if self._cache_root is not None else self._storage.default_cache_root()
        )

    def _read_manifest_bytes(self, fontset_id: str) -> bytes:
        rel = f"{FONTS_DIRNAME}/{MANIFESTS_DIRNAME}/{fontset_id}.yml"
        try:
            return self._storage.read_file_bounded(
                self.cache_root, rel, max_bytes=MANIFEST_MAX_BYTES, shared="keep"
            )
        except STORAGE_REFUSAL_ERRORS:
            return b""

    def _read_installed_file(self, path: Path) -> _ParsedCacheEntry | None:
        installed_rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"
        try:
            with self._storage.open_directory(
                self.cache_root, installed_rel, shared="keep"
            ) as directory:
                st = directory.stat_entry(path.name)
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
                    read_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
                    if hasattr(os, "O_NONBLOCK"):
                        read_flags |= os.O_NONBLOCK
                    fd = open_regular_retry(directory, path.name, read_flags)
                    try:
                        fd_st = os.fstat(fd)
                        if fd_st.st_size > FONTSET_MAX_BYTES:
                            raw_bytes = b""
                            oversized = True
                        else:
                            chunks: list[bytes] = []
                            remaining = FONTSET_MAX_BYTES + 1
                            while remaining > 0:
                                chunk = os.read(fd, remaining)
                                if not chunk:
                                    break
                                chunks.append(chunk)
                                remaining -= len(chunk)
                            raw_bytes = b"".join(chunks)
                            oversized = len(raw_bytes) > FONTSET_MAX_BYTES
                    finally:
                        os.close(fd)
                    if oversized:
                        entry = _ParsedCacheEntry(
                            mtime_ns=fd_st.st_mtime_ns,
                            size=fd_st.st_size,
                            ino=fd_st.st_ino,
                            ctime_ns=fd_st.st_ctime_ns,
                            raw_bytes=b"",
                            fontset=None,
                            errors=(
                                f"fontset file exceeds maximum size ({FONTSET_MAX_BYTES} bytes)",
                            ),
                        )
                    else:
                        text = raw_bytes.decode("utf-8-sig")
                        fontset, errors = validate_fontset_text(
                            text, allow_loopback=self._allow_loopback
                        )
                        entry = _ParsedCacheEntry(
                            mtime_ns=fd_st.st_mtime_ns,
                            size=fd_st.st_size,
                            ino=fd_st.st_ino,
                            ctime_ns=fd_st.st_ctime_ns,
                            raw_bytes=raw_bytes if fontset is not None else b"",
                            fontset=fontset,
                            errors=tuple(errors),
                        )
        except FileNotFoundError:
            with self._lock:
                self._file_cache.pop(path, None)
            return None
        except (*STORAGE_REFUSAL_ERRORS, UnicodeDecodeError) as error:
            entry = _ParsedCacheEntry(
                mtime_ns=0,
                size=0,
                ino=0,
                ctime_ns=0,
                raw_bytes=b"",
                fontset=None,
                errors=(f"cannot read fontset file: {error}",),
            )
            with self._lock:
                self._file_cache.pop(path, None)
            return entry
        with self._lock:
            self._file_cache[path] = entry
        return entry

    def _discover_installed(self) -> dict[str, Path]:
        base = self.cache_root
        rel = f"{FONTS_DIRNAME}/{INSTALLED_DIRNAME}"
        root = installed_dir(base, storage=self._storage)
        found: dict[str, tuple[int, Path]] = {}
        try:
            with self._storage.open_directory(base, rel, shared="keep") as directory:
                for name in directory.list_regular_names():
                    parsed = _strip_installed_suffix(name)
                    if parsed is None:
                        continue
                    stem, suffix = parsed
                    rank = _SUFFIX_RANK[suffix]
                    prev = found.get(stem)
                    if prev is None or rank < prev[0]:
                        found[stem] = (rank, root / name)
        except STORAGE_REFUSAL_ERRORS:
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
        raw_manifest = read_manifest(self.cache_root, fontset_id, storage=self._storage)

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
            # When an installed copy of a built-in still matches the previous release's
            # `packaged_sha256` (never edited by the user), serve the newer packaged built-in
            # immediately so upgrades never get shadowed by an untouched cached YAML.
            inst_digest = packaged_yaml_digest(def_bytes)
            builtin_digest = (
                packaged_yaml_digest(builtin_bytes) if builtin_bytes is not None else None
            )
            untouched_stale_builtin = (
                builtin_model is not None
                and builtin_bytes is not None
                and raw_manifest is not None
                and raw_manifest.packaged_sha256 is not None
                and inst_digest == raw_manifest.packaged_sha256
                and inst_digest != builtin_digest
            )
            if untouched_stale_builtin and builtin_model is not None and builtin_bytes is not None:
                fontset = builtin_model
                def_bytes = builtin_bytes
                edited = False
            else:
                edited = is_builtin and (builtin_digest is None or inst_digest != builtin_digest)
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

        manifest = raw_manifest
        if manifest is not None and not manifest_blobs_present(
            self.cache_root, manifest, storage=self._storage
        ):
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
        manifest = read_manifest(self.cache_root, fontset_id, storage=self._storage)
        if manifest is not None and not manifest_blobs_present(
            self.cache_root, manifest, storage=self._storage
        ):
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
        """Return curated built-ins (`kpress`, `public`, `hanken`, `hyperlegible`, `noto`, `plex`, `system`) followed by custom sets."""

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

    def read_blob(self, digest: str) -> bytes | None:
        """Authorize via the registry and recheck the exact response bytes on every read."""

        for entry in self.list_entries():
            if entry.manifest is None:
                continue
            for face in entry.manifest.faces:
                if face.sha256 != digest:
                    continue
                try:
                    with self._storage.open_directory(
                        self.cache_root, f"{FONTS_DIRNAME}/{BLOBS_DIRNAME}", shared="keep"
                    ) as directory:
                        return read_verified_blob(directory, digest, face.size_bytes)
                except STORAGE_REFUSAL_ERRORS:
                    return None
        return None


_default_registry: FontsetRegistry | None = None


def fontset_registry() -> FontsetRegistry:
    """Return the process-wide live-reloading :class:`FontsetRegistry`."""

    global _default_registry
    if _default_registry is None:
        _default_registry = FontsetRegistry()
    return _default_registry
