"""Durable, disposable PR cores bound to the repository catalog's private identity.

A core is useful after its freshness window or a process restart. Cores live as Tier 2
blobs in :class:`~metabrowser.cache.provider_blobs.ProviderBlobStore`
(``blob_meta.kind = 'pull_core'``) and source-wide preparation holds live in ``repo_ops``
(``key = 'cores_refresh'``), both verified atomically against ``catalog.sqlite3``'s
``checkpoint`` without holding any source-alias lock. No read fetches.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict

from metabrowser.builtin_plugins.github.pull_catalog import (
    CatalogMember,
    CatalogState,
    OpRow,
    _state,
    catalog_blob_store,
    catalog_members,
    catalog_read_v5,
    catalog_write_tx,
    select_catalog_members,
    select_repo_op,
    update_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import parse_stamp
from metabrowser.builtin_plugins.github.pull_record import (
    MAX_PULL_RECORD_BYTES,
    PullRefreshStamp,
    PullRequest,
)
from metabrowser.builtin_plugins.github.served_pull import PullCorePreview, make_core_preview
from metabrowser.cache.paths import source_pulls_blobs
from metabrowser.cache.provider_blobs import (
    BlobMeta,
    StagedBlob,
    blob_is_referenced,
    blob_still_staged,
    select_blob_meta,
    stat_blob_mtime_ns,
    unlink_unreferenced_blob_best_effort,
    upsert_blob_meta,
)

PULL_CORE_BLOB_KIND: Final = "pull_core"
CORES_REFRESH_OP_KEY: Final = "cores_refresh"


class CachedCore(BaseModel):
    """One core as a page may show it before its record: the pull request, no operational status.

    ``schema_version`` 2 took out the pull request's ``mergeable``, which is its status's
    (:mod:`.pull_status`); a core of another version reads as none and is prepared again.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[2] = 2
    source: str
    repository_id: str
    reader: str
    epoch: str
    fingerprint: str
    observed_at: str
    pull: PullRequest


def _identity(catalog: CatalogState) -> tuple[str, str, str, str]:
    return catalog.source, catalog.repository_id, catalog.reader, catalog.epoch


def read_cached_core(
    home: Path,
    slug: str,
    number: int,
    *,
    fresh_only: bool = False,
    reader: str | None = None,
    reader_identity: tuple[str, str, str, str] | None = None,
    snapshot: tuple[CatalogState | None, Mapping[int, CatalogMember]] | None = None,
    initial_meta: BlobMeta | None = None,
) -> PullCorePreview | None:
    """Read one bounded core and validate it against one current catalog snapshot.

    A caller that already read *snapshot*, the checkpoint and the members it checks a
    batch against, passes it, and the catalog is not opened again for each core. When
    *initial_meta* is supplied, the blob is opened directly without a per-core SQLite
    query unless a concurrent replacement forces a retry.
    """

    found = catalog_blob_store(home, slug).read_bytes(
        PULL_CORE_BLOB_KIND,
        str(number),
        max_bytes=MAX_PULL_RECORD_BYTES,
        shared="refuse",
        initial_meta=initial_meta,
    )
    if found.status != "ok" or found.data is None:
        return None
    try:
        entry = CachedCore.model_validate_json(found.data)
        observed = parse_stamp(entry.observed_at)
        catalog, members = (
            catalog_members(home, slug, "all", (number,)) if snapshot is None else snapshot
        )
        if (
            catalog is None
            or number not in members
            or entry.pull.number != number
            or (
                reader is not None
                and entry.reader != reader
                and (reader_identity is None or reader_identity == _identity(catalog))
            )
            or (entry.source, entry.repository_id, entry.reader, entry.epoch) != _identity(catalog)
            or (fresh_only and entry.fingerprint != members[number].fingerprint.hex())
        ):
            return None
        return make_core_preview(entry.source, entry.reader, entry.pull, observed, "not_started")
    except ValueError:
        return None


