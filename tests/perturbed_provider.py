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
  wrapped provider's own state. It doubles every sequence (provider ``N`` is ``2N``;
  the state-only batch before it is ``2N - 1``) and maps a pinned read or a resume
  cursor back with ``sequence // 2``, so a pin at a state-only version reads the
  provider version before the data, as a provider that commits state first would.
- ``provider_name`` renames the provider in diagnostics, and its observer's own words
  with it, so neither identity nor a provider's vocabulary is pinned.
- ``replay_capacity`` shrinks the provider's change history, in its own batches.
- ``delivery_delay_s`` delays every batch the change iterator delivers.
- ``unavailable`` names the reads that raise `VersionUnavailableError`, as a provider
  does that no longer retains a pinned version or cannot answer at its current one;
  :func:`reads_asking_for` builds the usual predicate. Every assembly retry then fails
  the same way, so a test reaches the host's moved-version outcome
  (`metabrowser/inventory_moved.py`) without racing real changes.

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
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path

from metabrowser.inventory_engine.contract import (
    ChangeBatch,
    ChangeCursor,
    DiagnosticsProjection,
    EngineVersion,
    Freshness,
    InventoryBackend,
    InventoryConfig,
    InventoryHandle,
    PriorityRequest,
    ProjectionResult,
    QueryKind,
    ReadQuery,
    ReadRequest,
    ReadResult,
    RefreshReceipt,
    RefreshRequest,
    VersionUnavailableError,
)


@dataclass(frozen=True, slots=True)
class Perturbation:
    """What a :class:`PerturbedBackend` changes about the provider it wraps."""

    split_batches: bool = False
    provider_name: str | None = None
    replay_capacity: int | None = None
    delivery_delay_s: float = 0.0
    unavailable: Callable[[ReadRequest], bool] | None = None

    def __post_init__(self) -> None:
        if self.provider_name is not None and not self.provider_name:
            raise ValueError("provider_name must not be empty")
        if self.replay_capacity is not None and self.replay_capacity <= 0:
            raise ValueError("replay_capacity must be positive")
        if self.delivery_delay_s < 0:
            raise ValueError("delivery_delay_s must not be negative")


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
        handle = self.handle_type(await self._inner.open(root, config), self._perturbation)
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


class PerturbedHandle:
    """One wrapped handle: translated sequences, renamed diagnostics, and faults."""

    def __init__(self, inner: InventoryHandle, perturbation: Perturbation) -> None:
        self._inner = inner
        self._perturbation = perturbation
        self._read_fault: BaseException | None = None
        self._read_fault_matches: Callable[[ReadRequest], bool] = lambda _request: True
        self._changes_fault: BaseException | None = None
        self._changes_fault_armed = asyncio.Event()
        self._read_gate: asyncio.Event | None = None
        self._read_gate_matches: Callable[[ReadRequest], bool] = lambda _request: True
        self._changes_stop_gate: asyncio.Event | None = None
        self._close_delay_s = 0.0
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
        if request.at_version is not None:
            request = replace(request, at_version=self._inner_version(request.at_version))
        result = await self._inner.read(request)
        version = self._outer_version(result.version)
        return replace(
            result,
            version=version,
            cursor=version.cursor,
            projections=tuple(self._rename(projection) for projection in result.projections),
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
        inner = self._inner.changes(after=inner_after)
        armed = asyncio.ensure_future(self._changes_fault_armed.wait())
        pending: asyncio.Future[ChangeBatch] | None = None
        # Asked to stop by its consumer, rather than ending or failing on its own.
        stopping = False
        try:
            while True:
                self._raise_armed_changes_fault()
                pending = asyncio.ensure_future(anext(inner))
                await asyncio.wait({pending, armed}, return_when=asyncio.FIRST_COMPLETED)
                self._raise_armed_changes_fault()
                try:
                    batch = pending.result()
                except StopAsyncIteration:
                    return
                finally:
                    pending = None
                for delivered in self._delivered(batch):
                    if delivered.cursor.sequence <= floor:
                        continue
                    if self._perturbation.delivery_delay_s:
                        await asyncio.sleep(self._perturbation.delivery_delay_s)
                    self._raise_armed_changes_fault()
                    yield delivered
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

    def _delivered(self, batch: ChangeBatch) -> tuple[ChangeBatch, ...]:
        version = self._outer_version(batch.version)
        whole = replace(batch, version=version, cursor=version.cursor)
        carries_data = (
            batch.dirty_paths or batch.non_file_paths or batch.dirty_queries or batch.all_dirty
        )
        if (
            not self._perturbation.split_batches
            or batch.reset
            or not carries_data
            or batch.version.sequence == 0
        ):
            return (whole,)
        state_version = replace(version, sequence=version.sequence - 1)
        state_only = ChangeBatch(
            cursor=state_version.cursor,
            version=state_version,
            state=replace(batch.state, freshness=Freshness.RECONCILING),
        )
        return (state_only, whole)

    def _outer_sequence(self, sequence: int) -> int:
        return sequence * 2 if self._perturbation.split_batches else sequence

    def _inner_sequence(self, sequence: int) -> int:
        return sequence // 2 if self._perturbation.split_batches else sequence

    def _outer_version(self, version: EngineVersion) -> EngineVersion:
        return replace(version, sequence=self._outer_sequence(version.sequence))

    def _inner_version(self, version: EngineVersion) -> EngineVersion:
        return replace(version, sequence=self._inner_sequence(version.sequence))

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

__all__ = ["Perturbation", "PerturbedBackend", "PerturbedHandle", "reads_asking_for"]
