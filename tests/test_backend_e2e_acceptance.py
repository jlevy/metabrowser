"""First end-to-end acceptance test: worktree + revision tabs across live attach, SSE reconnect, and detach."""

from __future__ import annotations

import asyncio
import json
import secrets
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.backends.control import ControlServer, send_control_request
from metabrowser.capabilities import apply_capabilities
from metabrowser.plugin_loader.manifest import PLUGIN_SDK_VERSION
from metabrowser.plugin_loader.runtime import BackendManager, build_base_snapshot

PACKAGE_SRC = Path(__file__).resolve().parent.parent / "packages" / "metabrowser-backend" / "src"
if str(PACKAGE_SRC) not in sys.path:
    sys.path.insert(0, str(PACKAGE_SRC))

from metabrowser_backend import (  # pyright: ignore[reportMissingImports]
    BackendApp,
    BackendResponse,
)


def _run_node_reconcile(
    *,
    is_revision: bool,
    initial_assets: dict[str, Any],
    events: list[tuple[dict[str, Any], dict[str, Any]]],
) -> dict[str, Any]:
    """Drive the real production backend-overlay.js controller in Node against server payloads."""
    repo_root = Path(__file__).resolve().parent.parent
    script = """
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const staticDir = path.join(input.repoRoot, "src/metabrowser/static");
const ctx = {
  console: { log(){}, warn(){}, error(){} },
  setTimeout, clearTimeout, AbortController, AbortSignal, URL,
  document: { head: { append(){}, querySelectorAll(){ return []; } }, createElement(){ return { setAttribute(){}, addEventListener(){}, remove(){} }; }, addEventListener(){}, removeEventListener(){} },
  location: { origin: "http://127.0.0.1:8000", pathname: "/view/", hash: "" },
  dispatchEvent(){}, addEventListener(){}, removeEventListener(){},
  METABROWSER_SOURCE_KIND: input.isRevision ? "git_revision" : "filesystem",
  METABROWSER_SOURCE_PIN: input.isRevision ? { pin: "HEAD" } : null,
  METABROWSER_TREE_SOURCE: null,
};
ctx.window = ctx;
ctx.globalThis = ctx;
vm.createContext(ctx);
for (const mod of [
  "request-error.js","formatters.js","inventory-scope.js","contribution-registry.js",
  "resource-context.js","view-state.js","navigation.js","plugin-sdk.js","backend-overlay.js"
]) {
  const full = path.join(staticDir, mod);
  vm.runInContext(fs.readFileSync(full, "utf8"), ctx, { filename: full });
}
const mb = ctx.metabrowser;
const host = ctx.MetabrowserPluginHost;
const overlay = ctx.MetabrowserBackendOverlay;
mb.registerView("markdown", "document", { render(){} });
let overlayChanges = 0;
const ctrl = overlay.createOverlayController({
  registerView(k, v, s) { mb.registerView(k, v, s); return true; },
  unregisterView(k, v, s) { return host.unregisterView(k, v, s); },
  clearPluginCaches(n) { host.clearPluginCaches(n); },
  replaceAssetTable(c) { host.configureAssets(c); },
  getBaseSdk: () => mb,
  onOverlayChanged() { overlayChanges += 1; },
}, { window: ctx });
ctrl.applyAssetsConfig(input.initialAssets, { initial: true });
(async () => {
  const states = [ctrl.snapshotState()];
  for (const [signalMeta, assetsResp] of input.events) {
    await ctrl.reconcileFromServer(signalMeta, async () => assetsResp);
    states.push(ctrl.snapshotState());
  }
  process.stdout.write(JSON.stringify({ overlayChanges, states }));
})().catch((e) => { console.error(e); process.exit(1); });
"""
    proc = subprocess.run(
        ["node", "-e", script],
        input=json.dumps(
            {
                "repoRoot": str(repo_root),
                "isRevision": is_revision,
                "initialAssets": initial_assets,
                "events": events,
            }
        ),
        text=True,
        capture_output=True,
        check=True,
    )
    return dict(json.loads(proc.stdout))


def test_e2e_worktree_and_revision_tabs_across_attach_sse_reconnect_and_detach(
    tmp_path: Path,
) -> None:
    """Full vertical slice: worktree + revision tabs, live CLI attach, SSE disconnect, detach, reconnect."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Acceptance\n\nLive overlay test.\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=repo, check=True)
    head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo).decode().strip()

    # Build a real loopback mb-backend/v1 server with request counting
    plugin_dir = tmp_path / "acc_plugin"
    plugin_dir.mkdir()
    (plugin_dir / "manifest.toml").write_text(
        f"""
[plugin]
name = "accept-plugin"
version = "0.1.0"
sdk_version = "{PLUGIN_SDK_VERSION}"

[[kind]]
id = "accept-doc"
priority = 250
[kind.match]
ext = ".md"

[[view]]
kind = "accept-doc"
id = "accept-view"
label = "Accept"
default = true

