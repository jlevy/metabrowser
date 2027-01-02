"""Layer 6 tests: declarative [[log_adapter]] + stateful /api/stream recovery,
wire-backed [[table_source]], remote [[kind]].container.children, and polyglot
Python + Node conformance and latency measurements."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.backends.extensions import (
    RemoteLogStreamSession,
    detect_effective_log_adapter,
    parse_jsonl_with_remote_adapter_async,
)
from metabrowser.backends.protocol import BackendEndpoint, BackendTimeoutError
from metabrowser.backends.remote_manifest import (
    parse_remote_plugin_declaration,
    resolve_remote_overlay,
)
from metabrowser.plugin_loader.manifest import (
    PLUGIN_SDK_VERSION,
    LogAdapterMatchHead,
    PluginManifest,
)
from metabrowser.plugin_loader.runtime import BackendManager, build_base_snapshot
from metabrowser.projections import _PARSE_CACHE
from metabrowser.sse import _tail_jsonl
from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER_SRC = REPO_ROOT / "packages" / "metabrowser-backend" / "src"
NODE_MOCK = REPO_ROOT / "tests" / "fixtures" / "backend_protocol" / "node-mock-backend.mjs"

if str(HELPER_SRC) not in sys.path:
    sys.path.insert(0, str(HELPER_SRC))

from metabrowser_backend import (  # noqa: I001  # pyright: ignore[reportMissingImports]
    BackendApp,
    BackendRequest,
    BackendResponse,
)


# ── Helpers: Node and Python multi-extension backends ─────────────────────────────────


class _RunningNodeBackend:
    def __init__(self, tmp_path: Path, backend_id: str = "node-demo") -> None:
        self.node = require_node()
        self.backend_id = backend_id
        self.token = secrets.token_hex(24)
        self.ready_file = tmp_path / f"{backend_id}-ready.json"
        env = os.environ.copy()
        env["METABROWSER_BACKEND_TOKEN"] = self.token
        self.proc = subprocess.Popen(
            [
                self.node,
                str(NODE_MOCK),
                "--backend-id",
                backend_id,
                "--ready-file",
                str(self.ready_file),
                "--token-env",
                "METABROWSER_BACKEND_TOKEN",
                "--exit-on-eof",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        deadline = time.monotonic() + 10.0
        while not self.ready_file.is_file():
            assert self.proc.poll() is None, (
                self.proc.stderr.read().decode() if self.proc.stderr else ""
            )
            assert time.monotonic() < deadline, "node mock backend did not become ready"
            time.sleep(0.05)
        ready = json.loads(self.ready_file.read_text(encoding="utf-8"))
        self.endpoint = BackendEndpoint(backend_id, "127.0.0.1", int(ready["port"]))

    def close(self) -> None:
        if self.proc.stdin is not None:
            self.proc.stdin.close()
        self.proc.wait(timeout=10)


class _StatefulPythonWorkflowParser:
    def __init__(self) -> None:
        self.run_id: str | None = None
        self.step_count = 0
        self.total_ms = 0

    def parse_line(self, line: str) -> list[dict[str, Any]]:
        obj = json.loads(line)
        if obj.get("run_id"):
            self.run_id = str(obj["run_id"])
        self.step_count += 1
        dur = int(obj.get("duration_ms", 0))
        self.total_ms += dur
        return [
            {
                "kind": "result" if obj.get("status") == "done" else "tool_call",
                "summary": (
                    f"[run={self.run_id or 'unknown'} #{self.step_count}] "
                    f"{obj.get('step', 'step')} (cum={self.total_ms}ms)"
                ),
                "adapter": "py-workflow",
                "tool_name": str(obj.get("step") or ""),
                "is_error": obj.get("status") == "error",
                "is_done": obj.get("status") == "done",
                "duration_s": dur / 1000.0,
                "raw": {
                    **obj,
                    "_run_id": self.run_id,
                    "_step_index": self.step_count,
                    "_cumulative_ms": self.total_ms,
                },
            }
        ]

    def flush(self) -> list[dict[str, Any]]:
        return []


def _start_python_extension_backend(
    tmp_path: Path,
    *,
    backend_id: str = "py-ext",
) -> tuple[BackendApp, BackendEndpoint, str, Any, threading.Thread]:
    plugin_dir = tmp_path / "py_ext_plugin"
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "manifest.toml").write_text(
        f"""
