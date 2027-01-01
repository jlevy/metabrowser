"""Local CLI cache inventory and explicit, restartable cleanup."""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Final, Literal, TypedDict

from pydantic import BaseModel

from metabrowser.cache.atomic import MAX_RECORD_BYTES, RecordError, parse_record
from metabrowser.cache.compatibility import stores_at
from metabrowser.cache.identity import (
    identity_digest,
    is_slug,
    is_store_key,
    store_key_matches_identity,
)
from metabrowser.cache.layout import (
    FORMAT_HISTORY,
    LAYOUT_FORMAT,
    LayoutError,
    write_admitted_layout,
)
from metabrowser.cache.lender import lender_boundary_path, redact_userinfo
from metabrowser.cache.listing import ListingLimitError
from metabrowser.cache.locks import CACHE_USE_LOCK_PATH, exclusive_cache_lease, is_entry_name
from metabrowser.cache.maintenance_protection import guard_protected_paths
from metabrowser.cache.maintenance_tree import (
    FINDER_METADATA,
    Bytes,
    CacheTree,
    Parts,
    UnsafeCacheTreeError,
    pinned_cache,
    require_atomic_rename,
)
from metabrowser.cache.mount_locality import (
    CacheFilesystemReport,
    FilesystemClassification,
    inspect_cache_filesystem,
)
from metabrowser.cache.paths import (
    FONTS,
    LAYOUT_RECORD,
    REPOSITORY_GIT,
    REPOSITORY_STORES,
    SOURCES,
    STAGING,
)
from metabrowser.cache.projection import read_catalog_alias, read_catalog_record
from metabrowser.cache.records import (
    CACHE_LAYOUT_CONTRACT_ID,
    REPOSITORY_SOURCE_CONTRACT_ID,
    REPOSITORY_SOURCE_STATE_CONTRACT_ID,
    REPOSITORY_STORE_CONTRACT_ID,
    REPOSITORY_STORE_STATE_CONTRACT_ID,
    CacheLayout,
    RepositorySource,
    RepositorySourceState,
    RepositoryStore,
    RepositoryStoreAlias,
    RepositoryStoreState,
)
from metabrowser.cache.store_rename import (
    LEGACY_REPOSITORY_STORES,
    f02_key_parts,
    is_legacy_store_key,
)
from metabrowser.cache.wire import RecordProblem
from metabrowser.fonts.cache import BLOBS_DIRNAME, font_store_lock
from metabrowser.home import (
    CACHEDIR_TAG_CONTENT,
    CACHEDIR_TAG_PATH,
    PrivateStorageError,
    StorageDirectoryError,
    state_directory,
    storage_paths_overlap,
    validate_storage_separation,
)

PLUGINS: Final = "plugins"
CLEANUP: Final = "cleanup"
_ADMISSION: Final = "legacy-admission-v1"
_AREAS: Final = (SOURCES, REPOSITORY_STORES, LEGACY_REPOSITORY_STORES, STAGING, PLUGINS, FONTS)
_TOP_LEVEL: Final = frozenset(
    (*_AREAS, LAYOUT_RECORD, CACHEDIR_TAG_PATH, "locks", CLEANUP, FINDER_METADATA)
)
_FONT_BLOBS: Final = (FONTS, BLOBS_DIRNAME)
_FONT_BLOB_NAME: Final = re.compile(r"[0-9a-f]{64}\.woff2")
_SOURCE: Final = "source"
_STORE: Final = "store"
_SOFTSCHEMA_DATABASE: Final = re.compile(r"[0-9a-f]{64}\.sqlite")
_PENDING_TOKEN: Final = re.compile(r"[0-9a-f]{16}")
_TAG_TEMPORARY: Final = re.compile(rf"\.{re.escape(CACHEDIR_TAG_PATH)}\.[0-9a-f]{{16}}\.tmp")
_SQLITE_HEADER: Final = b"SQLite format 3\x00"
# A SQLite schema page is at most 64 KiB. Legacy admission recognizes the collection
# index's existing schema through its bounded bytes, without opening a SQLite session.
_SQLITE_SCHEMA_LIMIT: Final = 65_536
_REFUSALS = (UnsafeCacheTreeError, PrivateStorageError, ListingLimitError, OSError)
_CONSEQUENCES: Final = {
    FONTS: "Downloaded fonts will need to be pulled again. Editable definitions are kept.",
    _SOURCE: "Removing a source loses its cached repository and pull-request metadata.",
    _STORE: (
        "Removing a store leaves its aliases dangling and can permanently lose offline "
        "revisions, diffs, and fetched pull-request objects that the origin no longer provides."
    ),
}

type EntryKind = Literal["source", "store"]
type Status = Literal["listed", "preview", "applied", "incomplete"]
type TimestampBasis = Literal[
    "created_at", "last_opened_at", "last_fetch_at", "source_last_opened_at"
]
type Attachment = Literal[
    "attached", "unattached", "dangling", "referenced", "unreferenced", "unknown"
]
type Timestamp = tuple[str, TimestampBasis]


class CacheMaintenanceError(Exception):
    """A cache maintenance request was refused before mutating its selection."""


class UnknownSelectorError(CacheMaintenanceError):
    """No published or detached cache entry has the exact selector."""


class SizeResult(TypedDict):
    apparent_bytes: int | None
    allocated_bytes: int | None


class EntryResult(SizeResult):
    kind: EntryKind
    key: str
    timestamp: str | None
    timestamp_basis: TimestampBasis | None
    health: Literal["ok", "damaged"]
    attachment: Attachment
    store_key: str | None
    store_id: str | None
    source_slugs: list[str]
    display_url: str | None
    diagnostics: list[str]


class TargetResult(SizeResult):
    kind: str
    key: str
    path: str
    detached: bool


class PendingResult(SizeResult):
    entries: list[TargetResult]


class FilesystemResult(TypedDict):
    resolved_path: str
    mount_point: str | None
    fs_type: str | None
    sqlite_wal_safe: bool
    classification: FilesystemClassification
    reason: str
    remedy: str | None
    relocated_from: str | None


