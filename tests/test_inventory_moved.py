"""Every inventory consumer answers a read it cannot serve now with one typed outcome.

`metabrowser/inventory_moved.py` defines the three: a moved version and a provider
failure are transient, and a root left unserved is not. A route answers 503 with a
stable body and, where there is one, ``Retry-After``; ``/api/events`` asks for a resync
instead of failing its stream, and so does the event bus for a change it cannot
project; and ``metab --walk`` stops with a typed error. The provider here is the one the
environment selects behind `tests/perturbed_provider.py`, whose ``unavailable``
perturbation makes chosen reads raise `VersionUnavailableError` on every attempt, so
each consumer exhausts its bounded retries deterministically instead of racing real
changes, and whose fault seams fail a read or a root.

The routes run through the real application, its exception handlers included, with
`InProcessClient`, the transport ``metab --api`` uses; the golden that pins the same
outcome through ``metab --api`` is `tests/test_cli_inventory_moved_golden.py`.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, cast

import pytest

from metabrowser import events_route, server
from metabrowser.cli.asgi_client import ApiResponse, InProcessClient, wait_for_index
from metabrowser.events import FsResyncRequired
from metabrowser.events_route import _stream_events, parse_sse_frames
from metabrowser.inventory_engine import runtime as runtime_module
from metabrowser.inventory_engine.contract import (
    CatalogQuery,
    InventoryBackend,
    InventoryClosedError,
    InventoryConfig,
    InventoryContractError,
    LifecyclePhase,
    ObservationKind,
    ProviderFailureError,
    QueryKind,
    ReadQuery,
    ReadRequest,
    RefreshObservation,
    RefreshRequest,
    VersionUnavailableError,
)
from metabrowser.inventory_engine.coordinator import (
    InventoryConsistencyError,
    InventoryNotOpenError,
    InventoryPublicationError,
)
from metabrowser.inventory_engine.seams import ProviderSeams
from metabrowser.inventory_engine.selection import InventoryProvider
from metabrowser.inventory_moved import (
    INVENTORY_RETRY_AFTER_S,
    InventoryOutcome,
    InventoryOutcomeCode,
    inventory_outcome,
)
from tests.golden_harness import run_metab
from tests.inventory_harness import inventory_harness, wait_until_settled
from tests.perturbed_provider import (
    Perturbation,
    PerturbedBackend,
    PerturbedHandle,
    reads_asking_for,
)
from tests.test_inventory_recovery import (
    FAILED_ROOT_REPROBE_S,
    FailingRootBackend,
    failed_root_seams,
    hold_failed_root_schedule,
    serve_failed_root,
)

type ReadSelector = Callable[[ReadRequest], bool]


def build_moved_fixture(root: Path) -> Path:
    """A small tree with several folders and kinds, so every tree route has rows."""

    (root / "docs").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "README.md").write_text("# Moved\n")
    (root / "docs" / "guide.md").write_text("guide\n")
    (root / "docs" / "notes.md").write_text("notes\n")
    (root / "src" / "main.py").write_text("print('moved')\n")
    return root


def route_catalog(query: ReadQuery) -> bool:
    """The ``/api/catalog`` assembly's query, not the activity tracker's narrower one."""

    return isinstance(query, CatalogQuery) and not query.terminal_extensions


# Each consumer and the reads that make it run out of attempts when they always fail.
MOVED_ROUTES: tuple[tuple[str, ReadSelector], ...] = (
    ("/api/tree?depth=2", reads_asking_for(QueryKind.DIRECTORY)),
    ("/api/tree?types=.md&depth=2", reads_asking_for(QueryKind.FILTERED_TREE)),
    ("/api/tree?group_by=type&depth=2", reads_asking_for(QueryKind.GROUPED_TREE)),
    ("/api/catalog", reads_asking_for(QueryKind.CATALOG, matching=route_catalog)),
    ("/api/rollup?path=&depth=0", reads_asking_for(QueryKind.ROLLUP)),
)


def serve_unavailable(monkeypatch: pytest.MonkeyPatch, unavailable: ReadSelector) -> None:
    """Make every runtime the process opens serve its provider behind *unavailable*.

    The application lifespan and ``--walk`` both construct `InventoryRuntime` from a
    provider name, so the sealed factory it calls is the one seam that reaches both.
    """

    real = runtime_module.create_inventory_backend

    def perturbed(
        provider: InventoryProvider | str = InventoryProvider.PYTHON,
        *,
        seams: ProviderSeams | None = None,
    ) -> InventoryBackend:
        return PerturbedBackend(real(provider, seams=seams), Perturbation(unavailable=unavailable))

    monkeypatch.setattr(runtime_module, "create_inventory_backend", perturbed)


def request_settled(root: Path, route: str) -> ApiResponse:
    """Issue *route* through the real application, after discovery, as ``--api`` does."""

    async def run() -> ApiResponse:
        async with InProcessClient(server.app, label="moved") as client:
            settled = await wait_for_index(client)
            assert settled.completed, settled.detail
            return await client.get(route)

    server._set_root_dir(root)
    return asyncio.run(run())


_MOVED = InventoryOutcome(InventoryOutcomeCode.VERSION_MOVED, INVENTORY_RETRY_AFTER_S)
_PROVIDER_FAILED = InventoryOutcome(InventoryOutcomeCode.PROVIDER_FAILED, INVENTORY_RETRY_AFTER_S)


def assert_outcome(response: ApiResponse, code: InventoryOutcomeCode) -> int | None:
    """*response* is the typed 503 for *code*, its header and body agreeing on the hint."""

    assert response.status_code == 503, response.text()
    body = response.json()
    assert body["code"] == code.value
    assert body["error"] == InventoryOutcome(code, body["retry_after_s"]).payload()["error"]
    hint = body["retry_after_s"]
    assert response.headers.get("retry-after") == (None if hint is None else str(hint))
    return hint


def assert_moved(response: ApiResponse) -> None:
    assert assert_outcome(response, InventoryOutcomeCode.VERSION_MOVED) == INVENTORY_RETRY_AFTER_S


@pytest.mark.parametrize(("route", "unavailable"), MOVED_ROUTES, ids=[r for r, _ in MOVED_ROUTES])
def test_a_route_answers_an_exhausted_read_with_a_retryable_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, route: str, unavailable: ReadSelector
) -> None:
    root = build_moved_fixture(tmp_path / "root")
    serve_unavailable(monkeypatch, unavailable)

    assert_moved(request_settled(root, route))


@pytest.mark.parametrize(
    ("route", "kind"),
    (
        ("/api/tree?depth=2", QueryKind.DIRECTORY),
        # A group's continuation pages are filtered trees pinned to the grouped read.
        ("/api/tree?group_by=type&depth=2", QueryKind.FILTERED_TREE),
    ),
)
def test_a_tree_whose_pinned_pages_keep_moving_answers_a_retryable_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, route: str, kind: QueryKind
) -> None:
    """The first page reads; every pinned continuation finds its version gone."""

    root = build_moved_fixture(tmp_path / "root")
    monkeypatch.setattr(server, "INVENTORY_TREE_PAGE_ROWS", 1)
    serve_unavailable(monkeypatch, reads_asking_for(kind, pinned_only=True))

    assert_moved(request_settled(root, route))


def test_the_rollup_still_answers_from_its_unpinned_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only an unpinned failure after the pinned one reaches the 503."""

    root = build_moved_fixture(tmp_path / "root")
    serve_unavailable(monkeypatch, reads_asking_for(QueryKind.ROLLUP, pinned_only=True))

    response = request_settled(root, "/api/rollup?path=&depth=0")
    assert response.status_code == 200, response.text()
    assert response.json()["node"]["total_files"] == 4


