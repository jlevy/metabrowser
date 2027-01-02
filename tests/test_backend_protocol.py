"""Tests for mb-backend/v1 protocol, stdlib asyncio loopback client, helper, and Node conformance."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from metabrowser.backends.client import BackendClient
from metabrowser.backends.conformance import run_conformance_check
from metabrowser.backends.protocol import (
    BACKEND_PROTOCOL_VERSION,
    BackendAssetEntry,
    BackendAssetMismatchError,
    BackendAuthError,
    BackendEndpoint,
    BackendOversizeError,
    BackendPeerChangedError,
    BackendProtocolError,
    BackendSaturatedError,
    BackendTimeoutError,
    BackendUnavailableError,
    read_token_from_file,
    redact_secrets,
)
from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER_SRC = REPO_ROOT / "packages/metabrowser-backend/src"
NODE_MOCK = REPO_ROOT / "tests/fixtures/backend_protocol/node-mock-backend.mjs"
FIXTURES_JSON = REPO_ROOT / "tests/fixtures/backend_protocol/v1/conformance_cases.json"


def _make_sample_plugin(directory: Path, *, name: str = "demo") -> Path:
    plugin_dir = directory / name
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "manifest.toml").write_text(
        "[plugin]\n"
        f'name = "{name}"\n'
        f'display_name = "{name.title()}"\n'
        'version = "0.1.0"\n'
        'sdk_version = "0.10"\n'
        "\n"
        "[[kind]]\n"
        f'id = "{name}-doc"\n'
        "priority = 120\n"
        "[kind.match]\n"
        f'ext = ".{name}"\n'
        "\n"
        "[[view]]\n"
        f'kind = "{name}-doc"\n'
        'id = "summary"\n'
        'label = "Summary"\n'
        "default = true\n"
        "\n"
        "[[data_hook]]\n"
        'route = "info"\n'
        'methods = ["GET"]\n',
        encoding="utf-8",
    )
    (plugin_dir / "index.js").write_text(
        f"export function activate(mb) {{\n"
        f'  mb.registerView("{name}-doc", "summary", {{ render(el) {{ el.textContent = "ok"; }} }});\n'
        f"  return () => {{}};\n"
        f"}}\n",
        encoding="utf-8",
    )
    return plugin_dir


def test_endpoint_rejects_non_loopback_and_embedded_credentials() -> None:
    ep = BackendEndpoint.from_url("demo", "http://127.0.0.1:8123")
    assert ep.base_url == "http://127.0.0.1:8123"

    with pytest.raises(ValueError, match="not a loopback address"):
        BackendEndpoint.from_url("demo", "http://192.168.1.5:8123")
    with pytest.raises(ValueError, match="must not embed credentials"):
        BackendEndpoint.from_url("demo", "http://user:secret@127.0.0.1:8123")
    with pytest.raises(ValueError, match="http://"):
        BackendEndpoint.from_url("demo", "https://127.0.0.1:8123")
    with pytest.raises(ValueError, match="explicit port"):
        BackendEndpoint.from_url("demo", "http://127.0.0.1")


def test_token_file_requires_0600_and_redacts_secrets(tmp_path: Path) -> None:
    tok_file = tmp_path / "tok"
    tok_file.write_text("super-secret-token-value\n", encoding="utf-8")
    tok_file.chmod(0o644)
    if os.name == "posix":
        with pytest.raises(BackendAuthError, match="0600"):
            read_token_from_file(tok_file)
    tok_file.chmod(0o600)
    assert read_token_from_file(tok_file) == "super-secret-token-value"

    scrubbed = redact_secrets(
        "Authorization: Bearer abcdef1234567890 leaked super-secret-token-value",
        secrets=("super-secret-token-value",),
    )
    assert "abcdef1234567890" not in scrubbed
    assert "super-secret-token-value" not in scrubbed


def test_conformance_fixture_json_is_valid() -> None:
    data = json.loads(FIXTURES_JSON.read_text(encoding="utf-8"))
    assert data["protocol"] == BACKEND_PROTOCOL_VERSION
    assert any(item["id"] == "auth_missing_rejected_401" for item in data["required_checks"])


def test_python_helper_passes_full_conformance_and_cli_ready_file(tmp_path: Path) -> None:
    plugins_dir = tmp_path / "plugins"
    _make_sample_plugin(plugins_dir, name="pydemo")
    data_root = tmp_path / "repo"
    data_root.mkdir()
    (data_root / "sample.pydemo").write_text("hello world", encoding="utf-8")

    runner_script = tmp_path / "run_demo.py"
    runner_script.write_text(
        "from pathlib import Path\n"
        "from metabrowser_backend import BackendApp, resolve_path, run_backend_cli\n"
        f"app = BackendApp('py-demo', plugins_dir=Path({str(plugins_dir)!r}))\n"
        "@app.hook('pydemo', 'info', methods=('GET',))\n"
        "def info(req):\n"
        "    rel = req.query.get('path', 'sample.pydemo')\n"
        "    target = resolve_path(req.root, rel)\n"
        "    return {'name': target.name, 'size': target.stat().st_size}\n"
        "raise SystemExit(run_backend_cli(app))\n",
        encoding="utf-8",
    )

    ready_file = tmp_path / "ready.json"
    token = secrets.token_urlsafe(24)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(HELPER_SRC)
    env["METABROWSER_BACKEND_TOKEN"] = token

    proc = subprocess.Popen(
        [
            sys.executable,
            str(runner_script),
            "--root",
            str(data_root),
            "--host",
            "127.0.0.1",
            "--port",
            "0",
            "--ready-file",
            str(ready_file),
            "--token-env",
            "METABROWSER_BACKEND_TOKEN",
            "--exit-on-eof",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        deadline = time.monotonic() + 10.0
        while not ready_file.is_file():
            assert proc.poll() is None, proc.stderr.read().decode() if proc.stderr else ""
            assert time.monotonic() < deadline, "backend did not write ready file"
            time.sleep(0.05)

        ready = json.loads(ready_file.read_text(encoding="utf-8"))
        endpoint = BackendEndpoint("py-demo", "127.0.0.1", int(ready["port"]))
        report = asyncio.run(run_conformance_check(endpoint, token=token, served_root=data_root))
        assert report.ok, report.to_dict()
        assert report.instance_id == ready["instance_id"]
        assert report.plugins == ("pydemo",)

        # Verify hook returns data resolved against served_root.
        client = BackendClient(
            endpoint,
            token=token,
            served_root=data_root,
            expected_instance_id=ready["instance_id"],
        )
        res = asyncio.run(
            client.call_hook(
                "pydemo",
                "info",
                method="GET",
                allowed_methods=("GET",),
                query_string="path=sample.pydemo",
            )
        )
        assert res.status == 200
        assert res.headers["x-content-type-options"] == "nosniff"
        assert json.loads(res.body) == {"name": "sample.pydemo", "size": 11}
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        proc.wait(timeout=10)
    assert proc.returncode == 0


def test_node_mock_backend_passes_full_conformance(tmp_path: Path) -> None:
    node = require_node()
    data_root = tmp_path / "repo"
    data_root.mkdir()
    ready_file = tmp_path / "node-ready.json"
    token = secrets.token_urlsafe(24)
    env = os.environ.copy()
    env["METABROWSER_BACKEND_TOKEN"] = token

    proc = subprocess.Popen(
        [
            node,
            str(NODE_MOCK),
            "--backend-id",
            "node-demo",
            "--ready-file",
            str(ready_file),
            "--token-env",
            "METABROWSER_BACKEND_TOKEN",
            "--exit-on-eof",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        deadline = time.monotonic() + 10.0
        while not ready_file.is_file():
            assert proc.poll() is None, proc.stderr.read().decode() if proc.stderr else ""
            assert time.monotonic() < deadline, "node backend did not write ready file"
            time.sleep(0.05)

        ready = json.loads(ready_file.read_text(encoding="utf-8"))
        endpoint = BackendEndpoint("node-demo", "127.0.0.1", int(ready["port"]))
        report = asyncio.run(run_conformance_check(endpoint, token=token, served_root=data_root))
        assert report.ok, report.to_dict()
        assert report.plugins == ("node-demo",)
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        proc.wait(timeout=10)
    assert proc.returncode == 0


def _start_custom_server(
    handler_cls: type[BaseHTTPRequestHandler],
) -> tuple[ThreadingHTTPServer, int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    port = int(server.server_address[1])
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    return server, port


def test_client_refuses_unauthenticated_listener_and_detects_peer_swap(tmp_path: Path) -> None:
    state = {"require_auth": False, "instance_id": "inst-alpha-1234"}
    captured_headers: list[dict[str, str]] = []
    token = "tok-secret-value-12345"

    class _Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            captured_headers.append({k.lower(): v for k, v in self.headers.items()})
            if state["require_auth"] and self.headers.get("Authorization") != f"Bearer {token}":
                body = b'{"error":"unauthorized"}'
                self.send_response(401)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/_mb/health":
                body = json.dumps(
                    {
                        "protocol": BACKEND_PROTOCOL_VERSION,
                        "backend_id": "faulty",
                        "instance_id": state["instance_id"],
                        "status": "ok",
                        "plugins": [],
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/_mb/hook/p/redirect":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:9999/evil")
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()
                return
            if self.path == "/_mb/hook/p/cookie":
                body = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Set-Cookie", "sid=evil")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/_mb/hook/p/headers":
                body = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/_mb/hook/p/oversize":
                body = b"x" * 2048
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/_mb/hook/p/drop":
                self.send_response(200)
                self.send_header("Content-Length", "100")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(b"partial")
                return
            if self.path == "/_mb/hook/p/slow":
                time.sleep(0.4)
                body = b'{"slow":true}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/_mb/static/p/index.js":
                body = b"tampered-bytes"
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()

    server, port = _start_custom_server(_Handler)
    try:
        endpoint = BackendEndpoint("faulty", "127.0.0.1", port)
        now = [100.0]
        client = BackendClient(
            endpoint,
            token=token,
            served_root=tmp_path,
            max_hook_response_bytes=512,
            breaker_failures=3,
            breaker_cooldown_s=10.0,
            max_concurrent=1,
            max_queued=0,
            clock=lambda: now[0],
        )

        # Unauthenticated listener is refused before mounting.
        with pytest.raises(BackendAuthError, match="expected 401"):
            asyncio.run(client.verify_auth_required())

        state["require_auth"] = True
        asyncio.run(client.verify_auth_required())
        h1 = asyncio.run(client.health())
        assert h1.instance_id == "inst-alpha-1234"

        # Outbound header allowlist strips Cookie/Authorization/X-Metabrowser-*.
        captured_headers.clear()
        res = asyncio.run(
            client.call_hook(
                "p",
                "headers",
                method="GET",
                allowed_methods=("GET",),
                incoming_headers={
                    "Accept": "application/json",
                    "Cookie": "session=secret",
                    "Authorization": "Bearer caller-spoof",
                    "X-Metabrowser-Root": "/etc",
                },
            )
        )
        assert res.status == 200
        sent = captured_headers[-1]
        assert "cookie" not in sent
        assert sent["authorization"] == f"Bearer {token}"
        assert sent["x-metabrowser-root"] == str(tmp_path.resolve())
        assert sent["accept"] == "application/json"

        # Redirect and forbidden Set-Cookie rejected.
        with pytest.raises(BackendProtocolError, match="redirect"):
            asyncio.run(client.call_hook("p", "redirect", method="GET", allowed_methods=("GET",)))
        with pytest.raises(BackendProtocolError, match="forbidden response header"):
            asyncio.run(client.call_hook("p", "cookie", method="GET", allowed_methods=("GET",)))
        client.reset_circuit_breaker()

        # Oversize and mid-body drop rejected cleanly.
        with pytest.raises(BackendOversizeError):
            asyncio.run(client.call_hook("p", "oversize", method="GET", allowed_methods=("GET",)))
        with pytest.raises(BackendUnavailableError, match="mid-body"):
            asyncio.run(client.call_hook("p", "drop", method="GET", allowed_methods=("GET",)))
        client.reset_circuit_breaker()

        # Timeout trips error; concurrency cap rejects excess with BackendSaturatedError.
        with pytest.raises(BackendTimeoutError):
            asyncio.run(
                client.call_hook(
                    "p", "slow", method="GET", allowed_methods=("GET",), timeout_s=0.05
                )
            )
        client.reset_circuit_breaker()

        async def _race_saturation() -> None:
            t1 = asyncio.create_task(
                client.call_hook("p", "slow", method="GET", allowed_methods=("GET",), timeout_s=2.0)
            )
            await asyncio.sleep(0.05)
            with pytest.raises(BackendSaturatedError):
                await client.call_hook(
                    "p", "headers", method="GET", allowed_methods=("GET",), timeout_s=2.0
                )
            await t1

        asyncio.run(_race_saturation())

        # Static asset SHA-256 mismatch raises BackendAssetMismatchError.
        expected_bytes = b"expected-bytes"
        bad_entry = BackendAssetEntry(
            path="index.js",
            sha256=hashlib.sha256(expected_bytes).hexdigest(),
            bytes=len(expected_bytes),
        )
        with pytest.raises(BackendAssetMismatchError, match="SHA-256 mismatch"):
            asyncio.run(client.fetch_static_asset("p", bad_entry))
        client.reset_circuit_breaker()

        # Circuit breaker opens after 3 consecutive failures and closes after cooldown.
        for _ in range(3):
            with pytest.raises(BackendProtocolError):
                asyncio.run(client.call_hook("p", "cookie", method="GET", allowed_methods=("GET",)))
        assert client.breaker_open
        with pytest.raises(BackendUnavailableError, match="circuit breaker is open"):
            asyncio.run(client.call_hook("p", "headers", method="GET", allowed_methods=("GET",)))
        now[0] += 11.0
        assert not client.breaker_open

        # Listener replacement (instance_id change) trips peer_changed permanently.
        state["instance_id"] = "inst-hijack-9999"
        with pytest.raises(BackendPeerChangedError, match="instance_id changed"):
            asyncio.run(client.health())
        assert client.peer_changed
        with pytest.raises(BackendPeerChangedError):
            asyncio.run(client.call_hook("p", "headers", method="GET", allowed_methods=("GET",)))
    finally:
        server.shutdown()
        server.server_close()
