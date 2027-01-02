"""Layer 5 tests: passive discovery, linked-worktree trust, fail-closed registry,
Guardian supervision, loopback toggle routes, live revocation, and doctor state checks."""

from __future__ import annotations

import concurrent.futures
import os
import subprocess
import time
import venv
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.backends.discovery import (
    discover_backends,
    resolve_checkout_identity,
)
from metabrowser.backends.registry import (
    CLONE_TOKEN_FILENAME,
    TrustRegistry,
    TrustRegistryCorruptError,
    TrustRegistryFutureFormatError,
    broadcast_revoke_sync,
    scope_key_for_checkout,
)
from metabrowser.backends.supervisor import (
    build_sanitized_child_env,
    build_supervised_argv,
)
from metabrowser.cli.doctor import event_log_check
from metabrowser.plugin_loader.manifest import PLUGIN_SDK_VERSION
from metabrowser.plugin_loader.runtime import BackendManager, build_base_snapshot

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER_SRC = REPO_ROOT / "packages" / "metabrowser-backend" / "src"


def _git(cwd: Path, *args: str) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    res = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"git {' '.join(args)} failed: {res.stderr}"


def _write_demo_plugin_assets(plugin_dir: Path, plugin_name: str = "demo-sup") -> None:
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "manifest.toml").write_text(
        f"""
[plugin]
name = "{plugin_name}"
display_name = "Demo Supervised"
version = "0.1.0"
sdk_version = "{PLUGIN_SDK_VERSION}"

[[data_hook]]
route = "echo"
methods = ["GET"]
""",
        encoding="utf-8",
    )
    (plugin_dir / "index.js").write_text(
        "export function activate(mb) { return () => {}; }\n",
        encoding="utf-8",
    )


def _create_venv_with_entry_point(
    checkout: Path,
    *,
    backend_id: str = "ep-demo",
    plugin_name: str = "ep-plugin",
    spawn_grandchild_pid_file: Path | None = None,
) -> Path:
    """Create a real `.venv` with `dist-info/entry_points.txt`, no `__main__.py`, no console script."""
    venv_dir = checkout / ".venv"
    venv.create(venv_dir, symlinks=True, with_pip=False)
    site_packages = next((venv_dir / "lib").glob("python*/site-packages"))
    # Expose the zero-dep helper package inside the isolated venv via .pth
    (site_packages / "metabrowser_backend_dev.pth").write_text(
        f"{HELPER_SRC}\n",
        encoding="utf-8",
    )
    plugins_dir = checkout / "demo_plugins"
    _write_demo_plugin_assets(plugins_dir / plugin_name, plugin_name=plugin_name)

    grandchild_snippet = ""
    if spawn_grandchild_pid_file is not None:
        grandchild_snippet = (
            "    import subprocess as _sp\n"
            "    _gc = _sp.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            f"    Path({str(spawn_grandchild_pid_file)!r}).write_text(str(_gc.pid), encoding='utf-8')\n"
        )

    (site_packages / "demo_ep_backend.py").write_text(
        f"""from __future__ import annotations
import os, sys
from pathlib import Path
from metabrowser_backend import BackendApp, BackendRequest

def build_app() -> BackendApp:
{grandchild_snippet}    app = BackendApp(backend_id={backend_id!r}, plugins_dir=Path({str(plugins_dir)!r}))

    @app.hook({plugin_name!r}, "echo", methods=("GET",))
    def _echo(req: BackendRequest) -> dict[str, object]:
        return {{
            "root": str(req.root),
            "cwd": os.getcwd(),
            "token_present": bool(os.environ.get("METABROWSER_BACKEND_TOKEN")),
            "passed_env": os.environ.get("DEMO_ALLOWED_VAR"),
            "blocked_env": os.environ.get("DEMO_UNLISTED_VAR"),
        }}

    return app
""",
        encoding="utf-8",
    )
    dist_info = site_packages / "demo_ep_backend-0.1.0.dist-info"
    dist_info.mkdir(parents=True, exist_ok=True)
    (dist_info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: demo-ep-backend\nVersion: 0.1.0\n", encoding="utf-8"
    )
    (dist_info / "entry_points.txt").write_text(
        f"[metabrowser.backends]\n{backend_id} = demo_ep_backend:build_app\n",
        encoding="utf-8",
    )
    return venv_dir


# ── Discovery & linked-worktree inheritance ───────────────────────────────────────────


