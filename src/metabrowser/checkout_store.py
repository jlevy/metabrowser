"""Metabrowser's own store beside a served checkout: its origin's branches and tags.

A folder that is a repository's root shows its origin's branches and tags as Metabrowser
last fetched them, from a store of Metabrowser's own
(``docs/project/architecture/arch-open-modes.md``, "Origin Branches in a Repository
Folder"). The store is the cache's for the address the checkout's ``origin`` remote
names, the one ``metab <URL> --checkout <folder>`` would make: an overlay that borrows
the checkout's objects through ``objects/info/alternates`` and holds only what the
checkout lacks, or a full store of that address when the cache already has one.

**The checkout is never written, and no Git runs in it.** The origin is read from the
checkout's configuration file (:func:`~metabrowser.cache.lender.checkout_origin`), the
lender checks read its files, and every Git process here, the acquisition, each fetch,
and each probe's ``ls-remote``, runs with the store as its Git directory.
``tests/test_checkout_store.py`` compares every file under a checkout, its ``.git``
included, before and after the store is made, fetched, probed, and read.

**Which checkouts.** One whose ``origin`` is an ``https`` address the command line's
grammar accepts. A checkout with no ``origin``, or one whose origin is a path or a
``file://`` address, keeps no store and is served as before: its remote-tracking
branches are already that repository's, a file read away. An origin reached another way,
over SSH on a host no provider reduces to HTTPS, or by ``http://``, ``git://``, or any
other scheme, is one Metabrowser cannot fetch, and the chooser says so.

**When it is fetched.** By the rules of every store Metabrowser keeps
(:class:`~metabrowser.mirror_refresh.StoreSession`): from the moment a server serves the
folder, the idle refresh keeps it at most ``STORE_IDLE_REFRESH_S`` old with no page
visible, and a visible page's own ask fetches it once it is older than the freshness
window and probes a served origin branch every ``STORE_PROBE_S``. A failed acquisition
is tried again unasked after ``STORE_IDLE_REFRESH_S``, then twice as long after each
failure in a row up to :data:`ACQUISITION_RETRY_CAP_S`, a checkout that could not lend
included, and one that ran out its deadline is not tried again until a reader asks
(:meth:`CheckoutStore.retry_at`). A one-shot command
reads the store the cache has and fetches only when it asks. Nothing prompts: the
acquisition policy gives Git no terminal, so an origin that needs credentials the
provider's helper lacks is ``not_found_or_private``, and the chooser shows the origin as
not fetched with that reason.

**One store, one turn.** The GitHub plugin fetches pull requests' heads into the same
store. It takes the turn this module keeps for the store (:func:`store_turn`) and
acquires through :func:`acquire_checkout_store`, so the plugin's jobs and the folder's
fetch take turns in one queue, and neither finds the other holding the store's fetch
lock and reports a refresh running elsewhere.

The cache's modules are imported where a store is first needed, so a plain folder's
server never loads them.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import os
import time
import weakref
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal, TypedDict

from metabrowser.checkout_revisions import (
    checkout_revisions,
    set_origin_opener,
    set_origin_session,
)
from metabrowser.connectivity import (
    ConnectivityCoordinator,
    ConnectivityEvent,
    connectivity_coordinator,
    current_connectivity,
    host_port_from_url,
    is_manual_offline,
)
from metabrowser.mirror_refresh import (
    STORE_IDLE_REFRESH_S,
    LastOutcome,
    MirrorSession,
    PullJobStart,
    RefreshCoordinator,
    StoreTurn,
    mirror_session,
    refresh_coordinator,
)
from metabrowser.network_cause import NetworkCause, classify
from metabrowser.paths_safe import register_root_callback

if TYPE_CHECKING:
    from metabrowser.cache.acquire import PublishedSource
    from metabrowser.cache.origin import RemoteFailureState
    from metabrowser.cache.urls import GitSource
    from metabrowser.git.process import GitLocation
    from metabrowser.git.tree_source import GitRevisionSubject
    from metabrowser.mirror_refresh import RecordedFreshness

log = logging.getLogger(__name__)

# The transport a checkout's store is fetched over. A path or ``file://`` origin is on
# this machine, where the checkout's own remote-tracking branches already are.
_STORE_TRANSPORT: Final = "https"
# The longest the timer waits between unasked tries of an acquisition that keeps failing.
# The first wait is ``STORE_IDLE_REFRESH_S`` and each failure in a row doubles it, so an
# origin that refuses is asked 5 times in its first 2 hours and once an hour after that,
# where every idle interval was 24 times in those 2 hours and 12 an hour after. An
# attempt that fails early costs the origin's probe, one ``ls-remote`` with the
# provider's credential helper run for it; one that gets as far as the fetch is the cost
# measured at :func:`acquire_checkout_store`. An hour is a choice, not a measurement: a
# laptop back on its network has its origin within the hour with nobody asking, and at
# once when a reader refreshes.
ACQUISITION_RETRY_CAP_S: Final = 3600.0

type OriginStoreState = Literal["ready", "acquiring", "absent"]
# Why a checkout has no store to list its origin from. ``not_fetched`` is a store nothing
# has made yet, which only a one-shot command reports, since a server makes it;
# ``transport_unsupported`` an origin Metabrowser cannot fetch; the rest are how the last
# acquisition failed (:func:`acquire_checkout_store`).
type AcquisitionFailure = Literal[
    "lender_missing",
    "not_found_or_private",
    "network_error",
    "timed_out",
    "git_failed",
    "refreshing_elsewhere",
    "newer_cache",
    "fetch_failed",
]
type OriginAbsence = (
    Literal["not_fetched", "transport_unsupported", "cache_unavailable"] | AcquisitionFailure
)
# The failures the timer does not try again: only a reader's own refresh does. An
# acquisition has no size bound of its own, since what an overlay fetches is what the
# checkout lacks and nothing says how much that is before the fetch, so its bound is the
# deadline, ``GIT_ACQUISITION_TIMEOUT_S``. One that ran it out downloaded for all of it
# and kept nothing, and would again: a single-branch clone of a large repository lacks
# most of it. So nobody's asking costs at most one deadline of download for as long as
# the server runs. At the slowest rate measured for a first clone, 1,820 KB/s (beside
# ``GIT_ACQUISITION_TIMEOUT_S`` in ``git/process.py``, 2026-09-23), that is about 1.5 GB
# once; the acquisition measured at :func:`acquire_checkout_store` took 21 s and kept
# 1.26 MB. ``newer_cache`` is not retried either because only upgrading Metabrowser makes
# the store readable.
_NOT_RETRIED_UNASKED: Final[frozenset[OriginAbsence]] = frozenset({"timed_out", "newer_cache"})

# Why the store is absent, for an agent reading `metab --api`; the page says only that the
# origin is not fetched (docs/design-system-messages.md). No path and no address: the
# envelope names the origin.
ABSENCE_DETAIL: Final[dict[OriginAbsence, str]] = {
    "not_fetched": "Metabrowser has not fetched this repository's origin yet.",
    "transport_unsupported": (
        "Metabrowser fetches over HTTPS, and this checkout's origin is reached another way."
    ),
    "cache_unavailable": "Metabrowser's cache directory could not be used.",
    "lender_missing": (
        "This checkout cannot lend its objects to Metabrowser's store: a partial clone, "
        "or a checkout that borrows objects itself, cannot."
    ),
    "not_found_or_private": (
        "The origin was not found, or it is private and Metabrowser has no credentials "
        "for it. Metabrowser never asks for a password."
    ),
    "network_error": "The origin could not be reached.",
    "timed_out": (
        "Fetching what this checkout lacks of its origin took longer than Metabrowser "
        "waits. It is not tried again until you refresh."
    ),
    "git_failed": "Git could not prepare Metabrowser's store.",
    "refreshing_elsewhere": "Another Metabrowser process is preparing this store.",
    "newer_cache": (
        "Metabrowser's cache was written by a newer version of Metabrowser. "
        "Upgrade Metabrowser to read it."
    ),
    "fetch_failed": "Metabrowser's store could not be prepared.",
}


class OriginStore(TypedDict):
    """What ``GET /api/source/refs`` says of the origin store its lists read.

    A served mirror is always ``ready``. For a checkout, ``state`` is ``ready`` once
    the store exists, and the list of remote-tracking
    branches and of tags then has the origin's from it; ``acquiring`` while its first
    fetch runs; ``absent`` otherwise, with ``reason`` (:data:`OriginAbsence`) and
    ``detail``, a sentence for the page. ``address`` is a checkout's origin as a page
    shows it, ``None`` until read and on served mirrors, whose status owns the address.
    ``last_fetch_at`` and ``last_outcome`` are the store's, as
    ``/api/source/status`` reports a mirror's, and ``refreshing`` is whether a fetch or
    the acquisition runs now. All of it is answered from memory.
    """

    state: OriginStoreState
    reason: OriginAbsence | None
    detail: str | None
    address: str | None
    last_fetch_at: str | None
    last_outcome: LastOutcome | None
    refreshing: bool


# Bounded retry attempts when another process claims the source reservation in the
# narrow race window between waiting outside StoreTurn and acquiring StoreTurn (R10).
_RESERVATION_RACE_ATTEMPTS: Final = 3


class CheckoutStoreError(Exception):
    """A checkout's store could not be acquired. ``code`` is an :data:`AcquisitionFailure`.

    ``str()`` is safe to show only for ``refreshing_elsewhere``, where it can name the
    cache's reservation lock for a reader to find its holder. ``hint`` is what the
    origin's provider says to do about it, a clause safe to show, or ``None``.
    ``remote_state`` and ``cause`` preserve the specific remote classification (R31).
    """

    def __init__(
        self,
        code: AcquisitionFailure,
        message: str,
        *,
        hint: str | None = None,
        remote_state: RemoteFailureState | None = None,
        cause: NetworkCause | None = None,
        connectivity_recorded: bool = False,
    ) -> None:
        super().__init__(message)
        self.code: AcquisitionFailure = code
        self.hint = hint
        self.remote_state: RemoteFailureState | None = remote_state
        self.cause: NetworkCause | None = cause
        self.connectivity_recorded: bool = connectivity_recorded


# Held weakly: a turn lives while anything holds it, a session, the GitHub plugin's
# record of the checkout, or a job inside its block, and every one of those gets the same
# object. A turn nothing holds has no holder and no queue, so making it again loses
# nothing; a bounded table that dropped the oldest could drop one in use, and the next
# caller would get a second turn for the same store.
_TURNS: weakref.WeakValueDictionary[tuple[str, str], StoreTurn] = weakref.WeakValueDictionary()


def store_turn(home: Path, source: GitSource) -> StoreTurn:
    """The one turn this process keeps for the store of *source* in *home*.

    Everything in a server that fetches into that store takes it: the folder's own fetch
    and each pull request's. The caller keeps it for as long as it may be taken; one
    made for a root no longer served goes with the last thing that held it.
    """

    key = (str(home), source.normalized)
    held = _TURNS.get(key)
    if held is None:
        held = _TURNS[key] = StoreTurn()
    return held


async def acquire_checkout_store(
    source: GitSource, *, home: Path, checkout: Path
) -> PublishedSource:
    """The store of *source* that borrows from *checkout*, made now if the cache has none.

    A healthy published store is reused with no fetch, a full one included. A miss
    fetches from the origin only what the checkout lacks; a checkout that cannot lend is
    refused, never cloned in full unasked. The caller holds the store's turn
    (:func:`store_turn`), so two acquisitions in one server never run at once. Raises
    :class:`CheckoutStoreError` for every failure it can name.

    Measured 2026-11-22 on this repository's own checkout, whose origin is on
    github.com over HTTPS, with Git 2.56.1 at a load average of about 416, counting
    processes at ``spawn_git_process``: the first acquisition ran 15 Git processes
    and took 21.1 s of wall time and 2.3 s of child CPU, and the store it made held
    1.26 MB, the branches and tags the checkout lacked. A refresh with nothing new
    straight after ran 9 Git processes in 3.6 s, 0.25 s of CPU. The 2026-11-11 count
    for a checkout with no store was 21 Git calls. Reading the origin from the
    checkout's configuration took 65 ms, which included loading the cache's modules.
    An idle machine was not to hand; the wall times include the load.
    """

    from metabrowser.cache.acquire import (
        AcquiringElsewhereError,
        AcquisitionError,
        LenderMissingError,
        RemoteAccessError,
        acquire_source,
    )
    from metabrowser.cache.atomic import RecordError
    from metabrowser.cache.identity import SlugCollisionError, StoreKeyCollisionError
    from metabrowser.cache.layout import FutureLayoutFormatError, LayoutError
    from metabrowser.cache.lender import CheckoutRefusedError
    from metabrowser.cache.locks import LockBusyError
    from metabrowser.cache.providers import provider_credential_hint
    from metabrowser.git.process import GitError, GitTimeoutError
    from metabrowser.home import PrivateStorageError, StorageDirectoryError

    try:
        return await acquire_source(
            source, home=home, checkout=checkout, allow_clone_fallback=False
        )
    except (LenderMissingError, CheckoutRefusedError) as exc:
        raise CheckoutStoreError("lender_missing", "the checkout cannot lend its objects") from exc
    except RemoteAccessError as exc:
        unreadable = "the repository could not be read from its origin"
        raw_cause = exc.__cause__
        cause_text = str(getattr(raw_cause, "stderr_summary", "") or raw_cause or "")
        cause = classify(cause_text) if cause_text else None
        if exc.state == "not_found_or_private":
            # What to do is the provider's to say, as the command line's refusal has it:
            # for GitHub, how to sign gh in, or which account it is signed in as.
            hint = provider_credential_hint(source.normalized)
            raise CheckoutStoreError(
                "not_found_or_private",
                unreadable,
                hint=hint,
                remote_state=exc.state,
                cause=cause,
                connectivity_recorded=exc.connectivity_recorded,
            ) from exc
        if exc.state == "timed_out":
            raise CheckoutStoreError(
                "timed_out",
                unreadable,
                remote_state=exc.state,
                cause=cause or "connect_timeout",
                connectivity_recorded=exc.connectivity_recorded,
            ) from exc
        raise CheckoutStoreError(
            "network_error",
            unreadable,
            remote_state=exc.state,
            cause=cause or _cause_for_remote_state(exc.state),
            connectivity_recorded=exc.connectivity_recorded,
        ) from exc
    except GitTimeoutError as exc:
        raise CheckoutStoreError(
            "timed_out",
            "the acquisition ran out its deadline",
            remote_state="timed_out",
            cause="stalled",
        ) from exc
    except GitError as exc:
        raise CheckoutStoreError("git_failed", "Git could not prepare the store") from exc
    except LockBusyError as exc:
        raise CheckoutStoreError(
            "refreshing_elsewhere", "another refresh is preparing the store"
        ) from exc
    except AcquiringElsewhereError as exc:
        # Its message names the reservation's lock file, for a reader to find the holder.
        raise CheckoutStoreError("refreshing_elsewhere", str(exc)) from exc
    except FutureLayoutFormatError as exc:
        raise CheckoutStoreError(
            "newer_cache", f"format {exc.found} is newer than supported {exc.supported}"
        ) from exc
    except (
        AcquisitionError,
        RecordError,
        SlugCollisionError,
        StoreKeyCollisionError,
        LayoutError,
        PrivateStorageError,
        StorageDirectoryError,
        OSError,
    ) as exc:
        raise CheckoutStoreError("fetch_failed", "the store could not be prepared") from exc


@dataclass(frozen=True, slots=True)
class _Origin:
    """What a checkout's origin is to its store: the source and home, or why there is none."""

    source: GitSource | None = None
    home: Path | None = None
    address: str | None = None
    absent: OriginAbsence | None = None