def test_an_unaffected_route_still_answers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = build_moved_fixture(tmp_path / "root")
    serve_unavailable(monkeypatch, reads_asking_for(QueryKind.DIRECTORY))

    response = request_settled(root, "/api/tree?types=.md&depth=2")
    assert response.status_code == 200, response.text()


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


def test_an_unassemblable_snapshot_asks_the_stream_to_resync(tmp_path: Path) -> None:
    """The stream sends one resync and ends, attaching no connection, rather than failing
    a response that has already started."""

    root = build_moved_fixture(tmp_path / "root")

    def wrap(backend: InventoryBackend) -> InventoryBackend:
        return PerturbedBackend(
            backend, Perturbation(unavailable=reads_asking_for(QueryKind.DIRECTORY))
        )

    async def run() -> tuple[list[dict[str, str]], int]:
        async with inventory_harness(root, wrap=wrap) as harness:
            frames = await _frames(_stream_events(cast(Any, _StreamRequest(harness.app))))
            return frames, harness.bus.connection_count()

    frames, connections = asyncio.run(run())
    assert [frame["event"] for frame in frames] == ["fs.resync_required"]
    assert json.loads(frames[0]["data"]) == {
        "reason": InventoryOutcomeCode.VERSION_MOVED.value,
        "type": "fs.resync_required",
    }
    assert connections == 0


