"""A selected pull request's bounded GitHub timeline, separate from its discussion record.

Split cleanly into a strictly cache-only read (``GET /api/plugin/github/pull-timeline``)
and a coordinator-managed background refresh
(``POST /api/plugin/github/pull-timeline-refresh``).

Reads never invoke ``gh``, never write to disk, and never block HTTP workers. Background
refreshes run single-flight per ``(source, number)`` in
:class:`~metabrowser.mirror_refresh.RefreshCoordinator`, acquire a network slot only
around GraphQL transport calls, honor
:class:`~metabrowser.connectivity.ConnectivityCoordinator`, shared persisted rate-limit
holds, and exponential wall-clock failure backoff, and persist verified partial prefixes
with ``retryable=True`` when pagination stops early on a transient error.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Final, Literal, TypedDict

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

from metabrowser.builtin_plugins.github import gh_budget, provider_format, pulls
from metabrowser.builtin_plugins.github.catalog_wait import (
    CatalogBusyError,
    as_a_write,
    decide_again,
)
from metabrowser.builtin_plugins.github.gh import GhError, gh_graphql
from metabrowser.builtin_plugins.github.gh_lists import (
    UnreadableItemError,
    as_dict,
    asked_repository,
    refresh_outcome_for_error,
    utc_stamp,
)
from metabrowser.builtin_plugins.github.pull_catalog import (
    NewerCatalogError,
    UnknownCatalogError,
    catalog_blob_store,
)
from metabrowser.builtin_plugins.github.pull_list import parse_stamp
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
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER
from metabrowser.cache.provider_blobs import BlobMeta, select_blob_meta
from metabrowser.connectivity import is_manual_offline
from metabrowser.home import PrivateStorageError
from metabrowser.http_caching import build_scoped_etag
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S, NetworkSlots, RefreshCoordinator
from metabrowser.objects.common import LinkedEntityRef, ReactionGroup

TIMELINE_ROUTE: Final = "/api/plugin/github/pull-timeline"
TIMELINE_REFRESH_ROUTE: Final = "/api/plugin/github/pull-timeline-refresh"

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
# Wall-clock exponential backoff for consecutive transient failures (5 s -> 10 s -> 20 s
# -> 40 s -> 60 s cap), cleared immediately on connectivity recovery or explicit retry.
FAILURE_BACKOFF_BASE_S: Final = 5.0
FAILURE_BACKOFF_CAP_S: Final = float(HELD_RETRY_S)
_MAX_REFRESH_STATES: Final = 128
_GRAPHQL_MAX_NUMBER: Final = (1 << 31) - 1
_RETRYABLE_GH_STATES: Final = frozenset({"network_error", "server_error", "timed_out"})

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
type RefreshWanted = Literal["due", "not_due", "not_cached"]
type RefreshStart = Literal["started", "joined", "not_due", "not_cached"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class TimelineRequest(_Model):
    number: int = Field(ge=1, le=MAX_PULL_REQUEST_NUMBER)
    record_revision: _Revision
    retry: bool = False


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


class TimelineHold(TypedDict):
    reason: str
    until: str | None
    retry_after_s: int


class TimelineLastRefresh(TypedDict):
    outcome: str
    message: str | None
    reset_at: str | None
    at: str


@dataclass(frozen=True, slots=True)
class _RefreshState:
    discussion_revision: str
    outcome: str
    at: str
    message: str | None = None
    reset_at: str | None = None
    retryable: bool = False
    consecutive_failures: int = 0
    backoff_until: str | None = None


@dataclass(frozen=True, slots=True)
class _ProjectOutcome:
    timeline: _Timeline
    outcome: str
    message: str | None = None
    reset_at: str | None = None
    persist: bool = False


# Tier 5 leaf lock protecting in-memory per-PR timeline refresh state, active revision
# tracking, and backoff. Never held across I/O or await.
_STATES_LOCK: Final = threading.Lock()
_STATES: OrderedDict[tuple[str, str, int], _RefreshState] = OrderedDict()
_ACTIVE_REVISIONS: dict[tuple[str, str, str, int], str] = {}

PULL_TIMELINE_BLOB_KIND: Final = "pull_timeline"


def timeline_job_key(source: str, number: int, record_revision: str) -> str:
    """Coordinator job key for one pull request revision's timeline refresh."""

    return f"{source}:pull:{number}:timeline:{record_revision}"


