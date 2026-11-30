"""End-to-end tests for filesystem → provider → coordinator → SSE convergence.

A change reaches the provider one of two ways, and each case runs both:

- ``observer``: the provider's own filesystem observer sees it, with nothing else told,
  which is how a change made in an editor reaches the browser;
- ``hint``: observation is off and the host passes a refresh hint through the contract's
  `refresh()`, as the activity tracker does, which the provider verifies against the
  filesystem.

Neither reaches into one provider's watcher, so the suite runs unchanged against any
provider; `test_a_live_change_reaches_an_open_event_stream` follows one all the way to
the frames of `/api/events`.

The cases run against the selected provider and against it behind
`tests/perturbed_provider.py` with each batch split into a `reconciling` state-only batch
and its data, delivered apart, as fdu commits a refresh. They assert convergence and what
each envelope may contain, never how many envelopes a change takes (D8 in
docs/project/architecture/arch-inventory-provider.md): the coordinator publishes a
transient `reconciling` state with the data after it, so neither arm projects a
`capability.update` for one change.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal, cast

import pytest

import metabrowser.events_route as evroute
from metabrowser.events import EventEnvelope, FsChange, FsRemove, FsResyncRequired, FsUpsert
from metabrowser.events_route import _stream_events, parse_sse_frames
from metabrowser.inventory_engine.contract import (
    EntryProjection,
    EntryQuery,
    InventoryBackend,
    ObservationKind,
    ReadRequest,
    RefreshObservation,
    RefreshRequest,
)
from metabrowser.inventory_engine.coordinator import RECONCILING_HOLD_S
from metabrowser.inventory_engine.runtime import default_inventory_config
from tests.inventory_harness import InventoryHarness, inventory_harness
from tests.perturbed_provider import Perturbation, PerturbedBackend

# How long a case waits for the events a change should produce. A native observer
# delivers within its batching delay and a hint at once; this bounds a loaded runner.
_EVENT_TIMEOUT_S = 10.0

type _Wrap = Callable[[InventoryBackend], InventoryBackend] | None
type _Delivery = Literal["observer", "hint"]


def _split(inner: InventoryBackend) -> InventoryBackend:
    # Apart, so the relay sees the state-only half alone, and within the hold.
    return PerturbedBackend(
        inner, Perturbation(split_batches=True, delivery_delay_s=RECONCILING_HOLD_S / 5)
    )


_WRAPS = pytest.mark.parametrize("wrap", [None, _split], ids=["provider", "split"])
_DELIVERIES = pytest.mark.parametrize("delivery", ["observer", "hint"])


class _FakeQuery:
    def __init__(self, data: dict[str, str]) -> None:
        self._data = data

    def get(self, key: str, default: str = "") -> str:
        return self._data.get(key, default)


class _FakeHeaders:
    def __init__(self, data: dict[str, str]) -> None:
        self._data = {key.lower(): value for key, value in data.items()}

    def get(self, key: str, default: str = "") -> str:
        return self._data.get(key.lower(), default)


class _FakeRequest:
    def __init__(
        self,
        *,
        app: object,
        disconnect_after: int | None = None,
    ) -> None:
        self.query_params = _FakeQuery({})
        self.headers = _FakeHeaders({})
        self.app = app
        self._is_disconnected_call_count = 0
        self._disconnect_after = disconnect_after

    async def is_disconnected(self) -> bool:
        self._is_disconnected_call_count += 1
        return bool(
            self._disconnect_after is not None
            and self._is_disconnected_call_count > self._disconnect_after
        )


async def _drain_sse(stream: AsyncIterator[bytes], *, max_records: int) -> list[dict[str, str]]:
    buffer = b""
    out: list[dict[str, str]] = []
    async for chunk in stream:
        buffer += chunk
        while b"\n\n" in buffer:
            head, _, buffer = buffer.partition(b"\n\n")
            for record in parse_sse_frames(head + b"\n\n"):
                out.append(record)
                if len(out) >= max_records:
                    return out
    return out


def _build_tree(root: Path) -> None:
    (root / "file_a.log").write_bytes(b"a" * 50)
    (root / "sub1").mkdir()
    (root / "sub1" / "file_b.log").write_bytes(b"b" * 100)


def _config(delivery: _Delivery) -> Any:
    """The provider's own observer for ``observer``; none for ``hint``, so the hint is the
    only way the change can arrive."""

    return replace(
        default_inventory_config(), watch_mode="auto" if delivery == "observer" else "off"
    )


def _upserted(envelopes: list[EventEnvelope]) -> set[str]:
    return {
        operation.entry.path
        for envelope in envelopes
        if isinstance(envelope.event, FsChange)
        for operation in envelope.event.ops
        if isinstance(operation, FsUpsert)
    }


def _removed(envelopes: list[EventEnvelope]) -> set[str]:
    return {
        operation.path
        for envelope in envelopes
        if isinstance(envelope.event, FsChange)
        for operation in envelope.event.ops
        if isinstance(operation, FsRemove)
    }


async def _observe_change(
    harness: InventoryHarness,
    change: Callable[[], object],
    *,
    delivery: _Delivery,
    hint: RefreshObservation,
    expected_upserts: frozenset[str] = frozenset(),
    expected_removes: frozenset[str] = frozenset(),
) -> list[EventEnvelope]:
    """Make *change* with a connection attached and collect its events until they hold
    *expected_upserts* and *expected_removes*.

    The ``hint`` delivery then refreshes *hint*; the ``observer`` delivery tells the
    provider nothing. A resync would satisfy neither, so it fails the case.
    """

    queue = harness.bus.attach_connection()
    try:
        change()
        if delivery == "hint":
            await harness.runtime.coordinator.refresh(RefreshRequest(observations=(hint,)))
        events: list[EventEnvelope] = []
        async with asyncio.timeout(_EVENT_TIMEOUT_S):
            while not (
                expected_upserts <= _upserted(events) and expected_removes <= _removed(events)
            ):
                envelope = await queue.get()
                assert not isinstance(envelope.event, FsResyncRequired), envelope
                events.append(envelope)
        while not queue.empty():
            events.append(queue.get_nowait())
        return events
    finally:
        harness.bus.detach_connection(queue)


async def _root_totals(harness: InventoryHarness) -> tuple[int | None, int | None]:
    read = await harness.runtime.coordinator.read(
        ReadRequest(queries=(EntryQuery(query_id="root", path=""),))
    )
    projection = read.result.projection("root")
    assert isinstance(projection, EntryProjection)
    assert projection.entry is not None
    return projection.entry.total_files, projection.entry.total_size


def test_fresh_connect_no_replay_flood(tmp_path: Path) -> None:
    _build_tree(tmp_path)
    for index in range(20):
        directory = tmp_path / f"d{index}"
        directory.mkdir()
        (directory / "x.log").write_bytes(b"x")

    async def run() -> tuple[list[str], int]:
        async with inventory_harness(tmp_path) as harness:
            original = evroute.HEARTBEAT_INTERVAL_S
            try:
                evroute.HEARTBEAT_INTERVAL_S = 0.05  # type: ignore[assignment]
                request = _FakeRequest(app=harness.app, disconnect_after=1)
                records = await _drain_sse(_stream_events(cast(Any, request)), max_records=3)
            finally:
                evroute.HEARTBEAT_INTERVAL_S = original  # type: ignore[assignment]
            events = [record["event"] for record in records]
            return events, sum(event == "fs.change" for event in events)

    events, change_count = asyncio.run(run())
    assert events[0] == "fs.snapshot"
    assert change_count == 0


@_DELIVERIES
@_WRAPS
def test_touch_existing_file_emits_one_upsert_path(
    tmp_path: Path, wrap: _Wrap, delivery: _Delivery
) -> None:
    _build_tree(tmp_path)

    async def run() -> tuple[set[str], set[str]]:
        async with inventory_harness(tmp_path, config=_config(delivery), wrap=wrap) as harness:
            envelopes = await _observe_change(
                harness,
                lambda: (tmp_path / "file_a.log").write_bytes(b"a" * 75),
                delivery=delivery,
                hint=RefreshObservation(path="file_a.log", kind=ObservationKind.MODIFIED),
                expected_upserts=frozenset({"file_a.log"}),
            )
            return _upserted(envelopes), {envelope.event.type for envelope in envelopes}

    upserts, event_types = asyncio.run(run())
    assert "file_a.log" in upserts
    assert "fs.change" in event_types
    assert event_types <= {"fs.change", "catalog.change"}


@_DELIVERIES
@_WRAPS
def test_mkdir_with_files_reconciles_subtree_and_root_totals(
    tmp_path: Path, wrap: _Wrap, delivery: _Delivery
) -> None:
    _build_tree(tmp_path)
    expected = frozenset({"", "newdir", "newdir/x.txt", "newdir/nested", "newdir/nested/y.txt"})

    def make() -> None:
        new_dir = tmp_path / "newdir"
        new_dir.mkdir()
        (new_dir / "x.txt").write_bytes(b"x" * 10)
        (new_dir / "nested").mkdir()
        (new_dir / "nested" / "y.txt").write_bytes(b"y" * 20)

    async def run() -> tuple[set[str], tuple[int | None, int | None]]:
        async with inventory_harness(tmp_path, config=_config(delivery), wrap=wrap) as harness:
            envelopes = await _observe_change(
                harness,
                make,
                delivery=delivery,
                hint=RefreshObservation(path="newdir", kind=ObservationKind.CREATED),
                expected_upserts=expected,
            )
            return _upserted(envelopes), await _root_totals(harness)

    upserts, root_totals = asyncio.run(run())
    assert expected <= upserts
    assert root_totals == (4, 180)


@_DELIVERIES
@_WRAPS
def test_rm_file_emits_remove_and_updates_root(
    tmp_path: Path, wrap: _Wrap, delivery: _Delivery
) -> None:
    _build_tree(tmp_path)

    async def run() -> tuple[set[str], tuple[int | None, int | None]]:
        async with inventory_harness(tmp_path, config=_config(delivery), wrap=wrap) as harness:
            envelopes = await _observe_change(
                harness,
                (tmp_path / "file_a.log").unlink,
                delivery=delivery,
                hint=RefreshObservation(path="file_a.log", kind=ObservationKind.DELETED),
                expected_removes=frozenset({"file_a.log"}),
            )
            return _removed(envelopes), await _root_totals(harness)

    removed, root_totals = asyncio.run(run())
    assert "file_a.log" in removed
    assert root_totals == (1, 100)


@_DELIVERIES
@_WRAPS
def test_rm_directory_coalesces_descendant_removals(
    tmp_path: Path, wrap: _Wrap, delivery: _Delivery
) -> None:
    """A removed directory and its descendants leave in one envelope, never half removed.

    The count of envelopes is the provider's and the relay's; what D8 forbids is a
    published version in which ``sub1`` is gone but a descendant remains.
    """

    _build_tree(tmp_path)

    async def run() -> tuple[list[set[str]], set[str]]:
        async with inventory_harness(tmp_path, config=_config(delivery), wrap=wrap) as harness:
            envelopes = await _observe_change(
                harness,
                lambda: shutil.rmtree(tmp_path / "sub1"),
                delivery=delivery,
                hint=RefreshObservation(path="sub1", kind=ObservationKind.DELETED),
                expected_removes=frozenset({"sub1", "sub1/file_b.log"}),
            )
            changes = [
                envelope.event
                for envelope in envelopes
                if isinstance(envelope.event, FsChange)
                and any(isinstance(operation, FsRemove) for operation in envelope.event.ops)
            ]
            per_change = [
                {operation.path for operation in change.ops if isinstance(operation, FsRemove)}
                for change in changes
            ]
            return per_change, _removed(envelopes)

    per_change, removed = asyncio.run(run())
    assert {"sub1", "sub1/file_b.log"} <= removed
    removing_root = [paths for paths in per_change if "sub1" in paths]
    assert removing_root
    assert all("sub1/file_b.log" in paths for paths in removing_root)


def _written_size(records: list[dict[str, str]], path: str) -> int | None:
    """The size the newest `fs.change` among *records* upserts *path* with, if any does."""

    sizes = [
        operation["entry"]["size"]
        for record in records
        if record["event"] == "fs.change"
        for operation in json.loads(record["data"])["ops"]
        if operation["op"] == "upsert" and operation["entry"]["path"] == path
    ]
    return sizes[-1] if sizes else None


@_WRAPS
def test_a_live_change_reaches_an_open_event_stream(tmp_path: Path, wrap: _Wrap) -> None:
    """A file written while `/api/events` is open reaches its frames through the
    provider's own observer: the whole path a browser depends on, with no hint.

    The file is written once the snapshot frame has arrived, which is when the
    connection's queue is attached; its upsert may come in more than one change, as an
    observer can see the creation before the content, so the case waits for the size
    the file ends with.
    """

    _build_tree(tmp_path)
    target = tmp_path / "sub1" / "written.log"

    async def run() -> list[dict[str, str]]:
        async with inventory_harness(tmp_path, config=_config("observer"), wrap=wrap) as harness:
            frames = _stream_events(cast(Any, _FakeRequest(app=harness.app)))
            records: list[dict[str, str]] = []
            buffer = b""
            try:
                async with asyncio.timeout(_EVENT_TIMEOUT_S):
                    while _written_size(records, "sub1/written.log") != 7:
                        buffer += await anext(frames)
                        complete, _, buffer = buffer.rpartition(b"\n\n")
                        if complete:
                            records.extend(parse_sse_frames(complete + b"\n\n"))
                        if records and not target.exists():
                            target.write_bytes(b"w" * 7)
            finally:
                await cast(Any, frames).aclose()
            return records

    records = asyncio.run(run())
    assert records[0]["event"] == "fs.snapshot"
    assert "fs.resync_required" not in {record["event"] for record in records}
