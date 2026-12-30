"""Protect durable storage, local repository origins, and lenders during cleanup."""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Iterator, Sequence
from itertools import chain
from pathlib import Path
from typing import Literal
from urllib.parse import unquote_to_bytes

from pydantic import ValidationError
from softschema.validate import parse_yaml_text

from metabrowser.cache.atomic import MAX_RECORD_BYTES, RecordError, parse_record
from metabrowser.cache.identity import identity_digest, source_identity
from metabrowser.cache.locks import is_entry_name
from metabrowser.cache.maintenance_tree import CacheTree, Parts, UnsafeCacheTreeError
from metabrowser.cache.paths import FONTS, REPOSITORY_STORES, SOURCES, STAGING
from metabrowser.cache.records import (
    REPOSITORY_SOURCE_CONTRACT_ID,
    REPOSITORY_STORE_CONTRACT_ID,
    RepositorySource,
    RepositoryStore,
    StoreLender,
)
from metabrowser.cache.store_rename import (
    LEGACY_REPOSITORY_STORES,
    LEGACY_SOURCE_CONTRACT_ID,
    f02_slug_parts,
)
from metabrowser.cache.urls import GitSource, classify_root_argument
from metabrowser.home import configuration_directory, state_directory

type Locations = Sequence[tuple[Parts, Parts]]
type RecordKind = Literal["source", "store"]
type Protected = tuple[Path, str]

_PAYLOAD_AREAS = frozenset(
    (SOURCES, REPOSITORY_STORES, LEGACY_REPOSITORY_STORES, STAGING, "plugins", FONTS)
)


def _locations(
    tree: CacheTree, published_areas: Sequence[str], pending: Locations
) -> Iterator[tuple[str, Parts, str]]:
    """Find the physical record parents, including those in a detached whole area."""

    for original, physical in chain((((area,), (area,)) for area in published_areas), pending):
        area = original[0]
        if area not in (SOURCES, REPOSITORY_STORES, LEGACY_REPOSITORY_STORES, STAGING):
            continue
        if len(original) > 1:
            yield area, physical, original[-1]
            continue
        for name in tree.names(physical, absent_ok=False):
            if area == STAGING and not is_entry_name(name):
                continue
            directory = (*physical, name)
            if tree.is_directory(directory):
                yield area, directory, name


def _record_paths(
    tree: CacheTree, directory: Parts, name: str, kind: RecordKind
) -> Iterator[Protected]:
    record_path = (*directory, f"{kind}.yml")
    try:
        raw = tree.read_prefix(record_path, MAX_RECORD_BYTES + 1)
    except FileNotFoundError:
        return
    description = f"Repository {kind} record {'/'.join(record_path)!r}"
    if len(raw) > MAX_RECORD_BYTES:
        raise UnsafeCacheTreeError(f"{description} is too large to verify protected repositories.")

    contract = REPOSITORY_SOURCE_CONTRACT_ID if kind == "source" else REPOSITORY_STORE_CONTRACT_ID
    try:
        record = parse_record(raw, contract, tree.home.joinpath(*record_path))
    except RecordError:
        # Whole cleanup can include damaged cache records. If a record still contains
        # evidence of a local repository, validate that part before allowing removal.
        yield from _damaged_record_paths(raw, description, kind, name)
        return
    if isinstance(record, RepositorySource) and (
        record.transport == "file" or record.clone_url.lower().startswith("file:")
    ):
        yield _origin(record.clone_url, description), "file origin"
    if isinstance(record, RepositoryStore) and record.lender is not None:
        yield from _lender_paths(record.lender)