def _read_origin(root: Path) -> _Origin | None:
    """The origin of the checkout at *root*, or ``None`` for one that keeps no store.

    Blocking and bounded: the checkout's configuration file, and the cache directory's
    name. No Git process and no write.
    """

    from metabrowser.repository_context import read_checkout_origin_url

    spelled = read_checkout_origin_url(root)
    if spelled is None:
        return None

    from metabrowser.cache.lender import checkout_remote_source, unfetched_origin_address

    named = checkout_remote_source(*spelled)
    if named is not None and named.transport == "file":
        return None

    from metabrowser.cache.served_mirror import display_origin

    if named is None:
        # An origin the grammar refuses: ``http://`` and ``git://`` name another
        # machine too, by a transport Metabrowser does not fetch over.
        elsewhere = unfetched_origin_address(spelled[0])
        if elsewhere is None:
            return None
        return _Origin(address=display_origin(elsewhere), absent="transport_unsupported")
    address = display_origin(named.normalized)
    if named.transport != _STORE_TRANSPORT:
        return _Origin(address=address, absent="transport_unsupported")
    from metabrowser.cache.urls import GitSource
    from metabrowser.home import StorageDirectoryError, application_cache

    try:
        home = application_cache()
    except StorageDirectoryError:
        return _Origin(address=address, absent="cache_unavailable")
    # The repository alone: a remote names no branch or file to select.
    return _Origin(GitSource(named.transport, named.form, named.normalized), home, address)


