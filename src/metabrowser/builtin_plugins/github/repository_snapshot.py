"""What the optional repository-wide snapshots share: the native stacks and the label set.

:mod:`.pull_stacks` and :mod:`.pull_labels` each keep one bounded snapshot of a paged REST
list of the repository as a Tier 2 :class:`~metabrowser.cache.provider_blobs.ProviderBlobStore`
blob indexed by ``blob_meta`` in ``catalog.sqlite3``, read lock-free and published whole
through Model 3 (Write-Ahead Blob, Pointer-Last) with SQLite WAL ``BEGIN IMMEDIATE`` CAS
and zero source-alias lock contention. Each keeps its models and its page loop. This
module holds what they do alike:

- the outcome a refused cache write still remembers in this process (:class:`Unwritten`);
- the age of a refresh (:func:`remaining_freshness`);
- GitHub's rate-limit hold, which the catalog's outcome imposes on them and they read but
  never write (:func:`rate_hold`, :func:`check_hold`);
- what an ask for a snapshot gets now, and the hold its envelope reports when the ask
  would be refused (:func:`snapshot_verdict`, :class:`RefreshHold`);
- the publish step, which checks the source and refuses a superseded writer
  (:func:`publish_revision`);
- the outcome a failed refresh records, keeping the preceding snapshot
  (:func:`failure_stamp`, :func:`record_failure`).
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from collections import OrderedDict
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Final, Literal, Protocol, TypedDict

from pydantic import ValidationError

from metabrowser.builtin_plugins.github import gh_budget, pull_list
from metabrowser.builtin_plugins.github.gh import GhError
from metabrowser.builtin_plugins.github.gh_lists import (
    PullDataError,
    UnreadableItemError,
    cache_failure_reason,
    cache_unwritable,
    newer_cache,
    refresh_outcome_for_error,
    unknown_cache,
    utc_stamp,
)
from metabrowser.builtin_plugins.github.pull_catalog import (
    NewerCatalogError,
    UnknownCatalogError,
    catalog_blob_store,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    MAX_REFRESH_MESSAGE_CHARS,
    PullRefreshStamp,
)
from metabrowser.cache.atomic import RecordError, read_record
from metabrowser.cache.layout import FutureLayoutFormatError, LayoutError, read_layout
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import source_record
from metabrowser.cache.provider_blobs import BlobMeta
from metabrowser.cache.records import REPOSITORY_SOURCE_CONTRACT_ID, RepositorySource
from metabrowser.home import PrivateStorageError

log = logging.getLogger(__name__)

# The cache's refusals, which a failed refresh records as ``cache_unwritable``
# (or ``newer_cache`` / ``unknown_cache`` for catalog version refusals).
_CACHE_ERRORS: Final = (
    RecordError,
    PrivateStorageError,
    OSError,
    LayoutError,
    FutureLayoutFormatError,
    sqlite3.Error,
    NewerCatalogError,
    UnknownCatalogError,
)
# Every failure a snapshot's refresh records as its outcome; anything else is a
# programming error, which the refresh coordinator logs.
FAILURES: Final = (
    GhError,
    PullDataError,
    *_CACHE_ERRORS,
    ValueError,
    KeyError,
    TypeError,
    UnreadableItemError,
)


class SnapshotCache(Protocol):
    """A snapshot's cache payload as its module models it: one revision and its last outcome."""

    @property
    def revision(self) -> str: ...

    @property
    def last_refresh(self) -> PullRefreshStamp: ...

    def model_dump_json(self) -> str: ...


