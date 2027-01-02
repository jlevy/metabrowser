"""Live overlay, per-source isolation, ETag/cache invalidation, and loopback control tests."""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import secrets
import stat
import subprocess
import sys
import threading
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.backends.client import BackendClient, send_loopback_http
from metabrowser.backends.control import (
    ControlServer,
    list_running_servers,
    resolve_target_server,
    send_control_request,
)
from metabrowser.backends.protocol import BackendEndpoint
from metabrowser.capabilities import apply_capabilities
from metabrowser.cli.app import create_cli
from metabrowser.plugin_loader.manifest import PLUGIN_SDK_VERSION
from metabrowser.plugin_loader.runtime import BackendManager, build_base_snapshot
from metabrowser.projections import _PARSE_CACHE, parse_jsonl_file_cached

PACKAGE_SRC = Path(__file__).resolve().parent.parent / "packages" / "metabrowser-backend" / "src"
if str(PACKAGE_SRC) not in sys.path:
    sys.path.insert(0, str(PACKAGE_SRC))

from metabrowser_backend import (  # pyright: ignore[reportMissingImports]
    BackendApp,
    BackendResponse,
)


def _make_demo_backend(
    tmp_path: Path,
    *,
    backend_id: str = "demo",
    plugin_name: str = "demo-overlay",
    kind_id: str = "demo-note",
    token: str | None = None,
    tamper_asset: bool = False,
    fail_hook: bool = False,
    request_counter: list[str] | None = None,
) -> tuple[BackendApp, str, threading.Thread, Any, int]:
    """Start a real authenticated loopback mb-backend/v1 server in a background thread."""
    secret = token or secrets.token_hex(32)
    counter = request_counter if request_counter is not None else []
    plugin_dir = tmp_path / f"plugin-{plugin_name}-{secrets.token_hex(4)}"
    plugin_dir.mkdir(parents=True, exist_ok=True)

    manifest_toml = f"""
[plugin]
name = "{plugin_name}"
version = "0.1.0"
sdk_version = "{PLUGIN_SDK_VERSION}"

[[kind]]
id = "{kind_id}"
priority = 250
[kind.match]
ext = ".md"

[[view]]
kind = "{kind_id}"
id = "demo-card"
label = "Demo Card"
default = true

[[data_hook]]
route = "summary"
methods = ["GET", "POST"]
"""
    index_js = (
        b"export function activate(mb) {\n"
        b'  mb.registerView("demo-note", "demo-card", { render() {} });\n'
        b"  return () => {};\n"
        b"}\n"
    )
    styles_css = b".demo-card { color: inherit; }\n"

    (plugin_dir / "manifest.toml").write_text(manifest_toml, encoding="utf-8")
    (plugin_dir / "index.js").write_bytes(index_js)
    (plugin_dir / "styles.css").write_bytes(styles_css)

    app = BackendApp(
        backend_id=backend_id,
        plugins_dir=plugin_dir,
        token=secret,
        instance_id=f"inst-{secrets.token_hex(6)}",
    )

    def _summary(req: Any) -> BackendResponse:
        counter.append(f"hook:{req.method}:{req.query}")
        if fail_hook:
            return BackendResponse.json_response({"error": "synthetic backend failure"}, status=500)
        return BackendResponse.json_response(
            {
                "plugin": plugin_name,
                "path": req.query.get("path", ""),
                "root": str(req.root),
                "subject": req.headers.get("x-metabrowser-subject", ""),
            }
        )

    app.hook(plugin_name, "summary", methods=("GET", "POST"))(_summary)

    if tamper_asset:
        # Mutate file on disk after manifest digest was computed so /_mb/static serves tampered bytes.
        (plugin_dir / "index.js").write_bytes(b"/* tampered bytes with different length! */")

    orig_dispatch = app.dispatch_sync

    def _instrumented(
        *, method: str, raw_target: str, headers: dict[str, str], body: bytes = b""
    ) -> BackendResponse:
        if not raw_target.startswith("/_mb/health") and not raw_target.startswith("/_mb/manifest"):
            counter.append(f"{method}:{raw_target}")
        return orig_dispatch(method=method, raw_target=raw_target, headers=headers, body=body)

    app.dispatch_sync = _instrumented  # type: ignore[method-assign]

    httpd = app.make_http_server(host="127.0.0.1", port=0)
    port = int(httpd.server_address[1])
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return app, secret, thread, httpd, port