def _damaged_record_paths(
    raw: bytes, description: str, kind: RecordKind, name: str
) -> Iterator[Protected]:
    try:
        document = parse_yaml_text(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as error:
        hint = b"file:" if kind == "source" else b"lender"
        if hint in raw.lower():
            raise UnsafeCacheTreeError(
                f"{description} has unverified local repository details."
            ) from error
        return
    values = document.get(kind) if isinstance(document, dict) else None
    if not isinstance(values, dict):
        return
    if kind == "store":
        lender = values.get("lender")
        if lender is not None:
            try:
                yield from _lender_paths(StoreLender.model_validate(lender))
            except ValidationError as error:
                raise UnsafeCacheTreeError(
                    f"{description} has an unverifiable overlay lender."
                ) from error
        return
    address = values.get("clone_url")
    if values.get("transport") != "file" and not (
        isinstance(address, str) and address.lower().startswith("file:")
    ):
        return
    if not isinstance(address, str):
        raise UnsafeCacheTreeError(f"{description} has an unverifiable file origin.")
    origin = _origin(address, description)
    try:
        identity = source_identity("file", address)
    except ValueError as error:
        raise UnsafeCacheTreeError(f"{description} has an unverifiable file origin.") from error
    legacy_slug = f02_slug_parts(name)
    header = document.get("softschema")
    if not (
        isinstance(header, dict)
        and header.get("contract") == LEGACY_SOURCE_CONTRACT_ID
        and legacy_slug is not None
        and values.get("slug") == name
        and values.get("id") == identity
        and identity_digest(identity).startswith(legacy_slug[1])
    ):
        raise UnsafeCacheTreeError(f"{description} has an unverifiable file origin.")
    yield origin, "file origin"


def _origin(url: str, description: str) -> Path:
    source = classify_root_argument(url)
    if not isinstance(source, GitSource) or source.transport != "file":
        raise UnsafeCacheTreeError(f"{description} has an unverifiable file origin.")
    return Path(os.fsdecode(unquote_to_bytes(source.normalized.removeprefix("file://"))))


def _lender_paths(lender: StoreLender) -> Iterator[Protected]:
    objects = Path(lender.objects)
    yield Path(lender.checkout), "overlay lender checkout"
    yield objects.parent, "overlay lender Git directory"
    yield objects, "overlay lender object directory"


def _path_key(path: Path) -> Parts:
    # APFS can resolve case and Unicode spelling variants to the same path. On a
    # case-sensitive volume refusing a spelling collision is the conservative result.
    return tuple(unicodedata.normalize("NFC", part).casefold() for part in path.parts)


def _protected_path(path: Path) -> tuple[Path, os.stat_result | None]:
    try:
        resolved = path.resolve(strict=True)
        return resolved, resolved.stat()
    except FileNotFoundError:
        # Missing lenders are normal. Resolve their extant components, including a
        # dangling symlink into a detached or otherwise missing cache publication.
        return path.resolve(), None


def _prefixes(home: Path, root: Path, locations: Locations) -> dict[Parts, Parts]:
    return {
        _path_key(base.joinpath(*parts)): parts
        for original, physical in locations
        for base in (home, root)
        for parts in (original, physical)
    }


def _containing_payload(path: Path, prefixes: dict[Parts, Parts]) -> Parts | None:
    key = _path_key(path)
    return next(
        (prefixes[key[:length]] for length in range(1, len(key) + 1) if key[:length] in prefixes),
        None,
    )


def guard_protected_paths(
    tree: CacheTree,
    *,
    published_areas: Sequence[str],
    pending: Locations,
    selected: Locations,
) -> None:
    """Keep durable directories and the records protecting repositories intact."""

    protected: set[tuple[Path, str, Parts]] = set()
    for area, physical, name in _locations(tree, published_areas, pending):
        if area in (SOURCES, STAGING):
            protected.update(
                (path, description, physical)
                for path, description in _record_paths(tree, physical, name, "source")
            )
        if area != SOURCES:
            protected.update(
                (path, description, physical)
                for path, description in _record_paths(tree, physical, name, "store")
            )
    root = tree.home.resolve(strict=True)
    # Include the original spelling of a detached tree. When the target has already
    # moved, a recorded path into its original tree can be absent or name a replacement.
    prefixes = _prefixes(tree.home, root, selected)
    published = [((area,), (area,)) for area in published_areas if area in _PAYLOAD_AREAS]
    managed = [*published, *pending]
    managed_prefixes = _prefixes(tree.home, root, managed)
    selected_paths = {physical for _, physical in selected}
    identities: dict[tuple[int, int], str] = {}
    recorded_identities: dict[tuple[int, int], str] = {}
    root_device = os.fstat(tree.root_fd).st_dev
    # A bind mount may expose a nested cache directory under an unrelated path.
    for durable, description in (
        (configuration_directory(), "the configuration directory"),
        (state_directory(), "the state directory"),
    ):
        _, status = _protected_path(durable)
        if status is not None and status.st_dev == root_device:
            identities[status.st_dev, status.st_ino] = description
    for path, description, evidence in sorted(protected):
        removes_evidence = any(
            evidence[:length] in selected_paths for length in range(1, len(evidence) + 1)
        )
        try:
            resolved, status = _protected_path(path)
        except (OSError, RuntimeError) as error:
            raise UnsafeCacheTreeError(f"Cannot verify a recorded {description}.") from error
        for spelling in (Path(os.path.abspath(path)), resolved):
            selected_payload = _containing_payload(spelling, prefixes)
            if selected_payload is not None:
                target = "/".join(selected_payload)
                raise UnsafeCacheTreeError(
                    f"Selected cache payload {target!r} contains a recorded {description}."
                )
            if removes_evidence and _containing_payload(spelling, managed_prefixes) is not None:
                raise UnsafeCacheTreeError(
                    f"Selected cache record {('/'.join(evidence))!r} protects a recorded "
                    f"{description} inside a removable cache payload."
                )
        if status is not None and status.st_dev == root_device:
            identities[status.st_dev, status.st_ino] = f"a recorded {description}"
            if removes_evidence:
                recorded_identities[status.st_dev, status.st_ino] = f"a recorded {description}"
    if identities:
        for _original, physical in selected:
            tree.refuse_matching_inodes(physical, identities)
    if recorded_identities:
        for _original, physical in managed:
            tree.refuse_matching_inodes(physical, recorded_identities)
