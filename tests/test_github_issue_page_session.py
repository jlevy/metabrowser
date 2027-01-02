"""Tests for `/issue/<n>` page shell route, counterpart, `metab show`, and browserless session."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Generator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.github import issue_prefetch, issue_record, issue_route
from metabrowser.builtin_plugins.github.pull_record import ActorSummary, PullLabel
from metabrowser.objects.common import (
    IssueTypeSummary,
    LinkedEntityRef,
    MilestoneSummary,
    ReactionGroup,
)
from metabrowser.source import reset_source_session
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import CANONICAL, FETCHED_AT
from tests.golden_harness import run_metab
from tests.required_tools import needs_node

REPO_ROOT = Path(__file__).resolve().parent.parent
STAMP = f"{FETCHED_AT:%Y-%m-%dT%H:%M:%SZ}"


@pytest.fixture(autouse=True)
def clean_state() -> Generator[None]:
    reset_source_session()
    yield
    reset_source_session()


@needs_node
def test_issue_page_and_pull_metadata_browserless_session() -> None:
    result = subprocess.run(
        ["node", str(REPO_ROOT / "tests/dom/github-issue-page-session.js")],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["absentCanRefresh"] is True
    assert data["redirectTo"] == "/pull/7"
    assert data["after304Freshness"] == "Updated just now"
    assert data["issueDisplayState"] == "completed"
    assert data["issueLabelColor"] == "d73a4a"
    assert data["crossRepoLinkedPrHref"] == "https://github.com/other/repo/pull/120"
    assert data["timelineKinds"] == ["labeled", "comment", "closed"]
    assert data["prRailSections"] == [
        "reviewers:3",
        "assignees:1",
        "milestone:1",
        "development:1",
        "participants:2",
    ]
    # The rail leaves an empty section out, so links that nobody has read must be said to
    # be unread, or the page reads as if there were none.
    for page in ("issue", "pull"):
        said = {row["when"]: row["says"] for row in data["links"] if row["page"] == page}
        assert said.pop("nothing is linked") is None, page
        assert said and all(said.values()), page
    assert data["prDescriptionEditedAt"] == "2026-12-24T11:10:00Z"
    assert data["prComment201EditedAt"] == "2026-12-24T11:40:00Z"
    assert data["prReview10Minimized"] is True
    # Only a page that could read nothing has a button that asks GitHub for nothing.
    for remedy in data["domMount"].pop("remedies"):
        reads_again = remedy["when"] == "no read was answered"
        assert remedy["sends"].startswith("GET " if reads_again else "POST "), remedy
        assert remedy["button"], remedy
    assert data["domMount"] == {
        "shellWideForRail": True,
        "mainHasReadingColumn": True,
        "preservedDomOn304": True,
        "diagramsBalanced": True,
    }
    # Pin emitted POST bodies directly against Python server request validators.
    for refresh_body in [*data["absentAutoRefreshBodies"], *data["staleAutoRefreshBodies"]]:
        parsed_refresh = issue_route.issue_refresh_request(refresh_body)
        assert parsed_refresh.number >= 1
    for prefetch_body in data["prefetchPayloads"]:
        parsed_prefetch = issue_prefetch.issue_prefetch_request(prefetch_body)
        assert len(parsed_prefetch.records) >= 1


def test_issue_shell_route_serves_spa_and_refuses_bad_numbers(tmp_path: Path) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    server._set_root_dir(folder)
    with TestClient(server.app) as client:
        ok = client.get("/issue/42")
        assert ok.status_code == 200
        assert 'aria-label="Loading issue"' in ok.text
        assert '"issue": ["github"]' in ok.text
        for bad in ("/issue/0", "/issue/07", "/issue/42/comments", "/issue/abc"):
            res = client.get(bad)
            assert (res.status_code, res.text) == (400, "This address is not an issue.")


def test_counterpart_and_show_for_issue_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    build_empty_home(home)
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=True)
    slug = source.slug
    record = issue_record.IssueRecord(
        schema_version=issue_record.ISSUE_RECORD_SCHEMA,
        projection_version=issue_record.ISSUE_RECORD_PROJECTION,
        source=CANONICAL,
        number=42,
        fetched_at=STAMP,
        reader="gh:alice",
        etags={},
        issue=issue_record.IssueDetail(
            number=42,
            title="Issue parity test",
            body="Body text",
            body_truncated=False,
            state="closed",
            state_reason="completed",
            labels=(PullLabel(name="bug", color="d73a4a", description="Bug"),),
            author="alice",
            assignees=(ActorSummary(login="bob"),),
            milestone=MilestoneSummary(number=1, title="v1.0", state="open"),
            issue_type=IssueTypeSummary(name="Bug"),
            reactions=(ReactionGroup(content="+1", count=2),),
            comments_count=0,
            created_at=STAMP,
            updated_at=STAMP,
            closed_at=STAMP,
            linked_prs=(
                LinkedEntityRef(
                    type="pull-request",
                    number=7,
                    title="Fix",
                    state="merged",
                    href="/pull/7",
                ),
            ),
            participants=(ActorSummary(login="alice"),),
            html_url=f"{CANONICAL}/issues/42",
        ),
        comments=(),
        truncated=issue_record.IssueTruncation(comments=False, text=False),
    )
    issue_record.write_issue_record(home, slug, record)

    checkout = tmp_path / "repo"
    checkout.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=checkout, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=checkout, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=checkout, check=True)
    subprocess.run(["git", "commit", "--allow-empty", "-q", "-m", "init"], cwd=checkout, check=True)
    subprocess.run(["git", "remote", "add", "origin", f"{CANONICAL}.git"], cwd=checkout, check=True)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    server._set_root_dir(checkout)

    with TestClient(server.app) as client:
        cp = client.get("/api/counterpart", params={"page": "/issue/42"})
        assert cp.status_code == 200
        assert cp.json()["counterpart"]["url"] == f"{CANONICAL}/issues/42"

    shown = run_metab(
        [
            "show",
            "/issue/42",
            "-C",
            str(checkout),
            "--cache-dir",
            str(home),
            "--format",
            "json",
        ]
    )
    assert shown.exit_code == 0, shown.stderr
    payload = json.loads(shown.stdout)
    assert payload["route"] == "/issue/42"
    assert payload["kind"] == "issue"
    assert payload["object"] == {"type": "issue", "id": "42"}
    assert "issue_state=closed (completed)" in payload["model"]
    assert "comments=0" in payload["model"]


@needs_node
def test_pull_page_repaints_cards_and_resolved_threads_when_timeline_arrives() -> None:
    """Async pull-timeline resolution repaints edited cues, minimized disclosures, and resolved threads."""
    script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./tests/dom/pulls-test-dom.js");
const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");
const { refHelpers, agesFrom } = require("./tests/dom/sdk-ref-fixture.js");

(async () => {
  const sdk = createSdkSandbox().metabrowser;
  if (typeof FakeElement.prototype.after !== "function") {
    FakeElement.prototype.after = function after(...nodes) {
      if (!this.parentNode) return;
      const next = this.nextSibling;
      for (const n of nodes) this.parentNode.insertBefore(n, next);
    };
  }
  if (!("children" in FakeElement.prototype)) {
    Object.defineProperty(FakeElement.prototype, "children", {
      get() { return this.childNodes.filter((n) => n && n.tagName); },
      configurable: true,
    });
  }
  FakeElement.prototype.querySelectorAll = function querySelectorAll(sel) {
    const out = [];
    const cls = sel.startsWith(".") ? sel.slice(1) : null;
    const id = sel.startsWith("#") ? sel.slice(1) : null;
    const visit = (n) => {
      for (const c of n.childNodes || []) {
        if (!c || !c.tagName) continue;
        if ((cls && c.classes?.has(cls)) || (id && c.getAttribute?.("id") === id) || (!cls && !id && c.tagName === sel.toUpperCase())) out.push(c);
        visit(c);
      }
    };
    visit(this);
    return out;
  };
  FakeElement.prototype.querySelector = function querySelector(sel) {
    return this.querySelectorAll(sel)[0] || null;
  };
  if (typeof FakeElement.prototype.closest !== "function") {
    FakeElement.prototype.closest = () => null;
  }
  const timers = new Map();
  let nextId = 1;
  globalThis.HTMLElement = FakeElement;
  globalThis.MouseEvent = class MouseEvent {};
  globalThis.DOMParser = class DOMParser {
    parseFromString() {
      const svg = new FakeElement("svg");
      return { body: { firstElementChild: svg, querySelector: () => svg } };
    }
  };
  globalThis.document = {
    visibilityState: "visible",
    createElement: (tag) => new FakeElement(tag),
    importNode: (node) => node,
    addEventListener() {},
    removeEventListener() {},
  };
  globalThis.window = {
    metabrowser: sdk,
    location: { pathname: "/pull/7", hash: "", assign() {} },
    history: { state: {}, pushState() {}, replaceState() {} },
    addEventListener() {},
    removeEventListener() {},
    requestAnimationFrame(cb) { setImmediate(cb); return 1; },
    cancelAnimationFrame() {},
    setTimeout(cb, ms) { const id = nextId++; timers.set(id, { cb, ms }); return id; },
    clearTimeout(id) { timers.delete(id); },
  };
  Object.defineProperty(globalThis, "navigator", { value: { onLine: true }, configurable: true });

  const REV = "a".repeat(64);
  const envelope = {
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    number: 7,
    fetched_at: "2026-12-24T11:55:00Z",
    verified_at: "2026-12-24T11:59:00Z",
    verified_by: "record",
    changed: false,
    record_revision: REV,
    fresh_for_s: 300,
    probe_every_s: 60,
    refreshing: false,
    last_refresh: { outcome: "succeeded", at: "2026-12-24T11:55:00Z" },
    repository_labels: [],
    labels_pending: false,
    core_preview: null,
    record: {
      schema_version: 2,
      projection_version: 1,
      source: "https://github.com/octo/demo",
      number: 7,
      fetched_at: "2026-12-24T11:55:00Z",
      reader: "alice",
      etags: {},
      pull: {
        number: 7,
        title: "Test PR",
        body: "Initial body",
        body_truncated: false,
        state: "open",
        draft: false,
        merged: false,
        merged_at: null,
        merged_by: null,
        merged_by_avatar_url: null,
        closed_at: null,
        author: "alice",
        author_avatar_url: null,
        author_association: "owner",
        author_is_bot: false,
        labels: [],
        assignees: [],
        requested_reviewers: [],
        requested_teams: [],
        milestone: null,
        reactions: [],
        participants: [],
        locked: false,
        active_lock_reason: null,
        base: { ref: "main", sha: "1".repeat(40) },
        head: { ref: "feat", sha: "2".repeat(40), repo: "octo/demo" },
        commits: 1,
        additions: 1,
        deletions: 0,
        changed_files: 1,
        created_at: "2026-12-24T10:00:00Z",
        updated_at: "2026-12-24T11:00:00Z",
        html_url: "https://github.com/octo/demo/pull/7",
      },
      issue_comments: [
        {
          id: 201,
          author: "bob",
          author_avatar_url: null,
          body: "Review comment body",
          body_truncated: false,
          created_at: "2026-12-24T10:30:00Z",
          updated_at: "2026-12-24T10:30:00Z",
        },
      ],
      reviews: [],
      review_comments: [
        {
          id: 900,
          in_reply_to_id: null,
          author: "bob",
          author_avatar_url: null,
          path: "src/app.py",
          line: 12,
          outdated: false,
          diff_hunk: "@@ -1,1 +1,1 @@\n-old\n+new",
          body: "Fix typo",
          body_truncated: false,
          created_at: "2026-12-24T10:40:00Z",
          updated_at: "2026-12-24T10:40:00Z",
        },
      ],
      checks: null,
      comparison: null,
      unavailable: {},
      truncated: { issue_comments: false, reviews: false, review_comments: false, text: false },
    },
  };

  let releaseTimeline;
  const timelineGate = new Promise((r) => { releaseTimeline = r; });
  globalThis.fetch = async (route) => {
    if (route.startsWith("/api/plugin/github/pull-timeline")) {
      await timelineGate;
      return {
        status: 200,
        headers: { get: () => null },
        json: async () => ({
          record_revision: REV,
          state: "complete",
          events: [{ kind: "comment", id: "201" }],
          review_threads: [{ root_comment_id: "900", is_resolved: true, is_outdated: false, resolved_by: "alice" }],
          comment_meta: {
            "comment:201": { last_edited_at: "2026-12-24T11:20:00Z", is_minimized: true, minimized_reason: "RESOLVED" },
          },
          description_edited_at: "2026-12-24T11:10:00Z",
          description_reactions: [
            { content: "+1", count: 5 },
            { content: "rocket", count: 1 },
          ],
        }),
      };
    }
    if (route.startsWith("/api/plugin/github/pull-markdown")) {
      return { status: 200, headers: { get: () => null }, json: async () => ({ html: "<p>ok</p>", assets: {} }) };
    }
    return { status: 200, headers: { get: () => null }, json: async () => envelope };
  };

  const pullPage = await import(pathToFileURL(path.resolve("src/metabrowser/builtin_plugins/github/pull-page.js")).href);
  const container = new FakeElement("main");
  const handle = pullPage.mountPullPage(
    container,
    { number: 7, tab: "", reader: { initial: { status: 200, etag: '"e1"', body: envelope }, fetchAfterMs: 0 } },
    {
      errors: { withRequestDeadline: (fn) => fn(new AbortController().signal), waitForSignal: (p) => p },
      perf: { measure: (_name, fn) => fn(), mark() {}, start() { return { end() {} }; } },
      ensureAsset: async () => {},
      loadKpressAssets: async () => {},
      loadRepositoryLinks: async () => null,
      formatInteger: (n) => String(n),
      formatTimestamp: () => "now",
      titleNodes: (t) => [t],
      decorateExternalLink: (a) => a,
      ownDelegate: (e) => e,
      navigation: { href: () => "/view/", async open() {} },
      sourceKind: () => "git_revision",
      icons: { toggle: "", copy: "<svg></svg>" },
      ...refHelpers(document),
      ...agesFrom(document, () => ({ label: "now", className: "age" })),
    },
  );
  handle.activate();
  for (let i = 0; i < 6; i += 1) { await new Promise((r) => setImmediate(r)); }
  const collectText = (n) => (n.textContent || "") + (n.childNodes || []).map(collectText).join("");
  const findByClass = (root, cls) => {
    const out = [];
    const visit = (n) => {
      if (n.classes?.has(cls)) out.push(n);
      for (const c of n.childNodes || []) visit(c);
    };
    visit(root);
    return out;
  };
  assert.equal(findByClass(container, "github-resolved-thread").length, 0, "before timeline: thread not yet resolved");
  assert.equal(findByClass(container, "github-edited-cue").length, 0, "before timeline: no edited cue yet");
  assert.equal(findByClass(container, "github-reaction-pill").length, 0, "before timeline: no description reactions yet");

  releaseTimeline();
  for (let i = 0; i < 12; i += 1) { await new Promise((r) => setImmediate(r)); }

  assert.equal(findByClass(container, "github-resolved-thread").length, 1, "after timeline: resolved thread wrapped");
  assert.ok(findByClass(container, "github-edited-cue").length >= 2, "after timeline: description & comment edited cues painted");
  assert.equal(findByClass(container, "github-minimized-disclosure").length, 1, "after timeline: comment minimized disclosure painted");
  assert.equal(findByClass(container, "github-reaction-pill").length, 2, "after timeline: description reactions painted");
  handle.dispose();
  process.stdout.write("OK\n");
})().catch((e) => { console.error(e); process.exit(1); });
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"


@needs_node
def test_issue_page_cross_repo_sub_issues_and_stale_refresh_after_cold_open() -> None:
    """Cross-repo SubIssueItems derive external href/repo from html_url, and stale auto-refresh
    remains enabled after a cold-open absent auto-fetch."""
    script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");
(async () => {
  const sandbox = createSdkSandbox({});
  global.window = sandbox;
  const issuePage = await import(
    pathToFileURL(path.resolve("src/metabrowser/builtin_plugins/github/issue-page.js")).href
  );
  const REV1 = "1".repeat(64);
  const REV2 = "2".repeat(64);

  // 1. Cross-repo SubIssueItem with only html_url (no repository/href wire fields) routes externally.
  const model = issuePage.describeIssue(
    {
      state: "current",
      reason: null,
      source: "https://github.com/octo/demo",
      number: 42,
      has_issues_enabled: true,
      fetched_at: "2026-12-25T10:00:00Z",
      verified_at: "2026-12-25T10:00:00Z",
      verified_by: "fetch",
      changed: false,
      record_revision: REV1,
      fresh_for_s: 60,
      probe_every_s: 30,
      refreshing: false,
      last_refresh: null,
      repository_labels: [],
      labels_pending: false,
      record: {
        issue: {
          number: 42,
          title: "Test issue",
          body: "",
          state: "open",
          author: "alice",
          created_at: "2026-12-25T09:00:00Z",
          updated_at: "2026-12-25T09:00:00Z",
          html_url: "https://github.com/octo/demo/issues/42",
          parent_issue: {
            number: 9,
            title: "Org epic",
            state: "open",
            html_url: "https://github.com/other/org-repo/issues/9",
          },
          sub_issues: [
            { number: 43, title: "Local child", state: "open", html_url: "https://github.com/octo/demo/issues/43" },
            { number: 12, title: "External child", state: "closed", state_reason: "completed", html_url: "https://github.com/other/org-repo/issues/12" },
          ],
        },
        comments: [],
      },
    },
    { number: 42, nowMs: Date.parse("2026-12-25T10:00:10Z"), online: true },
  );
  assert.equal(model.issue.parentIssue.repository, "other/org-repo");
  assert.equal(model.issue.parentIssue.href, "https://github.com/other/org-repo/issues/9");
  assert.equal(model.issue.subIssues[0].repository, null);
  assert.equal(model.issue.subIssues[0].href, "/issue/43");
  assert.equal(model.issue.subIssues[1].repository, "other/org-repo");
  assert.equal(model.issue.subIssues[1].href, "https://github.com/other/org-repo/issues/12");

  // 2. Cold absent auto-fetch followed by current -> stale poll still triggers stale auto-refresh.
  const envelopes = [
    { state: "absent", reason: "not_cached", source: "https://github.com/octo/demo", number: 42, has_issues_enabled: true, fetched_at: null, verified_at: null, verified_by: null, changed: false, record_revision: null, fresh_for_s: 60, probe_every_s: null, refreshing: false, last_refresh: null, record: null, repository_labels: [], labels_pending: false },
    { state: "current", reason: null, source: "https://github.com/octo/demo", number: 42, has_issues_enabled: true, fetched_at: "2026-12-25T10:00:00Z", verified_at: "2026-12-25T10:00:00Z", verified_by: "fetch", changed: false, record_revision: REV1, fresh_for_s: 60, probe_every_s: 30, refreshing: false, last_refresh: null, record: { issue: { number: 42, title: "Loaded", body: "", state: "open", author: "alice", created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:00:00Z", html_url: "https://github.com/octo/demo/issues/42" }, comments: [] }, repository_labels: [], labels_pending: false },
    { state: "stale", reason: null, source: "https://github.com/octo/demo", number: 42, has_issues_enabled: true, fetched_at: "2026-12-25T10:00:00Z", verified_at: "2026-12-25T10:00:00Z", verified_by: "fetch", changed: true, record_revision: REV1, fresh_for_s: 60, probe_every_s: 30, refreshing: false, last_refresh: null, record: { issue: { number: 42, title: "Loaded", body: "", state: "open", author: "alice", created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:00:00Z", html_url: "https://github.com/octo/demo/issues/42" }, comments: [] }, repository_labels: [], labels_pending: false },
    { state: "stale", reason: null, source: "https://github.com/octo/demo", number: 42, has_issues_enabled: true, fetched_at: "2026-12-25T10:05:00Z", verified_at: "2026-12-25T10:05:00Z", verified_by: "fetch", changed: true, record_revision: REV2, fresh_for_s: 60, probe_every_s: 30, refreshing: false, last_refresh: null, record: { issue: { number: 42, title: "Loaded v2", body: "", state: "open", author: "alice", created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:05:00Z", html_url: "https://github.com/octo/demo/issues/42" }, comments: [] }, repository_labels: [], labels_pending: false },
  ];
  let getIdx = 0;
  const refreshBodies = [];
  const scheduled = [];
  const ctrl = issuePage.createIssueController(
    {
      async request(method, route, opts) {
        if (method === "GET") {
          const body = envelopes[Math.min(getIdx, envelopes.length - 1)];
          getIdx += 1;
          return { status: 200, etag: `"e${getIdx}"`, body };
        }
        if (method === "POST" && route.includes("issue-refresh")) {
          refreshBodies.push(opts?.body);
          return { status: 202, etag: null, body: { refresh: "started" } };
        }
        return { status: 200, etag: null, body: {} };
      },
      schedule(fn, ms) {
        const id = scheduled.length + 1;
        scheduled.push({ id, fn, ms, cancelled: false });
        return id;
      },
      cancel(id) {
        const item = scheduled.find((s) => s.id === id);
        if (item) item.cancelled = true;
      },
      now: () => Date.parse("2026-12-25T10:00:10Z"),
      isVisible: () => true,
      isOnline: () => true,
      render() {},
      renderMarkdown() {},
    },
    { number: 42 },
  );
  ctrl.start();
  await new Promise((r) => setImmediate(r));
  assert.equal(refreshBodies.length, 1, "cold absent auto-fetched once");
  // Drive poll -> current, then poll -> stale (rev1), then run askTimer.
  const runNext = async () => {
    const active = scheduled.filter((s) => !s.cancelled).sort((a, b) => a.ms - b.ms);
    assert.ok(active.length > 0);
    const next = active[0];
    next.cancelled = true;
    next.fn();
    for (let i = 0; i < 4; i += 1) {
      await new Promise((r) => setImmediate(r));
    }
  };
  await runNext(); // poll -> stale (REV1), schedules askTimer
  await runNext(); // askTimer -> stale refresh for REV1 (which polls -> stale REV2)
  assert.equal(refreshBodies.length, 2, "stale auto-refresh fired after cold open");
  assert.equal(refreshBodies[1].held, REV1);
  await runNext(); // askTimer -> stale refresh for REV2
  assert.equal(refreshBodies.length, 3, "stale auto-refresh reset when revision advanced");
  assert.equal(refreshBodies[2].held, REV2);
  // Repeating stale at unchanged REV2 must NOT loop.
  await runNext();
  assert.equal(refreshBodies.length, 3, "no duplicate stale refresh for unchanged revision");
  ctrl.dispose();
  process.stdout.write("OK\n");
})().catch((e) => { console.error(e); process.exit(1); });
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"


@needs_node
def test_issue_controller_clears_etag_and_stale_flag_after_probe_not_due() -> None:
    """POST issue-refresh returning 200 not_due current clears ETag so subsequent stale polls probe."""
    script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

(async () => {
  const issuePage = await import(
    pathToFileURL(path.resolve("./src/metabrowser/builtin_plugins/github/issue-page.js")).href
  );
  const REV = "c".repeat(64);
  const baseIssue = {
    number: 42, title: "Probe check", body: "body", body_truncated: false,
    state: "open", state_reason: null, labels: [], author: "alice",
    author_avatar_url: null, author_association: "owner", author_is_bot: false,
    assignees: [], milestone: null, issue_type: null, reactions: [],
    comments_count: 0, locked: false, active_lock_reason: null, pinned: false,
    last_edited_at: null, created_at: "2026-12-25T10:00:00Z",
    updated_at: "2026-12-25T10:00:00Z", closed_at: null, closed_by: null,
    closed_by_avatar_url: null, parent_issue: null, sub_issues: [],
    sub_issues_total: 0, sub_issues_completed: 0, linked_prs: [],
    participants: [], html_url: "https://github.com/octo/demo/issues/42",
  };
  const staleEnv = {
    state: "stale", reason: null, source: "https://github.com/octo/demo",
    number: 42, fetched_at: "2026-12-25T10:00:00Z", verified_at: "2026-12-25T10:00:00Z",
    verified_by: "record", changed: false, record_revision: REV,
    fresh_for_s: 30, probe_every_s: 30, refreshing: false, last_refresh: null,
    repository_labels: [], labels_pending: false, has_issues_enabled: true,
    is_pull_request: false, redirect_to: null, record_held: false,
    record: { issue: baseIssue, comments: [], truncation: { comments: false, text: false } },
  };
  const probedCurrentEnv = {
    ...staleEnv, state: "current", verified_by: "probe",
    verified_at: "2026-12-25T10:01:00Z", record_held: true, record: null,
  };

  const getEtags = [];
  const refreshBodies = [];
  const scheduled = [];
  const ctrl = issuePage.createIssueController(
    {
      async request(method, route, opts) {
        if (method === "GET") {
          getEtags.push(opts?.etag ?? null);
          return { status: 200, etag: '"e-stale"', body: staleEnv };
        }
        if (method === "POST" && route.includes("issue-refresh")) {
          refreshBodies.push(opts?.body);
          return { status: 200, etag: null, body: { refresh: "not_due", issue: probedCurrentEnv } };
        }
        return { status: 200, etag: null, body: {} };
      },
      schedule(fn, ms) {
        const id = scheduled.length + 1;
        scheduled.push({ id, fn, ms, cancelled: false });
        return id;
      },
      cancel(id) {
        const item = scheduled.find((s) => s.id === id);
        if (item) item.cancelled = true;
      },
      now: () => Date.parse("2026-12-25T10:01:00Z"),
      isVisible: () => true,
      isOnline: () => true,
      render() {},
      renderMarkdown() {},
    },
    { number: 42 },
  );
  const runNext = async () => {
    const active = scheduled.filter((s) => !s.cancelled).sort((a, b) => a.ms - b.ms);
    assert.ok(active.length > 0);
    const next = active[0];
    next.cancelled = true;
    next.fn();
    for (let i = 0; i < 4; i += 1) {
      await new Promise((r) => setImmediate(r));
    }
  };
  ctrl.start();
  await new Promise((r) => setImmediate(r));
  await runNext(); // askTimer -> POST issue-refresh (200 not_due, state=current)
  assert.equal(refreshBodies.length, 1);
  await runNext(); // next slow poll -> must omit stale ETag and observe stale again
  assert.equal(getEtags[1], null, "ETag cleared after POST issue-refresh applied issue envelope");
  await runNext(); // subsequent askTimer -> fires second probe (not wedged!)
  assert.equal(refreshBodies.length, 2, "staleAutoAsked reset when probe returned current");
  ctrl.dispose();
  process.stdout.write("OK\n");
})().catch((e) => { console.error(e); process.exit(1); });
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"


@needs_node
def test_issue_page_superseding_unready_route_and_cancel_pending_settle_ready() -> None:
    """Superseding an unready /issue/<n> or calling cancelPending settles handle.ready (A4)."""
    script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { openPage } = require("./tests/dom/github-issues-page-session.js");

(async () => {
  const page = await openPage();
  const { doc, sandbox } = page;
  vm.runInContext(
    fs.readFileSync(path.join(process.cwd(), "src/metabrowser/static/issue-route.js"), "utf8"),
    sandbox,
    { filename: "issue-route.js" },
  );
  const issuePageMod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/issue-page.js")).href
  );

  // Never-resolving GET /api/plugin/github/issue/* so handle.ready stays pending until cancelled/disposed.
  page.serve((_url, init) => new Promise((_resolve, reject) => {
    init?.signal?.addEventListener("abort", () => reject(new Error("aborted")), { once: true });
  }));

  const routes = sandbox.MetabrowserIssueRoute;
  let claims = 0;
  let host = null;
  host = routes.createIssuePageHost({
    claim: () => {
      host?.release();
      return ++claims;
    },
    isCurrent: (c) => c === claims,
    mount: async (_claim, route) => {
      const container = doc.createElement("div");
      doc.body.appendChild(container);
      return issuePageMod.mountIssuePage(container, { number: route.number }, sandbox.metabrowser);
    },
    mountList: async () => ({ ready: Promise.resolve(), dispose() {} }),
    pathname: () => "/issues",
    pushHref() {},
    replaceHref() {},
  });

  const p1 = host.show({ number: 1 });
  await new Promise((r) => setImmediate(r));
  const p2 = host.showList();

  const timeout = new Promise((_, reject) =>
    setTimeout(() => reject(new Error("p1 hung after superseding unready /issue/1")), 1000),
  );
  const [r1, r2] = await Promise.race([Promise.all([p1, p2]), timeout]);
  assert.equal(r1?.status, "cancelled");
  assert.equal(r2?.status, "opened");
  assert.equal(host.shown(), "list");
  host.dispose();

  // Directly calling cancelPending() on an unready mountIssuePage handle also settles ready.
  const c2 = doc.createElement("div");
  doc.body.appendChild(c2);
  const h2 = issuePageMod.mountIssuePage(c2, { number: 2 }, sandbox.metabrowser);
  h2.cancelPending();
  await Promise.race([
    h2.ready,
    new Promise((_, reject) => setTimeout(() => reject(new Error("h2.ready hung on cancelPending")), 1000)),
  ]);
  h2.dispose();

  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"


@needs_node
def test_issue_keep_prefetch_hydrates_with_zero_fetches_and_clears_on_saved_data_reset() -> None:
    """prefetchIssueBundle warms issue + body markdown + cached timeline into issueKeep so
    mountIssuePage renders frame 0 with 0 post-click fetches, and savedGitHubData reset clears it."""
    script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { openPage } = require("./tests/dom/github-issues-page-session.js");

(async () => {
  const page = await openPage();
  const { doc, sandbox } = page;
  const issuePageMod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/issue-page.js")).href
  );
  issuePageMod.issueKeep.clear();

  const rev = "c".repeat(64);
  const subs = new Set();
  const savedGitHubData = {
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    async reset() {
      for (const fn of [...subs]) fn();
      return true;
    },
  };
  const counterparts = [];
  const mb = {
    ...sandbox.metabrowser,
    savedGitHubData,
    prefetchCounterpart: async (p) => { counterparts.push(p); },
    ensureAsset: async () => {},
    loadKpressAssets: async () => {},
  };

  const requests = [];
  const sampleEnvelope = {
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    number: 55,
    has_issues_enabled: true,
    fetched_at: new Date().toISOString(),
    verified_at: new Date().toISOString(),
    verified_by: "record",
    record_revision: rev,
    fresh_for_s: 300,
    refreshing: false,
    last_refresh: { outcome: "succeeded", at: new Date().toISOString() },
    record: {
      issue: {
        number: 55,
        title: "Zero-fetch warmed issue",
        body: "Hello **warm** world",
        body_truncated: false,
        state: "open",
        state_reason: null,
        author: "alice",
        author_avatar_url: null,
        author_association: "owner",
        author_is_bot: false,
        created_at: "2026-12-24T10:00:00Z",
        updated_at: "2026-12-24T10:00:00Z",
        labels: [],
        assignees: [],
        reactions: [],
        participants: [],
        comments_count: 0,
        html_url: "https://github.com/octo/demo/issues/55",
      },
      comments: [],
    },
  };

  page.serve(async (url, init = {}) => {
    const method = init.method ?? "GET";
    requests.push(`${method} ${url}`);
    if (String(url).startsWith("/api/plugin/github/issue?")) {
      return { ok: true, status: 200, headers: { get: () => '"etag-55"' }, json: async () => sampleEnvelope };
    }
    if (String(url).startsWith("/api/plugin/github/issue-markdown?")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({ html: "<p>Hello <strong>warm</strong> world</p>", assets: null }),
      };
    }
    if (String(url).startsWith("/api/plugin/github/issue-timeline")) {
      const body = JSON.parse(String(init.body ?? "{}"));
      assert.equal(body.cached_only, true, "prefetchIssueBundle must use cached_only Plane-A read");
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({ state: "complete", record_revision: rev, events: [] }),
      };
    }
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({}) };
  });

  // 1. Prefetch issue #55 -> warms issue, body markdown, cached timeline, and counterpart.
  const kept = await issuePageMod.prefetchIssueBundle(55, mb);
  assert.ok(kept !== null && kept.envelope.number === 55);
  assert.ok(kept.timeline !== null && kept.timeline.state === "complete");
  assert.ok(counterparts.includes("/issue/55"));
  assert.equal(requests.length, 3);

  // 2. Mount /issue/55 -> hydrates synchronously with 0 post-click fetches!
  const beforeMount = requests.length;
  const host = doc.createElement("div");
  doc.body.appendChild(host);
  const handle = issuePageMod.mountIssuePage(host, { number: 55 }, mb);
  await handle.ready;
  for (let i = 0; i < 6; i += 1) await new Promise((r) => setImmediate(r));
  assert.equal(
    requests.length - beforeMount,
    0,
    `warmed issue mount must perform 0 fetches, got ${requests.slice(beforeMount).join(", ")}`,
  );

  // 3. Reset savedGitHubData -> clears issueKeep cleanly and re-polls active page!
  await savedGitHubData.reset();
  assert.equal(issuePageMod.issueKeep.get(55), undefined, "savedGitHubData reset must clear issueKeep");
  handle.dispose();
  issuePageMod.issueKeep.clear();

  // 4. Single-flight join: mountIssuePage while prefetchIssueBundle is in flight sends 1 GET, not 2!
  let releaseInflightIssue = null;
  let inflightGets = 0;
  page.serve(async (url, init = {}) => {
    const method = init.method ?? "GET";
    if (String(url).startsWith("/api/plugin/github/issue?")) {
      inflightGets += 1;
      await new Promise((resolve) => { releaseInflightIssue = resolve; });
      return { ok: true, status: 200, headers: { get: () => '"etag-56"' }, json: async () => ({ ...sampleEnvelope, number: 56, record: { ...sampleEnvelope.record, issue: { ...sampleEnvelope.record.issue, number: 56, body: "" } } }) };
    }
    if (String(url).startsWith("/api/plugin/github/issue-timeline")) {
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ state: "complete", record_revision: rev, events: [] }) };
    }
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({}) };
  });
  const prefetchPromise = issuePageMod.prefetchIssueBundle(56, mb);
  const hostJoin = doc.createElement("div");
  doc.body.appendChild(hostJoin);
  const joinHandle = issuePageMod.mountIssuePage(hostJoin, { number: 56 }, mb);
  for (let i = 0; i < 4; i += 1) await new Promise((r) => setImmediate(r));
  assert.equal(inflightGets, 1, "mountIssuePage must join in-flight prefetchIssueBundle instead of duplicating GET");
  releaseInflightIssue?.(undefined);
  await Promise.all([prefetchPromise, joinHandle.ready]);
  assert.equal(inflightGets, 1, "single-flight join must complete with exactly 1 GET /issue");
  joinHandle.dispose();
  issuePageMod.issueKeep.clear();
  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"


@needs_node
def test_issue_to_pull_redirect_replaces_history_and_never_poisons_issues_tab() -> None:
    """Redirecting `/issue/<pr>` -> `/pull/<pr>` must replace history, forget the redirected
    Issues destination (restoring any prior valid destination), avoid committing a blank
    retained surface, preserve fragments, and fall back when `openRoute` returns false."""

    script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { pathToFileURL } = require("node:url");
const { FakeDocument, element } = require("./tests/dom/key-reveal-dom.js");
const { openPage } = require("./tests/dom/github-issues-page-session.js");

const repoRoot = process.cwd();
const staticDir = path.join(repoRoot, "src/metabrowser/static");
const githubDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/github");

function createTabContext(startHref) {
  const doc = new FakeDocument();
  const navBar = element(doc, "div", { class: "nav-tab-bar", role: "tablist" });
  const treeContent = element(doc, "div", { id: "tree-content" });
  const preview = element(doc, "div", { id: "preview-pane" });
  for (const [id, label] of [
    ["files", "Files"],
    ["pulls", "Pulls"],
    ["issues", "Issues"],
    ["git", "Commits"],
  ]) {
    navBar.append(
      element(
        doc,
        "button",
        {
          class: id === "files" ? "tab-btn active" : "tab-btn",
          "data-tab": id,
          role: "tab",
          type: "button",
        },
        label,
      ),
    );
    treeContent.append(element(doc, "div", { id: `tab-${id}`, "data-tab-content": id }));
  }
  doc.body.append(navBar, treeContent, preview);

  const loc = new URL(startHref, "http://127.0.0.1");
  const historyEntries = [`${loc.pathname}${loc.search}${loc.hash}`];
  let historyIndex = 0;
  let pushes = 0;
  let replaces = 0;
  const ctx = {
    Array,
    Boolean,
    Error,
    JSON,
    Map,
    Number,
    Object,
    Promise,
    RegExp,
    Set,
    String,
    TypeError,
    URL,
    URLSearchParams,
    console,
    document: doc,
    queueMicrotask,
    setTimeout: () => 0,
    clearTimeout() {},
    location: {
      get href() { return loc.href; },
      get pathname() { return loc.pathname; },
      get search() { return loc.search; },
      get hash() { return loc.hash; },
    },
    history: {
      state: null,
      pushState(state, _title, href) {
        pushes += 1;
        ctx.history.state = state;
        const next = new URL(href, "http://127.0.0.1");
        loc.pathname = next.pathname;
        loc.search = next.search;
        loc.hash = next.hash;
        historyEntries.splice(historyIndex + 1, historyEntries.length, `${loc.pathname}${loc.search}${loc.hash}`);
        historyIndex = historyEntries.length - 1;
      },
      replaceState(state, _title, href) {
        replaces += 1;
        ctx.history.state = state;
        const next = new URL(href, "http://127.0.0.1");
        loc.pathname = next.pathname;
        loc.search = next.search;
        loc.hash = next.hash;
        historyEntries[historyIndex] = `${loc.pathname}${loc.search}${loc.hash}`;
      },
    },
    addEventListener() {},
    removeEventListener() {},
  };
  ctx.window = ctx;
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  for (const name of ["navigation.js", "pull-route.js", "issue-route.js", "main-tabs.js"]) {
    vm.runInContext(fs.readFileSync(path.join(staticDir, name), "utf8"), ctx, {
      filename: path.join(staticDir, name),
    });
  }
  let suspendCount = 0;
  const mainTabs = ctx.MetabrowserMainTabs.create({
    cancelPreview: () => { suspendCount += 1; },
    suspendPreview: () => { suspendCount += 1; },
    filesShown() {},
    filesHidden() {},
    flushPage() {},
    focusFilesRow: () => false,
    isGitHistoryLanding: () => false,
    isPullAddress: (p) => /^\/(pull|stack)\//.test(p) || p === "/pulls",
    openHome: () => Promise.resolve(),
    resetFiles() {},
    restore: () => Promise.resolve(),
    revealFile: () => Promise.resolve(),
    scrollShadow() {},
  });
  return {
    ctx,
    mainTabs,
    navigation: ctx.MetabrowserNavigationRoute.navigation,
    counts: () => ({ pushes, replaces, suspendCount, history: [...historyEntries] }),
  };
}

(async () => {
  // 1. Direct load of `/issue/519` redirects via replace -> clicking Issues lands on `/issues`.
  {
    const env = createTabContext("/issue/519");
    assert.equal(env.mainTabs.active(), "issues");
    assert.equal(env.navigation.openRoute("/pull/519", { replace: true }), true);
    assert.equal(env.mainTabs.active(), "pulls");
    assert.equal(env.ctx.location.pathname, "/pull/519");
    const afterRedirect = env.counts();
    assert.equal(afterRedirect.pushes, 0, "redirect must replace, not push");
    assert.equal(afterRedirect.replaces, 1);
    assert.deepEqual(afterRedirect.history, ["/pull/519"]);
    assert.equal(afterRedirect.suspendCount, 1, "redirect must invalidate outgoing preview synchronously");

    env.mainTabs.open("issues", { fromClick: true });
    assert.equal(env.mainTabs.active(), "issues");
    assert.equal(env.ctx.location.pathname, "/issues");
  }

  // 2. Prior valid Issues destination (`/issue/516`) -> click `#519` (`/issue/519`) ->
  //    redirect to `/pull/519` -> clicking Issues returns to `/issue/516` and history has no `/issue/519`.
  {
    const env = createTabContext("/issue/516");
    assert.equal(env.mainTabs.active(), "issues");
    assert.equal(env.navigation.openRoute("/issue/519"), true);
    assert.equal(env.ctx.location.pathname, "/issue/519");
    assert.equal(env.navigation.openRoute("/pull/519", { replace: true }), true);
    assert.equal(env.mainTabs.active(), "pulls");
    assert.equal(env.ctx.location.pathname, "/pull/519");
    assert.deepEqual(env.counts().history, ["/issue/516", "/pull/519"]);

    env.mainTabs.open("issues", { fromClick: true });
    assert.equal(env.mainTabs.active(), "issues");
    assert.equal(env.ctx.location.pathname, "/issue/516");
  }

  // 2b. Same-pathname hash navigation (`/issue/516` -> `/issue/516#comment-1` -> `/issue/519`
  //     redirect -> Issues tab -> `/issue/516#comment-1`).
  {
    const env = createTabContext("/issue/516");
    env.ctx.history.replaceState(null, "", "/issue/516#comment-1");
    env.mainTabs.remember();
    assert.equal(env.navigation.openRoute("/issue/519"), true);
    assert.equal(env.navigation.openRoute("/pull/519", { replace: true }), true);
    assert.equal(env.mainTabs.active(), "pulls");
    assert.equal(env.ctx.location.pathname, "/pull/519");

    env.mainTabs.open("issues", { fromClick: true });
    assert.equal(env.mainTabs.active(), "issues");
    assert.equal(env.ctx.location.pathname, "/issue/516");
    assert.equal(env.ctx.location.hash, "#comment-1");
  }

  // 2c. Multi-step Issues navigation (`/issue/516` -> `/issue/517` -> `/issue/519` redirect ->
  //     Issues tab -> `/issue/517` -> `/pull/10` -> Issues tab -> `/issue/517`).
  {
    const env = createTabContext("/issue/516");
    assert.equal(env.navigation.openRoute("/issue/517"), true);
    assert.equal(env.navigation.openRoute("/issue/519"), true);
    assert.equal(env.navigation.openRoute("/pull/519", { replace: true }), true);
    assert.equal(env.mainTabs.active(), "pulls");

    env.mainTabs.open("issues", { fromClick: true });
    assert.equal(env.mainTabs.active(), "issues");
    assert.equal(env.ctx.location.pathname, "/issue/517");

    assert.equal(env.navigation.openRoute("/pull/10"), true);
    assert.equal(env.mainTabs.active(), "pulls");
    assert.equal(env.ctx.location.pathname, "/pull/10");

    env.mainTabs.open("issues", { fromClick: true });
    assert.equal(env.mainTabs.active(), "issues");
    assert.equal(env.ctx.location.pathname, "/issue/517");
  }

  // 2d. Passing `null` options to `openRoute` does not throw.
  {
    const env = createTabContext("/issue/516");
    assert.equal(env.navigation.openRoute("/pull/10", null), true);
    assert.equal(env.mainTabs.active(), "pulls");
    assert.equal(env.ctx.location.pathname, "/pull/10");
  }

  // 3. `issue-page.js` calls `mb.navigation.openRoute(target, { replace: true })` BEFORE
  //    resolving `ready` (verified via FIFO microtask ordering and real `issue-route.js`
  //    surface-store staging where `commit` is never called and `cancelStage` runs),
  //    preserves valid hash fragments, drops malformed hashes, always resolves `ready` in
  //    `finally` even if `openRoute` throws, and falls back to `location.replace` when
  //    `openRoute` returns false.
  {
    const page = await openPage();
    const { doc, sandbox } = page;
    const issuePageMod = await import(pathToFileURL(path.join(githubDir, "issue-page.js")).href);
    issuePageMod.issueKeep.clear();
    globalThis.window.location.pathname = "/issue/519";
    globalThis.window.location.hash = "#issuecomment-77";
    const mb = {
      ...sandbox.metabrowser,
      ensureAsset: async () => {},
      loadKpressAssets: async () => {},
      navigation: {
        openRoute() {
          return true;
        },
      },
    };
    const redirectEnvelope = {
      state: "absent",
      reason: "not_cached",
      source: "https://github.com/octo/demo",
      number: 519,
      has_issues_enabled: true,
      fetched_at: null,
      verified_at: null,
      verified_by: null,
      changed: false,
      record_revision: null,
      fresh_for_s: 60,
      probe_every_s: null,
      refreshing: false,
      last_refresh: null,
      record: null,
      repository_labels: [],
      labels_pending: false,
      is_pull_request: true,
      redirect_to: "/pull/519",
    };
    page.serve(async (url) => {
      if (String(url).startsWith("/api/plugin/github/issue?")) {
        return { ok: true, status: 200, headers: { get: () => null }, json: async () => redirectEnvelope };
      }
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({}) };
    });

    // (a) Strict FIFO microtask ordering: if `resolveReady()` had been called BEFORE
    //     `openRoute()`, `"ready"` would run before `"after-openRoute-microtask"`.
    const events = [];
    mb.navigation = {
      openRoute(href, options) {
        events.push({ type: "openRoute", href, options });
        queueMicrotask(() => events.push({ type: "after-openRoute-microtask" }));
        return true;
      },
    };
    const host1 = doc.createElement("div");
    doc.body.appendChild(host1);
    const handle1 = issuePageMod.mountIssuePage(host1, { number: 519 }, mb);
    handle1.ready.then(() => events.push({ type: "ready" }));
    await handle1.ready;
    assert.deepEqual(
      events.map((e) => e.type),
      ["openRoute", "after-openRoute-microtask", "ready"],
      "openRoute must run before resolveReady so microtasks fire in strict order",
    );
    assert.equal(events[0].href, "/pull/519#issuecomment-77");
    assert.deepEqual(events[0].options, { replace: true });
    handle1.dispose();

    // (b) Real `issue-route.js` `createViewMount`: redirect invalidates claim synchronously,
    //     cancelling the staged surface and never calling `store.commit`.
    const routeCtx = { window: globalThis.window, document: doc };
    vm.runInNewContext(fs.readFileSync(path.join(staticDir, "issue-route.js"), "utf8"), routeCtx);
    let activeClaim = 1;
    let commits = 0;
    let cancels = 0;
    const mockStore = {
      stage(spec) {
        const stageHost = doc.createElement("div");
        return { key: spec.key, host: stageHost, committed: false, cancelled: false };
      },
      commit() {
        commits += 1;
        return true;
      },
      cancelStage(stage) {
        if (!stage.cancelled) {
          stage.cancelled = true;
          cancels += 1;
        }
      },
      updateEntryMeta() {},
    };
    let viewHandle = null;
    mb.navigation = {
      openRoute() {
        // Simulate shell `leavePreview()` invalidating the claim and disposing the unready page.
        activeClaim += 1;
        viewHandle?.dispose?.();
        return true;
      },
    };
    const mountView = routeCtx.window.MetabrowserIssueRoute.createViewMount({
      sdk: {
        ensureKindAssets: async () => {},
        getRegisteredView: () => ({
          render: (container, ctx) => issuePageMod.mountIssuePage(container, ctx, mb),
        }),
      },
      isCurrent: (c) => c === activeClaim,
      renderHtml() {},
      renderNode() {},
      beginNavigation: () => true,
      endNavigation() {},
      stageNode: () => null,
      showLoadFailure() {},
      getSurfaceStore: () => mockStore,
    });
    viewHandle = await mountView(activeClaim, "issue", { number: 519 });
    await viewHandle.ready;
    assert.equal(commits, 0, "redirected /issue/<pr> must never commit to surface store");
    assert.equal(cancels, 1, "redirected /issue/<pr> must cancel its staged surface");

    // (c) Malformed hash is dropped safely rather than blocking the redirect.
    const seenTargets = [];
    globalThis.window.location.hash = `#${"a".repeat(5000)}`;
    mb.navigation = {
      openRoute(href) {
        seenTargets.push(href);
        return true;
      },
    };
    const hostBadHash = doc.createElement("div");
    doc.body.appendChild(hostBadHash);
    const handleBadHash = issuePageMod.mountIssuePage(hostBadHash, { number: 519 }, mb);
    await handleBadHash.ready;
    assert.deepEqual(seenTargets, ["/pull/519"]);
    handleBadHash.dispose();

    // (d) Fallback when `mb.navigation.openRoute` returns false (e.g. cold load before pull-route).
    globalThis.window.location.hash = "#issuecomment-77";
    const replaced = [];
    const assigned = [];
    globalThis.window.location.replace = (href) => replaced.push(href);
    globalThis.window.location.assign = (href) => assigned.push(href);
    mb.navigation = { openRoute: () => false };
    const host2 = doc.createElement("div");
    doc.body.appendChild(host2);
    const handle2 = issuePageMod.mountIssuePage(host2, { number: 519 }, mb);
    await handle2.ready;
    assert.deepEqual(replaced, ["/pull/519#issuecomment-77"]);
    assert.deepEqual(assigned, []);
    handle2.dispose();
  }

  process.stdout.write("OK\n");
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"
