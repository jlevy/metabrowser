"""The GitHub issue record: one validated JSON blob per issue, and its bounds.

A record holds what ``gh api`` said about one GitHub issue, as the reader it names saw
it at ``fetched_at``: the issue metadata, description, comments, reactions, assignees,
milestone, issue type, parent/sub-issue relationships, linked pull requests, and
participants. It lives in the source's Model 3
:class:`~metabrowser.cache.provider_blobs.ProviderBlobStore`
(``source_pulls_blobs(slug)/<h[:2]>/<h>.json`` indexed by ``blob_meta`` with
``kind = 'issue_record'`` in ``catalog.sqlite3``), staged lock-free and committed via
SQLite WAL ``BEGIN IMMEDIATE``. Refresh stamps and timings live in ``issue_ops``,
strictly decoupled from pull-request ``pull_ops`` and ``checkpoint``.

Pydantic validates every record on write and read; a record whose ``schema_version`` is
not :data:`ISSUE_RECORD_SCHEMA` is refetched, never migrated. Every read helper is
strictly read-only with zero filesystem side effects across all four WAL states.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import stat
import uuid
from pathlib import Path
from typing import Annotated, Final

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

from metabrowser.builtin_plugins.github import provider_format
from metabrowser.builtin_plugins.github.avatars import AvatarUrl
from metabrowser.builtin_plugins.github.pull_record import (
    API_PAGE_SIZE,
    MAX_BODY_BYTES,
    MAX_LABELS,
    MAX_PULL_REFRESH_BYTES,
    MAX_TEXT_BYTES,
    MAX_TITLE_BYTES,
    ActorSummary,
    GitHubUrl,
    Login,
    PullLabel,
    PullRefreshStamp,
    PullRefreshTiming,
    Reader,
    RecordAbsence,
    RecordTooLargeError,
    Short,
    Timestamp,
    Url,
    _require_published_source,  # pyright: ignore[reportPrivateUsage]
    bare_labels,
    cut_escaped,
    escaped_size,
    github_https_url,
    note_refresh_outcome,
    parse_refresh_stamp_json,
)
from metabrowser.cache.paths import source_pulls_blobs
from metabrowser.cache.provider_blobs import (
    BlobMeta,
    BlobStamp,
    BlobTxResult,
    StagedBlob,
    blob_relative_path,
    select_blob_meta,
    stat_blob_mtime_ns,
    upsert_blob_meta,
)
from metabrowser.home import SharedEntryPolicy
from metabrowser.objects.common import (
    AuthorAssociation,
    IssueState,
    IssueStateReason,
    IssueTypeSummary,
    LinkedEntityRef,
    MilestoneSummary,
    ReactionGroup,
)

log = logging.getLogger(__name__)

# Disposable per-issue record cache schema (replaced on mismatch, never migrated).
ISSUE_RECORD_SCHEMA: Final = provider_format.ISSUE_RECORD_SCHEMA
ISSUE_RECORD_PROJECTION: Final = provider_format.ISSUE_RECORD_PROJECTION

ISSUE_RECORD_BLOB_KIND: Final = "issue_record"
ISSUE_REFRESH_OP_KIND: Final = "record_refresh"
ISSUE_TIMING_OP_KIND: Final = "record_timing"

# Matching pull_record.py's measured discussion bounds: 1,000 comments (10 pages of 100),
# 4 MiB total escaped text budget, and 16 MiB total serialized record cap.
MAX_ISSUE_RECORD_COMMENTS: Final = 1000
MAX_ISSUE_RECORD_SUB_ISSUES: Final = 50
MAX_ISSUE_RECORD_LINKED_PRS: Final = 20
MAX_ISSUE_RECORD_BYTES: Final = 16 * 1024 * 1024
_FLAG_SLACK_BYTES: Final = 16 * 1024
_RECORD_CAS_ATTEMPTS: Final = 6


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SubIssueItem(_Model):
    """One parent or child issue linked through GitHub's sub-issues relationships."""

    number: int = Field(ge=1)
    title: str
    state: IssueState
    state_reason: IssueStateReason | None = None
    html_url: GitHubUrl | None = None


