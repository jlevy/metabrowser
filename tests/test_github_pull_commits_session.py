"""Browserless DOM session invariants for the PR Commits tab and single-commit view.

The part ``unanswered`` tells what the view does when a request of its own brings no answer.
Its tests hold the record to what must be true however its details change: every request has
a deadline; what failed is said with a Retry that leads to the list; a read that brought no
answer is followed by another, ever less often, and by no ask of GitHub; an ask that failed
is not made again by itself; and a job is read until it ends, while somebody looks.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any, Final, get_args, get_type_hints

import pytest

from metabrowser.builtin_plugins.github.pull_commits_route import HeadChecksWire
from tests.golden_harness import run_session

GITHUB_DIR = Path(__file__).resolve().parent.parent / "src/metabrowser/builtin_plugins/github"
SESSION: Final = "github-pull-commits-session.js"
FAULTS: Final = (
    "refused",
    "answered 500",
    "answered plugin_error",
    "never answered",
    "never finished",
)

type Scene = dict[str, Any]


@pytest.fixture(scope="module")
def unanswered() -> dict[str, Any]:
    """What the view asks for and says when a request of its own brings no answer."""
    return run_session(SESSION, "unanswered")


def test_pull_commits_session_day_groups_detail_nav_and_disposal() -> None:
    result = run_session(SESSION)
    assert result["dayHeadings"] == [
        "Commits · 1d ago · Dec 23, 2026",
        "Commits · 1d ago · Dec 24, 2026",
    ]
    assert result["rowCount"] == 3
    assert result["checksPills"] == ["9/10"]
    assert result["detail2"] == {"index": 1, "prev": "1111111", "next": "3333333"}
    assert result["detail3"] == {"index": 2, "prev": "2222222", "next": None}
    assert any(
        ev.startswith("mount:/api/plugin/github/pull-commit-comparison?number=7&revision=2222222")
        for ev in result["diffEvents"]
    )
    assert "dispose:2222222" in result["diffEvents"]
    assert "dispose:3333333" in result["diffEvents"]
    assert result["absentRequests"] == [
        "GET /api/plugin/github/pull-commits?number=99",
        "POST /api/plugin/github/pull-commits-refresh",
    ]


def test_head_checks_wire_states_match_js_and_css() -> None:
    """Every backend HeadChecksWire.state token has matching CSS and JS handling."""
    states = set(get_args(get_type_hints(HeadChecksWire)["state"]))
    assert states == {"pass", "fail", "pending", "neutral"}
    css = (GITHUB_DIR / "styles.css").read_text(encoding="utf-8")
    for state in states:
        assert f".github-commit-checks-{state}" in css
    for token in (
        "--radius-chrome",
        "--compact-chip-height",
        "--compact-chip-padding-inline",
        "--chip-border",
        "--git-ref-font-size",
    ):
        assert token in css[css.index(".github-commit-checks-pill") :]
        assert token in css[css.index(".github-commit-verified-pill") :]


def _constant_s(module: str, name: str) -> float:
    source = (GITHUB_DIR / module).read_text(encoding="utf-8")
    found = re.search(rf"^(?:export )?const {name} = ([\d_]+);", source, re.MULTILINE)
    assert found is not None, name
    return int(found[1]) / 1000


def _scenes(value: object) -> Iterator[Scene]:
    """Every scene anywhere in *value*, each in the order its story tells it."""
    if isinstance(value, dict):
        if "asked" in value or "reads_at_s" in value:
            yield value
        else:
            for inner in value.values():
                yield from _scenes(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _scenes(inner)


def _sent(scene: Scene, kind: str) -> list[float]:
    """The second of each request of *kind* in *scene*, listed or summed."""
    if "asked" in scene:
        lines = (line for line in scene["asked"] if re.search(rf" s {kind}.* -> ", line))
        return [float(line.split(" s ")[0]) for line in lines]
    return [float(second) for second in scene[f"{kind}s_at_s"].split()]


def test_every_request_of_the_commits_view_has_a_deadline(unanswered: dict[str, Any]) -> None:
    for name in ("the first read brings no answer", "the ask brings no answer"):
        assert tuple(story["fault"] for story in unanswered[name]) == FAULTS
    sent = [line for scene in _scenes(unanswered) for line in scene.get("asked", ())]
    assert any(" read -> " in line for line in sent)
    assert any(" ask " in line for line in sent)
    assert [line for line in sent if "no deadline" in line] == []


def test_a_first_read_with_no_answer_is_said_and_made_again(unanswered: dict[str, Any]) -> None:
    for story in unanswered["the first read brings no answer"]:
        for scene in (story["opened"], story["while_it_cannot"]):
            assert scene["says"], story
            assert scene["button"] == "Retry", story
            assert _sent(scene, "ask") == [], story
        assert story["at_last"]["rows"] == 3, story
        assert "says" not in story["at_last"], story


def test_the_jobs_reads_go_on_past_one_with_no_answer(unanswered: dict[str, Any]) -> None:
    for story in unanswered["the job's reads bring no answer"]:
        assert story["while_it_cannot"]["button"] == "Retry", story
        assert len(_sent(story["while_it_cannot"], "ask")) == 1, story
        assert _sent(story["at_last"], "ask") == [], story
        assert story["at_last"]["rows"] == 3, story


def test_a_server_that_cannot_answer_is_read_ever_less_often(unanswered: dict[str, Any]) -> None:
    widest = _constant_s("operational-requests.js", "UNANSWERED_READ_MAX_MS")
    deadline = _constant_s("pull-commits-view.js", "COMMITS_RESPONSE_TIMEOUT_MS")
    for name in ("the first read brings no answer", "the job's reads bring no answer"):
        for story in unanswered[name]:
            held = deadline if story["fault"].startswith("never") else 0
            reads = _sent(story["while_it_cannot"], "read")
            waits = [round(later - earlier - held, 2) for earlier, later in pairwise(reads[1:])]
            assert waits == sorted(waits), story
            assert waits[-1] == widest, story


def test_retry_makes_the_read_that_failed_and_shows_it_on_its_way(
    unanswered: dict[str, Any],
) -> None:
    story = unanswered["Retry is pressed after a read"]
    assert story["failed"]["button"] == "Retry"
    assert story["pressed"]["progress"], story
    assert "says" not in story["pressed"], story
    assert _sent(story["waited_for"], "read") == [], "nothing cuts off the read pressed for"
    assert story["answered"]["rows"] == 3, story
    page = unanswered["a commit's page is opened"]
    assert page["opened"]["button"] == "Retry"
    assert page["pressed"]["commit"], page
    for scene in (story["pressed"], story["answered"], page["pressed"]):
        assert len(_sent(scene, "read")) == 1, scene
        assert _sent(scene, "ask") == [], scene


def test_an_ask_that_failed_waits_for_the_reader(unanswered: dict[str, Any]) -> None:
    for story in unanswered["the ask brings no answer"]:
        assert story["failed"]["button"] == "Retry", story
        assert _sent(story["five_minutes"], "ask") == [], story
        assert _sent(story["five_minutes"], "read") == [], story
        assert len(_sent(story["pressed"], "ask")) == 1, story
        assert story["pressed"]["rows"] == 3, story
        if story["fault"].startswith("never"):
            assert story["asking"]["progress"], story
            assert "button" not in story["asking"], story
    stale = unanswered["the ask for a newer list is refused"]["failed"]
    assert stale["rows"] == 3 and stale["button"] == "Retry", stale


def test_a_job_is_read_until_it_ends(unanswered: dict[str, Any]) -> None:
    story = unanswered["a job runs for five minutes"]
    reads = _sent(story["while_it_runs"], "read")
    widest = _constant_s("operational-requests.js", "UNANSWERED_READ_MAX_MS")
    assert max(later - earlier for earlier, later in pairwise([*reads, 300.0])) <= widest
    assert story["at_last"]["rows"] == 3, story


def test_nothing_is_read_while_nobody_looks_or_nothing_is_awaited(
    unanswered: dict[str, Any],
) -> None:
    for story in unanswered["the page is hidden while a job runs"]:
        on_its_way = story["its_read"] == "is on its way"
        assert len(_sent(story["shown_at_once"], "read")) == (not on_its_way), story
        ended = [line for line in story["hidden"]["asked"] if "given up" in line]
        assert len(ended) == on_its_way, story
        assert _sent(story["hidden"], "read") == [], "a read that ends out of sight is the last"
        assert len(_sent(story["shown"], "read")) == 1, story
        assert story["shown"]["rows"] == 3, story
    assert unanswered["nothing is awaited"]["ten_minutes"]["asked"] == []


def test_pull_commits_prefetch_hydrates_zero_fetch_and_evicts_on_reload_or_reset() -> None:
    """prefetchPullCommits caches into pullCommitsCache so mountPullCommitsView renders
    immediately with 0 fetches, and reload() / savedGitHubData reset evict it cleanly."""
    import subprocess

    from tests.required_tools import require_node

    repo_root = Path(__file__).resolve().parents[1]
    script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./tests/dom/pulls-test-dom.js");

(async () => {
  const doc = {
    hidden: false,
    createElement: (tag) => new FakeElement(tag),
    createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
    addEventListener() {},
    removeEventListener() {},
    querySelector: () => null,
  };
  globalThis.document = doc;
  globalThis.window = {
    setTimeout: (fn, ms) => setTimeout(fn, ms),
    clearTimeout: (id) => clearTimeout(id),
    location: { pathname: "/pull/77/commits" },
  };
  globalThis.Element = FakeElement;

  const mod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/pull-commits-view.js")).href
  );

  const subs = new Set();
  const savedGitHubData = {
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    reset() {
      for (const fn of [...subs]) fn();
    },
  };
  const mb = {
    ...require("./tests/dom/sdk-ref-fixture.js").refHelpers(doc),
    savedGitHubData,
    errors: { withRequestDeadline: (fn, opts) => fn(opts?.owner) },
    titleNodes: (t) => [String(t)],
    formatInteger: String,
    formatFileCount: (n) => `${n} files`,
    formatTimestamp: String,
    actorIdentity: () => new FakeElement("span"),
    ageLabel: () => new FakeElement("span"),
    createLoadingProgress: () => new FakeElement("div"),
  };

  const headSha = "a".repeat(40);
  const requests = [];
  globalThis.fetch = async (url) => {
    requests.push(String(url));
    return {
      ok: true,
      status: 200,
      headers: { get: () => '"c-etag"' },
      json: async () => ({
        source: "https://github.com/octo/demo",
        number: 77,
        state: "current",
        reason: null,
        commit_source: "local",
        head: headSha,
        base: "b".repeat(40),
        base_ref: "main",
        comparison_available: true,
        refreshing: false,
        capped: false,
        head_checks: null,
        commits: [
          {
            sha: headSha,
            short_sha: "aaaaaaa",
            subject: "Warm commit",
            body: "",
            body_truncated: false,
            trailers: [],
            author_name: "Alice",
            author_login: "alice",
            author_avatar_url: null,
            author_is_bot: false,
            committer_name: "Alice",
            committer_login: "alice",
            authored_at: "2026-12-24T12:00:00Z",
            committed_at: "2026-12-24T12:00:00Z",
            parents: [],
            additions: 1,
            deletions: 0,
            changed_files: 1,
            verified: true,
            href: `/pull/77/commits/${headSha}`,
            html_url: null,
          },
        ],
      }),
    };
  };

  // 1. T3 prefetch warms commits into cache and binds savedGitHubData persistently (WeakSet-deduped).
  const prefetched = await mod.prefetchPullCommits(77, headSha, undefined, mb);
  assert.ok(prefetched !== null && prefetched.commits.length === 1);
  assert.equal(requests.length, 1);
  assert.equal(subs.size, 1, "prefetchPullCommits must bind savedGitHubData persistently");

  // 2. Mounting Commits tab consumes cache with 0 post-click fetches and does not duplicate subscription!
  const host = new FakeElement("div");
  const view = mod.mountPullCommitsView(host, { number: 77, headSha, mb });
  await view.settled();
  assert.equal(requests.length, 1, "mountPullCommitsView must consume pullCommitsCache with 0 fetches");
  assert.equal(view.state().state, "current");
  assert.equal(subs.size, 1, "savedGitHubData binding must stay WeakSet-deduped at 1");

  // 3. Explicit reload() evicts cache and fetches fresh.
  await view.reload();
  assert.equal(requests.length, 2, "explicit reload() must bypass and refresh cache");

  // 4. Disposing view preserves persistent savedGitHubData binding so later resets still evict cache!
  view.dispose();
  assert.equal(subs.size, 1, "persistent savedGitHubData binding must survive view.dispose()");
  savedGitHubData.reset();

  const host2 = new FakeElement("div");
  const view2 = mod.mountPullCommitsView(host2, { number: 77, headSha, mb });
  await view2.settled();
  assert.equal(requests.length, 3, "after post-dispose savedGitHubData reset, mount must fetch fresh");
  view2.dispose();
  assert.equal(subs.size, 1);

  // 5. Freshness TTL expiry: entries older than PULL_COMMITS_CACHE_FRESH_MS revalidate via fetchCommits().
  const realNow = Date.now;
  try {
    Date.now = () => realNow() + mod.PULL_COMMITS_CACHE_FRESH_MS + 1000;
    const host3 = new FakeElement("div");
    const view3 = mod.mountPullCommitsView(host3, { number: 77, headSha, mb });
    await view3.settled();
    assert.equal(requests.length, 4, "expired commits cache entry must trigger fetchCommits()");
    view3.dispose();
  } finally {
    Date.now = realNow;
  }

  // 6. Per-SDK scoped inflightCommitsPrefetch: two independent SDKs do not share in-flight prefetches.
  const mbOther = { ...mb, savedGitHubData: { subscribe: () => () => {} } };
  let releaseFirst = null;
  let concurrentFetches = 0;
  const origFetch = globalThis.fetch;
  globalThis.fetch = async (url) => {
    concurrentFetches += 1;
    const p = new Promise((resolve) => {
      if (releaseFirst === null) {
        releaseFirst = resolve;
      } else {
        resolve(undefined);
      }
    });
    await p;
    return origFetch(url);
  };
  const p1 = mod.prefetchPullCommits(88, headSha, undefined, mb);
  const p2 = mod.prefetchPullCommits(88, headSha, undefined, mbOther);
  assert.equal(concurrentFetches, 2, "inflightCommitsPrefetch must be scoped per SDK instance");
  releaseFirst?.(undefined);
  await Promise.all([p1, p2]);
  globalThis.fetch = origFetch;

  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
"""
    result = subprocess.run(
        [require_node(), "-e", script],
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"
