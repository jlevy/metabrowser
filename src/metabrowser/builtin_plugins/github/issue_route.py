"""The envelope the issue routes answer, built strictly from cache and memory alone.

Parallel to :mod:`.pull_route`: ``GET /api/plugin/github/issue?number=<n>`` reads strictly
from disk/memory with zero filesystem side effects and never calls ``gh`` or Git. Only
``POST /api/plugin/github/issue-refresh`` starts or joins a single-flight refresh job in
the :class:`~metabrowser.mirror_refresh.RefreshCoordinator`.

Issues require no Git repository store, so mirrors and served checkouts share one path via
:func:`~.pull_list_route.served_repository`.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cached_property, partial
from pathlib import Path
from typing import Any, Final, Literal, NotRequired, TypedDict
from weakref import WeakKeyDictionary

from metabrowser import event_log
from metabrowser.builtin_plugins.github import gh_budget, gh_lanes, issues, pull_list_route
from metabrowser.builtin_plugins.github.gh_lists import PullDataError, utc_stamp
from metabrowser.builtin_plugins.github.issue_catalog import issue_catalog_member
from metabrowser.builtin_plugins.github.issue_freshness import (
    IssueRecordFreshness,
    issue_record_freshness,
)
from metabrowser.builtin_plugins.github.issue_list_route import issue_catalog_job_key
from metabrowser.builtin_plugins.github.issue_record import (
    ISSUE_RECORD_BLOB_KIND,
    MAX_ISSUE_RECORD_BYTES,
    IssueRecord,
    _parse_issue_record_bytes,  # pyright: ignore[reportPrivateUsage]
    issue_observation_key,
    issue_record_revision,
    issue_record_stamp,
    read_issue_refresh,
    read_issue_refresh_timing,
)
from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store, catalog_member
from metabrowser.builtin_plugins.github.pull_freshness import VerifiedBy
from metabrowser.builtin_plugins.github.pull_labels import LabelEntry, labels_for, labels_job_key
from metabrowser.builtin_plugins.github.pull_list import ListedRepository, rate_limit_holds
from metabrowser.builtin_plugins.github.pull_list_probe import list_probe
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp, RecordAbsence
from metabrowser.builtin_plugins.github.pull_route import VERIFIED_HEADER
from metabrowser.builtin_plugins.github.refresh_metrics import RefreshTiming
from metabrowser.builtin_plugins.github.repo_metadata import cached_has_issues_enabled
from metabrowser.builtin_plugins.github.served_pull import (
    ATTENDED_PROBE_S,
    FULL_REFRESH_S,
    PROBE_FLOOR_S,
    PROBE_TURN_S,
    PROBE_WAIT_S,
    PullRefreshOutcome,
    may_probe,
    track_probe,
)
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER
from metabrowser.cache.provider_blobs import BlobStamp
from metabrowser.connectivity import is_manual_offline
from metabrowser.git.wire import is_full_revision
from metabrowser.http_caching import build_scoped_etag
from metabrowser.mirror_refresh import (
    FRESHNESS_WINDOW_S,
    RefreshCoordinator,
    StartedOrJoined,
    refresh_coordinator,
)
from metabrowser.view_routes import parse_pull_number

log = logging.getLogger(__name__)

ISSUE_ROUTE: Final = "/api/plugin/github/issue"
ISSUE_NUMBER_REQUIRED: Final = '"number" is an issue number'
_REFRESH_FIELDS: Final = frozenset({"number", "retry", "held"})
MAX_KEPT_ISSUES: Final = 64

type IssueStateKind = Literal["absent", "pending", "current", "stale"]
type IssueAbsence = Literal["not_github"] | RecordAbsence
type IssueRefreshStart = StartedOrJoined | Literal["not_due", "not_cached"]


class IssueRequestError(Exception):
    """A request the issue routes refuse."""


class IssueEnvelope(TypedDict):
    """What ``GET /api/plugin/github/issue`` returns."""

    state: IssueStateKind
    reason: IssueAbsence | None
    source: str | None
    number: int
    has_issues_enabled: bool
    is_pull_request: NotRequired[Literal[True]]
    redirect_to: NotRequired[str]
    fetched_at: str | None
    verified_at: str | None
    verified_by: VerifiedBy | None
    changed: bool
    record_revision: str | None
    fresh_for_s: float
    probe_every_s: float | None
    refreshing: bool
    last_refresh: PullRefreshOutcome | None
    refresh_timing: NotRequired[RefreshTiming]
    record: dict[str, Any] | None
    repository_labels: list[LabelEntry]
    labels_pending: bool


def issue_job_key(source: str, number: int) -> str:
    """Coordinator job key for one issue's refresh."""

    return f"{source}:issue/{number}"