def status_route(number: int, record_revision: str | None = None) -> str:
    """The cache-only GET route that reports how a timeline refresh ended."""

    if record_revision is not None:
        return f"{TIMELINE_ROUTE}?number={number}&record_revision={record_revision}"
    return f"{TIMELINE_ROUTE}?number={number}"


def forget() -> None:
    """Clear in-memory timeline refresh state and backoff (for tests)."""

    with _STATES_LOCK:
        _STATES.clear()
        _ACTIVE_REVISIONS.clear()


def clear_states(home: str, slug: str) -> None:
    """Drop in-memory timeline refresh state for one cleared repository cache."""

    with _STATES_LOCK:
        for key in [k for k in _STATES if k[0] == home and k[1] == slug]:
            _STATES.pop(key, None)
        for active_key in [k for k in _ACTIVE_REVISIONS if k[0] == home and k[1] == slug]:
            _ACTIVE_REVISIONS.pop(active_key, None)


def _get_state(home: Path, slug: str, number: int, disc_rev: str) -> _RefreshState | None:
    key = (str(home), slug, number)
    with _STATES_LOCK:
        found = _STATES.get(key)
        if found is None or found.discussion_revision != disc_rev:
            return None
        _STATES.move_to_end(key)
        return found


def _set_state(home: Path, slug: str, number: int, state: _RefreshState) -> None:
    key = (str(home), slug, number)
    with _STATES_LOCK:
        _STATES[key] = state
        _STATES.move_to_end(key)
        while len(_STATES) > _MAX_REFRESH_STATES:
            _STATES.popitem(last=False)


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


def _retry_after_for(until: str | None, now: datetime, default: int = HELD_RETRY_S) -> int:
    if until is None:
        return default
    try:
        remaining = (parse_stamp(until) - now).total_seconds()
    except ValueError:
        return default
    return max(1, min(3600, math.ceil(remaining)))


