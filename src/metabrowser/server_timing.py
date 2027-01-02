"""Named phases of one request's server time, for ``Server-Timing`` and the request log.

``_SlowRequestLogMiddleware`` in ``server.py`` opens a record for each request with
:func:`begin`. Code on the request's path adds the time a phase took with
:func:`phase`, on the event loop or in a thread the request awaits:
``asyncio.to_thread`` and Starlette's thread pool run with a copy of the request's
context, and the record in it is the same list. The phases are:

``read``
    Reading what the answer is made from: a request body, a file, its classification, a
    plugin's or KPress's asset.
``render``
    Turning a document into the answer, as KPress does.
``git``
    Waiting on a ``git`` process.
``encode``
    Turning the answer into bytes: JSON serialization, and gzip compression
    (:class:`TimedGZipMiddleware`).
``queue``
    Waiting for a slot another request holds, as a pull request's rendered diff waits
    for its one projection.
``start``
    Waiting for a worker process to start, as a page's rendered-diff prefetch waits for
    the Markdown child.
``admit``
    Deciding whether a pull request's snapshot is one the server still answers for, as
    every request that names a snapshot does first: for a stack's, reading the stack's
    current pair of commits, or the retained one the request names.

A phase opened inside another one adds nothing, so a ``git`` call inside a ``read`` is
not counted twice. Phases that run side by side, as ``asyncio.gather`` runs them, are
each counted in full, so their sum can exceed the request's own time.

**What a phase measures.** A phase is wall-clock time, not CPU time, and it is taken on
the request's path around the work it names: a phase around
``await asyncio.to_thread(...)`` includes the wait for a pool thread and for the event
loop to resume the request, while inline compression below
:data:`GZIP_OFFLOAD_MIN_BYTES` runs directly on the event loop and bodies at or above it
compress off the loop in ``asyncio.to_thread``. Every route times a phase this way, the
asset store (:mod:`metabrowser.encoded_assets`) included, so one phase name means one
quantity in every family (review B of #455, B4). Timing inside the thread instead would
leave out the queueing a loaded pool adds, which is part of what the request waited for.

**Git processes.** Beside the times, a record counts the Git processes the request
started: :func:`git_process_started` is called by ``git/process.py`` each time a spawn
succeeds, inside a phase or not, so the count is every process and not only those the
``git`` time covers. The header says it in the ``git`` entry's description,
``git;dur=41.2;desc="2 processes"``, and a request whose Git ran inside another phase
gets a ``git`` entry with the description alone (H116). Work a request joins rather than
starts is counted where it started: a comparison's listing that another request is already
computing (``builtin_plugins/diff/comparison_cache.py``) is counted in that request, while it
is open, and not in the one that waits for it, which says nothing of it.

**What the header can say.** A response's headers are sent before its body, so
``Server-Timing`` holds ``srv``, the time to the start of the response, and the phases
finished by then. For a JSON answer that is nearly everything: its body is serialized,
and gzip compresses it, before the headers go. A streamed body, such as a static file,
is read and compressed after them, which no header can report. The request log records
the rest: with ``METABROWSER_REQUEST_LOG=verbose``, or for a request slower than the
slow-request threshold, a line gives the time to the end of the body, the time to the
start of the response, and every phase's total. The verbose line also gives the end of
the body as ``end_ms``, to a tenth of a millisecond, which
``explorations/performance-loop/server-time.mjs`` reads over a page load. Both are taken
when the application returns, so they include a response's background tasks and the
waits for the client to drain the body, which grow with the bytes sent.
"""

from __future__ import annotations

import asyncio
import gzip
import io
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import TYPE_CHECKING, Final

from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import (
    DEFAULT_EXCLUDED_CONTENT_TYPES,
    GZipMiddleware,
    IdentityResponder,
)

from metabrowser import delivery

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send


