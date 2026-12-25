"""A selected pull request's bounded GitHub timeline, separate from its discussion record."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

from metabrowser.builtin_plugins.github import gh_budget, provider_format, pulls
from metabrowser.builtin_plugins.github.gh import GhError, gh_graphql
from metabrowser.builtin_plugins.github.gh_lists import (
    UnreadableItemError,
    as_dict,
    asked_repository,
)
from metabrowser.builtin_plugins.github.pull_catalog import (
    NewerCatalogError,
    UnknownCatalogError,
    catalog_blob_store,
)
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    PullRecord,
    Timestamp,
    github_https_url,
    normalize_reactions,
)
from metabrowser.builtin_plugins.github.pull_route import cached_pull_record
from metabrowser.builtin_plugins.github.served_pull import ServedPulls
from metabrowser.builtin_plugins.github.timeline_events import (
    MAX_SUBJECT_BYTES,
    PULL_ONLY_TIMELINE_NODES_FRAGMENT,
    PULL_TIMELINE_ITEM_TYPES,
    SHARED_TIMELINE_NODES_FRAGMENT,
    CommentEnrichment,
    ReviewThreadState,
    TimelineEvent,
    parse_closing_issues,
    parse_review_threads,
    parse_timeline_node,
    timeline_event_key,
)
from metabrowser.builtin_plugins.github.urls import parse_repository_url
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER
from metabrowser.cache.provider_blobs import BlobMeta, select_blob_meta
from metabrowser.home import PrivateStorageError
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S
from metabrowser.objects.common import LinkedEntityRef, ReactionGroup

# Public timeline samples and the 50/100 request comparison are in the Pulls plan.
PAGE_SIZE: Final = 100
MAX_PAGES: Final = 2
MAX_PROVIDER_BYTES: Final = 192 * 1024
MAX_SIDECAR_BYTES: Final = 256 * 1024
TIMEOUT_S: Final = 12
# Projection version hashed into ``_discussion_revision`` so expanded timelines (resolved
# review threads, closing issues, comment edit/minimized metadata, PR body reactions, and
# all 29 timeline event types) replace cached v1 sidecars on upgrade.
PULL_TIMELINE_PROJECTION: Final = provider_format.PULL_TIMELINE_PROJECTION
# How long a page waits before it asks again for a timeline the budget refused. The
# refusal costs GitHub nothing, so the wait only bounds the page's own asks: a freshness
# window, since the process's ceiling frees a minute's spending at a time, and a hold or
# the floor lifts at a reset the page need not know. At most an hour, which the answer's
# schema and the page both bound it to.
HELD_RETRY_S: Final = int(FRESHNESS_WINDOW_S)
_GRAPHQL_MAX_NUMBER: Final = (1 << 31) - 1

_TIMELINE_ITEMS_SELECTION: Final = (
    f"""      timelineItems(first: 100, after: $cursor,
        itemTypes: [{PULL_TIMELINE_ITEM_TYPES}]) {{
        pageInfo {{ hasNextPage endCursor }}
        nodes {{"""
    + SHARED_TIMELINE_NODES_FRAGMENT
    + PULL_ONLY_TIMELINE_NODES_FRAGMENT
    + """
        }
      }"""
)

_QUERY: Final = (
    """
query MetabrowserPullTimeline($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  viewer { login }
  rateLimit { cost }
  repository(owner: $owner, name: $name) {
    nameWithOwner
    pullRequest(number: $number) {
      number baseRefName headRefOid lastEditedAt
      reactionGroups { content reactors { totalCount } }
      closingIssuesReferences(first: 20) {
        nodes { number title state stateReason url repository { nameWithOwner } }
      }
      reviewThreads(first: 100) {
        nodes {
          isResolved isOutdated
          resolvedBy { __typename login avatar_url:avatarUrl(size:40) }
          comments(first: 1) { nodes { fullDatabaseId } }
        }
      }
"""
    + _TIMELINE_ITEMS_SELECTION
    + """
    }
  }
}
"""
)

# Page-2 continuation query omitting single-shot PR details already read on page 1 so
# GraphQL complexity points and response bytes are not billed twice.
_CONTINUATION_QUERY: Final = (
    """
query MetabrowserPullTimeline($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  viewer { login }
  rateLimit { cost }
  repository(owner: $owner, name: $name) {
    nameWithOwner
    pullRequest(number: $number) {
      number baseRefName headRefOid
"""
    + _TIMELINE_ITEMS_SELECTION
    + """
    }
  }
}
"""
)

type _Revision = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class TimelineRequest(_Model):
    number: int = Field(ge=1, le=MAX_PULL_REQUEST_NUMBER)
    record_revision: _Revision
    cached_only: bool = False


class _Timeline(_Model):
    record_revision: _Revision
    state: Literal["complete", "partial", "unavailable"]
    events: tuple[TimelineEvent, ...] = Field(default=(), max_length=PAGE_SIZE * MAX_PAGES)
    review_threads: tuple[ReviewThreadState, ...] = Field(
        default=(), exclude_if=lambda value: not value
    )
    closing_issues: tuple[LinkedEntityRef, ...] = Field(
        default=(), exclude_if=lambda value: not value
    )
    comment_meta: dict[str, CommentEnrichment] = Field(
        default_factory=dict, exclude_if=lambda value: not value
    )
    description_edited_at: Timestamp | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    description_reactions: tuple[ReactionGroup, ...] = Field(
        default=(), exclude_if=lambda value: not value
    )
    retryable: Literal[True] | None = Field(default=None, exclude_if=lambda value: value is None)
    # Set when the budget refused the read: how long the page waits before it asks again,
    # which it does for as long as the answer says so (:data:`HELD_RETRY_S`).
    retry_after_s: int | None = Field(
        default=None, ge=1, le=3600, exclude_if=lambda value: value is None
    )

    @field_validator("closing_issues")
    @classmethod
    def _validate_closing_issues(
        cls, value: tuple[LinkedEntityRef, ...]
    ) -> tuple[LinkedEntityRef, ...]:
        for item in value:
            if item.repository is None:
                if item.href != f"/issue/{item.number}":
                    raise ValueError(f"unexpected local closing issue href: {item.href!r}")
            elif github_https_url(item.href) is None:
                raise ValueError(f"unsafe cross-repo closing issue href: {item.href!r}")
        return value


class _StoredTimeline(_Model):
    discussion_revision: _Revision
    timeline: _Timeline


def _discussion_revision(record: PullRecord) -> str:
    # Includes the projection version plus PR lifecycle/metadata and comment update
    # timestamps so upgraded caches replace legacy timelines and non-comment changes
    # (thread resolution, closing issues, labels, renames, state/draft transitions, and
    # comment edits) invalidate the cached timeline sidecar while local body/base-tip
    # mutations that leave updated_at intact still reuse the ordered discussion.
    identity = (
        PULL_TIMELINE_PROJECTION,
        record.source,
        record.number,
        record.reader,
        record.pull.base.ref,
        record.pull.head.sha,
        record.pull.state,
        record.pull.draft,
        record.pull.merged,
        record.pull.title,
        record.pull.updated_at,
        [(label.name, label.color) for label in record.pull.labels],
        [(comment.id, comment.created_at, comment.updated_at) for comment in record.issue_comments],
        [(review.id, review.submitted_at) for review in record.reviews if review.submitted_at],
        [(comment.id, comment.updated_at) for comment in record.review_comments],
    )
    return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()


def unavailable(
    ask: TimelineRequest,
    *,
    retryable: Literal[True] | None = None,
    retry_after_s: int | None = None,
) -> _Timeline:
    return _Timeline(
        record_revision=ask.record_revision,
        state="unavailable",
        retryable=retryable,
        retry_after_s=retry_after_s,
    )


def _page(
    data: dict[str, Any],
    record: PullRecord,
    cursor: str | None,
    comment_meta: dict[str, CommentEnrichment],
) -> tuple[
    list[TimelineEvent],
    str | None,
    tuple[ReviewThreadState, ...],
    tuple[LinkedEntityRef, ...],
    str | None,
    tuple[ReactionGroup, ...],
]:
    repository = as_dict(data["repository"])
    request = as_dict(repository["pullRequest"])
    # GitHub's answer for the name is the repository, renamed or not; the pull request's
    # base and head are the record's.
    if (
        f"gh:{as_dict(data['viewer'])['login']}" != record.reader
        or not asked_repository(repository, None)
        or type(request["number"]) is not int
        or request["number"] != record.number
        or request["baseRefName"] != record.pull.base.ref
        or request["headRefOid"] != record.pull.head.sha
    ):
        raise ValueError("the timeline describes another record")
    page = as_dict(request["timelineItems"])
    nodes = page["nodes"]
    if not isinstance(nodes, list) or len(nodes) > PAGE_SIZE:
        raise ValueError("invalid timeline page")
    same_repo = str(repository.get("nameWithOwner") or "")
    events = [
        event
        for raw in nodes
        if (
            event := parse_timeline_node(
                raw, comment_meta=comment_meta, strict_unknown=True, same_repo=same_repo
            )
        )
        is not None
    ]
    threads = parse_review_threads(request.get("reviewThreads")) if cursor is None else ()
    closing = (
        parse_closing_issues(request.get("closingIssuesReferences"), same_repo=same_repo)
        if cursor is None
        else ()
    )
    reactions = normalize_reactions(request.get("reactionGroups")) if cursor is None else ()
    raw_edited = request.get("lastEditedAt") if cursor is None else None
    edited = (
        raw_edited
        if isinstance(raw_edited, str) and len(raw_edited) == 20 and raw_edited.endswith("Z")
        else None
    )
    info = as_dict(page["pageInfo"])
    more = info["hasNextPage"]
    if type(more) is not bool:
        raise ValueError("invalid timeline pagination")
    following = info.get("endCursor")
    if not more:
        return events, None, threads, closing, edited, reactions
    if (
        not nodes
        or not isinstance(following, str)
        or not 1 <= len(following) <= 1024
        or following == cursor
    ):
        raise ValueError("timeline cursor did not advance")
    return events, following, threads, closing, edited, reactions


async def _project(
    owner: str, name: str, record: PullRecord, ask: TimelineRequest, *, deadline: float
) -> _Timeline:
    events: list[TimelineEvent] = []
    seen: set[tuple[str, str]] = set()
    comment_meta: dict[str, CommentEnrichment] = {}
    review_threads: tuple[ReviewThreadState, ...] = ()
    closing_issues: tuple[LinkedEntityRef, ...] = ()
    description_edited_at: str | None = None
    description_reactions: tuple[ReactionGroup, ...] = ()
    cursor = None
    for _ in range(MAX_PAGES):
        query = _QUERY if cursor is None else _CONTINUATION_QUERY
        try:
            async with asyncio.timeout_at(deadline):
                data = await gh_graphql(
                    query,
                    {"owner": owner, "name": name, "number": ask.number, "cursor": cursor},
                    max_bytes=MAX_PROVIDER_BYTES,
                    now=pulls.utc_now(),
                )
        except (GhError, TimeoutError) as exc:
            if isinstance(exc, GhError) and exc.state != "network_error":
                raise
            return _Timeline(
                record_revision=ask.record_revision,
                state="unavailable" if cursor is None else "partial",
                events=tuple(events),
                review_threads=review_threads,
                closing_issues=closing_issues,
                comment_meta=comment_meta,
                description_edited_at=description_edited_at,
                description_reactions=description_reactions,
                retryable=True,
            )
        page, cursor, threads, closing, edited, reactions = _page(
            data, record, cursor, comment_meta
        )
        if threads and not review_threads:
            review_threads = threads
        if closing and not closing_issues:
            closing_issues = closing
        if edited is not None:
            description_edited_at = edited
        if reactions and not description_reactions:
            description_reactions = reactions
        for event in page:
            key = timeline_event_key(event)
            if key not in seen:
                seen.add(key)
                events.append(event)
        if cursor is None:
            break
    return _Timeline(
        record_revision=ask.record_revision,
        state="complete" if cursor is None else "partial",
        events=tuple(events),
        review_threads=review_threads,
        closing_issues=closing_issues,
        comment_meta=comment_meta,
        description_edited_at=description_edited_at,
        description_reactions=description_reactions,
    )


def _current_record(home: Path, slug: str, source: str, ask: TimelineRequest) -> PullRecord | None:
    record, _, revision = cached_pull_record(home, slug, ask.number)
    if (
        isinstance(record, PullRecord)
        and record.source == source
        and revision == ask.record_revision
    ):
        return record
    return None


PULL_TIMELINE_BLOB_KIND: Final = "pull_timeline"


def _read_sidecar(
    home: Path, slug: str, ask: TimelineRequest, record: PullRecord
) -> _Timeline | None:
    found = catalog_blob_store(home, slug).read_bytes(
        PULL_TIMELINE_BLOB_KIND,
        str(ask.number),
        max_bytes=MAX_SIDECAR_BYTES,
        shared="refuse",
    )
    if found.status != "ok" or found.data is None:
        return None
    try:
        stored = _StoredTimeline.model_validate_json(found.data)
    except ValidationError:
        return None
    if (
        stored.timeline.state == "unavailable"
        or stored.timeline.retryable
        or stored.discussion_revision != _discussion_revision(record)
    ):
        return None
    return stored.timeline.model_copy(update={"record_revision": ask.record_revision})


def _snapshot(
    home: Path, slug: str, source: str, ask: TimelineRequest
) -> tuple[PullRecord | None, _Timeline | None]:
    record = _current_record(home, slug, source, ask)
    return record, None if record is None else _read_sidecar(home, slug, ask, record)


def _publish(
    home: Path, slug: str, source: str, ask: TimelineRequest, timeline: _Timeline
) -> _Timeline:
    record, cached = _snapshot(home, slug, source, ask)
    if record is None:
        return unavailable(ask)
    if cached is not None:
        return cached
    store = catalog_blob_store(home, slug, source_label=source)
    entity_key = str(ask.number)
    rec_meta = store.read_meta(PULL_RECORD_BLOB_KIND, entity_key)
    if rec_meta is None:
        return unavailable(ask)
    disc_rev = _discussion_revision(record)
    stored = _StoredTimeline(discussion_revision=disc_rev, timeline=timeline)
    data = stored.model_dump_json().encode("utf-8")
    if len(data) > MAX_SIDECAR_BYTES:
        return timeline

    def still_matches(db: sqlite3.Connection, current: BlobMeta | None) -> bool:
        live_rec = select_blob_meta(db, PULL_RECORD_BLOB_KIND, entity_key)
        if live_rec is None or live_rec.blob_sha256 != rec_meta.blob_sha256:
            return False
        return not (current is not None and current.revision == disc_rev)

    committed, _ = store.put(
        PULL_TIMELINE_BLOB_KIND,
        entity_key,
        data,
        revision=disc_rev,
        reader=record.reader,
        observed_at=record.fetched_at,
        meta_json=json.dumps({"discussion_revision": disc_rev}, separators=(",", ":")),
        precondition=still_matches,
    )
    if not committed:
        record_after, cached_after = _snapshot(home, slug, source, ask)
        if record_after is None:
            return unavailable(ask)
        if cached_after is not None:
            return cached_after
    return timeline


async def read_timeline(served: ServedPulls, ask: TimelineRequest, gate: asyncio.Lock) -> _Timeline:
    """Read a held projection or verify and cache it through a bounded selected read."""

    publication = served.published
    home, slug, source = served.home, served.slug, served.source
    record, cached = await asyncio.to_thread(_snapshot, home, slug, source, ask)
    if cached is not None:
        return cached
    if ask.cached_only or record is None or ask.number > _GRAPHQL_MAX_NUMBER:
        return unavailable(ask)
    now = pulls.utc_now()
    if (
        not gh_budget.admission(("graphql",), now=now).admitted
        or await asyncio.to_thread(gh_budget.read_persisted_rate_hold, home, slug, now=now)
        is not None
    ):
        # The page asks for this by itself, once for each revision of the record: automatic
        # work, held as the budget holds any, and asked for again later. The answer says
        # when, and the page asks again then for as long as the budget refuses, where a
        # transient failure is retried once.
        return unavailable(ask, retryable=True, retry_after_s=HELD_RETRY_S)
    if gh_budget.connectivity_defer(retry=False):
        return unavailable(ask, retryable=True, retry_after_s=HELD_RETRY_S)
    deadline = asyncio.get_running_loop().time() + TIMEOUT_S
    try:
        async with asyncio.timeout_at(deadline):
            await gate.acquire()
    except TimeoutError:
        return unavailable(ask, retryable=True)
    try:
        async with asyncio.timeout_at(deadline):
            record, cached = await asyncio.to_thread(_snapshot, home, slug, source, ask)
        if cached is not None:
            return cached
        if record is None or served.published is not publication:
            return unavailable(ask)
        repository = parse_repository_url(source)
        if repository is None:
            return unavailable(ask)
        timeline = await _project(*repository, record, ask, deadline=deadline)
        if served.published is not publication:
            return unavailable(ask)
        if timeline.retryable:
            # Keep a verified first page for this view without making it a held result.
            record, cached = await asyncio.to_thread(_snapshot, home, slug, source, ask)
            return (cached or timeline) if record is not None else unavailable(ask)
        async with asyncio.timeout_at(deadline):
            return await run_lock_section(partial(_publish, home, slug, source, ask, timeline))
    except (
        GhError,
        KeyError,
        NewerCatalogError,
        OSError,
        PrivateStorageError,
        UnknownCatalogError,
        UnreadableItemError,
        ValueError,
        sqlite3.Error,
    ) as exc:
        if isinstance(exc, GhError) and exc.state == "rate_limited":
            await asyncio.to_thread(
                gh_budget.write_persisted_rate_hold,
                home,
                slug,
                resource="graphql",
                reset_at=exc.reset_at,
                observed_at=pulls.utc_now(),
                unknown_reset=exc.reset_at is None,
            )
        return unavailable(ask)
    finally:
        gate.release()


__all__ = [
    "HELD_RETRY_S",
    "MAX_PAGES",
    "MAX_PROVIDER_BYTES",
    "MAX_SIDECAR_BYTES",
    "MAX_SUBJECT_BYTES",
    "PAGE_SIZE",
    "PULL_TIMELINE_BLOB_KIND",
    "PULL_TIMELINE_PROJECTION",
    "TIMEOUT_S",
    "TimelineRequest",
    "read_timeline",
    "unavailable",
]
