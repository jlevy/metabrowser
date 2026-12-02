"""Focused tests for the shared in-process ASGI client."""

from __future__ import annotations

import asyncio
import io
import logging
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any, cast

import pytest
from starlette.types import ASGIApp, Receive, Scope, Send

from metabrowser.cli.asgi_client import ApiResponse, InProcessClient, wait_for_index
from metabrowser.inventory_engine.contract import InventoryClosedError
from metabrowser.inventory_outcome import InventoryOutcome


class _ProgressClient:
    def __init__(self, status: str) -> None:
        self._status = status

    async def get(
        self,
        _path: str,
        *,
        params: dict[str, str] | None = None,
    ) -> ApiResponse:
        del params
        return ApiResponse(200, f'{{"status":"{self._status}"}}'.encode())


def test_wait_for_index_reports_terminal_status() -> None:
    result = asyncio.run(
        wait_for_index(cast(InProcessClient, _ProgressClient("truncated")), timeout_s=1.0)
    )

    assert result.detail == "truncated"
    assert result.completed is True


def test_wait_for_index_reports_timeout_duration() -> None:
    result = asyncio.run(
        wait_for_index(cast(InProcessClient, _ProgressClient("scanning")), timeout_s=0.0)
    )

    assert result.detail == "timeout after 0s"
    assert result.completed is False


def test_in_process_client_logs_route_exception_after_500(caplog: Any) -> None:
    async def app(_scope: Scope, _receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 500, "headers": []})
        await send({"type": "http.response.body", "body": b"Internal Server Error"})
        raise RuntimeError("route exploded")

    with caplog.at_level(logging.DEBUG, logger="metabrowser.cli.asgi_client"):
        response = asyncio.run(InProcessClient(cast(ASGIApp, app)).get("/api/tree"))

    assert response.status_code == 500
    assert "API route raised after HTTP 500 path=/api/tree" in caplog.text
    assert "route exploded" in caplog.text


def test_caller_label_and_logger_are_used_for_diagnostics(caplog: Any) -> None:
    """A diagnostic mode keeps its own vocabulary while sharing this transport."""

    async def app(_scope: Scope, _receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 500, "headers": []})
        await send({"type": "http.response.body", "body": b""})
        raise RuntimeError("route exploded")

    logger = logging.getLogger("metabrowser.cli.check_api")
    with caplog.at_level(logging.DEBUG, logger="metabrowser.cli.check_api"):
        client = InProcessClient(cast(ASGIApp, app), label="navigation API", logger=logger)
        asyncio.run(client.get("/api/tree"))

    assert "navigation API route raised after HTTP 500 path=/api/tree" in caplog.text


def test_a_streaming_route_fails_instead_of_hanging() -> None:
    """A server-sent-event response never completes; an unbounded read would hang."""

    async def app(_scope: Scope, _receive: Receive, send: Send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/event-stream")],
            }
        )
        while True:  # never terminates, like a real SSE route
            await send({"type": "http.response.body", "body": b": heartbeat\n", "more_body": True})
            await asyncio.sleep(0.01)

    from metabrowser.errors import CLIError

    client = InProcessClient(cast(ASGIApp, app))
    with pytest.raises(CLIError, match="did not complete within"):
        asyncio.run(client.request("GET", "/api/events", timeout_s=0.2))


def _echo_app_factory(seen: dict[str, object]):
    async def app(scope: Scope, _receive: Receive, send: Send) -> None:
        seen["path"] = scope["path"]
        seen["raw_path"] = scope["raw_path"]
        seen["query_string"] = scope["query_string"]
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    return app


def test_a_non_ascii_query_is_percent_encoded_not_crashed() -> None:
    """A route carrying a non-ASCII filename must reach the app, not raise."""

    seen: dict[str, object] = {}
    client = InProcessClient(cast(ASGIApp, _echo_app_factory(seen)))

    response = asyncio.run(client.get("/api/file?path=日本.md"))

    assert response.status_code == 200
    assert seen["query_string"] == b"path=%E6%97%A5%E6%9C%AC.md"


def test_a_non_ascii_route_segment_is_percent_encoded() -> None:
    seen: dict[str, object] = {}
    client = InProcessClient(cast(ASGIApp, _echo_app_factory(seen)))

    asyncio.run(client.get("/api/plugin/x/日本"))

    assert seen["raw_path"] == b"/api/plugin/x/%E6%97%A5%E6%9C%AC"
    # ASGI says `path` is the decoded form; Starlette routes on it.
    assert seen["path"] == "/api/plugin/x/日本"


def test_an_already_encoded_query_is_not_double_encoded() -> None:
    """A caller who percent-encoded already must not get %25 back."""

    seen: dict[str, object] = {}
    client = InProcessClient(cast(ASGIApp, _echo_app_factory(seen)))

    asyncio.run(client.get("/api/file?path=%E6%97%A5%E6%9C%AC.md"))

    assert seen["query_string"] == b"path=%E6%97%A5%E6%9C%AC.md"


@contextmanager
def _console_handler() -> Generator[tuple[logging.Handler, logging.Formatter]]:
    """A handler on the ``metabrowser`` logger with a formatter of its own, as the stderr
    handler `server.py` attaches has, and that formatter, for the scope."""

    logger = logging.getLogger("metabrowser")
    handler = logging.StreamHandler(io.StringIO())
    layout = logging.Formatter("%(name)s | %(message)s")
    handler.setFormatter(layout)
    logger.addHandler(handler)
    try:
        yield handler, layout
    finally:
        logger.removeHandler(handler)


