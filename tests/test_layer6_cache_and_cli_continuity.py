"""Layer 6 tests: O(1) ``?url=`` cache filter, non-blocking CLI PR serve, and WebKit log bridge."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.cache import projection
from metabrowser.cache.identity import SOURCE_ADDRESS_MAX_BYTES
from metabrowser.cache.paths import SOURCES
from metabrowser.cache.urls import GitSource
from metabrowser.cli.app import create_cli
from metabrowser.home import METABROWSER_CACHE_DIR_ENV
from metabrowser.source import reset_source_session
from tests.cache_home_fixture import (
    CLICK,
    FLASK_HTTPS,
    FLASK_SSH,
    build_future_home,
    build_populated_home,
    build_shared_directories_home,
)
from tests.fault_injector import fault_injection
from tests.github_origin import FIRST_COMMIT, github_origin
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    Origin,
    install_fake_gh,
    scenario,
)
from tests.held_port import listener_on
from tests.required_tools import needs_git, require_node
from tests.test_cache_acquire import _allow_installed_git

REPO_ROOT = Path(__file__).resolve().parents[1]
posix_only = pytest.mark.skipif(os.name != "posix", reason="owner-only storage needs POSIX")
runner = CliRunner()
_cli: Any = create_cli()


# ── 1. Repeatable bounded ?url= filter on GET /api/cache/sources ──────────────


@posix_only
def test_cache_sources_url_filter_direct_lookup_variants_and_no_directory_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(home))
    build_populated_home(home)
    client = TestClient(server.app)

    # Guard O(1) invariant: filtered ?url= requests must NEVER enumerate sources/ or repos/.
    def _forbid_scan(*_args: Any, **_kwargs: Any) -> tuple[str, ...]:
        raise AssertionError("?url= lookup must not scan cache directories")

    monkeypatch.setattr(projection, "list_private_directory", _forbid_scan)

    # Single hit with normalized variants (.git suffix, mixed case, trailing slash, PR path, SSH).
    variants = (
        ("url", "https://github.com/Pallets/Flask.git"),
        ("url", "https://github.com/pallets/flask/"),
        ("url", "https://www.github.com/Pallets/Flask/pull/42"),
        ("url", "git@github.com:pallets/flask.git"),
    )
    resp = client.get("/api/cache/sources", params=variants)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["home"] == "present"
    assert body["next_after"] is None
    assert body["unrecognized_entries"] == 0
    assert [row["slug"] for row in body["sources"]] == [FLASK_HTTPS.slug]
    assert body["sources"][0]["publication"] == "published"
    assert body["sources"][0]["identity"]["display_url"] == FLASK_HTTPS.address

    # Repeated ?url= mixing published, unattached, and uncached URLs.
    mixed = client.get(
        "/api/cache/sources",
        params=[
            ("url", FLASK_HTTPS.address),
            ("url", CLICK.address),
            ("url", "https://github.com/octo/not-cached"),
        ],
    )
    assert mixed.status_code == 200, mixed.text
    by_url = {row["identity"]["display_url"]: row for row in mixed.json()["sources"]}
    assert set(by_url) == {FLASK_HTTPS.address, CLICK.address}
    assert by_url[FLASK_HTTPS.address]["publication"] == "published"
    assert by_url[CLICK.address]["publication"] == "unattached"
    assert "https://github.com/octo/not-cached" not in by_url

    # Uncached-only query returns an empty sources list without scanning.
    miss = client.get("/api/cache/sources", params=[("url", "https://github.com/octo/absent")])
    assert miss.status_code == 200
    assert miss.json()["sources"] == []
    assert miss.json()["next_after"] is None


@posix_only
def test_cache_sources_url_filter_bounds_errors_and_unchanged_full_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(home))
    build_populated_home(home)
    client = TestClient(server.app)

    # Exactly MAX_URL_FILTERS URLs succeeds.
    at_limit = tuple(
        ("url", f"https://github.com/octo/repo-{i}") for i in range(projection.MAX_URL_FILTERS)
    )
    ok_resp = client.get("/api/cache/sources", params=at_limit)
    assert ok_resp.status_code == 200, ok_resp.text
    assert ok_resp.json()["sources"] == []

    # Exceeding MAX_URL_FILTERS is rejected cleanly with 400.
    over_limit = (*at_limit, ("url", "https://github.com/octo/overflow"))
    bad_resp = client.get("/api/cache/sources", params=over_limit)
    assert bad_resp.status_code == 400
    assert bad_resp.json()["code"] == "invalid_parameter"

    # Empty, overlong, or non-Git URL parameters and combining ?url= with ?after= return 400.
    overlong_url = "https://example.com/owner/" + ("a" * (SOURCE_ADDRESS_MAX_BYTES + 16))
    for params in (
        (("url", ""),),
        (("url", "relative/local/path"),),
        (("url", overlong_url),),
        (("url", FLASK_HTTPS.address), ("after", FLASK_HTTPS.slug)),
    ):
        rejected = client.get("/api/cache/sources", params=params)
        assert rejected.status_code == 400, (params, rejected.text)
        assert rejected.json()["code"] == "invalid_parameter"

    # ?url= defaults its limit to MAX_URL_FILTERS (never silently capping 64-URL batches at 25),
    # and respects an explicit ?limit= in deterministic slug order.
    unbounded = client.get(
        "/api/cache/sources",
        params=[("url", FLASK_HTTPS.address), ("url", CLICK.address)],
    )
    assert unbounded.status_code == 200, unbounded.text
    unbounded_body = unbounded.json()
    assert unbounded_body["limit"] == projection.MAX_URL_FILTERS
    assert unbounded_body["next_after"] is None
    assert [row["slug"] for row in unbounded_body["sources"]] == sorted(
        [CLICK.slug, FLASK_HTTPS.slug]
    )

    limited = client.get(
        "/api/cache/sources",
        params=[("url", FLASK_HTTPS.address), ("url", CLICK.address), ("limit", "1")],
    )
    assert limited.status_code == 200, limited.text
    limited_body = limited.json()
    assert limited_body["limit"] == 1
    assert limited_body["next_after"] is None
    assert [row["slug"] for row in limited_body["sources"]] == [min(CLICK.slug, FLASK_HTTPS.slug)]

    # Omitting url preserves full paginated list behavior unchanged.
    full = client.get("/api/cache/sources?limit=2")
    assert full.status_code == 200
    first_page = full.json()
    assert len(first_page["sources"]) == 2
    assert first_page["next_after"] is not None
    second_page = client.get(f"/api/cache/sources?limit=2&after={first_page['next_after']}").json()
    all_slugs = sorted(
        [
            *(row["slug"] for row in first_page["sources"]),
            *(row["slug"] for row in second_page["sources"]),
        ]
    )
    assert all_slugs == sorted([CLICK.slug, FLASK_HTTPS.slug, FLASK_SSH.slug])


@posix_only
def test_cache_sources_url_filter_preserves_home_refusals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = TestClient(server.app)

    # Absent home returns home="absent" without creating it.
    absent = tmp_path / "absent-home"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(absent))
    resp = client.get("/api/cache/sources", params=[("url", FLASK_HTTPS.address)])
    assert resp.status_code == 200
    assert resp.json()["home"] == "absent"
    assert resp.json()["sources"] == []
    assert not absent.exists()

    # Future-format cache still refuses with 409 future_format.
    future = tmp_path / "future-home"
    build_future_home(future)
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(future))
    future_resp = client.get("/api/cache/sources", params=[("url", FLASK_HTTPS.address)])
    assert future_resp.status_code == 409
    assert future_resp.json()["code"] == "future_format"

    # Shared sources directory still refuses with 409 home_not_private.
    shared = tmp_path / "shared-home"
    build_shared_directories_home(shared)
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(shared))
    shared_resp = client.get("/api/cache/sources", params=[("url", FLASK_HTTPS.address)])
    assert shared_resp.status_code == 409
    assert shared_resp.json()["code"] == "home_not_private"
    assert shared_resp.json()["path"] == SOURCES


# ── 2. Non-blocking CLI serve for uncached PR URLs on cached mirrors (R22) ───


def _serve_cli(*args: str) -> Any:
    with (
        patch("metabrowser.cli.serve._QuietForceExitServer") as server_class,
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        result = runner.invoke(_cli, ["serve", *args, "--no-open"])
    if result.exit_code == 0:
        assert server_class.call_args.args[0].app is server.app
    return result


@posix_only
@needs_git
def test_serving_uncached_pr_on_cached_mirror_never_blocks_offline_or_blackholed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(home))
    monkeypatch.delenv("METABROWSER_LOG_LEVEL", raising=False)
    _allow_installed_git(monkeypatch)
    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)

    built = github_origin(tmp_path)
    local = f"file://{built.resolve()}"
    repo = "https://github.com/octo/demo"

    def remote_url_for(source: GitSource) -> str:
        return local if source.normalized == repo else source.normalized

    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", remote_url_for)

    # First serve caches the repository mirror locally without touching real gh.
    with monkeypatch.context() as warm_patch:
        for module in (
            "metabrowser.builtin_plugins.github.provider",
            "metabrowser.builtin_plugins.github.gh",
            "metabrowser.builtin_plugins.github.gh_status",
        ):
            warm_patch.setattr(f"{module}.gh_executable", lambda: None)
        warm = _serve_cli(repo)
    assert warm.exit_code == 0, warm.output
    reset_source_session()

    # Now go offline and serve an uncached PR URL: must fail fast and bind immediately.
    with fault_injection(monkeypatch) as fi:
        fi.offline()
        started = time.perf_counter()
        result = _serve_cli(f"{repo}/pull/999/files")
        elapsed_s = time.perf_counter() - started
        assert result.exit_code == 0, result.output
        assert elapsed_s < 2.0
        assert f"Serving {repo} at http://127.0.0.1:8411/pull/999/files" in result.stdout
        assert f"Revision: {FIRST_COMMIT} (topic)\n" in result.stdout

        with TestClient(server.app) as client:
            assert client.get("/pull/999/files").status_code == 200
            pull_env = client.get("/api/plugin/github/pull", params={"number": "999"})
            assert pull_env.status_code == 200
            assert pull_env.json()["state"] in {"absent", "pending"}
            status = client.get("/api/source/status").json()
            assert (status["pin"], status["pull_request"]) == (FIRST_COMMIT, 999)

        # Clear any background server spawns before checking the blackholed CLI start.
        fi.take_calls()
        reset_source_session()

        # Blackhole with 5 s artificial delay must cut off at CLI_SERVE_CACHED_MIRROR_PR_TIMEOUT_S
        # and bind well before the 5 s blackhole delay expires.
        monkeypatch.setattr("metabrowser.cli.git_pin_cli.CLI_SERVE_CACHED_MIRROR_PR_TIMEOUT_S", 0.6)
        fi.blackhole(delay_s=5.0)
        started_bh = time.perf_counter()
        blackholed = _serve_cli(f"{repo}/pull/1001")
        elapsed_bh = time.perf_counter() - started_bh
        assert blackholed.exit_code == 0, blackholed.output
        assert elapsed_bh < 3.0, f"CLI serve blocked on blackholed network ({elapsed_bh:.2f}s)"
        assert f"Serving {repo} at http://127.0.0.1:8411/pull/1001" in blackholed.stdout
        fi.take_calls()
        reset_source_session()

        # Explicit --offline flag on cached mirror also starts cleanly with zero spawns.
        explicit_offline = _serve_cli("--offline", f"{repo}/pull/999")
        assert explicit_offline.exit_code == 0, explicit_offline.output
        fi.assert_zero_spawns()
        assert f"Serving {repo} at http://127.0.0.1:8411/pull/999" in explicit_offline.stdout
        reset_source_session()


@posix_only
@needs_git
def test_serving_cached_pr_on_cached_mirror_offline_pins_pr_head_and_cold_clone_stays_honest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(home))
    monkeypatch.delenv("METABROWSER_LOG_LEVEL", raising=False)
    _allow_installed_git(monkeypatch)
    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    monkeypatch.setattr("metabrowser.builtin_plugins.github.pulls.utc_now", lambda: FETCHED_AT)

    local = pull_origin.url

    def remote_url_for(source: GitSource) -> str:
        return local if source.normalized == CANONICAL else source.normalized

    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", remote_url_for)
    for name, value in install_fake_gh(tmp_path, scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)

    # Fetch mirror + pull request 7 while online.
    fetched = runner.invoke(_cli, ["fetch", f"{CANONICAL}/pull/7"])
    assert fetched.exit_code == 0, fetched.output
    reset_source_session()

    # Now go offline: cached pull request 7 opens pinned to its head commit with zero spawns.
    with fault_injection(monkeypatch) as fi:
        fi.offline()
        served_cached = _serve_cli(f"{CANONICAL}/pull/7")
        assert served_cached.exit_code == 0, served_cached.output
        fi.assert_zero_spawns()
        assert f"Revision: {pull_origin['fork_head']} (refs/pull/7/head)\n" in served_cached.stdout
        reset_source_session()

        # Cold-clone (uncached mirror!) while offline MUST fail honestly, never hang or fake success.
        cold = _serve_cli("https://github.com/octo/never-cached/pull/1")
        assert cold.exit_code == 1
        assert cold.exception is not None
        assert "nothing was published" in str(cold.exception) or "unreachable" in str(
            cold.exception
        )


# ── 3. Cloud Status "Open full logs" macOS WebKit bridge hook ─────────────────


def test_open_full_logs_uses_macos_webkit_bridge_when_present_and_modal_otherwise() -> None:
    require_node()
    script = """
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = process.cwd();
const meterPrimitivesSrc = fs.readFileSync(path.join(repoRoot, "src/metabrowser/static/meter-primitives.js"), "utf8");
const healthSrc = fs.readFileSync(path.join(repoRoot, "src/metabrowser/static/health-status.js"), "utf8");