def issue_probe_key(source: str, number: int) -> str:
    """Coordinator job key for one issue's conditional probe."""

    return f"{issue_job_key(source, number)}:probe"


def _parse_stamp(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


@dataclass(frozen=True)
class _ParsedIssue:
    stamp: BlobStamp | None
    record: IssueRecord
    dumped: dict[str, Any]
    revision: str

    @cached_property
    def observation(self) -> str:
        return issue_observation_key(self.record)


_PARSED: dict[tuple[str, str, int], _ParsedIssue] = {}
_PARSED_LOCK: Final = threading.Lock()
MAX_PARSED_ISSUES: Final = 16


def _clear_parsed_for_source(home: str, slug: str) -> None:
    with _PARSED_LOCK:
        for key in [k for k in _PARSED if k[0] == home and k[1] == slug]:
            _PARSED.pop(key, None)


def cached_issue_record(
    home: Path, slug: str, number: int
) -> tuple[IssueRecord | RecordAbsence, dict[str, Any] | None, str | None]:
    """One parsed issue record, its JSON dict, and its revision, memoized by ``BlobStamp``."""

    parsed = _parsed_issue_record(home, slug, number)
    if isinstance(parsed, _ParsedIssue):
        return parsed.record, parsed.dumped, parsed.revision
    return parsed, None, None


def _parsed_issue_record(home: Path, slug: str, number: int) -> _ParsedIssue | RecordAbsence:
    key = (str(home), slug, number)
    stamp = issue_record_stamp(home, slug, number)
    with _PARSED_LOCK:
        hit = _PARSED.get(key)
    if hit is not None and stamp is not None and hit.stamp == stamp:
        return hit
    found = catalog_blob_store(home, slug).read_bytes(
        ISSUE_RECORD_BLOB_KIND,
        str(number),
        max_bytes=MAX_ISSUE_RECORD_BYTES,
        shared="refuse",
    )
    if found.status == "missing":
        return "not_cached"
    if found.status != "ok" or found.data is None:
        return "unreadable"
    record = _parse_issue_record_bytes(found.data, number)
    if not isinstance(record, IssueRecord):
        return record
    read_stamp = found.meta.stamp if found.meta is not None else stamp
    dumped = record.model_dump(mode="json")
    revision = issue_record_revision(dumped)
    for item in dumped["comments"]:
        if abs(item["id"]) > (1 << 53) - 1:
            item["timeline_id"] = str(item["id"])
    parsed = _ParsedIssue(read_stamp, record, dumped, revision)
    if read_stamp is not None:
        with _PARSED_LOCK:
            if key not in _PARSED and len(_PARSED) >= MAX_PARSED_ISSUES:
                _PARSED.pop(next(iter(_PARSED)))
            _PARSED[key] = parsed
    return parsed


@dataclass
class _HeldIssue:
    """In-memory attended probe state for one issue in a server process."""

    fetched_at: str | None = None
    probed_at: str | None = None
    probed_mono: datetime | None = None
    probe_found_change: bool = False
    enrichment_tried_revision: str | None = None
    enrichment_tried_at: datetime | None = None
    seen: issues.IssueRecordSeen | None = None
    probing: asyncio.Future[None] | None = None

    def saw_record(self, fetched_at: str | None) -> None:
        if fetched_at != self.fetched_at:
            self.fetched_at = fetched_at
            self.probe_found_change = False

    def enrichment_held(self, revision: str | None, now: datetime) -> bool:
        if revision is None or self.enrichment_tried_revision != revision:
            return False
        if self.enrichment_tried_at is None:
            return True
        return now - self.enrichment_tried_at < timedelta(seconds=FULL_REFRESH_S)

    def note_enrichment_tried(self, revision: str | None, now: datetime) -> None:
        self.enrichment_tried_revision = revision
        self.enrichment_tried_at = now

    def probe_vouches(self, now: datetime) -> bool:
        if self.probed_at is None or self.probe_found_change:
            return False
        return now - _parse_stamp(self.probed_at) <= timedelta(seconds=FRESHNESS_WINDOW_S)

    def full_read_overdue(self, now: datetime) -> bool:
        if self.fetched_at is None:
            return True
        return now - _parse_stamp(self.fetched_at) > timedelta(seconds=FULL_REFRESH_S)


@dataclass
class _IssueStateMap:
    entries: OrderedDict[tuple[str, int], _HeldIssue] = field(
        default_factory=OrderedDict[tuple[str, int], _HeldIssue]
    )
    probes: set[asyncio.Future[None]] = field(default_factory=set)

    def track(self, task: asyncio.Future[None]) -> None:
        self.probes.add(task)
        task.add_done_callback(self.probes.discard)

    def held(self, source: str, number: int) -> _HeldIssue | None:
        key = (source, number)
        item = self.entries.get(key)
        if item is not None:
            self.entries.move_to_end(key)
        return item

    def ensure(self, source: str, number: int) -> _HeldIssue:
        key = (source, number)
        item = self.entries.get(key)
        if item is None:
            item = _HeldIssue()
            self.entries[key] = item
            while len(self.entries) > MAX_KEPT_ISSUES:
                self.entries.popitem(last=False)
        else:
            self.entries.move_to_end(key)
        return item


_HELD_BY_COORDINATOR: WeakKeyDictionary[RefreshCoordinator, _IssueStateMap] = WeakKeyDictionary()


def _state_map(coordinator: RefreshCoordinator | None) -> _IssueStateMap | None:
    if coordinator is None:
        return None
    found = _HELD_BY_COORDINATOR.get(coordinator)
    if found is None:
        found = _IssueStateMap()
        _HELD_BY_COORDINATOR[coordinator] = found
    return found


@dataclass(frozen=True, slots=True)
class IssueView:
    number: int
    repository: ListedRepository | None
    coordinator: RefreshCoordinator | None
    refreshing: bool
    kept: _HeldIssue | None = None
    catalog_scanning: bool = False
    catalog_checked_at: str | None = None
    labels_running: bool = False


def issue_view(app: Any, number: int) -> IssueView:
    """Inspect in-memory state for issue *number* on the event loop."""

    repository = pull_list_route.served_repository(app)
    coordinator = refresh_coordinator(app)
    if repository is None:
        return IssueView(number=number, repository=None, coordinator=coordinator, refreshing=False)
    states = _state_map(coordinator)
    probe = list_probe(coordinator, repository.source) if coordinator is not None else None
    return IssueView(
        number=number,
        repository=repository,
        coordinator=coordinator,
        refreshing=bool(
            coordinator is not None
            and coordinator.running(issue_job_key(repository.source, number))
        ),
        kept=states.held(repository.source, number) if states is not None else None,
        catalog_scanning=bool(
            coordinator is not None
            and coordinator.running(issue_catalog_job_key(repository.source))
        ),
        catalog_checked_at=probe.issue_checked_at if probe is not None else None,
        labels_running=bool(
            coordinator is not None and coordinator.running(labels_job_key(repository.source))
        ),
    )


def _format_outcome(stamp: PullRefreshStamp | None) -> PullRefreshOutcome | None:
    if stamp is None:
        return None
    return PullRefreshOutcome(
        outcome=stamp.outcome,
        message=stamp.message,
        reset_at=stamp.reset_at,
        at=stamp.at,
    )


def issue_state(
    record: IssueRecord | RecordAbsence,
    *,
    now: datetime,
    refreshing: bool = False,
    freshness: IssueRecordFreshness | None = None,
) -> tuple[IssueStateKind, RecordAbsence | None]:
    if not isinstance(record, IssueRecord):
        return ("pending", None) if refreshing else ("absent", record)
    if freshness is not None and freshness.verdict != "unverified":
        return ("stale" if freshness.verdict == "changed" else "current"), None
    age = now - _parse_stamp(record.fetched_at)
    return ("current" if age <= timedelta(seconds=FRESHNESS_WINDOW_S) else "stale"), None


def _probed_at(
    view: IssueView,
    record: IssueRecord | RecordAbsence,
    *,
    now: datetime,
    freshness: IssueRecordFreshness | None,
) -> str | None:
    kept = view.kept
    if (
        kept is None
        or not isinstance(record, IssueRecord)
        or kept.fetched_at != record.fetched_at
        or not kept.probe_vouches(now)
        or kept.full_read_overdue(now)
        or (freshness is not None and freshness.verdict == "changed")
    ):
        return None
    return kept.probed_at


def issue_answer(
    view: IssueView,
) -> tuple[IssueEnvelope, IssueRecordFreshness | None, BlobStamp | None]:
    """Build one offline ``GET /api/plugin/github/issue`` envelope and matching blob stamp."""

    repository = view.repository
    if repository is None:
        return (
            IssueEnvelope(
                state="absent",
                reason="not_github",
                source=None,
                number=view.number,
                has_issues_enabled=True,
                fetched_at=None,
                verified_at=None,
                verified_by=None,
                changed=False,
                record_revision=None,
                fresh_for_s=FRESHNESS_WINDOW_S,
                probe_every_s=None,
                refreshing=False,
                last_refresh=None,
                record=None,
                repository_labels=[],
                labels_pending=False,
            ),
            None,
            None,
        )

    parsed = _parsed_issue_record(repository.home, repository.slug, view.number)
    if isinstance(parsed, _ParsedIssue):
        record: IssueRecord | RecordAbsence = parsed.record
        dumped: dict[str, Any] | None = parsed.dumped
        revision: str | None = parsed.revision
        record_stamp: BlobStamp | None = parsed.stamp
    else:
        record, dumped, revision, record_stamp = parsed, None, None, None

    now = issues.utc_now()
    cat_state, cat_row = issue_catalog_member(repository.home, repository.slug, view.number)
    if cat_state is not None:
        has_issues_enabled = cat_state.has_issues_enabled
    else:
        meta_enabled = cached_has_issues_enabled(
            repository.home, repository.slug, repository.source
        )
        has_issues_enabled = True if meta_enabled is None else meta_enabled
    freshness = (
        issue_record_freshness(
            record,
            cat_state,
            cat_row,
            now=now,
            scanning=view.catalog_scanning,
            checked_at=view.catalog_checked_at,
        )
        if isinstance(record, IssueRecord)
        else None
    )
    state, absence = issue_state(record, now=now, refreshing=view.refreshing, freshness=freshness)
    verified_at = freshness.verified_at if freshness is not None else None
    verified_by: VerifiedBy | None = freshness.verified_by if freshness is not None else None
    probed = _probed_at(view, record, now=now, freshness=freshness)
    if probed is not None:
        state = "current"
        if verified_at is None or probed > verified_at:
            verified_at, verified_by = probed, "probe"
    if (
        isinstance(record, IssueRecord)
        and not record.enriched
        and (view.kept is None or not view.kept.enrichment_held(revision, now))
    ):
        state = "stale"

    shown = dumped.get("issue") if isinstance(record, IssueRecord) and dumped is not None else None
    labels_raw: object = shown.get("labels") if isinstance(shown, dict) else None
    listed_labels: list[object] = labels_raw if isinstance(labels_raw, list) else []  # pyright: ignore[reportUnknownVariableType]
    lookup = labels_for(repository.home, repository.slug, repository.source, listed_labels)
    stamp = read_issue_refresh(repository.home, repository.slug, view.number)

    envelope = IssueEnvelope(
        state=state,
        reason=absence,
        source=repository.source,
        number=view.number,
        has_issues_enabled=has_issues_enabled,
        fetched_at=record.fetched_at if isinstance(record, IssueRecord) else None,
        verified_at=verified_at,
        verified_by=verified_by,
        changed=(freshness is not None and freshness.verdict == "changed")
        or (view.kept is not None and view.kept.probe_found_change),
        record_revision=revision,
        fresh_for_s=FRESHNESS_WINDOW_S,
        probe_every_s=ATTENDED_PROBE_S if isinstance(record, IssueRecord) else None,
        refreshing=view.refreshing,
        last_refresh=_format_outcome(stamp),
        record=dumped if isinstance(record, IssueRecord) else None,
        repository_labels=lookup.entries,
        labels_pending=view.labels_running and bool(lookup.missing),
    )

    if isinstance(parsed, _ParsedIssue):
        timing = read_issue_refresh_timing(
            repository.home, repository.slug, parsed.record, observation=parsed.observation
        )
        if timing is not None:
            envelope["refresh_timing"] = timing.wire()
    elif cat_row is None:
        # Redirect to /pull/<n> when a prior REST issue read saw a pull_request payload or
        # the number is already cached in the local PR catalog.
        if stamp is not None and stamp.outcome == "is_pull_request":
            envelope["is_pull_request"] = True
            envelope["redirect_to"] = f"/pull/{view.number}"
        else:
            _, pull_row = catalog_member(repository.home, repository.slug, view.number)
            if pull_row is not None:
                envelope["is_pull_request"] = True
                envelope["redirect_to"] = f"/pull/{view.number}"

    return envelope, freshness, record_stamp


def issue_envelope_etag(envelope: IssueEnvelope, stamp: BlobStamp | None) -> str:
    fields: dict[str, Any] = {
        name: value
        for name, value in envelope.items()
        if name not in {"record", "verified_at", "verified_by"}
    }
    fields["record_stamp"] = list(stamp) if stamp is not None else None
    digest = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    return build_scoped_etag(f"issue-{digest[:32]}")


def issue_verified_header(envelope: IssueEnvelope, *, scanning: bool = False) -> dict[str, str]:
    by, at = envelope["verified_by"], envelope["verified_at"]
    if by is None or at is None:
        return {}
    flag = " scanning" if scanning and by == "catalog" else ""
    return {VERIFIED_HEADER: f"{by} {at}{flag}"}


def requested_issue_number(params: Mapping[str, str]) -> int:
    number = parse_pull_number(params.get("number", ""))
    if number is None:
        raise IssueRequestError(ISSUE_NUMBER_REQUIRED)
    return number


@dataclass(frozen=True, slots=True)
class IssueRefreshRequest:
    number: int
    retry: bool = False
    held: str | None = None


def issue_refresh_request(body: Mapping[str, object]) -> IssueRefreshRequest:
    if set(body) - _REFRESH_FIELDS:
        raise IssueRequestError('an issue refresh request names only "number", "retry", and "held"')
    number = body.get("number")
    if (
        not isinstance(number, int)
        or isinstance(number, bool)
        or not 1 <= number <= MAX_PULL_REQUEST_NUMBER
    ):
        raise IssueRequestError(ISSUE_NUMBER_REQUIRED)
    retry = body.get("retry", False)
    if not isinstance(retry, bool):
        raise IssueRequestError('"retry" is true or false')
    held: str | None = None
    if "held" in body:
        raw_held = body["held"]
        if not isinstance(raw_held, str) or len(raw_held) != 64 or not is_full_revision(raw_held):
            raise IssueRequestError('"held" is a record revision')
        held = raw_held
    return IssueRefreshRequest(number=number, retry=retry, held=held)


def refresh_answer_issue(envelope: IssueEnvelope, held: str | None) -> dict[str, Any]:
    answer: dict[str, Any] = dict(envelope)
    if held is not None and envelope["record"] is not None and envelope["record_revision"] == held:
        del answer["record"]
        answer["record_held"] = True
    return answer


def _attempt_held(stamp: PullRefreshStamp | None, now: datetime) -> bool:
    if stamp is None:
        return False
    if rate_limit_holds(stamp, now=now):
        return True
    if gh_budget.network_error_recovered(stamp.outcome, stamp.at):
        return False
    return stamp.outcome != "succeeded" and now - _parse_stamp(stamp.at) <= timedelta(
        seconds=FRESHNESS_WINDOW_S
    )


async def _run_probe(
    repository: ListedRepository,
    record: IssueRecord,
    kept: _HeldIssue,
) -> None:
    if is_manual_offline():
        return
    probed: issues.IssueProbe | None = None
    try:
        probed = await issues.probe_issue(repository, record, seen=kept.seen)
    except PullDataError as exc:
        log.debug("probing issue #%s failed: %s", record.number, exc)
    except Exception:
        log.exception("probing issue #%s failed", record.number)
    finally:
        done_at = issues.utc_now()
        kept.probed_mono = done_at
    if probed is None:
        return
    if probed.seen is not None:
        kept.seen = probed.seen
    if probed.outcome == "changed":
        kept.probe_found_change = True
    elif probed.outcome in ("unchanged", "behind"):
        kept.probe_found_change = False
        kept.probed_at = utc_stamp(done_at)


def start_issue_job(
    coordinator: RefreshCoordinator,
    repository: ListedRepository,
    number: int,
    *,
    background: bool = False,
) -> StartedOrJoined:
    """Start or join the single-flight refresh job for issue *number*."""

    key = issue_job_key(repository.source, number)

    async def job() -> None:
        try:
            with (
                event_log.span(
                    "job",
                    "github.issue.refresh",
                    attrs={"source": repository.source, "number": number},
                ),
                gh_lanes.serving("prefetch" if background else "visible"),
            ):
                written = await issues.refresh_issue(repository, number)
            if not background:
                states = _state_map(coordinator)
                if states is not None:
                    kept = states.ensure(repository.source, number)
                    if written.enriched:
                        kept.note_enrichment_tried(None, issues.utc_now())
                    else:
                        written_rev = issue_record_revision(written.model_dump(mode="json"))
                        kept.note_enrichment_tried(written_rev, issues.utc_now())
        except PullDataError as exc:
            log.debug("issue #%s refresh failed: %s (%s)", number, exc, exc.state)

    return coordinator.start(key, job, network=not background)


async def start_issue_refresh(view: IssueView, ask: IssueRefreshRequest) -> IssueRefreshStart:
    """Start or join one issue refresh, or return ``not_cached`` / ``not_due``."""

    repository, coordinator = view.repository, view.coordinator
    if repository is None or coordinator is None:
        return "not_due"
    key = issue_job_key(repository.source, ask.number)
    if coordinator.running(key):
        return "joined"
    if ask.retry:
        if is_manual_offline():
            return "not_due"
        return start_issue_job(coordinator, repository, ask.number)
    if gh_budget.connectivity_would_defer():
        return "not_due"

    record, _, revision = await asyncio.to_thread(
        cached_issue_record, repository.home, repository.slug, ask.number
    )
    if not isinstance(record, IssueRecord):
        return "not_cached"

    now = issues.utc_now()
    stamp = await asyncio.to_thread(
        read_issue_refresh, repository.home, repository.slug, ask.number
    )
    if _attempt_held(stamp, now):
        return "not_due"

    cat_state, cat_row = await asyncio.to_thread(
        issue_catalog_member, repository.home, repository.slug, ask.number
    )
    freshness = issue_record_freshness(
        record,
        cat_state,
        cat_row,
        now=now,
        scanning=view.catalog_scanning,
        checked_at=view.catalog_checked_at,
    )
    states = _state_map(coordinator)
    kept = states.ensure(repository.source, ask.number) if states is not None else _HeldIssue()
    kept.saw_record(record.fetched_at)

    if freshness.verdict == "changed" or kept.probe_found_change:
        if not gh_budget.admission(("core",), now=now).admitted:
            return "not_due"
        return start_issue_job(coordinator, repository, ask.number)

    if (
        not record.enriched
        and not kept.enrichment_held(revision, now)
        and gh_budget.admission(("core", "graphql"), now=now).admitted
    ):
        kept.note_enrichment_tried(revision, now)
        return start_issue_job(coordinator, repository, ask.number)

    if kept.full_read_overdue(now) and freshness.verdict != "current":
        if not gh_budget.admission(("core",), now=now).admitted:
            return "not_due"
        return start_issue_job(coordinator, repository, ask.number)

    # Attended free conditional REST probe when probe floor has elapsed.
    if not coordinator.closed and (
        kept.probed_mono is None or now - kept.probed_mono >= timedelta(seconds=PROBE_FLOOR_S)
    ):
        if kept.probing is None or kept.probing.done():
            if not may_probe(key, now, turn_s=PROBE_TURN_S):
                return "not_due"
            probe_key = issue_probe_key(repository.source, ask.number)
            work = partial(_run_probe, repository, record, kept)
            coordinator.start(probe_key, work, network=False)
            task: asyncio.Future[None] | None = coordinator.job(probe_key)
            if task is None:
                return "not_due"
            track_probe(task)
            if states is not None:
                states.track(task)
            kept.probing = task
        try:
            await asyncio.wait_for(asyncio.shield(kept.probing), timeout=PROBE_WAIT_S)
        except TimeoutError:
            return "not_due"
        except asyncio.CancelledError:
            waiter = asyncio.current_task()
            if not kept.probing.cancelled() or (waiter is not None and waiter.cancelling()):
                raise
            return "not_due"
        if (
            kept.probe_found_change
            and gh_budget.admission(("core",), now=issues.utc_now()).admitted
        ):
            return start_issue_job(coordinator, repository, ask.number)

    return "not_due"


def issue_status_route(number: int) -> str:
    return f"{ISSUE_ROUTE}?number={number}"


__all__ = [
    "ISSUE_NUMBER_REQUIRED",
    "ISSUE_ROUTE",
    "IssueAbsence",
    "IssueEnvelope",
    "IssueRefreshRequest",
    "IssueRefreshStart",
    "IssueRequestError",
    "IssueStateKind",
    "IssueView",
    "cached_issue_record",
    "issue_answer",
    "issue_envelope_etag",
    "issue_job_key",
    "issue_probe_key",
    "issue_refresh_request",
    "issue_state",
    "issue_status_route",
    "issue_verified_header",
    "issue_view",
    "refresh_answer_issue",
    "requested_issue_number",
    "start_issue_job",
    "start_issue_refresh",
]
