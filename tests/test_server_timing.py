"""Named ``Server-Timing`` phases, and the request log for what a header cannot carry.

``Server-Timing`` used to be one ``srv`` metric taken at response start, so a slow
route could not say whether it read, rendered, waited on git, or compressed (research
2026-11-11: gzip ran on the event loop at about 33 MB/s and nothing reported it).
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import inspect
import logging
import re
import subprocess
import textwrap
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware, IdentityResponder
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route
from starlette.testclient import TestClient
from starlette.types import Message

from metabrowser import server, server_timing
from tests.loop_gate import held_until
from tests.required_tools import require_git

METRIC = re.compile(r"([a-z0-9_-]+);dur=([0-9.]+)")


def _metrics(header: str) -> dict[str, float]:
    return {name: float(ms) for name, ms in METRIC.findall(header)}


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.fixture
def served(tmp_path: Path) -> TestClient:
    (tmp_path / "a.md").write_text("# A\n\n" + "Some prose. " * 400 + "\n")
    server._set_root_dir(tmp_path)
    return TestClient(server.app)


def test_a_rendered_document_names_its_read_render_and_encode(served: TestClient) -> None:
    answer = served.get("/api/kpress/render", params={"path": "a.md"})
    assert answer.status_code == 200
    header = answer.headers["server-timing"]
    assert header.startswith("srv;dur="), "perf.js and the probes read `srv` first"
    metrics = _metrics(header)
    assert {"srv", "read", "render", "encode"} <= set(metrics)
    # The phases finished before the headers, so none is longer than the time to them.
    assert all(metrics[name] <= metrics["srv"] + 0.1 for name in ("read", "render", "encode"))


def test_a_file_envelope_names_its_read_and_encode(served: TestClient) -> None:
    metrics = _metrics(served.get("/api/file", params={"path": "a.md"}).headers["server-timing"])
    assert {"srv", "read", "encode"} <= set(metrics)
    assert "render" not in metrics


def test_a_git_route_names_its_git_time(tmp_path: Path) -> None:
    require_git()
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
    }
    (tmp_path / "a.txt").write_text("a\n")
    for args in (["init", "-q"], ["add", "a.txt"], ["commit", "-qm", "one"]):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, env=env)
    server._set_root_dir(tmp_path)
    client = TestClient(server.app)
    for route in ("/api/git/refs", "/api/git/log"):
        answer = client.get(route)
        assert answer.status_code == 200, route
        assert "git" in _metrics(answer.headers["server-timing"]), route


def _timed_app(handler: Callable[[Request], Awaitable[Response]]) -> Starlette:
    return Starlette(
        routes=[Route("/x", handler)],
        middleware=[
            Middleware(server._SlowRequestLogMiddleware, threshold_ms=0, verbose=True),
            Middleware(server_timing.TimedGZipMiddleware, minimum_size=16, compresslevel=6),
        ],
    )


def test_a_streamed_body_reports_later_work_in_the_log_and_not_the_header() -> None:
    """A header goes before the body: compression of later chunks reaches only the log."""
    chunk = b"metabrowser streams this body in several compressible chunks. " * 2000

    async def stream(_request: Request) -> StreamingResponse:
        async def body() -> AsyncIterator[bytes]:
            for _ in range(8):
                yield chunk

        return StreamingResponse(body(), media_type="text/plain")

    capture = _Capture()
    server.LOG.addHandler(capture)
    try:
        answer = TestClient(_timed_app(stream)).get("/x", headers={"accept-encoding": "gzip"})
    finally:
        server.LOG.removeHandler(capture)
    assert answer.headers["content-encoding"] == "gzip"
    header = _metrics(answer.headers["server-timing"])
    [line] = [message for message in capture.messages if "metabrowser request t=" in message]
    logged = re.search(r"start_ms=(\d+) phases=encode:([0-9.]+)", line)
    assert logged is not None, line
    # Eight chunks were compressed; the header saw the first.
    assert float(logged.group(2)) > header["encode"]


def test_the_verbose_log_gives_the_end_of_the_body_to_a_tenth_of_a_millisecond() -> None:
    """The figure server-time.mjs sums over a page load, many answers of a millisecond or less."""

    async def plain(_request: Request) -> Response:
        return Response("x" * 4096)

    capture = _Capture()
    server.LOG.addHandler(capture)
    try:
        TestClient(_timed_app(plain)).get("/x", headers={"accept-encoding": "gzip"})
    finally:
        server.LOG.removeHandler(capture)
    [line] = [message for message in capture.messages if "metabrowser request t=" in message]
    logged = re.search(r"\((\d+) ms\) .* start_ms=(\d+) phases=\S+ end_ms=(\d+\.\d)$", line)
    assert logged is not None, line
    rounded, start, end = (float(group) for group in logged.groups())
    assert end >= start - 0.5
    assert abs(end - rounded) <= 0.5


@pytest.mark.parametrize(
    "address", ["/plugin-static/markdown/index.js", "/kpress-static/css/style-tokens.css"]
)
def test_a_plugin_or_kpress_asset_names_its_read(address: str, tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    answer = TestClient(server.app).get(address, headers={"accept-encoding": "gzip"})
    assert answer.status_code == 200, address
    assert "read" in _metrics(answer.headers["server-timing"]), address


def test_a_streamed_body_past_any_entry_count_is_counted_in_full() -> None:
    """Review B of #372, B2: a list capped at 256 entries cut the total of a body gzipped
    in more chunks than that; per-name sums count every one."""
    record, token = server_timing.begin()
    try:
        for _ in range(1000):
            record.add("encode", 0.5)
    finally:
        server_timing.end(record, token)
    assert record.totals() == [("encode", 500.0)]


def test_the_timed_gzip_dispatch_is_still_starlettes() -> None:
    """Review A of #372, A3: TimedGZipMiddleware repeats GZipMiddleware.__call__ from
    Starlette 1.3.1. If that method changes, re-read the copy, then update this digest."""
    source = textwrap.dedent(inspect.getsource(GZipMiddleware.__call__))
    assert hashlib.sha256(source.encode()).hexdigest() == (
        "dd918c3ca1c924822a8badba2d98c7ba328eedb1af95ca5151d94a64bd321283"
    )
    responder_source = textwrap.dedent(inspect.getsource(IdentityResponder.send_with_compression))
    assert hashlib.sha256(responder_source.encode()).hexdigest() == (
        "475bb784dc800dde1b81c528a62ab73b455c8147da520d891b7382c746ed0511"
    )


def test_large_single_shot_body_offloads_gzip_and_small_stays_inline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bodies >= GZIP_OFFLOAD_MIN_BYTES compress in a worker thread; smaller ones stay inline."""

    seen_threads: list[tuple[int, int]] = []
    loop_thread: list[int] = []
    real_compress = gzip.compress

    def recording_compress(
        data: bytes, compresslevel: int = 9, *, mtime: float | None = None
    ) -> bytes:
        seen_threads.append((len(data), threading.get_ident()))
        if mtime is None:
            return real_compress(data, compresslevel=compresslevel)
        return real_compress(data, compresslevel=compresslevel, mtime=mtime)

    monkeypatch.setattr(server_timing.gzip, "compress", recording_compress)

    small_payload = b"small-payload " * 200  # ~2.8 KiB (< 64 KiB)
    large_payload = b"large-payload-entry " * 4000  # ~80 KiB (>= 64 KiB)
    assert len(small_payload) < server_timing.GZIP_OFFLOAD_MIN_BYTES
    assert len(large_payload) >= server_timing.GZIP_OFFLOAD_MIN_BYTES

    async def small(_request: Request) -> Response:
        loop_thread.append(threading.get_ident())
        return Response(small_payload, media_type="text/plain")

    async def large(_request: Request) -> Response:
        loop_thread.append(threading.get_ident())
        return Response(large_payload, media_type="text/plain")

    app = Starlette(
        routes=[Route("/small", small), Route("/large", large)],
        middleware=[
            Middleware(server._SlowRequestLogMiddleware, threshold_ms=0, verbose=True),
            Middleware(server_timing.TimedGZipMiddleware, minimum_size=16, compresslevel=6),
        ],
    )
    client = TestClient(app)
    r_small = client.get("/small", headers={"accept-encoding": "gzip"})
    r_large = client.get("/large", headers={"accept-encoding": "gzip"})

    assert r_small.status_code == 200 and r_small.content == small_payload
    assert r_small.headers["content-encoding"] == "gzip"
    assert "encode" in _metrics(r_small.headers["server-timing"])

    assert r_large.status_code == 200 and r_large.content == large_payload
    assert r_large.headers["content-encoding"] == "gzip"
    assert "Accept-Encoding" in r_large.headers["vary"]
    assert "encode" in _metrics(r_large.headers["server-timing"])

    assert len(seen_threads) == 2
    assert seen_threads[0][1] == loop_thread[0], "small body should stay inline on the event loop"
    assert seen_threads[1][1] != loop_thread[1], "large body should offload to a worker thread"


