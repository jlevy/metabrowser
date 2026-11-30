"""A test-only provider that wraps any backend and perturbs its granularity and identity.

The host above the contract was written against one provider, and a second engine finds
the places where it relied on that provider's habits rather than on the contract: fdu
committed a refresh's state change as a version of its own, so one refresh reached the
browser as two envelopes, and its change relay could trail ``refresh()``, so a read
after a refresh saw an older host version than the receipt named. Both are legal
provider behavior. This wrapper reproduces them deterministically over any provider,
the Python one included, so a host fix can be tested without fdu:

- ``split_batches`` delivers every provider batch that carries data as a state-only
  batch followed by the data batch. The state-only batch reports freshness
  ``reconciling``, as fdu's first commit of a refresh did, and the data batch the
  wrapped provider's own state. It doubles every sequence step (provider ``N`` is
  ``2N``) and maps a pinned read or a resume cursor back by the same step. The
  state-only batch's version is one above that of the batch the stream delivered
  before it, or of the cursor it resumed from, and maps back to that provider version,
  since a provider's batch may cover several of its versions: a pin there reads the
  provider before any of the batch's data, and a resume replays all of it, as with a
  provider that commits state first. A stream started without a cursor delivers its
  first batch whole, since the wrapper does not know the provider version before it.
- ``sequence_stride`` multiplies every sequence step again, so sequences that follow
  one another are not consecutive numbers, and ``sequence_offset`` starts the *n*-th
  handle a backend opens *n* times that much higher, so no two handles share a range
  and none starts near zero. A pin or a cursor maps back through both.
- ``coalesce_s`` commits more per version: the batches that arrive within that long of
  the first one are delivered as one, at the last one's version, with every path any
  of them dirtied, as a provider that commits on a timer would. A read can then see a
  version the change stream never names.
- ``max_dirty_paths`` makes a batch that names more paths than this ``all_dirty``
  instead, as a provider with a smaller dirty-path bound than `MAX_CHANGE_PATHS` does.
- ``discovery_all_dirty`` makes every batch that carries data while the provider
  reports ``discovering`` ``all_dirty`` instead, however few paths it names, as a
  provider does whose discovery commits name more than its bound, or nothing narrower.
- ``max_page_rows`` returns at most this many rows on a directory, filtered-tree,
  grouped-tree group, or catalog page, however many the query allowed, and continues the
  rest with a continuation of the wrapper's own, as a provider whose pages stop at a
  bound of their own does. The rest is held for the version it was read at, one-shot, so
  a caller that does not follow every continuation reads an incomplete answer.
- ``provider_name`` renames the provider in diagnostics, and its observer's own words
  with it, so neither identity nor a provider's vocabulary is pinned.
- ``replay_capacity`` shrinks the provider's change history, in its own batches.
- ``delivery_delay_s`` delays every batch the change iterator delivers.
- ``unavailable`` names the reads that raise `VersionUnavailableError`, as a provider
  does that no longer retains a pinned version or cannot answer at its current one;
  :func:`reads_asking_for` builds the usual predicate. Every assembly retry then fails
  the same way, so a test reaches the host's moved-version outcome
  (`metabrowser/inventory_moved.py`) without racing real changes.

:data:`NEUTRAL` combines every granularity and identity perturbation at once, which is
the provider `tests/neutral_provider.py` serves to a whole test run.

Each opened handle also carries a fault seam, so relay recovery can be tested:
:meth:`PerturbedHandle.fail_next_read` and :meth:`PerturbedHandle.fail_changes` raise
a chosen exception, a `BaseException` that is not an `Exception` included, from the
next read or from the change iterator, waking it if it is waiting,
:meth:`PerturbedHandle.hold_reads` makes chosen reads wait at the wrapped provider's door
until released, so a read can still be in flight when its handle fails (a read fault
armed meanwhile applies to the held read once it is released, and
:attr:`PerturbedHandle.read_held` says one has arrived),
:meth:`PerturbedHandle.hold_changes_stop` makes the change iterator, once asked to stop,
wait for the event it returns, as a native change thread that is slow to join does
(:attr:`PerturbedHandle.changes_stopped` is set once it has), and
:meth:`PerturbedHandle.delay_close` makes its close take a while, as a poisoned native
root's join can. :attr:`PerturbedHandle.commands` names each command that reached the
handle, in order. The backend's :meth:`PerturbedBackend.fail_opens` makes its next opens raise, so a
reopen can fail, :meth:`PerturbedBackend.hold_opens` makes its next opens wait until the
event it returns is set, as an open that hangs on a poisoned root does, and
:meth:`PerturbedBackend.delay_opens` makes every open take a while, as a large root's does.

The wrapper changes nothing else: projections, receipts, and states are the wrapped
provider's own, and every perturbation is off by default.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import secrets
from collections import OrderedDict
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Final

from metabrowser.inventory_engine.contract import (
    MAX_CHANGE_PATHS,
    CatalogProjection,
    CatalogQuery,
    ChangeBatch,
    ChangeCursor,
    DiagnosticsProjection,
    DirectoryProjection,
    DirectoryQuery,
    EngineVersion,
    FilteredTreeProjection,
    FilteredTreeQuery,
    Freshness,
    GroupedTreeProjection,
    InventoryBackend,
    InventoryConfig,
    InventoryHandle,
    LifecyclePhase,
    PriorityRequest,
    ProjectionResult,
    QueryKind,
    ReadQuery,
    ReadRequest,
    ReadResult,
    RefreshReceipt,
    RefreshRequest,
    TreeGroupProjection,
    VersionUnavailableError,
    WorkCounters,
)

# A projection whose rows a page bound cuts, and the field that holds them.
type _Paged = DirectoryProjection | FilteredTreeProjection | CatalogProjection
_PAGED_ROWS: Final[dict[type[_Paged], str]] = {
    DirectoryProjection: "entries",
    FilteredTreeProjection: "entries",
    CatalogProjection: "records",
}
# Continuations of the wrapper's own, beside the wrapped provider's opaque ones.
_PAGE_TOKEN_PREFIX: Final = "perturbed-page-"
# Held pages one handle keeps, oldest evicted first; an evicted one is unavailable, as a
# provider that no longer holds a continuation reports it (Consumer Mapping).
_HELD_PAGE_CAPACITY: Final = 256
# The page a continuation of each kind continues.
_PAGE_TYPES: Final[dict[QueryKind, type[_Paged]]] = {
    QueryKind.DIRECTORY: DirectoryProjection,
    QueryKind.FILTERED_TREE: FilteredTreeProjection,
    QueryKind.CATALOG: CatalogProjection,
}


@dataclass(frozen=True, slots=True)
class Perturbation:
    """What a :class:`PerturbedBackend` changes about the provider it wraps."""

    split_batches: bool = False
    provider_name: str | None = None
    replay_capacity: int | None = None
    delivery_delay_s: float = 0.0
    unavailable: Callable[[ReadRequest], bool] | None = None
    sequence_stride: int = 1
    sequence_offset: int = 0
    coalesce_s: float = 0.0
    max_dirty_paths: int | None = None
    discovery_all_dirty: bool = False
    max_page_rows: int | None = None

    def __post_init__(self) -> None:
        if self.provider_name is not None and not self.provider_name:
            raise ValueError("provider_name must not be empty")
        if self.replay_capacity is not None and self.replay_capacity <= 0:
            raise ValueError("replay_capacity must be positive")
        if self.delivery_delay_s < 0:
            raise ValueError("delivery_delay_s must not be negative")
        if self.sequence_stride <= 0:
            raise ValueError("sequence_stride must be positive")
        if self.sequence_offset < 0:
            raise ValueError("sequence_offset must not be negative")
        if self.coalesce_s < 0:
            raise ValueError("coalesce_s must not be negative")
        if self.max_dirty_paths is not None and not 0 < self.max_dirty_paths <= MAX_CHANGE_PATHS:
            raise ValueError(f"max_dirty_paths must be between 1 and {MAX_CHANGE_PATHS}")
        if self.max_page_rows is not None and self.max_page_rows <= 0:
            raise ValueError("max_page_rows must be positive")

    @property
    def step(self) -> int:
        """How far apart the wrapper's sequences are for one provider sequence step."""

        return self.sequence_stride * (2 if self.split_batches else 1)