def _cached(source: GitSource, home: Path) -> PublishedSource | None:
    """The store the cache already has for *source*, read with no fetch and no write."""

    from metabrowser.cache.acquire import AcquisitionError, cached_source
    from metabrowser.cache.atomic import RecordError
    from metabrowser.cache.identity import SlugCollisionError, StoreKeyCollisionError
    from metabrowser.cache.layout import LayoutError
    from metabrowser.home import PrivateStorageError, StorageDirectoryError

    try:
        return cached_source(source, home)
    except (
        AcquisitionError,
        RecordError,
        SlugCollisionError,
        StoreKeyCollisionError,
        LayoutError,
        PrivateStorageError,
        StorageDirectoryError,
        OSError,
    ):
        # A store that cannot be read as it is: the acquisition reports why, or repairs it.
        log.debug("the checkout's cached store could not be read", exc_info=True)
        return None


def _cause_for_remote_state(state: RemoteFailureState) -> NetworkCause | None:
    mapping: dict[str, NetworkCause] = {
        "network_unreachable": "network_unreachable",
        "connection_interrupted": "connection_reset",
        "tls_failed": "tls_failed",
        "timed_out": "connect_timeout",
        "server_error": "server_error",
        "rate_limited": "rate_limited",
        "proxy_auth_required": "proxy_auth_required",
    }
    return mapping.get(state)