def test_streaming_cancellation_mid_offload_does_not_block_event_loop_or_race_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancelling a streamed response while a worker thread compresses never stalls the loop
    and hands stream teardown to the worker thread cleanly."""

    entered = threading.Event()
    release = threading.Event()
    closed = threading.Event()
    real_write = server_timing._TimedGZipResponder._write_streaming_chunk
    real_close = server_timing._TimedGZipResponder._close_streams

    def slow_write(
        self: server_timing._TimedGZipResponder,
        gzip_buffer: object,
        gzip_file: object,
        body: bytes,
        *,
        more_body: bool,
    ) -> bytes:
        entered.set()
        release.wait(timeout=5.0)
        return real_write(self, gzip_buffer, gzip_file, body, more_body=more_body)  # type: ignore[arg-type]

    def tracking_close(self: server_timing._TimedGZipResponder) -> None:
        real_close(self)
        closed.set()

    monkeypatch.setattr(server_timing._TimedGZipResponder, "_write_streaming_chunk", slow_write)
    monkeypatch.setattr(server_timing._TimedGZipResponder, "_close_streams", tracking_close)

    async def scenario() -> None:
        chunk = b"stream-chunk " * 6000  # >= GZIP_OFFLOAD_MIN_BYTES

        async def app(
            _scope: object, _receive: object, send: Callable[[dict[str, object]], Awaitable[None]]
        ) -> None:
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"content-type", b"text/plain")],
                }
            )
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await send({"type": "http.response.body", "body": b"", "more_body": False})

        async def noop_receive() -> dict[str, object]:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def noop_send(_message: dict[str, object]) -> None:
            return None

        responder = server_timing._TimedGZipResponder(app, minimum_size=16, compresslevel=6)  # type: ignore[arg-type]
        scope = {"type": "http", "headers": [(b"accept-encoding", b"gzip")]}
        task = asyncio.create_task(responder(scope, noop_receive, noop_send))  # type: ignore[arg-type]
        assert await held_until(entered, 5.0)
        # Cancel while the worker is still blocked (release NOT set yet). If __call__'s
        # finally block tried to acquire a lock held by the worker, await task would hang
        # and the concurrent event-loop tick below would never run before release.
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=1.0)
        loop_ticked_while_worker_held = False

        async def tick_loop() -> None:
            nonlocal loop_ticked_while_worker_held
            await asyncio.sleep(0)
            loop_ticked_while_worker_held = True

        await asyncio.wait_for(tick_loop(), timeout=1.0)
        assert loop_ticked_while_worker_held
        assert not closed.is_set()
        release.set()
        assert await held_until(closed, 5.0)

    asyncio.run(scenario())


def test_mixed_size_streaming_chunks_decompress_identically_and_offload_only_large(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Streaming responses offload chunks >= GZIP_OFFLOAD_MIN_BYTES and keep smaller chunks inline."""

    seen: list[tuple[int, int]] = []
    loop_tid: list[int] = []
    real_write = server_timing._TimedGZipResponder._write_streaming_chunk

    def recording_write(
        self: server_timing._TimedGZipResponder,
        gzip_buffer: object,
        gzip_file: object,
        body: bytes,
        *,
        more_body: bool,
    ) -> bytes:
        seen.append((len(body), threading.get_ident()))
        return real_write(self, gzip_buffer, gzip_file, body, more_body=more_body)  # type: ignore[arg-type]

    monkeypatch.setattr(
        server_timing._TimedGZipResponder, "_write_streaming_chunk", recording_write
    )
    small_chunk = b"small-stream-" * 60
    large_chunk = b"large-stream-chunk-" * 4500
    assert len(small_chunk) < server_timing.GZIP_OFFLOAD_MIN_BYTES
    assert len(large_chunk) >= server_timing.GZIP_OFFLOAD_MIN_BYTES

    async def stream(_request: Request) -> StreamingResponse:
        loop_tid.append(threading.get_ident())

        async def body() -> AsyncIterator[bytes]:
            yield small_chunk
            yield large_chunk
            yield small_chunk

        return StreamingResponse(body(), media_type="text/plain")

    answer = TestClient(_timed_app(stream)).get("/x", headers={"accept-encoding": "gzip"})
    assert answer.status_code == 200
    assert answer.headers["content-encoding"] == "gzip"
    assert answer.content == small_chunk + large_chunk + small_chunk
    # First chunk (small) inline, second chunk (large) offloaded, third chunk (small) inline.
    assert seen[0][1] == loop_tid[0]
    assert seen[1][1] != loop_tid[0]
    assert seen[2][1] == loop_tid[0]