NEUTRAL: Final = Perturbation(
    provider_name="neutral",
    split_batches=True,
    # Three times the split's own step, so consecutive versions are six apart.
    sequence_stride=3,
    # Far past any sequence a test reaches, so each handle's range is its own.
    sequence_offset=1_000_000,
    # Long enough that a refresh's batches and the discovery batches around it merge,
    # short enough beside the coordinator's reconciling hold (`RECONCILING_HOLD_S`)
    # that a merged batch's split halves still publish as one host change.
    coalesce_s=0.02,
    # fdu's bound: a change that names more paths is all-dirty.
    max_dirty_paths=256,
    # A large tree's discovery commits name more than that bound, so a provider like fdu
    # makes them all-dirty; this does so on the suites' small trees too.
    discovery_all_dirty=True,
    # Smaller than the product suites' fixtures, so most of their pages continue.
    max_page_rows=7,
    delivery_delay_s=0.002,
)
"""Every perturbation of granularity and identity at once: the neutral lane's provider.

Faults, unavailable reads, and a smaller replay history are left off, because each makes
every product test fail by design rather than only one that leans on a provider's habit.
The wrapper passes projections through, so no directory's aggregates are pending, and no
`empty` is unknown, where the wrapped provider has the fact: reporting a fact as unknown
would fail a test that asserts it without finding a host that leans on a habit.
"""


