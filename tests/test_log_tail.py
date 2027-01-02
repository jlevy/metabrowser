"""Tests for metadata-only /api/file projection, log-tail routes, and KPress fragments."""

from __future__ import annotations

import asyncio
import gzip
import json
import subprocess
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from metabrowser import jsonl_view, server
from metabrowser.cli.asgi_client import InProcessClient
from metabrowser.content_errors import SourceChangedError
from metabrowser.source import UnsupportedSourceCapabilityError

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def served_root(tmp_path: Path):
    from metabrowser.source import get_served_source_session

    previous = get_served_source_session().subject.filesystem_root
    server._set_root_dir(tmp_path)
    try:
        yield tmp_path
    finally:
        if previous is not None:
            server._set_root_dir(previous)


def _make_agent_jsonl(path: Path, count: int = 3) -> None:
    lines = [
        json.dumps({"type": "system", "subtype": "init", "session_id": "s1", "model": "claude-3"}),
    ]
    for idx in range(count):
        lines.append(
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": f"turn {idx}"}],
                    },
                }
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_metadata_projection_skips_full_jsonl_parse_for_agent_logs(
    served_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = served_root / "session.jsonl"
    _make_agent_jsonl(log)

    from metabrowser import projections

    called = False

    def fail_if_called(*_args: object, **_kwargs: object) -> dict[str, object]:
        nonlocal called
        called = True
        raise AssertionError("projection=metadata should not run full parse_jsonl_file_cached")

    monkeypatch.setattr(projections, "parse_jsonl_file_cached", fail_if_called)

    async def exercise() -> None:
        async with InProcessClient(server.app) as client:
            resp = await client.get(
                "/api/file", params={"path": "session.jsonl", "projection": "metadata"}
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["kind"] == "agent-log"
            assert body["metadata_only"] is True
            assert body["events"] == []
            assert body["raw_text"] == ""
            view_ids = [view["id"] for view in body["views"]]
            assert "session" in view_ids
            assert "tail" in view_ids
            assert "log" in view_ids
            etag_meta = resp.headers["etag"]

            # 304 matches metadata ETag cleanly.
            req = Mock(spec=["query_params", "headers"])
            req.query_params = {"path": "session.jsonl", "projection": "metadata"}
            req.headers = {"if-none-match": etag_meta}
            cached_resp = await server.api_file(req)
            assert cached_resp.status_code == 304

    asyncio.run(exercise())
    assert not called


def test_metadata_and_full_projections_have_distinct_etags(served_root: Path) -> None:
    log = served_root / "session.jsonl"
    _make_agent_jsonl(log)

    async def exercise() -> None:
        async with InProcessClient(server.app) as client:
            meta = await client.get(
                "/api/file", params={"path": "session.jsonl", "projection": "metadata"}
            )
            full = await client.get("/api/file", params={"path": "session.jsonl"})
            assert meta.status_code == 200
            assert full.status_code == 200
            assert meta.headers["etag"] != full.headers["etag"]
            assert meta.json()["metadata_only"] is True
            assert "metadata_only" not in full.json()
            assert len(full.json()["events"]) > 0

            # Sending metadata ETag on a full request must not return 304.
            req = Mock(spec=["query_params", "headers"])
            req.query_params = {"path": "session.jsonl"}
            req.headers = {"if-none-match": meta.headers["etag"]}
            upgraded = await server.api_file(req)
            assert upgraded.status_code == 200
            assert len(json.loads(bytes(upgraded.body))["events"]) > 0

    asyncio.run(exercise())


def test_compressed_jsonl_metadata_and_full_etags_do_not_collide_and_sniff_bounded(
    served_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A2 + A3 + A11: compressed .jsonl.gz > _MAX_LINE_LEN still sniffs cleanly via bounded read,
    # separates metadata vs full ETags before compressed 304 short-circuit, and falls back to
    # metadata views when exceeding the full parse limit.
    gz_path = served_root / "session.jsonl.gz"
    lines = [
        json.dumps({"type": "system", "subtype": "init", "session_id": "gz1", "model": "claude-3"}),
    ]
    filler = "x" * 4096
    for idx in range(90):
        lines.append(
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": f"turn {idx} {filler}"}],
                    },
                }
            )
        )
    raw = ("\n".join(lines) + "\n").encode("utf-8")
    assert len(raw) > jsonl_view._MAX_LINE_LEN
    gz_path.write_bytes(gzip.compress(raw))

    assert jsonl_view.sniff_jsonl_file_adapter(gz_path) == "claude"

    async def exercise() -> None:
        async with InProcessClient(server.app) as client:
            meta = await client.get(
                "/api/file", params={"path": "session.jsonl.gz", "projection": "metadata"}
            )
            assert meta.status_code == 200
            meta_body = meta.json()
            assert meta_body["kind"] == "agent-log"
            assert meta_body["metadata_only"] is True
            meta_etag = meta.headers["etag"]

            # Sending the metadata ETag on a full request must NOT 304 at the compressed pre-scan.
            req = Mock(spec=["query_params", "headers"])
            req.query_params = {"path": "session.jsonl.gz"}
            req.headers = {"if-none-match": meta_etag}
            upgraded = await server.api_file(req)
            assert upgraded.status_code == 200
            full_body = json.loads(bytes(upgraded.body))
            assert "metadata_only" not in full_body
            assert len(full_body["events"]) > 0
            assert upgraded.headers["etag"] != meta_etag

            # Metadata projection on an oversized compressed agent-log returns projection_limited
            # with only metadata-capable views (Session, no local-file Tail).
            monkeypatch.setattr(jsonl_view, "_JSONL_PARSE_MAX_BYTES", 10)
            limited = await client.get(
                "/api/file", params={"path": "session.jsonl.gz", "projection": "metadata"}
            )
            assert limited.status_code == 200
            limited_body = limited.json()
            assert limited_body["kind"] == "agent-log"
            assert limited_body["projection_limited"] is True
            assert [v["id"] for v in limited_body["views"]] == ["session"]

    asyncio.run(exercise())