def _reservation_held_elsewhere(source: GitSource, home: Path) -> bool:
    """Non-blocking probe of whether another process currently holds *source*'s reservation."""

    from metabrowser.cache.identity import source_identity
    from metabrowser.cache.layout import retain_cache_for_read
    from metabrowser.cache.locks import (
        LockBusyError,
        source_acquisition_lock,
        source_acquisition_lock_name,
    )
    from metabrowser.home import PrivateStorageError, StorageDirectoryError

    source_id = source_identity(source.transport, source.normalized)
    try:
        if (
            not retain_cache_for_read(home)
            or not (home / source_acquisition_lock_name(source_id)).exists()
        ):
            return False
        lock = source_acquisition_lock(home, source_id)
    except LockBusyError:
        return True
    except (PrivateStorageError, StorageDirectoryError, OSError):
        return False
    lock.release()
    return False


class CheckoutStore:
    """One served checkout's store of its origin: acquiring it, and its session once made.

    ``session`` is ``None`` until the store exists. It is a
    :class:`~metabrowser.mirror_refresh.MirrorSession` that owns only revisions read from
    this store, so while the working tree or one of the checkout's own revisions is
    served it is the store's half alone: it fetches, keeps the turn, and reports the last
    fetch, and follows and probes nothing.
    """

    def __init__(
        self,
        root: Path,
        coordinator: RefreshCoordinator,
        *,
        serving: bool,
        connectivity: ConnectivityCoordinator | None = None,
    ) -> None:
        self.root = root
        self._coordinator = coordinator
        self._serving = serving
        self._connectivity = connectivity if connectivity is not None else current_connectivity()
        self._unsubscribe_connectivity: Callable[[], None] | None = None
        self._origin: _Origin | None = None
        self._opened = False
        self._absent: OriginAbsence | None = None
        # What the origin's provider says to do about the last failure, if anything.
        self._hint: str | None = None
        # When the acquisition last failed, on both the loop's clock and wall clock (R7),
        # the connectivity recovery epoch at that failure, and how many failures in a row.
        self._failed_at: float | None = None
        self._failed_at_wall: float | None = None
        self._failed_recovery_epoch: int = 0
        self._failures = 0
        # Whether an acquisition this store asked for has yet to end, and the event set
        # each time one ends, however it ends, for the timer to look again.
        self._pending = False
        self._settled = asyncio.Event()
        self.session: MirrorSession | None = None
        self._refs_location: GitLocation | None = None
        # Set as the application stops: an acquisition still unwinding adopts nothing,
        # so no session of a stopped application is left named for the root.
        self._closed = False
        self._opening = asyncio.Lock()
        self._tasks: list[asyncio.Task[None]] = []
        self._key = "checkout-store:" + hashlib.sha256(str(root).encode()).hexdigest()[:24]

    def _coord(self) -> ConnectivityCoordinator | None:
        return self._connectivity or current_connectivity()

    def _wall_time(self) -> float:
        coord = self._coord()
        if coord is not None:
            return coord.now_epoch()
        return time.time()

    def _is_manual_offline(self) -> bool:
        coord = self._coord()
        if coord is not None:
            return coord.manual_offline
        return is_manual_offline()

    def _origin_host(self) -> str | None:
        origin = self._origin
        if origin is None or origin.source is None or origin.source.transport != "https":
            return None
        from metabrowser.cache import acquire

        host_port = host_port_from_url(acquire.remote_url_for(origin.source))
        return host_port[0] if host_port is not None else None

    def _should_defer_auto(self) -> bool:
        if self._is_manual_offline():
            return True
        coord = self._coord()
        host = self._origin_host()
        if coord is None or host is None:
            return False
        # Non-mutating check so ``acquire_source()`` claims the single half-open canary
        # via ``ensure_reachable()`` once the backoff expires.
        state = coord.host_state(host)
        if state.state == "manual_offline":
            return True
        return (
            state.state == "offline"
            and state.next_probe_at is not None
            and coord.now_epoch() < state.next_probe_at
        )

    def _subscribe_connectivity(self) -> None:
        if self._unsubscribe_connectivity is not None:
            return
        coord = self._coord()
        if coord is None:
            return
        loop = asyncio.get_running_loop()

        def _on_event(event: ConnectivityEvent) -> None:
            if event.kind not in {"recovered", "wake", "manual_offline"}:
                return
            if event.kind == "manual_offline" and event.state == "manual_offline":
                return
            if not loop.is_closed():
                with contextlib.suppress(RuntimeError):
                    loop.call_soon_threadsafe(self._settled.set)

        self._unsubscribe_connectivity = coord.subscribe(_on_event)

    # ── What the routes read ────────────────────────────────────

    @property
    def fetchable(self) -> bool:
        """Whether this checkout has an origin Metabrowser fetches, with a store or not yet.

        True until the origin is read, which a server does in the background: a request
        that arrives first is told the acquisition is on its way.
        """

        return not self._opened or self._fetchable()

    def acquiring(self) -> bool:
        return not self._opened or self._coordinator.running(self._key)

    def refs_location(self) -> GitLocation | None:
        """Where the store's refs are, for the state a kept listing is keyed on."""

        return self._refs_location

    def state(self, *, record: RecordedFreshness | None = None) -> OriginStore | None:
        """The store's state, optionally using a record captured by the caller."""

        origin = self._origin
        if self._opened and origin is None:
            return None
        address = origin.address if origin is not None else None
        session = self.session
        if session is not None:
            fields = session.store_fields(record=record)
            return OriginStore(
                state="ready",
                reason=None,
                detail=None,
                address=address,
                last_fetch_at=fields["last_fetch_at"],
                last_outcome=fields["last_outcome"],
                refreshing=fields["refreshing"],
            )
        failed = self._absent if self._failed_at is not None else None
        if self.acquiring() and failed is None:
            return OriginStore(
                state="acquiring",
                reason=None,
                detail=None,
                address=address,
                last_fetch_at=None,
                last_outcome=None,
                refreshing=True,
            )
        reason: OriginAbsence = self._absent or "not_fetched"
        hint = self._hint
        said = "" if hint is None else f" {hint[:1].upper()}{hint[1:]}."
        return OriginStore(
            state="absent",
            reason=reason,
            detail=ABSENCE_DETAIL[reason] + said,
            address=address,
            last_fetch_at=None,
            last_outcome=None,
            # Tried again now, with why the last try failed still said.
            refreshing=failed is not None and self.acquiring(),
        )

    def health_snapshot(self) -> dict[str, Any] | None:
        """In-memory snapshot for ``GET /api/health``, including pre-adoption state.

        Surfaces ``acquiring``, ``absent`` (with ``reason`` and ``next_retry_at``), and
        ``ready`` (delegating to the adopted :attr:`session`) with zero disk I/O.
        """

        origin_state = self.state()
        if origin_state is None:
            return None
        session = self.session
        if session is not None:
            sync = getattr(session, "_sync_connectivity", None)
            if callable(sync):
                sync()
            return {
                "state": "ready",
                "reason": None,
                "next_retry_at": None,
                "last_fetch_at": origin_state["last_fetch_at"],
                "last_outcome": origin_state["last_outcome"],
                "refreshing": origin_state["refreshing"],
                "consecutive_failures": session.consecutive_failures,
                "last_probe_outcome": session.last_probe_outcome,
                "last_probe_cause": session.last_probe_cause,
                "last_probe_at": session.last_probe_at,
            }
        next_retry_at: str | None = None
        if self._failed_at is not None:
            try:
                remaining = self.retry_due_in()
            except RuntimeError:
                remaining = None
            if remaining is not None:
                next_retry_at = datetime.fromtimestamp(
                    self._wall_time() + remaining, tz=UTC
                ).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {
            "state": origin_state["state"],
            "reason": origin_state["reason"],
            "next_retry_at": next_retry_at,
            "last_fetch_at": None,
            "last_outcome": None,
            "refreshing": origin_state["refreshing"],
            "consecutive_failures": self._failures,
            "last_probe_outcome": None,
            "last_probe_cause": None,
            "last_probe_at": None,
        }

    # ── Opening and acquiring ───────────────────────────────────

    async def open(self) -> None:
        """Read the checkout's origin and adopt the store the cache has, with no network."""

        try:
            origin = await asyncio.to_thread(_read_origin, self.root)
            self._origin = origin
            if origin is not None:
                self._absent = origin.absent
            if origin is not None and origin.source is not None and origin.home is not None:
                from metabrowser.cache.layout import FutureLayoutFormatError

                try:
                    cached = await asyncio.to_thread(_cached, origin.source, origin.home)
                except FutureLayoutFormatError as exc:
                    kind = "configuration" if exc.storage == "configuration" else "cache"
                    log.warning("the checkout's store uses a newer %s format: %s", kind, exc)
                    self._failed(
                        "newer_cache",
                        f"{kind} format {exc.found} is newer than supported {exc.supported}",
                    )
                else:
                    if cached is not None:
                        await self._adopt(cached)
        finally:
            self._opened = True

    def start(self) -> None:
        """Open in the background, acquire a missing store, and keep an open store fresh."""

        self._tasks.append(
            asyncio.create_task(self._start_serving(), name="metabrowser-checkout-store")
        )

    async def _start_serving(self) -> None:
        await self.ensure_open()
        if self._closed or not self._fetchable():
            return
        self._subscribe_connectivity()
        if (
            not self._should_defer_auto()
            and self.session is None
            and self._absent not in _NOT_RETRIED_UNASKED
        ):
            self.request_acquisition()
        await self._keep_fresh()

    async def ensure_open(self) -> None:
        """Open once, whoever asks first: a server's start, or the first route that reads it.

        A one-shot command opens here, at the request that needs the store, so a page
        that never asks about the origin loads none of the cache's modules. A failure to
        read is logged and leaves the checkout with no store, as a plain one has.
        """

        if self._opened:
            return
        async with self._opening:
            if self._opened:
                return
            try:
                await self.open()
            except Exception:
                log.warning("could not open the checkout's store of its origin", exc_info=True)

    async def opened_fetchable(self) -> bool:
        """Open, and say whether this checkout has an origin Metabrowser fetches."""

        await self.ensure_open()
        return self._fetchable()

    def _fetchable(self) -> bool:
        origin = self._origin
        return origin is not None and origin.source is not None and origin.home is not None

    def request_acquisition(self) -> Literal["started", "joined"]:
        """Start the store's first fetch as a background job, or join the one running."""

        if self._coordinator.running(self._key):
            return "joined"
        # It waits for its turn at the store first and takes a network slot itself.
        started = self._coordinator.start(self._key, self._acquire_job, network=False)
        self._pending = True
        return started

    async def _acquire_job(self) -> None:
        origin = self._origin
        assert origin is not None and origin.source is not None and origin.home is not None
        source, home = origin.source, origin.home
        try:
            await self._acquire_outer(source, home)
        finally:
            self._pending = False
            self._settled.set()

    async def _acquire_outer(self, source: GitSource, home: Path) -> None:
        """Wait for any cross-process reservation OUTSIDE StoreTurn, then acquire under it (R10).

        Keeps StoreTurn non-preemptible (``acquisition=True``) so
        ``StoreTurn.read_during_acquisition()`` remains intact, while never blocking
        other store jobs behind a cross-process cold reservation wait.
        """

        from metabrowser.cache.acquire import AcquiringElsewhereError, wait_for_source_reservation
        from metabrowser.cache.layout import FutureLayoutFormatError
        from metabrowser.cache.locks import LockBusyError
        from metabrowser.home import PrivateStorageError, StorageDirectoryError

        for attempt in range(_RESERVATION_RACE_ATTEMPTS):
            if self._closed or self._is_manual_offline():
                return
            try:
                # Another process's cold open is waited out holding neither StoreTurn nor a slot.
                await wait_for_source_reservation(source, home=home)
            except AcquiringElsewhereError:
                log.info("the checkout's store was not acquired: refreshing_elsewhere")
                self._failed("refreshing_elsewhere", None)
                return
            except (LockBusyError, PrivateStorageError, StorageDirectoryError, OSError):
                # The acquisition that follows meets the same condition and reports it.
                log.debug("could not wait for another cold open", exc_info=True)
            if self._closed or self._is_manual_offline():
                return
            # Not background work at the store: a pull request's job that needs this store
            # waits for it and then finds it made, where stopping this would start it again.
            async with store_turn(home, source)(lambda: False, acquisition=True):
                if self.session is not None or self._closed:
                    return
                try:
                    cached = await asyncio.to_thread(_cached, source, home)
                except FutureLayoutFormatError as exc:
                    kind = "configuration" if exc.storage == "configuration" else "cache"
                    self._failed(
                        "newer_cache",
                        f"{kind} format {exc.found} is newer than supported {exc.supported}",
                    )
                    return
                if cached is not None:
                    await self._adopt(cached)
                    return
                if attempt + 1 < _RESERVATION_RACE_ATTEMPTS and await asyncio.to_thread(
                    _reservation_held_elsewhere, source, home
                ):
                    # Another process grabbed the reservation in the narrow race window;
                    # release StoreTurn before waiting again.
                    continue
                await self._acquire(source, home)
                return

    async def _acquire(self, source: GitSource, home: Path) -> None:
        """Acquire the store and adopt it, or record why not. The caller holds the store's turn."""

        from metabrowser.cache import acquire

        remote_url = acquire.remote_url_for(source)
        host_port = host_port_from_url(remote_url)
        coord = self._coord()
        try:
            async with self._coordinator.git_slot():
                published = await acquire_checkout_store(source, home=home, checkout=self.root)
        except CheckoutStoreError as exc:
            log.info("the checkout's store was not acquired: %s", exc.code)
            if (
                coord is not None
                and host_port is not None
                and exc.cause is not None
                and not exc.connectivity_recorded
            ):
                coord.record_failure(host_port[0], exc.cause)
            self._failed(exc.code, exc.hint)
            return
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("acquiring the checkout's store failed")
            self._failed("fetch_failed", None)
            return
        if coord is not None and host_port is not None:
            coord.record_success(host_port[0])
        await self._adopt(published)

    def _failed(self, reason: AcquisitionFailure, hint: str | None) -> None:
        self._absent = reason
        self._hint = hint
        self._failed_at = asyncio.get_running_loop().time()
        self._failed_at_wall = self._wall_time()
        coord = self._coord()
        self._failed_recovery_epoch = coord.recovery_epoch if coord is not None else 0
        self._failures += 1

    def retry_due_in(self) -> float | None:
        """Seconds until the next unasked try of a failed acquisition, honoring wall-clock wake drift (R7).

        Returns ``0.0`` immediately when wall-clock time has passed the backoff delay or
        when :class:`~metabrowser.connectivity.ConnectivityCoordinator` recorded a wake or
        recovery since the failure. Returns ``None`` when nothing has failed or the
        failure is in :data:`_NOT_RETRIED_UNASKED`.
        """

        failed = self._failed_at
        if failed is None or self._absent in _NOT_RETRIED_UNASKED:
            return None
        coord = self._coord()
        if coord is not None and coord.recovery_epoch != self._failed_recovery_epoch:
            return 0.0
        doubled = STORE_IDLE_REFRESH_S * 2 ** min(self._failures - 1, 32)
        delay = min(doubled, ACQUISITION_RETRY_CAP_S)
        mono_elapsed = max(0.0, asyncio.get_running_loop().time() - failed)
        wall_elapsed = (
            max(0.0, self._wall_time() - self._failed_at_wall)
            if self._failed_at_wall is not None
            else 0.0
        )
        elapsed = max(mono_elapsed, wall_elapsed)
        return max(delay - elapsed, 0.0)

    def retry_at(self) -> float | None:
        """When the next unasked try of a failed acquisition is due, on the loop's clock.

        ``STORE_IDLE_REFRESH_S`` after the attempt ended, and twice as long after each
        failure in a row, up to :data:`ACQUISITION_RETRY_CAP_S`, shortened immediately by
        wall-clock sleep/wake drift or connectivity recovery (:meth:`retry_due_in`).
        ``None`` when nothing has failed, and for a failure only a reader's refresh tries
        again (:data:`_NOT_RETRIED_UNASKED`). The timer and a visible page's own ask both
        wait for it; a reader's refresh waits for nothing.
        """

        remaining = self.retry_due_in()
        if remaining is None:
            return None
        return asyncio.get_running_loop().time() + remaining

    async def _adopt(self, published: PublishedSource) -> None:
        from metabrowser.cache.served_mirror import StoreMirror
        from metabrowser.git.process import GitLocation, repository_store_target

        if self.session is not None or self._closed:
            return
        mirror = StoreMirror.from_published(published)
        own = f"{published.store_id}:"

        def owns(subject: GitRevisionSubject) -> bool:
            return subject.identity.startswith(own)

        origin = self._origin
        assert origin is not None and origin.source is not None and origin.home is not None
        session = MirrorSession(
            mirror,
            self._coordinator,
            follow_elsewhere=self._serving,
            store_turn=store_turn(origin.home, origin.source),
            owns=owns,
            connectivity=self._coord(),
        )
        try:
            await session.observe()
        except Exception:
            log.warning("could not read the checkout store's freshness", exc_info=True)
        target = await asyncio.to_thread(repository_store_target, git_dir=published.git_dir)
        # The commit only names the location; the state read is of the store's refs.
        self._refs_location = GitLocation.revision(target, published.default_revision)
        if self._closed:
            return
        self.session = session
        self._absent = None
        self._hint = None
        self._failed_at = None
        self._failed_at_wall = None
        self._failures = 0
        set_origin_session(self.root, session)

    async def _keep_fresh(self) -> None:
        """Try a failed acquisition again when it is due until the store exists, then keep it.

        An origin that could not be reached when the folder opened is asked again no more
        often than a store with no page visible is fetched, and less often each time it
        fails again (:meth:`retry_due_in`). So is a checkout that could not lend: a partial
        clone can be made whole, and one that borrowed objects can repack, and the check
        that refused it reads a few of its files. A failure that is not tried again
        unasked waits here for the acquisition a reader's refresh starts. Under
        ``manual_offline``, sleeps quietly until manual offline is disabled; wakes
        immediately when connectivity recovers or after sleep/wake drift (R7).
        """

        while self.session is None:
            self._settled.clear()
            if self._is_manual_offline():
                await self._settled.wait()
                continue
            if (
                not self._pending
                and self._failed_at is None
                and self._absent not in _NOT_RETRIED_UNASKED
                and not self._should_defer_auto()
            ):
                try:
                    self.request_acquisition()
                except RuntimeError:
                    return
            # While one runs, the last failure's time says nothing of the next try.
            wait = None if self._pending else self.retry_due_in()
            if wait is None and (self._pending or self._failed_at is None):
                # One runs, or was stopped before it began or ended: looked at again
                # after an idle interval, in case its end never arrives.
                wait = STORE_IDLE_REFRESH_S
            try:
                await asyncio.wait_for(self._settled.wait(), wait)
            except TimeoutError:
                # A try that ended in the same loop iteration as the timeout, one a page's
                # own ask started, still times the wait out: its end moved when the next
                # is due, so that is worked out again before anything starts.
                if self._settled.is_set() or self._should_defer_auto():
                    continue
                if self.session is None:
                    try:
                        self.request_acquisition()
                    except RuntimeError:
                        return
            else:
                # Woken by _settled (either an attempt ended or ConnectivityCoordinator
                # signaled wake/recovery/manual_offline cleared): if now immediately due,
                # start the retry without waiting another full idle interval.
                if (
                    self.session is None
                    and not self._pending
                    and not self._should_defer_auto()
                    and self._absent not in _NOT_RETRIED_UNASKED
                    and (self._failed_at is None or self.retry_due_in() == 0.0)
                ):
                    try:
                        self.request_acquisition()
                    except RuntimeError:
                        return
        await self.session.run_idle_refresh()

    # ── Refresh ─────────────────────────────────────────────────

    async def refresh(
        self, purpose: Literal["commit", "page", "refs"] | None, *, retry: bool = False
    ) -> tuple[str, PullJobStart | None]:
        """Answer ``POST /api/source/refresh`` for a folder: fetch the store, or make it.

        With a store it is the store session's answer, as a mirror's. Without one it
        starts or joins the acquisition; a page's own ask starts none before the timer's
        own next try of one that failed (:meth:`retry_due_in`), so a visible page asks a
        failing origin no more often than a hidden one. The second value is how a pull
        request's refresh was answered, which only a commit's fetch asks for.
        """

        if self._is_manual_offline():
            return ("fresh" if purpose == "commit" else "not_due"), None
        session = self.session
        if session is not None:
            if purpose == "commit":
                fetch = session.request_commit_fetch(retry=retry)
                return fetch.refresh, fetch.pull_refresh
            if purpose == "page":
                return await session.page_ask(), None
            if purpose == "refs":
                return session.request_refresh(for_selection=True), None
            return session.request_refresh(), None
        if self._coordinator.running(self._key):
            return "joined", None
        if not self._opened:
            return "joined", None
        if purpose == "page" and self._failed_at is not None:
            remaining = self.retry_due_in()
            if remaining is None or remaining > 0:
                return "not_due", None
        return self.request_acquisition(), None

    async def aclose(self) -> None:
        """Stop the timer and any probe, and leave the working tree served."""

        self._closed = True
        unsubscribe, self._unsubscribe_connectivity = self._unsubscribe_connectivity, None
        if unsubscribe is not None:
            unsubscribe()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        session = self.session
        if session is not None:
            await session.stop_probe()
            if session.served() is not None:
                checkout = checkout_revisions()
                if checkout is not None:
                    await checkout.serve_working_tree()
        set_origin_session(self.root, None)
        set_origin_opener(self.root, None)


