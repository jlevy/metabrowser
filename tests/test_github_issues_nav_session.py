"""Tests for the Issues tab host, SSR gating, `/issues` shell route, and `metab show /issues`."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from collections.abc import Generator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.github import pull_list_route, repo_metadata
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.builtin_plugins.github.repo_metadata import (
    RepoMetadataPayload,
    RepositoryMetadataObject,
    RepositoryStanding,
    publish_repo_metadata,
)
from metabrowser.cache.paths import source_pulls_catalog, source_pulls_directory
from metabrowser.source import reset_source_session
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import CANONICAL, FETCHED_AT, seed_issue_catalog
from tests.golden_harness import run_metab
from tests.provider_store_support import built_apart, owned_by_another_process
from tests.test_github_provider_seed import (  # pyright: ignore[reportPrivateUsage]
    _ONE_MORE_ROW,
    _another_thread_at,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
STAMP = f"{FETCHED_AT:%Y-%m-%dT%H:%M:%SZ}"


@pytest.fixture(autouse=True)
def clean_state() -> Generator[None]:
    reset_source_session()
    yield
    reset_source_session()


def test_issues_nav_and_state_browserless_session() -> None:
    result = subprocess.run(
        ["node", str(REPO_ROOT / "tests" / "dom" / "issues-nav-session.js")],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["issueStates"]["open"]["icon"] == "circleDot"
    assert payload["issueStates"]["completed"]["icon"] == "circleCheck"
    assert payload["issueStates"]["not_planned"]["icon"] == "circleSlash"
    assert "remove:issues" in payload["navLog"]
    assert "onDisabled" in payload["navLog"]


def test_issue_route_same_page_hash_navigation_activates_without_remounting() -> None:
    script = (
        "const fs = require('node:fs');\n"
        "const vm = require('node:vm');\n"
        "const ctx = { window: {} };\n"
        "ctx.window = ctx;\n"
        f"vm.runInNewContext(fs.readFileSync({json.dumps(str(REPO_ROOT / 'src/metabrowser/static/issue-route.js'))}, 'utf8'), ctx);\n"
        "(async () => {\n"
        "  let claims = 0, mounts = 0, activates = 0, disposes = 0, path = '/issue/101';\n"
        "  const host = ctx.MetabrowserIssueRoute.createIssuePageHost({\n"
        "    claim: () => ++claims,\n"
        "    isCurrent: (c) => c === claims,\n"
        "    mount: async () => { mounts++; return { activate: () => activates++, dispose: () => disposes++ }; },\n"
        "    mountList: async () => ({}),\n"
        "    pathname: () => path,\n"
        "    pushHref: (h) => { path = h; },\n"
        "    replaceHref: (h) => { path = h; },\n"
        "  });\n"
        "  await host.show({ number: 101 });\n"
        "  await host.show({ number: 101 });\n"
        "  await host.open({ number: 101 });\n"
        "  host.onHistory('/issue/101', false);\n"
        "  process.stdout.write(JSON.stringify({ mounts, activates, disposes }));\n"
        "})();\n"
    )
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"mounts": 1, "activates": 3, "disposes": 0}


def test_plain_folder_shell_omits_issues_tab_and_script(tmp_path: Path) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    server._set_root_dir(folder)
    with TestClient(server.app) as client:
        res = client.get("/view/")
        assert res.status_code == 200
        html = res.text
        assert 'data-tab="issues"' not in html
        assert "issues-nav.js" not in html
        assert '"issue-route"' in html


def test_github_repo_shell_renders_issues_tab_in_order_and_hides_when_cached_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    build_empty_home(home)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=True)
    repo = ListedRepository(home=home, slug=source.slug, owner="octo", repo="demo")

    folder = tmp_path / "checkout"
    folder.mkdir()
    server._set_root_dir(folder)
    fake_context = {
        "host": "github.com",
        "owner": "octo",
        "name": "demo",
        "revision": "a" * 40,
        "branch": "main",
        "branch_on_origin": True,
        "served_prefix": "",
    }
    monkeypatch.setattr(
        server,
        "_working_tree_shell_metadata",
        lambda _root, _checkout: (fake_context, None, True),
    )
    monkeypatch.setattr(pull_list_route, "served_repository", lambda _app: repo)

    # 1. Cold cache: Issues tab renders between Pulls and Commits, and /issues marks Issues active.
    with TestClient(server.app) as client:
        view_html = client.get("/view/").text
        pulls_idx = view_html.index('data-tab="pulls"')
        issues_idx = view_html.index('data-tab="issues"')
        commits_idx = view_html.index('data-tab="git"')
        assert pulls_idx < issues_idx < commits_idx
        assert "issues-nav.js" in view_html

        issues_html = client.get("/issues").text
        assert 'data-tab="issues" aria-selected="true"' in issues_html
        assert "issue-list-placeholder" in issues_html

    # 2. Cached has_issues_enabled = False: SSR omits Issues tab and issues-nav.js with zero writes.
    standing = RepositoryStanding(
        stars=10,
        forks=2,
        watchers=3,
        visibility="public",
        is_private=False,
        is_archived=False,
        is_template=False,
        is_fork=False,
        has_issues_enabled=False,
        open_issues=0,
        open_pull_requests=1,
        releases_total=0,
    )
    payload = RepoMetadataPayload(
        fetched_at=STAMP,
        repository=RepositoryMetadataObject(title="octo/demo", standing=standing),
        releases_total=0,
    )
    publish_repo_metadata(
        repo,
        reader="gh:octo-reader",
        payload=payload,
        revision="rev-disabled",
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader="gh:octo-reader"),
    )

    pulls_dir = repo.home / source_pulls_directory(repo.slug)
    if os.name == "posix":
        pulls_dir.chmod(0o500)
    try:
        with TestClient(server.app) as client:
            html_disabled = client.get("/view/").text
            assert 'data-tab="pulls"' in html_disabled
            assert 'data-tab="issues"' not in html_disabled
            assert "issues-nav.js" not in html_disabled
    finally:
        if os.name == "posix":
            pulls_dir.chmod(0o700)


def test_metab_show_issues_route_reports_issue_list_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    build_empty_home(home)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=True)
    repo = ListedRepository(home=home, slug=source.slug, owner="octo", repo="demo")
    seed_issue_catalog(repo, [], fetched_at=STAMP)

    folder = tmp_path / "plain"
    folder.mkdir()
    result = run_metab(["show", "/issues", "-C", str(folder)])
    assert result.exit_code == 0, result.stderr
    assert "route: /issues" in result.stdout
    assert "kind: issue-list" in result.stdout
    assert "issue list envelope; state=absent list=open reason=not_github" in result.stdout
    assert repo_metadata.cached_has_issues_enabled(repo.home, repo.slug, repo.source) is None


def test_ssr_hides_issues_tab_when_issue_checkpoint_recorded_disabled_without_repo_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue checkpoint has_issues_enabled=False hides Issues SSR even without repo_metadata."""
    home = tmp_path / "home"
    build_empty_home(home)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=True)
    repo = ListedRepository(home=home, slug=source.slug, owner="octo", repo="demo")
    seed_issue_catalog(repo, [], fetched_at=STAMP, has_issues_enabled=False)

    folder = tmp_path / "checkout"
    folder.mkdir()
    server._set_root_dir(folder)
    fake_context = {
        "host": "github.com",
        "owner": "octo",
        "name": "demo",
        "revision": "a" * 40,
        "branch": "main",
        "branch_on_origin": True,
        "served_prefix": "",
    }
    monkeypatch.setattr(
        server,
        "_working_tree_shell_metadata",
        lambda _root, _checkout: (fake_context, None, True),
    )
    monkeypatch.setattr(pull_list_route, "served_repository", lambda _app: repo)

    with TestClient(server.app) as client:
        html = client.get("/view/").text
        assert 'data-tab="pulls"' in html
        assert 'data-tab="issues"' not in html
        assert "issues-nav.js" not in html


