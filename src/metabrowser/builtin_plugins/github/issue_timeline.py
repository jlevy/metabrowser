"""A selected GitHub issue's bounded Conversation timeline, separate from its record."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from metabrowser.builtin_plugins.github import gh_budget, issues, provider_format
from metabrowser.builtin_plugins.github.gh import GhError, gh_graphql
from metabrowser.builtin_plugins.github.gh_lists import (
    UnreadableItemError,
    as_dict,
    asked_repository,
)
from metabrowser.builtin_plugins.github.issue_catalog import read_issue_catalog
from metabrowser.builtin_plugins.github.issue_record import ISSUE_RECORD_BLOB_KIND, IssueRecord
from metabrowser.builtin_plugins.github.issue_route import cached_issue_record
from metabrowser.builtin_plugins.github.pull_catalog import (
    NewerCatalogError,
    UnknownCatalogError,
    catalog_blob_store,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import Timestamp
from metabrowser.builtin_plugins.github.timeline_events import (
    ISSUE_ONLY_TIMELINE_NODES_FRAGMENT,
    ISSUE_TIMELINE_ITEM_TYPES,
    SHARED_TIMELINE_NODES_FRAGMENT,
    CommentEnrichment,
    TimelineEvent,
    parse_timeline_node,
    timeline_event_key,
)
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER
from metabrowser.cache.provider_blobs import BlobMeta, select_blob_meta
from metabrowser.home import PrivateStorageError
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S

PAGE_SIZE: Final = 100
ISSUE_TIMELINE_MAX_PAGES: Final = 2
MAX_PROVIDER_BYTES: Final = 160 * 1024
MAX_SIDECAR_BYTES: Final = 256 * 1024
TIMEOUT_S: Final = 12
HELD_RETRY_S: Final = int(FRESHNESS_WINDOW_S)
_GRAPHQL_MAX_NUMBER: Final = (1 << 31) - 1
# The failures a later ask may not meet. While a rate limit lasts, that ask is held before
# it reaches GitHub (``gh_budget.admission``).
_TIME_MENDS: Final = frozenset({"network_error", "rate_limited"})
ISSUE_TIMELINE_BLOB_KIND: Final = "issue_timeline"
ISSUE_TIMELINE_PROJECTION: Final = provider_format.ISSUE_TIMELINE_PROJECTION

_ISSUE_TIMELINE_QUERY: Final = (
    f"""