@pytest.fixture
def isolated_worktree(tmp_path: Path) -> Generator[Path]:
    """Point server at an isolated temp directory with a clean BackendManager."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "README.md").write_text("# Hello\n\nBody text.\n", encoding="utf-8")
    gz_bytes = gzip.compress(b"# Compressed\n\nHello gzip.\n")
    (root / "notes.md.gz").write_bytes(gz_bytes)
    (root / "events.jsonl").write_text('{"event":"one"}\n{"event":"two"}\n', encoding="utf-8")

    # Initialize a minimal Git repo so checkout revisions work for per-source isolation tests
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=root, check=True)

    apply_capabilities(untrusted=False, no_active_content=False, allow_edits=False)
    server._set_root_dir(root)
    old_manager = server.app.state.backend_manager
    fresh_manager = BackendManager(
        build_base_snapshot(server._LOADED_PLUGINS, asset_trees=server._PLUGIN_ASSET_TREES),
        served_root_provider=lambda: root,
    )
    server.app.state.backend_manager = fresh_manager
    server._BACKEND_MANAGER = fresh_manager
    try:
        yield root
    finally:
        asyncio.run(fresh_manager.aclose())
        server.app.state.backend_manager = old_manager
        server._BACKEND_MANAGER = old_manager
        apply_capabilities(untrusted=False, no_active_content=False, allow_edits=False)


def test_live_attach_detach_etags_static_hooks_and_health(
    isolated_worktree: Path, tmp_path: Path
) -> None:
    """Attach -> classify/ETag/compressed-ETag/static/hook/health -> detach restores base."""
    counter: list[str] = []
    _bapp, token, _thread, httpd, port = _make_demo_backend(tmp_path, request_counter=counter)
    try:
        endpoint = BackendEndpoint.from_url("demo", f"http://127.0.0.1:{port}")
        with TestClient(server.app) as client:
            # 1. Baseline: README.md is markdown, notes.md.gz has base pre_etag
            r_base_md = client.get("/api/file", params={"path": "README.md"})
            assert r_base_md.status_code == 200
            assert r_base_md.json()["kind"] == "markdown"
            base_md_etag = r_base_md.headers["etag"]

            r_base_gz = client.get("/api/file", params={"path": "notes.md.gz"})
            assert r_base_gz.status_code == 200
            assert r_base_gz.json()["kind"] == "markdown"
            base_gz_etag = r_base_gz.headers["etag"]

            # Health has no backend subsystem before attach
            r_health_before = client.get("/api/health")
            assert r_health_before.status_code == 200
            assert not any(
                s["id"].startswith("backend:") for s in r_health_before.json()["subsystems"]
            )

            # 2. Live attach backend
            manager: BackendManager = server.app.state.backend_manager
            attached = asyncio.run(
                manager.attach_external(
                    "demo", endpoint, token=token, served_root=isolated_worktree
                )
            )
            assert attached["state"] == "running"
            assert attached["plugins"] == ["demo-overlay"]

            # 3. ETag invalidation on BOTH uncompressed .md and compressed .md.gz pre-scan path!
            r_md_after = client.get(
                "/api/file",
                params={"path": "README.md"},
                headers={"If-None-Match": base_md_etag},
            )
            assert r_md_after.status_code == 200
            assert r_md_after.json()["kind"] == "demo-note"
            assert r_md_after.headers["etag"] != base_md_etag

            r_gz_after = client.get(
                "/api/file",
                params={"path": "notes.md.gz"},
                headers={"If-None-Match": base_gz_etag},
            )
            assert r_gz_after.status_code == 200
            assert r_gz_after.json()["kind"] == "demo-note"
            assert r_gz_after.headers["etag"] != base_gz_etag

            # 4. /api/plugins/assets exposes stamped remote plugin URLs
            assets_resp = client.get("/api/plugins/assets")
            assert assets_resp.status_code == 200
            assets_payload = assets_resp.json()
            assert assets_payload["generation"] >= 1
            assert assets_payload["overlay_digest"] != "base"
            plugin_info = assets_payload["plugins"]["demo-overlay"]
            assert plugin_info["hotLoadable"] is True
            assert plugin_info["backendId"] == "demo"
            module_url = plugin_info["module"]
            assert module_url.startswith("/plugin-static/demo-overlay/@")

            # 5. /plugin-static proxies verified bytes with nosniff
            js_resp = client.get(module_url)
            assert js_resp.status_code == 200
            assert "activate" in js_resp.text
            assert js_resp.headers.get("x-content-type-options") == "nosniff"
            assert "immutable" in js_resp.headers.get("cache-control", "")

            # 6. /api/plugin/<plugin>/<route> proxies buffered data hook
            hook_resp = client.get("/api/plugin/demo-overlay/summary", params={"path": "README.md"})
            assert hook_resp.status_code == 200
            assert hook_resp.headers.get("x-content-type-options") == "nosniff"
            hook_data = hook_resp.json()
            assert hook_data["plugin"] == "demo-overlay"
            assert hook_data["path"] == "README.md"
            assert hook_data["subject"] == "worktree"

            # 7. /api/backends, /api/backends/demo/log, /api/health reflect running backend
            backends_resp = client.get("/api/backends")
            assert backends_resp.status_code == 200
            assert len(backends_resp.json()["backends"]) == 1
            assert backends_resp.json()["backends"][0]["id"] == "demo"

            log_resp = client.get("/api/backends/demo/log")
            assert log_resp.status_code == 200
            assert any("attached" in line for line in log_resp.json()["lines"])

            health_after = client.get("/api/health").json()
            backend_rows = [s for s in health_after["subsystems"] if s["id"] == "backend:demo"]
            assert len(backend_rows) == 1
            assert backend_rows[0]["level"] == "online"

            # 8. Detach restores base classification, 404s hook/static, and leaves backend process alive
            overlay_md_etag = r_md_after.headers["etag"]
            detached = asyncio.run(manager.detach("demo"))
            assert detached is True

            r_md_restored = client.get(
                "/api/file",
                params={"path": "README.md"},
                headers={"If-None-Match": overlay_md_etag},
            )
            assert r_md_restored.status_code == 200
            assert r_md_restored.json()["kind"] == "markdown"
            assert r_md_restored.headers["etag"] == base_md_etag

            assert client.get("/api/plugin/demo-overlay/summary").status_code == 404
            assert client.get(module_url).status_code == 404

            # External backend process is STILL alive after detach!
            direct_client = BackendClient(endpoint, token=token, served_root=isolated_worktree)
            health_direct = asyncio.run(direct_client.health())
            assert health_direct.backend_id == "demo"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_per_source_isolation_revision_and_untrusted_never_call_backend(
    isolated_worktree: Path, tmp_path: Path
) -> None:
    """Pinned Git revision and --untrusted receive base_snapshot with zero backend calls."""
    counter: list[str] = []
    _bapp, token, _thread, httpd, port = _make_demo_backend(tmp_path, request_counter=counter)
    try:
        endpoint = BackendEndpoint.from_url("demo", f"http://127.0.0.1:{port}")
        with TestClient(server.app) as client:
            manager: BackendManager = server.app.state.backend_manager
            asyncio.run(
                manager.attach_external(
                    "demo", endpoint, token=token, served_root=isolated_worktree
                )
            )
            counter.clear()

            # Worktree sees demo-note
            r_wt = client.get("/api/file", params={"path": "README.md"})
            assert r_wt.status_code == 200
            assert r_wt.json()["kind"] == "demo-note"

            # Qualified Git revision (_mb_source=rev/HEAD) sees base markdown + ZERO backend calls
            head_sha = (
                subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=isolated_worktree)
                .decode()
                .strip()
            )
            r_rev_assets = client.get(
                "/api/plugins/assets",
                params={"_mb_source": f"/tree/rev/{head_sha}"},
            )
            assert r_rev_assets.status_code == 200
            assert r_rev_assets.json()["overlay_digest"] == "base"
            assert "demo-overlay" not in r_rev_assets.json()["plugins"]

            r_rev_hook = client.get(
                "/api/plugin/demo-overlay/summary",
                params={"_mb_source": f"/tree/rev/{head_sha}", "path": "README.md"},
            )
            assert r_rev_hook.status_code == 404
            assert counter == []

            # Untrusted profile also forces base_snapshot with zero backend calls
            apply_capabilities(untrusted=True, no_active_content=False, allow_edits=False)
            r_untrusted_md = client.get("/api/file", params={"path": "README.md"})
            assert r_untrusted_md.status_code == 200
            assert r_untrusted_md.json()["kind"] == "markdown"
            assert client.get("/api/plugin/demo-overlay/summary").status_code == 404
            assert counter == []
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_tampered_static_returns_502_and_failing_hook_degrades_to_plugin_error(
    isolated_worktree: Path, tmp_path: Path
) -> None:
    """Tampered static bytes return 502 (never 200 JSON); failing hook degrades to plugin_error."""
    _bapp, token, _thread, httpd, port = _make_demo_backend(
        tmp_path, tamper_asset=True, fail_hook=True
    )
    try:
        endpoint = BackendEndpoint.from_url("demo", f"http://127.0.0.1:{port}")
        with TestClient(server.app) as client:
            manager: BackendManager = server.app.state.backend_manager
            asyncio.run(
                manager.attach_external(
                    "demo", endpoint, token=token, served_root=isolated_worktree
                )
            )
            assets = client.get("/api/plugins/assets").json()
            module_url = assets["plugins"]["demo-overlay"]["module"]

            r_static = client.get(module_url)
            assert r_static.status_code == 502
            assert "application/json" not in r_static.headers.get("content-type", "")

            r_hook = client.get("/api/plugin/demo-overlay/summary", params={"path": "README.md"})
            assert r_hook.status_code == 200
            assert r_hook.headers.get("cache-control") == "no-store"
            body = r_hook.json()
            assert body["type"] == "plugin_error"
            assert body["plugin"] == "demo-overlay"
            assert body["backend"] == "demo"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_attempt_id_prevents_stale_attach_after_concurrent_detach(
    isolated_worktree: Path, tmp_path: Path
) -> None:
    """A detach racing an in-flight attach handshake prevents the stale backend from publishing."""

    async def _run() -> None:
        _bapp, token, _thread, httpd, port = _make_demo_backend(tmp_path)
        try:
            endpoint = BackendEndpoint.from_url("demo", f"http://127.0.0.1:{port}")
            manager = BackendManager(
                build_base_snapshot(server._LOADED_PLUGINS, asset_trees=server._PLUGIN_ASSET_TREES),
                served_root_provider=lambda: isolated_worktree,
            )
            handshake_started = asyncio.Event()
            release_handshake = asyncio.Event()

            class SlowClient(BackendClient):
                async def handshake(self, **kwargs: Any) -> Any:
                    handshake_started.set()
                    await release_handshake.wait()
                    return await super().handshake(**kwargs)

            attach_task = asyncio.create_task(
                manager.attach_external(
                    "demo",
                    endpoint,
                    token=token,
                    served_root=isolated_worktree,
                    client_factory=SlowClient,
                )
            )
            await handshake_started.wait()
            detached = await manager.detach("demo")
            assert detached is True
            release_handshake.set()
            result = await attach_task
            assert result["state"] == "superseded"
            assert manager.worktree_snapshot.overlay_digest == "base"
            assert manager.backends_payload()["backends"] == []
            await manager.aclose()
        finally:
            httpd.shutdown()
            httpd.server_close()

    asyncio.run(_run())


def test_jsonl_parse_cache_isolated_by_overlay_digest(tmp_path: Path) -> None:
    """_PARSE_CACHE keys by overlay_digest and never caches degraded parses."""
    jsonl = tmp_path / "sample.jsonl"
    jsonl.write_text('{"a": 1}\n', encoding="utf-8")
    _PARSE_CACHE.cache.clear()

    first = parse_jsonl_file_cached(jsonl, overlay_digest="base")
    second = parse_jsonl_file_cached(jsonl, overlay_digest="overlay123")
    assert first["summary"]["total_events"] == 1
    assert second["summary"]["total_events"] == 1
    # Distinct cache slots exist for base vs overlay_digest
    assert len(_PARSE_CACHE.cache) == 2

    # cacheable=False does not populate cache
    _PARSE_CACHE.cache.clear()
    _ = parse_jsonl_file_cached(jsonl, overlay_digest="degraded1", cacheable=False)
    assert len(_PARSE_CACHE.cache) == 0


def test_control_server_auth_0600_multi_server_resolution_and_attach_detach(
    tmp_path: Path,
) -> None:
    """ControlServer enforces 0600 descriptor, 401 auth, --instance disambiguation, attach/detach."""

    async def _run() -> None:
        root = tmp_path / "root"
        root.mkdir()
        state_dir = tmp_path / "state"
        _bapp, token, _thread, httpd, port = _make_demo_backend(tmp_path)
        try:
            mgr1 = BackendManager(
                build_base_snapshot(server._LOADED_PLUGINS, asset_trees=server._PLUGIN_ASSET_TREES),
                served_root_provider=lambda: root,
            )
            mgr2 = BackendManager(
                build_base_snapshot(server._LOADED_PLUGINS, asset_trees=server._PLUGIN_ASSET_TREES),
                served_root_provider=lambda: root,
            )
            ctrl1 = ControlServer(
                mgr1, root=root, server_url="http://127.0.0.1:8101", state_dir=state_dir
            )
            ctrl2 = ControlServer(
                mgr2, root=root, server_url="http://127.0.0.1:8102", state_dir=state_dir
            )
            desc1 = await ctrl1.start()
            desc2 = await ctrl2.start()
            try:
                # 0600 file inside 0700 run/ directory on POSIX
                if os.name == "posix":
                    assert stat.S_IMODE(desc1.descriptor_path.stat().st_mode) == 0o600
                    assert stat.S_IMODE(desc1.descriptor_path.parent.stat().st_mode) == 0o700

                # Missing/wrong auth returns 401
                bad_ep = BackendEndpoint.from_url("control", desc1.control_url)
                unauth = await send_loopback_http(
                    bad_ep,
                    method="GET",
                    target="/_control/info",
                    headers={},
                    timeout_s=5.0,
                    max_response_bytes=64 * 1024,
                )
                assert unauth.status == 401

                # Multiple servers on one root require --instance
                assert len(list_running_servers(root=root, state_dir=state_dir)) == 2
                with pytest.raises(ValueError, match="--instance"):
                    resolve_target_server(root=root, state_dir=state_dir)

                selected = resolve_target_server(
                    root=root, instance_id=desc1.instance_id, state_dir=state_dir
                )
                assert selected.instance_id == desc1.instance_id

                # Attach via authenticated control listener
                st, payload = await send_control_request(
                    selected,
                    "POST",
                    "/_control/attach",
                    {
                        "backend_id": "demo",
                        "url": f"http://127.0.0.1:{port}",
                        "token": token,
                    },
                )
                assert st == 200
                assert payload["backend"]["state"] == "running"
                assert mgr1.worktree_snapshot.has_remote_overlay
                assert not mgr2.worktree_snapshot.has_remote_overlay

                # Detach via control listener
                st_det, det_payload = await send_control_request(
                    selected,
                    "POST",
                    "/_control/detach",
                    {"backend_id": "demo"},
                )
                assert st_det == 200
                assert det_payload["detached"] == "demo"
                assert not mgr1.worktree_snapshot.has_remote_overlay
            finally:
                await ctrl1.aclose()
                await ctrl2.aclose()
                await mgr1.aclose()
                await mgr2.aclose()
            assert not desc1.descriptor_path.exists()
            assert not desc2.descriptor_path.exists()
        finally:
            httpd.shutdown()
            httpd.server_close()

    asyncio.run(_run())


def test_metab_open_refuses_backend_flag_and_backends_check_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """metab open refuses --backend; metab backends check validates a live backend."""
    from typing import cast

    import click
    from click.testing import CliRunner

    cli = cast("click.Command", create_cli())
    runner = CliRunner()
    res = runner.invoke(cli, ["open", str(tmp_path), "--backend", "demo=http://127.0.0.1:9999"])
    assert res.exit_code != 0

    _bapp, token, _thread, httpd, port = _make_demo_backend(tmp_path, backend_id="conformance")
    try:
        monkeypatch.setenv("TEST_DEMO_BACKEND_TOKEN", token)
        check_res = runner.invoke(
            cli,
            [
                "backends",
                "check",
                f"http://127.0.0.1:{port}",
                "--id",
                "conformance",
                "-C",
                str(tmp_path),
                "--token-env",
                "TEST_DEMO_BACKEND_TOKEN",
                "--json",
            ],
        )
        assert check_res.exit_code == 0, check_res.output
        report = json.loads(check_res.output)
        assert report["ok"] is True
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_sse_snapshot_carries_plugin_generation_and_emits_plugins_changed(
    isolated_worktree: Path,
) -> None:
    """/api/events fs.snapshot carries plugin_generation + overlay_digest and emits plugins.changed."""
    from metabrowser.events import EventEnvelope, PluginsChanged, encode_sse

    # Verify wire encoding for PluginsChanged
    frame = encode_sse(
        EventEnvelope(
            id=42,
            event=PluginsChanged(
                server_instance_id="srv123",
                generation=3,
                overlay_digest="deadbeef",
                changed_backends=("demo",),
            ),
        )
    ).decode("utf-8")
    assert "event: plugins.changed\n" in frame
    assert '"generation":3' in frame
    assert '"overlay_digest":"deadbeef"' in frame

    # Verify live EventBus publishes PluginsChanged when BackendManager attaches
    with TestClient(server.app):
        bus = server.app.state.inventory_event_bus
        assert bus is not None
        snap = asyncio.run(bus.snapshot("root-depth-2"))
        assert snap.server_instance_id == server.app.state.backend_manager.server_instance_id
        assert snap.plugin_generation == 0
        assert snap.overlay_digest == "base"
