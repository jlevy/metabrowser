"""Offline GET and single-flight POST routes for a pull request's commit list.

``GET /api/plugin/github/pull-commits?number=<n>`` never calls ``gh``, never fetches Git,
and never writes to disk (preserving read-only cache / ``chmod 500`` invariants). It reads
cached :class:`~metabrowser.builtin_plugins.github.pull_commits.PullCommitList` blobs, or
computes commits directly from the attached local repository store over
``comparison.base..comparison.head`` when available, enriched offline with cached
``commit_attributions`` / ``contributor_profiles`` and ``pull_status`` head check counts.

``POST /api/plugin/github/pull-commits-refresh`` schedules a single-flight refresh job in
:class:`~metabrowser.mirror_refresh.RefreshCoordinator`.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Final, Literal, TypedDict
from weakref import WeakKeyDictionary

from metabrowser.builtin_plugins.github import gh_budget, pull_list, pull_list_route
from metabrowser.builtin_plugins.github.catalog_wait import decide_again
from metabrowser.builtin_plugins.github.contributors import (
    read_commit_attributions_and_profiles,
)
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.pull_commits import (
    PullCommitList,
    PullCommitRow,
    pull_commits_stamp,
    read_commits_refresh,
    read_local_pull_commits,
    read_pull_commits,
    write_commits_refresh,
)
from metabrowser.builtin_plugins.github.pull_commits_refresh import (
    KnownCommitHead,
    refresh_pull_commits,
)
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    rate_limit_holds,
    refresh_is_due,
)
from metabrowser.builtin_plugins.github.pull_list_route import LastRefresh, cached_list_row
from metabrowser.builtin_plugins.github.pull_record import (
    Comparison,
    PullRecord,
    PullRefreshStamp,
    RecordAbsence,
)
from metabrowser.builtin_plugins.github.pull_route import cached_pull_record, pull_host
from metabrowser.builtin_plugins.github.pull_status_store import read_pull_checks
from metabrowser.builtin_plugins.github.served_pull import FULL_REFRESH_S
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER
from metabrowser.cache.provider_blobs import BlobStamp
from metabrowser.commit_ids import SHORT_COMMIT_CHARS
from metabrowser.http_caching import build_scoped_etag
from metabrowser.mirror_refresh import (
    MAX_PULL_JOBS,
    RefreshCoordinator,
    refresh_coordinator,
)
from metabrowser.view_routes import parse_pull_number

log = logging.getLogger(__name__)

PULL_COMMITS_ROUTE: Final = "/api/plugin/github/pull-commits"
PULL_COMMIT_COMPARISON_ROUTE: Final = "/api/plugin/github/pull-commit-comparison"
NUMBER_REQUIRED: Final = '"number" is a pull-request number'
_REFRESH_FIELDS: Final = frozenset({"number", "retry"})
_JOB_STOPPED: Final = "the refresh stopped on an unexpected error, which the server log names"
# Scoped per RefreshCoordinator so concurrent servers or test coordinators never interfere
# with each other's active commit-refresh budget. Read and written only on the event loop.
_COMMIT_JOBS: Final[WeakKeyDictionary[RefreshCoordinator, set[str]]] = WeakKeyDictionary()

type CommitsState = Literal["absent", "pending", "current", "stale"]
type CommitsAbsence = Literal["not_github"] | RecordAbsence
type CommitsRefreshStart = Literal["started", "joined", "not_due", "too_many"]


class CommitsRequestError(Exception):
    """Invalid request payload or query parameter for pull-commits routes."""


class CommitTrailerWire(TypedDict):
    key: str
    value: str


class PullCommitWire(TypedDict):
    sha: str
    short_sha: str
    subject: str
    body: str
    body_truncated: bool
    trailers: list[CommitTrailerWire]
    author_name: str
    author_login: str | None
    author_avatar_url: str | None
    author_is_bot: bool
    committer_name: str
    committer_login: str | None
    authored_at: str | None
    committed_at: str | None
    parents: list[str]
    additions: int | None
    deletions: int | None
    changed_files: int | None
    verified: bool | None
    html_url: str | None
    href: str


class HeadChecksWire(TypedDict):
    head: str
    total: int
    passed: int
    failed: int
    pending: int
    state: Literal["pass", "fail", "pending", "neutral"]


class PullCommitsEnvelope(TypedDict):
    source: str | None
    number: int
    state: CommitsState
    reason: CommitsAbsence | None
    commit_source: Literal["local", "github"] | None
    head: str | None
    base: str | None
    base_ref: str | None
    fetched_at: str | None
    reader: str | None
    complete: bool
    capped: bool
    truncated: bool
    total: int
    refreshing: bool
    last_refresh: LastRefresh | None
    comparison_available: bool
    head_checks: HeadChecksWire | None
    commits: list[PullCommitWire]


@dataclass(frozen=True, slots=True)
class CommitsRefreshRequest:
    number: int
    retry: bool = False


@dataclass(frozen=True, slots=True)
class PullCommitsView:
    number: int
    repository: ListedRepository | None
    coordinator: RefreshCoordinator | None
    refreshing: bool
    git_dir: Path | None
    observed_reader: str | None = None


def commits_job_key(source: str, number: int) -> str:
    return f"github-pull-commits:{source}:{number}"


def requested_commits_number(params: Mapping[str, str]) -> int:
    number = parse_pull_number(params.get("number", ""))
    if number is None:
        raise CommitsRequestError(NUMBER_REQUIRED)
    return number


def commits_refresh_request(body: Mapping[str, Any]) -> CommitsRefreshRequest:
    unknown = set(body) - _REFRESH_FIELDS
    if unknown:
        raise CommitsRequestError(f"unknown field(s): {', '.join(sorted(unknown))}")
    raw_num = body.get("number")
    if (
        isinstance(raw_num, bool)
        or not isinstance(raw_num, int)
        or not (1 <= raw_num <= MAX_PULL_REQUEST_NUMBER)
    ):
        raise CommitsRequestError(NUMBER_REQUIRED)
    retry = body.get("retry", False)
    if not isinstance(retry, bool):
        raise CommitsRequestError('"retry" must be a boolean')
    return CommitsRefreshRequest(number=raw_num, retry=retry)


def pull_commits_view(app: Any, number: int) -> PullCommitsView:
    repository = pull_list_route.served_repository(app)
    coordinator = refresh_coordinator(app)
    host = pull_host(app)
    git_dir = host.pulls.git_dir if host is not None else None
    observed_reader = host.pulls.observed_reader if host is not None else None
    refreshing = bool(
        repository is not None
        and coordinator is not None
        and coordinator.running(commits_job_key(repository.source, number))
    )
    return PullCommitsView(
        number=number,
        repository=repository,
        coordinator=coordinator,
        refreshing=refreshing,
        git_dir=git_dir,
        observed_reader=observed_reader,
    )


def _format_outcome(stamp: PullRefreshStamp | None) -> LastRefresh | None:
    if stamp is None:
        return None
    return {
        "at": stamp.at,
        "outcome": stamp.outcome,
        "message": stamp.message,
        "reset_at": stamp.reset_at,
    }


def _known_head(
    repository: ListedRepository, number: int, record: PullRecord | None
) -> KnownCommitHead | None:
    row = cached_list_row(repository.home, repository.slug, number)
    known: list[tuple[str, str | None, str | None]] = []
    if record is not None:
        known.append((record.pull.updated_at, record.pull.head.sha, record.pull.base.ref))
    if row is not None:
        known.append((row.updated_at, row.head_oid, row.base_ref))
    # On an equal updated_at tie prefer the record, unless the catalog row names another
    # head (a push within the same second the record was fetched).
    newest = max(
        known,
        key=lambda fact: (
            fact[0],
            record is not None and fact[1] not in (None, record.pull.head.sha),
        ),
        default=None,
    )
    if newest is None:
        return None
    return KnownCommitHead(head=newest[1], base_ref=newest[2], updated_at=newest[0])


def _within_window(iso: str, *, now: datetime, seconds: float) -> bool:
    try:
        moment = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return False
    return (now - moment) < timedelta(seconds=seconds)


def _cached_matches_view(
    listed: PullCommitList,
    repository: ListedRepository,
    observed_reader: str | None,
) -> bool:
    if listed.source.casefold() != repository.source.casefold():
        return False
    return not (
        observed_reader is not None
        and listed.reader is not None
        and listed.reader != observed_reader
    )


def _read_by_another(listed: PullCommitList, last_refresh: PullRefreshStamp | None) -> bool:
    if last_refresh is None:
        return False
    if pull_list.parse_stamp(last_refresh.at) < pull_list.parse_stamp(listed.fetched_at):
        return False
    return last_refresh.outcome == "account_changed" or (
        listed.commit_source == "github" and last_refresh.reader not in (None, listed.reader)
    )


def _is_commit_list_current(
    listed: PullCommitList,
    *,
    record: PullRecord | None,
    known_head: KnownCommitHead | None,
    last_refresh: PullRefreshStamp | None,
    now: datetime,
) -> bool:
    if _read_by_another(listed, last_refresh):
        return False
    if listed.commit_source == "local":
        comparison = record.comparison if record is not None else None
        if comparison is None:
            return False
        return listed.base == comparison.base and listed.head == comparison.head
    if known_head is not None and known_head.head is not None and listed.head is not None:
        if listed.head != known_head.head:
            return False
        return not (
            known_head.base_ref is not None
            and listed.base_ref is not None
            and listed.base_ref != known_head.base_ref
        )
    if known_head is not None and known_head.updated_at is not None:
        return listed.fetched_at >= known_head.updated_at
    return _within_window(listed.fetched_at, now=now, seconds=FULL_REFRESH_S)


def _summarize_head_checks(
    home: Path, slug: str, number: int, head: str | None
) -> HeadChecksWire | None:
    if not head:
        return None
    checks = read_pull_checks(home, slug, number)
    if checks is None or checks.head.lower() != head.lower():
        return None
    passed = 0
    failed = 0
    pending = 0
    for item in checks.items:
        if item.bucket == "pass":
            passed += 1
        elif item.bucket == "fail":
            failed += 1
        elif item.bucket == "pending":
            pending += 1
    total = len(checks.items)
    if total == 0:
        return None
    if failed > 0:
        state: Literal["pass", "fail", "pending", "neutral"] = "fail"
    elif pending > 0:
        state = "pending"
    elif passed > 0:
        state = "pass"
    else:
        state = "neutral"
    return {
        "head": checks.head,
        "total": total,
        "passed": passed,
        "failed": failed,
        "pending": pending,
        "state": state,
    }


def _enrich_rows_wire(
    repository: ListedRepository,
    number: int,
    rows: tuple[PullCommitRow, ...],
    *,
    observed_reader: str | None = None,
) -> list[PullCommitWire]:
    # Enrich commits offline from indexed commit_attributions & contributor_profiles lookups
    # only for commits missing a login or avatar URL; skip SQLite entirely when already whole.
    missing_oids = [row.sha.lower() for row in rows if row.author_login is None]
    missing_avatar_logins = [
        row.author_login
        for row in rows
        if row.author_login is not None and row.author_avatar_url is None
    ]
    if missing_oids or missing_avatar_logins:
        attributions, profiles = read_commit_attributions_and_profiles(
            repository,
            oids=missing_oids,
            logins=missing_avatar_logins,
            reader=observed_reader,
        )
    else:
        attributions, profiles = {}, {}
    out: list[PullCommitWire] = []
    for row in rows:
        login = row.author_login
        avatar = row.author_avatar_url
        is_bot = row.author_is_bot
        if login is None:
            attributed = attributions.get(row.sha.lower())
            if attributed is not None:
                login = attributed
        if login is not None:
            prof = profiles.get(login.casefold())
            if prof is not None:
                if avatar is None and prof.avatar_url is not None:
                    avatar = prof.avatar_url
                is_bot = is_bot or prof.is_bot
        out.append(
            {
                "sha": row.sha,
                "short_sha": row.sha[:SHORT_COMMIT_CHARS],
                "subject": row.subject,
                "body": row.body,
                "body_truncated": row.body_truncated,
                "trailers": [{"key": t.key, "value": t.value} for t in row.trailers],
                "author_name": row.author_name,
                "author_login": login,
                "author_avatar_url": avatar,
                "author_is_bot": is_bot,
                "committer_name": row.committer_name,
                "committer_login": row.committer_login,
                "authored_at": row.authored_at,
                "committed_at": row.committed_at,
                "parents": list(row.parents),
                "additions": row.additions,
                "deletions": row.deletions,
                "changed_files": row.changed_files,
                "verified": row.verified,
                "html_url": row.html_url,
                "href": f"/pull/{number}/commits/{row.sha}",
            }
        )
    return out


async def pull_commits_answer(
    view: PullCommitsView, *, now: datetime | None = None
) -> tuple[PullCommitsEnvelope, BlobStamp | None]:
    """Assemble the offline ``GET pull-commits`` envelope and cache stamp."""

    if view.repository is None:
        return (
            {
                "source": None,
                "number": view.number,
                "state": "absent",
                "reason": "not_github",
                "commit_source": None,
                "head": None,
                "base": None,
                "base_ref": None,
                "fetched_at": None,
                "reader": None,
                "complete": False,
                "capped": False,
                "truncated": False,
                "total": 0,
                "refreshing": False,
                "last_refresh": None,
                "comparison_available": False,
                "head_checks": None,
                "commits": [],
            },
            None,
        )

    repository = view.repository
    current_now = now if now is not None else datetime.now(UTC)

    def _read_disk() -> tuple[
        PullRecord | None,
        PullCommitList | RecordAbsence,
        BlobStamp | None,
        PullRefreshStamp | None,
        KnownCommitHead | None,
    ]:
        rec_raw, _, _ = cached_pull_record(repository.home, repository.slug, view.number)
        rec = (
            rec_raw
            if isinstance(rec_raw, PullRecord)
            and rec_raw.source.casefold() == repository.source.casefold()
            and (view.observed_reader is None or rec_raw.reader == view.observed_reader)
            else None
        )
        cached = read_pull_commits(repository.home, repository.slug, view.number)
        stamp = pull_commits_stamp(repository.home, repository.slug, view.number)
        refresh = read_commits_refresh(repository.home, repository.slug, view.number)
        known = _known_head(repository, view.number, rec)
        return rec, cached, stamp, refresh, known

    record, cached, stamp, last_refresh, known = await asyncio.to_thread(_read_disk)
    comparison: Comparison | None = record.comparison if record is not None else None
    comparison_available = bool(view.git_dir is not None and comparison is not None)

    listed: PullCommitList | None = (
        cached
        if isinstance(cached, PullCommitList)
        and _cached_matches_view(cached, repository, view.observed_reader)
        else None
    )
    is_current = listed is not None and _is_commit_list_current(
        listed,
        record=record,
        known_head=known,
        last_refresh=last_refresh,
        now=current_now,
    )

    # If the local store holds PR #n's comparison and we do not already have a current local
    # blob, compute directly from the local read-only store with zero disk writes.
    if (
        comparison_available
        and view.git_dir is not None
        and comparison is not None
        and not (listed is not None and listed.commit_source == "local" and is_current)
    ):
        local = await read_local_pull_commits(
            view.git_dir,
            source=repository.source,
            number=view.number,
            base=comparison.base,
            head=comparison.head,
            base_ref=known.base_ref if known is not None else None,
            reader=None,
            fetched_at=record.fetched_at if record is not None else utc_stamp(current_now),
        )
        if local is not None:
            listed = local
            is_current = True

    if listed is None:
        reason: CommitsAbsence | None = cached if isinstance(cached, str) else "not_cached"
        state: CommitsState = "pending" if view.refreshing else "absent"
        return (
            {
                "source": repository.source,
                "number": view.number,
                "state": state,
                "reason": None if state == "pending" else reason,
                "commit_source": None,
                "head": known.head if known is not None else None,
                "base": comparison.base if comparison is not None else None,
                "base_ref": known.base_ref if known is not None else None,
                "fetched_at": None,
                "reader": None,
                "complete": False,
                "capped": False,
                "truncated": False,
                "total": 0,
                "refreshing": view.refreshing,
                "last_refresh": _format_outcome(last_refresh),
                "comparison_available": comparison_available,
                "head_checks": await asyncio.to_thread(
                    _summarize_head_checks,
                    repository.home,
                    repository.slug,
                    view.number,
                    known.head if known is not None else None,
                ),
                "commits": [],
            },
            stamp,
        )

    commits_wire, head_checks = await asyncio.to_thread(
        lambda: (
            _enrich_rows_wire(
                repository,
                view.number,
                listed.commits,
                observed_reader=view.observed_reader,
            ),
            _summarize_head_checks(
                repository.home,
                repository.slug,
                view.number,
                listed.head or (known.head if known is not None else None),
            ),
        )
    )
    return (
        {
            "source": repository.source,
            "number": view.number,
            "state": "current" if is_current else "stale",
            "reason": None,
            "commit_source": listed.commit_source,
            "head": listed.head,
            "base": listed.base,
            "base_ref": listed.base_ref,
            "fetched_at": listed.fetched_at,
            "reader": listed.reader,
            "complete": listed.complete,
            "capped": listed.capped,
            "truncated": listed.truncated,
            "total": len(commits_wire),
            "refreshing": view.refreshing,
            "last_refresh": _format_outcome(last_refresh),
            "comparison_available": comparison_available,
            "head_checks": head_checks,
            "commits": commits_wire,
        },
        stamp,
    )


def pull_commits_etag(envelope: PullCommitsEnvelope, stamp: BlobStamp | None) -> str:
    payload = {
        "source": envelope["source"],
        "number": envelope["number"],
        "state": envelope["state"],
        "reason": envelope["reason"],
        "commit_source": envelope["commit_source"],
        "head": envelope["head"],
        "base": envelope["base"],
        "base_ref": envelope["base_ref"],
        "capped": envelope["capped"],
        "truncated": envelope["truncated"],
        "total": envelope["total"],
        "refreshing": envelope["refreshing"],
        "last_refresh": envelope["last_refresh"],
        "comparison_available": envelope["comparison_available"],
        "head_checks": envelope["head_checks"],
        "stamp": list(stamp) if stamp is not None else None,
        "commits": [
            (
                c["sha"],
                c["author_login"],
                c["author_avatar_url"],
                c["author_is_bot"],
                c["verified"],
            )
            for c in envelope["commits"]
        ],
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return build_scoped_etag(f"pull-commits-{digest[:32]}")


def commits_refresh_wanted(
    view: PullCommitsView, ask: CommitsRefreshRequest
) -> tuple[bool, PullRecord | None, KnownCommitHead | None]:
    """Whether *ask* may start a refresh, plus the cached record and known head. Blocking.

    Mirrors ``pull_files_route.files_refresh_wanted``: local comparisons need no GitHub and
    are never held by GitHub's rate limit; otherwise an active rate-limit hold stops every
    refresh (``retry=True`` included). Automatic refreshes back off via ``refresh_is_due``
    after failures even when the cache is absent or stale, while permitting immediate repair
    after a prior success if the blob is missing or the PR head moved.
    """

    repository = view.repository
    assert repository is not None
    rec_raw, _, _ = cached_pull_record(repository.home, repository.slug, ask.number)
    rec = (
        rec_raw
        if isinstance(rec_raw, PullRecord)
        and rec_raw.source.casefold() == repository.source.casefold()
        and (view.observed_reader is None or rec_raw.reader == view.observed_reader)
        else None
    )
    known = _known_head(repository, ask.number, rec)
    cached_raw = read_pull_commits(repository.home, repository.slug, ask.number)
    cached = (
        cached_raw
        if isinstance(cached_raw, PullCommitList)
        and _cached_matches_view(cached_raw, repository, view.observed_reader)
        else None
    )
    last = read_commits_refresh(repository.home, repository.slug, ask.number)
    now = pull_list.utc_now()
    local_available = view.git_dir is not None and rec is not None and rec.comparison is not None
    if not local_available and (
        rate_limit_holds(last, now=now)
        or gh_budget.read_persisted_rate_hold(repository.home, repository.slug, now=now) is not None
        or gh_budget.connectivity_would_defer(retry=ask.retry)
    ):
        return False, rec, known
    if ask.retry:
        return True, rec, known
    if cached is not None and _is_commit_list_current(
        cached, record=rec, known_head=known, last_refresh=last, now=now
    ):
        return False, rec, known
    if cached is None and last is not None and last.outcome == "succeeded":
        return True, rec, known
    if (
        cached is not None
        and known is not None
        and known.head is not None
        and cached.head is not None
        and cached.head != known.head
        and (last is None or last.outcome == "succeeded")
    ):
        return True, rec, known
    if last is not None and gh_budget.network_error_recovered(last.outcome, last.at):
        return True, rec, known
    return refresh_is_due(last, now=now), rec, known


def start_commits_refresh(
    view: PullCommitsView, ask: CommitsRefreshRequest, *, wanted: bool
) -> CommitsRefreshStart:
    """Start or join one PR commits refresh job synchronously on the event loop.

    The job decides again whether it is wanted, and lists from the record and the head it
    then finds (:func:`~.catalog_wait.decide_again`).

    No ``await`` sits between checking ``coordinator.running(key)``, enforcing
    :data:`MAX_PULL_JOBS` for *view*'s coordinator, and calling ``coordinator.start(...)``,
    eliminating async TOCTOU races between concurrent refresh requests.
    """

    repository = view.repository
    coordinator = view.coordinator
    if repository is None or coordinator is None:
        return "not_due"
    key = commits_job_key(repository.source, ask.number)
    if coordinator.running(key):
        return "joined"
    if not wanted:
        return "not_due"

    active = _COMMIT_JOBS.setdefault(coordinator, set())
    active.intersection_update({job for job in active if coordinator.running(job)})
    if len(active) >= MAX_PULL_JOBS:
        return "too_many"
    active.add(key)

    async def _job() -> None:
        try:
            decided = await decide_again(partial(commits_refresh_wanted, view, ask))
            if decided is None or not decided[0]:
                return
            _, record, known = decided
            await refresh_pull_commits(
                repository,
                ask.number,
                git_dir=view.git_dir,
                comparison=record.comparison if record is not None else None,
                known_head=known,
                retry=ask.retry,
                slot=coordinator.slot,
            )
        except Exception:
            log.exception("pull commits refresh job failed for PR #%d", ask.number)
            stamp = PullRefreshStamp(
                at=utc_stamp(datetime.now(UTC)), outcome="gh_failed", message=_JOB_STOPPED
            )
            await asyncio.to_thread(
                write_commits_refresh, repository.home, repository.slug, ask.number, stamp
            )
        finally:
            tracked = _COMMIT_JOBS.get(coordinator)
            if tracked is not None:
                tracked.discard(key)

    started = coordinator.start(key, _job, network=False)
    if started != "started":
        active.discard(key)
    return started


__all__ = [
    "NUMBER_REQUIRED",
    "PULL_COMMITS_ROUTE",
    "PULL_COMMIT_COMPARISON_ROUTE",
    "CommitsAbsence",
    "CommitsRefreshRequest",
    "CommitsRefreshStart",
    "CommitsRequestError",
    "CommitsState",
    "PullCommitsEnvelope",
    "PullCommitsView",
    "commits_job_key",
    "commits_refresh_request",
    "commits_refresh_wanted",
    "pull_commits_answer",
    "pull_commits_etag",
    "pull_commits_view",
    "requested_commits_number",
    "start_commits_refresh",
]