def reads_asking_for(
    *kinds: QueryKind,
    pinned_only: bool = False,
    matching: Callable[[ReadQuery], bool] = lambda _query: True,
) -> Callable[[ReadRequest], bool]:
    """Select the reads that ask for one of *kinds*, only the pinned ones if *pinned_only*.

    *matching* narrows the queries that count, so a test can leave a background reader of
    the same kind, such as the activity tracker's catalog, answering.
    """

    if not kinds:
        raise ValueError("name at least one query kind")
    wanted = frozenset(kinds)

    def selects(request: ReadRequest) -> bool:
        if pinned_only and request.at_version is None:
            return False
        return any(query.kind in wanted and matching(query) for query in request.queries)

    return selects


class PerturbedBackend:
    """Open the wrapped backend's handles behind a :class:`PerturbedHandle`.

    A subclass may name a :class:`PerturbedHandle` subclass as ``handle_type``.
    """

    handle_type: type[PerturbedHandle]

    def __init__(self, inner: InventoryBackend, perturbation: Perturbation) -> None:
        self._inner = inner
        self._perturbation = perturbation
        self.handles: list[PerturbedHandle] = []
        self.opens_attempted = 0
        self._open_faults: list[BaseException] = []
        self._open_gate: asyncio.Event | None = None
        self._open_delay_s = 0.0

    def fail_opens(self, *errors: BaseException) -> None:
        """Make the next ``len(errors)`` opens raise these errors, in order."""

        self._open_faults.extend(errors)

    def delay_opens(self, seconds: float) -> None:
        """Make every open from now on take *seconds* longer before it opens."""

        self._open_delay_s = seconds

    def hold_opens(self) -> asyncio.Event:
        """Make every open from now on wait until the returned event is set.

        A held open ignores cancellation, as a native open that never yields does, so
        only a caller that abandons it is unblocked; setting the event lets each held
        open finish, and a later open is not held.
        """

        gate = asyncio.Event()
        self._open_gate = gate
        return gate

    async def open(self, root: Path, config: InventoryConfig) -> PerturbedHandle:
        self.opens_attempted += 1
        if self._open_delay_s:
            await asyncio.sleep(self._open_delay_s)
        gate = self._open_gate
        if gate is not None:
            if gate.is_set():
                self._open_gate = None
            else:
                await _ignoring_cancellation(gate.wait())
        if self._open_faults:
            raise self._open_faults.pop(0)
        capacity = self._perturbation.replay_capacity
        if capacity is not None and capacity < config.change_queue_size:
            config = replace(config, change_queue_size=capacity)
        offset = self._perturbation.sequence_offset * (len(self.handles) + 1)
        handle = self.handle_type(
            await self._inner.open(root, config), self._perturbation, sequence_offset=offset
        )
        self.handles.append(handle)
        return handle