def test_phases_nest_without_counting_twice_and_count_in_threads() -> None:
    record, token = server_timing.begin()
    try:
        with server_timing.phase("read"), server_timing.phase("git"):
            pass

        def in_thread() -> None:
            with server_timing.phase("render"):
                pass

        asyncio.run(asyncio.to_thread(in_thread))
    finally:
        server_timing.end(record, token)
    assert [name for name, _ms in record.totals()] == ["read", "render"]
    # A task that outlives its request keeps the record, and adds nothing to it.
    record.add("git", 1.0)
    assert [name for name, _ms in record.totals()] == ["read", "render"]


def test_no_request_no_record() -> None:
    with server_timing.phase("read"):
        pass  # outside a request this records nothing and raises nothing


def test_a_response_with_no_phases_is_srv_alone() -> None:
    async def plain(_request: Request) -> Response:
        return Response("x")

    header = TestClient(_timed_app(plain)).get("/x").headers["server-timing"]
    assert re.fullmatch(r"srv;dur=[0-9.]+", header)


# ── Git processes, counted beside the git time (H116) ──────────────────

PROCESSES = re.compile(r'(?:^|, )git(?:;dur=[0-9.]+)?;desc="(\d+) process(?:es)?"(?:,|$)')


def test_the_git_entry_says_how_many_processes_the_request_started() -> None:
    record, token = server_timing.begin()
    try:
        assert server_timing.header_value(record, 5.0) == "srv;dur=5.0"
        record.add("git", 3.25)
        server_timing.git_process_started()
        assert server_timing.header_value(record, 5.0) == (
            'srv;dur=5.0, git;dur=3.2;desc="1 process"'
        )
        record.add("encode", 0.5)
        server_timing.git_process_started()
        assert server_timing.header_value(record, 5.0) == (
            'srv;dur=5.0, git;dur=3.2;desc="2 processes", encode;dur=0.5'
        )
    finally:
        server_timing.end(record, token)
    server_timing.git_process_started()  # after its request, nothing
    assert record.git_processes() == 2