# Offload gzip compression to a worker thread at or above this uncompressed size so large
# responses cannot stall the asyncio event loop. Measured on Apple Silicon, Python 3.14,
# level 6 (2027-01-01):
# - <= 32 KiB: inline gzip took 0.03-0.06 ms vs ~0.3-0.5 ms for an asyncio.to_thread hop.
# - 64 KiB: inline crossed ~0.27 ms on repetitive JSON and ~2.0 ms on diverse paths/prose
#   at the ~33 MB/s rate measured in 2026-11-11.
# - 8 MiB: offloading cut event-loop stall from 89.7 ms (repetitive) and 1,000+ ms (real
#   12 MiB /api/catalog payloads) down to ~3.8 ms.
GZIP_OFFLOAD_MIN_BYTES: Final = 64 * 1024


class Record:
    """Each phase's running total for one request, in the order the phases first finished.

    A sum per name rather than a list of entries, so a streamed body's thousands of gzip
    chunks are all counted and the record stays as small as the handful of phase names
    (review B of #372, B2). A task the request starts that outlives it inherits its
    context, record included, so a record stops taking additions when its request ends.
    """

    __slots__ = ("_lock", "_open", "_tool_processes", "_totals")

    def __init__(self) -> None:
        # Threads the request awaits add to it too.
        self._lock = threading.Lock()
        self._totals: dict[str, float] = {}
        self._tool_processes: dict[str, int] = {}
        self._open = True

    def add(self, name: str, ms: float) -> None:
        with self._lock:
            if self._open:
                self._totals[name] = self._totals.get(name, 0.0) + ms

    def add_tool_process(self, tool_id: str) -> None:
        """Count one *tool_id* process started for this request."""
        if not tool_id:
            return
        with self._lock:
            if self._open:
                self._tool_processes[tool_id] = self._tool_processes.get(tool_id, 0) + 1

    def tool_processes(self) -> dict[str, int]:
        """How many external CLI processes each tool started, in first-seen order."""
        with self._lock:
            return dict(self._tool_processes)

    def add_git_process(self) -> None:
        self.add_tool_process("git")

    def git_processes(self) -> int:
        """How many Git processes the request started."""
        with self._lock:
            return self._tool_processes.get("git", 0)

    def close(self) -> None:
        with self._lock:
            self._open = False

    def totals(self) -> list[tuple[str, float]]:
        """Each phase's total, in the order the phases first finished."""
        with self._lock:
            return list(self._totals.items())


_RECORD: ContextVar[Record | None] = ContextVar("metabrowser_server_timing", default=None)
# Whether a phase is open in this context, so a nested one adds nothing.
_OPEN: ContextVar[bool] = ContextVar("metabrowser_server_timing_open", default=False)


def begin() -> tuple[Record, Token[Record | None]]:
    """Open a record for the request this context serves."""
    record = Record()
    return record, _RECORD.set(record)


def end(record: Record, token: Token[Record | None]) -> None:
    """Close the record :func:`begin` opened."""
    record.close()
    _RECORD.reset(token)


@contextmanager
def phase(name: str) -> Generator[None]:
    """Add the time the block takes to the request's *name* phase.

    Costs two clock reads; outside a request, or inside another phase, it records
    nothing.
    """
    record = _RECORD.get()
    if record is None or _OPEN.get():
        yield
        return
    opened = _OPEN.set(True)
    started = time.perf_counter()
    try:
        yield
    finally:
        record.add(name, (time.perf_counter() - started) * 1000)
        _OPEN.reset(opened)


def tool_process_started(tool_id: str) -> None:
    """Count one *tool_id* process for the request this context serves; outside one, nothing."""
    record = _RECORD.get()
    if record is not None:
        record.add_tool_process(tool_id)


def git_process_started() -> None:
    """Count one Git process for the request this context serves; outside one, nothing."""
    tool_process_started("git")


def header_value(record: Record, srv_ms: float) -> str:
    """The ``Server-Timing`` value: ``srv``, then each phase finished so far.

    Each external tool that started processes carries its count as its description,
    attached to its matching ``{tool_id};dur=...`` entry or appended as
    ``{tool_id};desc="..."`` when it ran inside another phase.
    """
    metrics = [f"{name};dur={ms:.1f}" for name, ms in [("srv", srv_ms), *record.totals()]]
    for tool_id, processes in record.tool_processes().items():
        if processes <= 0:
            continue
        described = f'desc="{processes} process{"" if processes == 1 else "es"}"'
        prefix = f"{tool_id};"
        timed = next((i for i, text in enumerate(metrics) if text.startswith(prefix)), None)
        if timed is None:
            metrics.append(f"{tool_id};{described}")
        else:
            metrics[timed] = f"{metrics[timed]};{described}"
    return ", ".join(metrics)


