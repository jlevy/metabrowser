"""The projection worker: its protocol, its thread until the child is ready, and failures."""

from __future__ import annotations

import asyncio
import gc
import io
import json
import os
import sys
import time
from pathlib import Path
from typing import Literal

import pytest

from metabrowser.diff import markdown_projection_worker as worker_module
from metabrowser.diff.markdown_projection import (
    MARKDOWN_DIFF_MAX_BYTES,
    bind_markdown_diff,
    prepare_markdown_diff,
)
from metabrowser.diff.markdown_projection_worker import ProjectionWorker, serve
from metabrowser.diff.structured_projection import (
    project_structured_diff,
    unavailable_structured_diff,
)
from tests.test_markdown_diff_projection import (
    _patch,  # pyright: ignore[reportPrivateUsage]
)


@pytest.fixture
def processes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the child on every build.

    A build without the GIL keeps its projections in a thread by choice
    (`test_a_build_without_the_gil_keeps_its_thread`), not because a child cannot run
    there, so the child's own paths are tested on that build too.
    """

    monkeypatch.setattr(worker_module, "_gil_enabled", lambda: True)


_needs_child = pytest.mark.usefixtures("processes")

OLD = b"# Guide\n\nSee [the old page](old.md) today.\n"
NEW = b"# Guide\n\nSee [the new page](new.md) now.\n"


def _frames(data: bytes) -> list[dict[str, object]]:
    frames: list[dict[str, object]] = []
    while data:
        size = int.from_bytes(data[:4], "big")
        frames.append(json.loads(data[4 : 4 + size]))
        data = data[4 + size :]
    return frames


def test_the_child_protocol_answers_what_the_server_would_compute() -> None:
    request = worker_module._encode(OLD, NEW, _patch(OLD, NEW), "n")  # pyright: ignore[reportPrivateUsage]
    sink = io.BytesIO()
    serve(io.BytesIO(worker_module._frame(request)), sink)  # pyright: ignore[reportPrivateUsage]
    ready, answer = _frames(sink.getvalue())
    assert ready == {"ready": True}
    decoded = worker_module._decode(answer)  # pyright: ignore[reportPrivateUsage]
    assert decoded == prepare_markdown_diff(old=OLD, new=NEW, patch=_patch(OLD, NEW), namespace="n")
    bound = bind_markdown_diff(decoded, lambda href, _image, _side: f"/snapshot/{href}")
    assert 'href="/snapshot/new.md"' in bound["blocks"][-1]["html"]


def test_image_sides_survive_the_worker_protocol_and_binding() -> None:
    old, new = b"![Old](logo.png)\n", b"![New](logo.png)\n"
    request = worker_module._encode(old, new, _patch(old, new), "images")  # pyright: ignore[reportPrivateUsage]
    sink = io.BytesIO()
    serve(io.BytesIO(worker_module._frame(request)), sink)  # pyright: ignore[reportPrivateUsage]
    _, answer = _frames(sink.getvalue())
    decoded = worker_module._decode(answer)  # pyright: ignore[reportPrivateUsage]
    assert [(reference.href, reference.side) for reference in decoded.references] == [
        ("logo.png", "old"),
        ("logo.png", "new"),
    ]
    bound = bind_markdown_diff(decoded, lambda href, _image, side: f"/snapshot/{side}/{href}")
    assert 'src="/snapshot/old/logo.png"' in bound["blocks"][0]["html"]
    assert 'src="/snapshot/new/logo.png"' in bound["blocks"][1]["html"]


def test_a_thread_worker_and_a_single_request_never_start_a_child() -> None:
    async def run() -> None:
        threaded = ProjectionWorker(processes=False)
        for _ in range(3):
            await threaded.prepare(old=OLD, new=NEW, patch=_patch(OLD, NEW), namespace="n")
        assert threaded._starting is None  # pyright: ignore[reportPrivateUsage]
        once = ProjectionWorker()
        answer = await once.prepare(old=OLD, new=NEW, patch=_patch(OLD, NEW), namespace="n")
        assert answer.projection["status"] == "ready"
        assert once._starting is None  # pyright: ignore[reportPrivateUsage]

    asyncio.run(run())


def test_a_build_without_the_gil_keeps_its_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    # Without the GIL a projection thread does not stall the event loop, so a child
    # would cost its memory for nothing.
    monkeypatch.setattr(worker_module, "_gil_enabled", lambda: False)

    async def run() -> None:
        worker = ProjectionWorker()
        patch = _patch(OLD, NEW)
        for _ in range(3):
            answer = await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n")
            assert answer.projection["status"] == "ready"
        worker.start()
        assert not await worker.started()
        assert worker._starting is None  # pyright: ignore[reportPrivateUsage]
        assert worker._process is None  # pyright: ignore[reportPrivateUsage]

    asyncio.run(run())


@_needs_child
def test_projections_move_to_the_child_once_it_is_ready() -> None:
    async def run() -> None:
        worker = ProjectionWorker()
        patch = _patch(OLD, NEW)
        expected = prepare_markdown_diff(old=OLD, new=NEW, patch=patch, namespace="n")
        try:
            for _ in range(2):
                assert (
                    await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n") == expected
                )
            assert not worker.ready, "the first projections run while the child starts"
            async with asyncio.timeout(60):
                assert await worker.started()
            process = worker._process  # pyright: ignore[reportPrivateUsage]
            assert process is not None
            assert await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n") == expected
            assert worker._process is process  # pyright: ignore[reportPrivateUsage]
        finally:
            await worker.aclose()

    asyncio.run(run())


@_needs_child
def test_a_child_that_exits_mid_projection_is_stopped_and_refuses_that_input() -> None:
    # Says it is ready, then exits at the first request without answering.
    script = (
        "import sys, json\n"
        "body = json.dumps({'ready': True}).encode()\n"
        "sys.stdout.buffer.write(len(body).to_bytes(4, 'big') + body)\n"
        "sys.stdout.buffer.flush()\n"
        "sys.stdin.buffer.read(4)\n"
    )

    async def run() -> None:
        worker = ProjectionWorker(command=(sys.executable, "-c", script))
        patch = _patch(OLD, NEW)
        try:
            await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n")
            await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n")
            async with asyncio.timeout(30):
                assert await worker.started()
            refused = await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n")
            assert refused.projection["status"] == "unsupported"
            assert refused.projection["blocks"] == []
            assert not worker.ready
            assert worker._process is None  # pyright: ignore[reportPrivateUsage]
        finally:
            await worker.aclose()

    asyncio.run(run())


# A child that says it is ready and then never answers.
_SILENT = (
    "import sys, json, time\n"
    "body = json.dumps({'ready': True}).encode()\n"
    "sys.stdout.buffer.write(len(body).to_bytes(4, 'big') + body)\n"
    "sys.stdout.buffer.flush()\n"
    "time.sleep(600)\n"
)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@_needs_child
def test_the_child_runs_only_installed_code_wherever_the_server_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = tmp_path / "imported"
    (tmp_path / "base64.py").write_text(
        f"open({str(marker)!r}, 'a').write('imported')\nfrom binascii import *\n",
        encoding="utf-8",
    )
    (tmp_path / "json.py").write_text(
        f"open({str(marker)!r}, 'a').write('imported')\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)

    async def run() -> None:
        worker = ProjectionWorker()
        worker.start()
        try:
            async with asyncio.timeout(60):
                assert await worker.started()
            answer = await worker.prepare(old=OLD, new=NEW, patch=_patch(OLD, NEW), namespace="n")
            assert answer.projection["status"] == "ready"
        finally:
            await worker.aclose()

    asyncio.run(run())
    assert not marker.exists(), "the child imported a module from the working directory"


@_needs_child
def test_a_child_that_died_while_idle_answers_from_a_thread_and_starts_again() -> None:
    async def run() -> None:
        worker = ProjectionWorker()
        patch = _patch(OLD, NEW)
        try:
            worker.start()
            async with asyncio.timeout(60):
                assert await worker.started()
            process = worker._process  # pyright: ignore[reportPrivateUsage]
            assert process is not None
            process.kill()
            await process.wait()
            answer = await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n")
            assert answer.projection["status"] == "ready", "not this input's failure"
            assert worker._process is None  # pyright: ignore[reportPrivateUsage]
            await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n")
            async with asyncio.timeout(60):
                assert await worker.started(), "the next projection starts a child again"
        finally:
            await worker.aclose()

    asyncio.run(run())


@_needs_child
def test_a_child_that_cannot_start_is_tried_again_up_to_the_limit(tmp_path: Path) -> None:
    async def run() -> None:
        worker = ProjectionWorker(command=(str(tmp_path / "absent-python"),))
        for _ in range(5):
            worker.start()
            assert not await worker.started()
        assert worker._starts == 3  # pyright: ignore[reportPrivateUsage]
        answer = await worker.prepare(old=OLD, new=NEW, patch=_patch(OLD, NEW), namespace="n")
        assert answer.projection["status"] == "ready", "the thread answers instead"

    asyncio.run(run())


@_needs_child
def test_an_overrunning_child_is_stopped_and_refuses_that_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker_module, "_PROJECTION_TIMEOUT_S", 0.3)

    async def run() -> None:
        worker = ProjectionWorker(command=(sys.executable, "-c", _SILENT))
        try:
            worker.start()
            async with asyncio.timeout(30):
                assert await worker.started()
            process = worker._process  # pyright: ignore[reportPrivateUsage]
            assert process is not None
            answer = await worker.prepare(old=OLD, new=NEW, patch=_patch(OLD, NEW), namespace="n")
            assert answer.projection["status"] == "too_large"
            assert answer.projection.get("reason") == "deadline", "the page says why"
            assert answer.projection["blocks"] == []
            assert await process.wait() is not None
            assert worker._process is None  # pyright: ignore[reportPrivateUsage]
        finally:
            await worker.aclose()

    asyncio.run(run())


# Past a thread's byte budget: 54 KB of prose, which the child projects.
_LARGE = b"A line of prose.\n\n" * 3_000


@pytest.mark.parametrize("processes", [True, False], ids=["a child build", "a thread build"])
def test_a_pair_past_a_threads_budgets_waits_for_the_child(processes: bool) -> None:
    """A thread projects only within its input budgets, since nothing stops it. A pair
    past them is the child's, on every build, as an inert render is: there the deadline
    bounds it. So the first request of a loop, which a thread answers and which starts no
    child, starts one for such a pair and waits for it (mb-rm40)."""

    assert len(_LARGE) > MARKDOWN_DIFF_MAX_BYTES
    patch = _patch(None, _LARGE)

    async def run() -> None:
        worker = ProjectionWorker(processes=processes)
        try:
            async with asyncio.timeout(120):
                answer = await worker.prepare(old=None, new=_LARGE, patch=patch, namespace="n")
            assert answer.projection["status"] == "ready"
            assert worker.ready, "the child was started and waited for"
            process = worker._process  # pyright: ignore[reportPrivateUsage]
            again = await worker.prepare(old=None, new=_LARGE, patch=patch, namespace="n")
            assert again == answer
            assert worker._process is process, "and it answers the next one"  # pyright: ignore[reportPrivateUsage]
        finally:
            await worker.aclose()
        assert answer == prepare_markdown_diff(
            old=None, new=_LARGE, patch=patch, namespace="n", stoppable=True
        )
        in_a_thread = prepare_markdown_diff(old=None, new=_LARGE, patch=patch, namespace="n")
        assert in_a_thread.projection["status"] == "too_large"

    asyncio.run(run())


def test_a_pair_past_a_threads_budgets_keeps_its_refusal_where_no_child_starts(
    tmp_path: Path,
) -> None:
    patch = _patch(None, _LARGE)

    async def run() -> None:
        worker = ProjectionWorker(command=(str(tmp_path / "absent-python"),))
        try:
            answer = await worker.prepare(old=None, new=_LARGE, patch=patch, namespace="n")
        finally:
            await worker.aclose()
        assert answer.projection["status"] == "too_large"
        assert "reason" not in answer.projection, "a route does not keep it"

    asyncio.run(run())


# A child that says it is ready, takes every request, and never answers.
_DEAF = (
    "import sys, json\n"
    "body = json.dumps({'ready': True}).encode()\n"
    "sys.stdout.buffer.write(len(body).to_bytes(4, 'big') + body)\n"
    "sys.stdout.buffer.flush()\n"
    "while sys.stdin.buffer.read(65536):\n"
    "    pass\n"
)


@_needs_child
@pytest.mark.parametrize(
    ("script", "reason"),
    [
        pytest.param(_DEAF, "deadline", id="a child that never answers"),
        # A frame longer than a pipe holds waits on a child that does not read it: the
        # write has the deadline too, and that is no verdict on the pair.
        pytest.param(_SILENT, None, id="a child that never reads"),
    ],
)
def test_a_pair_past_a_threads_budgets_is_stopped_at_the_childs_deadline(
    monkeypatch: pytest.MonkeyPatch, script: str, reason: str | None
) -> None:
    monkeypatch.setattr(worker_module, "_PROJECTION_TIMEOUT_S", 0.3)
    patch = _patch(None, _LARGE)
    frame = worker_module._frame(worker_module._encode(None, _LARGE, patch, "n"))  # pyright: ignore[reportPrivateUsage]
    assert len(frame) > 256 * 1024, "longer than a pipe holds on any platform tested"

    async def run() -> None:
        worker = ProjectionWorker(command=(sys.executable, "-c", script))
        try:
            async with asyncio.timeout(60):
                answer = await worker.prepare(old=None, new=_LARGE, patch=patch, namespace="n")
            assert answer.projection["status"] == "too_large"
            assert answer.projection.get("reason") == reason
            assert worker._process is None  # pyright: ignore[reportPrivateUsage]
        finally:
            await worker.aclose()

    asyncio.run(run())


@_needs_child
def test_a_cancelled_exchange_stops_the_child_so_no_answer_is_left_behind() -> None:
    async def run() -> None:
        worker = ProjectionWorker(command=(sys.executable, "-c", _SILENT))
        try:
            worker.start()
            async with asyncio.timeout(30):
                assert await worker.started()
            process = worker._process  # pyright: ignore[reportPrivateUsage]
            assert process is not None
            task = asyncio.create_task(
                worker.prepare(old=OLD, new=NEW, patch=_patch(OLD, NEW), namespace="n")
            )
            await asyncio.sleep(0.2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert await process.wait() is not None
            assert worker._process is None  # pyright: ignore[reportPrivateUsage]
        finally:
            await worker.aclose()

    asyncio.run(run())


@_needs_child
def test_a_new_event_loop_replaces_the_child_the_old_loop_started() -> None:
    worker = ProjectionWorker(command=(sys.executable, "-c", _SILENT))
    pids: list[int] = []

    async def first() -> None:
        worker.start()
        async with asyncio.timeout(30):
            assert await worker.started()
        process = worker._process  # pyright: ignore[reportPrivateUsage]
        assert process is not None
        pids.append(process.pid)

    async def second() -> None:
        assert not worker.ready, "a child belongs to the loop that started it"
        worker.start()
        try:
            async with asyncio.timeout(30):
                assert await worker.started()
            process = worker._process  # pyright: ignore[reportPrivateUsage]
            assert process is not None and process.pid != pids[0]
        finally:
            await worker.aclose()

    asyncio.run(first())
    asyncio.run(second())
    for _ in range(50):
        # The killed child is reaped when the closed loop's transport is finalized, which
        # waits for the collector: the test does not depend on when that runs.
        gc.collect()
        if not _alive(pids[0]):
            break
        time.sleep(0.05)
    assert not _alive(pids[0]), "the old loop's child was stopped"


@_needs_child
def test_an_idle_child_is_stopped_and_the_next_projection_starts_another(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker_module, "_IDLE_S", 0.3)

    async def run() -> None:
        worker = ProjectionWorker()
        patch = _patch(OLD, NEW)
        try:
            worker.start()
            async with asyncio.timeout(60):
                assert await worker.started()
            process = worker._process  # pyright: ignore[reportPrivateUsage]
            assert process is not None
            await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n")
            await asyncio.sleep(0.8)
            assert worker._process is None, "the idle child was stopped"  # pyright: ignore[reportPrivateUsage]
            assert await process.wait() is not None
            answer = await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n")
            assert answer.projection["status"] == "ready", "from the thread meanwhile"
            await worker.prepare(old=OLD, new=NEW, patch=patch, namespace="n")
            async with asyncio.timeout(60):
                assert await worker.started()
        finally:
            await worker.aclose()

    asyncio.run(run())


@_needs_child
def test_a_child_no_projection_reaches_is_stopped_when_idle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A page's prefetch starts the child, and every answer may then come from the
    # thread or the route's cache, so the idle stop counts from the start.
    monkeypatch.setattr(worker_module, "_IDLE_S", 0.3)

    async def run() -> None:
        worker = ProjectionWorker()
        try:
            for _ in range(2):
                worker.start()
                async with asyncio.timeout(60):
                    assert await worker.started()
                process = worker._process  # pyright: ignore[reportPrivateUsage]
                assert process is not None
                await asyncio.sleep(0.8)
                assert worker._process is None, "a child nothing used was stopped"  # pyright: ignore[reportPrivateUsage]
                assert await process.wait() is not None
        finally:
            await worker.aclose()

    asyncio.run(run())


@_needs_child
def test_the_child_answers_structured_projections_as_a_thread_would() -> None:
    old, new = b"a: 1\nb: [x]\n", b"a: 2\nb: [x, y]\n"
    expected = project_structured_diff(old=old, new=new, fmt="yaml")
    assert worker_module._answer(  # pyright: ignore[reportPrivateUsage]
        json.loads(
            json.dumps(
                {
                    "op": "structured",
                    "format": "yaml",
                    "old": worker_module._blob(old),  # pyright: ignore[reportPrivateUsage]
                    "new": worker_module._blob(new),  # pyright: ignore[reportPrivateUsage]
                }
            )
        )
    ) == {"structured": expected}

    async def run() -> None:
        worker = ProjectionWorker()
        try:
            assert await worker.project_structured(old=old, new=new, fmt="yaml") == expected
            worker.start()
            async with asyncio.timeout(60):
                assert await worker.started()
            assert await worker.project_structured(old=old, new=new, fmt="yaml") == expected
            assert await worker.project_structured(old=None, new=b"{", fmt="json") == (
                unavailable_structured_diff("unsupported")
            )
        finally:
            worker.stop()

    asyncio.run(run())


def _inert_fragment(text: str, *, path: str = "session.jsonl") -> worker_module.InertRender:
    key = worker_module.text_identity(text)
    return worker_module.InertRender(
        source_text=text,
        source_path=path,
        identity=key,
        kind="markdown",
        view="document",
        ext=".md",
        mtime_hash=key,
        size=len(text.encode("utf-8")),
        include_toc="off",
        allow_images=False,
    )


@_needs_child
def test_render_inert_batch_uses_single_ipc_frame_and_deduplicates_keys() -> None:
    texts = [
        "**First** turn",
        "Second turn with `code`",
        "**First** turn",
        "Third *italic* turn",
        "Second turn with `code`",
        "Fourth turn ![pic](https://example.com/a.png)",
    ]
    reqs = [_inert_fragment(text) for text in texts]
    # Protocol-level check through serve() directly.
    wire = worker_module._encode_render_batch(reqs[:2], "/kpress-static/")  # pyright: ignore[reportPrivateUsage]
    sink = io.BytesIO()
    serve(io.BytesIO(worker_module._frame(wire)), sink)  # pyright: ignore[reportPrivateUsage]
    ready, answer = _frames(sink.getvalue())
    assert ready == {"ready": True}
    results = answer["results"]
    assert isinstance(results, list) and len(results) == 2

    async def run() -> None:
        worker = ProjectionWorker()
        exchanges = 0
        original_exchange = worker._exchange_render  # pyright: ignore[reportPrivateUsage]

        async def counted_exchange(
            process: asyncio.subprocess.Process, frame: bytes
        ) -> bytes | Literal["deadline", "exited", "unreached"]:
            nonlocal exchanges
            exchanges += 1
            return await original_exchange(process, frame)

        worker._exchange_render = counted_exchange  # type: ignore[method-assign]  # pyright: ignore[reportPrivateUsage]
        try:
            rendered = await worker.render_inert_batch(reqs)
            assert exchanges == 1, f"expected 1 IPC frame for 6-item batch, saw {exchanges}"
            assert len(rendered) == len(reqs)
            assert "<strong>First</strong>" in rendered[0]["html"]
            assert rendered[2]["html"] == rendered[0]["html"]
            assert rendered[4]["html"] == rendered[1]["html"]
            assert "<code>code</code>" in rendered[1]["html"]
            assert "<img" not in rendered[5]["html"]
            assert all(item.get("inert") is True for item in rendered)
        finally:
            await worker.aclose()

    asyncio.run(run())


@_needs_child
def test_render_inert_batch_isolates_hostile_fragment_without_refusing_innocent_siblings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Mock child that answers normal items immediately and hangs on any item whose decoded
    # source contains "HOSTILE_SLEEP", proving batch-timeout isolation refuses ONLY the
    # hostile fragment and leaves innocent siblings unrefused and renderable.
    script = (
        "import base64, json, sys, time\n"
        "def send(obj):\n"
        "    data = json.dumps(obj).encode()\n"
        "    sys.stdout.buffer.write(len(data).to_bytes(4, 'big') + data)\n"
        "    sys.stdout.buffer.flush()\n"
        "def render_one(item):\n"
        "    src = base64.b64decode(item['source']).decode('utf-8')\n"
        "    if 'HOSTILE_SLEEP' in src:\n"
        "        time.sleep(5)\n"
        "    return {'rendered': {'html': f'<p>{src}</p>', 'inert': True, 'assets': {'assets': []}}}\n"
        "send({'ready': True})\n"
        "while len(hdr := sys.stdin.buffer.read(4)) == 4:\n"
        "    req = json.loads(sys.stdin.buffer.read(int.from_bytes(hdr, 'big')))\n"
        "    if req.get('op') == 'render_batch':\n"
        "        send({'results': [render_one(i) for i in req['items']]})\n"
        "    else:\n"
        "        send(render_one(req))\n"
    )
    monkeypatch.setattr(worker_module, "_RENDER_DEADLINE_S", 0.25)

    async def run() -> None:
        worker = ProjectionWorker(command=(sys.executable, "-c", script))
        ok1 = _inert_fragment("innocent-one")
        hostile = _inert_fragment("HOSTILE_SLEEP")
        ok2 = _inert_fragment("innocent-two")
        try:
            with pytest.raises(worker_module.InertRenderRefused) as exc_info:
                await worker.render_inert_batch([ok1, hostile, ok2])
            assert exc_info.value.code == "render_deadline"
            assert worker.refusal(hostile) is not None
            assert worker.refusal(ok1) is None, "innocent sibling must not inherit refusal"
            assert worker.refusal(ok2) is None, "innocent sibling must not inherit refusal"
            recovered = await worker.render_inert_batch([ok1, ok2])
            assert [item["html"] for item in recovered] == [
                "<p>innocent-one</p>",
                "<p>innocent-two</p>",
            ]
        finally:
            await worker.aclose()

    asyncio.run(run())


def test_start_for_pages_prewarms_safely_from_worker_thread_only_when_serving_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    starts: list[tuple[bool, asyncio.AbstractEventLoop]] = []

    class _FakeWorker:
        def __init__(self) -> None:
            self._loop: asyncio.AbstractEventLoop | None = None
            self._ready = False
            self._starting: object | None = None

        def start(self, *, renders: bool = False) -> None:
            loop = asyncio.get_running_loop()
            self._loop = loop
            self._ready = True
            starts.append((renders, loop))

    fake = _FakeWorker()
    monkeypatch.setattr(worker_module, "shared_worker", lambda: fake)
    monkeypatch.setattr(worker_module._SERVING, "pages", False)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(worker_module._SERVING, "loop", None)  # pyright: ignore[reportPrivateUsage]

    async def run() -> None:
        loop = asyncio.get_running_loop()
        worker_module.bind_serving_loop(loop)
        try:
            await asyncio.to_thread(worker_module.start_for_pages)
            await asyncio.sleep(0)
            assert starts == [], "one-shot mode must not spawn the Markdown child"

            monkeypatch.setattr(worker_module._SERVING, "pages", True)  # pyright: ignore[reportPrivateUsage]
            await asyncio.to_thread(worker_module.start_for_pages)
            await asyncio.sleep(0)
            assert starts == [(True, loop)], "serving pages schedules pre-warm on the serving loop"

            # Already warm on the serving loop: skips redundant call_soon_threadsafe wakeups.
            await asyncio.to_thread(worker_module.start_for_pages)
            await asyncio.sleep(0)
            assert len(starts) == 1

            # Calling from a foreign event loop never clobbers _SERVING.loop or spawns on the foreign loop.
            fake._ready = False
            await asyncio.to_thread(lambda: asyncio.run(_call_start_for_pages()))
            await asyncio.sleep(0)
            assert worker_module._SERVING.loop is loop  # pyright: ignore[reportPrivateUsage]
            assert starts == [(True, loop), (True, loop)]

            # Shutdown race: callback queued before bind_serving_loop(None) must not spawn after unbind.
            fake._ready = False
            loop.call_soon(worker_module._start_renders_on_loop, loop)  # pyright: ignore[reportPrivateUsage]
            worker_module.bind_serving_loop(None)
            await asyncio.sleep(0)
            assert len(starts) == 2
        finally:
            worker_module.bind_serving_loop(None)

    asyncio.run(run())


async def _call_start_for_pages() -> None:
    worker_module.start_for_pages()


@_needs_child
def test_render_inert_batch_deduplicates_concurrent_flights_and_cancels_cleanly_on_aclose() -> None:
    reqs = [_inert_fragment("**A**"), _inert_fragment("**B**")]

    async def run() -> None:
        worker = ProjectionWorker()
        exchanges = 0
        orig_exchange = worker._exchange_render  # pyright: ignore[reportPrivateUsage]

        async def slow_exchange(
            process: asyncio.subprocess.Process, frame: bytes
        ) -> bytes | Literal["deadline", "exited", "unreached"]:
            nonlocal exchanges
            exchanges += 1
            await asyncio.sleep(0.05)
            return await orig_exchange(process, frame)

        worker._exchange_render = slow_exchange  # type: ignore[method-assign]  # pyright: ignore[reportPrivateUsage]
        try:
            a, b = await asyncio.gather(
                worker.render_inert_batch(reqs),
                worker.render_inert_batch(reqs),
            )
            assert exchanges == 1, "concurrent identical batch calls must share one IPC flight"
            assert a == b
        finally:
            await worker.aclose()

        # Verify aclose() cancels an in-flight batch before it can spawn a new child.
        closing_worker = ProjectionWorker(command=(sys.executable, "-c", _SILENT))
        batch_task = asyncio.create_task(closing_worker.render_inert_batch(reqs))
        await asyncio.sleep(0.05)
        await closing_worker.aclose()
        with pytest.raises(worker_module.InertRenderRefused) as exc_info:
            await batch_task
        assert exc_info.value.code == "renderer_unavailable"
        assert closing_worker._process is None  # pyright: ignore[reportPrivateUsage]
        assert closing_worker._batch_flights == {}  # pyright: ignore[reportPrivateUsage]

    asyncio.run(run())


def test_batch_route_deadline_covers_initial_batch_child_restart_and_isolation() -> None:
    deadline = worker_module.batch_route_deadline_seconds(10.0)
    assert deadline > (2.0 * worker_module._RENDER_DEADLINE_S + worker_module._START_WAIT_S)  # pyright: ignore[reportPrivateUsage]