def test_linked_worktree_inherits_primary_digest_until_local_override(tmp_path: Path) -> None:
    primary = tmp_path / "primary"
    primary.mkdir()
    _git(primary, "init", "-q", "-b", "main")
    (primary / "README.md").write_text("# Primary\n", encoding="utf-8")
    (primary / ".metabrowser").mkdir()
    (primary / ".metabrowser" / "backends.toml").write_text(
        """
schema_version = 1

[[backend]]
id = "wf"
name = "Workflow"
command = ["/usr/bin/env", "true"]
env_passthrough = ["MY_FLAG"]
""",
        encoding="utf-8",
    )
    _git(primary, "add", "README.md")
    _git(primary, "commit", "-qm", "init")

    wt = tmp_path / "wt-feature"
    _git(primary, "worktree", "add", "-q", "-b", "feature", str(wt))

    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o700)
    registry = TrustRegistry(state_dir=state_dir)

    p_checkout, p_cands = discover_backends(primary)
    w_checkout, w_cands = discover_backends(wt)
    assert not p_checkout.is_linked_worktree
    assert w_checkout.is_linked_worktree
    assert w_checkout.primary_checkout == primary.resolve()
    assert not w_checkout.worktree_has_local_provider
    assert len(p_cands) == 1 and len(w_cands) == 1
    assert w_cands[0].inherited_from_primary is True
    assert w_cands[0].exec_cwd == primary.resolve()
    assert w_cands[0].served_root == wt.resolve()
    assert w_cands[0].launch_digest == p_cands[0].launch_digest

    # Approve in primary -> unmodified linked worktree inherits approval!
    registry.approve(p_checkout, p_cands[0])
    assert registry.evaluate_trust(w_checkout, w_cands[0])[0] == "approved"

    # Now add a local .metabrowser/backends.toml in the worktree -> separate approval required!
    (wt / ".metabrowser").mkdir()
    (wt / ".metabrowser" / "backends.toml").write_text(
        """
schema_version = 1

[[backend]]
id = "wf"
name = "Workflow Local"
command = ["/usr/bin/env", "true"]
env_passthrough = ["MY_FLAG"]
""",
        encoding="utf-8",
    )
    w2_checkout, w2_cands = discover_backends(wt)
    assert w2_checkout.worktree_has_local_provider is True
    assert w2_cands[0].inherited_from_primary is False
    assert w2_cands[0].exec_cwd == wt.resolve()
    assert w2_cands[0].launch_digest != p_cands[0].launch_digest
    assert registry.evaluate_trust(w2_checkout, w2_cands[0])[0] == "unapproved"

    # Forged `.git` file pointing at primary's worktree gitdir must NOT inherit approval!
    forged = tmp_path / "forged"
    forged.mkdir()
    (forged / ".git").write_text(
        f"gitdir: {primary / '.git' / 'worktrees' / 'wt-feature'}\n",
        encoding="utf-8",
    )
    f_checkout = resolve_checkout_identity(forged)
    assert f_checkout.is_linked_worktree is False
    assert f_checkout.git_common_dir is None