def write_cached_cores(
    home: Path,
    slug: str,
    catalog: CatalogState,
    members: dict[int, CatalogMember],
    cores: dict[int, PullRequest],
    observed_at: datetime,
) -> dict[int, PullCorePreview]:
    """Publish a batch only while the same catalog identity and members still hold.

    Step 1 stages each serialized core blob lock-free outside SQLite; Step 2 verifies
    ``checkpoint`` identity and ``pulls`` row fingerprints and upserts all matching
    ``blob_meta('pull_core', ...)`` pointers in one short WAL ``BEGIN IMMEDIATE``
    transaction; Step 3 unlinks any replaced or unused blobs best-effort.
    """

    if not cores:
        return {}
    current, now = catalog_members(home, slug, "all", tuple(cores))
    if current is None or _identity(current) != _identity(catalog):
        return {}

    store = catalog_blob_store(home, slug, source_label=catalog.source)
    blobs_rel = source_pulls_blobs(slug)
    staged_batch: dict[int, tuple[StagedBlob, PullCorePreview]] = {}
    for number, core in cores.items():
        if now.get(number) != members.get(number):
            continue
        preview = make_core_preview(
            catalog.source, catalog.reader, core, observed_at, "not_started"
        )
        entry = CachedCore(
            source=catalog.source,
            repository_id=catalog.repository_id,
            reader=catalog.reader,
            epoch=catalog.epoch,
            fingerprint=members[number].fingerprint.hex(),
            observed_at=preview["observed_at"],
            pull=core,
        )
        data = entry.model_dump_json().encode("utf-8")
        if len(data) > MAX_PULL_RECORD_BYTES:
            raise ValueError("the core exceeds the existing PR record read budget")
        staged_batch[number] = (store.stage(data), preview)

    if not staged_batch:
        return {}

    numbers = tuple(staged_batch)

    def commit_batch(
        db: sqlite3.Connection,
    ) -> tuple[dict[int, PullCorePreview], list[tuple[str, int | None]]]:
        live_state, live_members = select_catalog_members(db, "all", numbers)
        if live_state is None or _identity(live_state) != _identity(catalog):
            unused: list[tuple[str, int | None]] = [
                (staged.blob_sha256, staged.mtime_ns)
                for staged, _ in staged_batch.values()
                if staged.created_new
            ]
            return {}, unused
        published: dict[int, PullCorePreview] = {}
        cleanup: list[tuple[str, int | None]] = []
        for number, (staged, preview) in staged_batch.items():
            if live_members.get(number) != members.get(number) or not blob_still_staged(
                home, blobs_rel, staged
            ):
                if staged.created_new:
                    cleanup.append((staged.blob_sha256, staged.mtime_ns))
                continue
            prev_meta = select_blob_meta(db, PULL_CORE_BLOB_KIND, str(number))
            old_mtime = (
                stat_blob_mtime_ns(home, blobs_rel, prev_meta.blob_sha256)
                if prev_meta is not None and prev_meta.blob_sha256 != staged.blob_sha256
                else None
            )
            replaced = upsert_blob_meta(
                db,
                BlobMeta(
                    kind=PULL_CORE_BLOB_KIND,
                    entity_key=str(number),
                    revision=uuid.uuid4().hex,
                    blob_sha256=staged.blob_sha256,
                    byte_size=staged.byte_size,
                    reader=catalog.reader,
                    observed_at=preview["observed_at"],
                ),
            )
            if replaced is not None:
                cleanup.append((replaced, old_mtime))
            published[number] = preview
        return published, cleanup

    published, cleanup = catalog_write_tx(home, slug, commit_batch, source_label=catalog.source)
    if cleanup:

        def is_referenced(sha: str) -> bool:
            return catalog_read_v5(
                home, slug, lambda db: blob_is_referenced(db, sha), default=False
            )

        for sha, expected_mtime in cleanup:
            unlink_unreferenced_blob_best_effort(
                home,
                blobs_rel,
                sha,
                expected_mtime_ns=expected_mtime,
                is_referenced=is_referenced,
            )
    return published


class CachedCoreFailure(BaseModel):
    """A source-wide provider hold, with the same private identity as the core cache."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    source: str
    repository_id: str
    reader: str
    epoch: str
    failure: PullRefreshStamp


def _parse_core_failure(body: str, catalog: CatalogState) -> PullRefreshStamp | None:
    if len(body.encode("utf-8")) > MAX_PULL_RECORD_BYTES:
        return None
    import json

    from metabrowser.builtin_plugins.github.pull_record import normalize_persisted_stamp_outcome

    try:
        decoded = json.loads(body)
        if isinstance(decoded, dict) and "failure" in decoded:
            decoded = {
                **decoded,
                "failure": normalize_persisted_stamp_outcome(decoded["failure"]),
            }
        entry = CachedCoreFailure.model_validate(decoded)
    except ValueError:
        return None
    if (entry.source, entry.repository_id, entry.reader, entry.epoch) != _identity(catalog):
        return None
    return entry.failure


def read_core_failure(home: Path, slug: str) -> PullRefreshStamp | None:
    """Read the latest preparation failure from ``repo_ops`` without creating files."""

    def query(db: sqlite3.Connection) -> PullRefreshStamp | None:
        catalog = _state(db, allow_previous=True)
        if catalog is None:
            return None
        row = select_repo_op(db, CORES_REFRESH_OP_KEY)
        return None if row is None else _parse_core_failure(row.body, catalog)

    return catalog_read_v5(home, slug, query, default=None)


def write_core_failure(
    home: Path, slug: str, catalog: CatalogState, failure: PullRefreshStamp
) -> None:
    """Persist the latest preparation outcome in ``repo_ops`` without replacing useful cores."""

    body = CachedCoreFailure(
        source=catalog.source,
        repository_id=catalog.repository_id,
        reader=catalog.reader,
        epoch=catalog.epoch,
        failure=failure,
    ).model_dump_json()

    def update(db: sqlite3.Connection, held_row: OpRow | None) -> tuple[str | None, None]:
        current = _state(db)
        if current is None or _identity(current) != _identity(catalog):
            return None, None
        previous = _parse_core_failure(held_row.body, current) if held_row is not None else None
        if previous is not None and (
            parse_stamp(previous.at) > parse_stamp(failure.at)
            or (
                previous.at == failure.at
                and previous.outcome != "succeeded"
                and failure.outcome == "succeeded"
            )
        ):
            return None, None
        return body, None

    update_repo_op(home, slug, CORES_REFRESH_OP_KEY, update, source_label=catalog.source)
