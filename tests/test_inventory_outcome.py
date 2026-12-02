"""Every inventory consumer answers a read it cannot serve now with one typed outcome.

`metabrowser/inventory_outcome.py` defines the two: a moved version, which a client
retries shortly, and an unavailable inventory, which carries no retry hint. A route
answers 503 with a stable body and, where there is one, ``Retry-After``; ``/api/events``
asks for a resync instead of failing its stream, and so does the event bus for a change
it cannot read again. Each keeps the error's cause where an operator looks for it: an
unavailable inventory is a warning with its traceback, and a moved version is not.

The provider here is the real one behind `FaultingBackend`, which fails the reads a case
names on every attempt, so each consumer exhausts its bounded retries deterministically
instead of racing real changes. The routes run through the real application, its
exception handlers included, with `InProcessClient`, the transport ``metab --api`` uses;
the golden that pins the same outcomes through ``metab --api``, ``--show``, and
``--walk`` is `tests/test_cli_inventory_moved_golden.py`.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable, Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from metabrowser import event_log, home, server
from metabrowser.cli.asgi_client import ApiResponse, InProcessClient, wait_for_index
from metabrowser.events import FsChange, FsResyncRequired, FsUpsert
from metabrowser.events_route import _stream_events, parse_sse_frames
from metabrowser.inventory_engine import runtime as runtime_module
from metabrowser.inventory_engine.contract import (
    CatalogQuery,
    ChangeBatch,
    ChangeCursor,
    InventoryBackend,
    InventoryClosedError,
    InventoryConfig,
    InventoryContractError,
    InventoryHandle,
    ObservationKind,
    PriorityRequest,
    QueryKind,
    ReadQuery,
    ReadRequest,
    ReadResult,
    RefreshObservation,
    RefreshReceipt,
    RefreshRequest,
    VersionUnavailableError,
)
from metabrowser.inventory_outcome import INVENTORY_RETRY_AFTER_S, InventoryOutcome
from tests.inventory_harness import inventory_harness

type ReadSelector = Callable[[ReadRequest], bool]
type ReadFault = Callable[[ReadRequest], InventoryContractError | None]


def build_moved_fixture(root: Path) -> Path:
    """A small tree with several folders and kinds, so every tree route has rows."""

    (root / "docs").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "README.md").write_text("# Moved\n")
    (root / "docs" / "guide.md").write_text("guide\n")
    (root / "docs" / "notes.md").write_text("notes\n")
    (root / "src" / "main.py").write_text("print('moved')\n")
    return root


def reads_asking_for(
    kind: QueryKind,
    *,
    pinned_only: bool = False,
    matching: Callable[[ReadQuery], bool] = lambda _query: True,
) -> ReadSelector:
    """Select the reads that ask for *kind*, only the pinned ones if *pinned_only*.

    *matching* narrows the queries that count, so a case can leave a background reader of
    the same kind, such as the activity tracker's catalog, answering.
    """

    def selects(request: ReadRequest) -> bool:
        if pinned_only and request.at_version is None:
            return False
        return any(query.kind is kind and matching(query) for query in request.queries)

    return selects


def route_catalog(query: ReadQuery) -> bool:
    """The ``/api/catalog`` assembly's query, not the activity tracker's narrower one."""

    return isinstance(query, CatalogQuery) and not query.terminal_extensions


def moved(selected: ReadSelector) -> ReadFault:
    """Fail every read *selected* names as one whose version has moved on."""

    return lambda request: VersionUnavailableError("moved") if selected(request) else None


def closed(selected: ReadSelector) -> ReadFault:
    """Fail every read *selected* names as one on a handle that has closed."""

    return lambda request: InventoryClosedError("closed") if selected(request) else None


def no_fault(_request: ReadRequest) -> InventoryContractError | None:
    return None


@dataclass(slots=True)
class FaultSwitch:
    """The fault every read consults, so a case can arm it after discovery has settled."""

    fault: ReadFault = no_fault


class FaultingBackend:
    """Serve the wrapped backend, failing each read the switch's fault names."""

    def __init__(self, inner: InventoryBackend, switch: FaultSwitch) -> None:
        self._inner = inner
        self._switch = switch

    async def open(self, root: Path, config: InventoryConfig) -> InventoryHandle:
        return _FaultingHandle(await self._inner.open(root, config), self._switch)


class _FaultingHandle:
    def __init__(self, inner: InventoryHandle, switch: FaultSwitch) -> None:
        self._inner = inner
        self._switch = switch

    async def read(self, request: ReadRequest) -> ReadResult:
        error = self._switch.fault(request)
        if error is not None:
            raise error
        return await self._inner.read(request)

    def changes(self, *, after: ChangeCursor | None) -> AsyncIterator[ChangeBatch]:
        return self._inner.changes(after=after)

    async def refresh(self, request: RefreshRequest) -> RefreshReceipt:
        return await self._inner.refresh(request)

    async def prioritize(self, request: PriorityRequest) -> None:
        await self._inner.prioritize(request)

    async def close(self) -> None:
        await self._inner.close()


