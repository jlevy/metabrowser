"""Tests for the Python core progressive tally platform.

Covers ``TimedGZipMiddleware`` NDJSON streaming exemption, ``ProgressSnapshot`` and
``ProgressReporter`` throttling invariants, ``ProgressiveCache`` concurrency/superseding/
disconnect semantics, ``progressive_response`` HTTP negotiation, NUL-delimited subprocess
and Git streaming, and ``metab api`` NDJSON decoding and normalization.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route
from starlette.testclient import TestClient
from starlette.types import Message

from metabrowser import server_timing
from metabrowser.cli.api_cli import (  # pyright: ignore[reportPrivateUsage]
    _echo_envelope,
    _emit_api_response,
)
from metabrowser.cli.asgi_client import ApiResponse, InProcessClient
from metabrowser.errors import CLIError
from metabrowser.git.process import (
    GitLocation,
    GitOutputTooLargeError,
    stream_git_nul_tokens,
)
from metabrowser.normalize import NormalizeContext
from metabrowser.plugin_api import (
    ProgressiveCache,
    ProgressReporter,
    ProgressSnapshot,
    ToolExecutionError,
    progressive_response,
    request_wants_ndjson,
    run_bounded_tool,
    stream_bounded_tool_lines,
    stream_bounded_tool_tokens,
)
from tests.required_tools import require_git


class _ManualClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# ── 1. TimedGZipMiddleware NDJSON exemption ───────────────────────────


@pytest.mark.parametrize(
    "content_type",
    ["application/x-ndjson", "APPLICATION/X-NDJSON; charset=utf-8"],
)
def test_timed_gzip_delivers_ndjson_chunk_before_second_chunk_is_produced(
    content_type: str,
) -> None:
    """Chunk 1 must reach the ASGI sink before chunk 2 is produced, even under gzip."""
    gate = asyncio.Event()
    delivered: list[bytes] = []

    async def handler(_request: Request) -> StreamingResponse:
        async def body() -> AsyncIterator[bytes]:
            yield b'{"type":"progress","progress":{"count":1}}\n'
            await gate.wait()
            yield b'{"type":"result","data":{"done":true}}\n'

        return StreamingResponse(body(), media_type=content_type)

    app = Starlette(
        routes=[Route("/stream", handler)],
        middleware=[
            Middleware(server_timing.TimedGZipMiddleware, minimum_size=16, compresslevel=6),
        ],
    )

    async def exercise() -> None:
        response_headers: dict[str, str] = {}

        async def receive() -> Message:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = message.get("headers")
                assert isinstance(raw_headers, list)
                for key, val in raw_headers:
                    response_headers[key.decode("latin-1").lower()] = val.decode("latin-1")
            elif message["type"] == "http.response.body":
                chunk = message.get("body", b"")
                assert isinstance(chunk, bytes)
                if chunk:
                    delivered.append(chunk)
                    if len(delivered) == 1:
                        # Only release chunk 2 once chunk 1 has actually flushed!
                        gate.set()

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.5"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/stream",
            "raw_path": b"/stream",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"remote.example"), (b"accept-encoding", b"gzip")],
            # Non-loopback client ensures delivery.gzip_wanted(scope) is True.
            "client": ("198.51.100.42", 54321),
            "server": ("remote.example", 80),
        }
        await asyncio.wait_for(app(scope, receive, send), timeout=5.0)
        assert "content-encoding" not in response_headers
        assert delivered == [
            b'{"type":"progress","progress":{"count":1}}\n',
            b'{"type":"result","data":{"done":true}}\n',
        ]

    asyncio.run(exercise())


# ── 2. ProgressSnapshot & ProgressReporter ────────────────────────────


def test_progress_snapshot_serialization_and_validation() -> None:
    minimal = ProgressSnapshot(label="Graphing files", unit="file")
    assert minimal.to_json() == {
        "label": "Graphing files",
        "unit": "file",
        "count": 0,
        "approximate": False,
        "showUnit": False,
    }
    assert "pluralUnit" not in minimal.to_json()
    assert "verb" not in minimal.to_json()
    assert "total" not in minimal.to_json()
    assert "detail" not in minimal.to_json()

    # Empty verb ("") is preserved for SoftSchema-style no-verb tallies.
    no_verb = ProgressSnapshot(
        label="Indexing records",
        unit="record",
        plural_unit="records",
        verb="",
        count=18,
        total=50,
        show_unit=True,
        detail={"count": 3, "unit": "match", "plural_unit": "matches"},
    )
    assert no_verb.to_json() == {
        "label": "Indexing records",
        "unit": "record",
        "pluralUnit": "records",
        "verb": "",
        "count": 18,
        "total": 50,
        "approximate": False,
        "showUnit": True,
        "detail": {"count": 3, "unit": "match", "pluralUnit": "matches"},
    }

    # Reject free-form prose keys or negative numbers in detail/count.
    with pytest.raises(ValueError, match="unsupported keys"):
        ProgressSnapshot(
            label="Searching",
            unit="file",
            detail={"count": 1, "unit": "match", "message": "Scanning..."},
        )
    with pytest.raises(ValueError, match="non-negative"):
        ProgressSnapshot(label="Searching", unit="file", count=-1)


def test_progress_reporter_throttling_and_immediate_milestones() -> None:
    clock = _ManualClock()
    frames: list[dict[str, object]] = []
    initial = ProgressSnapshot(
        label="Scanning commits",
        unit="commit",
        verb="scanned",
        show_unit=True,
    )
    reporter = ProgressReporter(initial, frames.append, min_interval_s=0.12, clock=clock)

    # Tier 1 buffered case: flush with zero updates emits nothing.
    reporter.flush()
    assert frames == []

    # 1. Denominator discovery (first total > 0) emits immediately.
    reporter.set_total(100)
    assert len(frames) == 1
    assert frames[-1]["progress"] == {
        "label": "Scanning commits",
        "unit": "commit",
        "verb": "scanned",
        "count": 0,
        "total": 100,
        "approximate": False,
        "showUnit": True,
    }

    # 2. First count > 0 emits immediately even at t+0.01s.
    clock.advance(0.01)
    reporter.advance()
    assert len(frames) == 2
    p1 = frames[-1]["progress"]
    assert isinstance(p1, dict) and p1["count"] == 1

    # 3. High-rate intermediate advances inside min_interval_s are throttled.
    for _ in range(50):
        clock.advance(0.001)
        reporter.advance()
    assert len(frames) == 2
    assert reporter.snapshot.count == 51

    # Once min_interval_s elapses, next advance emits.
    clock.advance(0.12)
    reporter.advance()
    assert len(frames) == 3
    p2 = frames[-1]["progress"]
    assert isinstance(p2, dict) and p2["count"] == 52

    # 4. Unit/verb phase transition emits immediately and clears stale plural_unit.
    clock.advance(0.01)
    reporter.report(
        10,
        total=20,
        unit="file",
        plural_unit="files_custom",
        verb="graphed",
    )
    assert len(frames) == 4
    p3 = frames[-1]["progress"]
    assert isinstance(p3, dict) and p3["unit"] == "file" and p3["pluralUnit"] == "files_custom"

    clock.advance(0.01)
    reporter.report(1, unit="symbol", verb="indexed")
    assert len(frames) == 5
    p4 = frames[-1]["progress"]
    assert isinstance(p4, dict) and p4["unit"] == "symbol" and "pluralUnit" not in p4

    # 5. emit_batch delivers immediately without throttling.
    clock.advance(0.001)
    reporter.emit_batch(["hit-1", "hit-2"])
    assert len(frames) == 6
    assert frames[-1]["type"] == "batch"
    assert frames[-1]["data"] == ["hit-1", "hit-2"]

    # 6. Final snapshot (count >= total) delivers immediately.
    clock.advance(0.001)
    reporter.report(20)
    assert len(frames) == 7
    p_final = frames[-1]["progress"]
    assert isinstance(p_final, dict) and p_final["count"] == 20 and p_final["total"] == 20

    # Extra flush when already emitted does not duplicate.
    reporter.flush()
    assert len(frames) == 7

    # Throttled tail update flushes on flush().
    clock.advance(0.01)
    reporter.report(25, total=None)
    assert len(frames) == 7
    reporter.flush()
    assert len(frames) == 8
    p_flushed = frames[-1]["progress"]
    assert isinstance(p_flushed, dict) and p_flushed["count"] == 25


# ── 3. ProgressiveCache ───────────────────────────────────────────────


def test_progressive_cache_lru_ttl_and_plain_vs_progressive_compute() -> None:
    clock = _ManualClock()
    cache: ProgressiveCache[dict[str, int]] = ProgressiveCache(
        max_entries=2,
        ttl_s=10.0,
        clock=clock,
    )

    async def exercise() -> None:
        calls = 0

        async def plain_compute() -> dict[str, int]:
            nonlocal calls
            calls += 1
            return {"v": calls}

        async def prog_compute(reporter: ProgressReporter) -> dict[str, int]:
            nonlocal calls
            calls += 1
            reporter.report(5, total=5)
            return {"v": calls}

        assert await cache.get_or_compute(("a",), plain_compute) == {"v": 1}
        assert await cache.get_or_compute(("a",), plain_compute) == {"v": 1}
        assert calls == 1

        # Progressive compute works seamlessly through get_or_compute.
        assert await cache.get_or_compute(("b",), prog_compute) == {"v": 2}
        assert calls == 2

        # Touch ("a",) so ("b",) becomes LRU, then insert ("c",) evicting ("b",).
        assert cache.get(("a",)) == {"v": 1}
        cache.put(("c",), {"v": 3})
        assert cache.get(("b",)) is None
        assert cache.get(("a",)) == {"v": 1}
        assert cache.get(("c",)) == {"v": 3}

        # TTL expiry invalidates stale entries.
        clock.advance(10.0)
        assert cache.get(("a",)) is None
        assert cache.get(("c",)) is None

    asyncio.run(exercise())


def test_progressive_cache_single_flight_and_mid_flight_join() -> None:
    cache: ProgressiveCache[dict[str, object]] = ProgressiveCache(ttl_s=60.0)
    initial = ProgressSnapshot(label="Graphing", unit="file", verb="graphed", show_unit=True)
    phase1 = asyncio.Event()
    phase2 = asyncio.Event()
    runs = 0

    async def compute(reporter: ProgressReporter) -> dict[str, object]:
        nonlocal runs
        runs += 1
        reporter.report(10, total=100)
        phase1.set()
        await phase2.wait()
        reporter.report(100, total=100)
        return {"files": 100}

    async def collect(gen: AsyncIterator[dict[str, object]]) -> list[dict[str, object]]:
        return [frame async for frame in gen]

    async def exercise() -> None:
        sub1_task = asyncio.create_task(
            collect(cache.stream(("repo",), compute, initial_progress=initial, min_interval_s=0.0))
        )
        await phase1.wait()
        # Subscriber 2 joins mid-flight and must immediately receive latest_progress (10/100).
        gen2 = cache.stream(("repo",), compute, initial_progress=initial, min_interval_s=0.0)
        first_joined = await anext(gen2)
        assert first_joined["type"] == "progress"
        joined_progress = first_joined["progress"]
        assert isinstance(joined_progress, dict) and joined_progress["count"] == 10

        phase2.set()
        rest_sub2 = [frame async for frame in gen2]
        frames_sub1 = await sub1_task

        assert runs == 1
        assert frames_sub1[-1] == {"type": "result", "data": {"files": 100}}
        assert rest_sub2[-1] == {"type": "result", "data": {"files": 100}}

        # Subsequent stream hits cache with only a single result frame.
        cached_frames = await collect(cache.stream(("repo",), compute, initial_progress=initial))
        assert cached_frames == [{"type": "result", "data": {"files": 100}}]
        assert runs == 1

    asyncio.run(exercise())


def test_progressive_cache_preserves_every_batch_and_handles_batch_join() -> None:
    cache: ProgressiveCache[dict[str, int]] = ProgressiveCache(ttl_s=60.0)
    initial = ProgressSnapshot(label="Searching", unit="file", verb="searched")

    async def exercise() -> None:
        # 1. Burst of 100 progress updates + 15 batches before subscriber yields: zero batch drops!
        async def burst_compute(reporter: ProgressReporter) -> dict[str, int]:
            for i in range(1, 16):
                for _ in range(5):
                    reporter.advance()
                reporter.emit_batch({"batch": i})
            return {"total_batches": 15}

        frames = [
            f
            async for f in cache.stream(
                ("burst",),
                burst_compute,
                initial_progress=initial,
                min_interval_s=0.0,
            )
        ]
        batch_ids = [
            f["data"]["batch"]  # type: ignore[index]
            for f in frames
            if f["type"] == "batch"
        ]
        assert batch_ids == list(range(1, 16))
        assert frames[-1] == {"type": "result", "data": {"total_batches": 15}}

        # 2. Mid-flight join with allow_batch_join=False must NOT silently drop batch 1!
        emitted_first = asyncio.Event()
        release = asyncio.Event()
        runs = 0

        async def staged_batches(reporter: ProgressReporter) -> dict[str, int]:
            nonlocal runs
            runs += 1
            run_id = runs
            reporter.emit_batch({"run": run_id, "seq": 1})
            if run_id == 1:
                emitted_first.set()
                await release.wait()
            reporter.emit_batch({"run": run_id, "seq": 2})
            return {"run": run_id}

        gen_a = cache.stream(
            ("no-join",),
            staged_batches,
            initial_progress=initial,
            allow_batch_join=False,
        )
        first_a = await anext(gen_a)
        assert first_a["type"] == "batch"
        await emitted_first.wait()

        # Joiner B with allow_batch_join=False gets a dedicated flight with BOTH seq 1 and seq 2.
        frames_b = [
            f
            async for f in cache.stream(
                ("no-join",),
                staged_batches,
                initial_progress=initial,
                allow_batch_join=False,
            )
        ]
        release.set()
        rest_a = [f async for f in gen_a]
        assert runs == 2
        assert [f["data"]["seq"] for f in frames_b if f["type"] == "batch"] == [1, 2]  # type: ignore[index]
        assert [f["data"]["seq"] for f in [first_a, *rest_a] if f["type"] == "batch"] == [1, 2]  # type: ignore[index]

        # 3. Mid-flight join with allow_batch_join=True replays batch 1 to joiner on SAME flight!
        emitted_first_2 = asyncio.Event()
        release_2 = asyncio.Event()
        shared_runs = 0

        async def shared_batches(reporter: ProgressReporter) -> dict[str, int]:
            nonlocal shared_runs
            shared_runs += 1
            reporter.emit_batch({"seq": 1})
            emitted_first_2.set()
            await release_2.wait()
            reporter.emit_batch({"seq": 2})
            return {"batches": 2}

        gen_c = cache.stream(
            ("yes-join",),
            shared_batches,
            initial_progress=initial,
            allow_batch_join=True,
        )
        first_c = await anext(gen_c)
        assert first_c["type"] == "batch"
        await emitted_first_2.wait()

        gen_d = cache.stream(
            ("yes-join",),
            shared_batches,
            initial_progress=initial,
            allow_batch_join=True,
        )
        first_d = await anext(gen_d)
        assert first_d["type"] == "batch"
        assert first_d["data"] == {"seq": 1}
        release_2.set()
        rest_c = [f async for f in gen_c]
        rest_d = [f async for f in gen_d]
        assert shared_runs == 1
        assert [f["data"]["seq"] for f in [first_c, *rest_c] if f["type"] == "batch"] == [1, 2]  # type: ignore[index]
        assert [f["data"]["seq"] for f in [first_d, *rest_d] if f["type"] == "batch"] == [1, 2]  # type: ignore[index]

    asyncio.run(exercise())


def test_progressive_cache_fresh_superseding_semantics() -> None:
    cache: ProgressiveCache[dict[str, str]] = ProgressiveCache(ttl_s=60.0)
    initial = ProgressSnapshot(label="Scanning", unit="file", verb="scanned")
    f1_started = asyncio.Event()
    f1_release = asyncio.Event()
    f2_started = asyncio.Event()
    f2_release = asyncio.Event()

    async def compute_v1(reporter: ProgressReporter) -> dict[str, str]:
        reporter.report(1, total=2)
        f1_started.set()
        await f1_release.wait()
        reporter.report(2, total=2)
        return {"version": "v1"}

    async def compute_v2(reporter: ProgressReporter) -> dict[str, str]:
        f2_started.set()
        reporter.report(1, total=1)
        await f2_release.wait()
        return {"version": "v2"}

    async def exercise() -> None:
        sub1 = cache.stream(("k",), compute_v1, initial_progress=initial, min_interval_s=0.0)
        first_1 = await anext(sub1)
        assert first_1["type"] == "progress"
        await f1_started.wait()

        # Subscriber 2 asks for fresh=True while v1 is started: v2 queues behind v1.
        sub2_task = asyncio.create_task(
            _collect_frames(
                cache.stream(
                    ("k",),
                    compute_v2,
                    fresh=True,
                    initial_progress=initial,
                    min_interval_s=0.0,
                )
            )
        )
        await asyncio.sleep(0)
        # Subscriber 3 joins normally and attaches to the queued v2 successor.
        sub3_task = asyncio.create_task(
            _collect_frames(
                cache.stream(
                    ("k",),
                    compute_v2,
                    fresh=False,
                    initial_progress=initial,
                    min_interval_s=0.0,
                )
            )
        )
        await asyncio.sleep(0)
        # v2 must stay quiet until v1 finishes.
        assert not f2_started.is_set()
        assert not sub2_task.done()
        assert not sub3_task.done()

        # Release v1: sub1 finishes cleanly, and v1 must NOT populate the cache!
        f1_release.set()
        rest_1 = [f async for f in sub1]
        assert rest_1[-1] == {"type": "result", "data": {"version": "v1"}}

        # Wait for v2 to start; before v2 finishes, cache must NOT hold stale v1!
        await asyncio.wait_for(f2_started.wait(), timeout=2.0)
        assert cache.get(("k",)) is None

        f2_release.set()
        frames_2 = await sub2_task
        frames_3 = await sub3_task
        assert frames_2[-1] == {"type": "result", "data": {"version": "v2"}}
        assert frames_3[-1] == {"type": "result", "data": {"version": "v2"}}
        assert cache.get(("k",)) == {"version": "v2"}

    asyncio.run(exercise())


async def _collect_frames(
    stream: AsyncIterator[dict[str, object]],
) -> list[dict[str, object]]:
    return [frame async for frame in stream]


def test_progressive_cache_cancel_when_orphaned() -> None:
    cache: ProgressiveCache[dict[str, bool]] = ProgressiveCache(
        ttl_s=60.0,
        cancel_when_orphaned=True,
    )
    initial = ProgressSnapshot(label="Searching", unit="file", verb="searched")
    cancelled = asyncio.Event()
    started = asyncio.Event()

    async def slow_compute(reporter: ProgressReporter) -> dict[str, bool]:
        started.set()
        reporter.report(1)
        try:
            await asyncio.sleep(30.0)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return {"ok": True}

    async def exercise() -> None:
        # Two shared subscribers: closing the first does NOT cancel; closing the second DOES.
        gen1 = cache.stream(("orphan",), slow_compute, initial_progress=initial)
        gen2 = cache.stream(("orphan",), slow_compute, initial_progress=initial)
        first1 = await anext(gen1)
        first2 = await anext(gen2)
        assert first1["type"] == "progress"
        assert first2["type"] == "progress"
        await started.wait()

        await gen1.aclose()
        await asyncio.sleep(0.02)
        assert not cancelled.is_set()

        await gen2.aclose()
        await asyncio.wait_for(cancelled.wait(), timeout=2.0)

    asyncio.run(exercise())


def test_progressive_response_asgi_disconnect_cancels_orphaned_flight() -> None:
    """Real Starlette disconnects (ASGI 2.3 http.disconnect & ASGI 2.4+ send OSError) cancel."""
    cache: ProgressiveCache[dict[str, bool]] = ProgressiveCache(
        ttl_s=60.0,
        cancel_when_orphaned=True,
    )
    initial = ProgressSnapshot(label="Searching", unit="file", verb="searched")

    async def exercise_asgi_2_3_disconnect() -> None:
        cancelled = asyncio.Event()
        first_chunk_sent = asyncio.Event()

        async def slow_compute(reporter: ProgressReporter) -> dict[str, bool]:
            reporter.report(1)
            try:
                await asyncio.sleep(30.0)
            except asyncio.CancelledError:
                cancelled.set()
                raise
            return {"ok": True}

        async def endpoint(request: Request) -> Response:
            return await progressive_response(
                request,
                lambda: cache.stream(("asgi-23",), slow_compute, initial_progress=initial),
            )

        app = Starlette(routes=[Route("/api/search", endpoint)])
        sent_request = False

        async def receive() -> Message:
            nonlocal sent_request
            if not sent_request:
                sent_request = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await first_chunk_sent.wait()
            return {"type": "http.disconnect"}

        async def send(message: Message) -> None:
            if message["type"] == "http.response.body" and message.get("body"):
                first_chunk_sent.set()

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/search",
            "raw_path": b"/api/search",
            "query_string": b"stream=1",
            "root_path": "",
            "headers": [(b"host", b"testserver")],
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
        }
        await asyncio.wait_for(app(scope, receive, send), timeout=5.0)
        await asyncio.wait_for(cancelled.wait(), timeout=2.0)

    async def exercise_asgi_2_4_send_oserror() -> None:
        cancelled = asyncio.Event()

        async def slow_compute(reporter: ProgressReporter) -> dict[str, bool]:
            reporter.report(1)
            try:
                await asyncio.sleep(30.0)
            except asyncio.CancelledError:
                cancelled.set()
                raise
            return {"ok": True}

        async def endpoint(request: Request) -> Response:
            return await progressive_response(
                request,
                lambda: cache.stream(("asgi-24",), slow_compute, initial_progress=initial),
            )

        app = Starlette(routes=[Route("/api/search", endpoint)])

        async def receive() -> Message:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Message) -> None:
            if message["type"] == "http.response.body" and message.get("body"):
                raise BrokenPipeError("client closed socket")

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.5"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/search",
            "raw_path": b"/api/search",
            "query_string": b"stream=1",
            "root_path": "",
            "headers": [(b"host", b"testserver")],
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
        }
        from starlette.requests import ClientDisconnect

        with pytest.raises(ClientDisconnect):
            await asyncio.wait_for(app(scope, receive, send), timeout=5.0)
        await asyncio.wait_for(cancelled.wait(), timeout=2.0)

    asyncio.run(exercise_asgi_2_3_disconnect())
    asyncio.run(exercise_asgi_2_4_send_oserror())


# ── 4. progressive_response & request_wants_ndjson ────────────────────


class _DemoError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _demo_error_mapper(exc: Exception) -> tuple[int, dict[str, object]] | None:
    if isinstance(exc, _DemoError):
        return exc.status, {"error": exc.message, "code": exc.code}
    return None


def test_progressive_response_negotiation_and_error_handling() -> None:
    async def endpoint(request: Request) -> Response:
        mode = request.query_params.get("mode", "ok")

        async def runner() -> AsyncIterator[dict[str, object]]:
            if mode == "bad_param":
                raise _DemoError(400, "invalid_parameter", "mode is invalid")
            if mode == "missing":
                raise _DemoError(404, "not_found", "directory missing")
            if mode == "unavailable":
                raise _DemoError(503, "tool_missing", "tool unavailable")

            async def _gen() -> AsyncIterator[dict[str, object]]:
                yield {
                    "type": "progress",
                    "progress": ProgressSnapshot(
                        label="Scanning",
                        unit="file",
                        verb="scanned",
                        count=3,
                        total=10,
                    ).to_json(),
                }
                if mode == "mid_error":
                    raise _DemoError(503, "tool_timeout", "tool timed out mid-scan")
                yield {"type": "result", "data": {"files": 10}}

            return _gen()

        return await progressive_response(request, runner, error_mapper=_demo_error_mapper)

    app = Starlette(routes=[Route("/api/demo", endpoint)])
    client = TestClient(app)

    # Plain JSON request -> application/json with final data.
    plain = client.get("/api/demo")
    assert plain.status_code == 200
    assert plain.headers["content-type"].startswith("application/json")
    assert plain.json() == {"files": 10}

    # Accept: application/x-ndjson;q=0 -> NOT treated as NDJSON.
    rejected = client.get("/api/demo", headers={"accept": "application/x-ndjson;q=0"})
    assert rejected.status_code == 200
    assert rejected.headers["content-type"].startswith("application/json")
    assert rejected.json() == {"files": 10}

    # Accept: application/x-ndjson -> streaming NDJSON with required headers.
    ndjson_accept = client.get(
        "/api/demo",
        headers={"accept": "application/x-ndjson, application/json;q=0.9"},
    )
    assert ndjson_accept.status_code == 200
    assert ndjson_accept.headers["content-type"].startswith("application/x-ndjson")
    assert ndjson_accept.headers["cache-control"] == "no-cache"
    assert ndjson_accept.headers["x-accel-buffering"] == "no"
    frames = [json.loads(line) for line in ndjson_accept.text.splitlines() if line.strip()]
    assert [f["type"] for f in frames] == ["progress", "result"]
    assert frames[-1] == {"type": "result", "data": {"files": 10}}

    # ?stream=1 and ?stream=true -> streaming NDJSON.
    for param in ("1", "true"):
        stream_resp = client.get(f"/api/demo?stream={param}")
        assert stream_resp.status_code == 200
        assert stream_resp.headers["content-type"].startswith("application/x-ndjson")
        s_frames = [json.loads(line) for line in stream_resp.text.splitlines() if line.strip()]
        assert s_frames[-1] == {"type": "result", "data": {"files": 10}}

    # Pre-stream 400 / 404 / 503 return standard non-2xx HTTP JSON even with Accept: ndjson!
    for mode, expected_status in (("bad_param", 400), ("missing", 404), ("unavailable", 503)):
        err_resp = client.get(
            f"/api/demo?mode={mode}&stream=1",
            headers={"accept": "application/x-ndjson"},
        )
        assert err_resp.status_code == expected_status
        assert err_resp.headers["content-type"].startswith("application/json")
        assert "code" in err_resp.json()

    # Post-header error emits HTTP 200 + earlier progress + terminal NDJSON error frame.
    mid = client.get("/api/demo?mode=mid_error&stream=1")
    assert mid.status_code == 200
    assert mid.headers["content-type"].startswith("application/x-ndjson")
    mid_frames = [json.loads(line) for line in mid.text.splitlines() if line.strip()]
    assert [f["type"] for f in mid_frames] == ["progress", "error"]
    assert mid_frames[-1] == {
        "type": "error",
        "status": 503,
        "error": {"error": "tool timed out mid-scan", "code": "tool_timeout"},
    }

    # Same mid-stream error under plain JSON returns standard HTTP 503 JSON.
    mid_plain = client.get("/api/demo?mode=mid_error")
    assert mid_plain.status_code == 503
    assert mid_plain.json() == {"error": "tool timed out mid-scan", "code": "tool_timeout"}


def test_request_wants_ndjson_helper() -> None:
    def _make_req(query: str = "", accept: str = "") -> Request:
        headers = [(b"accept", accept.encode("latin-1"))] if accept else []
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/x",
            "query_string": query.encode("ascii"),
            "headers": headers,
        }
        return Request(scope)

    assert request_wants_ndjson(_make_req("stream=1")) is True
    assert request_wants_ndjson(_make_req("stream=TRUE")) is True
    assert request_wants_ndjson(_make_req(accept="application/x-ndjson")) is True
    assert request_wants_ndjson(_make_req(accept="text/html, application/x-ndjson;q=0.5")) is True
    assert request_wants_ndjson(_make_req(accept="application/x-ndjson;q=0")) is False
    assert request_wants_ndjson(_make_req("stream=0", accept="application/json")) is False


# ── 5. Subprocess & Git token streaming ───────────────────────────────


def test_subprocess_on_stderr_line_and_stream_bounded_tool_tokens() -> None:
    async def exercise() -> None:
        # run_bounded_tool forwards stderr lines while respecting max_stderr_bytes.
        stderr_lines: list[bytes] = []
        res = await run_bounded_tool(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "sys.stderr.write('p1\\np2\\n' + 'x' * 500 + '\\np3\\n'); "
                    "sys.stderr.flush(); "
                    "sys.stdout.write('ok')"
                ),
            ],
            timeout_s=5.0,
            max_stdout_bytes=1024,
            max_stderr_bytes=64,
            on_stderr_line=stderr_lines.append,
        )
        assert res.returncode == 0
        assert res.stdout == b"ok"
        assert len(res.stderr) <= 64
        assert stderr_lines[0] == b"p1"
        assert stderr_lines[1] == b"p2"
        assert stderr_lines[-1] == b"p3"

        # stream_bounded_tool_lines forwards stderr lines alongside stdout lines.
        out_lines: list[bytes] = []
        err_lines: list[bytes] = []
        rc, _ = await stream_bounded_tool_lines(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "sys.stderr.write('prog 1\\n'); sys.stderr.flush(); "
                    "sys.stdout.write('line-a\\nline-b\\n'); sys.stdout.flush()"
                ),
            ],
            on_line=out_lines.append,
            on_stderr_line=err_lines.append,
            timeout_s=5.0,
            max_lines=10,
        )
        assert rc == 0
        assert out_lines == [b"line-a", b"line-b"]
        assert err_lines == [b"prog 1"]

        # stream_bounded_tool_tokens handles >64 KiB NUL-delimited tokens + stderr hook.
        tokens: list[bytes] = []
        tok_err: list[bytes] = []
        rc2, _ = await stream_bounded_tool_tokens(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "sys.stderr.write('step 1\\n'); sys.stderr.flush(); "
                    "sys.stdout.buffer.write(b'\\x00' + b'a' * 80000 + b'\\x00\\x00tail\\x00'); "
                    "sys.stdout.buffer.flush()"
                ),
            ],
            delimiter=b"\x00",
            on_token=tokens.append,
            on_stderr_line=tok_err.append,
            timeout_s=5.0,
            max_tokens=10,
            max_token_bytes=128 * 1024,
            max_total_bytes=256 * 1024,
        )
        assert rc2 == 0
        assert len(tokens) == 2
        assert len(tokens[0]) == 80000
        assert tokens[1] == b"tail"
        assert tok_err == [b"step 1"]

        # Exceeding max_tokens raises tool_output_limit.
        limited: list[bytes] = []
        with pytest.raises(ToolExecutionError) as tok_cap:
            await stream_bounded_tool_tokens(
                [
                    sys.executable,
                    "-c",
                    "import sys; sys.stdout.buffer.write(b'\\x00'.join(str(i).encode() for i in range(10)))",
                ],
                on_token=limited.append,
                timeout_s=5.0,
                max_tokens=3,
            )
        assert tok_cap.value.code == "tool_output_limit"
        assert len(limited) == 3

        # Cancellation kills and reaps the child process cleanly.
        pid_file: list[int] = []
        got_pid = asyncio.Event()

        def capture_pid(raw: bytes) -> None:
            pid_file.append(int(raw.decode()))
            got_pid.set()

        task = asyncio.create_task(
            stream_bounded_tool_tokens(
                [
                    sys.executable,
                    "-c",
                    (
                        "import os, sys, time; "
                        "sys.stdout.buffer.write(f'{os.getpid()}\\x00'.encode()); "
                        "sys.stdout.buffer.flush(); "
                        "time.sleep(30)"
                    ),
                ],
                on_token=capture_pid,
                timeout_s=10.0,
                max_tokens=10,
            )
        )
        await asyncio.wait_for(got_pid.wait(), timeout=5.0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # Confirm child PID is gone after cancellation cleanup.
        child_pid = pid_file[0]
        deadline = time.monotonic() + 2.0
        alive = True
        while time.monotonic() < deadline:
            try:
                os.kill(child_pid, 0)
            except ProcessLookupError:
                alive = False
                break
            await asyncio.sleep(0.02)
        assert not alive

    asyncio.run(exercise())


def test_stream_git_nul_tokens_streams_times_and_cleans_up(tmp_path: Path) -> None:
    require_git()
    git_env = {
        "GIT_AUTHOR_NAME": "tester",
        "GIT_AUTHOR_EMAIL": "tester@example.invalid",
        "GIT_COMMITTER_NAME": "tester",
        "GIT_COMMITTER_EMAIL": "tester@example.invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
    }
    (tmp_path / "a.py").write_text("x = 1\n")
    for args in (["init", "-q"], ["add", "a.py"], ["commit", "-qm", "first"]):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, env=git_env)
    (tmp_path / "b.py").write_text("y = 2\n")
    for args in (["add", "b.py"], ["commit", "-qm", "second"]):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, env=git_env)

    location = GitLocation.filesystem(tmp_path)

    async def exercise() -> None:
        record, token = server_timing.begin()
        seen: list[bytes] = []
        try:
            rc, stderr = await stream_git_nul_tokens(
                location,
                [
                    "log",
                    "--reverse",
                    "-z",
                    "--no-renames",
                    "--no-textconv",
                    "--no-ext-diff",
                    "--format=%x00COMMIT%x1f%H%x1f%s",
                    "--numstat",
                ],
                on_token=seen.append,
                timeout_s=10.0,
            )
        finally:
            server_timing.end(record, token)

        assert rc == 0
        assert stderr == b""
        headers = [tok for tok in seen if tok.startswith(b"COMMIT\x1f")]
        assert len(headers) == 2
        assert headers[0].endswith(b"\x1ffirst")
        assert headers[1].endswith(b"\x1fsecond")
        assert any(b"a.py" in tok for tok in seen)
        assert any(b"b.py" in tok for tok in seen)
        # Server-Timing recorded the git phase and exactly 1 process.
        assert record.git_processes() == 1
        assert any(name == "git" for name, _ms in record.totals())

        # Record byte cap triggers GitOutputTooLargeError cleanly.
        with pytest.raises(GitOutputTooLargeError):
            await stream_git_nul_tokens(
                location,
                ["log", "-z", "--format=%H %s"],
                on_token=lambda _tok: None,
                timeout_s=10.0,
                max_record_bytes=8,
            )

        # Cancellation during token streaming terminates git cleanly.
        cancel_seen = asyncio.Event()

        def stop_on_first(_tok: bytes) -> None:
            cancel_seen.set()
            raise asyncio.CancelledError

        with pytest.raises(asyncio.CancelledError):
            await stream_git_nul_tokens(
                location,
                ["log", "-z", "--format=%H %s"],
                on_token=stop_on_first,
                timeout_s=10.0,
            )
        assert cancel_seen.is_set()

    asyncio.run(exercise())


# ── 6. InProcessClient + api_cli NDJSON support ───────────────────────


def test_in_process_client_headers_and_api_cli_ndjson(tmp_path: Path, capsys: Any) -> None:
    async def endpoint(request: Request) -> Response:
        mode = request.query_params.get("mode", "ok")

        async def _gen() -> AsyncIterator[dict[str, object]]:
            yield {
                "type": "progress",
                "progress": ProgressSnapshot(
                    label="Scanning",
                    unit="file",
                    verb="scanned",
                    count=1,
                    total=2,
                ).to_json(),
            }
            if mode == "error":
                yield {
                    "type": "error",
                    "status": 503,
                    "error": {"error": f"failed inside {tmp_path}/sub", "code": "tool_timeout"},
                }
                return
            yield {"type": "result", "data": {"root": str(tmp_path / "src"), "files": 2}}

        return await progressive_response(request, lambda: _gen())

    app = Starlette(routes=[Route("/api/plugin/demo/run", endpoint)])

    async def fetch(route: str, *, accept: str | None = None) -> ApiResponse:
        async with InProcessClient(app, label="test") as client:
            headers = {"Accept": accept} if accept else None
            return await client.get(route, headers=headers)

    # 1. Accept header reaches progressive_response through InProcessClient.
    ndjson_ok = asyncio.run(fetch("/api/plugin/demo/run", accept="application/x-ndjson"))
    assert ndjson_ok.status_code == 200
    assert ndjson_ok.headers["content-type"].startswith("application/x-ndjson")

    # 2. Transcript mode (headers=True, fmt="json"): normalized compact NDJSON lines.
    _emit_api_response(
        "/api/plugin/demo/run",
        ndjson_ok,
        "skipped",
        fmt="json",
        normalize_root=tmp_path,
        headers=True,
    )
    transcript = capsys.readouterr().out
    assert str(tmp_path) not in transcript
    lines = transcript.splitlines()
    assert lines[0] == "api: /api/plugin/demo/run"
    assert lines[1] == "status: 200"
    parsed_lines = [json.loads(line) for line in lines[2:]]
    assert [f["type"] for f in parsed_lines] == ["progress", "result"]
    assert parsed_lines[-1]["data"] == {"root": "<ROOT>/src", "files": 2}

    # 3. Structured JSON mode (headers=False, fmt="json"): valid JSON array (no double encoding!).
    _emit_api_response(
        "/api/plugin/demo/run",
        ndjson_ok,
        "skipped",
        fmt="json",
        normalize_root=tmp_path,
        headers=False,
    )
    json_out = capsys.readouterr().out
    parsed_array = json.loads(json_out)
    assert isinstance(parsed_array, list)
    assert [f["type"] for f in parsed_array] == ["progress", "result"]
    assert parsed_array[-1]["data"] == {"root": "<ROOT>/src", "files": 2}

    # 4. Structured YAML mode (headers=False, fmt="yaml"): valid YAML list.
    _echo_envelope(
        "api",
        "/api/plugin/demo/run",
        ndjson_ok,
        NormalizeContext(root=tmp_path),
        "yaml",
        headers=False,
    )
    parsed_yaml = yaml.safe_load(capsys.readouterr().out)
    assert isinstance(parsed_yaml, list)
    assert parsed_yaml[-1]["data"] == {"root": "<ROOT>/src", "files": 2}

    # 5. Terminal NDJSON error frame still prints normalized frames AND exits non-zero.
    ndjson_err = asyncio.run(
        fetch("/api/plugin/demo/run?mode=error", accept="application/x-ndjson")
    )
    assert ndjson_err.status_code == 200
    with pytest.raises(CLIError, match="failed mid-stream with status 503"):
        _emit_api_response(
            "/api/plugin/demo/run?mode=error",
            ndjson_err,
            "skipped",
            fmt="json",
            normalize_root=tmp_path,
            headers=False,
        )
    err_frames = json.loads(capsys.readouterr().out)
    assert isinstance(err_frames, list)
    assert err_frames[-1]["type"] == "error"
    assert err_frames[-1]["error"]["error"] == "failed inside <ROOT>/sub"


# ── 7. Import hygiene ─────────────────────────────────────────────────


def test_importing_plugin_progress_does_not_eagerly_load_starlette() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import metabrowser.plugin_progress; "
                "assert 'starlette' not in sys.modules, sorted(m for m in sys.modules if 'starlette' in m)"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