class Unwritten:
    """The outcome of a refresh whose cache write was refused, by home and source.

    A refused write must still back off in this process. Nothing else is kept: no path, no
    provider output, and only a bounded working set.
    """

    def __init__(self, limit: int = 64) -> None:
        self._held: OrderedDict[tuple[str, str], PullRefreshStamp] = OrderedDict()
        self._limit = limit

    def last_refresh(
        self, home: Path, source: str, durable: PullRefreshStamp | None
    ) -> PullRefreshStamp | None:
        """The later of *durable*, the cached outcome, and one this process could not write."""

        transient = self._held.get((str(home), source))
        if transient is not None and (durable is None or transient.at >= durable.at):
            return transient
        return durable

    def remember(self, repository: ListedRepository, stamp: PullRefreshStamp) -> None:
        """Keep *stamp*, unless a rate limit it would replace still holds."""

        key = (str(repository.home), repository.source)
        held = self._held.get(key)
        if held is None or not pull_list.rate_limit_holds(held, now=pull_list.utc_now()):
            self._held[key] = stamp
        self._held.move_to_end(key)
        while len(self._held) > self._limit:
            self._held.popitem(last=False)

    def written(self, repository: ListedRepository) -> None:
        """The cache now holds the outcome; forget the one this process kept."""

        self._held.pop((str(repository.home), repository.source), None)

    def clear_home(self, home: str) -> None:
        """Forget outcomes remembered for cache root *home* (e.g. on ``clear_pulls``)."""

        for key in [k for k in self._held if k[0] == home]:
            self._held.pop(key, None)

    def clear(self) -> None:
        self._held.clear()


def remaining_freshness(stamp: PullRefreshStamp | None, freshness_s: float) -> float:
    """Seconds until a refresh that ended at *stamp* is *freshness_s* old; none, ``0``."""

    if stamp is None:
        return 0.0
    age = (pull_list.utc_now() - pull_list.parse_stamp(stamp.at)).total_seconds()
    return max(0.0, min(freshness_s, freshness_s - age))


def rate_hold(
    repository: ListedRepository, own: PullRefreshStamp | None
) -> PullRefreshStamp | None:
    """The stamp whose GitHub rate limit still holds: the snapshot's *own*, or the catalog's.

    The core catalog's provider refusal also holds optional enrichment. A snapshot reads
    that hold but never writes or clears the catalog's outcome. Blocking and bounded.
    """

    now = pull_list.utc_now()
    candidates = (own, pull_list.read_list_refresh(repository.home, repository.slug, "all"))
    return next((stamp for stamp in candidates if pull_list.rate_limit_holds(stamp, now=now)), None)


# Why an automatic ask for a snapshot would be refused now: GitHub's rate limit (a refusal
# this process or the catalog recorded), the budget floor of a resource it spends, this
# process's own hourly ceiling, or a failed refresh still inside its freshness window.
type HoldReason = Literal["rate_limit", "budget_floor", "self_ceiling", "backoff"]
HOLD_REASONS: Final[dict[gh_budget.AdmissionReason, HoldReason]] = {
    "rate_hold": "rate_limit",
    "below_floor": "budget_floor",
    "self_ceiling": "self_ceiling",
}


class RefreshHold(TypedDict):
    """The ``hold`` of the repository metadata, activity, releases, and contributors envelopes.

    ``None`` while their job runs or when an ask would start one or find nothing due;
    otherwise why the ask would be refused, and ``retry_at``, the UTC stamp at which it is
    next due, or ``None`` when no time is known (``self_ceiling``). Each snapshot's
    ``refresh_wanted`` derives from the same :func:`snapshot_verdict`, so the refusal and
    this explanation cannot disagree.
    """

    reason: HoldReason
    retry_at: str | None


# What an ask gets now: a refresh starts (``due``), nothing is due (``not_due``), or it is
# refused for the hold's reason.
type RefreshVerdict = Literal["due", "not_due"] | RefreshHold


def snapshot_verdict(
    *,
    held: PullRefreshStamp | None,
    retry: bool,
    stamp: PullRefreshStamp | None,
    fresh_for_s: float,
    resources: Iterable[str],
    speculative: bool = False,
) -> RefreshVerdict:
    """What an ask for a snapshot gets now. Never calls ``gh``; reads only this process.

    *held* is the rate-limit stamp that still holds (:func:`rate_hold`), which even a
    reader's own *retry* waits for. Otherwise *retry* is due; a refresh that ended at
    *stamp* within *fresh_for_s* is not due when it succeeded and backs off when it
    failed; and past that window :func:`.gh_budget.admission` decides.
    """

    if held is not None:
        return RefreshHold(reason="rate_limit", retry_at=held.reset_at)
    if gh_budget.connectivity_would_defer(retry=retry):
        return "not_due"
    if retry:
        return "due"
    if (
        stamp is not None
        and not gh_budget.network_error_recovered(stamp.outcome, stamp.at)
        and remaining_freshness(stamp, fresh_for_s) > 0
    ):
        if stamp.outcome == "succeeded":
            return "not_due"
        lifts = pull_list.parse_stamp(stamp.at) + timedelta(seconds=fresh_for_s)
        return RefreshHold(reason="backoff", retry_at=utc_stamp(lifts))
    verdict = gh_budget.admission(resources, now=pull_list.utc_now(), speculative=speculative)
    if verdict.admitted or verdict.reason is None:
        return "due"
    return RefreshHold(reason=HOLD_REASONS[verdict.reason], retry_at=verdict.until)