def test_env_passthrough_edit_invalidates_launch_digest_and_forbids_sensitive_vars(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    (root / ".metabrowser").mkdir(parents=True)
    manifest = root / ".metabrowser" / "backends.toml"
    manifest.write_text(
        """
schema_version = 1

[[backend]]
id = "tool"
command = ["/usr/bin/env", "true"]
env_passthrough = ["SAFE_A"]
""",
        encoding="utf-8",
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o700)
    registry = TrustRegistry(state_dir=state_dir)

    checkout, cands = discover_backends(root)
    registry.approve(checkout, cands[0])
    assert registry.evaluate_trust(checkout, cands[0])[0] == "approved"

    # Edit ONLY env_passthrough -> digest_changed!
    manifest.write_text(
        """
schema_version = 1

[[backend]]
id = "tool"
command = ["/usr/bin/env", "true"]
env_passthrough = ["SAFE_A", "SAFE_B"]
""",
        encoding="utf-8",
    )
    checkout2, cands2 = discover_backends(root)
    assert cands2[0].launch_digest != cands[0].launch_digest
    assert registry.evaluate_trust(checkout2, cands2[0])[0] == "digest_changed"

    # Sensitive variable rejected at discovery
    manifest.write_text(
        """
schema_version = 1

[[backend]]
id = "tool"
command = ["/usr/bin/env", "true"]
env_passthrough = ["METABROWSER_BACKEND_TOKEN"]
""",
        encoding="utf-8",
    )
    _, cands3 = discover_backends(root)
    assert cands3[0].status == "invalid"
    assert "forbids sensitive" in (cands3[0].error or "")


def test_pyproject_without_venv_reports_environment_missing(tmp_path: Path) -> None:
    root = tmp_path / "no-venv-repo"
    root.mkdir()
    (root / "pyproject.toml").write_text(
        """
[project]
name = "sample-pkg"
version = "0.1.0"

[project.entry-points."metabrowser.backends"]
sample = "sample_pkg.backend:build_app"
""",
        encoding="utf-8",
    )
    checkout, cands = discover_backends(root)
    assert len(cands) == 1
    assert cands[0].backend_id == "sample"
    assert cands[0].source == "pyproject"
    assert cands[0].status == "environment_missing"
    registry = TrustRegistry(state_dir=tmp_path / "state")
    assert registry.evaluate_trust(checkout, cands[0])[0] == "environment_missing"


# ── Fail-closed TrustRegistry & concurrent DirLock ────────────────────────────────────


def test_trust_registry_fails_closed_on_corrupt_permissive_and_future_schema(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o700)
    registry = TrustRegistry(state_dir=state_dir)
    reg_file = registry.path

    # 1. Corrupt TOML -> fail closed, file untouched
    bad_bytes = b"schema_version = [unterminated\n"
    reg_file.write_bytes(bad_bytes)
    reg_file.chmod(0o600)
    with pytest.raises(TrustRegistryCorruptError):
        registry.read_records()
    assert reg_file.read_bytes() == bad_bytes

    # 2. Unsafe permissions (0644) -> fail closed
    reg_file.write_text("schema_version = 1\n", encoding="utf-8")
    reg_file.chmod(0o644)
    with pytest.raises(TrustRegistryCorruptError):
        registry.read_records()

    # 3. Future schema version -> TrustRegistryFutureFormatError
    reg_file.chmod(0o600)
    reg_file.write_text("schema_version = 99\n", encoding="utf-8")
    with pytest.raises(TrustRegistryFutureFormatError):
        registry.read_records()


def test_trust_registry_clone_token_invalidates_reclone_and_serializes_concurrent_writes(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o700)
    registry = TrustRegistry(state_dir=state_dir)
    checkout = resolve_checkout_identity(repo)

    # Concurrent approve + revoke across threads under DirLock must lose zero records.
    def _worker(idx: int) -> None:
        bid = f"bk-{idx}"
        if idx % 2 == 0:
            registry.add_manual(checkout, bid, argv=["/usr/bin/env", "true"])
        else:
            registry.set_decision(checkout, bid, "revoked")

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(_worker, range(12)))

    records = registry.read_records()
    assert len(records) == 12
    by_id = {r.backend_id: r.decision for r in records}
    for idx in range(12):
        assert by_id[f"bk-{idx}"] == ("approved" if idx % 2 == 0 else "revoked")

    # Simulating a fresh clone at the exact same path removes `.git/metabrowser-clone-id`:
    token_file = repo / ".git" / CLONE_TOKEN_FILENAME
    assert token_file.is_file()
    old_scope = scope_key_for_checkout(checkout)
    token_file.unlink()
    new_scope = scope_key_for_checkout(checkout)
    assert new_scope != old_scope
    assert registry.lookup(new_scope, "bk-0") is None


# ── Supervision, entry points, HTTP toggles, live revocation, Guardian cleanup ────────