@pytest.fixture
def without_issues(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    """A served checkout whose repository the cache says has no Issues."""

    home = tmp_path / "home"
    build_empty_home(home)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=True)
    repository = ListedRepository(home=home, slug=source.slug, owner="octo", repo="demo")
    context = {
        "host": "github.com",
        "owner": "octo",
        "name": "demo",
        "revision": "a" * 40,
        "branch": "main",
        "branch_on_origin": True,
        "served_prefix": "",
    }
    monkeypatch.setattr(
        server, "_working_tree_shell_metadata", lambda _root, _checkout: (context, None, True)
    )
    monkeypatch.setattr(pull_list_route, "served_repository", lambda _app: repository)
    folder = tmp_path / "checkout"
    folder.mkdir()
    server._set_root_dir(folder)
    # Saved by another process, since one that wrote it reads it through its own connection
    # and waits for nobody.
    built_apart(
        repository,
        source_pulls_directory(repository.slug),
        lambda apart: seed_issue_catalog(apart, [], fetched_at=STAMP, has_issues_enabled=False),
    )
    return repository


ISSUES_TAB = 'data-tab="issues"'


@pytest.mark.parametrize("by", ["another thread", "another process"])
def test_no_page_waits_for_a_catalog_in_use_to_draw_its_issues_tab(
    without_issues: ListedRepository, monkeypatch: pytest.MonkeyPatch, by: str
) -> None:
    """While the catalog is in use, every page is drawn at once, with the tab.

    In use by another thread at it, or by its owner holding the lock that every read of
    another process takes first. The cache says this repository has no Issues, and the
    page cannot know it. So it draws the tab, which it can take away, and leaves out
    none that may be there.
    """

    catalog = source_pulls_catalog(without_issues.slug)
    in_use = (
        _another_thread_at(without_issues, catalog)
        if by == "another thread"
        else owned_by_another_process(
            without_issues.home / catalog, [_ONE_MORE_ROW], reads_held_off=True
        )
    )
    monkeypatch.setattr(server, "ISSUES_TAB_WAIT_S", 60)
    with TestClient(server.app) as client:
        assert ISSUES_TAB not in client.get("/view/").text
        with in_use:
            asked = time.monotonic()
            for page in ("/view/", "/pulls", "/pull/7", "/issues", "/issue/7"):
                assert ISSUES_TAB in client.get(page).text, page
            # A read made alone waits five seconds, for its turn or for the owner.
            assert time.monotonic() - asked < 4
        assert ISSUES_TAB not in client.get("/view/").text