class CacheResult(TypedDict):
    cache_root: str
    layout: str | None
    admission: str
    status: Status
    filesystem: FilesystemResult
    entries: list[EntryResult]
    total: SizeResult
    matching: SizeResult
    staging: SizeResult
    plugins: SizeResult
    fonts: SizeResult
    legacy_areas: dict[str, SizeResult]
    pending_cleanup: PendingResult
    incomplete: bool
    diagnostics: list[str]


class CleanupResult(CacheResult):
    selected: list[TargetResult]
    removed: list[TargetResult]
    remaining: list[TargetResult]
    consequences: list[str]
    excluded: list[TargetResult]
    error: str | None


@dataclass(frozen=True, slots=True)
class _Measure:
    identity: os.stat_result
    sizes: Bytes


@dataclass(frozen=True, slots=True)
class _Target:
    original: Parts
    kind: str
    key: str
    measure: _Measure | None = None
    pending: Parts | None = None
    links: tuple[tuple[Parts, str], ...] = ()

    @property
    def path(self) -> Parts:
        return self.pending or self.original

    @property
    def opaque_at(self) -> int | None:
        if self.original[0] == PLUGINS:
            return len(self.path) + 1
        if self.original == (FONTS,):
            return len(self.path)
        return None

    @property
    def git_payload(self) -> bool:
        return self.original[0] in (REPOSITORY_STORES, LEGACY_REPOSITORY_STORES, STAGING)

    @property
    def finder_metadata(self) -> Parts | None:
        if self.original in ((SOURCES,), (REPOSITORY_STORES,)):
            return (*self.path, FINDER_METADATA)
        return None

    def link_paths(self) -> dict[Parts, str]:
        return {(*self.path, *parts): target for parts, target in self.links}

    def result(self) -> TargetResult:
        size = _size(self.measure.sizes if self.measure else None)
        return {
            **size,
            "kind": self.kind,
            "key": self.key,
            "path": "/".join(self.path),
            "detached": self.pending is not None,
        }


@dataclass(frozen=True, slots=True)
class _Candidate:
    row: EntryResult
    target: _Target
    identity_valid: bool
    alias_known: bool = True


@dataclass(slots=True)
class _Scan:
    diagnostics: list[str] = field(default_factory=list[str])
    incomplete: bool = False

    def problem(self, problem: str) -> None:
        self.diagnostics.append(problem)
        self.incomplete = True

    def measure(self, tree: CacheTree, target: _Target) -> _Target:
        try:
            links = _overlay_links(tree, target)
            identity, sizes = tree.measure(
                target.path,
                opaque_at=target.opaque_at,
                links={(*target.path, *parts): link for parts, link in links},
                git_payload=target.git_payload,
                finder_metadata=target.finder_metadata,
            )
        except (RecordError, *_REFUSALS) as error:
            self.problem(f"Cannot measure {'/'.join(target.path)!r}. {error}")
            return target
        return _Target(
            target.original,
            target.kind,
            target.key,
            _Measure(identity, sizes),
            target.pending,
            links,
        )

    def names(
        self, tree: CacheTree, path: Parts, *, present: bool = False, finder_metadata: bool = False
    ) -> tuple[str, ...]:
        try:
            names = tree.names(path, absent_ok=not present)
        except _REFUSALS as error:
            self.problem(f"Cannot enumerate {'/'.join(path) or '.'!r}. {error}")
            return ()
        if finder_metadata and FINDER_METADATA in names:
            try:
                tree.finder_metadata((*path, FINDER_METADATA))
            except _REFUSALS as error:
                self.problem(f"Cannot validate {'/'.join((*path, FINDER_METADATA))!r}. {error}")
            names = tuple(name for name in names if name != FINDER_METADATA)
        return names


@dataclass(frozen=True, slots=True)
class _Root:
    names: tuple[str, ...]
    layout: CacheLayout | None
    admission: Literal["current", "legacy", "empty", "audit_only"]
    blocked: str | None = None
    metadata: Bytes | None = field(default_factory=Bytes)


@dataclass(slots=True)
class _Inventory:
    root: _Root
    scan: _Scan
    candidates: list[_Candidate] = field(default_factory=list[_Candidate])
    areas: dict[str, _Target] = field(default_factory=dict[str, _Target])
    metadata: Bytes | None = field(default_factory=Bytes)
    pending: list[_Target] = field(default_factory=list[_Target])
    alias_complete: bool = True
    pending_complete: bool = True


def _size(sizes: Bytes | None = None) -> SizeResult:
    return {
        "apparent_bytes": None if sizes is None else sizes.apparent,
        "allocated_bytes": None if sizes is None else sizes.allocated,
    }


def _sum(targets: Sequence[_Target]) -> Bytes | None:
    total = Bytes()
    for target in targets:
        if target.measure is None:
            return None
        total += target.measure.sizes
    return total


def _bounded_record(tree: CacheTree, relative_path: str, contract_id: str) -> BaseModel:
    try:
        payload = tree.read_prefix(tuple(relative_path.split("/")), MAX_RECORD_BYTES + 1)
    except UnsafeCacheTreeError as error:
        raise RecordError(str(error), tree.home / relative_path) from error
    if len(payload) > MAX_RECORD_BYTES:
        raise RecordError("the record is larger than any valid record", tree.home / relative_path)
    return parse_record(payload, contract_id, tree.home / relative_path)


