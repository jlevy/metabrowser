"""Consumer-agnostic incremental tally progress, progressive caching, and NDJSON responses.

Gives subprocess-backed plugin data hooks a shared primitive for opt-in terminating NDJSON
streams on the same HTTP route as their plain JSON response:

* :class:`ProgressSnapshot` mirrors the browser SDK's ``MetabrowserIndexProgress`` contract
  with strictly numeric/unit measured facts (never free-form visible prose).
* :class:`ProgressReporter` throttles high-rate updates while immediately delivering the
  first positive count, denominator discovery, unit/verb phase transitions, partial result
  batches, and final snapshots.
* :class:`ProgressiveCache` provides a bounded TTL LRU cache with per-key single-flight
  deduplication, separate coalesced progress mailbox and lossless ordered batch/terminal
  delivery, ``fresh=True`` superseding semantics, and synchronous disconnect cleanup.
* :func:`progressive_response` negotiates ``application/json`` versus
  ``application/x-ndjson`` while preserving standard non-2xx HTTP status codes for
  pre-stream validation failures.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import logging
import threading
import time
from collections import OrderedDict, deque
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Final, Protocol, cast

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.responses import Response

log = logging.getLogger(__name__)

NDJSON_MEDIA_TYPE: Final[str] = "application/x-ndjson"
DEFAULT_PROGRESS_INTERVAL_S: Final[float] = 0.12
DEFAULT_CACHE_MAX_ENTRIES: Final[int] = 16
DEFAULT_CACHE_TTL_S: Final[float] = 30.0
DEFAULT_MAX_BUFFERED_BATCHES: Final[int] = 256

_DETAIL_ALLOWED_KEYS: Final[frozenset[str]] = frozenset(
    {"count", "unit", "plural_unit", "pluralUnit"}
)


class _UnsetType:
    """Sentinel distinguishing omitted keyword arguments from explicit ``None``."""


_UNSET: Final = _UnsetType()


type ProgressFrame = dict[str, object]
type PlainCompute[T] = Callable[[], Awaitable[T]]
type ProgressiveCompute[T] = Callable[[ProgressReporter], Awaitable[T]]
type CacheCompute[T] = PlainCompute[T] | ProgressiveCompute[T]
type ErrorMapper = Callable[[Exception], tuple[int, dict[str, object]] | None]
type ProgressiveRunner = (
    Callable[[], AsyncIterator[ProgressFrame]]
    | Callable[[], Awaitable[AsyncIterator[ProgressFrame]]]
)


def _is_non_negative_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _validate_and_normalize_detail(raw: Mapping[str, object]) -> dict[str, object]:
    """Validate a secondary measured-count descriptor (numeric count + unit only)."""
    unknown = set(raw) - _DETAIL_ALLOWED_KEYS
    if unknown:
        names = ", ".join(sorted(str(k) for k in unknown))
        raise ValueError(f"progress detail contains unsupported keys: {names}")
    if "count" not in raw or not _is_non_negative_int(raw["count"]):
        raise ValueError("progress detail 'count' must be a non-negative integer")
    unit = raw.get("unit")
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("progress detail 'unit' must be a non-empty string")
    has_snake = "plural_unit" in raw and raw["plural_unit"] is not None
    has_camel = "pluralUnit" in raw and raw["pluralUnit"] is not None
    if has_snake and has_camel and raw["plural_unit"] != raw["pluralUnit"]:
        raise ValueError("progress detail cannot specify conflicting plural_unit and pluralUnit")
    plural = raw.get("plural_unit") if has_snake else raw.get("pluralUnit")
    if plural is not None and (not isinstance(plural, str) or not plural.strip()):
        raise ValueError("progress detail plural unit must be a non-empty string or None")
    result: dict[str, object] = {"count": raw["count"], "unit": unit}
    if plural is not None:
        result["pluralUnit"] = plural
    return result


@dataclass(frozen=True, slots=True)
class ProgressSnapshot:
    """Measured tally state mirroring the browser SDK's ``MetabrowserIndexProgress``."""

    label: str
    unit: str
    plural_unit: str | None = None
    verb: str | None = None
    count: int = 0
    total: int | None = None
    approximate: bool = False
    show_unit: bool = False
    detail: dict[str, object] | None = None

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("progress label must be a non-empty accessible name")
        if not self.unit.strip():
            raise ValueError("progress unit must be a non-empty string")
        if self.plural_unit is not None and not self.plural_unit.strip():
            raise ValueError("progress plural_unit must be a non-empty string or None")
        if not _is_non_negative_int(self.count):
            raise ValueError("progress count must be a non-negative integer")
        if self.total is not None and not _is_non_negative_int(self.total):
            raise ValueError("progress total must be a non-negative integer or None")
        if self.detail is not None:
            _validate_and_normalize_detail(self.detail)

    def has_measured_fact(self) -> bool:
        """Whether this snapshot carries a measured count, denominator, or detail tally."""
        return (
            self.count > 0 or (self.total is not None and self.total > 0) or self.detail is not None
        )

    def to_json(self) -> dict[str, object]:
        """Serialize to camelCase keys matching ``MetabrowserIndexProgress``."""
        payload: dict[str, object] = {
            "label": self.label,
            "unit": self.unit,
            "count": self.count,
            "approximate": self.approximate,
            "showUnit": self.show_unit,
        }
        if self.plural_unit is not None:
            payload["pluralUnit"] = self.plural_unit
        if self.verb is not None:
            payload["verb"] = self.verb
        if self.total is not None:
            payload["total"] = self.total
        if self.detail is not None:
            payload["detail"] = _validate_and_normalize_detail(self.detail)
        return payload