# ``0`` (or ``false``, ``no``, ``off``) keeps every application of a folder, a server's
# and a one-shot ``--api``, ``--show``, or ``--ref``, from keeping any store of its
# checkout's origin: the folder is served as one whose origin is on this machine, with
# its own remote-tracking branches listed, nothing is fetched for it, and a refresh asked
# of it is refused as a folder's with no store. The lifespan reads it
# (:func:`lifespan_checkout_store`), so a transcript answers what a served page does.
# A pull request's comparison, which a reader asks a provider plugin for, still makes the
# store and fetches it from the origin (:func:`acquire_checkout_store`); a plugin's
# background work asks :func:`origin_store_wanted` first, as the GitHub plugin's prefetch
# does before it attaches a store for its lists. The test suite sets it, so that no
# server a test starts as a process of its own reaches a repository's origin, which one
# in process reaches through ``remote_url_for``; a test of the store unsets it
# (``tests/conftest.py``, bead mb-i4x0).
ORIGIN_STORE_ENV: Final = "METABROWSER_ORIGIN_STORE"
_OFF: Final = frozenset({"0", "false", "no", "off"})

# Whether the next application lifespan is a server's; see :func:`serve_checkout_store`.
_serving = False


def origin_store_wanted() -> bool:
    """Whether an application keeps a store of its checkout's origin (:data:`ORIGIN_STORE_ENV`)."""

    return os.environ.get(ORIGIN_STORE_ENV, "").strip().lower() not in _OFF