def test_walk_reports_the_outcome_as_a_typed_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = build_moved_fixture(tmp_path / "root")
    serve_unavailable(monkeypatch, reads_asking_for(QueryKind.DIRECTORY))

    result = run_metab([str(root), "--walk", "--format", "json"])
    assert result.exit_code == 1, result.stdout + result.stderr
    assert result.stdout == ""
    assert result.stderr == f"Error: {_MOVED.message()}\n"


class FailingOnceBackend(PerturbedBackend):
    """The first handle's first read of *kind* reports a provider failure (D14)."""

    def __init__(self, inner: InventoryBackend, kind: QueryKind) -> None:
        super().__init__(inner, Perturbation())
        self._kind = kind

    async def open(self, root: Path, config: InventoryConfig) -> PerturbedHandle:
        handle = await super().open(root, config)
        if len(self.handles) == 1:
            handle.fail_next_read(
                ProviderFailureError("poisoned root"), matching=reads_asking_for(self._kind)
            )
        return handle


def serve_provider_failure(
    monkeypatch: pytest.MonkeyPatch, kind: QueryKind
) -> list[FailingOnceBackend]:
    """Make every runtime the process opens fail its first read of *kind* once.

    The list fills with each backend served, so a case can see the handles it opened.
    """

    real = runtime_module.create_inventory_backend
    served: list[FailingOnceBackend] = []

    def failing(
        provider: InventoryProvider | str = InventoryProvider.PYTHON,
        *,
        seams: ProviderSeams | None = None,
    ) -> InventoryBackend:
        backend = FailingOnceBackend(real(provider, seams=seams), kind)
        served.append(backend)
        return backend

    monkeypatch.setattr(runtime_module, "create_inventory_backend", failing)
    return served


def test_a_provider_failure_answers_a_retryable_503_and_a_reopened_root_the_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read the provider fails is a transient outcome under its own code. The failed
    handle is detached at once, so only the reopened handle can answer the retry."""

    root = build_moved_fixture(tmp_path / "root")
    served = serve_provider_failure(monkeypatch, QueryKind.DIRECTORY)

    async def run() -> tuple[ApiResponse, ApiResponse]:
        async with InProcessClient(server.app, label="failed") as client:
            settled = await wait_for_index(client)
            assert settled.completed, settled.detail
            failed = await client.get("/api/tree?depth=2")
            settled = await wait_for_index(client)
            assert settled.completed, settled.detail
            return failed, await client.get("/api/tree?depth=2")

    server._set_root_dir(root)
    failed, retried = asyncio.run(run())
    assert assert_outcome(failed, InventoryOutcomeCode.PROVIDER_FAILED) == INVENTORY_RETRY_AFTER_S
    assert retried.status_code == 200, retried.text()
    assert len(served[-1].handles) == 2


def test_a_provider_failure_during_the_snapshot_asks_the_stream_to_resync(
    tmp_path: Path,
) -> None:
    root = build_moved_fixture(tmp_path / "root")

    def wrap(backend: InventoryBackend) -> InventoryBackend:
        return FailingOnceBackend(backend, QueryKind.DIRECTORY)

    async def run() -> list[dict[str, str]]:
        async with inventory_harness(root, wrap=wrap) as harness:
            return await _frames(_stream_events(cast(Any, _StreamRequest(harness.app))))

    frames = asyncio.run(run())
    assert [frame["event"] for frame in frames] == ["fs.resync_required"]
    assert json.loads(frames[0]["data"])["reason"] == InventoryOutcomeCode.PROVIDER_FAILED.value


def request_failed_root(root: Path, monkeypatch: pytest.MonkeyPatch, route: str) -> ApiResponse:
    """Issue *route* through the real application once its root is left failed."""

    serve_failed_root(monkeypatch)

    async def run() -> ApiResponse:
        async with InProcessClient(server.app, label="failed-root") as client:
            settled = await wait_for_index(client)
            assert settled.detail == "failed", settled.detail
            return await client.get(route)

    server._set_root_dir(root)
    return asyncio.run(run())


@pytest.mark.parametrize(
    "route",
    [
        "/api/tree?depth=2",
        "/api/tree?group_by=type&depth=2",
        "/api/catalog",
        "/api/rollup?path=&depth=0",
        "/api/recent?window=all",
        "/api/file?path=docs",
    ],
)
def test_a_root_left_failed_answers_unavailable_until_its_reprobe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, route: str
) -> None:
    """Not a 1 s retry forever: the hint is when the failed root next tries to reopen,
    and a folder's file envelope answers the same rather than a degraded render."""

    root = build_moved_fixture(tmp_path / "root")
    response = request_failed_root(root, monkeypatch, route)
    assert assert_outcome(response, InventoryOutcomeCode.UNAVAILABLE) == FAILED_ROOT_REPROBE_S