def test_oversize_jsonl_falls_back_to_metadata_views_on_both_projections(
    served_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = served_root / "huge.jsonl"
    _make_agent_jsonl(log, count=5)
    link = served_root / "alias.jsonl"
    link.symlink_to(log)
    monkeypatch.setattr(jsonl_view, "_JSONL_PARSE_MAX_BYTES", 10)

    async def exercise() -> None:
        async with InProcessClient(server.app) as client:
            for params in (
                {"path": "huge.jsonl"},
                {"path": "huge.jsonl", "projection": "metadata"},
            ):
                resp = await client.get("/api/file", params=params)
                assert resp.status_code == 200
                body = resp.json()
                assert body["kind"] == "agent-log"
                assert body["projection_limited"] is True
                assert [v["id"] for v in body["views"]] == ["session", "tail"]

            # A11: symlinked oversize agent-log (local_ext is None) falls back consistently on
            # both full and metadata projections, offering Session without Tail.
            for params in (
                {"path": "alias.jsonl"},
                {"path": "alias.jsonl", "projection": "metadata"},
            ):
                resp = await client.get("/api/file", params=params)
                assert resp.status_code == 200
                body = resp.json()
                assert body["kind"] == "agent-log"
                assert body["projection_limited"] is True
                assert [v["id"] for v in body["views"]] == ["session"]

    asyncio.run(exercise())


def test_log_tail_route_supports_recent_after_before_and_errors(served_root: Path) -> None:
    log = served_root / "run.log"
    log.write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")

    async def exercise() -> None:
        async with InProcessClient(server.app) as client:
            first = await client.get("/api/plugin/log-tail/records", params={"path": "run.log"})
            assert first.status_code == 200
            body = first.json()
            assert body["type"] == "follow_page"
            assert [row["text"] for row in body["lines"]] == ["one", "two", "three", "four"]

            with log.open("a", encoding="utf-8") as handle:
                handle.write("five\n")
            nxt = await client.get(
                "/api/plugin/log-tail/records",
                params={"path": "run.log", "after": body["resume"]},
            )
            assert nxt.status_code == 200
            assert [row["text"] for row in nxt.json()["lines"]] == ["five"]

            bad = await client.get(
                "/api/plugin/log-tail/records",
                params={"path": "run.log", "after": body["resume"], "before": body["resume"]},
            )
            assert bad.status_code == 400

            missing = await client.get("/api/plugin/log-tail/records", params={"path": "nope.log"})
            assert missing.status_code == 404

    asyncio.run(exercise())


def test_log_tail_route_maps_source_errors_to_409(
    served_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = served_root / "run.log"
    log.write_text("one\n", encoding="utf-8")

    from metabrowser.builtin_plugins.log_tail import routes as log_tail_routes

    async def exercise() -> None:
        async with InProcessClient(server.app) as client:
            for exc in (
                UnsupportedSourceCapabilityError("no local filesystem"),
                SourceChangedError("changed"),
            ):

                def raise_exc(*_args: object, _exc: Exception = exc, **_kwargs: object) -> object:
                    raise _exc

                monkeypatch.setattr(log_tail_routes, "read_live_file", raise_exc)
                resp = await client.get("/api/plugin/log-tail/records", params={"path": "run.log"})
                assert resp.status_code == 409

    asyncio.run(exercise())


def test_kpress_render_single_and_batched_inert_fragments(served_root: Path) -> None:
    doc = served_root / "session.jsonl"
    doc.write_text("{}\n", encoding="utf-8")

    async def exercise() -> None:
        async with InProcessClient(server.app) as client:
            single = await client.post(
                "/api/kpress/render",
                body=json.dumps(
                    {
                        "path": "session.jsonl",
                        "fragment": True,
                        "source_text": "**Hello** <script>alert(1)</script> ![pic](https://example.com/x.png)",
                    }
                ).encode(),
            )
            assert single.status_code == 200
            single_body = single.json()
            assert "<strong>Hello</strong>" in single_body["html"]
            assert "<script" not in single_body["html"]
            assert "<img" not in single_body["html"]
            assert "assets" in single_body

            batch = await client.post(
                "/api/kpress/render",
                body=json.dumps(
                    {
                        "path": "session.jsonl",
                        "fragments": [
                            "# First\n\n`code`",
                            "Second *italic* <img src=x onerror=alert(1)>",
                            "# First\n\n`code`",
                        ],
                    }
                ).encode(),
            )
            assert batch.status_code == 200
            batch_body = batch.json()
            assert "assets" in batch_body
            assert len(batch_body["fragments"]) == 3
            assert "<code>code</code>" in batch_body["fragments"][0]["html"]
            assert batch_body["fragments"][2]["html"] == batch_body["fragments"][0]["html"]
            assert "<em>italic</em>" in batch_body["fragments"][1]["html"]
            assert "onerror" not in batch_body["fragments"][1]["html"]
            assert "<img" not in batch_body["fragments"][1]["html"]
            assert all("assets" not in item for item in batch_body["fragments"])

            too_many = await client.post(
                "/api/kpress/render",
                body=json.dumps(
                    {
                        "path": "session.jsonl",
                        "fragments": ["hi" for _ in range(65)],
                    }
                ).encode(),
            )
            assert too_many.status_code == 400

            # Total batch bytes exceeding _KPRESS_FRAGMENT_BATCH_MAX_BYTES returns 413.
            chunk = "a" * (server._KPRESS_FRAGMENT_BATCH_MAX_BYTES // 3 + 1024)
            oversize = await client.post(
                "/api/kpress/render",
                body=json.dumps(
                    {
                        "path": "session.jsonl",
                        "fragments": [chunk, chunk, chunk],
                    }
                ).encode(),
            )
            assert oversize.status_code == 413

    asyncio.run(exercise())


def test_kpress_fragment_batch_server_cache_eviction_and_root_clear(
    served_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Bounded LRU enforces both entry-count and byte ceilings, and never wipes existing
    # entries when an individual item exceeds `max_bytes`.
    small_cache = server._KpressFragmentCache(max_entries=2, max_bytes=40)  # pyright: ignore[reportPrivateUsage]
    small_cache.put("k1", "/p/", "b1", "a" * 20)
    small_cache.put("k2", "/p/", "b1", "b" * 20)
    assert len(small_cache) == 2 and small_cache.total_bytes == 40
    small_cache.put("too-big", "/p/", "b1", "z" * 41)
    assert len(small_cache) == 2 and small_cache.get("too-big", "/p/", "b1") is None
    # Touch k1 so k2 is evicted on capacity overflow.
    assert small_cache.get("k1", "/p/", "b1") is not None
    small_cache.put("k3", "/p/", "b1", "c" * 20)
    assert small_cache.get("k1", "/p/", "b1") is not None
    assert small_cache.get("k2", "/p/", "b1") is None
    assert small_cache.get("k3", "/p/", "b1") is not None
    assert small_cache.total_bytes <= 40

    doc_a = served_root / "a.jsonl"
    doc_b = served_root / "b.jsonl"
    doc_a.write_text("{}\n", encoding="utf-8")
    doc_b.write_text("{}\n", encoding="utf-8")
    server._KPRESS_FRAGMENT_CACHE.clear()  # pyright: ignore[reportPrivateUsage]

    batch_calls: list[int] = []
    worker = server.shared_worker()
    orig_batch = worker.render_inert_batch

    async def spy_batch(
        reqs: list[server.InertRender], *, asset_url_prefix: str | None = None
    ) -> list[dict[str, object]]:
        batch_calls.append(len(reqs))
        return await orig_batch(reqs, asset_url_prefix=asset_url_prefix)

    monkeypatch.setattr(worker, "render_inert_batch", spy_batch)

    async def exercise() -> None:
        async with InProcessClient(server.app) as client:
            # Empty batch answers immediately without invoking the worker.
            empty = await client.post(
                "/api/kpress/render",
                body=json.dumps({"path": "a.jsonl", "fragments": []}).encode(),
            )
            assert empty.status_code == 200
            assert empty.json() == {"fragments": [], "assets": {}}
            assert batch_calls == []

            frags = ["**Cached** one", "Second `turn`", "**Cached** one"]
            first = await client.post(
                "/api/kpress/render",
                body=json.dumps({"path": "a.jsonl", "fragments": frags}).encode(),
            )
            assert first.status_code == 200
            first_body = first.json()
            assert batch_calls == [2], "two unique misses rendered in one single-IPC batch"

            # Same fragments for another authorized file hit the server LRU with zero worker calls.
            second = await client.post(
                "/api/kpress/render",
                body=json.dumps({"path": "b.jsonl", "fragments": frags}).encode(),
            )
            assert second.status_code == 200
            assert second.json() == first_body
            assert batch_calls == [2], "warm hits must bypass the Markdown worker"

            # Partial cache hit + partial miss (including math syntax) renders only the new
            # misses and returns the exact deterministic stylesheet manifest (no KaTeX leak).
            mixed = await client.post(
                "/api/kpress/render",
                body=json.dumps(
                    {"path": "b.jsonl", "fragments": ["**Cached** one", "Math $x^2 + y^2 = z^2$"]}
                ).encode(),
            )
            assert mixed.status_code == 200
            mixed_body = mixed.json()
            assert batch_calls == [2, 1], "only the uncached math fragment crosses the worker"
            assert mixed_body["fragments"][0] == first_body["fragments"][0]
            assert mixed_body["assets"] == first_body["assets"], (
                "untrusted fragment text must not alter the shared stylesheet manifest"
            )

            # Unauthorized/missing path still returns 404 even when fragments are warm in cache.
            missing = await client.post(
                "/api/kpress/render",
                body=json.dumps({"path": "missing.jsonl", "fragments": frags}).encode(),
            )
            assert missing.status_code == 404

            # Switching served root clears the server fragment cache via register_root_callback.
            other_root = tmp_path / "other"
            other_root.mkdir()
            (other_root / "a.jsonl").write_text("{}\n", encoding="utf-8")
            server._set_root_dir(other_root)  # pyright: ignore[reportPrivateUsage]
            try:
                assert len(server._KPRESS_FRAGMENT_CACHE) == 0  # pyright: ignore[reportPrivateUsage]
                third = await client.post(
                    "/api/kpress/render",
                    body=json.dumps({"path": "a.jsonl", "fragments": frags[:1]}).encode(),
                )
                assert third.status_code == 200
                assert batch_calls == [2, 1, 1]
            finally:
                server._set_root_dir(served_root)  # pyright: ignore[reportPrivateUsage]

    asyncio.run(exercise())


def test_kpress_fragment_batch_http_records_refusal_for_hostile_fragment(
    served_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    from metabrowser.diff import markdown_projection_worker as worker_module

    script = (
        "import base64, json, sys, time\n"
        "def send(obj):\n"
        "    data = json.dumps(obj).encode()\n"
        "    sys.stdout.buffer.write(len(data).to_bytes(4, 'big') + data)\n"
        "    sys.stdout.buffer.flush()\n"
        "def render_one(item):\n"
        "    src = base64.b64decode(item['source']).decode('utf-8')\n"
        "    if 'HOSTILE_SLOW' in src:\n"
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
    doc = served_root / "hostile.jsonl"
    doc.write_text("{}\n", encoding="utf-8")
    server._KPRESS_FRAGMENT_CACHE.clear()  # pyright: ignore[reportPrivateUsage]
    # Keep route deadline proportional to the shortened worker deadline to prove the route
    # lets isolation complete and persist `render_deadline` (422) rather than timing out (504).
    monkeypatch.setattr(worker_module, "_RENDER_DEADLINE_S", 0.3)
    monkeypatch.setattr(worker_module, "_START_WAIT_S", 3.0)
    monkeypatch.setattr(server, "_KPRESS_FRAGMENT_BATCH_DEADLINE_S", 0.1)
    custom = worker_module.ProjectionWorker(command=(sys.executable, "-c", script))
    monkeypatch.setattr(server, "shared_worker", lambda: custom)

    async def exercise() -> None:
        async with InProcessClient(server.app) as client:
            first = await client.post(
                "/api/kpress/render",
                body=json.dumps(
                    {"path": "hostile.jsonl", "fragments": ["safe-a", "HOSTILE_SLOW", "safe-b"]}
                ).encode(),
            )
            assert first.status_code == 422
            assert first.json()["code"] == "render_deadline"

            # Second request with the hostile fragment fails fast from the kept refusal verdict.
            t0 = time.monotonic()
            second = await client.post(
                "/api/kpress/render",
                body=json.dumps(
                    {"path": "hostile.jsonl", "fragments": ["safe-a", "HOSTILE_SLOW"]}
                ).encode(),
            )
            assert second.status_code == 422
            assert second.json()["code"] == "render_deadline"
            assert (time.monotonic() - t0) < 0.25

            # Innocent siblings were never blamed and render cleanly.
            siblings = await client.post(
                "/api/kpress/render",
                body=json.dumps(
                    {"path": "hostile.jsonl", "fragments": ["safe-a", "safe-b"]}
                ).encode(),
            )
            assert siblings.status_code == 200
            assert [item["html"] for item in siblings.json()["fragments"]] == [
                "<p>safe-a</p>",
                "<p>safe-b</p>",
            ]

    asyncio.run(exercise())


def test_tail_sniff_falls_back_when_detector_raises_recursion_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "events.jsonl"
    path.write_text('{"event":"ready"}\n', encoding="utf-8")

    def rejected(_lines: list[str]) -> str:
        raise RecursionError

    monkeypatch.setattr(jsonl_view, "detect_adapter", rejected)
    assert jsonl_view.sniff_jsonl_file_adapter(path) == "unknown"


def test_inert_html_allow_images_and_heading_ids_options() -> None:
    script = """
    const fs = require("node:fs");
    const vm = require("node:vm");
    const assert = require("node:assert/strict");
    const { FakeDocument } = require("./tests/dom/key-reveal-dom.js");
    const doc = new FakeDocument();
    const sandbox = {
      window: { METABROWSER_SETTINGS: {}, navigator: { onLine: true } },
      document: doc,
      URL,
    };
    vm.runInNewContext(fs.readFileSync("./src/metabrowser/static/inert-html.js", "utf8"), sandbox);
    const inert = sandbox.window.MetabrowserInertHtml;
    const img = doc.createElement("img");
    img.nodeType = 1;
    img.setAttribute("src", "https://example.com/a.png");
    img.setAttribute("alt", "diagram");
    const kept = inert.sanitizeNodes([img], doc, null, false, true);
    assert.equal(kept[0].tagName, "IMG");
    const stripped = inert.sanitizeNodes([img], doc, null, false, false);
    assert.equal(stripped[0].tagName, "A");
    assert.equal(stripped[0].textContent, "diagram");

    const heading = doc.createElement("h2");
    heading.nodeType = 1;
    heading.setAttribute("id", "user-content-intro");
    heading.textContent = "Intro";
    const keptId = inert.sanitizeNodes([heading], doc, null, false, true, true);
    assert.equal(keptId[0].getAttribute("id"), "user-content-intro");
    const strippedId = inert.sanitizeNodes([heading], doc, null, false, false, false);
    assert.equal(strippedId[0].getAttribute("id"), null);
    """
    result = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