def test_venv_entry_point_supervision_guardian_grandchild_and_live_revocation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary = tmp_path / "primary"
    primary.mkdir()
    _git(primary, "init", "-q", "-b", "main")
    (primary / "README.md").write_text("# Primary\n", encoding="utf-8")
    _git(primary, "add", "README.md")
    _git(primary, "commit", "-qm", "init")

    wt = tmp_path / "wt"
    _git(primary, "worktree", "add", "-q", "-b", "feat", str(wt))

    grandchild_pid_file = tmp_path / "grandchild.pid"
    _create_venv_with_entry_point(
        primary,
        backend_id="ep-demo",
        plugin_name="ep-plugin",
        spawn_grandchild_pid_file=grandchild_pid_file,
    )

    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state_dir))
    monkeypatch.setenv("DEMO_ALLOWED_VAR", "yes")
    monkeypatch.setenv("DEMO_UNLISTED_VAR", "should-not-leak")

    # Passive discovery finds the entry point in primary and inherits it in linked worktree!
    p_checkout, p_cands = discover_backends(primary)
    _w_checkout, w_cands = discover_backends(wt)
    assert len(p_cands) == 1 and p_cands[0].source == "entry_point"
    assert p_cands[0].entry_point == "demo_ep_backend:build_app"
    assert "-P" in p_cands[0].argv and "-c" in p_cands[0].argv
    assert w_cands[0].launch_digest == p_cands[0].launch_digest

    # Verify token is passed only in env, never argv
    sanitized_env = build_sanitized_child_env(
        token="super-secret-token",
        candidate=w_cands[0],
        ready_file=tmp_path / "ready.json",
    )
    argv = build_supervised_argv(w_cands[0], ready_file=tmp_path / "ready.json")
    assert "super-secret-token" not in " ".join(argv)
    assert sanitized_env["METABROWSER_BACKEND_TOKEN"] == "super-secret-token"
    assert "DEMO_UNLISTED_VAR" not in sanitized_env

    # Configure production server.app serving the linked worktree (wt) with ControlServer enabled
    old_root = server._inventory_root_provider()
    old_manager = server.app.state.backend_manager
    old_control_flag = getattr(server.app.state, "enable_control_listener", False)
    old_control_state = getattr(server.app.state, "control_state_dir", None)
    old_server_url = getattr(server.app.state, "server_url", "")
    old_auto_start = getattr(server.app.state, "auto_start_approved_backends", False)

    server._set_root_dir(wt)
    fresh_manager = BackendManager(
        build_base_snapshot(server._LOADED_PLUGINS, asset_trees=server._PLUGIN_ASSET_TREES),
    )
    server.app.state.backend_manager = fresh_manager
    server._BACKEND_MANAGER = fresh_manager
    server.app.state.enable_control_listener = True
    server.app.state.control_state_dir = state_dir
    server.app.state.server_url = "http://127.0.0.1:8411/view/"
    server.app.state.auto_start_approved_backends = False

    registry = TrustRegistry(state_dir=state_dir)
    try:
        with TestClient(server.app) as client:
            # Before approval: direct HTTP enable returns 403!
            r_unapproved = client.post("/api/backends/ep-demo/enable", json={})
            assert r_unapproved.status_code == 403
            assert r_unapproved.json()["code"] == "approval_required"

            # Non-loopback Host header is rejected by HostCheckMiddleware (421) or route (403)!
            r_host = client.post(
                "/api/backends/ep-demo/enable",
                headers={"host": "evil.example.com:8411"},
                json={},
            )
            assert r_host.status_code in (403, 421)

            # Approve in primary checkout!
            registry.approve(p_checkout, p_cands[0])

            # Enable via loopback HTTP route (serving linked worktree `wt` with `exec_cwd = primary`)
            r_enable = client.post("/api/backends/ep-demo/enable", json={})
            assert r_enable.status_code == 200, r_enable.text
            entry = r_enable.json()["backend"]
            assert entry["state"] == "running", entry
            assert entry["source_kind"] == "supervised"
            assert grandchild_pid_file.is_file()
            grandchild_pid = int(grandchild_pid_file.read_text(encoding="utf-8").strip())

            # Verify remote hook answers with wt as --root and primary as cwd, with token in env!
            r_hook = client.get("/api/plugin/ep-plugin/echo")
            assert r_hook.status_code == 200
            body = r_hook.json()
            assert Path(body["root"]).resolve() == wt.resolve()
            assert Path(body["cwd"]).resolve() == primary.resolve()
            assert body["token_present"] is True
            assert body["blocked_env"] is None

            # Mark revoked in backends.toml and broadcast `/_control/revoke` from primary checkout!
            registry.set_decision(p_checkout, "ep-demo", "revoked")
            replies = broadcast_revoke_sync(p_checkout, "ep-demo", state_dir=state_dir)
            assert len(replies) == 1
            assert replies[0]["status"] == 200
            assert replies[0]["reply"]["stopped"] is True

            # Wait briefly for process group teardown and assert grandchild is DEAD!
            deadline = time.monotonic() + 5.0
            grandchild_alive = True
            while time.monotonic() < deadline:
                try:
                    os.kill(grandchild_pid, 0)
                except ProcessLookupError:
                    grandchild_alive = False
                    break
                time.sleep(0.05)
            assert not grandchild_alive, (
                f"grandchild PID {grandchild_pid} survived backend teardown!"
            )

            # Pre-restart re-check of backends.toml must refuse restart after revoke!
            r_restart = client.post("/api/backends/ep-demo/restart", json={})
            assert r_restart.status_code == 403
            assert r_restart.json()["code"] == "approval_required"
    finally:
        if old_root is not None:
            server._set_root_dir(old_root)
        server.app.state.backend_manager = old_manager
        server._BACKEND_MANAGER = old_manager
        server.app.state.enable_control_listener = old_control_flag
        server.app.state.control_state_dir = old_control_state
        server.app.state.server_url = old_server_url
        server.app.state.auto_start_approved_backends = old_auto_start


# ── mb-eazg: Doctor warns on Terminal-vs-app state directory mismatch ─────────────────


@pytest.mark.parametrize("var_name", ["METABROWSER_STATE_DIR", "XDG_STATE_HOME"])
def test_doctor_event_log_warns_when_state_override_set_in_terminal_not_from_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    var_name: str,
) -> None:
    custom = tmp_path / "custom-state"
    custom.mkdir(mode=0o700)
    monkeypatch.delenv("METABROWSER_STATE_DIR", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setenv("METABROWSER_EVENT_LOG", "1")
    monkeypatch.setenv(var_name, str(custom))

    terminal_check = event_log_check(app_path="/Applications/Metabrowser.app", from_app=False)
    assert terminal_check.state == "warning"
    assert var_name in terminal_check.summary

    app_check = event_log_check(app_path="/Applications/Metabrowser.app", from_app=True)
    assert app_check.state == "ok"