def _overlay_links(tree: CacheTree, target: _Target) -> tuple[tuple[Parts, str], ...]:
    area = target.original[0]
    if not target.git_payload:
        return ()
    entries = (
        [(target.key, ())]
        if len(target.original) > 1
        else [(name, (name,)) for name in tree.names(target.path, absent_ok=False)]
    )
    links: list[tuple[Parts, str]] = []
    for key, entry in entries:
        if area == REPOSITORY_STORES and not is_store_key(key):
            continue
        if area == LEGACY_REPOSITORY_STORES and not (
            is_legacy_store_key(key) or f02_key_parts(key)
        ):
            continue
        if area == STAGING and not is_entry_name(key):
            continue
        relative = (*entry, REPOSITORY_GIT, "shallow")
        try:
            path = tree.link_target((*target.path, *relative))
        except (NotADirectoryError, PrivateStorageError):
            # The normal metadata walk decides whether this is a malformed ordinary
            # file or an unsafe directory. Neither grants permission to unlink a link.
            continue
        if path is None:
            continue
        record = _bounded_record(
            tree, "/".join((*target.path, *entry, "store.yml")), REPOSITORY_STORE_CONTRACT_ID
        )
        if not isinstance(record, RepositoryStore) or record.lender is None:
            continue
        if area == REPOSITORY_STORES and not store_key_matches_identity(key, record.id):
            continue
        if area == LEGACY_REPOSITORY_STORES:
            old_key = f02_key_parts(key)
            digest = identity_digest(record.id)
            if not (key == digest or (old_key is not None and digest.startswith(old_key[1]))):
                continue
        if path == os.fspath(lender_boundary_path(record.lender)):
            links.append((relative, path))
    return tuple(links)


def _validate_separation(home: Path) -> Path:
    validate_storage_separation(home)
    resolved = home.resolve()
    state = state_directory().resolve()
    if storage_paths_overlap(resolved, state):
        raise StorageDirectoryError(
            "Cache and state directories must be separate, non-overlapping paths."
        )
    return resolved


def _legacy_plugins_verified(tree: CacheTree) -> bool:
    """Recognize an SDK collection index in a home predating a cache ownership marker."""

    plugins = tree.names((PLUGINS,))
    if plugins != ("softschema",):
        return False
    directory = (PLUGINS, "softschema")
    files = tree.names(directory)
    if not files:
        return False
    for name in files:
        if _SOFTSCHEMA_DATABASE.fullmatch(name) is None:
            return False
        contents = tree.read_prefix((*directory, name), _SQLITE_SCHEMA_LIMIT, private=False)
        if (
            not contents.startswith(_SQLITE_HEADER)
            or b"CREATE TABLE snapshot " not in contents
            or b"contents TEXT, generation TEXT" not in contents
        ):
            return False
    return True


def _interrupted_tag_write(tree: CacheTree, names: Sequence[str]) -> bool:
    """Recognize the debris of publishing the cache tag after offline admission."""

    if any(_TAG_TEMPORARY.fullmatch(name) is None for name in names):
        return False
    if tree.read_prefix(tuple(CACHE_USE_LOCK_PATH.split("/")), 1):
        return False
    return all(
        CACHEDIR_TAG_CONTENT.startswith(
            tree.read_prefix((STAGING, name), len(CACHEDIR_TAG_CONTENT) + 1)
        )
        for name in names
    )


def _root(tree: CacheTree) -> _Root:
    names = tree.names(())
    layout: CacheLayout | None = None
    metadata: Bytes | None = None if FINDER_METADATA in names else Bytes()
    if LAYOUT_RECORD in names:
        try:
            record = _bounded_record(tree, LAYOUT_RECORD, CACHE_LAYOUT_CONTRACT_ID)
            assert isinstance(record, CacheLayout)
            layout = record
        except (RecordError, *_REFUSALS) as error:
            return _Root(
                names, None, "audit_only", f"Cannot validate {LAYOUT_RECORD}. {error}", metadata
            )
    if layout is not None and layout.format not in FORMAT_HISTORY:
        return _Root(
            names,
            layout,
            "audit_only",
            f"This release does not support layout {layout.format}.",
            metadata,
        )

    tag = b""
    if CACHEDIR_TAG_PATH in names:
        try:
            tag = tree.read_prefix((CACHEDIR_TAG_PATH,), len(CACHEDIR_TAG_CONTENT) + 1)
        except _REFUSALS as error:
            return _Root(
                names,
                layout,
                "audit_only",
                f"Cannot validate {CACHEDIR_TAG_PATH}. {error}",
                metadata,
            )
        if tag != CACHEDIR_TAG_CONTENT:
            return _Root(
                names,
                layout,
                "audit_only",
                "The cache tag does not identify a Metabrowser cache.",
                metadata,
            )

    if FINDER_METADATA in names:
        try:
            metadata = tree.finder_metadata((FINDER_METADATA,))
        except _REFUSALS as error:
            return _Root(
                names,
                layout,
                "audit_only",
                f"Cannot validate {FINDER_METADATA}. {error}",
                None,
            )

    unknown = sorted(set(names) - _TOP_LEVEL)
    if unknown:
        return _Root(
            names,
            layout,
            "audit_only",
            f"Unrecognized top-level cache area {unknown[0]!r}.",
            metadata,
        )
    if layout is not None:
        if not tag:
            return _Root(
                names,
                layout,
                "audit_only",
                "The repository cache has no Metabrowser cache tag.",
                metadata,
            )
        return _Root(
            names, layout, "current" if layout.format == LAYOUT_FORMAT else "legacy", None, metadata
        )
    if not names:
        return _Root(names, None, "empty", None, metadata)

    # Legacy SDK-only and staging-only roots are the only admitted unversioned homes.
    # This directory is created only after offline admission has independently verified
    # the legacy root, so a retry can finish if its last identifying payload was detached.
    try:
        for area in (SOURCES, REPOSITORY_STORES, LEGACY_REPOSITORY_STORES):
            area_names = tree.names((area,))
            if area in (SOURCES, REPOSITORY_STORES) and FINDER_METADATA in area_names:
                tree.finder_metadata((area, FINDER_METADATA))
                area_names = tuple(name for name in area_names if name != FINDER_METADATA)
            if area_names:
                return _Root(
                    names,
                    None,
                    "audit_only",
                    "Repository payloads have no recognized layout.",
                    metadata,
                )
        admitted = _ADMISSION in tree.names((CLEANUP,))
        if admitted and tree.names((CLEANUP, _ADMISSION), absent_ok=False):
            return _Root(
                names, None, "audit_only", "The legacy admission marker is not empty.", metadata
            )
        staged = tree.names((STAGING,))
        if staged and not tag and not (admitted and _interrupted_tag_write(tree, staged)):
            return _Root(
                names,
                None,
                "audit_only",
                "Unversioned staging payloads have no Metabrowser cache tag.",
                metadata,
            )
        if tree.names((PLUGINS,)) and not _legacy_plugins_verified(tree):
            return _Root(
                names,
                None,
                "audit_only",
                "An unversioned plugin payload could not be identified.",
                metadata,
            )
        if tag and not admitted and not staged and not tree.names((PLUGINS,)) and FONTS in names:
            return _Root(names, None, "current", None, metadata)
        if tag or admitted or tree.names((PLUGINS,)):
            return _Root(names, None, "legacy", None, metadata)
    except _REFUSALS as error:
        return _Root(
            names, None, "audit_only", f"Cannot verify the legacy cache. {error}", metadata
        )
    return _Root(
        names,
        None,
        "audit_only",
        "This root has no recognized Metabrowser cache ownership marker.",
        metadata,
    )