def verdict_hold(verdict: RefreshVerdict) -> RefreshHold | None:
    """The hold *verdict* names, or ``None`` when it starts a refresh or finds none due."""

    return None if isinstance(verdict, str) else verdict


def budget_signature(resources: Iterable[str], now: datetime) -> tuple[str | None, str | None]:
    """The budget's part of a ``hold``, for a memo that keys on its stamps already."""

    verdict = gh_budget.admission(resources, now=now)
    return verdict.reason, verdict.until


async def check_hold(held: Callable[[], PullRefreshStamp | None]) -> None:
    """Raise GitHub's rate limit when *held*, run off the event loop, names a hold."""

    stamp = await asyncio.to_thread(held)
    if stamp is not None:
        raise GhError(
            "GitHub's API rate limit is exhausted", state="rate_limited", reset_at=stamp.reset_at
        )


def source_matches(repository: ListedRepository) -> None:
    """Refuse, with ``ValueError``, a cache whose source record names another repository."""

    layout = read_layout(repository.home, shared="refuse")
    if layout is None:
        raise ValueError("no cache layout")
    source = read_record(
        repository.home,
        source_record(repository.slug, "source.yml"),
        REPOSITORY_SOURCE_CONTRACT_ID,
        shared="refuse",
    )
    if not isinstance(source, RepositorySource) or source.clone_url != repository.source:
        raise ValueError("source identity changed")


def _meta_last_refresh(meta: BlobMeta | None) -> PullRefreshStamp | None:
    if meta is None:
        return None
    try:
        parsed = json.loads(meta.meta_json)
    except ValueError:
        return None
    if not isinstance(parsed, dict) or "last_refresh" not in parsed:
        return None
    from metabrowser.builtin_plugins.github.pull_record import normalize_persisted_stamp_outcome

    try:
        return PullRefreshStamp.model_validate(
            normalize_persisted_stamp_outcome(parsed["last_refresh"])
        )
    except ValidationError:
        return None


def publish_revision[Cache: SnapshotCache](
    repository: ListedRepository,
    previous: Cache | None,
    stamp: PullRefreshStamp,
    *,
    read: Callable[[], Cache | None],
    compose: Callable[[Cache | None], Cache],
    blob_kind: str,
    entity_key: str,
    max_bytes: int,
    unwritten: Unwritten,
    too_large: str,
) -> bool:
    """Publish one whole revision through Model 3 :class:`ProviderBlobStore`; reject superseded writers.

    The source must be *repository*'s before staging and inside Step 2's SQLite WAL
    ``BEGIN IMMEDIATE`` transaction. *read* is the cached revision now; one other than
    *previous* means another writer published since this one read, and this one is refused.
    A success never replaces a rate limit that still holds. *compose* builds the new
    revision from the current one, which keeps its snapshot when a failure supplies none.
    Async callers use ``run_lock_section``, so a cancelled waiter cannot write later.
    """

    source_matches(repository)
    store = catalog_blob_store(repository.home, repository.slug, source_label=repository.source)
    pre_meta = store.read_meta(blob_kind, entity_key)
    current = read()
    if (current.revision if current else None) != (previous.revision if previous else None):
        return False
    held = unwritten.last_refresh(
        repository.home, repository.source, current.last_refresh if current else None
    )
    if (
        pull_list.rate_limit_holds(held, now=pull_list.utc_now())
        and stamp.outcome != "rate_limited"
    ):
        return False
    composed = compose(current)
    data = composed.model_dump_json().encode("utf-8")
    if len(data) > max_bytes:
        raise ValueError(too_large)

    pre_key = (pre_meta.revision, pre_meta.blob_sha256) if pre_meta is not None else None
    meta_json = json.dumps(
        {"last_refresh": composed.last_refresh.model_dump(mode="json")},
        separators=(",", ":"),
    )

    def precondition(_db: sqlite3.Connection, live_meta: BlobMeta | None) -> bool:
        source_matches(repository)
        live_key = (live_meta.revision, live_meta.blob_sha256) if live_meta is not None else None
        if live_key != pre_key:
            return False
        durable_refresh = _meta_last_refresh(live_meta) or (
            current.last_refresh if current is not None else None
        )
        live_held = unwritten.last_refresh(repository.home, repository.source, durable_refresh)
        return not (
            pull_list.rate_limit_holds(live_held, now=pull_list.utc_now())
            and stamp.outcome != "rate_limited"
        )

    committed, _ = store.put(
        blob_kind,
        entity_key,
        data,
        revision=composed.revision,
        reader=composed.last_refresh.reader or "",
        observed_at=composed.last_refresh.at,
        meta_json=meta_json,
        precondition=precondition,
    )
    if committed:
        unwritten.written(repository)
    return committed


