"""A selected pull request's bounded GitHub timeline, separate from its discussion record."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from metabrowser.builtin_plugins.github import gh_budget, pulls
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
    cut_text,
)
from metabrowser.builtin_plugins.github.pull_route import cached_pull_record
from metabrowser.builtin_plugins.github.served_pull import ServedPulls
from metabrowser.builtin_plugins.github.urls import parse_repository_url
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER
from metabrowser.cache.provider_blobs import BlobMeta, select_blob_meta
from metabrowser.home import PrivateStorageError
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S

# Public timeline samples and the 50/100 request comparison are in the Pulls plan.
PAGE_SIZE: Final = 100
MAX_PAGES: Final = 2
MAX_PROVIDER_BYTES: Final = 96 * 1024
MAX_SIDECAR_BYTES: Final = 128 * 1024
MAX_SUBJECT_BYTES: Final = 240
TIMEOUT_S: Final = 12
# How long a page waits before it asks again for a timeline the budget refused. The
# refusal costs GitHub nothing, so the wait only bounds the page's own asks: a freshness
# window, since the process's ceiling frees a minute's spending at a time, and a hold or
# the floor lifts at a reset the page need not know. At most an hour, which the answer's
# schema and the page both bound it to.
HELD_RETRY_S: Final = int(FRESHNESS_WINDOW_S)
_GRAPHQL_MAX_NUMBER: Final = (1 << 31) - 1

_QUERY: Final = """
query MetabrowserPullTimeline($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  viewer { login }
  rateLimit { cost }
  repository(owner: $owner, name: $name) {
    nameWithOwner
    pullRequest(number: $number) {
      number baseRefName headRefOid
      timelineItems(first: 100, after: $cursor,
        itemTypes: [PULL_REQUEST_COMMIT, ISSUE_COMMENT, PULL_REQUEST_REVIEW]) {
        pageInfo { hasNextPage endCursor }
        nodes {
          __typename
          ... on PullRequestCommit { commit { oid messageHeadline committedDate } }
          ... on IssueComment { fullDatabaseId }
          ... on PullRequestReview { fullDatabaseId state }
        }
      }
    }
  }
}
"""

type _Revision = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class TimelineRequest(_Model):
    number: int = Field(ge=1, le=MAX_PULL_REQUEST_NUMBER)
    record_revision: _Revision
    cached_only: bool = False


class _Commit(_Model):
    kind: Literal["commit"] = "commit"
    oid: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
    subject: Annotated[str, StringConstraints(max_length=MAX_SUBJECT_BYTES)]
    committed_at: Timestamp | None


class _Discussion(_Model):
    kind: Literal["comment", "review"]
    id: Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,19}$")]


type _Event = Annotated[_Commit | _Discussion, Field(discriminator="kind")]


class _Timeline(_Model):
    record_revision: _Revision
    state: Literal["complete", "partial", "unavailable"]
    events: tuple[_Event, ...] = Field(default=(), max_length=PAGE_SIZE * MAX_PAGES)
    retryable: Literal[True] | None = Field(default=None, exclude_if=lambda value: value is None)
    # Set when the budget refused the read: how long the page waits before it asks again,
    # which it does for as long as the answer says so (:data:`HELD_RETRY_S`).
    retry_after_s: int | None = Field(
        default=None, ge=1, le=3600, exclude_if=lambda value: value is None
    )


class _StoredTimeline(_Model):
    discussion_revision: _Revision
    timeline: _Timeline


def _discussion_revision(record: PullRecord) -> str:
    # These are the inputs the projection orders. Edits to displayed text, checks, or
    # a comparison leave their provider order intact. A base tip advance is also safe.
    identity = (
        record.source,
        record.number,
        record.reader,
        record.pull.base.ref,
        record.pull.head.sha,
        [(comment.id, comment.created_at) for comment in record.issue_comments],
        [(review.id, review.submitted_at) for review in record.reviews if review.submitted_at],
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


def _event(raw: object) -> _Event | None:
    node = as_dict(raw)
    kind = node["__typename"]
    if kind == "PullRequestCommit":
        commit = as_dict(node["commit"])
        subject = commit["messageHeadline"]
        if not isinstance(subject, str):
            raise ValueError("invalid commit subject")
        subject, _ = cut_text(subject, MAX_SUBJECT_BYTES)
        return _Commit(
            oid=commit["oid"],
            subject=subject.partition("\n")[0],
            committed_at=commit.get("committedDate"),
        )
    if kind == "PullRequestReview" and node["state"] == "PENDING":
        return None
    if kind not in ("IssueComment", "PullRequestReview"):
        raise ValueError("invalid timeline event")
    ident = node["fullDatabaseId"]
    if type(ident) is int:
        ident = str(ident)
    return _Discussion(kind="comment" if kind == "IssueComment" else "review", id=ident)


def _page(
    data: dict[str, Any], record: PullRecord, cursor: str | None
) -> tuple[list[_Event], str | None]:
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
    events = [event for raw in nodes if (event := _event(raw)) is not None]
    info = as_dict(page["pageInfo"])
    more = info["hasNextPage"]
    if type(more) is not bool:
        raise ValueError("invalid timeline pagination")
    following = info.get("endCursor")
    if not more:
        return events, None
    if (
        not nodes
        or not isinstance(following, str)
        or not 1 <= len(following) <= 1024
        or following == cursor
    ):
        raise ValueError("timeline cursor did not advance")
    return events, following


async def _project(
    owner: str, name: str, record: PullRecord, ask: TimelineRequest, *, deadline: float
) -> _Timeline:
    events: list[_Event] = []
    seen: set[tuple[str, str]] = set()
    cursor = None
    for _ in range(MAX_PAGES):
        try:
            async with asyncio.timeout_at(deadline):
                data = await gh_graphql(
                    _QUERY,
                    {"owner": owner, "name": name, "number": ask.number, "cursor": cursor},
                    max_bytes=MAX_PROVIDER_BYTES,
                )
        except (GhError, TimeoutError) as exc:
            if isinstance(exc, GhError) and exc.state != "network_error":
                raise
            return _Timeline(
                record_revision=ask.record_revision,
                state="unavailable" if cursor is None else "partial",
                events=tuple(events),
                retryable=True,
            )
        page, cursor = _page(data, record, cursor)
        for event in page:
            key = (event.kind, event.oid if isinstance(event, _Commit) else event.id)
            if key not in seen:
                seen.add(key)
                events.append(event)
        if cursor is None:
            break
    return _Timeline(
        record_revision=ask.record_revision,
        state="complete" if cursor is None else "partial",
        events=tuple(events),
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
    if not gh_budget.admission(("graphql",), now=pulls.utc_now()).admitted:
        # The page asks for this by itself, once for each revision of the record: automatic
        # work, held as the budget holds any, and asked for again later. The answer says
        # when, and the page asks again then for as long as the budget refuses, where a
        # transient failure is retried once.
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
    ):
        return unavailable(ask)
    finally:
        gate.release()