class IssueDetail(_Model):
    """The issue itself: metadata, body, relationships, and participants."""

    number: int = Field(ge=1)
    title: str
    body: str
    body_truncated: bool
    state: IssueState
    state_reason: IssueStateReason | None = None
    labels: Annotated[tuple[PullLabel, ...], BeforeValidator(bare_labels)] = Field(
        default=(), max_length=MAX_LABELS
    )
    author: Login | None
    author_avatar_url: AvatarUrl = None
    author_association: AuthorAssociation = "none"
    author_is_bot: bool = False
    assignees: tuple[ActorSummary, ...] = ()
    milestone: MilestoneSummary | None = None
    issue_type: IssueTypeSummary | None = None
    reactions: tuple[ReactionGroup, ...] = ()
    comments_count: int = Field(default=0, ge=0)
    locked: bool = False
    active_lock_reason: Short | None = None
    pinned: bool = False
    last_edited_at: Timestamp | None = None
    created_at: Timestamp
    updated_at: Timestamp
    closed_at: Timestamp | None = None
    closed_by: Login | None = None
    closed_by_avatar_url: AvatarUrl = None
    parent_issue: SubIssueItem | None = None
    sub_issues: tuple[SubIssueItem, ...] = Field(default=(), max_length=MAX_ISSUE_RECORD_SUB_ISSUES)
    sub_issues_total: int = Field(default=0, ge=0)
    sub_issues_completed: int = Field(default=0, ge=0)
    linked_prs: tuple[LinkedEntityRef, ...] = Field(
        default=(), max_length=MAX_ISSUE_RECORD_LINKED_PRS
    )
    participants: tuple[ActorSummary, ...] = ()
    html_url: GitHubUrl

    @field_validator("linked_prs")
    @classmethod
    def _validate_linked_prs(
        cls, value: tuple[LinkedEntityRef, ...]
    ) -> tuple[LinkedEntityRef, ...]:
        for item in value:
            if item.repository is None:
                if item.href != f"/pull/{item.number}":
                    raise ValueError(f"unexpected local linked PR href: {item.href!r}")
            elif github_https_url(item.href) is None:
                raise ValueError(f"unsafe cross-repo linked PR href: {item.href!r}")
        return value


class IssueRecordComment(_Model):
    """One comment in an issue's conversation."""

    id: int
    author: Login | None
    author_avatar_url: AvatarUrl = None
    author_association: AuthorAssociation = "none"
    author_is_bot: bool = False
    body: str
    body_truncated: bool
    reactions: tuple[ReactionGroup, ...] = ()
    last_edited_at: Timestamp | None = None
    is_minimized: bool = False
    minimized_reason: Short | None = None
    html_url: GitHubUrl | None = None
    created_at: Timestamp
    updated_at: Timestamp


class IssueTruncation(_Model):
    """Which parts of an issue record were bounded."""

    comments: bool
    text: bool


class IssueRecord(_Model):
    """Everything cached about one GitHub issue."""

    schema_version: int
    projection_version: int = Field(default=0, ge=0, le=ISSUE_RECORD_PROJECTION)
    source: Url
    number: int = Field(ge=1)
    fetched_at: Timestamp
    reader: Reader
    etags: dict[
        Annotated[str, StringConstraints(max_length=512)],
        Annotated[str, StringConstraints(max_length=300)],
    ] = Field(max_length=64)
    enriched: bool = False
    issue: IssueDetail
    comments: tuple[IssueRecordComment, ...] = Field(max_length=MAX_ISSUE_RECORD_COMMENTS)
    truncated: IssueTruncation


class IssueObservationSuperseded(Exception):
    """Another writer published a newer or conflicting issue observation first."""

    def __init__(self, current: IssueRecord) -> None:
        super().__init__("a newer issue observation is already cached")
        self.current = current