def _pending_target(name: str) -> _Target | None:
    kind, dot, suffix = name.partition(".")
    pending = (CLEANUP, name)
    key, separator, token = suffix.partition(".")
    reserved = not separator or _PENDING_TOKEN.fullmatch(token) is not None
    if dot and reserved and kind == _SOURCE and is_slug(key):
        return _Target((SOURCES, key), _SOURCE, key, pending=pending)
    if dot and reserved and kind == _STORE and is_store_key(key):
        return _Target((REPOSITORY_STORES, key), _STORE, key, pending=pending)
    if dot and reserved and (kind, key) == _FONT_BLOBS:
        return _Target(_FONT_BLOBS, FONTS, BLOBS_DIRNAME, pending=pending)
    if dot and reserved and kind == "area" and key in _AREAS and separator:
        return _Target((key,), key, key, pending=pending)
    return None


def _pending(tree: CacheTree, scan: _Scan) -> tuple[list[_Target], bool]:
    targets: list[_Target] = []
    complete = True
    before = len(scan.diagnostics)
    for name in scan.names(tree, (CLEANUP,)):
        if name == _ADMISSION:
            if scan.names(tree, (CLEANUP, _ADMISSION), present=True):
                scan.problem("The legacy admission marker is not empty.")
            continue
        target = _pending_target(name)
        if target is None:
            scan.problem(f"Unrecognized cleanup entry {name!r}.")
            complete = False
            continue
        targets.append(scan.measure(tree, target))
    return targets, complete and before == len(scan.diagnostics)


def _diagnose_records(scan: _Scan, parts: Parts, problems: Sequence[RecordProblem]) -> list[str]:
    diagnostics = [f"{problem['record']}: {problem['message']}" for problem in problems]
    for problem, diagnostic in zip(problems, diagnostics, strict=True):
        message = f"{'/'.join(parts)!r}: {diagnostic}"
        if (
            problem["code"] in ("unreadable", "not_private")
            or problem["record"] == "store-alias.yml"
        ):
            scan.problem(message)
        else:
            scan.diagnostics.append(message)
    return diagnostics


@dataclass(frozen=True, slots=True)
class _Source:
    target: _Target
    identity: RepositorySource | None
    alias: RepositoryStoreAlias | None
    alias_known: bool
    opened: str | None
    age_known: bool
    diagnostics: list[str]


@dataclass(frozen=True, slots=True)
class _Store:
    target: _Target
    identity: RepositoryStore | None
    fetched: str | None
    age_known: bool
    diagnostics: list[str]


def _source(tree: CacheTree, scan: _Scan, name: str) -> _Source:
    path = (SOURCES, name)
    problems: list[RecordProblem] = []

    def reader(_home: Path, relative: str, contract: str) -> BaseModel:
        return _bounded_record(tree, relative, contract)

    source = read_catalog_record(
        tree.home,
        f"{SOURCES}/{name}/source.yml",
        REPOSITORY_SOURCE_CONTRACT_ID,
        RepositorySource,
        "source.yml",
        problems,
        required=True,
        reader=reader,
    )
    if source is not None and source.slug != name:
        problems.append(
            {
                "record": "source.yml",
                "code": "mismatch",
                "message": "Source slug differs from the directory name.",
            }
        )
        source = None
    before = len(problems)
    alias = read_catalog_alias(
        tree.home, f"{SOURCES}/{name}/store-alias.yml", problems, reader=reader
    )
    if alias is not None and source is not None and alias.source_id != source.id:
        problems.append(
            {
                "record": "store-alias.yml",
                "code": "mismatch",
                "message": "Alias names a different source identity.",
            }
        )
    alias_known = before == len(problems)
    before = len(problems)
    state = read_catalog_record(
        tree.home,
        f"{SOURCES}/{name}/state.yml",
        REPOSITORY_SOURCE_STATE_CONTRACT_ID,
        RepositorySourceState,
        "state.yml",
        problems,
        required=False,
        reader=reader,
    )
    target = scan.measure(tree, _Target(path, _SOURCE, name))
    diagnostics = _diagnose_records(scan, path, problems)
    for store in stores_at("cache_source"):
        verdict = store.check(tree.home, name)
        if verdict is not None and verdict.status in ("newer", "unknown"):
            diagnostic = f"{store.relative_path(name)}: {verdict.message}"
            diagnostics.append(diagnostic)
            scan.diagnostics.append(f"{'/'.join(path)!r}: {diagnostic}")
    return _Source(
        target,
        source,
        alias,
        alias_known,
        state.last_opened_at if state else None,
        before == len(problems),
        diagnostics,
    )