def log_value(record: Record) -> str:
    """The phases for the request log: ``read:1.2,encode:0.4``, or ``-`` for none."""
    return ",".join(f"{name}:{ms:.1f}" for name, ms in record.totals()) or "-"


# Starlette's ``IdentityResponder`` exempts only ``text/event-stream`` and otherwise feeds
# streaming chunks into ``gzip.GzipFile`` without ``Z_SYNC_FLUSH``, which buffers small
# NDJSON progress frames in zlib until EOF for remote or proxied clients.
_EXTRA_EXCLUDED_CONTENT_TYPES: Final[tuple[str, ...]] = ("application/x-ndjson",)


def _is_extra_excluded_content_type(content_type: str) -> bool:
    media_type = content_type.split(";", 1)[0].strip().lower()
    return media_type in _EXTRA_EXCLUDED_CONTENT_TYPES


class _TimedGZipResponder(IdentityResponder):
    """Timed gzip responder that offloads large payloads without blocking teardown.

    Single-shot responses compress through stateless :func:`gzip.compress` and never
    allocate a streaming :class:`gzip.GzipFile` or buffer. Streaming responses lazily
    allocate one gzip stream on their first chunk and coordinate teardown through a
    short-held ``_state_lock`` that is never held across compression or ``close()`` so
    cancelling a request mid-compression never stalls the asyncio event loop.
    """

    content_encoding = "gzip"

    def __init__(self, app: ASGIApp, minimum_size: int, compresslevel: int = 9) -> None:
        super().__init__(app, minimum_size)
        self._compresslevel = compresslevel
        self._state_lock = threading.Lock()
        self._in_use = False
        self._closed = False
        self._gzip_buffer: io.BytesIO | None = None
        self._gzip_file: gzip.GzipFile | None = None

    def _ensure_stream(self) -> tuple[io.BytesIO, gzip.GzipFile]:
        if self._gzip_buffer is None or self._gzip_file is None:
            buf = io.BytesIO()
            self._gzip_buffer = buf
            self._gzip_file = gzip.GzipFile(
                mode="wb", fileobj=buf, compresslevel=self._compresslevel
            )
        return self._gzip_buffer, self._gzip_file

    def _close_streams(self) -> None:
        gzip_file = self._gzip_file
        gzip_buffer = self._gzip_buffer
        self._gzip_file = None
        self._gzip_buffer = None
        try:
            if gzip_file is not None:
                gzip_file.close()
        finally:
            if gzip_buffer is not None:
                gzip_buffer.close()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            with self._state_lock:
                self._closed = True
                should_close = not self._in_use
            if should_close:
                self._close_streams()

    def _write_streaming_chunk(
        self, gzip_buffer: io.BytesIO, gzip_file: gzip.GzipFile, body: bytes, *, more_body: bool
    ) -> bytes:
        gzip_file.write(body)
        if not more_body:
            gzip_file.close()
        out = gzip_buffer.getvalue()
        gzip_buffer.seek(0)
        gzip_buffer.truncate()
        return out

    def _compress_streaming_chunk(self, body: bytes, *, more_body: bool) -> bytes:
        with self._state_lock:
            if self._closed:
                return b""
            self._in_use = True
        try:
            gzip_buffer, gzip_file = self._ensure_stream()
            return self._write_streaming_chunk(gzip_buffer, gzip_file, body, more_body=more_body)
        finally:
            with self._state_lock:
                self._in_use = False
                should_close = self._closed
            if should_close:
                self._close_streams()

    async def _compress_single_shot(self, body: bytes) -> bytes:
        with phase("encode"):
            if len(body) >= GZIP_OFFLOAD_MIN_BYTES:
                return await asyncio.to_thread(
                    gzip.compress, body, compresslevel=self._compresslevel
                )
            return gzip.compress(body, compresslevel=self._compresslevel)

    async def _compress_streaming(self, body: bytes, *, more_body: bool) -> bytes:
        with phase("encode"):
            if len(body) >= GZIP_OFFLOAD_MIN_BYTES:
                return await asyncio.to_thread(
                    self._compress_streaming_chunk, body, more_body=more_body
                )
            return self._compress_streaming_chunk(body, more_body=more_body)

    async def send_with_compression(self, message: Message) -> None:
        message_type = message["type"]
        if message_type == "http.response.start":
            self.initial_message = message
            headers = Headers(raw=self.initial_message["headers"])
            self.content_encoding_set = "content-encoding" in headers
            content_type = headers.get("content-type", "")
            self.content_type_is_excluded = content_type.startswith(
                DEFAULT_EXCLUDED_CONTENT_TYPES
            ) or _is_extra_excluded_content_type(content_type)
        elif message_type == "http.response.body" and (
            self.content_encoding_set or self.content_type_is_excluded
        ):
            if not self.started:
                self.started = True
                await self.send(self.initial_message)
            await self.send(message)
        elif message_type == "http.response.body" and not self.started:
            self.started = True
            body = message.get("body", b"")
            more_body = message.get("more_body", False)
            if len(body) < self.minimum_size and not more_body:
                await self.send(self.initial_message)
                await self.send(message)
            elif not more_body:
                compressed = await self._compress_single_shot(body)
                headers = MutableHeaders(raw=self.initial_message["headers"])
                headers.add_vary_header("Accept-Encoding")
                if compressed != body:
                    headers["Content-Encoding"] = self.content_encoding
                    headers["Content-Length"] = str(len(compressed))
                    message["body"] = compressed
                await self.send(self.initial_message)
                await self.send(message)
            else:
                compressed = await self._compress_streaming(body, more_body=True)
                headers = MutableHeaders(raw=self.initial_message["headers"])
                headers.add_vary_header("Accept-Encoding")
                if compressed != body:
                    headers["Content-Encoding"] = self.content_encoding
                    del headers["Content-Length"]
                    message["body"] = compressed
                await self.send(self.initial_message)
                await self.send(message)
        elif message_type == "http.response.body":
            body = message.get("body", b"")
            more_body = message.get("more_body", False)
            message["body"] = await self._compress_streaming(body, more_body=more_body)
            await self.send(message)
        elif message_type == "http.response.pathsend":  # pragma: no branch
            await self.send(self.initial_message)
            await self.send(message)