def serve_faulting(monkeypatch: pytest.MonkeyPatch, fault: ReadFault = no_fault) -> FaultSwitch:
    """Make every runtime the process opens serve its provider behind *fault*.

    The application lifespan, ``--walk``, and the inventory harness all construct
    `InventoryRuntime`, which calls the sealed factory, so the factory is the one seam
    that reaches all three. The switch is returned, so a case can rearm it.
    """

    real = runtime_module.create_inventory_backend
    switch = FaultSwitch(fault)

    def faulting(*args: Any, **kwargs: Any) -> InventoryBackend:
        return FaultingBackend(real(*args, **kwargs), switch)

    monkeypatch.setattr(runtime_module, "create_inventory_backend", faulting)
    return switch


def request_settled(root: Path, route: str) -> ApiResponse:
    """Issue *route* through the real application, after discovery, as ``--api`` does."""

    async def run() -> ApiResponse:
        async with InProcessClient(server.app, label="moved") as client:
            settled = await wait_for_index(client)
            assert settled.completed, settled.detail
            return await client.get(route)

    server._set_root_dir(root)
    return asyncio.run(run())


def assert_outcome(response: ApiResponse, outcome: InventoryOutcome) -> None:
    """*response* is the typed 503 for *outcome*, its header and body agreeing on the hint."""

    assert response.status_code == 503, response.text()
    body = response.json()
    assert body == outcome.payload()
    hint = body.get("retry_after_s")
    assert response.headers.get("retry-after") == (None if hint is None else str(hint))


FAULTS: dict[InventoryOutcome, Callable[[ReadSelector], ReadFault]] = {
    InventoryOutcome.VERSION_MOVED: moved,
    InventoryOutcome.UNAVAILABLE: closed,
}
"""The fault that answers as each outcome, so a case can run under both."""


def assert_logged(
    caplog: pytest.LogCaptureFixture, marker: str, outcome: InventoryOutcome, module: str
) -> None:
    """*module* logged *outcome* in each record whose message holds *marker*.

    A moved version is expected while files change, so it is INFO with no traceback; an
    unavailable inventory is not, so it is a WARNING with the error's traceback.
    """

    records = [record for record in caplog.records if marker in record.getMessage()]
    assert records, caplog.text
    for record in records:
        assert record.module == module
        if outcome is InventoryOutcome.VERSION_MOVED:
            assert (record.levelno, record.exc_info) == (logging.INFO, None)
        else:
            assert record.levelno == logging.WARNING
            assert record.exc_info is not None
            assert isinstance(record.exc_info[1], InventoryClosedError)


@pytest.mark.parametrize(
    ("route", "selected"),
    (
        ("/api/tree?depth=2", reads_asking_for(QueryKind.DIRECTORY)),
        ("/api/catalog", reads_asking_for(QueryKind.CATALOG, matching=route_catalog)),
    ),
    ids=("tree", "catalog"),
)
def test_an_assembly_that_runs_out_of_attempts_answers_a_retryable_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, route: str, selected: ReadSelector
) -> None:
    root = build_moved_fixture(tmp_path / "root")
    serve_faulting(monkeypatch, moved(selected))

    response = request_settled(root, route)
    assert_outcome(response, InventoryOutcome.VERSION_MOVED)
    assert response.headers.get("retry-after") == str(INVENTORY_RETRY_AFTER_S)


def test_a_tree_whose_pinned_pages_keep_moving_answers_a_retryable_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The way the Python provider reaches it: the first page reads, and every pinned
    continuation finds its version gone, through each bounded attempt."""

    root = build_moved_fixture(tmp_path / "root")
    monkeypatch.setattr(server, "INVENTORY_TREE_PAGE_ROWS", 1)
    serve_faulting(monkeypatch, moved(reads_asking_for(QueryKind.DIRECTORY, pinned_only=True)))

    assert_outcome(request_settled(root, "/api/tree?depth=2"), InventoryOutcome.VERSION_MOVED)


def test_a_closed_inventory_answers_unavailable_with_no_retry_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A folder's file envelope reads the inventory too, and answers the typed 503 rather
    than a degraded render; nothing will reopen a closed handle, so no ``Retry-After``."""

    root = build_moved_fixture(tmp_path / "root")
    serve_faulting(monkeypatch, closed(reads_asking_for(QueryKind.ENTRY)))

    response = request_settled(root, "/api/file?path=docs")
    assert_outcome(response, InventoryOutcome.UNAVAILABLE)
    assert "retry-after" not in response.headers


@pytest.fixture
def events(tmp_path: Path) -> Generator[event_log.EventLog]:
    """An event log for the process, so each request is a span it records."""

    state = tmp_path / "state"
    home.ensure_storage_root(state)
    home.ensure_private_directory(state, event_log.EVENTS_DIRECTORY)
    log = event_log.EventLog(state / event_log.EVENTS_DIRECTORY, state)
    with event_log.installed(log):
        yield log
    log.close()