def _store(tree: CacheTree, scan: _Scan, name: str) -> _Store:
    path = (REPOSITORY_STORES, name)
    problems: list[RecordProblem] = []

    def reader(_home: Path, relative: str, contract: str) -> BaseModel:
        return _bounded_record(tree, relative, contract)

    store = read_catalog_record(
        tree.home,
        f"{REPOSITORY_STORES}/{name}/store.yml",
        REPOSITORY_STORE_CONTRACT_ID,
        RepositoryStore,
        "store.yml",
        problems,
        required=True,
        reader=reader,
    )
    if store is not None and not store_key_matches_identity(name, store.id):
        problems.append(
            {
                "record": "store.yml",
                "code": "mismatch",
                "message": "Store identity differs from the directory key.",
            }
        )
        store = None
    state = read_catalog_record(
        tree.home,
        f"{REPOSITORY_STORES}/{name}/state.yml",
        REPOSITORY_STORE_STATE_CONTRACT_ID,
        RepositoryStoreState,
        "state.yml",
        problems,
        required=True,
        reader=reader,
    )
    target = scan.measure(tree, _Target(path, _STORE, name))
    return _Store(
        target,
        store,
        state.last_fetch_at if state else None,
        state is not None,
        _diagnose_records(scan, path, problems),
    )


def _entry(
    target: _Target,
    kind: EntryKind,
    timestamp: Timestamp | None,
    attachment: Attachment,
    *,
    store_key: str | None,
    store_id: str | None,
    source_slugs: list[str],
    display_url: str | None,
    diagnostics: list[str],
) -> EntryResult:
    return {
        **_size(target.measure.sizes if target.measure else None),
        "kind": kind,
        "key": target.key,
        "timestamp": timestamp[0] if timestamp else None,
        "timestamp_basis": timestamp[1] if timestamp else None,
        "health": "damaged" if diagnostics or target.measure is None else "ok",
        "attachment": attachment,
        "store_key": store_key,
        "store_id": store_id,
        "source_slugs": source_slugs,
        "display_url": display_url,
        "diagnostics": diagnostics,
    }


def _catalog(tree: CacheTree, inventory: _Inventory) -> None:
    scan = inventory.scan
    source_names = scan.names(
        tree, (SOURCES,), present=SOURCES in inventory.root.names, finder_metadata=True
    )
    inventory.alias_complete = not scan.incomplete and all(is_slug(name) for name in source_names)
    store_names = scan.names(
        tree,
        (REPOSITORY_STORES,),
        present=REPOSITORY_STORES in inventory.root.names,
        finder_metadata=True,
    )
    source_rows = [_source(tree, scan, name) for name in source_names if is_slug(name)]
    store_rows = [_store(tree, scan, name) for name in store_names if is_store_key(name)]
    inventory.alias_complete &= all(item.alias_known for item in source_rows)
    references: dict[str, list[_Source]] = {}
    for item in source_rows:
        if item.alias is not None:
            references.setdefault(item.alias.store_id, []).append(item)
    store_keys: dict[str, list[str]] = {}
    for repo in store_rows:
        if repo.identity is not None:
            store_keys.setdefault(repo.identity.id, []).append(repo.target.key)
    unreadable_keys = [repo.target.key for repo in store_rows if repo.identity is None]
    for item in source_rows:
        timestamp: Timestamp | None = None
        if item.identity is not None and item.age_known:
            timestamp = (
                (item.opened, "last_opened_at")
                if item.opened
                else (item.identity.created_at, "created_at")
            )
        store_id = item.alias.store_id if item.alias else None
        matches = store_keys.get(store_id, []) if store_id else []
        store_key = matches[0] if len(matches) == 1 else None
        attachment: Attachment = "unattached"
        if not item.alias_known or len(matches) > 1:
            attachment = "unknown"
        elif store_key:
            attachment = "attached"
        elif store_id:
            attachment = (
                "unknown"
                if any(store_key_matches_identity(key, store_id) for key in unreadable_keys)
                else "dangling"
            )
        row = _entry(
            item.target,
            _SOURCE,
            timestamp,
            attachment,
            store_key=store_key,
            store_id=store_id,
            source_slugs=[],
            display_url=re.split(r"[?#]", redact_userinfo(item.identity.display_url), maxsplit=1)[0]
            if item.identity
            else None,
            diagnostics=item.diagnostics,
        )
        inventory.candidates.append(
            _Candidate(row, item.target, item.identity is not None, item.alias_known)
        )
    for repo in store_rows:
        store_id = repo.identity.id if repo.identity else None
        refs = references.get(store_id, []) if store_id else []
        timestamp = None
        if (
            repo.identity is not None
            and repo.age_known
            and inventory.alias_complete
            and all(item.age_known for item in refs)
        ):
            recorded: list[Timestamp] = [(repo.identity.created_at, "created_at")]
            if repo.fetched:
                recorded.append((repo.fetched, "last_fetch_at"))
            recorded.extend((item.opened, "source_last_opened_at") for item in refs if item.opened)
            timestamp = max(recorded, key=lambda point: datetime.fromisoformat(point[0]))
        attachment = "unknown"
        if repo.identity is not None:
            if refs:
                attachment = "referenced"
            elif inventory.alias_complete:
                attachment = "unreferenced"
        row = _entry(
            repo.target,
            _STORE,
            timestamp,
            attachment,
            store_key=repo.target.key,
            store_id=store_id,
            source_slugs=[item.target.key for item in refs],
            display_url=None,
            diagnostics=repo.diagnostics,
        )
        inventory.candidates.append(
            _Candidate(row, repo.target, repo.identity is not None, inventory.alias_complete)
        )
    for area, names, validate in (
        (SOURCES, source_names, is_slug),
        (REPOSITORY_STORES, store_names, is_store_key),
    ):
        for name in names:
            if not validate(name):
                scan.problem(f"Unrecognized {area} entry {name!r}.")
    inventory.candidates.sort(key=_row_order)


def _row_order(candidate: _Candidate) -> tuple[bool, int, str, str]:
    size = candidate.row["allocated_bytes"]
    return size is None, -(size or 0), candidate.row["kind"], candidate.row["key"]