[plugin]
name = "py-demo"
display_name = "Python Demo Extensions"
version = "0.1.0"
sdk_version = "{PLUGIN_SDK_VERSION}"
requires = ["table"]

[[kind]]
id = "py-bundle"
priority = 130
[kind.match]
ext = ".pybundle"
[kind.container]
children = "bundle-children"

[[kind]]
id = "py-grid"
priority = 130
[kind.match]
ext = ".pygrid"

[[kind]]
id = "py-log"
priority = 130
[kind.match]
ext = ".jsonl"
adapter = "py-workflow"

[[view]]
kind = "py-bundle"
id = "bundle-view"
label = "Bundle"
default = true

[[view]]
kind = "py-grid"
id = "grid-view"
label = "Table"
default = true

[[view]]
kind = "py-log"
id = "log-view"
label = "Log"
default = true

[[data_hook]]
route = "bundle-children"
methods = ["GET"]

[[data_hook]]
route = "expire-sessions"
methods = ["POST"]

[[log_adapter]]
id = "py-workflow"
label = "Python Workflow Log"
[log_adapter.match_head]
equals = {{ engine = "py-wf" }}
has_any_key = ["step"]

[[table_source]]
kind = "py-grid"
wire = true
""",
        encoding="utf-8",
    )
    (plugin_dir / "index.js").write_text(
        "export function activate(mb) { return () => {}; }\n",
        encoding="utf-8",
    )
    token = secrets.token_hex(24)
    bapp = BackendApp(backend_id=backend_id, plugins_dir=plugin_dir, token=token)
    bapp.log_adapter("py-demo", "py-workflow", parser_factory=_StatefulPythonWorkflowParser)

    def _expire(_req: BackendRequest) -> dict[str, Any]:
        with bapp._sessions_lock:
            n = len(bapp._sessions)
            bapp._sessions.clear()
        return {"cleared": n}

    def _children(req: BackendRequest) -> dict[str, Any]:
        rel = req.query.get("path", "")
        data = json.loads((req.root / rel).read_text(encoding="utf-8"))
        return {
            "children": [
                {
                    "name": item["name"],
                    "path": f"{rel}/{item['name']}",
                    "badge": item.get("badge", "item"),
                }
                for item in data.get("entries", [])
            ]
        }

    bapp.hook("py-demo", "expire-sessions", methods=("POST",))(_expire)
    bapp.hook("py-demo", "bundle-children", methods=("GET",))(_children)

    def _table_handler(action: str, req: BackendRequest) -> BackendResponse:
        rel = req.query.get("path", "")
        target = req.root / rel
        if not target.is_file():
            return BackendResponse.json_response(
                {"type": "table_error", "path": rel, "code": "not_found", "error": "not found"},
                status=404,
            )
        st = target.stat()
        gen = f"g{int(st.st_mtime_ns)}_{st.st_size}"
        rows = json.loads(target.read_text(encoding="utf-8")).get("rows", [])
        if action == "tables":
            return BackendResponse.json_response(
                {
                    "path": rel,
                    "generation": gen,
                    "tables": [
                        {
                            "id": "",
                            "label": target.name,
                            "group": "tables",
                            "keyed": True,
                            "estimate": len(rows),
                        }
                    ],
                }
            )
        if action == "schema":
            return BackendResponse.json_response(
                {
                    "path": rel,
                    "table": "",
                    "generation": gen,
                    "fields": [
                        {
                            "name": "id",
                            "type": "integer",
                            "key": True,
                            "sortable": True,
                            "filterable": True,
                            "numeric": True,
                        },
                        {"name": "task", "type": "text", "sortable": True, "filterable": True},
                        {
                            "name": "score",
                            "type": "real",
                            "sortable": True,
                            "filterable": True,
                            "numeric": True,
                        },
                    ],
                    "key": ["id"],
                    "default_columns": ["id", "task", "score"],
                    "references": [],
                    "referenced_by": [],
                }
            )
        if action == "rows":
            sort_field = req.query.get("sort")
            if sort_field and sort_field not in ("id", "task", "score"):
                return BackendResponse.json_response(
                    {
                        "type": "table_error",
                        "path": rel,
                        "code": "bad_query",
                        "param": "sort",
                        "error": "bad sort",
                    },
                    status=400,
                )
            reverse = req.query.get("order") == "desc"
            limit = int(req.query.get("limit", "10"))
            after = req.query.get("after")
            start_idx = 0
            if after:
                parts = after.split(".")
                if len(parts) != 3 or parts[0] != "p" or parts[2] != gen:
                    return BackendResponse.json_response(
                        {
                            "path": rel,
                            "table": "",
                            "rows": [],
                            "columns": ["id", "task", "score"],
                            "next_after": None,
                            "complete": False,
                            "truncated": False,
                            "generation": gen,
                            "count": len(rows),
                            "count_complete": True,
                            "reason": "cursor_expired",
                        }
                    )
                start_idx = int(parts[1])
            ordered = (
                sorted(rows, key=lambda r: r[sort_field], reverse=reverse)
                if sort_field
                else list(rows)
            )
            page = ordered[start_idx : start_idx + limit]
            nxt = start_idx + len(page)
            return BackendResponse.json_response(
                {
                    "path": rel,
                    "table": "",
                    "rows": [{"key": f"k.{r['id']}", "cells": r} for r in page],
                    "columns": ["id", "task", "score"],
                    "next_after": f"p.{nxt}.{gen}" if nxt < len(ordered) else None,
                    "complete": True,
                    "truncated": False,
                    "generation": gen,
                    "count": len(ordered),
                    "count_complete": True,
                }
            )
        key = req.query.get("key", "")
        match = next((r for r in rows if f"k.{r['id']}" == key), None)
        if match is None:
            return BackendResponse.json_response(
                {
                    "type": "table_error",
                    "path": rel,
                    "code": "record_not_found",
                    "error": "missing",
                },
                status=404,
            )
        if action == "card":
            return BackendResponse.json_response(
                {"path": rel, "key": key, "label": str(match["task"]), "fields": match}
            )
        return BackendResponse.json_response(
            {
                "path": rel,
                "table": "",
                "key": key,
                "generation": gen,
                "fields": match,
                "backrefs": [],
            }
        )

    bapp.table_source("py-demo", "py-grid", handler=_table_handler)
    httpd = bapp.make_http_server("127.0.0.1", 0)
    port = int(httpd.server_address[1])
    thread = threading.Thread(
        target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    return bapp, BackendEndpoint(backend_id, "127.0.0.1", port), token, httpd, thread


def _install_fresh_manager(root: Path) -> Generator[BackendManager]:
    old_root = server._inventory_root_provider()
    old_manager = server.app.state.backend_manager
    server._set_root_dir(root)
    fresh = BackendManager(
        build_base_snapshot(server._LOADED_PLUGINS, asset_trees=server._PLUGIN_ASSET_TREES),
        served_root_provider=server._inventory_root_provider,
    )
    server.app.state.backend_manager = fresh
    server._BACKEND_MANAGER = fresh
    try:
        yield fresh
    finally:
        asyncio.run(fresh.aclose())
        if old_root is not None:
            server._set_root_dir(old_root)
        server.app.state.backend_manager = old_manager
        server._BACKEND_MANAGER = old_manager


# ── Manifest & overlay conflict tests ─────────────────────────────────────────────────


def test_log_adapter_match_head_bounds_and_builtin_protection() -> None:
    # Valid predicate matches equals + in + prefix + has_any_key
    pred = LogAdapterMatchHead.model_validate(
        {
            "equals": {"engine": "wf", "v": 1},
            "in": {"level": ["info", "warn"]},
            "prefix": {"event": "step."},
            "has_any_key": ["run_id", "step_id"],
        }
    )
    assert pred.matches_head(
        [
            '{"engine":"wf","v":1,"level":"info","event":"step.start","run_id":"r1"}',
        ]
    )
    # Type safety: bool True must not equal int 1
    assert not pred.matches_head(
        [
            '{"engine":"wf","v":true,"level":"info","event":"step.start","run_id":"r1"}',
        ]
    )
    # Empty predicate rejected
    with pytest.raises(ValueError, match="at least one"):
        LogAdapterMatchHead.model_validate({})

    # Remote plugin cannot shadow built-in adapter ID ("claude")
    from metabrowser.backends.protocol import BackendAssetEntry, BackendPluginDeclaration

    def _decl(plugin_name: str, adapter_id: str) -> BackendPluginDeclaration:
        toml = f"""