function makeDom() {
  class NodeText {
    constructor(d) { this.nodeType = 3; this.data = String(d); this.parentNode = null; }
    get textContent() { return this.data; }
    set textContent(v) { this.data = String(v); }
    remove() { this.parentNode?.removeChild(this); }
  }
  class El {
    constructor(tag, doc) {
      this.nodeType = 1; this.localName = tag.toLowerCase(); this.ownerDocument = doc;
      this.parentNode = null; this.childNodes = []; this.attributes = new Map();
      this.dataset = {}; this.classes = new Set(); this.hidden = false; this.id = "";
      this.listeners = new Map(); this.style = { setProperty() {}, removeProperty() {} };
    }
    get className() { return [...this.classes].join(" "); }
    set className(v) { this.classes = new Set(String(v).split(/\\s+/).filter(Boolean)); }
    get classList() {
      const c = this.classes;
      return { add: (...xs) => xs.forEach((x) => c.add(x)), remove: (...xs) => xs.forEach((x) => c.delete(x)), contains: (x) => c.has(x), toggle: (x, on) => { const n = on ?? !c.has(x); n ? c.add(x) : c.delete(x); return n; } };
    }
    set textContent(v) { this.replaceChildren(new NodeText(v)); }
    append(...nodes) { for (const n of nodes) { const ch = typeof n === "string" ? new NodeText(n) : n; ch.parentNode?.removeChild(ch); ch.parentNode = this; this.childNodes.push(ch); } }
    removeChild(ch) { const i = this.childNodes.indexOf(ch); if (i >= 0) { this.childNodes.splice(i, 1); ch.parentNode = null; } }
    remove() { this.parentNode?.removeChild(this); }
    replaceChildren(...nodes) { [...this.childNodes].forEach((c) => this.removeChild(c)); this.append(...nodes); }
    contains(n) { for (let a = n; a; a = a.parentNode) if (a === this) return true; return false; }
    setAttribute(k, v) { if (k === "id") this.id = String(v); else if (k === "class") this.className = v; else this.attributes.set(k, String(v)); }
    removeAttribute(k) { this.attributes.delete(k); }
    addEventListener(t, fn) { const l = this.listeners.get(t) ?? []; l.push(fn); this.listeners.set(t, l); }
    removeEventListener(t, fn) { const l = this.listeners.get(t); if (l) { const i = l.indexOf(fn); if (i >= 0) l.splice(i, 1); } }
    click() { for (const fn of [...(this.listeners.get("click") ?? [])]) fn({ target: this, preventDefault() {} }); }
    getBoundingClientRect() { return { top: 0, bottom: 24, left: 0, right: 80, width: 80, height: 24 }; }
    matches(sel) {
      if (sel.startsWith("#")) return this.id === sel.slice(1);
      if (sel.startsWith(".")) return this.classes.has(sel.slice(1));
      return this.localName === sel;
    }
    querySelectorAll(sel) {
      const out = [];
      const walk = (node) => { for (const c of node.childNodes) { if (c.nodeType !== 1) continue; if (c.matches(sel)) out.push(c); walk(c); } };
      walk(this);
      return out;
    }
    querySelector(sel) { return this.querySelectorAll(sel)[0] ?? null; }
  }
  const doc = {
    hidden: false,
    listeners: new Map(),
    createElement(tag) { return new El(tag, doc); },
    addEventListener(t, fn) { const l = doc.listeners.get(t) ?? []; l.push(fn); doc.listeners.set(t, l); },
    removeEventListener(t, fn) { const l = doc.listeners.get(t); if (l) { const i = l.indexOf(fn); if (i >= 0) l.splice(i, 1); } },
    getElementById(id) { return doc.root.querySelector(`#${id}`); },
    querySelector(sel) { return doc.root.querySelector(sel); },
    querySelectorAll(sel) { return doc.root.querySelectorAll(sel); },
  };
  doc.root = new El("html", doc);
  doc.body = new El("body", doc);
  doc.root.append(doc.body);
  const btn = doc.createElement("button");
  btn.id = "nav-network-btn";
  doc.body.append(btn);
  return doc;
}