def _inventory(tree: CacheTree, root: _Root) -> _Inventory:
    inventory = _Inventory(root, _Scan(), metadata=root.metadata)
    scan = inventory.scan
    if root.blocked:
        scan.problem(root.blocked)
    if root.admission == "legacy":
        scan.diagnostics.append(
            "Close older cache users, then reopen a cached source with this release or review "
            "whole-cache cleanup before applying with --admit-legacy."
        )
    if root.layout and root.layout.format in ("f03", LAYOUT_FORMAT):
        _catalog(tree, inventory)
    for area in _AREAS:
        if area in root.names:
            inventory.areas[area] = scan.measure(tree, _Target((area,), area, area))
    inventory.pending, inventory.pending_complete = _pending(tree, scan)
    for item in inventory.pending:
        if item.original == (FONTS,):
            # Older cleaners detached editable files along with the binaries.
            scan.diagnostics.append(
                f"Kept {'/'.join(item.path)}. Check its installed directory for fontset edits."
            )
    return inventory


def _selected_rows(
    inventory: _Inventory, cutoff: str | None, min_size: int | None
) -> tuple[list[_Candidate], list[_Candidate]]:
    matches: list[_Candidate] = []
    unknown: list[_Candidate] = []
    boundary = datetime.fromisoformat(cutoff) if cutoff else None
    for item in inventory.candidates:
        timestamp = item.row["timestamp"]
        size = item.row["allocated_bytes"]
        if (boundary is not None and timestamp is None) or (min_size is not None and size is None):
            unknown.append(item)
            continue
        if (
            boundary is not None
            and timestamp is not None
            and datetime.fromisoformat(timestamp) >= boundary
        ):
            continue
        if min_size is not None and size is not None and size < min_size:
            continue
        matches.append(item)
    return matches, unknown


def _pending_result(inventory: _Inventory) -> PendingResult:
    return {
        **_size(_sum(inventory.pending) if inventory.pending_complete else None),
        "entries": [entry.result() for entry in inventory.pending],
    }


def _area_size(inventory: _Inventory, area: str) -> SizeResult:
    target = inventory.areas.get(area)
    return _size(_sum([target]) if target else Bytes())


def _filesystem_result(home: Path, filesystem: CacheFilesystemReport | None) -> FilesystemResult:
    report = filesystem if filesystem is not None else inspect_cache_filesystem(home)
    return {
        "resolved_path": str(report.resolved_path),
        "mount_point": report.mount_point,
        "fs_type": report.fs_type,
        "sqlite_wal_safe": report.sqlite_wal_safe,
        "classification": report.classification,
        "reason": report.reason,
        "remedy": report.remedy,
        "relocated_from": str(report.relocated_from) if report.relocated_from is not None else None,
    }


def _result(
    home: Path,
    inventory: _Inventory,
    rows: Sequence[_Candidate],
    status: Status,
    *,
    filesystem: CacheFilesystemReport | None = None,
) -> CacheResult:
    root = inventory.root
    totals_known = (
        not (set(root.names) - _TOP_LEVEL)
        and inventory.pending_complete
        and inventory.metadata is not None
    )
    total = _sum([*inventory.areas.values(), *inventory.pending]) if totals_known else None
    if total is not None and inventory.metadata is not None:
        total += inventory.metadata
    return {
        "status": status,
        "cache_root": str(home),
        "layout": root.layout.format if root.layout else None,
        "admission": root.admission,
        "filesystem": _filesystem_result(home, filesystem),
        "entries": [item.row for item in rows],
        "total": _size(total),
        "matching": _size(_sum([item.target for item in rows])),
        "staging": _area_size(inventory, STAGING),
        "plugins": _area_size(inventory, PLUGINS),
        "fonts": _area_size(inventory, FONTS),
        "legacy_areas": {
            area: _area_size(inventory, area) for area in _AREAS if area in inventory.areas
        }
        if root.admission == "legacy"
        else {},
        "pending_cleanup": _pending_result(inventory),
        "incomplete": inventory.scan.incomplete,
        "diagnostics": inventory.scan.diagnostics,
    }


def _empty() -> _Inventory:
    return _Inventory(_Root((), None, "empty"), _Scan())


def cache_inventory(
    home: Path,
    *,
    cutoff: str | None = None,
    min_size: int | None = None,
    filesystem: CacheFilesystemReport | None = None,
) -> CacheResult:
    """Inventory a cache without opening it for use or creating files."""

    try:
        resolved = _validate_separation(home)
        try:
            with pinned_cache(home) as tree:
                inventory = _inventory(tree, _root(tree))
        except FileNotFoundError:
            if os.path.lexists(home):
                raise
            inventory = _empty()
        rows, _ = _selected_rows(inventory, cutoff, min_size)
        return _result(resolved, inventory, rows, "listed", filesystem=filesystem)
    except (StorageDirectoryError, *_REFUSALS) as error:
        raise CacheMaintenanceError(str(error)) from error


@dataclass(frozen=True, slots=True)
class _Request:
    exact: frozenset[tuple[str, str]]
    cutoff: str | None
    min_size: int | None
    whole: bool
    admit_legacy: bool
    fonts_only: bool = False

    @property
    def threshold(self) -> bool:
        return self.cutoff is not None or self.min_size is not None


@dataclass(slots=True)
class _Plan:
    rows: list[_Candidate]
    selected: list[_Target]
    keep_published: list[_Target]
    excluded: list[_Candidate]