async def _ignoring_cancellation(waiting: Awaitable[object]) -> None:
    """Wait for *waiting* to the end, however often the caller is cancelled meanwhile."""

    task = asyncio.ensure_future(waiting)
    while True:
        try:
            await asyncio.shield(task)
            return
        except asyncio.CancelledError:
            if task.done():
                raise


def _sum_work(batches: list[ChangeBatch]) -> WorkCounters:
    return WorkCounters(
        **{
            counter.name: sum(getattr(batch.work, counter.name) for batch in batches)
            for counter in fields(WorkCounters)
        }
    )


def _coalesced(batches: list[ChangeBatch]) -> ChangeBatch:
    """*batches*, consecutive in one session, as the one batch at the last one's version.

    The same union the coordinator takes of batches that queue up while it is busy: a
    reset anywhere is a reset, and the paths any batch dirtied are dirty.
    """

    if len(batches) == 1:
        return batches[0]
    latest = batches[-1]
    work = _sum_work(batches)
    if any(batch.reset for batch in batches):
        return ChangeBatch(
            cursor=latest.cursor, version=latest.version, state=latest.state, reset=True, work=work
        )
    dirty_paths = tuple(dict.fromkeys(path for batch in batches for path in batch.dirty_paths))
    all_dirty = any(batch.all_dirty for batch in batches) or len(dirty_paths) > MAX_CHANGE_PATHS
    return ChangeBatch(
        cursor=latest.cursor,
        version=latest.version,
        state=latest.state,
        dirty_paths=() if all_dirty else dirty_paths,
        non_file_paths=()
        if all_dirty
        else tuple(dict.fromkeys(path for batch in batches for path in batch.non_file_paths)),
        dirty_queries=frozenset(query for batch in batches for query in batch.dirty_queries),
        all_dirty=all_dirty,
        work=work,
    )


class _Ended:
    """The wrapped change iterator has finished."""


_ENDED: Final = _Ended()


