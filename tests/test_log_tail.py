"""Tests for metadata-only /api/file projection, log-tail routes, and KPress fragments."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from metabrowser import jsonl_view, server
from metabrowser.cli.asgi_client import InProcessClient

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


def test_oversize_jsonl_falls_back_to_metadata_views_on_both_projections(
    served_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = served_root / "huge.jsonl"
    _make_agent_jsonl(log, count=5)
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
            assert "assets" in single_body

            batch = await client.post(
                "/api/kpress/render",
                body=json.dumps(
                    {
                        "path": "session.jsonl",
                        "fragments": [
                            "# First\n\n`code`",
                            "Second *italic* <img src=x onerror=alert(1)>",
                        ],
                    }
                ).encode(),
            )
            assert batch.status_code == 200
            batch_body = batch.json()
            assert len(batch_body["fragments"]) == 2
            assert "<code>code</code>" in batch_body["fragments"][0]["html"]
            assert "<em>italic</em>" in batch_body["fragments"][1]["html"]
            assert "onerror" not in batch_body["fragments"][1]["html"]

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


def test_inert_html_allow_images_false_replaces_images_with_fallback() -> None:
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
    """
    result = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