def _plan(tree: CacheTree | None, inventory: _Inventory, request: _Request) -> _Plan:
    rows = inventory.candidates
    if request.fonts_only or request.whole:
        selected = [
            item
            for item in inventory.pending
            if item.original == _FONT_BLOBS or (request.whole and item.original[0] != FONTS)
        ]
        if tree is not None:
            for area, target in inventory.areas.items():
                if area == FONTS:
                    # The manifest records which installed copies can upgrade.
                    # Retain that provenance, all edits, and the live lock files.
                    if target.measure is None or tree.names(_FONT_BLOBS):
                        selected.append(
                            inventory.scan.measure(tree, _Target(_FONT_BLOBS, FONTS, BLOBS_DIRNAME))
                        )
                elif request.whole and (
                    target.measure is None or tree.names((area,), absent_ok=False)
                ):
                    selected.append(target)
        selected.sort(key=lambda item: (_AREAS.index(item.original[0]), item.path))
        return _Plan(rows if request.whole else [], selected, [], [])
    if request.threshold:
        rows, excluded = _selected_rows(inventory, request.cutoff, request.min_size)
        return _Plan(rows, [item.target for item in rows], [], excluded)

    published = {(item.target.kind, item.target.key): item for item in rows}
    pending: dict[tuple[str, str], list[_Target]] = {}
    for item in inventory.pending:
        if item.kind in (_SOURCE, _STORE):
            pending.setdefault((item.kind, item.key), []).append(item)
    selected = []
    kept: list[_Target] = []
    matching: list[_Candidate] = []
    for selector in sorted(request.exact):
        on_disk = published.get(selector)
        old = pending.get(selector)
        if not old and on_disk is None:
            raise UnknownSelectorError(f"Unknown cache {selector[0]} {selector[1]!r}.")
        if on_disk is not None:
            matching.append(on_disk)
        if old:
            selected.extend(old)
            if on_disk is not None:
                kept.append(on_disk.target)
        elif on_disk is not None:
            selected.append(on_disk.target)
    matching.sort(key=_row_order)
    return _Plan(matching, selected, kept, [])


def _cleanup_result(
    home: Path,
    inventory: _Inventory,
    plan: _Plan,
    status: Status,
    *,
    filesystem: CacheFilesystemReport | None = None,
) -> CleanupResult:
    kinds = {item.kind for item in plan.selected}
    consequences = [
        message
        for kind, message in _CONSEQUENCES.items()
        if kind in kinds
        or (kind == _SOURCE and SOURCES in kinds)
        or (kind == _STORE and REPOSITORY_STORES in kinds)
        or (kind == _STORE and LEGACY_REPOSITORY_STORES in kinds)
    ]
    return {
        **_result(home, inventory, plan.rows, status, filesystem=filesystem),
        "selected": [item.result() for item in plan.selected],
        "removed": [],
        "remaining": [item.result() for item in plan.keep_published],
        "consequences": consequences,
        "excluded": [item.target.result() for item in plan.excluded],
        "error": None,
    }


def _validate_plan(tree: CacheTree, inventory: _Inventory, request: _Request, plan: _Plan) -> None:
    if request.threshold and inventory.scan.incomplete:
        raise CacheMaintenanceError(
            "Threshold cleanup requires a complete inventory. " + inventory.scan.diagnostics[0]
        )
    if request.whole and not inventory.pending_complete:
        raise CacheMaintenanceError(
            "Whole-cache cleanup cannot verify all pending payloads. "
            + inventory.scan.diagnostics[-1]
        )
    published = {item.original for item in plan.selected if item.pending is None}
    for item in plan.rows:
        if request.whole or item.target.original not in published:
            continue
        if not item.identity_valid or not item.alias_known:
            raise CacheMaintenanceError(
                f"Cannot validate the identity and affected aliases of {item.target.key!r}."
            )
    for target in plan.selected:
        if target.measure is None:
            reasons = [
                line for line in inventory.scan.diagnostics if f"{'/'.join(target.path)!r}" in line
            ]
            reason = f" {reasons[0]}" if reasons else ""
            raise CacheMaintenanceError(
                f"Cannot verify cache payload {'/'.join(target.path)!r}.{reason}"
            )
        tree.confirm_payload(target.path, target.measure.identity)
        if target.original == _FONT_BLOBS:
            for name in tree.names(target.path, absent_ok=False):
                if not _FONT_BLOB_NAME.fullmatch(name) or tree.is_directory((*target.path, name)):
                    raise CacheMaintenanceError(f"Cannot clean unrecognized font payload {name!r}.")

    if CLEANUP in inventory.root.names:
        tree.confirm_directory((CLEANUP,))
    if any(target.pending is None for target in plan.selected):
        require_atomic_rename()
    if plan.selected:
        guard_protected_paths(
            tree,
            published_areas=inventory.root.names,
            pending=[(item.original, item.path) for item in inventory.pending],
            selected=[(item.original, item.path) for item in plan.selected],
        )


def _destination(target: _Target, reserved: set[Parts]) -> Parts:
    kind = "area" if len(target.original) == 1 else target.kind
    name = f"{kind}.{target.key}"
    if kind == "area" or (CLEANUP, name) in reserved:
        name += f".{secrets.token_hex(8)}"
    return CLEANUP, name


def _refresh_pending(tree: CacheTree, result: CleanupResult) -> None:
    scan = _Scan()
    pending, complete = _pending(tree, scan)
    result["pending_cleanup"] = {
        **_size(_sum(pending) if complete else None),
        "entries": [item.result() for item in pending],
    }
    result["diagnostics"].extend(scan.diagnostics)
    result["incomplete"] |= not complete


def _recheck_home(tree: CacheTree, resolved: Path) -> None:
    if _validate_separation(tree.home) != resolved:
        raise CacheMaintenanceError("The effective cache directory changed during maintenance.")
    tree.confirm_root()