function runCase(withNativeBridge) {
  const doc = makeDom();
  const posted = [];
  const win = {
    console, Promise, Set, Map, Symbol, AbortController, URLSearchParams,
    setTimeout: () => 1, clearTimeout: () => {},
    addEventListener() {}, removeEventListener() {},
    innerWidth: 1024, innerHeight: 768,
    ...(withNativeBridge ? {
      webkit: {
        messageHandlers: {
          metabrowserOpenEventLog: { postMessage(msg) { posted.push(msg); } },
        },
      },
    } : {}),
  };
  const ctx = vm.createContext({ ...win, window: win });
  ctx.window = ctx;
  vm.runInContext(meterPrimitivesSrc, ctx);
  vm.runInContext(healthSrc, ctx);
  const ctrl = ctx.MetabrowserHealthStatus.mountNetworkStatusControl({
    doc,
    win: ctx,
    fetch: async () => ({ status: 200, ok: true, headers: { get: () => null }, async json() { return { mode: "folder", level: "online", subsystems: [], activity: { buckets: [] } }; } }),
    loadEventLogPlugin: async () => ({ mountLiveMinibrowser: () => ({ refresh() {}, setView() {}, setFilter() {}, getView: () => "timeline", getFilter: () => "network", dispose() {} }) }),
  });
  ctrl.open();
  const panelOpenBefore = !ctrl.panel.hidden;
  const fullBtn = ctrl.panel.querySelector(".network-status-full-btn");
  fullBtn.click();
  const panelHiddenAfter = ctrl.panel.hidden;
  const modalCount = doc.body.querySelectorAll(".modal-overlay").length;
  ctrl.dispose();
  return { panelOpenBefore, panelHiddenAfter, posted, modalCount };
}

console.log(JSON.stringify({ native: runCase(true), browser: runCase(false) }));
"""
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        cwd=REPO_ROOT,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["native"] == {
        "panelOpenBefore": True,
        "panelHiddenAfter": True,
        "posted": [{}],
        "modalCount": 0,
    }
    assert result["browser"] == {
        "panelOpenBefore": True,
        "panelHiddenAfter": True,
        "posted": [],
        "modalCount": 1,
    }