def _own_failure_stamp(
    exc: GhError | PullDataError, *, at: str, reader: str | None
) -> PullRefreshStamp:
    """The stamp of a failure Metabrowser raised: its state, and its own message, which
    names no path and repeats no output of GitHub's (:class:`.GhError`)."""

    return PullRefreshStamp(
        outcome=refresh_outcome_for_error(exc),
        message=str(exc)[:MAX_REFRESH_MESSAGE_CHARS],
        reset_at=exc.reset_at,
        at=at,
        reader=reader,
    )


def failure_stamp(
    exc: BaseException,
    repository: ListedRepository,
    *,
    reader: str | None,
    subject: str,
    unavailable: str,
) -> PullRefreshStamp:
    """The outcome a refresh records for *exc*, one of :data:`FAILURES`.

    *subject* names the snapshot in a cache refusal, and *unavailable* is what an
    unreadable answer says; neither names a path or repeats GitHub's output.
    """

    at = utc_stamp(pull_list.utc_now())
    if isinstance(exc, (GhError, PullDataError)):
        return _own_failure_stamp(exc, at=at, reader=reader)
    if isinstance(exc, NewerCatalogError):
        return _own_failure_stamp(
            newer_cache(subject, str(exc), source=repository.source, checkout=repository.checkout),
            at=at,
            reader=reader,
        )
    if isinstance(exc, UnknownCatalogError):
        return _own_failure_stamp(
            unknown_cache(
                subject, str(exc), source=repository.source, checkout=repository.checkout
            ),
            at=at,
            reader=reader,
        )
    if isinstance(exc, _CACHE_ERRORS):
        log.debug("%s: the cache refused a write: %s", subject, exc)
        # Clearing the plugin's cache mends what it holds, not the home's layout or records.
        message = (
            str(
                cache_unwritable(
                    subject, exc, source=repository.source, checkout=repository.checkout
                )
            )
            if isinstance(exc, (PrivateStorageError, OSError, sqlite3.Error))
            else f"{subject} could not be cached: {cache_failure_reason(exc)}"
        )
        return PullRefreshStamp(
            outcome="cache_unwritable",
            message=message[:MAX_REFRESH_MESSAGE_CHARS],
            at=at,
            reader=reader,
        )
    log.debug("%s was unreadable: %s", subject, exc)
    return PullRefreshStamp(outcome="unreadable", message=unavailable, at=at, reader=reader)


async def record_failure(
    write: Callable[[], bool],
    repository: ListedRepository,
    stamp: PullRefreshStamp,
    unwritten: Unwritten,
) -> None:
    """Publish a failure's *stamp* with *write*, keeping the snapshot; refused, remember it."""

    try:
        await run_lock_section(write)
    except (*_CACHE_ERRORS, ValueError):
        unwritten.remember(repository, stamp)


__all__ = [
    "FAILURES",
    "SnapshotCache",
    "Unwritten",
    "check_hold",
    "failure_stamp",
    "publish_revision",
    "rate_hold",
    "record_failure",
    "remaining_freshness",
    "source_matches",
]