def _apply(
    tree: CacheTree,
    resolved: Path,
    inventory: _Inventory,
    request: _Request,
    plan: _Plan,
    *,
    filesystem: CacheFilesystemReport | None = None,
) -> CleanupResult:
    result = _cleanup_result(resolved, inventory, plan, "applied", filesystem=filesystem)
    admission = inventory.root.admission == "legacy" and request.admit_legacy
    _validate_plan(tree, inventory, request, plan)
    if not plan.selected and not admission:
        return result
    _recheck_home(tree, resolved)
    remaining = list(plan.selected)
    active: _Target | None = None
    completed = 0
    reserved = {target.path for target in inventory.pending}
    try:
        tree.make_directory((CLEANUP,))
        if admission:
            tree.make_directory((CLEANUP, _ADMISSION))
        for index, target in enumerate(remaining):
            if target.pending is not None:
                continue
            assert target.measure is not None
            _recheck_home(tree, resolved)
            pending = _destination(target, reserved)
            active = _Target(
                target.original, target.kind, target.key, target.measure, pending, target.links
            )
            if target.original == _FONT_BLOBS:
                # Serialize the rename with publication, never the network fetch.
                with font_store_lock(tree.home):
                    tree.detach(target.original, pending, target.measure.identity)
            else:
                tree.detach(target.original, pending, target.measure.identity)
            remaining[index] = active
            active = None
        if admission:
            write_admitted_layout(tree.home, previous=inventory.root.layout, root_fd=tree.root_fd)
            result["layout"] = LAYOUT_FORMAT
            result["admission"] = "current"
        if request.whole:
            # Keep the published payload skeleton available even when an earlier apply
            # stopped after a move and before recreating one of these directories.
            for area in (SOURCES, REPOSITORY_STORES, STAGING, PLUGINS, FONTS):
                if area in inventory.root.names or any(
                    item.original == (area,) for item in remaining
                ):
                    tree.make_directory((area,))
        for target in remaining:
            assert target.pending is not None and target.measure is not None
            _recheck_home(tree, resolved)
            tree.remove_pending(
                target.pending,
                target.measure.identity,
                original=target.original,
                opaque_at=target.opaque_at,
                links=target.link_paths(),
                git_payload=target.git_payload,
                finder_metadata=target.finder_metadata,
            )
            result["removed"].append(target.result())
            completed += 1
    except (CacheMaintenanceError, LayoutError, StorageDirectoryError, *_REFUSALS) as error:
        result["status"] = "incomplete"
        result["incomplete"] = True
        result["error"] = str(error)
    remaining = remaining[completed:]
    _refresh_pending(tree, result)
    pending = {item["path"]: item for item in result["pending_cleanup"]["entries"]}
    if active is not None:
        # An I/O failure after the atomic rename can interrupt its directory flush.
        # Report wherever the pathname now lies; never assume the rename did not take.
        result_row = pending.get("/".join(active.path))
        if result_row is not None:
            remaining = [
                active if item.original == active.original and item.pending is None else item
                for item in remaining
            ]
    result["remaining"].extend(
        pending.get("/".join(item.path), item.result()) for item in remaining
    )
    return result


def _run_cleanup(
    tree: CacheTree,
    resolved: Path,
    request: _Request,
    *,
    apply: bool,
    filesystem: CacheFilesystemReport | None = None,
) -> CleanupResult:
    root = _root(tree)
    if not apply:
        inventory = _inventory(tree, root)
        plan = _plan(tree, inventory, request)
        result = _cleanup_result(resolved, inventory, plan, "preview", filesystem=filesystem)
        if root.blocked:
            result["error"] = root.blocked
        else:
            try:
                _validate_plan(tree, inventory, request, plan)
            except (CacheMaintenanceError, *_REFUSALS) as error:
                result["error"] = str(error)
        return result
    if root.blocked:
        raise CacheMaintenanceError(root.blocked)
    if root.admission == "empty":
        inventory = _empty()
        return _cleanup_result(
            resolved, inventory, _plan(None, inventory, request), "applied", filesystem=filesystem
        )
    if root.admission == "legacy" and not request.admit_legacy and not request.fonts_only:
        raise CacheMaintenanceError(
            "Close older Metabrowser sessions and reopen a cached source with this release, "
            "or review whole-cache cleanup and use --all --apply --admit-legacy."
        )
    admit = root.admission == "legacy" and not request.fonts_only
    create_lease = admit or root.layout is None
    if create_lease:
        # Validate every payload before installing the lease in a legacy or fonts-only
        # root. Repeat the verification once exclusive access actually protects the
        # selection.
        inventory = _inventory(tree, root)
        _validate_plan(tree, inventory, request, _plan(tree, inventory, request))
    _recheck_home(tree, resolved)
    with exclusive_cache_lease(tree.home, create=create_lease, root_fd=tree.root_fd):
        _recheck_home(tree, resolved)
        locked_root = _root(tree)
        if locked_root.blocked or locked_root.admission != root.admission:
            raise CacheMaintenanceError(
                locked_root.blocked or "Cache admission changed before cleanup."
            )
        inventory = _inventory(tree, locked_root)
        plan = _plan(tree, inventory, request)
        return _apply(tree, resolved, inventory, request, plan, filesystem=filesystem)


def cache_cleanup(
    home: Path,
    *,
    sources: Sequence[str] = (),
    stores: Sequence[str] = (),
    cutoff: str | None = None,
    min_size: int | None = None,
    all_entries: bool = False,
    fonts_only: bool = False,
    apply: bool = False,
    admit_legacy: bool = False,
    filesystem: CacheFilesystemReport | None = None,
) -> CleanupResult:
    """Preview or apply an explicit offline selection under a cache-wide lease."""

    exact = frozenset(
        [*((_SOURCE, name) for name in sources), *((_STORE, name) for name in stores)]
    )
    request = _Request(exact, cutoff, min_size, all_entries, admit_legacy, fonts_only=fonts_only)
    if sum((bool(exact), request.threshold, all_entries, fonts_only)) != 1:
        raise CacheMaintenanceError(
            "Select exact entries, thresholds, --fonts, or the whole cache."
        )
    if admit_legacy and not (apply and all_entries):
        raise CacheMaintenanceError("Legacy admission requires whole-cache apply.")
    if not all(is_slug(name) for name in sources) or not all(is_store_key(name) for name in stores):
        raise CacheMaintenanceError("Source slugs and store keys must be complete exact selectors.")
    try:
        resolved = _validate_separation(home)
        try:
            with pinned_cache(home) as tree:
                return _run_cleanup(tree, resolved, request, apply=apply, filesystem=filesystem)
        except FileNotFoundError:
            # Missing cache homes are empty. A missing lease or selection in a live root
            # is an operational refusal and is never treated as an empty home.
            if os.path.lexists(home):
                raise
            inventory = _empty()
            return _cleanup_result(
                resolved,
                inventory,
                _plan(None, inventory, request),
                "applied" if apply else "preview",
                filesystem=filesystem,
            )
    except (StorageDirectoryError, *_REFUSALS) as error:
        raise CacheMaintenanceError(str(error)) from error