class _ProgressSink(Protocol):
    def publish_progress(self, snapshot: ProgressSnapshot) -> None: ...

    def publish_batch(self, data: object, progress: ProgressSnapshot | None) -> None: ...


type ProgressSink = _ProgressSink | Callable[[ProgressFrame], None]


class ProgressReporter:
    """Throttled measured-tally reporter for long-running plugin computations.

    Immediately delivers:
    * the first positive count (``count > 0``),
    * denominator discovery (first ``total > 0``),
    * unit or verb phase transitions,
    * partial result batches (:meth:`emit_batch`), and
    * the final snapshot (when ``count >= total`` or via :meth:`flush`).

    Rapid intermediate :meth:`advance` and :meth:`report` updates are coalesced to at most
    one emission per *min_interval_s*.
    """

    __slots__ = (
        "_clock",
        "_emitted_positive_count",
        "_emitted_positive_total",
        "_has_updates",
        "_last_emit_at",
        "_last_emitted",
        "_min_interval_s",
        "_sink",
        "_snapshot",
    )

    def __init__(
        self,
        initial: ProgressSnapshot,
        sink: ProgressSink | None = None,
        *,
        min_interval_s: float = DEFAULT_PROGRESS_INTERVAL_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if min_interval_s < 0:
            raise ValueError("min_interval_s must be non-negative")
        self._snapshot = initial
        self._sink = sink
        self._min_interval_s = min_interval_s
        self._clock = clock
        self._last_emitted: ProgressSnapshot | None = None
        self._last_emit_at: float | None = None
        self._emitted_positive_count = False
        self._emitted_positive_total = False
        self._has_updates = False

    @property
    def snapshot(self) -> ProgressSnapshot:
        """Latest recorded snapshot (whether or not it has cleared the throttle yet)."""
        return self._snapshot

    def set_total(self, total: int | None) -> ProgressSnapshot:
        """Record or clear the known denominator, delivering immediately on first ``total > 0``."""
        updated = replace(self._snapshot, total=total)
        self._apply_snapshot(updated, force=False)
        return updated

    def report(
        self,
        count: int,
        *,
        total: int | None | _UnsetType = _UNSET,
        unit: str | None = None,
        plural_unit: str | None | _UnsetType = _UNSET,
        verb: str | None | _UnsetType = _UNSET,
        approximate: bool | None = None,
        show_unit: bool | None = None,
        detail: dict[str, object] | None | _UnsetType = _UNSET,
    ) -> ProgressSnapshot:
        """Record a measured count and optional phase or denominator updates."""
        current = self._snapshot
        next_unit = current.unit if unit is None else unit
        if isinstance(plural_unit, _UnsetType):
            # Avoid carrying an irregular plural noun across a unit phase transition.
            next_plural = None if next_unit != current.unit else current.plural_unit
        else:
            next_plural = plural_unit
        next_total = current.total if isinstance(total, _UnsetType) else total
        next_verb = current.verb if isinstance(verb, _UnsetType) else verb
        next_approx = current.approximate if approximate is None else approximate
        next_show_unit = current.show_unit if show_unit is None else show_unit
        next_detail = current.detail if isinstance(detail, _UnsetType) else detail
        updated = ProgressSnapshot(
            label=current.label,
            unit=next_unit,
            plural_unit=next_plural,
            verb=next_verb,
            count=count,
            total=next_total,
            approximate=next_approx,
            show_unit=next_show_unit,
            detail=dict(next_detail) if next_detail is not None else None,
        )
        self._apply_snapshot(updated, force=False)
        return updated

    def advance(self, delta: int = 1) -> ProgressSnapshot:
        """Increment ``count`` by *delta* (must be non-negative)."""
        if not _is_non_negative_int(delta):
            raise ValueError("advance delta must be a non-negative integer")
        if delta == 0:
            return self._snapshot
        return self.report(self._snapshot.count + delta)

    def emit_batch(
        self,
        data: object,
        *,
        progress: ProgressSnapshot | None = None,
    ) -> None:
        """Deliver a partial-result batch immediately without throttling."""
        effective = progress if progress is not None else self._snapshot
        if progress is not None:
            self._snapshot = progress
        self._has_updates = True
        now = self._clock()
        self._mark_emitted(effective, now)
        if self._sink is None:
            return
        if callable(self._sink):
            self._sink({"type": "batch", "data": data, "progress": effective.to_json()})
        else:
            self._sink.publish_batch(data, effective)

    def flush(self) -> None:
        """Immediately emit the latest snapshot if progress was updated since the last emission."""
        if not self._has_updates:
            return
        if self._last_emitted == self._snapshot:
            return
        self._emit_progress(self._snapshot, self._clock())

    def _apply_snapshot(self, updated: ProgressSnapshot, *, force: bool) -> None:
        previous = self._snapshot
        self._snapshot = updated
        self._has_updates = True

        if not force and self._last_emitted == updated:
            return

        now = self._clock()
        first_positive_count = updated.count > 0 and not self._emitted_positive_count
        first_positive_total = (
            updated.total is not None and updated.total > 0 and not self._emitted_positive_total
        )
        phase_changed = (
            self._last_emitted is not None
            and (updated.unit != self._last_emitted.unit or updated.verb != self._last_emitted.verb)
        ) or (updated.unit != previous.unit or updated.verb != previous.verb)
        reached_total = (
            updated.total is not None
            and updated.total > 0
            and updated.count >= updated.total
            and (
                self._last_emitted is None
                or self._last_emitted.total != updated.total
                or self._last_emitted.count < updated.total
            )
        )

        immediate = (
            force or first_positive_count or first_positive_total or phase_changed or reached_total
        )
        if not immediate:
            if not updated.has_measured_fact():
                return
            if self._last_emit_at is not None and (now - self._last_emit_at) < self._min_interval_s:
                return

        self._emit_progress(updated, now)

    def _mark_emitted(self, snapshot: ProgressSnapshot, now: float) -> None:
        self._last_emitted = snapshot
        self._last_emit_at = now
        if snapshot.count > 0:
            self._emitted_positive_count = True
        if snapshot.total is not None and snapshot.total > 0:
            self._emitted_positive_total = True

    def _emit_progress(self, snapshot: ProgressSnapshot, now: float) -> None:
        self._mark_emitted(snapshot, now)
        if self._sink is None:
            return
        if callable(self._sink):
            self._sink({"type": "progress", "progress": snapshot.to_json()})
        else:
            self._sink.publish_progress(snapshot)


def _accepts_reporter(fn: Callable[..., Any]) -> bool:
    """Whether *fn* accepts a positional :class:`ProgressReporter` argument."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.VAR_POSITIONAL,
        ):
            return True
    return False


class _BroadcastSignal:
    """Synchronous broadcast wakeup for single-loop asyncio waiters.

    Because callers check flight state and then suspend on :meth:`wait` without an
    intervening ``await``, rotating the ``Event`` on :meth:`notify` wakes every suspended
    waiter and cannot drop a wakeup between a state check and suspension.
    """

    __slots__ = ("_event",)

    def __init__(self) -> None:
        self._event = asyncio.Event()

    def notify(self) -> None:
        event = self._event
        self._event = asyncio.Event()
        event.set()

    async def wait(self) -> None:
        await self._event.wait()


class _ProgressiveFlight[T]:
    """One active or queued computation with a coalesced progress mailbox and ordered batches."""

    def __init__(
        self,
        compute: CacheCompute[T],
        *,
        initial_progress: ProgressSnapshot,
        previous: asyncio.Task[T] | None,
        min_interval_s: float,
        cancel_when_orphaned: bool,
        allow_batch_join: bool,
        max_buffered_batches: int,
        clock: Callable[[], float],
        on_finalize: Callable[[_ProgressiveFlight[T]], None] | None = None,
    ) -> None:
        self._loop = asyncio.get_running_loop()
        self._loop_thread_id = threading.get_ident()
        self._signal = _BroadcastSignal()
        self._on_finalize = on_finalize
        self._finalized = False
        self.started = False
        self.done = False
        self.has_result = False
        self.result: T | None = None
        self.error: BaseException | None = None
        self.can_publish = True

        # Coalesced single-slot progress mailbox with monotonic sequence.
        self.latest_progress: ProgressSnapshot | None = None
        self.progress_seq = 0

        # Ordered batch buffer (lossless for every active subscriber).
        self.emits_batches = False
        self.allow_batch_join = allow_batch_join
        self.can_replay_batches = True
        self._max_buffered_batches = max(1, max_buffered_batches)
        self._batch_base_index = 0
        self._batches: deque[tuple[int, ProgressFrame]] = deque()

        # Active subscribers (both stream iterators and get_or_compute waiters).
        self.cancel_when_orphaned = cancel_when_orphaned
        self.subscribers = 0
        self._next_sub_id = 1
        self._subscriber_batch_cursors: dict[int, int] = {}

        accepts_reporter = _accepts_reporter(compute)
        reporter = ProgressReporter(
            initial_progress,
            self,
            min_interval_s=min_interval_s,
            clock=clock,
        )

        async def _run() -> T:
            try:
                if previous is not None:
                    # Serialize scans for a key even if the earlier scan fails.
                    await asyncio.wait((previous,))
                self.started = True
                if accepts_reporter:
                    value = await cast("ProgressiveCompute[T]", compute)(reporter)
                else:
                    value = await cast("PlainCompute[T]", compute)()
                reporter.flush()
            except BaseException as exc:
                self.error = exc
                self.done = True
                self.finalize()
                self._signal.notify()
                raise
            self.result = value
            self.has_result = True
            self.done = True
            self.finalize()
            self._signal.notify()
            return value

        self.task: asyncio.Task[T] = asyncio.create_task(_run())

    def finalize(self) -> None:
        """Idempotently publish or retire this flight before subscribers wake up."""
        if self._finalized:
            return
        self._finalized = True
        if self._on_finalize is not None:
            self._on_finalize(self)

    def publish_progress(self, snapshot: ProgressSnapshot) -> None:
        if threading.get_ident() != self._loop_thread_id:
            self._loop.call_soon_threadsafe(self._publish_progress_on_loop, snapshot)
            return
        self._publish_progress_on_loop(snapshot)

    def _publish_progress_on_loop(self, snapshot: ProgressSnapshot) -> None:
        self.latest_progress = snapshot
        self.progress_seq += 1
        self._signal.notify()

    def publish_batch(self, data: object, progress: ProgressSnapshot | None) -> None:
        if threading.get_ident() != self._loop_thread_id:
            self._loop.call_soon_threadsafe(self._publish_batch_on_loop, data, progress)
            return
        self._publish_batch_on_loop(data, progress)

    def _publish_batch_on_loop(self, data: object, progress: ProgressSnapshot | None) -> None:
        self.emits_batches = True
        if progress is not None:
            self.latest_progress = progress
            self.progress_seq += 1
        frame: ProgressFrame = {"type": "batch", "data": data}
        if progress is not None:
            frame["progress"] = progress.to_json()
        self._batches.append((self.progress_seq, frame))
        self._compact_batches()
        self._signal.notify()

    def attach_stream_subscriber(self) -> int:
        """Synchronously register a streaming subscriber starting at batch index 0."""
        sub_id = self._next_sub_id
        self._next_sub_id += 1
        self.subscribers += 1
        self._subscriber_batch_cursors[sub_id] = self._batch_base_index
        return sub_id

    def detach_stream_subscriber(self, sub_id: int) -> None:
        """Synchronously remove a streaming subscriber and cancel if orphaned."""
        self._subscriber_batch_cursors.pop(sub_id, None)
        self._compact_batches()
        self._decrement_subscribers()

    def attach_waiter(self) -> None:
        self.subscribers += 1

    def detach_waiter(self) -> None:
        self._decrement_subscribers()

    def _decrement_subscribers(self) -> None:
        self.subscribers = max(0, self.subscribers - 1)
        if (
            self.subscribers == 0
            and self.cancel_when_orphaned
            and not self.done
            and not self.task.done()
        ):
            self.task.cancel()

    def take_batches(
        self, sub_id: int, seen_batch_idx: int
    ) -> tuple[list[ProgressFrame], int, int]:
        """Return unseen ordered batches for *sub_id*, updated cursor, and max batch progress_seq."""
        total_batches = self._batch_base_index + len(self._batches)
        if seen_batch_idx >= total_batches:
            return [], seen_batch_idx, 0
        offset = max(0, seen_batch_idx - self._batch_base_index)
        frames: list[ProgressFrame] = []
        max_seq = 0
        for idx in range(offset, len(self._batches)):
            seq, frame = self._batches[idx]
            frames.append(frame)
            if seq > max_seq:
                max_seq = seq
        new_cursor = total_batches
        self._subscriber_batch_cursors[sub_id] = new_cursor
        self._compact_batches()
        return frames, new_cursor, max_seq

    def _compact_batches(self) -> None:
        """Evict front batches already delivered to every active subscriber when safe."""
        if not self._batches:
            return
        if self.allow_batch_join and len(self._batches) <= self._max_buffered_batches:
            return
        if not self._subscriber_batch_cursors:
            return
        min_cursor = min(self._subscriber_batch_cursors.values())
        drop = min_cursor - self._batch_base_index
        if drop <= 0:
            return
        for _ in range(min(drop, len(self._batches))):
            self._batches.popleft()
            self._batch_base_index += 1
        self.can_replay_batches = False

    async def wait_for_change(self) -> None:
        await self._signal.wait()


def _consume_task_exception[T](task: asyncio.Task[T]) -> None:
    """Retrieve a finished task's exception so asyncio never logs it as unretrieved."""
    if not task.cancelled():
        task.exception()


class ProgressiveCache[T]:
    """Bounded TTL LRU cache with single-flight deduplication and progressive streaming."""

    def __init__(
        self,
        *,
        max_entries: int = DEFAULT_CACHE_MAX_ENTRIES,
        ttl_s: float = DEFAULT_CACHE_TTL_S,
        cancel_when_orphaned: bool = False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        if ttl_s <= 0:
            raise ValueError("ttl_s must be positive")
        self._max_entries = max_entries
        self._ttl_s = ttl_s
        self._default_cancel_when_orphaned = cancel_when_orphaned
        self._clock = clock
        self._items: OrderedDict[tuple[object, ...], tuple[float, T]] = OrderedDict()
        self._in_flight: dict[tuple[object, ...], _ProgressiveFlight[T]] = {}

    def get(self, key: tuple[object, ...]) -> T | None:
        """Return a fresh cached value for *key*, or ``None``."""
        entry = self._items.get(key)
        if entry is None:
            return None
        stamped_at, value = entry
        if self._clock() - stamped_at >= self._ttl_s:
            self._items.pop(key, None)
            return None
        self._items.move_to_end(key)
        return value

    def put(self, key: tuple[object, ...], value: T) -> None:
        """Insert *value* at the MRU end, evicting the oldest entry past capacity."""
        self._items[key] = (self._clock(), value)
        self._items.move_to_end(key)
        while len(self._items) > self._max_entries:
            self._items.popitem(last=False)

    def clear(self) -> None:
        """Drop all cached values and retire publish rights of running flights."""
        for flight in self._in_flight.values():
            flight.can_publish = False
        self._items.clear()
        self._in_flight.clear()

    def _start_shared_flight(
        self,
        key: tuple[object, ...],
        compute: CacheCompute[T],
        *,
        fresh: bool,
        initial_progress: ProgressSnapshot,
        min_interval_s: float,
        cancel_when_orphaned: bool,
        allow_batch_join: bool,
        max_buffered_batches: int,
    ) -> _ProgressiveFlight[T]:
        existing = self._in_flight.get(key)
        if existing is None or (fresh and existing.started):
            if existing is not None:
                existing.can_publish = False
            flight = _ProgressiveFlight(
                compute,
                initial_progress=initial_progress,
                previous=existing.task if existing is not None else None,
                min_interval_s=min_interval_s,
                cancel_when_orphaned=cancel_when_orphaned,
                allow_batch_join=allow_batch_join,
                max_buffered_batches=max_buffered_batches,
                clock=self._clock,
                on_finalize=functools.partial(self._finalize_flight, key),
            )
            self._in_flight[key] = flight
            flight.task.add_done_callback(functools.partial(self._on_task_done, flight))
            return flight
        return existing

    def _start_dedicated_flight(
        self,
        compute: CacheCompute[T],
        *,
        initial_progress: ProgressSnapshot,
        min_interval_s: float,
        cancel_when_orphaned: bool,
        allow_batch_join: bool,
        max_buffered_batches: int,
    ) -> _ProgressiveFlight[T]:
        flight = _ProgressiveFlight(
            compute,
            initial_progress=initial_progress,
            previous=None,
            min_interval_s=min_interval_s,
            cancel_when_orphaned=cancel_when_orphaned,
            allow_batch_join=allow_batch_join,
            max_buffered_batches=max_buffered_batches,
            clock=self._clock,
        )
        flight.can_publish = False
        flight.task.add_done_callback(_consume_task_exception)
        return flight

    async def get_or_compute(
        self,
        key: tuple[object, ...],
        compute: CacheCompute[T],
        *,
        fresh: bool = False,
        initial_progress: ProgressSnapshot | None = None,
        min_interval_s: float = DEFAULT_PROGRESS_INTERVAL_S,
        cancel_when_orphaned: bool | None = None,
    ) -> T:
        """Return cached *key* or coalesce concurrent computations into one flight.

        Accepts either a zero-argument ``compute() -> Awaitable[T]`` or a progressive
        ``compute(reporter: ProgressReporter) -> Awaitable[T]``.
        """
        if not fresh:
            cached = self.get(key)
            if cached is not None:
                return cached
        else:
            self._items.pop(key, None)

        effective_cancel = (
            self._default_cancel_when_orphaned
            if cancel_when_orphaned is None
            else cancel_when_orphaned
        )
        progress_template = (
            initial_progress
            if initial_progress is not None
            else ProgressSnapshot(label="Computing", unit="item")
        )
        flight = self._start_shared_flight(
            key,
            compute,
            fresh=fresh,
            initial_progress=progress_template,
            min_interval_s=min_interval_s,
            cancel_when_orphaned=effective_cancel,
            allow_batch_join=False,
            max_buffered_batches=DEFAULT_MAX_BUFFERED_BATCHES,
        )
        flight.attach_waiter()
        try:
            # A disconnect cancels only this wait; the done callback retrieves any
            # exception even when every caller disconnects.
            await asyncio.wait((flight.task,))
            return flight.task.result()
        finally:
            flight.detach_waiter()

    async def stream(
        self,
        key: tuple[object, ...],
        compute: CacheCompute[T],
        *,
        fresh: bool = False,
        initial_progress: ProgressSnapshot,
        allow_batch_join: bool = False,
        cancel_when_orphaned: bool | None = None,
        share_flight: bool = True,
        min_interval_s: float = DEFAULT_PROGRESS_INTERVAL_S,
        max_buffered_batches: int = DEFAULT_MAX_BUFFERED_BATCHES,
    ) -> AsyncGenerator[ProgressFrame, None]:
        """Yield ``progress``, ``batch``, and terminal ``result`` frames for *key*.

        Re-raises any exception raised by *compute* after draining earlier batches.
        """
        if not fresh:
            cached = self.get(key)
            if cached is not None:
                yield {"type": "result", "data": cached}
                return
        else:
            self._items.pop(key, None)

        effective_cancel = (
            self._default_cancel_when_orphaned
            if cancel_when_orphaned is None
            else cancel_when_orphaned
        )

        flight: _ProgressiveFlight[T]
        if not share_flight:
            flight = self._start_dedicated_flight(
                compute,
                initial_progress=initial_progress,
                min_interval_s=min_interval_s,
                cancel_when_orphaned=effective_cancel,
                allow_batch_join=allow_batch_join,
                max_buffered_batches=max_buffered_batches,
            )
        else:
            existing = self._in_flight.get(key)
            # Never let a mid-flight joiner silently miss earlier batches from an active
            # batch-emitting flight: either replay from batch 0 when enabled and intact,
            # or run a dedicated flight.
            if (
                existing is not None
                and not (fresh and existing.started)
                and existing.emits_batches
                and (
                    not allow_batch_join
                    or not existing.allow_batch_join
                    or not existing.can_replay_batches
                )
            ):
                flight = self._start_dedicated_flight(
                    compute,
                    initial_progress=initial_progress,
                    min_interval_s=min_interval_s,
                    cancel_when_orphaned=effective_cancel,
                    allow_batch_join=allow_batch_join,
                    max_buffered_batches=max_buffered_batches,
                )
            else:
                flight = self._start_shared_flight(
                    key,
                    compute,
                    fresh=fresh,
                    initial_progress=initial_progress,
                    min_interval_s=min_interval_s,
                    cancel_when_orphaned=effective_cancel,
                    allow_batch_join=allow_batch_join,
                    max_buffered_batches=max_buffered_batches,
                )

        sub_id = flight.attach_stream_subscriber()
        seen_batch_idx = 0
        seen_progress_seq = 0
        try:
            while True:
                # 1. Drain ordered batches first so no batch frame is ever dropped.
                batches, seen_batch_idx, batch_progress_seq = flight.take_batches(
                    sub_id, seen_batch_idx
                )
                if batches:
                    if batch_progress_seq > seen_progress_seq:
                        seen_progress_seq = batch_progress_seq
                    for frame in batches:
                        yield frame
                    continue

                # 2. Deliver the latest coalesced progress snapshot if newer than seen.
                if flight.latest_progress is not None and flight.progress_seq > seen_progress_seq:
                    seen_progress_seq = flight.progress_seq
                    yield {"type": "progress", "progress": flight.latest_progress.to_json()}
                    continue

                # 3. Once batches and final progress are drained, emit terminal state.
                if flight.done:
                    if flight.has_result:
                        yield {"type": "result", "data": flight.result}
                        return
                    assert flight.error is not None
                    raise flight.error

                await flight.wait_for_change()
        finally:
            # Synchronous decrement before any await so disconnect cancellation is immediate.
            flight.detach_stream_subscriber(sub_id)

    def _finalize_flight(
        self,
        key: tuple[object, ...],
        flight: _ProgressiveFlight[T],
    ) -> None:
        current = self._in_flight.get(key) is flight
        if flight.has_result and flight.error is None and current and flight.can_publish:
            self.put(key, cast("T", flight.result))
        if current:
            del self._in_flight[key]

    @staticmethod
    def _on_task_done(
        flight: _ProgressiveFlight[T],
        task: asyncio.Task[T],
    ) -> None:
        if not task.cancelled():
            task.exception()
        # Covers cancellation before _run() executed its first step.
        if not flight.done:
            flight.done = True
            if task.cancelled():
                flight.error = asyncio.CancelledError()
        flight.finalize()
        flight._signal.notify()


def _accept_includes_ndjson(accept_header: str) -> bool:
    for raw_part in accept_header.split(","):
        part = raw_part.strip()
        if not part:
            continue
        media, *params = (piece.strip() for piece in part.split(";"))
        if media.lower() != NDJSON_MEDIA_TYPE:
            continue
        rejected = False
        for param in params:
            key, eq, val = param.partition("=")
            if eq and key.strip().lower() == "q":
                try:
                    if float(val.strip()) <= 0.0:
                        rejected = True
                except ValueError:
                    pass
        if not rejected:
            return True
    return False


def request_wants_ndjson(request: Request) -> bool:
    """Return ``True`` when *request* opts into terminating NDJSON streaming."""
    stream_param = request.query_params.get("stream", "").strip().lower()
    if stream_param in {"1", "true"}:
        return True
    return _accept_includes_ndjson(request.headers.get("accept", ""))


def _encode_ndjson_frame(frame: Mapping[str, object]) -> bytes:
    return (json.dumps(frame, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


async def _open_stream(
    runner: ProgressiveRunner | AsyncIterator[ProgressFrame],
) -> AsyncIterator[ProgressFrame]:
    if callable(runner):
        opened = runner()
        if inspect.isawaitable(opened):
            return await opened
        return opened
    return runner


async def _close_async_iterator(iterator: AsyncIterator[ProgressFrame]) -> None:
    aclose = getattr(iterator, "aclose", None)
    if callable(aclose):
        closing = aclose()
        if inspect.isawaitable(closing):
            await closing


async def progressive_response(
    request: Request,
    runner: ProgressiveRunner | AsyncIterator[ProgressFrame],
    *,
    error_mapper: ErrorMapper | None = None,
) -> Response:
    """Serve *runner* as plain JSON or an opt-in terminating ``application/x-ndjson`` stream.

    *runner* is opened (and awaited if async) before any HTTP 200 streaming headers flush,
    so pre-flight validation errors (``400``, ``404``, ``409``, ``503``) return standard
    non-2xx HTTP JSON responses. Failures raised while iterating an active NDJSON stream
    emit a single terminal ``{"type": "error", "status": ..., "error": ...}`` frame.
    """
    from starlette.responses import JSONResponse, StreamingResponse

    class _NDJSONStreamingResponse(StreamingResponse):
        async def stream_response(self, send: Any) -> None:
            try:
                await super().stream_response(send)
            finally:
                aclose = getattr(self.body_iterator, "aclose", None)
                if callable(aclose):
                    closing = aclose()
                    if inspect.isawaitable(closing):
                        await closing

    wants_ndjson = request_wants_ndjson(request)
    try:
        stream = await _open_stream(runner)
    except Exception as exc:
        if error_mapper is not None:
            mapped = error_mapper(exc)
            if mapped is not None:
                status_code, payload = mapped
                return JSONResponse(payload, status_code=status_code)
        raise

    if not wants_ndjson:
        try:
            async for frame in stream:
                frame_type = frame.get("type")
                if frame_type == "result":
                    return JSONResponse(frame.get("data"))
                if frame_type == "error":
                    raw_status = frame.get("status", 500)
                    status = raw_status if isinstance(raw_status, int) else 500
                    error_body = frame.get("error")
                    return JSONResponse(
                        error_body if isinstance(error_body, dict) else {"error": str(error_body)},
                        status_code=status,
                    )
        except Exception as exc:
            if error_mapper is not None:
                mapped = error_mapper(exc)
                if mapped is not None:
                    status_code, payload = mapped
                    return JSONResponse(payload, status_code=status_code)
            raise
        finally:
            await _close_async_iterator(stream)
        raise RuntimeError("progressive stream ended without a terminal result or error frame")

    async def _ndjson_body() -> AsyncIterator[bytes]:
        saw_terminal = False
        try:
            async for frame in stream:
                frame_type = frame.get("type")
                if frame_type in {"result", "error"}:
                    saw_terminal = True
                yield _encode_ndjson_frame(frame)
                if saw_terminal:
                    return
            if not saw_terminal:
                saw_terminal = True
                yield _encode_ndjson_frame(
                    {
                        "type": "error",
                        "status": 500,
                        "error": {
                            "error": "Stream ended without a terminal result",
                            "code": "incomplete_stream",
                        },
                    }
                )
        except Exception as exc:
            if not saw_terminal:
                status_code = 500
                error_body: dict[str, object] = {
                    "error": "Internal server error",
                    "code": "internal_error",
                }
                if error_mapper is not None:
                    mapped = error_mapper(exc)
                    if mapped is not None:
                        status_code, error_body = mapped
                else:
                    log.exception("unhandled error in progressive NDJSON stream")
                saw_terminal = True
                yield _encode_ndjson_frame(
                    {"type": "error", "status": status_code, "error": error_body}
                )
        finally:
            await _close_async_iterator(stream)

    return _NDJSONStreamingResponse(
        _ndjson_body(),
        media_type=NDJSON_MEDIA_TYPE,
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


__all__ = [
    "DEFAULT_CACHE_MAX_ENTRIES",
    "DEFAULT_CACHE_TTL_S",
    "DEFAULT_MAX_BUFFERED_BATCHES",
    "DEFAULT_PROGRESS_INTERVAL_S",
    "NDJSON_MEDIA_TYPE",
    "CacheCompute",
    "ErrorMapper",
    "PlainCompute",
    "ProgressFrame",
    "ProgressReporter",
    "ProgressSink",
    "ProgressSnapshot",
    "ProgressiveCache",
    "ProgressiveCompute",
    "ProgressiveRunner",
    "progressive_response",
    "request_wants_ndjson",
]
