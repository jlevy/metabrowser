"""Catalog-admitted core batches, backed by durable lightweight private entries.

``POST pull-cores-prepare`` takes a window identity and a batch of at most
``MAX_CATALOG_MEMBERS`` numbers, admitted against the exact catalog generation, and answers
one of the ``Preparation`` outcomes. A ready answer lists ``ready_numbers`` and
``skipped_numbers``, a partial one adds ``retry_numbers`` and ``retry_at``, and the lists
account for every member requested. A source runs one core job at a time: a ``visible``
batch preempts a ``background`` one that reads none of the members it still needs,
revoking its window, cancelling its job, and waiting for it to unwind. A failed batch holds
later ones with the same outcome until another attempt is eligible, and
``repo_ops('cores_refresh')`` keeps provider holds across restarts. A refresh asked to wait for a
core (``"wait_core": true``) waits at most ``CORE_WAIT_TIMEOUT_S``, and ``GET pull`` asked
to wait for that preview's completion (``wait_full_after``) at most ``FULL_WAIT_TIMEOUT_S``,
both in :mod:`.served_pull`, holding no network slot and starting nothing.
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
import time
from contextlib import nullcontext, suppress
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal

from metabrowser.builtin_plugins.github import gh_budget, gh_lanes, pull_prefetch, pulls
from metabrowser.builtin_plugins.github.gh import GhError, gh_graphql
from metabrowser.builtin_plugins.github.gh_lists import (
    READ_FAILURES,
    as_dict,
    asked_repository,
    refresh_outcome_for_error,
)
from metabrowser.builtin_plugins.github.pull_catalog import (
    MAX_CATALOG_MEMBERS,
    CatalogMember,
    CatalogState,
    NewerCatalogError,
    UnknownCatalogError,
    catalog_members,
    catalog_read_v5,
    read_catalog,
    select_catalog_members,
)
from metabrowser.builtin_plugins.github.pull_core_cache import (
    PULL_CORE_BLOB_KIND,
    read_cached_core,
    read_core_failure,
    write_cached_cores,
    write_core_failure,
)
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    parse_stamp,
    rate_limit_holds,
    read_list_refresh,
)
from metabrowser.builtin_plugins.github.pull_list_route import catalog_job_key
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    PullRecord,
    PullRefreshStamp,
    read_pull_record,
)
from metabrowser.builtin_plugins.github.served_pull import PullCorePreview, make_core_preview
from metabrowser.cache.locks import run_lock_section
from metabrowser.cache.paths import (
    MAX_PULL_REQUEST_NUMBER,
    PULL_LIST_NAMES,
    PullListName,
)
from metabrowser.cache.provider_blobs import BlobMeta, select_blob_metas
from metabrowser.home import PrivateStorageError
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S, RefreshCoordinator

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from metabrowser.builtin_plugins.github.served_pull import ServedPulls
    from metabrowser.cache.acquire import PublishedSource

_TOKEN = re.compile(r"[a-zA-Z0-9_-]{1,64}")
# Do not evict a live entry: token churn across many rows could then spend it again.
_MAX_CORE_ATTEMPTS: Final = 256
type CoreAttempt = tuple[str, str, str, str, int, CatalogMember]
type Preparation = Literal[
    "started", "joined", "ready", "released", "not_owner", "busy", "failed", "held", "partial"
]
# Whose batch it is: the rows a reader is looking at, or the panel's walk through the rest,
# two of the lanes every gh call records (:mod:`.gh_lanes`), which its job serves.
# A visible batch preempts a background one reading other rows (`request_preparation`).
type CoreLane = Literal["visible", "background"]
CORE_LANES: Final[tuple[CoreLane, ...]] = ("visible", "background")


@dataclass(frozen=True, slots=True)
class CoreRequest:
    state: PullListName
    owner: str
    generation: str
    numbers: tuple[int, ...]
    lane: CoreLane = "background"

    def owns(self, other: CoreRequest) -> bool:
        return (self.state, self.owner, self.generation) == (
            other.state,
            other.owner,
            other.generation,
        )


def core_request(body: Mapping[str, object]) -> CoreRequest:
    state = body.get("state")
    window = body.get("window")
    numbers = body.get("numbers")
    lane = body.get("lane", "background")
    if set(body) - {"lane"} != {"state", "window", "numbers"} or state not in PULL_LIST_NAMES:
        raise ValueError('expected "state", "window", "numbers", and an optional "lane"')
    if lane not in CORE_LANES:
        raise ValueError('"lane" is "visible" or "background"')
    if not isinstance(window, dict) or set(window) != {"id", "generation"}:
        raise ValueError('"window" requires "id" and "generation"')
    owner, generation = window["id"], window["generation"]
    if (
        not isinstance(owner, str)
        or _TOKEN.fullmatch(owner) is None
        or not isinstance(generation, str)
        or not 1 <= len(generation) <= 96
    ):
        raise ValueError("invalid preparation window")
    if (
        not isinstance(numbers, list)
        or len(numbers) > MAX_CATALOG_MEMBERS
        or any(type(n) is not int or not 1 <= n <= MAX_PULL_REQUEST_NUMBER for n in numbers)
        or len(set(numbers)) != len(numbers)
    ):
        raise ValueError("expected at most eight distinct pull request numbers")
    return CoreRequest(state, owner, generation, tuple(numbers), lane)


def _batch_query(count: int) -> str:
    # Only the count changes the fixed selection. Numbers travel as typed variables.
    variables = ",".join(f"$n{i}:Int!" for i in range(count))
    aliases = "\n".join(
        f"    p{i}:pullRequest(number:$n{i}) {{{pulls._CORE_FIELDS}\n    }}" for i in range(count)
    )
    return (
        f"query VisiblePullCores($owner:String!,$name:String!,{variables}) {{\n"
        "  viewer { login }\n"
        "  rateLimit { cost }\n"
        "  repository(owner:$owner,name:$name) {\n"
        "    id nameWithOwner\n"
        f"{aliases}\n  }}\n}}"
    )


@dataclass(frozen=True, slots=True)
class CoreAdmission:
    """The catalog proof shared by ready and adopted display observations."""

    publication: PublishedSource | ListedRepository
    source: str
    state: PullListName
    epoch: str
    reader: str
    repository_id: str
    members: tuple[tuple[int, CatalogMember], ...]

    def matching_members(
        self, number: int | None = None
    ) -> tuple[CatalogState | None, tuple[int, ...]]:
        """Recheck each requested member in the same catalog, even if pagination shifted."""
        expected = {
            member_number: member
            for member_number, member in self.members
            if number is None or member_number == number
        }
        if not expected:
            return None, ()
        now, members = catalog_members(
            self.publication.home, self.publication.slug, self.state, tuple(expected)
        )
        if now is None or not self.matches_identity(now):
            return None, ()
        return now, tuple(n for n, member in expected.items() if members.get(n) == member)

    def matches_identity(self, catalog: CatalogState) -> bool:
        return (
            catalog.source == self.source
            and catalog.reader == self.reader
            and catalog.repository_id == self.repository_id
            and catalog.epoch == self.epoch
        )

    def catalog_matches(self, number: int) -> bool:
        _, matched = self.matching_members(number)
        return bool(matched)


@dataclass(frozen=True, slots=True)
class PreparedCore:
    preview: PullCorePreview


@dataclass(eq=False, slots=True)
class CoreWindow:
    ask: CoreRequest
    coordinator: RefreshCoordinator
    key: str
    publication: PublishedSource | ListedRepository
    source: str
    admission: CoreAdmission | None = None
    previews: dict[int, PreparedCore] | None = None
    checking_replacement: bool = False
    failure: PullRefreshStamp | None = None
    # The members its job asks GitHub for, set before its read and kept while it
    # publishes them; empty until the job has chosen them.
    reading: tuple[int, ...] = ()

    def prepared(self, number: int) -> PreparedCore | None:
        return self.previews.get(number) if self.previews is not None else None

    def preview(self, number: int) -> PullCorePreview | None:
        entry = self.prepared(number)
        return entry.preview if entry is not None else None

    def catalog_matches(self, number: int) -> bool:
        return self.admission is not None and self.admission.catalog_matches(number)

    def availability(self) -> tuple[str | None, tuple[int, ...]]:
        proof = self.admission
        if proof is None:
            return None, ()
        catalog, matched = proof.matching_members()
        if catalog is None or not matched:
            return None, ()
        numbers = tuple(number for number in matched if _record_missing(self, number))
        return catalog.generation(self.ask.state), numbers

    def cancel(self) -> asyncio.Task[None] | None:
        return self.coordinator.cancel(self.key)


def _record_missing(window: CoreWindow, number: int) -> bool:
    return _record_path_missing(window.publication.home, window.publication.slug, number)


def _record_path_missing(
    home: Path, slug: str, number: int, *, initial_meta: BlobMeta | None = None
) -> bool:
    """Only a readable full record supplies coverage; invalid entries need a core."""
    return not isinstance(
        read_pull_record(home, slug, number, shared="refuse", initial_meta=initial_meta),
        PullRecord,
    )


def _eligible(window: CoreWindow) -> tuple[CatalogState | None, dict[int, CatalogMember]]:
    home, slug, source = window.publication.home, window.publication.slug, window.source
    ask = window.ask
    catalog, members = catalog_members(home, slug, ask.state, ask.numbers)
    stamp = read_list_refresh(home, slug, "all")
    now = pulls.utc_now()
    if (
        catalog is None
        or catalog.source != source
        or catalog.generation(ask.state) != ask.generation
        or members.keys() != set(ask.numbers)
        or gh_budget.read_persisted_rate_hold(home, slug, now=now) is not None
        or (
            stamp is not None
            and stamp.reader in {None, catalog.reader}
            and rate_limit_holds(stamp, now=now)
        )
    ):
        return None, {}
    return catalog, {n: members[n] for n in ask.numbers if _record_missing(window, n)}


def cached_batch(
    pulls_set: ServedPulls, ask: CoreRequest
) -> tuple[tuple[int, ...], tuple[int, ...]] | None:
    """Classify an exact catalog batch using local files only, before provider admission.

    Checkpoint, members, and ``blob_meta`` rows for both full records and cores are read
    in one SQLite snapshot so the catalog is opened once per batch regardless of size.
    """
    keys = tuple(str(number) for number in ask.numbers)

    def query(
        db: sqlite3.Connection,
    ) -> tuple[
        CatalogState | None, dict[int, CatalogMember], dict[str, BlobMeta], dict[str, BlobMeta]
    ]:
        catalog, members = select_catalog_members(db, ask.state, ask.numbers)
        if catalog is None:
            return None, {}, {}, {}
        return (
            catalog,
            members,
            select_blob_metas(db, PULL_RECORD_BLOB_KIND, keys),
            select_blob_metas(db, PULL_CORE_BLOB_KIND, keys),
        )

    try:
        catalog, members, record_metas, core_metas = catalog_read_v5(
            pulls_set.home,
            pulls_set.slug,
            query,
            default=(None, {}, {}, {}),
        )
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None
    if (
        catalog is None
        or catalog.source != pulls_set.source
        or catalog.generation(ask.state) != ask.generation
        or (pulls_set.observed_reader is not None and catalog.reader != pulls_set.observed_reader)
        or members.keys() != set(ask.numbers)
    ):
        return None
    ready: list[int] = []
    skipped: list[int] = []
    for number in ask.numbers:
        key = str(number)
        record_meta = record_metas.get(key)
        if record_meta is not None and not _record_path_missing(
            pulls_set.home, pulls_set.slug, number, initial_meta=record_meta
        ):
            skipped.append(number)
            continue
        core_meta = core_metas.get(key)
        if core_meta is not None and (
            read_cached_core(
                pulls_set.home,
                pulls_set.slug,
                number,
                fresh_only=True,
                snapshot=(catalog, members),
                initial_meta=core_meta,
            )
            is not None
        ):
            ready.append(number)
    return tuple(ready), tuple(skipped)


def _cached_previews(
    window: CoreWindow, members: dict[int, CatalogMember]
) -> dict[int, PreparedCore]:
    return {
        number: PreparedCore(preview)
        for number in members
        if (
            preview := read_cached_core(
                window.publication.home, window.publication.slug, number, fresh_only=True
            )
        )
        is not None
    }


def failure_held(pulls_set: ServedPulls) -> bool:
    """Whether the set's last core failure still holds its walk: a rate limit until its
    reset, any other failure for :data:`~metabrowser.mirror_refresh.FRESHNESS_WINDOW_S`."""

    failure = pulls_set.core_failure
    if failure is None:
        return False
    now = pulls.utc_now()
    if failure.outcome == "rate_limited" and failure.reset_at is not None:
        return now < parse_stamp(failure.reset_at)
    if gh_budget.network_error_recovered(failure.outcome, failure.at):
        return False
    return now < parse_stamp(failure.at) + timedelta(seconds=FRESHNESS_WINDOW_S)


def _backfill_first(
    catalog: CatalogState | None,
    listed: PullRefreshStamp | None,
    coordinator: RefreshCoordinator,
    source: str,
) -> bool:
    """Whether the cores walk waits for the catalog's backfill, which is running or due.

    The backfill reads :data:`~.pull_catalog.PAGE_SIZE` rows a point and the walk
    :data:`~.pull_catalog.MAX_CATALOG_MEMBERS`, and Quick Search across every state and the
    ref chooser's pull requests by branch are complete only once the backfill is
    (``done["all"]``), as a filter on a field an earlier projection's rows lack is answered
    only once it has read them again (:attr:`~.pull_catalog.CatalogState.backfill_due`).
    With the two first come in speculative work's share, a cold catalog
    of 5,000 rows read its backfill in about an hour in review A2's model of #761, and in
    73 s with the walk held. So while the backfill has pages, the walk waits. A budget
    that refuses the backfill (:func:`.pull_list_refresh.backfill_admitted`) refuses the
    walk too, which asks the same with part of the share reserved, so it is not asked
    here. A backfill whose last refresh failed is due again only after its retry window,
    so unless its job is running it does not hold the walk: one that keeps failing holds
    it no longer than the failure itself does (:func:`failure_held`).
    """

    if catalog is None or not catalog.backfill_due:
        return False
    return (
        listed is None
        or listed.outcome == "succeeded"
        or coordinator.running(catalog_job_key(source))
    )


def _attemptable(
    pulls_set: ServedPulls,
    catalog: CatalogState,
    admitted: dict[int, CatalogMember],
    running: Callable[[int], bool],
) -> dict[int, CoreAttempt]:
    """Check a per-source cooldown for this exact catalog row, regardless of its owner."""
    recent = pulls_set.core_attempts
    now = time.monotonic()
    while recent:
        oldest = next(iter(recent))
        if recent[oldest] > now:
            break
        del recent[oldest]
    remaining = _MAX_CORE_ATTEMPTS - len(recent)
    identity = catalog.source, catalog.repository_id, catalog.reader, catalog.epoch
    allowed: dict[int, CoreAttempt] = {}
    for number, member in admitted.items():
        if len(allowed) >= remaining:
            break
        key = (*identity, number, member)
        if key not in recent and not running(number):
            allowed[number] = key
    return allowed


async def _prepare(
    pulls_set: ServedPulls,
    window: CoreWindow,
    running: Callable[[int], bool],
    eligible: tuple[CatalogState, dict[int, CatalogMember]] | None = None,
    overlap: dict[int, tuple[CatalogMember, PreparedCore]] | None = None,
) -> None:
    carried = overlap or {}
    publication = window.publication

    def owns() -> bool:
        return pulls_set.core_window is window and pulls_set.published is publication

    catalog: CatalogState | None = None
    try:
        catalog, admitted = (
            await asyncio.to_thread(_eligible, window) if eligible is None else eligible
        )
        slot = window.coordinator.slot()
        if (
            not owns()
            or catalog is None
            or pulls_set.foreground_pending(running)
            or slot.locked(kind="api")
        ):
            return
        disk = await asyncio.to_thread(_cached_previews, window, admitted)
        if not owns():
            return
        carried = {**carried, **{n: (admitted[n], entry) for n, entry in disk.items()}}
        remaining = {number: member for number, member in admitted.items() if number not in carried}
        attempts = _attemptable(pulls_set, catalog, remaining, running)
        if not attempts:
            window.previews = {number: entry for number, (_member, entry) in carried.items()}
            return
        numbers = tuple(attempts)
        window.reading = numbers
        window.admission = CoreAdmission(
            publication,
            window.source,
            window.ask.state,
            catalog.epoch,
            catalog.reader,
            catalog.repository_id,
            tuple((number, admitted[number]) for number in numbers)
            + tuple((number, member) for number, (member, _entry) in carried.items()),
        )
        owner, repo = pulls._owner_and_repo(publication)
        variables: dict[str, str | int] = {"owner": owner, "name": repo}
        variables.update({f"n{i}": number for i, number in enumerate(numbers)})
        # No await separates the locked check from acquiring the free permit.
        if gh_budget.connectivity_defer(retry=False):
            return
        async with slot:
            retry_at = time.monotonic() + FRESHNESS_WINDOW_S
            pulls_set.core_attempts.update(dict.fromkeys(attempts.values(), retry_at))
            data = await gh_graphql(_batch_query(len(numbers)), variables, now=pulls.utc_now())
        if not owns():
            return
        observed_at = pulls.utc_now()
        repository = as_dict(data["repository"])
        login = as_dict(data["viewer"])["login"]
        if isinstance(login, str):
            pulls_set.observe_reader(publication, f"gh:{login}")
        # The catalog's repository, by GitHub's id, under whatever name GitHub has it now.
        if (
            not isinstance(login, str)
            or catalog.reader != f"gh:{login}"
            or not asked_repository(repository, catalog.repository_id)
        ):
            return
        models = {
            number: pulls._graph_pull(repository[f"p{i}"], number)
            for i, number in enumerate(numbers)
            if repository[f"p{i}"] is not None
        }
        _, still_missing = await asyncio.to_thread(window.availability)
        if not owns():
            return
        ready: dict[int, PreparedCore] = {}
        for number in still_missing:
            if running(number):
                continue
            previous = carried.get(number)
            if previous is not None:
                _, entry = previous
                ready[number] = entry
                continue
            if number not in models:
                # A null member is an unavailable PR, not a malformed repository
                # response. Keep siblings useful and retry this member after its lease.
                continue
            model = models[number]
            if parse_stamp(model.updated_at) >= parse_stamp(admitted[number].updated_at):
                ready[number] = PreparedCore(
                    make_core_preview(
                        window.source, catalog.reader, model, observed_at, "not_started"
                    ),
                )
        published = await run_lock_section(
            partial(
                write_cached_cores,
                publication.home,
                publication.slug,
                catalog,
                admitted,
                {number: models[number] for number in ready if number in models},
                observed_at,
            )
        )
        if owns():
            window.previews = {
                **{number: entry for number, entry in ready.items() if number not in models},
                **{number: PreparedCore(preview) for number, preview in published.items()},
            }
            # A durable cache entry now supplies the duplicate-admission proof. Free
            # transient attempt slots so a successful pass has no coverage ceiling.
            for number, attempt in attempts.items():
                if number in published:
                    pulls_set.core_attempts.pop(attempt, None)
            from metabrowser.builtin_plugins.github.gh_lists import utc_stamp

            succeeded = PullRefreshStamp(
                outcome="succeeded", at=utc_stamp(pulls.utc_now()), reader=catalog.reader
            )
            await run_lock_section(
                partial(write_core_failure, publication.home, publication.slug, catalog, succeeded)
            )
            if owns():
                pulls_set.core_failure = None
    except GhError as exc:
        if owns():
            from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
            from metabrowser.builtin_plugins.github.pull_list_refresh import _rate_limit_retry_at

            reset_at = exc.reset_at
            if exc.state == "rate_limited" and reset_at is None:
                reset_at = _rate_limit_retry_at(pulls.utc_now(), pulls_set.core_failure)
            window.failure = PullRefreshStamp(
                outcome=refresh_outcome_for_error(exc),
                message=str(exc)[:1000],
                at=utc_stamp(pulls.utc_now()),
                reset_at=reset_at,
                reader=catalog.reader if catalog is not None else None,
            )
            pulls_set.core_failure = window.failure
            if reset_at is not None:
                pulls_set.core_hold_until = parse_stamp(reset_at)
            if exc.state == "rate_limited":
                await asyncio.to_thread(
                    gh_budget.write_persisted_rate_hold,
                    publication.home,
                    publication.slug,
                    resource="graphql",
                    reset_at=reset_at,
                    observed_at=window.failure.at,
                    unknown_reset=exc.reset_at is None,
                )
            if catalog is not None:
                with suppress(
                    OSError,
                    PrivateStorageError,
                    sqlite3.Error,
                    NewerCatalogError,
                    UnknownCatalogError,
                ):
                    await run_lock_section(
                        partial(
                            write_core_failure,
                            publication.home,
                            publication.slug,
                            catalog,
                            window.failure,
                        )
                    )
    except (
        OSError,
        PrivateStorageError,
        sqlite3.Error,
        NewerCatalogError,
        UnknownCatalogError,
        *READ_FAILURES,
        ValueError,
    ) as exc:
        if owns():
            from metabrowser.builtin_plugins.github.gh_lists import cache_unwritable, utc_stamp

            unwritable = (
                cache_unwritable(
                    "the pull-request previews",
                    exc,
                    source=window.source,
                    checkout=isinstance(publication, ListedRepository) and publication.checkout,
                )
                if isinstance(
                    exc,
                    (
                        OSError,
                        PrivateStorageError,
                        sqlite3.Error,
                        NewerCatalogError,
                        UnknownCatalogError,
                    ),
                )
                else None
            )
            window.failure = PullRefreshStamp(
                outcome="cache_unwritable" if unwritable is not None else "gh_failed",
                message=str(unwritable)[:1000]
                if unwritable is not None
                else "GitHub returned unreadable pull-request metadata",
                at=utc_stamp(pulls.utc_now()),
                reader=catalog.reader if catalog is not None else None,
            )
            pulls_set.core_failure = window.failure
            if catalog is not None:
                with suppress(
                    OSError,
                    PrivateStorageError,
                    sqlite3.Error,
                    NewerCatalogError,
                    UnknownCatalogError,
                ):
                    await run_lock_section(
                        partial(
                            write_core_failure,
                            publication.home,
                            publication.slug,
                            catalog,
                            window.failure,
                        )
                    )
    finally:
        if owns() and not window.previews and window.failure is None:
            pulls_set.core_window = None


def preparation_key(source: str) -> str:
    return f"{source}:pull-core-window"


async def request_preparation(
    pulls_set: ServedPulls,
    coordinator: RefreshCoordinator,
    ask: CoreRequest,
    running: Callable[[int], bool],
) -> Preparation:
    current = pulls_set.core_window
    if not ask.numbers:
        if current is None or not current.ask.owns(ask):
            return "not_owner"
        pulls_set.core_window = None
        current.cancel()
        return "released"
    if current is not None and current.ask == ask and coordinator.running(current.key):
        return "joined"
    publication = pulls_set.published
    catalog = await asyncio.to_thread(read_catalog, pulls_set.home, pulls_set.slug)
    if pulls_set.published is not publication:
        return "not_owner"
    pulls_set.observe_catalog(catalog)
    cached = await asyncio.to_thread(cached_batch, pulls_set, ask)
    if cached is None or pulls_set.published is not publication:
        return "not_owner"
    current = pulls_set.core_window
    ready, skipped = cached
    if len(ready) + len(skipped) == len(ask.numbers):
        return "ready"
    now_check = pulls.utc_now()
    persisted, listed, shared_hold = await asyncio.gather(
        asyncio.to_thread(read_core_failure, pulls_set.home, pulls_set.slug),
        asyncio.to_thread(read_list_refresh, pulls_set.home, pulls_set.slug, "all"),
        asyncio.to_thread(
            gh_budget.read_persisted_rate_hold,
            pulls_set.home,
            pulls_set.slug,
            now=now_check,
        ),
    )
    for failure in (persisted, listed):
        if (
            failure is not None
            and catalog is not None
            and failure.reader in {None, catalog.reader}
            and failure.outcome != "succeeded"
            and not (
                persisted is not None
                and persisted.outcome == "succeeded"
                and parse_stamp(persisted.at) > parse_stamp(failure.at)
            )
            and (
                pulls_set.core_failure is None
                or parse_stamp(failure.at) > parse_stamp(pulls_set.core_failure.at)
            )
        ):
            pulls_set.core_failure = failure
    if failure_held(pulls_set):
        return (
            "failed"
            if current is not None and current.ask == ask and current.failure is not None
            else "held"
        )
    if shared_hold is not None or gh_budget.connectivity_would_defer(retry=False):
        return "held"
    now = pulls.utc_now()
    if ask.lane == "visible":
        # Rows on screen: the floor is a reserve for the reader, and these are what the
        # reader is looking at, so only a rate-limit hold and the GraphQL self-ceiling
        # hold them (the owner's rule of 2026-11-22, in :mod:`.gh_budget`'s docstring).
        held = gh_budget.held_until(now) is not None or gh_budget.over_ceiling(
            now, resource="graphql"
        )
    else:
        # The walk past them prepares rows a reader may open: speculative GraphQL work,
        # held by the floor and by speculative work's GraphQL share less what prefetch
        # reserves for GraphQL status warming (:func:`.pull_prefetch.reserved`), and
        # behind the catalog's backfill, which Quick Search waits for.
        held = _backfill_first(catalog, listed, coordinator, pulls_set.source) or (
            not gh_budget.admission(
                ("graphql",),
                now=now,
                speculative=True,
                reserved=pull_prefetch.reserved(now, resource="graphql"),
            ).admitted
        )
    if held:
        # What is cached was answered above, with no request.
        return "held"
    current = pulls_set.core_window
    if current is not None and current.failure is not None:
        pulls_set.core_window = None
        current = None
    if current is not None and current.ask == ask:
        # Another request may have admitted this exact window during disk checks.
        if coordinator.running(current.key):
            return "joined"
        # Durable coverage was checked above. A settled partial owner must not
        # prevent uncovered members from trying again after their lease expires.
        pulls_set.core_window = None
        return "partial"
    key = preparation_key(pulls_set.source)

    def held_back() -> bool:
        return pulls_set.foreground_pending(running) or (
            pulls_set.core_hold_until is not None and pulls.utc_now() < pulls_set.core_hold_until
        )

    def busy() -> bool:
        return held_back() or coordinator.running(key) or coordinator.slot().locked(kind="api")

    # A reader's rows do not wait for the walk's: a running background batch is preempted.
    # The slot it may hold is freed by preempting it, so only what else holds work back
    # is checked first.
    background = (
        current
        if ask.lane == "visible"
        and current is not None
        and current.ask.lane == "background"
        and current.key == key
        and coordinator.running(key)
        else None
    )
    if busy() if background is None else held_back():
        return "busy"
    window = CoreWindow(ask, coordinator, key, pulls_set.published, pulls_set.source)
    eligible = None
    carried: dict[int, tuple[CatalogMember, PreparedCore]] = {}
    if background is not None:
        catalog, admitted = await asyncio.to_thread(_eligible, window)
        if pulls_set.core_window is not background or pulls_set.published is not publication:
            return "busy"
        # The background job may have failed during that check. Its window stays owned, so
        # its failure holds the source here as it would have before the check.
        if failure_held(pulls_set):
            return "held"
        if catalog is None:
            return "not_owner"
        uncovered = {number: member for number, member in admitted.items() if number not in ready}
        if uncovered.keys() & set(background.reading):
            # The background job is reading rows this one needs: it does the reader's work.
            # Rows it asked for but left to a lease or the cache are not among them.
            return "busy"
        if not _attemptable(pulls_set, catalog, uncovered, running):
            return "partial"
        # Revoke its ownership first, as a release does, then wait for its job to unwind
        # from its next await: its provider read is killed, a write already under way
        # finishes, and its slot is free before this batch is admitted. Its attempt leases
        # stand, so a read it may have sent is not repeated before they end.
        pulls_set.core_window = None
        preempted = background.cancel()
        if preempted is not None:
            await asyncio.wait((preempted,))
        if pulls_set.core_window is not None or pulls_set.published is not publication or busy():
            return "busy"
        # The revoked job records no failure, but another request may have read one that
        # another process persisted while this one waited.
        if failure_held(pulls_set):
            return "held"
        eligible = (catalog, admitted)
    elif current is not None:
        # Keep a ready window while at most one competing token proves eligibility.
        if current.checking_replacement:
            return "busy"
        current.checking_replacement = True
        try:
            catalog, admitted = await asyncio.to_thread(_eligible, window)
        finally:
            current.checking_replacement = False
        if (
            pulls_set.core_window is not current
            or pulls_set.published is not window.publication
            or busy()
        ):
            return "busy"
        if catalog is None:
            return "not_owner"
        proof = current.admission
        if (
            proof is not None
            and proof.publication is window.publication
            and proof.matches_identity(catalog)
        ):
            # A still-visible unchanged row needs neither a new read nor a renewed lease.
            carried = {
                number: (member, entry)
                for number, member in proof.members
                if admitted.get(number) == member
                and not running(number)
                and (entry := current.prepared(number)) is not None
            }
        remaining = {number: member for number, member in admitted.items() if number not in carried}
        uncovered = {number: member for number, member in remaining.items() if number not in ready}
        if not _attemptable(pulls_set, catalog, uncovered, running):
            return "partial"
        eligible = (catalog, remaining)
    else:
        catalog, admitted = await asyncio.to_thread(_eligible, window)
        if pulls_set.core_window is not None or pulls_set.published is not publication or busy():
            return "busy"
        if catalog is None:
            return "not_owner"
        uncovered = {number: member for number, member in admitted.items() if number not in ready}
        if not _attemptable(pulls_set, catalog, uncovered, running):
            return "partial"
        eligible = (catalog, admitted)
    pulls_set.core_window = window
    # The walk's batch is speculative work, counted as the walk's, and its job copies the
    # context it starts in, the lane its batch serves among it.
    with (
        gh_budget.speculative(walk=True) if ask.lane != "visible" else nullcontext(),
        gh_lanes.serving(ask.lane),
    ):
        return coordinator.start(
            key, partial(_prepare, pulls_set, window, running, eligible, carried), network=False
        )