def apply_issue_text_budget(record: IssueRecord, budget: int = MAX_TEXT_BYTES) -> IssueRecord:
    """Cut description and comment bodies, in record order, once they pass *budget* escaped bytes."""

    remaining = budget
    cut_any = False

    def take(text: str, truncated: bool) -> tuple[str, bool]:
        nonlocal remaining, cut_any
        kept, cut = cut_escaped(text, max(remaining, 0))
        remaining -= escaped_size(kept)
        cut_any = cut_any or cut
        return kept, truncated or cut

    body, body_cut = take(record.issue.body, record.issue.body_truncated)
    issue = record.issue.model_copy(update={"body": body, "body_truncated": body_cut})
    comments: list[IssueRecordComment] = []
    for comment in record.comments:
        text, cut = take(comment.body, comment.body_truncated)
        comments.append(comment.model_copy(update={"body": text, "body_truncated": cut}))
    truncated = record.truncated.model_copy(update={"text": record.truncated.text or cut_any})
    return record.model_copy(
        update={
            "issue": issue,
            "comments": tuple(comments),
            "truncated": truncated,
        }
    )


def fit_issue_record(record: IssueRecord) -> IssueRecord:
    """Return *record* budgeted so its serialized JSON fits :data:`MAX_ISSUE_RECORD_BYTES`."""

    fixed = len(apply_issue_text_budget(record, 0).model_dump_json().encode("utf-8"))
    budget = min(MAX_TEXT_BYTES, MAX_ISSUE_RECORD_BYTES - fixed - _FLAG_SLACK_BYTES)
    if budget < 0:
        raise RecordTooLargeError(
            f"the issue record would be {fixed:,} bytes without any text, more than "
            f"{MAX_ISSUE_RECORD_BYTES:,}"
        )
    return apply_issue_text_budget(record, budget)


def serialize_issue_record(record: IssueRecord) -> bytes:
    """Validate *record* and serialize it as UTF-8 JSON within :data:`MAX_ISSUE_RECORD_BYTES`."""

    data = IssueRecord.model_validate(record.model_dump()).model_dump_json().encode("utf-8")
    if len(data) > MAX_ISSUE_RECORD_BYTES:
        raise RecordTooLargeError(
            f"the issue record would be {len(data):,} bytes, more than {MAX_ISSUE_RECORD_BYTES:,}"
        )
    return data


def issue_observation_key(record: IssueRecord) -> str:
    """Stable hash of one fetched issue observation."""

    return hashlib.sha256(record.model_dump_json().encode("utf-8")).hexdigest()