def test_a_startup_failure_reports_its_reason_not_a_traceback() -> None:
    """The app's own exception must not escape in place of the failure message, and the
    console's handlers get their own formatters back, since a later client in the same
    process would otherwise wrap the wrapper."""

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        assert scope["type"] == "lifespan"
        await receive()
        await send({"type": "lifespan.startup.failed", "message": "index unavailable"})
        raise RuntimeError("startup exploded")

    from metabrowser.errors import CLIError

    async def run() -> None:
        async with InProcessClient(cast(ASGIApp, app)):
            pass

    with (
        _console_handler() as (handler, layout),
        pytest.raises(CLIError, match="index unavailable"),
    ):
        asyncio.run(run())
    assert handler.formatter is layout


def test_a_body_that_raises_gives_the_console_its_formatter_back() -> None:
    """A command that fails while it drives the application leaves no handler wrapped."""

    with _console_handler() as (handler, layout):

        async def run() -> None:
            async with InProcessClient(cast(ASGIApp, _logging_app)) as client:
                await client.get("/api/probe")
                assert handler.formatter is not layout  # the command's console is on
                raise RuntimeError("body exploded")

        with pytest.raises(RuntimeError, match="body exploded"):
            asyncio.run(run())
    assert handler.formatter is layout


def test_a_shutdown_failure_reports_its_reason_and_gives_the_console_its_formatter_back() -> None:
    """A failed shutdown is the command's error, and no handler stays wrapped after it."""

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        assert scope["type"] == "lifespan"
        await receive()
        await send({"type": "lifespan.startup.complete"})
        await receive()
        await send({"type": "lifespan.shutdown.failed", "message": "index did not close"})

    from metabrowser.errors import CLIError

    async def run() -> None:
        async with InProcessClient(cast(ASGIApp, app)):
            pass

    with (
        _console_handler() as (handler, layout),
        pytest.raises(CLIError, match="index did not close"),
    ):
        asyncio.run(run())
    assert handler.formatter is layout


def test_a_route_raising_after_a_2xx_start_is_not_reported_as_success() -> None:
    """A truncated body with a 200 status would otherwise read as a clean answer."""

    async def app(_scope: Scope, _receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b'{"partial":', "more_body": True})
        raise RuntimeError("route exploded mid-stream")

    client = InProcessClient(cast(ASGIApp, app))
    response = asyncio.run(client.get("/api/tree"))

    assert response.status_code == 200
    assert response.incomplete is True


class _KeptRecords(logging.Handler):
    """Every record it is given, as it was given, for what another handler receives."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def _raised[E: Exception](error: E) -> E:
    """*error*, raised and caught, so it carries the frames a traceback prints."""

    try:
        raise error
    except Exception:
        return error


async def _logging_app(scope: Scope, receive: Receive, send: Send) -> None:
    """An application that logs, on each request, a condition it answers with a typed 503,
    a warning it does not answer, and a fault, each with its error."""

    if scope["type"] == "lifespan":
        while (await receive())["type"] == "lifespan.startup":
            await send({"type": "lifespan.startup.complete"})
        await send({"type": "lifespan.shutdown.complete"})
        return
    probe = logging.getLogger("metabrowser.probe")
    closed = _raised(InventoryClosedError("closed"))
    InventoryOutcome.UNAVAILABLE.log(probe, closed, "answering 503: %s", closed)
    probe.warning("could not read the cache", exc_info=_raised(OSError("unreadable")))
    probe.error("fault", exc_info=_raised(RuntimeError("exploded")))
    await send({"type": "http.response.start", "status": 503, "headers": []})
    await send({"type": "http.response.body", "body": b"{}"})


@pytest.mark.parametrize("level", (logging.INFO, logging.DEBUG), ids=("info", "debug"))
def test_a_command_shows_an_answered_condition_on_its_line_and_every_other_traceback(
    level: int,
) -> None:
    """What the application logs while a command drives it is that command's console.

    A condition the application answered itself, such as an inventory read answered with
    a typed 503, shows as its line naming its exception, and leaves the frames to
    ``--log-level debug``, since the command states the answer in its ``Error:`` line.
    Every other record keeps its traceback, a warning as well as an error. The record
    stays whole for every other handler, as a served server's log needs, and each handler
    gets its own formatter back when the client leaves.
    """

    logger = logging.getLogger("metabrowser")
    console = io.StringIO()
    handler = logging.StreamHandler(console)
    layout = logging.Formatter("%(name)s | %(message)s")
    handler.setFormatter(layout)
    kept = _KeptRecords()
    previous = logger.level

    async def run() -> None:
        async with InProcessClient(cast(ASGIApp, _logging_app)) as client:
            await client.get("/api/probe")

    logger.addHandler(handler)
    logger.addHandler(kept)
    logger.setLevel(level)
    try:
        asyncio.run(run())
    finally:
        logger.removeHandler(handler)
        logger.removeHandler(kept)
        logger.setLevel(previous)

    shown = console.getvalue()
    lines = shown.splitlines()
    if level == logging.INFO:
        assert lines[:3] == [
            "metabrowser.probe | answering 503: closed"
            " (InventoryClosedError; --log-level debug shows the traceback)",
            "metabrowser.probe | could not read the cache",
            "Traceback (most recent call last):",
        ]
        assert "OSError: unreadable" in lines
        assert shown.count("Traceback (most recent call last):") == 2
    else:
        assert lines[:2] == [
            "metabrowser.probe | answering 503: closed",
            "Traceback (most recent call last):",
        ]
        assert shown.count("Traceback (most recent call last):") == 3
    assert lines[-1] == "RuntimeError: exploded"
    assert [str(record.exc_info[1]) for record in kept.records if record.exc_info] == [
        "closed",
        "unreadable",
        "exploded",
    ]
    assert handler.formatter is layout