query MetabrowserIssueTimeline($owner: String!, $name: String!, $number: Int!, $cursor: String) {{
  viewer {{ login }}
  rateLimit {{ cost }}
  repository(owner: $owner, name: $name) {{
    id
    nameWithOwner
    issue(number: $number) {{
      number
      lastEditedAt
      timelineItems(first: 100, after: $cursor, itemTypes: [{ISSUE_TIMELINE_ITEM_TYPES}]) {{
        pageInfo {{ hasNextPage endCursor }}
        nodes {{"""
    + SHARED_TIMELINE_NODES_FRAGMENT
    + ISSUE_ONLY_TIMELINE_NODES_FRAGMENT
    + """
        }
      }
    }
  }
}
"""
)

type _Revision = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class IssueTimelineRequest(_Model):
    number: int = Field(ge=1, le=MAX_PULL_REQUEST_NUMBER)
    record_revision: _Revision
    cached_only: bool = False


class _IssueTimeline(_Model):
    record_revision: _Revision
    state: Literal["complete", "partial", "unavailable"]
    events: tuple[TimelineEvent, ...] = Field(
        default=(), max_length=PAGE_SIZE * ISSUE_TIMELINE_MAX_PAGES
    )
    comment_meta: dict[str, CommentEnrichment] = Field(
        default_factory=dict, exclude_if=lambda value: not value
    )
    description_edited_at: Timestamp | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    retryable: Literal[True] | None = Field(default=None, exclude_if=lambda value: value is None)
    retry_after_s: int | None = Field(
        default=None, ge=1, le=3600, exclude_if=lambda value: value is None
    )


class _StoredIssueTimeline(_Model):
    discussion_revision: _Revision
    timeline: _IssueTimeline


def _issue_discussion_revision(record: IssueRecord) -> str:
    identity = (
        ISSUE_TIMELINE_PROJECTION,
        record.source,
        record.number,
        record.reader,
        record.issue.state,
        record.issue.state_reason,
        record.issue.title,
        record.issue.updated_at,
        [(label.name, label.color) for label in record.issue.labels],
        [(comment.id, comment.created_at, comment.updated_at) for comment in record.comments],
    )
    return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()


def unavailable_issue_timeline(
    ask: IssueTimelineRequest,
    *,
    retryable: Literal[True] | None = None,
    retry_after_s: int | None = None,
) -> _IssueTimeline:
    return _IssueTimeline(
        record_revision=ask.record_revision,
        state="unavailable",
        retryable=retryable,
        retry_after_s=retry_after_s,
    )


def _page(
    data: dict[str, Any],
    record: IssueRecord,
    cursor: str | None,
    comment_meta: dict[str, CommentEnrichment],
    *,
    repository_id: str | None = None,
) -> tuple[list[TimelineEvent], str | None, str | None]:
    repository = as_dict(data["repository"])
    raw_issue = as_dict(repository["issue"])
    if (
        f"gh:{as_dict(data['viewer'])['login']}" != record.reader
        or not asked_repository(repository, repository_id)
        or type(raw_issue["number"]) is not int
        or raw_issue["number"] != record.number
    ):
        raise ValueError("the issue timeline describes another record")
    page = as_dict(raw_issue["timelineItems"])
    nodes = page["nodes"]
    if not isinstance(nodes, list) or len(nodes) > PAGE_SIZE:
        raise ValueError("invalid issue timeline page")
    same_repo = str(repository.get("nameWithOwner") or "")
    events = [
        event
        for raw in nodes
        if (event := parse_timeline_node(raw, comment_meta=comment_meta, same_repo=same_repo))
        is not None
    ]
    desc_edited = raw_issue.get("lastEditedAt")
    edited_stamp = (
        desc_edited
        if isinstance(desc_edited, str) and len(desc_edited) == 20 and desc_edited.endswith("Z")
        else None
    )
    info = as_dict(page["pageInfo"])
    more = info["hasNextPage"]
    if type(more) is not bool:
        raise ValueError("invalid issue timeline pagination")
    following = info.get("endCursor")
    if not more:
        return events, None, edited_stamp
    if (
        not nodes
        or not isinstance(following, str)
        or not 1 <= len(following) <= 1024
        or following == cursor
    ):
        raise ValueError("issue timeline cursor did not advance")
    return events, following, edited_stamp


async def _project(
    owner: str,
    name: str,
    record: IssueRecord,
    ask: IssueTimelineRequest,
    *,
    deadline: float,
    repository_id: str | None = None,
) -> _IssueTimeline:
    events: list[TimelineEvent] = []
    seen: set[tuple[str, str]] = set()
    comment_meta: dict[str, CommentEnrichment] = {}
    description_edited_at: str | None = None
    cursor: str | None = None
    for _ in range(ISSUE_TIMELINE_MAX_PAGES):
        try:
            async with asyncio.timeout_at(deadline):
                data = await gh_graphql(
                    _ISSUE_TIMELINE_QUERY,
                    {"owner": owner, "name": name, "number": ask.number, "cursor": cursor},
                    max_bytes=MAX_PROVIDER_BYTES,
                    now=issues.utc_now(),
                )
        except (GhError, TimeoutError) as exc:
            if isinstance(exc, GhError) and exc.state not in _TIME_MENDS:
                raise
            return _IssueTimeline(
                record_revision=ask.record_revision,
                state="unavailable" if cursor is None else "partial",
                events=tuple(events),
                comment_meta=comment_meta,
                description_edited_at=description_edited_at,
                retryable=True,
            )
        page, cursor, edited = _page(
            data, record, cursor, comment_meta, repository_id=repository_id
        )
        if edited is not None:
            description_edited_at = edited
        for event in page:
            key = timeline_event_key(event)
            if key not in seen:
                seen.add(key)
                events.append(event)
        if cursor is None:
            break
    return _IssueTimeline(
        record_revision=ask.record_revision,
        state="complete" if cursor is None else "partial",
        events=tuple(events),
        comment_meta=comment_meta,
        description_edited_at=description_edited_at,
    )


def _current_record(
    home: Path, slug: str, source: str, ask: IssueTimelineRequest
) -> IssueRecord | None:
    record, _, revision = cached_issue_record(home, slug, ask.number)
    if (
        isinstance(record, IssueRecord)
        and record.source == source
        and revision == ask.record_revision
    ):
        return record
    return None


def _read_sidecar(
    home: Path, slug: str, ask: IssueTimelineRequest, record: IssueRecord
) -> _IssueTimeline | None:
    found = catalog_blob_store(home, slug).read_bytes(
        ISSUE_TIMELINE_BLOB_KIND,
        str(ask.number),
        max_bytes=MAX_SIDECAR_BYTES,
        shared="refuse",
    )
    if found.status != "ok" or found.data is None:
        return None
    try:
        stored = _StoredIssueTimeline.model_validate_json(found.data)
    except ValidationError:
        return None
    if (
        stored.timeline.state == "unavailable"
        or stored.timeline.retryable
        or stored.discussion_revision != _issue_discussion_revision(record)
    ):
        return None
    return stored.timeline.model_copy(update={"record_revision": ask.record_revision})


def _snapshot(
    home: Path, slug: str, source: str, ask: IssueTimelineRequest
) -> tuple[IssueRecord | None, _IssueTimeline | None]:
    record = _current_record(home, slug, source, ask)
    return record, None if record is None else _read_sidecar(home, slug, ask, record)


def _publish(
    home: Path, slug: str, source: str, ask: IssueTimelineRequest, timeline: _IssueTimeline
) -> _IssueTimeline:
    record, cached = _snapshot(home, slug, source, ask)
    if record is None:
        return unavailable_issue_timeline(ask)
    if cached is not None:
        return cached
    store = catalog_blob_store(home, slug, source_label=source)
    entity_key = str(ask.number)
    rec_meta = store.read_meta(ISSUE_RECORD_BLOB_KIND, entity_key)
    if rec_meta is None:
        return unavailable_issue_timeline(ask)
    disc_rev = _issue_discussion_revision(record)
    stored = _StoredIssueTimeline(discussion_revision=disc_rev, timeline=timeline)
    data = stored.model_dump_json().encode("utf-8")
    if len(data) > MAX_SIDECAR_BYTES:
        return timeline

    def still_matches(db: sqlite3.Connection, current: BlobMeta | None) -> bool:
        live_rec = select_blob_meta(db, ISSUE_RECORD_BLOB_KIND, entity_key)
        if live_rec is None or live_rec.blob_sha256 != rec_meta.blob_sha256:
            return False
        return not (current is not None and current.revision == disc_rev)

    committed, _ = store.put(
        ISSUE_TIMELINE_BLOB_KIND,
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
            return unavailable_issue_timeline(ask)
        if cached_after is not None:
            return cached_after
    return timeline


async def read_issue_timeline(
    repository: ListedRepository, ask: IssueTimelineRequest, gate: asyncio.Lock
) -> _IssueTimeline:
    """Read a held issue timeline or project and cache it through a bounded GraphQL read."""

    home, slug, source = repository.home, repository.slug, repository.source
    record, cached = await asyncio.to_thread(_snapshot, home, slug, source, ask)
    if cached is not None:
        return cached
    if ask.cached_only or record is None or ask.number > _GRAPHQL_MAX_NUMBER:
        return unavailable_issue_timeline(ask)
    if gh_budget.connectivity_would_defer():
        return unavailable_issue_timeline(ask, retryable=True, retry_after_s=HELD_RETRY_S)
    if not gh_budget.admission(("graphql",), now=issues.utc_now()).admitted:
        return unavailable_issue_timeline(ask, retryable=True, retry_after_s=HELD_RETRY_S)
    deadline = asyncio.get_running_loop().time() + TIMEOUT_S
    try:
        async with asyncio.timeout_at(deadline):
            await gate.acquire()
    except TimeoutError:
        return unavailable_issue_timeline(ask, retryable=True)
    try:
        async with asyncio.timeout_at(deadline):
            record, cached = await asyncio.to_thread(_snapshot, home, slug, source, ask)
        if cached is not None:
            return cached
        if record is None:
            return unavailable_issue_timeline(ask)
        if gh_budget.connectivity_defer():
            return unavailable_issue_timeline(ask, retryable=True, retry_after_s=HELD_RETRY_S)
        catalog_state = await asyncio.to_thread(read_issue_catalog, home, slug)
        expected_repo_id = catalog_state.repository_id if catalog_state is not None else None
        timeline = await _project(
            repository.owner,
            repository.repo,
            record,
            ask,
            deadline=deadline,
            repository_id=expected_repo_id,
        )
        if timeline.retryable:
            record, cached = await asyncio.to_thread(_snapshot, home, slug, source, ask)
            return (cached or timeline) if record is not None else unavailable_issue_timeline(ask)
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
    ):
        return unavailable_issue_timeline(ask)
    finally:
        gate.release()


__all__ = [
    "HELD_RETRY_S",
    "ISSUE_TIMELINE_BLOB_KIND",
    "ISSUE_TIMELINE_MAX_PAGES",
    "ISSUE_TIMELINE_PROJECTION",
    "IssueTimelineRequest",
    "read_issue_timeline",
    "unavailable_issue_timeline",
]