[[data_hook]]
route = "info"
methods = ["GET"]
""",
        encoding="utf-8",
    )
    (plugin_dir / "index.js").write_text(
        'export function activate(mb) { mb.registerView("accept-doc", "accept-view", { render() {} }); return () => {}; }\n',
        encoding="utf-8",
    )
    token = secrets.token_hex(32)
    bapp = BackendApp(backend_id="accept", plugins_dir=plugin_dir, token=token)
    backend_calls: list[str] = []

    def _info(req: Any) -> BackendResponse:
        backend_calls.append(f"hook:{req.query.get('path', '')}")
        return BackendResponse.json_response({"ok": True, "path": req.query.get("path", "")})

    bapp.hook("accept-plugin", "info", methods=("GET",))(_info)

    httpd = bapp.make_http_server("127.0.0.1", 0)
    port = int(httpd.server_address[1])
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    apply_capabilities(untrusted=False, no_active_content=False, allow_edits=False)
    server._set_root_dir(repo)
    old_manager = server.app.state.backend_manager
    manager = BackendManager(
        build_base_snapshot(server._LOADED_PLUGINS, asset_trees=server._PLUGIN_ASSET_TREES),
        served_root_provider=lambda: repo,
    )
    server.app.state.backend_manager = manager
    server._BACKEND_MANAGER = manager
    server.app.state.enable_control_listener = True
    server.app.state.server_url = "http://127.0.0.1:8000/view/"
    server.app.state.control_state_dir = tmp_path / "state"

    try:
        with TestClient(server.app) as client:
            ctrl: ControlServer = server.app.state.control_server
            assert ctrl is not None and ctrl.descriptor_path is not None

            # Initial snapshot for both tabs
            wt_assets_0 = client.get("/api/plugins/assets").json()
            rev_assets_0 = client.get(
                "/api/plugins/assets", params={"_mb_source": f"/tree/rev/{head_sha}"}
            ).json()
            assert wt_assets_0["overlay_digest"] == "base"
            assert rev_assets_0["overlay_digest"] == "base"

            # Attach live via the authenticated loopback control listener (metab backends attach path)
            from metabrowser.backends.control import resolve_target_server

            desc = resolve_target_server(root=repo, state_dir=tmp_path / "state")
            st_att, att_payload = asyncio.run(
                send_control_request(
                    desc,
                    "POST",
                    "/_control/attach",
                    {"backend_id": "accept", "url": f"http://127.0.0.1:{port}", "token": token},
                )
            )
            assert st_att == 200
            assert att_payload["backend"]["state"] == "running"

            wt_assets_1 = client.get("/api/plugins/assets").json()
            rev_assets_1 = client.get(
                "/api/plugins/assets", params={"_mb_source": f"/tree/rev/{head_sha}"}
            ).json()
            assert "accept-plugin" in wt_assets_1["plugins"]
            assert "accept-plugin" not in rev_assets_1["plugins"]

            # Worktree tab fetches file + hook; revision tab fetches same path with ZERO backend calls
            r_wt_file = client.get("/api/file", params={"path": "README.md"})
            assert r_wt_file.json()["kind"] == "accept-doc"
            r_wt_hook = client.get("/api/plugin/accept-plugin/info", params={"path": "README.md"})
            assert r_wt_hook.status_code == 200 and r_wt_hook.json()["ok"] is True
            assert len(backend_calls) == 1

            backend_calls.clear()
            r_rev_hook = client.get(
                "/api/plugin/accept-plugin/info",
                params={"_mb_source": f"/tree/rev/{head_sha}", "path": "README.md"},
            )
            assert r_rev_hook.status_code == 404
            assert backend_calls == []

            # Simulate SSE disconnect -> live detach via control listener -> fresh fs.snapshot on reconnect
            st_det, _ = asyncio.run(
                send_control_request(desc, "POST", "/_control/detach", {"backend_id": "accept"})
            )
            assert st_det == 200

            bus = server.app.state.inventory_event_bus
            assert bus is not None
            reconnect_snap = asyncio.run(bus.snapshot("root-depth-2"))
            assert reconnect_snap.overlay_digest == "base"
            assert reconnect_snap.plugin_generation == manager.generation

            wt_assets_2 = client.get("/api/plugins/assets").json()
            assert "accept-plugin" not in wt_assets_2["plugins"]
            assert (
                client.get("/api/file", params={"path": "README.md"}).json()["kind"] == "markdown"
            )

            # Drive real production backend-overlay.js in Node for BOTH tabs!
            attach_signal = {
                "server_instance_id": wt_assets_1["server_instance_id"],
                "generation": wt_assets_1["generation"],
                "overlay_digest": wt_assets_1["overlay_digest"],
            }
            reconnect_signal = {
                "server_instance_id": reconnect_snap.server_instance_id,
                "plugin_generation": reconnect_snap.plugin_generation,
                "overlay_digest": reconnect_snap.overlay_digest,
            }

            wt_sim = _run_node_reconcile(
                is_revision=False,
                initial_assets=wt_assets_0,
                events=[(attach_signal, wt_assets_1), (reconnect_signal, wt_assets_2)],
            )
            assert wt_sim["overlayChanges"] == 2
            assert wt_sim["states"][0]["activeHotPlugins"] == []
            assert wt_sim["states"][1]["activeHotPlugins"] == ["accept-plugin"]
            assert wt_sim["states"][2]["activeHotPlugins"] == []

            rev_sim = _run_node_reconcile(
                is_revision=True,
                initial_assets=rev_assets_0,
                events=[(attach_signal, wt_assets_1), (reconnect_signal, wt_assets_2)],
            )
            assert rev_sim["overlayChanges"] == 0
            assert all(s["activeHotPlugins"] == [] for s in rev_sim["states"])
    finally:
        server.app.state.enable_control_listener = False
        server.app.state.control_state_dir = None
        server.app.state.backend_manager = old_manager
        server._BACKEND_MANAGER = old_manager
        httpd.shutdown()
        httpd.server_close()