def issue_record_revision(dumped: dict[str, object]) -> str:
    """Reader-owned content identity, unaffected by refresh timestamp and provider ETags."""

    content = {key: value for key, value in dumped.items() if key not in {"fetched_at", "etags"}}
    return hashlib.sha256(
        json.dumps(content, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _parse_issue_record_bytes(data: bytes, number: int) -> IssueRecord | RecordAbsence:
    try:
        payload = json.loads(data)
    except ValueError:
        return "unreadable"
    if not isinstance(payload, dict) or payload.get("schema_version") != ISSUE_RECORD_SCHEMA:
        return "schema_mismatch"
    try:
        record = IssueRecord.model_validate(payload)
    except ValidationError:
        return "unreadable"
    if record.number != number:
        return "unreadable"
    return record


def _check_issue_superseded(
    observed: IssueRecord | str | None,
    current: IssueRecord | RecordAbsence,
    candidate: IssueRecord,
) -> None:
    if not isinstance(current, IssueRecord):
        return
    if current.fetched_at > candidate.fetched_at:
        raise IssueObservationSuperseded(current)
    if observed is not None and current != observed:
        # Allow a foreground enriched write to supersede an unenriched speculative record
        # written concurrently at or before the same timestamp for the same reader.
        if (
            not current.enriched
            and candidate.enriched
            and candidate.fetched_at >= current.fetched_at
            and current.reader == candidate.reader
        ):
            return
        raise IssueObservationSuperseded(current)


def write_issue_record(
    home: Path,
    slug: str,
    record: IssueRecord,
    *,
    expected: IssueRecord | RecordAbsence | None = None,
) -> IssueRecord:
    """Publish *record* via Model 3 :class:`ProviderBlobStore` with CAS and recency checks."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    candidate = fit_issue_record(record)
    data = serialize_issue_record(candidate)
    _require_published_source(home, slug)
    observed: IssueRecord | str | None = (
        expected if isinstance(expected, IssueRecord) or expected == "not_cached" else None
    )
    entity_key = str(candidate.number)
    store = catalog_blob_store(home, slug, source_label=candidate.source)
    meta_json = json.dumps({"observation": issue_observation_key(candidate)}, separators=(",", ":"))

    for _ in range(_RECORD_CAS_ATTEMPTS):
        current: IssueRecord | RecordAbsence = "not_cached"
        found = store.read_bytes(
            ISSUE_RECORD_BLOB_KIND,
            entity_key,
            max_bytes=MAX_ISSUE_RECORD_BYTES,
            shared="keep",
        )
        pre_meta = found.meta
        if found.status == "ok" and found.data is not None:
            current = _parse_issue_record_bytes(found.data, candidate.number)
        elif found.status == "unreadable":
            current = "unreadable"
        _check_issue_superseded(observed, current, candidate)

        revision = uuid.uuid4().hex
        pre_key = (pre_meta.revision, pre_meta.blob_sha256) if pre_meta is not None else None

        def tx(
            db: sqlite3.Connection,
            staged: StagedBlob,
            *,
            _candidate: IssueRecord = candidate,
            _meta_json: str = meta_json,
            _revision: str = revision,
            _pre_key: tuple[str, str] | None = pre_key,
        ) -> BlobTxResult[IssueRecord | None]:
            live_meta = select_blob_meta(db, ISSUE_RECORD_BLOB_KIND, entity_key)
            live_key = (
                (live_meta.revision, live_meta.blob_sha256) if live_meta is not None else None
            )
            if live_key != _pre_key:
                return BlobTxResult(committed=False, value=None)
            old_mtime = (
                stat_blob_mtime_ns(home, source_pulls_blobs(slug), live_meta.blob_sha256)
                if live_meta is not None and live_meta.blob_sha256 != staged.blob_sha256
                else None
            )
            new_meta = BlobMeta(
                kind=ISSUE_RECORD_BLOB_KIND,
                entity_key=entity_key,
                revision=_revision,
                blob_sha256=staged.blob_sha256,
                byte_size=staged.byte_size,
                reader=_candidate.reader,
                observed_at=_candidate.fetched_at,
                meta_json=_meta_json,
            )
            replaced_sha = upsert_blob_meta(db, new_meta)
            return BlobTxResult(
                committed=True,
                value=_candidate,
                replaced_sha256=replaced_sha,
                replaced_mtime_ns=old_mtime,
            )

        _, outcome = store.commit(data, tx)
        if outcome.committed and outcome.value is not None:
            return outcome.value

    raise OSError("could not publish issue record after concurrent updates")


def issue_record_stamp(home: Path, slug: str, number: int) -> BlobStamp | None:
    """Return ``(revision, blob_sha256, byte_size)`` of cached issue *number*, or ``None``."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    return catalog_blob_store(home, slug).read_stamp(ISSUE_RECORD_BLOB_KIND, str(number))


def read_issue_record(
    home: Path,
    slug: str,
    number: int,
    *,
    shared: SharedEntryPolicy = "refuse",
    initial_meta: BlobMeta | None = None,
) -> IssueRecord | RecordAbsence:
    """Read one cached issue record strictly read-only with zero filesystem side effects."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    found = catalog_blob_store(home, slug).read_bytes(
        ISSUE_RECORD_BLOB_KIND,
        str(number),
        max_bytes=MAX_ISSUE_RECORD_BYTES,
        shared=shared,
        initial_meta=initial_meta,
    )
    if found.status == "missing":
        return "not_cached"
    if found.status != "ok" or found.data is None:
        return "unreadable"
    return _parse_issue_record_bytes(found.data, number)


def _parse_issue_timing(body: str) -> PullRefreshTiming | None:
    if len(body.encode("utf-8")) > MAX_PULL_REFRESH_BYTES:
        return None
    try:
        return PullRefreshTiming.model_validate_json(body)
    except ValueError:
        return None


def read_issue_refresh_timing(
    home: Path, slug: str, record: IssueRecord, *, observation: str | None = None
) -> PullRefreshTiming | None:
    """Read the last-success timing receipt from ``issue_ops`` only if it matches *record*."""
    from metabrowser.builtin_plugins.github.pull_catalog import read_issue_op

    row = read_issue_op(home, slug, ISSUE_TIMING_OP_KIND, record.number)
    if row is None:
        return None
    timing = _parse_issue_timing(row.body)
    if timing is None:
        return None
    identity = observation if observation is not None else issue_observation_key(record)
    return timing if timing.observation == identity else None


def _meta_observation_key(meta: BlobMeta) -> str | None:
    try:
        parsed = json.loads(meta.meta_json)
    except ValueError:
        return None
    if isinstance(parsed, dict):
        obs = parsed.get("observation")
        if isinstance(obs, str):
            return obs
    return None


def write_issue_refresh(
    home: Path,
    slug: str,
    number: int,
    stamp: PullRefreshStamp,
    *,
    expected: IssueRecord | RecordAbsence | None = None,
    timing: PullRefreshTiming | None = None,
) -> bool:
    """Persist an issue refresh outcome in ``issue_ops`` while the observed record matches."""
    from metabrowser.builtin_plugins.github.pull_catalog import (
        catalog_write_tx,
        select_issue_op,
        upsert_issue_op,
    )

    note_refresh_outcome(stamp)
    _require_published_source(home, slug)
    observed = expected if isinstance(expected, IssueRecord) or expected == "not_cached" else None
    observed_key = issue_observation_key(observed) if isinstance(observed, IssueRecord) else None
    stamp_body = stamp.model_dump_json()

    def apply(db: sqlite3.Connection) -> bool:
        if observed is not None:
            live_meta = select_blob_meta(db, ISSUE_RECORD_BLOB_KIND, str(number))
            if live_meta is not None:
                blob_path = home / blob_relative_path(
                    source_pulls_blobs(slug), live_meta.blob_sha256
                )
                try:
                    blob_present = stat.S_ISREG(os.stat(blob_path, follow_symlinks=False).st_mode)
                except OSError:
                    blob_present = False
                if blob_present:
                    live_obs = _meta_observation_key(live_meta)
                    if observed_key is None or (live_obs is not None and live_obs != observed_key):
                        return False
        upsert_issue_op(db, ISSUE_REFRESH_OP_KIND, number, stamp_body)
        if timing is not None and stamp.outcome == "succeeded":
            prev_row = select_issue_op(db, ISSUE_TIMING_OP_KIND, number)
            previous = _parse_issue_timing(prev_row.body) if prev_row is not None else None
            if (
                previous is None
                or previous.observation != timing.observation
                or previous.finished_at <= timing.finished_at
            ):
                upsert_issue_op(db, ISSUE_TIMING_OP_KIND, number, timing.model_dump_json())
        return True

    return catalog_write_tx(home, slug, apply)


def read_issue_refresh(home: Path, slug: str, number: int) -> PullRefreshStamp | None:
    """Read the last issue refresh outcome from ``issue_ops``, strictly read-only."""
    from metabrowser.builtin_plugins.github.pull_catalog import read_issue_op

    row = read_issue_op(home, slug, ISSUE_REFRESH_OP_KIND, number)
    if row is None or len(row.body.encode("utf-8")) > MAX_PULL_REFRESH_BYTES:
        return None
    try:
        return parse_refresh_stamp_json(row.body)
    except ValueError:
        return None


__all__ = [
    "API_PAGE_SIZE",
    "ISSUE_RECORD_BLOB_KIND",
    "ISSUE_RECORD_PROJECTION",
    "ISSUE_RECORD_SCHEMA",
    "ISSUE_REFRESH_OP_KIND",
    "ISSUE_TIMING_OP_KIND",
    "MAX_BODY_BYTES",
    "MAX_ISSUE_RECORD_BYTES",
    "MAX_ISSUE_RECORD_COMMENTS",
    "MAX_ISSUE_RECORD_LINKED_PRS",
    "MAX_ISSUE_RECORD_SUB_ISSUES",
    "MAX_LABELS",
    "MAX_TEXT_BYTES",
    "MAX_TITLE_BYTES",
    "IssueDetail",
    "IssueObservationSuperseded",
    "IssueRecord",
    "IssueRecordComment",
    "IssueTruncation",
    "SubIssueItem",
    "apply_issue_text_budget",
    "fit_issue_record",
    "issue_observation_key",
    "issue_record_revision",
    "issue_record_stamp",
    "read_issue_record",
    "read_issue_refresh",
    "read_issue_refresh_timing",
    "serialize_issue_record",
    "write_issue_record",
    "write_issue_refresh",
]