def test_a_root_left_failed_asks_the_stream_to_resync_as_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = build_moved_fixture(tmp_path / "root")
    hold_failed_root_schedule(monkeypatch)

    async def run() -> list[dict[str, str]]:
        async with inventory_harness(
            root, settle=False, seams=failed_root_seams(), wrap=FailingRootBackend
        ) as harness:
            await wait_until_settled(harness.runtime)
            assert (await harness.runtime.coordinator.checkpoint())[2].phase is (
                LifecyclePhase.FAILED
            )
            return await _frames(_stream_events(cast(Any, _StreamRequest(harness.app))))

    frames = asyncio.run(run())
    assert [frame["event"] for frame in frames] == ["fs.resync_required"]
    assert json.loads(frames[0]["data"])["reason"] == InventoryOutcomeCode.UNAVAILABLE.value


def test_a_change_the_bus_cannot_reread_resyncs_its_connections_at_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unpinned entry read that finds its version gone is not a relay crash: the
    connections the change reaches resync now, rather than after a relay backoff.

    The relay's restart backoff is an hour here, so a resync that arrives within the
    case's bound arrived without a crash, however slowly the case runs.
    """

    monkeypatch.setattr(events_route, "RELAY_RESTART_BACKOFF_S", 3600.0)
    root = build_moved_fixture(tmp_path / "root")
    holder: list[PerturbedBackend] = []

    def wrap(backend: InventoryBackend) -> InventoryBackend:
        holder.append(PerturbedBackend(backend, Perturbation()))
        return holder[-1]

    async def run() -> FsResyncRequired:
        async with inventory_harness(
            root, config=InventoryConfig(watch_mode="off"), wrap=wrap
        ) as harness:
            queue = harness.bus.attach_connection()
            holder[-1].handles[0].fail_next_read(
                VersionUnavailableError("moved during an unpinned read"),
                matching=reads_asking_for(QueryKind.ENTRY),
            )
            (root / "new.md").write_text("new\n")
            await harness.runtime.coordinator.refresh(
                RefreshRequest(
                    observations=(RefreshObservation(path="new.md", kind=ObservationKind.CREATED),)
                )
            )
            # Long before the relay's first backoff, which a crash would wait out.
            async with asyncio.timeout(10):
                while True:
                    event = (await queue.get()).event
                    if isinstance(event, FsResyncRequired):
                        return event

    with caplog.at_level("INFO", logger="metabrowser.events_route"):
        event = asyncio.run(run())
    assert event.reason == InventoryOutcomeCode.VERSION_MOVED.value
    assert "relay crashed" not in caplog.text


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (VersionUnavailableError("moved"), _MOVED),
        (ProviderFailureError("failed"), _PROVIDER_FAILED),
        (InventoryPublicationError("not published"), _PROVIDER_FAILED),
        (InventoryConsistencyError("inconsistent"), _PROVIDER_FAILED),
        (InventoryClosedError("closed"), InventoryOutcome(InventoryOutcomeCode.UNAVAILABLE, None)),
        (
            InventoryNotOpenError("not open"),
            InventoryOutcome(InventoryOutcomeCode.UNAVAILABLE, None),
        ),
    ],
    ids=lambda value: type(value).__name__,
)
def test_each_inventory_error_has_one_outcome(
    error: InventoryContractError, expected: InventoryOutcome
) -> None:
    """Transient outcomes carry the short hint; an inventory nothing will reopen carries
    none, so its answer has no ``Retry-After`` at all."""

    outcome = inventory_outcome(error)
    assert outcome == expected
    assert ("Retry-After" in outcome.headers()) is (outcome.retry_after_s is not None)


def test_every_inventory_error_reaches_a_typed_handler() -> None:
    """The handler is registered for the base class, so no inventory error, one added
    later included, reaches a route as an untyped 500."""

    def subclasses(cls: type[InventoryContractError]) -> set[type[InventoryContractError]]:
        found = set(cls.__subclasses__())
        for subclass in tuple(found):
            found |= subclasses(subclass)
        return found

    handled = server.app.exception_handlers
    for error_type in subclasses(InventoryContractError):
        assert any(cls in handled for cls in error_type.__mro__), error_type