@pytest.mark.parametrize(
    ("route", "kind", "outcome"),
    (
        ("/api/tree?depth=2", QueryKind.DIRECTORY, InventoryOutcome.VERSION_MOVED),
        ("/api/file?path=docs", QueryKind.ENTRY, InventoryOutcome.UNAVAILABLE),
    ),
    ids=("moved", "unavailable"),
)
def test_a_typed_503_keeps_the_error_on_the_request_record_and_in_the_log(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    events: event_log.EventLog,
    route: str,
    kind: QueryKind,
    outcome: InventoryOutcome,
) -> None:
    """The handler consumes the error, so the request's record would end with no cause;
    it carries the one an unhandled error would have left, and the server log keeps the
    traceback of an inventory that is unavailable while the root is served."""

    root = build_moved_fixture(tmp_path / "root")
    serve_faulting(monkeypatch, FAULTS[outcome](reads_asking_for(kind)))

    with caplog.at_level(logging.INFO, logger="metabrowser.server"):
        assert_outcome(request_settled(root, route), outcome)
    assert events.path is not None
    records = [json.loads(line) for line in events.path.read_text("utf-8").splitlines()]
    name = f"GET {route.partition('?')[0]}"
    (ended,) = [record for record in records if record["name"] == name and "outcome" in record]
    assert ended["outcome"] == "failed"
    error_type = (
        VersionUnavailableError
        if outcome is InventoryOutcome.VERSION_MOVED
        else InventoryClosedError
    )
    assert ended["attrs"]["error"].startswith(f"{error_type.__name__}: ")
    assert_logged(caplog, f"answering 503 {outcome.value}", outcome, "server")


class _StreamRequest:
    """The parts of a request `_stream_events` reads."""

    def __init__(self, app: object) -> None:
        self.app = app
        self.query_params: dict[str, str] = {}
        self.headers: dict[str, str] = {}

    async def is_disconnected(self) -> bool:
        return False


async def _frames(stream: AsyncIterator[bytes]) -> list[dict[str, str]]:
    body = b""
    async with asyncio.timeout(10):
        async for chunk in stream:
            body += chunk
    return list(parse_sse_frames(body))


@pytest.mark.parametrize("outcome", InventoryOutcome)
def test_an_unassemblable_snapshot_asks_the_stream_to_resync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    outcome: InventoryOutcome,
) -> None:
    """The stream sends one resync and ends, attaching no connection, rather than failing
    a response that has already started."""

    root = build_moved_fixture(tmp_path / "root")
    switch = serve_faulting(monkeypatch)

    async def run() -> tuple[list[dict[str, str]], int]:
        async with inventory_harness(root) as harness:
            switch.fault = FAULTS[outcome](reads_asking_for(QueryKind.DIRECTORY))
            frames = await _frames(_stream_events(cast(Any, _StreamRequest(harness.app))))
            return frames, harness.bus.connection_count()

    with caplog.at_level(logging.INFO, logger="metabrowser.events_route"):
        frames, connections = asyncio.run(run())
    assert [frame["event"] for frame in frames] == ["fs.resync_required"]
    assert json.loads(frames[0]["data"]) == {
        "reason": outcome.value,
        "type": "fs.resync_required",
    }
    assert connections == 0
    assert_logged(caplog, "requesting resync", outcome, "events_route")


@pytest.mark.parametrize("outcome", InventoryOutcome)
def test_a_change_the_bus_cannot_read_again_resyncs_its_connections_at_once(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    outcome: InventoryOutcome,
) -> None:
    """An entry read that finds its version gone is not a relay crash: the connections
    the change reaches resync now, and the relay goes on to the next change.

    A relay that crashed instead would retry the same change against the same fault, so
    no resync with the outcome's code would arrive in bound, and the log would say so.
    """

    root = build_moved_fixture(tmp_path / "root")
    switch = serve_faulting(monkeypatch)

    async def created(harness: Any, name: str) -> None:
        (root / name).write_text("new\n")
        await harness.runtime.coordinator.refresh(
            RefreshRequest(
                observations=(RefreshObservation(path=name, kind=ObservationKind.CREATED),)
            )
        )

    def upserts(event: object) -> set[str]:
        if not isinstance(event, FsChange):
            return set()
        return {op.entry.path for op in event.ops if isinstance(op, FsUpsert)}

    async def run() -> FsResyncRequired:
        async with inventory_harness(root, config=InventoryConfig(watch_mode="off")) as harness:
            first = harness.bus.attach_connection()
            switch.fault = FAULTS[outcome](reads_asking_for(QueryKind.ENTRY))
            await created(harness, "new.md")
            async with asyncio.timeout(10):
                while not isinstance(event := (await first.get()).event, FsResyncRequired):
                    pass
            switch.fault = no_fault
            second = harness.bus.attach_connection()
            await created(harness, "later.md")
            async with asyncio.timeout(10):
                while "later.md" not in upserts((await second.get()).event):
                    pass
            return event

    with caplog.at_level("INFO", logger="metabrowser.events_route"):
        event = asyncio.run(run())
    assert event.reason == outcome.value
    assert "relay crashed" not in caplog.text
    assert_logged(caplog, "could not project a change", outcome, "events_route")