def test_a_page_goes_on_without_a_look_that_is_held_up(
    without_issues: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever holds the look at the cache up, the page is drawn without it, with the tab."""

    drawn = threading.Event()

    def held_up(*_args: object) -> bool:
        drawn.wait(20)
        return False

    monkeypatch.setattr(server, "ISSUES_TAB_WAIT_S", 0.05)
    monkeypatch.setattr(server, "_cached_issues_tab_enabled", held_up)
    with TestClient(server.app) as client:
        try:
            assert ISSUES_TAB in client.get("/view/").text
        finally:
            drawn.set()


def test_main_tabs_and_issues_nav_lifecycle_invariants() -> None:
    """Verify removeNavPanel removes #nav-metadata-issues and init() is idempotent/sticky-disabled."""
    script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const staticDir = path.join(process.cwd(), "src/metabrowser/static");

// 1. main-tabs removeNavPanel removes #nav-metadata-issues alongside #nav-toolbar-issues
//    and rejects malformed /issue/... addresses.
const removed = [];
const byId = new Map([
  ["nav-toolbar-issues", { remove: () => removed.push("nav-toolbar-issues") }],
  ["nav-metadata-issues", { remove: () => removed.push("nav-metadata-issues") }],
  ["tree-content", { querySelector: () => ({ remove: () => removed.push("tab-issues") }) }],
]);
const tabBtn = { classList: { contains: () => false }, remove: () => removed.push("btn-issues") };
const mainCtx = vm.createContext({
  Array, Boolean, console, Error, Map, Object, Promise, RegExp, Set, String, TypeError, URL,
  window: {},
  document: {
    querySelector: (sel) => sel === ".nav-tab-bar"
      ? { querySelector: (s) => s.includes('data-tab="issues"') ? tabBtn : null }
      : null,
    getElementById: (id) => byId.get(id) ?? null,
  },
});
mainCtx.window = mainCtx;
mainCtx.location = { href: "http://localhost/view/", pathname: "/view/", search: "", hash: "" };
mainCtx.MetabrowserNavigationRoute = {
  parse: () => null,
  parseCommit: () => null,
  href: () => "/view/",
};
vm.runInContext(fs.readFileSync(path.join(staticDir, "main-tabs.js"), "utf8"), mainCtx);
const tabs = mainCtx.MetabrowserMainTabs.create({
  isPullAddress: () => false,
  isGitHistoryLanding: () => false,
  flushPage: () => {},
  cancelPreview: () => {},
  restore: async () => {},
  focusFilesRow: () => false,
  filesShown: () => {},
  filesHidden: () => {},
  revealFile: async () => {},
  resetFiles: () => {},
});
tabs.remove("issues");
assert.ok(removed.includes("nav-toolbar-issues"));
assert.ok(removed.includes("nav-metadata-issues"));
assert.equal(tabs.openRoute("/issue/abc"), false);
assert.equal(tabs.openRoute("/issue/0"), false);
assert.equal(tabs.openRoute("/issue/42/comments"), false);

// 2. issues-nav init() coalesces concurrent calls and stays disabled after onIssuesDisabled().
let ensureCalls = 0;
let registerCalls = 0;
let capturedHost = null;
const navCtx = vm.createContext({
  AbortController, Array, Boolean, console, Element: class {}, Error, Map, Object, Promise, RegExp, Set, String,
  URL, URLSearchParams, setTimeout, clearTimeout,
  window: {},
  document: {
    querySelector: () => null,
    getElementById: () => ({ addEventListener() {}, querySelector: () => null, replaceChildren() {} }),
  },
});
navCtx.window = navCtx;
navCtx.location = { pathname: "/issues", search: "" };
navCtx.history = { pushState() {} };
navCtx.addEventListener = () => {};
navCtx.MetabrowserAssets = {
  ensureAsset: async () => {
    ensureCalls += 1;
    await new Promise((r) => setTimeout(r, 10));
    vm.runInContext(fs.readFileSync(path.join(staticDir, "issue-route.js"), "utf8"), navCtx);
  },
};
navCtx.MetabrowserShell = {
  registerNavPanel: () => { registerCalls += 1; },
  removeNavPanel: () => {},
  activateNavPanel: () => {},
  rememberMainTabAddress: () => {},
  openIssue: async () => {},
  shortcuts: () => null,
};
navCtx.metabrowser = {
  sourceKind: () => "filesystem",
  ensureKindAssets: async () => {},
  getRegisteredView: () => ({
    render: async (_c, ctx) => {
      capturedHost = ctx.issuesNav;
      return { setShown() {}, setCurrent() {}, dispose() {} };
    },
  }),
  whenIdle: () => () => {},
};
vm.runInContext(fs.readFileSync(path.join(staticDir, "issues-nav.js"), "utf8"), navCtx);
(async () => {
  await Promise.all([navCtx.MetabrowserIssuesNav.init(), navCtx.MetabrowserIssuesNav.init()]);
  await new Promise((r) => setImmediate(r));
  assert.equal(ensureCalls, 1);
  assert.equal(registerCalls, 1);
  assert.ok(capturedHost !== null);
  capturedHost.onIssuesDisabled();
  await navCtx.MetabrowserIssuesNav.init();
  assert.equal(registerCalls, 1);
})();
"""
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr


def test_pulls_and_issues_nav_register_t1_warmup_prefetch_list_and_pause_for_navigation() -> None:
    """Pulls and Issues nav hosts register T1 idle warmups calling objects.prefetchList()
    and pause background warmup on nav trigger pointerdown/click and onShow/open."""
    script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const staticDir = path.join(process.cwd(), "src/metabrowser/static");

async function checkNav({ scriptName, routeName, globalName, tabId, openMethod, renderKey, expectedWarmupId }) {
  const registeredWarmups = [];
  const pauseReasons = [];
  let resumeCalls = 0;
  let prefetchListCalls = 0;
  let mountedViews = 0;
  const triggerListeners = new Map();
  let registeredPanel = null;
  let capturedHost = null;

  const triggerEl = {
    addEventListener(type, fn) {
      triggerListeners.set(type, [...(triggerListeners.get(type) ?? []), fn]);
    },
  };

  const ctx = vm.createContext({
    AbortController, Array, Boolean, console, Element: class {}, Error, Map, Object, Promise,
    RegExp, Set, String, URL, URLSearchParams, setTimeout, clearTimeout,
    window: {},
    document: {
      querySelector(sel) {
        if (sel === `.nav-tab-bar .tab-btn[data-tab="${tabId}"]`) {
          return triggerEl;
        }
        return null;
      },
      getElementById: () => ({ addEventListener() {}, querySelector: () => null, replaceChildren() {} }),
    },
  });
  ctx.window = ctx;
  ctx.location = { pathname: "/view/", search: "" };
  ctx.history = { pushState() {} };
  ctx.addEventListener = () => {};
  ctx.MetabrowserAssets = {
    ensureAsset: async () => {
      vm.runInContext(fs.readFileSync(path.join(staticDir, routeName), "utf8"), ctx);
    },
  };
  ctx.MetabrowserShell = {
    registerNavPanel: (panel) => { registeredPanel = panel; },
    removeNavPanel: () => {},
    activateNavPanel: () => {},
    rememberMainTabAddress: () => {},
    [openMethod]: async () => {},
    shortcuts: () => null,
  };
  ctx.metabrowser = {
    sourceKind: () => "filesystem",
    ensureKindAssets: async () => {},
    objects: {
      prefetchList() {
        prefetchListCalls += 1;
      },
    },
    warmup: {
      registerWarmup(tier, id, fn, options) {
        registeredWarmups.push({ tier, id, fn, options });
        return () => {};
      },
      pauseForNavigation(reason) {
        pauseReasons.push(reason);
        return pauseReasons.length;
      },
      resumeWhenIdle() {
        resumeCalls += 1;
      },
      generation() {
        return pauseReasons.length;
      },
    },
    getRegisteredView: () => ({
      render: async (_c, renderCtx) => {
        mountedViews += 1;
        capturedHost = renderCtx[renderKey];
        return {
          setShown() {
            return Promise.resolve();
          },
          whenReady() {
            return Promise.resolve();
          },
          setCurrent() {},
          dispose() {},
        };
      },
    }),
    whenIdle: () => {
      throw new Error("should use warmup.registerWarmup instead of whenIdle when warmup is present");
    },
  };
  vm.runInContext(fs.readFileSync(path.join(staticDir, scriptName), "utf8"), ctx);
  await ctx[globalName].init();

  assert.equal(registeredWarmups.length, 1);
  assert.equal(registeredWarmups[0].tier, "T1");
  assert.equal(registeredWarmups[0].id, expectedWarmupId);
  assert.equal(mountedViews, 0);

  // Execute T1 warmup callback -> returns a Promise awaiting objects.prefetchList() and hidden panel mount.
  const t1Result = registeredWarmups[0].fn({ signal: new AbortController().signal, generation: 1 });
  assert.ok(t1Result && typeof t1Result.then === "function", `${tabId}: T1 warmup must return a Promise`);
  await t1Result;
  assert.ok(prefetchListCalls >= 1, `${tabId}: T1 warmup must call objects.prefetchList()`);
  assert.equal(mountedViews, 1, `${tabId}: T1 warmup must pre-mount hidden panel`);

  // Review D1: no bubble-phase click listener on triggerEl that prematurely resumes warmup;
  // pointerdown pauses and pointercancel restores; onShow resumes once setShown(true) settles.
  assert.equal((triggerListeners.get("click") ?? []).length, 0, `${tabId}: trigger must not attach bubble click resume`);
  for (const fn of triggerListeners.get("pointerdown") ?? []) fn();
  for (const fn of triggerListeners.get("pointercancel") ?? []) fn();
  const resumesBeforeShow = resumeCalls;
  assert.ok(resumesBeforeShow >= 1, `${tabId}: pointercancel must resume pointerdown pause`);
  registeredPanel.onShow();
  await Promise.resolve();
  await Promise.resolve();
  const resumesAfterShow = resumeCalls;
  assert.ok(resumesAfterShow > resumesBeforeShow, `${tabId}: onShow must resume warmup once setShown settles`);
  await capturedHost.open({ number: 7, tab: "" });
  assert.ok(resumeCalls > resumesAfterShow, `${tabId}: open must resume warmup once settled`);
  assert.ok(pauseReasons.includes(`nav:${tabId}`), `${tabId}: nav triggers must pause warmup`);
  assert.ok(pauseReasons.includes(`nav:${tabId}:open`), `${tabId}: item open must pause warmup`);
  ctx[globalName].dispose();
}

(async () => {
  await checkNav({
    scriptName: "pulls-nav.js",
    routeName: "pull-route.js",
    globalName: "MetabrowserPullsNav",
    tabId: "pulls",
    openMethod: "openPullRequest",
    renderKey: "pullsNav",
    expectedWarmupId: "nav:pulls",
  });
  await checkNav({
    scriptName: "issues-nav.js",
    routeName: "issue-route.js",
    globalName: "MetabrowserIssuesNav",
    tabId: "issues",
    openMethod: "openIssue",
    renderKey: "issuesNav",
    expectedWarmupId: "nav:issues",
  });
  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
"""
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "OK"