def serve_checkout_store(serving: bool = True) -> None:
    """Say that the next application lifespan serves its folder, so its store is kept fresh.

    A server acquires the store its checkout lacks and fetches it on the idle timer. A
    one-shot ``--show`` or ``--api`` says nothing, so it reads the store the cache has
    and reaches the network only through an explicit ``POST /api/source/refresh``.
    """

    global _serving
    _serving = serving


def _forget_serving() -> None:
    # Choosing a filesystem root starts over; the command that serves it says so again.
    serve_checkout_store(False)


register_root_callback(_forget_serving)


def checkout_store(app: Any) -> CheckoutStore | None:
    """The served checkout's store on *app*, or ``None``: a mirror, or a plain folder."""

    store = getattr(app.state, "checkout_store", None)
    return store if isinstance(store, CheckoutStore) else None


@asynccontextmanager
async def lifespan_checkout_store(app: Any) -> AsyncGenerator[None]:
    """Own the store a folder's server keeps beside its checkout.

    Entered after the refresh coordinator and before the checkout's revisions, so a ref
    named with ``--ref`` finds the store's opener set; a revision read from the store is
    closed, and the folder served again, as the checkout's lifespan is left, while the
    coordinator still runs. A server opens the store in the background, so its
    first page waits for no file read here; a one-shot command opens it at the request
    that reads it (:meth:`CheckoutStore.ensure_open`), so one that never asks about the
    origin loads nothing of the cache. Where :data:`ORIGIN_STORE_ENV` says to keep none,
    no application has a store, whichever command opened it.
    """

    app.state.checkout_store = None
    store: CheckoutStore | None = None
    coordinator = refresh_coordinator(app)
    checkout = checkout_revisions() if mirror_session(app) is None else None
    if checkout is not None and coordinator is not None and origin_store_wanted():
        # Nothing an earlier application in this process kept for the root is this one's.
        set_origin_session(checkout.root, None)
        store = CheckoutStore(
            checkout.root,
            coordinator,
            serving=_serving,
            connectivity=connectivity_coordinator(app) or current_connectivity(),
        )
        app.state.checkout_store = store
        # A switch of what the folder serves opens the store first, so a ref named as
        # the application starts reads the origin's from it.
        set_origin_opener(checkout.root, store.opened_fetchable)
        if _serving:
            store.start()
    try:
        yield
    finally:
        app.state.checkout_store = None
        if store is not None:
            await store.aclose()


__all__ = [
    "ABSENCE_DETAIL",
    "ACQUISITION_RETRY_CAP_S",
    "ORIGIN_STORE_ENV",
    "AcquisitionFailure",
    "CheckoutStore",
    "CheckoutStoreError",
    "OriginAbsence",
    "OriginStore",
    "OriginStoreState",
    "acquire_checkout_store",
    "checkout_store",
    "lifespan_checkout_store",
    "origin_store_wanted",
    "serve_checkout_store",
    "store_turn",
]