def _active_hold(
    home: Path,
    slug: str,
    number: int,
    disc_rev: str,
    *,
    retry: bool,
    now: datetime,
) -> TimelineHold | None:
    """Return the active deferral hold blocking a timeline refresh, or ``None``.

    Non-mutating: safe for both cache-only GET envelopes and refresh scheduling checks.
    Manual offline and GitHub rate-limit holds apply even when *retry* is True.
    """

    if is_manual_offline():
        return TimelineHold(reason="manual_offline", until=None, retry_after_s=HELD_RETRY_S)

    rate_until: str | None = gh_budget.held_until(now)
    persisted = gh_budget.read_persisted_rate_hold(home, slug, now=now)
    if persisted is not None and (rate_until is None or persisted.reset_at > rate_until):
        rate_until = persisted.reset_at
    if rate_until is not None:
        return TimelineHold(
            reason="rate_hold",
            until=rate_until,
            retry_after_s=_retry_after_for(rate_until, now),
        )

    if gh_budget.connectivity_would_defer(retry=retry):
        return TimelineHold(reason="offline", until=None, retry_after_s=HELD_RETRY_S)

    if not retry:
        admitted = gh_budget.admission(("graphql",), now=now)
        if not admitted.admitted:
            return TimelineHold(
                reason=admitted.reason or "below_floor",
                until=admitted.until,
                retry_after_s=HELD_RETRY_S,
            )

        state = _get_state(home, slug, number, disc_rev)
        if (
            state is not None
            and state.retryable
            and state.backoff_until is not None
            and not gh_budget.network_error_recovered(state.outcome, state.at)
        ):
            try:
                if now < parse_stamp(state.backoff_until):
                    return TimelineHold(
                        reason=state.outcome,
                        until=state.backoff_until,
                        retry_after_s=_retry_after_for(
                            state.backoff_until, now, default=int(FAILURE_BACKOFF_BASE_S)
                        ),
                    )
            except ValueError:
                pass
    return None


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
    home: Path,
    slug: str,
    owner: str,
    name: str,
    record: PullRecord,
    ask: TimelineRequest,
    *,
    deadline: float,
    slot: NetworkSlots | None = None,
) -> _ProjectOutcome:
    events: list[TimelineEvent] = []
    seen: set[tuple[str, str]] = set()
    comment_meta: dict[str, CommentEnrichment] = {}
    review_threads: tuple[ReviewThreadState, ...] = ()
    closing_issues: tuple[LinkedEntityRef, ...] = ()
    description_edited_at: str | None = None
    description_reactions: tuple[ReactionGroup, ...] = ()
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        query = _QUERY if cursor is None else _CONTINUATION_QUERY
        try:
            async with asyncio.timeout_at(deadline):
                if slot is not None:
                    async with slot:
                        data = await gh_graphql(
                            query,
                            {
                                "owner": owner,
                                "name": name,
                                "number": ask.number,
                                "cursor": cursor,
                            },
                            max_bytes=MAX_PROVIDER_BYTES,
                            now=pulls.utc_now(),
                        )
                else:
                    data = await gh_graphql(
                        query,
                        {"owner": owner, "name": name, "number": ask.number, "cursor": cursor},
                        max_bytes=MAX_PROVIDER_BYTES,
                        now=pulls.utc_now(),
                    )
        except TimeoutError:
            has_prefix = bool(events)
            return _ProjectOutcome(
                timeline=_Timeline(
                    record_revision=ask.record_revision,
                    state="partial" if has_prefix else "unavailable",
                    events=tuple(events),
                    review_threads=review_threads,
                    closing_issues=closing_issues,
                    comment_meta=comment_meta,
                    description_edited_at=description_edited_at,
                    description_reactions=description_reactions,
                    retryable=True,
                ),
                outcome="timed_out",
                message="GitHub timeline request timed out",
                persist=has_prefix,
            )
        except GhError as exc:
            outcome = refresh_outcome_for_error(exc)
            if exc.state == "rate_limited":
                now = pulls.utc_now()
                gh_budget.hold(exc.reset_at, now=now)
                await asyncio.to_thread(
                    gh_budget.write_persisted_rate_hold,
                    home,
                    slug,
                    resource="graphql",
                    reset_at=exc.reset_at,
                    observed_at=now,
                    unknown_reset=exc.reset_at is None,
                )
                has_prefix = bool(events)
                return _ProjectOutcome(
                    timeline=_Timeline(
                        record_revision=ask.record_revision,
                        state="partial" if has_prefix else "unavailable",
                        events=tuple(events),
                        review_threads=review_threads,
                        closing_issues=closing_issues,
                        comment_meta=comment_meta,
                        description_edited_at=description_edited_at,
                        description_reactions=description_reactions,
                        retryable=True,
                    ),
                    outcome="rate_limited",
                    message=str(exc) or "GitHub's API rate limit is exhausted",
                    reset_at=exc.reset_at,
                    persist=has_prefix,
                )
            if exc.state in _RETRYABLE_GH_STATES:
                has_prefix = bool(events)
                return _ProjectOutcome(
                    timeline=_Timeline(
                        record_revision=ask.record_revision,
                        state="partial" if has_prefix else "unavailable",
                        events=tuple(events),
                        review_threads=review_threads,
                        closing_issues=closing_issues,
                        comment_meta=comment_meta,
                        description_edited_at=description_edited_at,
                        description_reactions=description_reactions,
                        retryable=True,
                    ),
                    outcome=outcome,
                    message=str(exc) or None,
                    persist=has_prefix,
                )
            return _ProjectOutcome(
                timeline=unavailable(ask),
                outcome=outcome,
                message=str(exc) or None,
                persist=False,
            )
        try:
            page, cursor, threads, closing, edited, reactions = _page(
                data, record, cursor, comment_meta
            )
        except (KeyError, UnreadableItemError, ValueError):
            return _ProjectOutcome(
                timeline=unavailable(ask),
                outcome="unreadable",
                message="GitHub returned a timeline response that could not be read.",
                persist=False,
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
    return _ProjectOutcome(
        timeline=_Timeline(
            record_revision=ask.record_revision,
            state="complete" if cursor is None else "partial",
            events=tuple(events),
            review_threads=review_threads,
            closing_issues=closing_issues,
            comment_meta=comment_meta,
            description_edited_at=description_edited_at,
            description_reactions=description_reactions,
        ),
        outcome="succeeded",
        persist=True,
    )


def _current_record(
    home: Path, slug: str, source: str, number: int, record_revision: str | None
) -> tuple[PullRecord | None, str | None]:
    record, _, revision = cached_pull_record(home, slug, number)
    if not isinstance(record, PullRecord) or record.source != source or revision is None:
        return None, None
    if record_revision is not None and revision != record_revision:
        return None, None
    return record, revision


def _read_sidecar(
    home: Path, slug: str, record: PullRecord, record_revision: str
) -> _Timeline | None:
    found = catalog_blob_store(home, slug).read_bytes(
        PULL_TIMELINE_BLOB_KIND,
        str(record.number),
        max_bytes=MAX_SIDECAR_BYTES,
        shared="refuse",
    )
    if found.status != "ok" or found.data is None:
        return None
    try:
        stored = _StoredTimeline.model_validate_json(found.data)
    except ValidationError:
        return None
    if stored.timeline.state == "unavailable" or stored.discussion_revision != _discussion_revision(
        record
    ):
        return None
    if stored.timeline.retryable and not stored.timeline.events:
        return None
    return stored.timeline.model_copy(update={"record_revision": record_revision})


def _snapshot(
    home: Path, slug: str, source: str, number: int, record_revision: str | None
) -> tuple[PullRecord | None, str | None, _Timeline | None]:
    record, resolved_rev = _current_record(home, slug, source, number, record_revision)
    if record is None or resolved_rev is None:
        return None, None, None
    return record, resolved_rev, _read_sidecar(home, slug, record, resolved_rev)


def _retryable_prefix_count(revision: str, disc_rev: str) -> int | None:
    prefix = f"{disc_rev}:retryable:"
    if not revision.startswith(prefix):
        return None
    tail = revision[len(prefix) :]
    return int(tail) if tail.isdigit() else None


def _publish(
    home: Path,
    slug: str,
    source: str,
    number: int,
    record_revision: str,
    timeline: _Timeline,
) -> _Timeline | None:
    record, _resolved, cached = _snapshot(home, slug, source, number, record_revision)
    if record is None:
        return None
    if cached is not None and not cached.retryable:
        return cached
    if cached is not None and timeline.retryable and len(timeline.events) <= len(cached.events):
        return cached
    store = catalog_blob_store(home, slug, source_label=source)
    entity_key = str(number)
    rec_meta = store.read_meta(PULL_RECORD_BLOB_KIND, entity_key)
    if rec_meta is None:
        return None
    disc_rev = _discussion_revision(record)
    # Persist retryable partial prefixes without transient retry_after_s countdowns.
    persisted_timeline = timeline.model_copy(update={"retry_after_s": None})
    stored = _StoredTimeline(discussion_revision=disc_rev, timeline=persisted_timeline)
    data = stored.model_dump_json().encode("utf-8")
    if len(data) > MAX_SIDECAR_BYTES:
        return persisted_timeline

    blob_revision = (
        f"{disc_rev}:retryable:{len(persisted_timeline.events)}"
        if persisted_timeline.retryable
        else disc_rev
    )

    def still_matches(db: sqlite3.Connection, current: BlobMeta | None) -> bool:
        live_rec = select_blob_meta(db, PULL_RECORD_BLOB_KIND, entity_key)
        if live_rec is None or live_rec.blob_sha256 != rec_meta.blob_sha256:
            return False
        if current is None:
            return True
        if current.revision == disc_rev:
            # Never overwrite a final timeline for this discussion revision.
            return False
        if persisted_timeline.retryable:
            existing_count = _retryable_prefix_count(current.revision, disc_rev)
            if existing_count is not None and len(persisted_timeline.events) <= existing_count:
                return False
        return True

    committed, _ = store.put(
        PULL_TIMELINE_BLOB_KIND,
        entity_key,
        data,
        revision=blob_revision,
        reader=record.reader,
        observed_at=record.fetched_at,
        meta_json=json.dumps(
            {"discussion_revision": disc_rev, "retryable": bool(persisted_timeline.retryable)},
            separators=(",", ":"),
        ),
        precondition=still_matches,
    )
    if not committed:
        record_after, _rev_after, cached_after = _snapshot(
            home, slug, source, number, record_revision
        )
        if record_after is None:
            return None
        if cached_after is not None:
            return cached_after
    return persisted_timeline


def _last_refresh_wire(state: _RefreshState | None) -> TimelineLastRefresh | None:
    if state is None:
        return None
    return TimelineLastRefresh(
        outcome=state.outcome,
        message=state.message,
        reset_at=state.reset_at,
        at=state.at,
    )


def timeline_envelope(
    served: ServedPulls | None,
    coordinator: RefreshCoordinator | None,
    *,
    number: int,
    record_revision: str | None = None,
    refreshing: bool | None = None,
) -> dict[str, Any]:
    """Build the cache-only GET timeline envelope strictly from disk and memory.

    Never invokes ``gh``, never writes to disk, and never blocks on the network.
    """

    if served is None:
        return {
            "record_revision": record_revision,
            "state": "unavailable",
            "events": [],
            "refreshing": False,
            "hold": None,
            "last_refresh": None,
        }
    home, slug, source = served.home, served.slug, served.source
    record, resolved_rev, cached = _snapshot(home, slug, source, number, record_revision)
    if record is None or resolved_rev is None:
        is_refreshing = (
            refreshing
            if refreshing is not None
            else bool(
                coordinator is not None
                and record_revision is not None
                and coordinator.running(timeline_job_key(source, number, record_revision))
            )
        )
        return {
            "record_revision": record_revision,
            "state": "unavailable",
            "events": [],
            "refreshing": is_refreshing,
            "hold": None,
            "last_refresh": None,
        }
    is_refreshing = (
        refreshing
        if refreshing is not None
        else bool(
            coordinator is not None
            and coordinator.running(timeline_job_key(source, number, resolved_rev))
        )
    )
    disc_rev = _discussion_revision(record)
    last_state = _get_state(home, slug, number, disc_rev)
    last_refresh = _last_refresh_wire(last_state)

    if cached is not None and not cached.retryable:
        dumped = cached.model_dump(mode="json")
        return {
            **dumped,
            "refreshing": is_refreshing,
            "hold": None,
            "last_refresh": last_refresh,
        }

    now = pulls.utc_now()
    hold = (
        None if is_refreshing else _active_hold(home, slug, number, disc_rev, retry=False, now=now)
    )
    if cached is not None:
        # Persisted retryable partial prefix from disk.
        dumped = cached.model_dump(mode="json")
        non_retryable_terminal = (
            last_state is not None
            and last_state.outcome != "succeeded"
            and not last_state.retryable
        )
        if non_retryable_terminal:
            dumped.pop("retryable", None)
            dumped.pop("retry_after_s", None)
        else:
            dumped["retryable"] = True
            if hold is not None:
                dumped["retry_after_s"] = hold["retry_after_s"]
        return {
            **dumped,
            "refreshing": is_refreshing,
            "hold": hold,
            "last_refresh": last_refresh,
        }

    envelope: dict[str, Any] = {
        "record_revision": resolved_rev,
        "state": "unavailable",
        "events": [],
        "refreshing": is_refreshing,
        "hold": hold,
        "last_refresh": last_refresh,
    }
    if hold is not None:
        envelope["retryable"] = True
        envelope["retry_after_s"] = hold["retry_after_s"]
    elif last_state is not None and last_state.retryable and not is_refreshing:
        envelope["retryable"] = True
    return envelope


def envelope_etag(envelope: Mapping[str, Any]) -> str:
    """Scoped ETag for ``GET /api/plugin/github/pull-timeline``.

    Omits volatile ``retry_after_s`` countdowns (keeping ``hold.until``) so polling
    while held or refreshing returns ``304 Not Modified`` until state changes.
    """

    stable = {key: value for key, value in envelope.items() if key != "retry_after_s"}
    if isinstance(stable.get("hold"), Mapping):
        stable["hold"] = {
            key: value for key, value in stable["hold"].items() if key != "retry_after_s"
        }
    digest = hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()
    return build_scoped_etag(f"pull-timeline-{digest[:32]}")


def timeline_refresh_wanted(served: ServedPulls, ask: TimelineRequest) -> RefreshWanted:
    """Decide whether a timeline refresh should start now. Blocking and read-only."""

    home, slug, source = served.home, served.slug, served.source
    record, _resolved, cached = _snapshot(home, slug, source, ask.number, ask.record_revision)
    if record is None:
        return "not_cached"
    if cached is not None and not cached.retryable:
        return "not_due"
    if ask.number > _GRAPHQL_MAX_NUMBER:
        return "not_due"
    disc_rev = _discussion_revision(record)
    now = pulls.utc_now()
    if _active_hold(home, slug, ask.number, disc_rev, retry=ask.retry, now=now) is not None:
        return "not_due"
    if not ask.retry:
        last_state = _get_state(home, slug, ask.number, disc_rev)
        if (
            last_state is not None
            and last_state.outcome != "succeeded"
            and not last_state.retryable
        ):
            return "not_due"
    return "due"


def start_timeline_refresh(
    served: ServedPulls,
    coordinator: RefreshCoordinator,
    ask: TimelineRequest,
    *,
    wanted: RefreshWanted,
) -> RefreshStart:
    """Start or join the single-flight coordinator job for one PR revision's timeline."""

    key = timeline_job_key(served.source, ask.number, ask.record_revision)
    if coordinator.running(key):
        return "joined"
    if wanted != "due":
        return wanted
    active_key = (str(served.home), served.slug, served.source, ask.number)
    with _STATES_LOCK:
        previous_rev = _ACTIVE_REVISIONS.get(active_key)
    if previous_rev is not None and previous_rev != ask.record_revision:
        coordinator.cancel(timeline_job_key(served.source, ask.number, previous_rev))
    started = coordinator.start(
        key,
        partial(refresh_timeline, served, ask, slot=coordinator.slot()),
        network=False,
    )
    if started == "started":
        with _STATES_LOCK:
            _ACTIVE_REVISIONS[active_key] = ask.record_revision
    return started


async def refresh_timeline(
    served: ServedPulls,
    ask: TimelineRequest,
    *,
    slot: NetworkSlots | None = None,
) -> None:
    """Coordinator-managed background job that fetches and persists a PR's timeline.

    Acquires *slot* strictly around GraphQL transport calls (never across SQLite writes),
    honors connectivity and persisted rate-limit holds, records wall-clock backoff on
    transient errors, and persists verified partial prefixes instead of discarding them.
    """

    publication = served.published
    home, slug, source = served.home, served.slug, served.source
    active_key = (str(home), slug, source, ask.number)
    try:
        await _run_timeline_refresh(served, publication, home, slug, source, ask, slot=slot)
    finally:
        with _STATES_LOCK:
            if _ACTIVE_REVISIONS.get(active_key) == ask.record_revision:
                _ACTIVE_REVISIONS.pop(active_key, None)


async def _run_timeline_refresh(
    served: ServedPulls,
    publication: Any,
    home: Path,
    slug: str,
    source: str,
    ask: TimelineRequest,
    *,
    slot: NetworkSlots | None = None,
) -> None:
    if ask.number > _GRAPHQL_MAX_NUMBER:
        return

    def decide() -> tuple[PullRecord, str] | None:
        record, _resolved, cached = _snapshot(home, slug, source, ask.number, ask.record_revision)
        if record is None or (cached is not None and not cached.retryable):
            return None
        disc_rev = _discussion_revision(record)
        now = pulls.utc_now()
        if _active_hold(home, slug, ask.number, disc_rev, retry=ask.retry, now=now) is not None:
            return None
        return record, disc_rev

    decided = await decide_again(decide)
    if decided is None:
        return
    record, disc_rev = decided
    if gh_budget.connectivity_defer(retry=ask.retry):
        return
    repository = parse_repository_url(source)
    if repository is None:
        return

    deadline = asyncio.get_running_loop().time() + TIMEOUT_S
    try:
        result = await _project(
            home,
            slug,
            *repository,
            record,
            ask,
            deadline=deadline,
            slot=slot,
        )
    except (
        KeyError,
        NewerCatalogError,
        OSError,
        PrivateStorageError,
        UnknownCatalogError,
        UnreadableItemError,
        ValueError,
        sqlite3.Error,
    ):
        _set_state(
            home,
            slug,
            ask.number,
            _RefreshState(
                discussion_revision=disc_rev,
                outcome="unreadable",
                at=utc_stamp(pulls.utc_now()),
                message="Could not read the saved pull request timeline.",
                retryable=False,
            ),
        )
        return

    if served.published is not publication:
        return

    if result.persist and result.timeline.state != "unavailable":
        try:
            published = await as_a_write(
                partial(
                    _publish,
                    home,
                    slug,
                    source,
                    ask.number,
                    ask.record_revision,
                    result.timeline,
                )
            )
        except CatalogBusyError:
            if result.outcome == "succeeded":
                return
            published = None
        except (
            NewerCatalogError,
            OSError,
            PrivateStorageError,
            UnknownCatalogError,
            sqlite3.Error,
        ):
            published = None
        if published is None and result.outcome == "succeeded":
            return
    finished = pulls.utc_now()
    finished_at = utc_stamp(finished)
    if result.outcome == "succeeded":
        _set_state(
            home,
            slug,
            ask.number,
            _RefreshState(
                discussion_revision=disc_rev,
                outcome="succeeded",
                at=finished_at,
                retryable=False,
                consecutive_failures=0,
                backoff_until=None,
            ),
        )
        return

    if result.outcome == "rate_limited":
        backoff_until = result.reset_at or utc_stamp(finished + timedelta(seconds=HELD_RETRY_S))
        _set_state(
            home,
            slug,
            ask.number,
            _RefreshState(
                discussion_revision=disc_rev,
                outcome="rate_limited",
                at=finished_at,
                message=result.message,
                reset_at=result.reset_at,
                retryable=True,
                consecutive_failures=1,
                backoff_until=backoff_until,
            ),
        )
        return

    if result.timeline.retryable:
        prev = _get_state(home, slug, ask.number, disc_rev)
        failures = (prev.consecutive_failures + 1) if prev is not None else 1
        delay_s = min(FAILURE_BACKOFF_CAP_S, FAILURE_BACKOFF_BASE_S * (2 ** (failures - 1)))
        _set_state(
            home,
            slug,
            ask.number,
            _RefreshState(
                discussion_revision=disc_rev,
                outcome=result.outcome,
                at=finished_at,
                message=result.message,
                retryable=True,
                consecutive_failures=failures,
                backoff_until=utc_stamp(finished + timedelta(seconds=delay_s)),
            ),
        )
        return

    _set_state(
        home,
        slug,
        ask.number,
        _RefreshState(
            discussion_revision=disc_rev,
            outcome=result.outcome,
            at=finished_at,
            message=result.message,
            retryable=False,
            consecutive_failures=0,
            backoff_until=None,
        ),
    )


__all__ = [
    "FAILURE_BACKOFF_BASE_S",
    "FAILURE_BACKOFF_CAP_S",
    "HELD_RETRY_S",
    "MAX_PAGES",
    "MAX_PROVIDER_BYTES",
    "MAX_SIDECAR_BYTES",
    "MAX_SUBJECT_BYTES",
    "PAGE_SIZE",
    "PULL_TIMELINE_BLOB_KIND",
    "PULL_TIMELINE_PROJECTION",
    "TIMEOUT_S",
    "TIMELINE_REFRESH_ROUTE",
    "TIMELINE_ROUTE",
    "TimelineHold",
    "TimelineLastRefresh",
    "TimelineRequest",
    "clear_states",
    "envelope_etag",
    "forget",
    "refresh_timeline",
    "start_timeline_refresh",
    "status_route",
    "timeline_envelope",
    "timeline_job_key",
    "timeline_refresh_wanted",
    "unavailable",
]