def test_processes_whose_time_another_phase_took_are_still_counted() -> None:
    record, token = server_timing.begin()
    try:
        record.add("read", 1.0)
        server_timing.git_process_started()
        assert server_timing.header_value(record, 2.0) == (
            'srv;dur=2.0, read;dur=1.0, git;desc="1 process"'
        )
    finally:
        server_timing.end(record, token)


def test_multi_tool_process_counts_and_git_alias_share_server_timing_header() -> None:
    record, token = server_timing.begin()
    try:
        record.add("fdu", 14.2)
        server_timing.tool_process_started("fdu")
        server_timing.tool_process_started("fdu")
        record.add("git", 2.5)
        server_timing.git_process_started()
        record.add("read", 1.0)
        server_timing.tool_process_started("tool_v2-cli")

        header = server_timing.header_value(record, 20.0)
        assert header == (
            'srv;dur=20.0, fdu;dur=14.2;desc="2 processes", '
            'git;dur=2.5;desc="1 process", read;dur=1.0, '
            'tool_v2-cli;desc="1 process"'
        )
        assert _metrics(header) == {"srv": 20.0, "fdu": 14.2, "git": 2.5, "read": 1.0}
        assert record.tool_processes() == {"fdu": 2, "git": 1, "tool_v2-cli": 1}
        assert record.git_processes() == 1
    finally:
        server_timing.end(record, token)
    server_timing.tool_process_started("fdu")
    assert record.tool_processes() == {"fdu": 2, "git": 1, "tool_v2-cli": 1}