[plugin]
name = "{plugin_name}"
version = "0.1.0"
sdk_version = "{PLUGIN_SDK_VERSION}"

[[log_adapter]]
id = "{adapter_id}"
[log_adapter.match_head]
equals = {{ engine = "custom" }}
"""
        return BackendPluginDeclaration(
            name=plugin_name,
            manifest_toml=toml,
            assets=[BackendAssetEntry(path="index.js", sha256="a" * 64, bytes=10)],
        )

    shadow = parse_remote_plugin_declaration("b1", _decl("shadow-log", "claude"))
    res = resolve_remote_overlay((), (shadow,), builtin_log_adapters=("claude", "codex", "unknown"))
    assert len(res.accepted) == 0
    assert any("cannot override built-in log adapter 'claude'" in d for d in res.diagnostics)

    # Canonical tie-break across two backends declaring the same custom adapter ID
    p_a = parse_remote_plugin_declaration("alpha", _decl("p-alpha", "shared-wf"))
    p_z = parse_remote_plugin_declaration("zeta", _decl("p-zeta", "shared-wf"))
    res1 = resolve_remote_overlay((), (p_z, p_a), builtin_log_adapters=("unknown",))
    res2 = resolve_remote_overlay((), (p_a, p_z), builtin_log_adapters=("unknown",))
    assert [p.backend_id for p in res1.accepted] == ["alpha"]
    assert [p.backend_id for p in res2.accepted] == ["alpha"]

    # Duplicate log_adapter IDs inside one manifest rejected
    dup_manifest = PluginManifest.model_validate(
        {
            "plugin": {"name": "dup", "sdk_version": PLUGIN_SDK_VERSION},
            "log_adapter": [
                {"id": "dup-id", "match_head": {"equals": {"a": 1}}},
                {"id": "dup-id", "match_head": {"equals": {"b": 2}}},
            ],
        }
    )
    assert any(
        "declared more than once" in p for p in dup_manifest.validate_consistency(remote=True)
    )


# ── Polyglot conformance: Python AND Node ─────────────────────────────────────────────


@pytest.mark.parametrize("backend_kind", ["python", "node"])
def test_polyglot_log_table_and_container_conformance(
    tmp_path: Path,
    backend_kind: str,
) -> None:
    """Prove BOTH Python (BackendApp) and Node (node_mock_backend.mjs) pass full
    conformance for:
    - declarative [[log_adapter]] stateless /api/file + non-caching degraded fallback
    - stateful /api/stream with 2 concurrent readers + 410 Gone + lost-reply re-prime
    - wire-backed [[table_source]] paged rows, stale cursor, invalid query, record, card
    - remote [[kind]].container.children virtual child resolution
    """
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    if backend_kind == "node":
        node_srv = _RunningNodeBackend(tmp_path, backend_id="node-demo")
        endpoint = node_srv.endpoint
        token = node_srv.token
        backend_id = "node-demo"
        plugin_name = "node-demo"
        adapter_id = "node-workflow"
        engine_val = "node-wf"
        grid_file = "metrics.nodegrid"
        bundle_file = "run.nodebundle"
        kind_log = "node-demo-log"
        kind_bundle = "node-demo-bundle"
        cleanup = node_srv.close
    else:
        _bapp, endpoint, token, httpd, _thr = _start_python_extension_backend(tmp_path)
        backend_id = "py-ext"
        plugin_name = "py-demo"
        adapter_id = "py-workflow"
        engine_val = "py-wf"
        grid_file = "metrics.pygrid"
        bundle_file = "run.pybundle"
        kind_log = "py-log"
        kind_bundle = "py-bundle"
        cleanup = lambda: (httpd.shutdown(), httpd.server_close())

    # Write domain fixtures in the worktree
    log_lines = [
        json.dumps({"engine": engine_val, "run_id": "run-42", "step": "fetch", "duration_ms": 100}),
        json.dumps({"engine": engine_val, "step": "transform", "duration_ms": 250}),
        json.dumps({"engine": engine_val, "step": "verify", "duration_ms": 150}),
        json.dumps({"engine": engine_val, "step": "publish", "duration_ms": 50, "status": "done"}),
    ]
    log_path = worktree / "workflow.jsonl"
    log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    (worktree / grid_file).write_text(
        json.dumps(
            {
                "rows": [
                    {"id": 1, "task": "ingest", "score": 0.72},
                    {"id": 2, "task": "rank", "score": 0.95},
                    {"id": 3, "task": "export", "score": 0.88},
                ]
            }
        ),
        encoding="utf-8",
    )
    (worktree / bundle_file).write_text(
        json.dumps(
            {
                "entries": [
                    {"name": "stage-1", "badge": "ok"},
                    {"name": "stage-2", "badge": "ok"},
                ]
            }
        ),
        encoding="utf-8",
    )

    try:
        gen_mgr = _install_fresh_manager(worktree)
        manager = next(gen_mgr)
        try:
            with TestClient(server.app) as client:
                asyncio.run(
                    manager.attach_external(
                        backend_id,
                        endpoint,
                        token=token,
                        served_root=worktree,
                    )
                )

                # ── 1. Stateless /api/file remote log adapter ────────────────────
                t0 = time.perf_counter()
                r_file = client.get("/api/file?path=workflow.jsonl")
                t_log_s = time.perf_counter() - t0
                assert r_file.status_code == 200, r_file.text
                f_body = r_file.json()
                assert f_body["kind"] == kind_log
                assert f_body["summary"]["adapter"] == adapter_id
                assert f_body["summary"]["is_done"] is True
                continuous_events = f_body["events"]
                assert len(continuous_events) == 4
                assert continuous_events[3]["raw"]["_run_id"] == "run-42"
                assert continuous_events[3]["raw"]["_cumulative_ms"] == 550
                assert t_log_s < 2.0

                # ── 2. Wire-backed [[table_source]] conformance ──────────────────
                t1 = time.perf_counter()
                r_tables = client.get(f"/api/plugin/table/tables?path={grid_file}")
                assert r_tables.status_code == 200, r_tables.text
                assert r_tables.json()["tables"][0]["estimate"] == 3

                r_schema = client.get(f"/api/plugin/table/schema?path={grid_file}")
                assert r_schema.status_code == 200
                assert [f["name"] for f in r_schema.json()["fields"]] == ["id", "task", "score"]

                # Page 1 + Page 2 sorted desc by score
                r_p1 = client.get(
                    f"/api/plugin/table/rows?path={grid_file}&sort=score&order=desc&limit=2"
                )
                assert r_p1.status_code == 200
                p1 = r_p1.json()
                assert [row["cells"]["id"] for row in p1["rows"]] == [2, 3]
                assert p1["next_after"] is not None

                r_p2 = client.get(
                    f"/api/plugin/table/rows?path={grid_file}&sort=score&order=desc&limit=2&after={p1['next_after']}"
                )
                assert r_p2.status_code == 200
                p2 = r_p2.json()
                assert [row["cells"]["id"] for row in p2["rows"]] == [1]
                assert p2["next_after"] is None

                # Stale cursor -> cursor_expired
                r_stale = client.get(f"/api/plugin/table/rows?path={grid_file}&after=p.2.stale_gen")
                assert r_stale.status_code == 200
                assert r_stale.json()["complete"] is False
                assert r_stale.json()["reason"] == "cursor_expired"

                # Invalid query refused with 400 bad_query (both core-checked & backend-checked)
                r_bad_limit = client.get(f"/api/plugin/table/rows?path={grid_file}&limit=0")
                assert r_bad_limit.status_code == 400
                assert r_bad_limit.json()["code"] == "bad_query"

                r_bad_sort = client.get(f"/api/plugin/table/rows?path={grid_file}&sort=nope")
                assert r_bad_sort.status_code == 400
                assert r_bad_sort.json()["code"] == "bad_query"

                # Record + Card
                r_rec = client.get(f"/api/plugin/table/record?path={grid_file}&key=k.2")
                assert r_rec.status_code == 200
                assert r_rec.json()["fields"]["task"] == "rank"

                r_card = client.get(f"/api/plugin/table/card?path={grid_file}&key=k.2")
                assert r_card.status_code == 200
                assert r_card.json()["label"] == "rank"
                assert time.perf_counter() - t1 < 2.0

                # ── 3. Remote [[kind]].container.children ────────────────────────
                r_children = client.get(
                    f"/api/plugin/{plugin_name}/bundle-children?path={bundle_file}"
                )
                assert r_children.status_code == 200, r_children.text
                children = r_children.json()["children"]
                assert [c["path"] for c in children] == [
                    f"{bundle_file}/stage-1",
                    f"{bundle_file}/stage-2",
                ]

                r_virtual = client.get(f"/api/file?path={bundle_file}/stage-1")
                assert r_virtual.status_code == 200, r_virtual.text
                v_body = r_virtual.json()
                assert v_body["kind"] == kind_bundle
                assert v_body["container"] == bundle_file
                assert v_body["container_inner"] == "stage-1"
                assert v_body["views"][0]["id"] == "bundle-view"

                # ── 4. Stateful log stream: 2 concurrent readers, 410 Gone, lost reply ──
                snap = manager.worktree_snapshot
                remote_target = snap.remote_log_adapters[adapter_id]
                raw_client = snap.backend_clients[backend_id]

                async def _verify_stateful_recovery() -> None:
                    # Two concurrent readers on the same growing file stay isolated
                    sess_a = RemoteLogStreamSession(remote_target, raw_client)
                    sess_b = RemoteLogStreamSession(remote_target, raw_client)

                    line0_bytes = len((log_lines[0] + "\n").encode("utf-8"))
                    line01_bytes = len(("\n".join(log_lines[:2]) + "\n").encode("utf-8"))
                    line012_bytes = len(("\n".join(log_lines[:3]) + "\n").encode("utf-8"))

                    # Both readers parse line 0 and line 1 concurrently
                    ev_a0, ev_b0 = await asyncio.gather(
                        sess_a.parse_lines(
                            [log_lines[0]], filepath=log_path, prev_acknowledged_cursor=0
                        ),
                        sess_b.parse_lines(
                            [log_lines[0]], filepath=log_path, prev_acknowledged_cursor=0
                        ),
                    )
                    ev_a1, ev_b1 = await asyncio.gather(
                        sess_a.parse_lines(
                            [log_lines[1]], filepath=log_path, prev_acknowledged_cursor=line0_bytes
                        ),
                        sess_b.parse_lines(
                            [log_lines[1]], filepath=log_path, prev_acknowledged_cursor=line0_bytes
                        ),
                    )

                    # Force backend session expiration -> 410 Gone on next batch!
                    status, _ = await raw_client.call_json_extension(
                        method="POST",
                        target=f"/_mb/hook/{plugin_name}/expire-sessions",
                    )
                    assert status == 200

                    # Reader A sends line 2 -> hits 410 Gone -> abandons & re-primes [0, line01_bytes) -> exact state!
                    ev_a2 = await sess_a.parse_lines(
                        [log_lines[2]],
                        filepath=log_path,
                        prev_acknowledged_cursor=line01_bytes,
                    )
                    assert sess_a.reprime_count == 1
                    assert ev_a2[0]["raw"]["_run_id"] == "run-42"
                    assert ev_a2[0]["raw"]["_cumulative_ms"] == 500

                    # Simulate a LOST REPLY after backend already advanced seq on line 3!
                    real_call = raw_client.call_json_extension
                    dropped_once = {"done": False}

                    async def _drop_first_reply(
                        *args: Any, **kwargs: Any
                    ) -> tuple[int, dict[str, object]]:
                        res = await real_call(*args, **kwargs)
                        if not dropped_once["done"] and kwargs.get("json_body", {}).get(
                            "lines"
                        ) == [log_lines[3]]:
                            dropped_once["done"] = True
                            raise BackendTimeoutError("simulated lost reply after server commit")
                        return res

                    raw_client.call_json_extension = _drop_first_reply  # type: ignore[method-assign]
                    try:
                        ev_a3 = await sess_a.parse_lines(
                            [log_lines[3]],
                            filepath=log_path,
                            prev_acknowledged_cursor=line012_bytes,
                        )
                    finally:
                        raw_client.call_json_extension = real_call  # type: ignore[method-assign]

                    assert sess_a.reprime_count == 2
                    reconstructed = [*ev_a0, *ev_a1, *ev_a2, *ev_a3]
                    assert reconstructed == continuous_events

                    # Reader B also recovers cleanly and matches continuous parse identically
                    ev_b2 = await sess_b.parse_lines(
                        [log_lines[2]],
                        filepath=log_path,
                        prev_acknowledged_cursor=line01_bytes,
                    )
                    ev_b3 = await sess_b.parse_lines(
                        [log_lines[3]],
                        filepath=log_path,
                        prev_acknowledged_cursor=line012_bytes,
                    )
                    assert [*ev_b0, *ev_b1, *ev_b2, *ev_b3] == continuous_events
                    await sess_a.aclose()
                    await sess_b.aclose()

                asyncio.run(_verify_stateful_recovery())

                # ── 5. Real _tail_jsonl SSE generator primed at cursor > 0 ───────
                stream_file = worktree / "live.jsonl"
                stream_file.write_text(log_lines[0] + "\n" + log_lines[1] + "\n", encoding="utf-8")
                initial_cursor = stream_file.stat().st_size

                async def _run_sse_tail() -> dict[str, Any]:
                    gen: Any = _tail_jsonl(
                        stream_file, initial_cursor, runtime=manager.worktree_snapshot
                    )
                    try:
                        # Append line 2 right after starting the primed stream
                        async def _append_later() -> None:
                            await asyncio.sleep(0.15)
                            with stream_file.open("a", encoding="utf-8") as fh:
                                fh.write(log_lines[2] + "\n")

                        writer_task = asyncio.create_task(_append_later())
                        frame = await asyncio.wait_for(anext(gen), timeout=5.0)
                        await writer_task
                        text = frame.decode("utf-8")
                        data_line = next(
                            line.removeprefix("data: ")
                            for line in text.splitlines()
                            if line.startswith("data: ")
                        )
                        return json.loads(data_line)
                    finally:
                        await gen.aclose()

                sse_payload = asyncio.run(_run_sse_tail())
                assert sse_payload["adapter"] == adapter_id
                assert len(sse_payload["events"]) == 1
                assert sse_payload["events"][0]["raw"]["_run_id"] == "run-42"
                assert sse_payload["events"][0]["raw"]["_cumulative_ms"] == 500

        finally:
            with pytest.raises(StopIteration):
                next(gen_mgr)
    finally:
        cleanup()


def test_degraded_remote_log_adapter_fallback_is_never_cached(tmp_path: Path) -> None:
    """When a remote log adapter fails, core falls back to generic JSONL and NEVER caches it."""
    worktree = tmp_path / "wt"
    worktree.mkdir()
    _bapp, endpoint, token, httpd, _thr = _start_python_extension_backend(
        tmp_path, backend_id="py-deg"
    )

    log_path = worktree / "degraded.jsonl"
    log_path.write_text(
        json.dumps({"engine": "py-wf", "run_id": "r-9", "step": "build", "duration_ms": 40}) + "\n",
        encoding="utf-8",
    )

    gen_mgr = _install_fresh_manager(worktree)
    manager = next(gen_mgr)
    try:
        asyncio.run(manager.attach_external("py-deg", endpoint, token=token, served_root=worktree))
        snap = manager.worktree_snapshot
        adapter_id, target = detect_effective_log_adapter(
            log_path.read_text(encoding="utf-8").splitlines(), snap
        )
        assert adapter_id == "py-workflow" and target is not None

        # Kill the backend so the remote parse fails and falls back!
        httpd.shutdown()
        httpd.server_close()

        degraded = asyncio.run(
            parse_jsonl_with_remote_adapter_async(log_path, snap, manager=manager)
        )
        assert degraded.get("degraded") is True
        assert degraded["summary"]["adapter"] == "unknown"
        assert "failed" in degraded["summary"]["warning"]

        # Crucial invariant: degraded fallback MUST NOT be stored in _PARSE_CACHE!
        cache_read = _PARSE_CACHE.read(log_path, variant=snap.overlay_digest)
        assert cache_read.hit is False
    finally:
        with pytest.raises(StopIteration):
            next(gen_mgr)