class TimedGZipMiddleware(GZipMiddleware):
    """Starlette's gzip middleware, with the compression it does counted as ``encode``.

    The research of 2026-11-11 measured level 6 at about 33 MB/s on the event loop, about
    93 ms for a cold landing's 3.1 MB, and ``Server-Timing`` showed none of it. Bodies at
    or above :data:`GZIP_OFFLOAD_MIN_BYTES` compress off the event loop in
    ``asyncio.to_thread`` so multi-megabyte responses cannot stall concurrent routes. The
    choice of responder is Starlette's own, copied from ``GZipMiddleware.__call__`` in
    Starlette 1.3.1 so the gzip one can be the timed one; ``tests/test_server_timing.py``
    fails when that method changes, so an upgrade re-reads this copy. One test differs
    from Starlette's: whether a request is sent gzip is :func:`metabrowser.delivery.gzip_wanted`,
    which leaves a loopback client of a server started for local use uncompressed (H115)
    and otherwise is Starlette's own test of ``Accept-Encoding``.
    """

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        responder: ASGIApp
        if delivery.gzip_wanted(scope):
            responder = _TimedGZipResponder(
                self.app, self.minimum_size, compresslevel=self.compresslevel
            )
        else:
            responder = IdentityResponder(self.app, self.minimum_size)
        await responder(scope, receive, send)


__all__ = [
    "GZIP_OFFLOAD_MIN_BYTES",
    "Record",
    "TimedGZipMiddleware",
    "begin",
    "end",
    "git_process_started",
    "header_value",
    "log_value",
    "phase",
    "tool_process_started",
]