class PerturbedHandle:
    """One wrapped handle: translated sequences, renamed diagnostics, and faults."""

    def __init__(
        self, inner: InventoryHandle, perturbation: Perturbation, *, sequence_offset: int = 0
    ) -> None:
        self._inner = inner
        self._perturbation = perturbation
        self._sequence_offset = sequence_offset
        self._read_fault: BaseException | None = None
        self._read_fault_matches: Callable[[ReadRequest], bool] = lambda _request: True
        self._changes_fault: BaseException | None = None
        self._changes_fault_armed = asyncio.Event()
        self._read_gate: asyncio.Event | None = None
        self._read_gate_matches: Callable[[ReadRequest], bool] = lambda _request: True
        self._changes_stop_gate: asyncio.Event | None = None
        self._close_delay_s = 0.0
        self._held_pages: OrderedDict[str, tuple[EngineVersion, _Paged]] = OrderedDict()
        self._page_tokens = itertools.count(1)
        # Its own, so a wrapper around this one passes these continuations on to it.
        self._page_prefix = f"{_PAGE_TOKEN_PREFIX}{secrets.token_hex(4)}-"
        self.closed = False
        self.commands: list[str] = []
        self.read_held = asyncio.Event()
        self.changes_stopped = asyncio.Event()

    def delay_close(self, seconds: float) -> None:
        """Make :meth:`close` wait *seconds* before it closes the wrapped handle."""

        self._close_delay_s = seconds

    def fail_next_read(
        self,
        error: BaseException,
        *,
        matching: Callable[[ReadRequest], bool] = lambda _request: True,
    ) -> None:
        """Make the next :meth:`read` that *matching* selects raise *error* instead."""

        self._read_fault = error
        self._read_fault_matches = matching

    def hold_reads(
        self, *, matching: Callable[[ReadRequest], bool] = lambda _request: True
    ) -> asyncio.Event:
        """Make each read that *matching* selects wait for the returned event first."""

        gate = asyncio.Event()
        self._read_gate = gate
        self._read_gate_matches = matching
        return gate

    def hold_changes_stop(self) -> asyncio.Event:
        """Make the change iterator, once asked to stop, wait for the returned event.

        It waits through every cancellation meanwhile, as a native change thread that has
        to join does, so its consumer cannot stop it sooner.
        """

        gate = asyncio.Event()
        self._changes_stop_gate = gate
        return gate

    def fail_changes(self, error: BaseException) -> None:
        """Make the change iterator raise *error* at once, or when it next starts."""

        self._changes_fault = error
        self._changes_fault_armed.set()

    async def read(self, request: ReadRequest) -> ReadResult:
        self.commands.append("read")
        self._raise_read_fault(request)
        gate = self._read_gate
        if gate is not None and self._read_gate_matches(request):
            self.read_held.set()
            await gate.wait()
            self._raise_read_fault(request)
        unavailable = self._perturbation.unavailable
        if unavailable is not None and unavailable(request):
            raise VersionUnavailableError("the perturbed provider made this read unavailable")
        held = {
            query.query_id: query
            for query in request.queries
            if isinstance(query, DirectoryQuery | FilteredTreeQuery | CatalogQuery)
            and query.after is not None
            and query.after.startswith(self._page_prefix)
        }
        inner_request = replace(
            request,
            queries=tuple(query for query in request.queries if query.query_id not in held),
            at_version=None
            if request.at_version is None
            else self._inner_version(request.at_version),
        )
        result = await self._inner.read(inner_request)
        version = self._outer_version(result.version)
        answered = {
            projection.query_id: self._paged(self._rename(projection), version)
            for projection in result.projections
        }
        for query_id, query in held.items():
            answered[query_id] = self._held_page(query, version)
        return replace(
            result,
            version=version,
            cursor=version.cursor,
            projections=tuple(answered[query.query_id] for query in request.queries),
        )

    def _raise_read_fault(self, request: ReadRequest) -> None:
        fault = self._read_fault
        if fault is not None and self._read_fault_matches(request):
            self._read_fault = None
            raise fault

    def changes(self, *, after: ChangeCursor | None) -> AsyncGenerator[ChangeBatch]:
        return self._changes(after=after)

    async def refresh(self, request: RefreshRequest) -> RefreshReceipt:
        self.commands.append("refresh")
        receipt = await self._inner.refresh(request)
        return replace(receipt, version=self._outer_version(receipt.version))

    async def prioritize(self, request: PriorityRequest) -> None:
        self.commands.append("prioritize")
        await self._inner.prioritize(request)

    async def close(self) -> None:
        if self._close_delay_s:
            await asyncio.sleep(self._close_delay_s)
        await self._inner.close()
        self.closed = True

    async def _changes(self, *, after: ChangeCursor | None) -> AsyncGenerator[ChangeBatch]:
        inner_after = (
            None
            if after is None
            else ChangeCursor(session=after.session, sequence=self._inner_sequence(after.sequence))
        )
        # A provider resumed from a state-only cursor replays the batch that state
        # belongs to, whose state-only half the caller has already seen.
        floor = -1 if after is None else after.sequence
        # The provider version the caller has every change up to: the resume cursor's,
        # then each batch's as it passes. A split's state-only half goes just above it.
        seen = None if inner_after is None else inner_after.sequence
        inner = self._inner.changes(after=inner_after)
        armed = asyncio.ensure_future(self._changes_fault_armed.wait())
        pending: asyncio.Future[ChangeBatch] | None = None
        # Asked to stop by its consumer, rather than ending or failing on its own.
        stopping = False
        loop = asyncio.get_running_loop()

        async def take(timeout: float | None) -> ChangeBatch | _Ended | None:
            """The wrapped iterator's next batch, or ``None`` once *timeout* passes first.

            A batch still on its way when the time is up stays awaited for the next
            call, so a coalescing window never cancels the wrapped iterator mid-batch.
            """

            nonlocal pending
            if pending is None:
                pending = asyncio.ensure_future(anext(inner))
            await asyncio.wait(
                {pending, armed}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
            )
            self._raise_armed_changes_fault()
            if not pending.done():
                return None
            taken, pending = pending, None
            try:
                return taken.result()
            except StopAsyncIteration:
                return _ENDED

        try:
            while True:
                self._raise_armed_changes_fault()
                first = await take(None)
                if isinstance(first, _Ended) or first is None:
                    return
                window = [first]
                ended = False
                deadline = loop.time() + self._perturbation.coalesce_s
                while (remaining := deadline - loop.time()) > 0:
                    more = await take(remaining)
                    if more is None:
                        break
                    if isinstance(more, _Ended):
                        ended = True
                        break
                    window.append(more)
                batch = _coalesced(window)
                delivering = self._delivered(batch, previous=seen)
                seen = batch.version.sequence
                for delivered in delivering:
                    if delivered.cursor.sequence <= floor:
                        continue
                    if self._perturbation.delivery_delay_s:
                        await asyncio.sleep(self._perturbation.delivery_delay_s)
                    self._raise_armed_changes_fault()
                    yield delivered
                if ended:
                    return
        except GeneratorExit:
            stopping = True
            raise
        except asyncio.CancelledError:
            task = asyncio.current_task()
            stopping = task is not None and task.cancelling() > 0
            raise
        finally:
            armed.cancel()
            if pending is not None:
                pending.cancel()
                with contextlib.suppress(BaseException):
                    await pending
            close = getattr(inner, "aclose", None)
            if close is not None:
                await close()
            stop_gate = self._changes_stop_gate
            if stopping and stop_gate is not None:
                await _ignoring_cancellation(stop_gate.wait())
            self.changes_stopped.set()

    def _raise_armed_changes_fault(self) -> None:
        fault = self._changes_fault
        if fault is not None:
            self._changes_fault = None
            self._changes_fault_armed.clear()
            raise fault

    def _delivered(self, batch: ChangeBatch, *, previous: int | None) -> tuple[ChangeBatch, ...]:
        """*batch* as the caller sees it; *previous* is the provider version the caller
        has every change up to, the one before the first the batch covers, or ``None``
        when the stream started without a cursor and has delivered nothing yet."""

        limit = self._perturbation.max_dirty_paths
        discovering = (
            self._perturbation.discovery_all_dirty
            and batch.state.phase is LifecyclePhase.DISCOVERING
            and not batch.reset
            and bool(batch.dirty_paths or batch.non_file_paths or batch.dirty_queries)
        )
        if discovering or (limit is not None and len(batch.dirty_paths) > limit):
            batch = replace(batch, dirty_paths=(), non_file_paths=(), all_dirty=True)
        version = self._outer_version(batch.version)
        whole = replace(batch, version=version, cursor=version.cursor)
        carries_data = (
            batch.dirty_paths or batch.non_file_paths or batch.dirty_queries or batch.all_dirty
        )
        if (
            not self._perturbation.split_batches
            or batch.reset
            or not carries_data
            or previous is None
            or previous >= batch.version.sequence
        ):
            return (whole,)
        # Just above the version before the batch, which it maps back to, so a pin or a
        # resume there reads the provider before any of its data, however many provider
        # versions the batch covers or the window coalesced; a version just below the
        # batch's own would map back inside them.
        state_version = replace(version, sequence=self._outer_sequence(previous) + 1)
        state_only = ChangeBatch(
            cursor=state_version.cursor,
            version=state_version,
            state=replace(batch.state, freshness=Freshness.RECONCILING),
        )
        return (state_only, whole)

    def _outer_sequence(self, sequence: int) -> int:
        return self._sequence_offset + sequence * self._perturbation.step

    def _inner_sequence(self, sequence: int) -> int:
        # A cursor below this handle's range came from another handle; the provider
        # answers its session with a reset, so any sequence of its own will do.
        return max(0, sequence - self._sequence_offset) // self._perturbation.step

    def _outer_version(self, version: EngineVersion) -> EngineVersion:
        return replace(version, sequence=self._outer_sequence(version.sequence))

    def _inner_version(self, version: EngineVersion) -> EngineVersion:
        return replace(version, sequence=self._inner_sequence(version.sequence))

    def _paged(
        self, projection: ProjectionResult, version: EngineVersion, *, limit: int | None = None
    ) -> ProjectionResult:
        """*projection* cut to the page bound, its rest held for a continuation of ours."""

        bound = self._perturbation.max_page_rows
        if bound is None:
            return projection
        bound = bound if limit is None else min(bound, limit)
        if isinstance(projection, GroupedTreeProjection):
            return replace(
                projection,
                groups=tuple(
                    self._paged_group(group, version, bound) for group in projection.groups
                ),
            )
        if not isinstance(
            projection, DirectoryProjection | FilteredTreeProjection | CatalogProjection
        ):
            return projection
        field = _PAGED_ROWS[type(projection)]
        rows = getattr(projection, field)
        if len(rows) <= bound:
            return projection
        token = self._hold(replace(projection, **{field: rows[bound:]}), version)
        return replace(projection, **{field: rows[:bound], "next_page": token})

    def _paged_group(
        self, group: TreeGroupProjection, version: EngineVersion, bound: int
    ) -> TreeGroupProjection:
        """A group's first page cut to *bound*; its rest continues as the filtered tree
        the group's continuation does (`GroupedTreeQuery.group_query`)."""

        if len(group.entries) <= bound:
            return group
        rest = FilteredTreeProjection(
            query_id=group.key,
            entries=group.entries[bound:],
            matching_leaves=group.matching_leaves,
            matching_files=group.matching_files,
            matching_bytes=group.matching_bytes,
            next_page=group.next_page,
        )
        return replace(group, entries=group.entries[:bound], next_page=self._hold(rest, version))

    def _hold(self, rest: _Paged, version: EngineVersion) -> str:
        token = f"{self._page_prefix}{next(self._page_tokens)}"
        self._held_pages[token] = (version, rest)
        while len(self._held_pages) > _HELD_PAGE_CAPACITY:
            self._held_pages.popitem(last=False)
        return token

    def _held_page(
        self, query: DirectoryQuery | FilteredTreeQuery | CatalogQuery, version: EngineVersion
    ) -> ProjectionResult:
        """The next page of rows held under *query*'s continuation, read at *version*."""

        assert query.after is not None
        held = self._held_pages.pop(query.after, None)
        if held is None:
            raise VersionUnavailableError("the perturbed provider no longer holds this page")
        held_version, rest = held
        if held_version != version:
            raise VersionUnavailableError("the perturbed provider's page is of another version")
        if not isinstance(rest, _PAGE_TYPES[query.kind]):
            raise ValueError(f"continuation {query.after} does not continue a {query.kind} page")
        return self._paged(replace(rest, query_id=query.query_id), version, limit=query.max_rows)

    def _rename(self, projection: ProjectionResult) -> ProjectionResult:
        name = self._perturbation.provider_name
        if name is None or not isinstance(projection, DiagnosticsProjection):
            return projection
        payload = projection.payload
        # The provider's own words for its observer change with its name, so a host that
        # compared them rather than the typed `watch_state` and `watch_mode` fails here.
        return replace(
            projection,
            payload=replace(
                payload, provider=name, watch_reason=f"{name} observer: {payload.watch_reason}"
            ),
        )


PerturbedBackend.handle_type = PerturbedHandle

__all__ = ["NEUTRAL", "Perturbation", "PerturbedBackend", "PerturbedHandle", "reads_asking_for"]