def test_a_git_route_counts_the_processes_it_started(tmp_path: Path) -> None:
    require_git()
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
    }
    (tmp_path / "a.txt").write_text("a\n")
    for args in (["init", "-q"], ["add", "a.txt"], ["commit", "-qm", "one"]):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, env=env)
    server._set_root_dir(tmp_path)
    client = TestClient(server.app)
    answer = client.get("/api/git/log")
    assert answer.status_code == 200
    counted = PROCESSES.search(answer.headers["server-timing"])
    assert counted is not None, answer.headers["server-timing"]
    assert int(counted.group(1)) >= 1


def test_timed_gzip_exempts_ndjson_streams_without_buffering() -> None:
    """NDJSON progress frames must bypass zlib buffering even when gzip is accepted."""
    gate = asyncio.Event()
    received_before_gate: list[bytes] = []

    async def stream(_request: Request) -> StreamingResponse:
        async def body() -> AsyncIterator[bytes]:
            yield b'{"type":"progress","progress":{"count":1}}\n'
            await gate.wait()
            yield b'{"type":"result","data":{"ok":true}}\n'

        return StreamingResponse(body(), media_type="application/x-ndjson; charset=utf-8")

    app = _timed_app(stream)

    async def exercise() -> None:
        headers: dict[str, str] = {}
        chunks: list[bytes] = []

        async def receive() -> Message:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = message.get("headers")
                assert isinstance(raw_headers, list)
                for k, v in raw_headers:
                    headers[k.decode("latin-1").lower()] = v.decode("latin-1")
            elif message["type"] == "http.response.body":
                body_bytes = message.get("body", b"")
                assert isinstance(body_bytes, bytes)
                if body_bytes:
                    chunks.append(body_bytes)
                    if len(chunks) == 1:
                        received_before_gate.append(body_bytes)
                        gate.set()

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.5"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/x",
            "raw_path": b"/x",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"example.test"), (b"accept-encoding", b"gzip")],
            "client": ("192.0.2.10", 12345),
            "server": ("example.test", 80),
        }
        await asyncio.wait_for(app(scope, receive, send), timeout=5.0)
        assert "content-encoding" not in headers
        assert received_before_gate == [b'{"type":"progress","progress":{"count":1}}\n']
        assert len(chunks) == 2

    asyncio.run(exercise())
