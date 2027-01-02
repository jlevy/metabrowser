// Browserless DOM session for the PR Commits tab (`builtin_plugins/github/pull-commits-view.js`):
// day-grouped `/pull/<n>/commits` list view, body/trailer disclosure, head check summary pill,
// `/pull/<n>/commits/<sha>` single-commit detail view with `Prev`/`Next` navigation, prefix SHA
// resolution, diff-plugin mounting against `/api/plugin/github/pull-commit-comparison`, absent
// auto-refresh, and clean disposal.
//
// The part `unanswered` tells what the view does when a request of its own brings no answer,
// against a recorded server on a recorded clock, which is the view's timers and each
// request's deadline. Every scene prints the requests since the one before, each at the
// second it was sent or given up, counted from the story's start, or, for a long wait, when
// each was sent; then what the view shows.
//
// Pinned by tests/golden/cli-ui-github-pull-commits.tryscript.md, one console block a part,
// and held to its invariants by tests/test_github_pull_commits_session.py.
//
//   node tests/dom/github-pull-commits-session.js
//   node tests/dom/github-pull-commits-session.js unanswered

const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createClock, settleTurns: settle } = require("./github-refresh-recorded-server.js");
const { clockDeadlines } = require("./request-deadlines.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");
const { FAULTS, recordRequests, response, UNFINISHED } = require("./unanswered-requests.js");

const repoRoot = path.resolve(__dirname, "../..");
const githubDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/github");

const SHA_1 = "1111111222222233333334444444555555566666";
const SHA_2 = "2222222333333344444445555555666666677777";
const SHA_3 = "3333333444444455555556666666777777788888";
const PARENT_0 = "0000000111111122222223333333444444455555";

const SAMPLE_ENVELOPE = {
  source: "https://github.com/octo/demo",
  number: 7,
  state: "current",
  reason: null,
  commit_source: "local",
  head: SHA_3,
  base: PARENT_0,
  base_ref: "main",
  fetched_at: "2026-12-24T12:00:00Z",
  reader: null,
  complete: true,
  capped: false,
  truncated: false,
  total: 3,
  refreshing: false,
  last_refresh: { outcome: "succeeded", at: "2026-12-24T12:00:00Z" },
  comparison_available: true,
  head_checks: { total: 10, passed: 9, failed: 0, pending: 1, state: "pending" },
  commits: [
    {
      sha: SHA_1,
      short_sha: "1111111",
      subject: "feat: scaffold `pull_commits` reader",
      body: "Reads local base..head via git log.",
      body_truncated: false,
      trailers: [{ key: "Signed-off-by", value: "Alice <alice@example.test>" }],
      author_name: "Alice",
      author_login: "alice",
      author_avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
      author_is_bot: false,
      committer_name: "Alice",
      committer_login: "alice",
      authored_at: "2026-12-23T14:00:00Z",
      committed_at: "2026-12-23T14:00:00Z",
      parents: [PARENT_0],
      additions: 120,
      deletions: 4,
      changed_files: 3,
      verified: true,
      href: `/pull/7/commits/${SHA_1}`,
      html_url: `https://github.com/octo/demo/pull/7/commits/${SHA_1}`,
    },
    {
      sha: SHA_2,
      short_sha: "2222222",
      subject: "fix: tighten commit range admission",
      body: "",
      body_truncated: false,
      trailers: [],
      author_name: "Bot",
      author_login: "ci-bot[bot]",
      author_avatar_url: null,
      author_is_bot: true,
      committer_name: "Bot",
      committer_login: "ci-bot[bot]",
      authored_at: "2026-12-23T16:30:00Z",
      committed_at: "2026-12-23T16:30:00Z",
      parents: [SHA_1],
      additions: 18,
      deletions: 2,
      changed_files: 1,
      verified: false,
      href: `/pull/7/commits/${SHA_2}`,
      html_url: `https://github.com/octo/demo/pull/7/commits/${SHA_2}`,
    },
    {
      sha: SHA_3,
      short_sha: "3333333",
      subject: "docs: add Commits tab shortcut",
      body: "",
      body_truncated: false,
      trailers: [],
      author_name: "Bob",
      author_login: "bob",
      author_avatar_url: "https://avatars.githubusercontent.com/u/2?s=40",
      author_is_bot: false,
      committer_name: "Bob",
      committer_login: "bob",
      authored_at: "2026-12-24T09:15:00Z",
      committed_at: "2026-12-24T09:15:00Z",
      parents: [SHA_2],
      additions: 12,
      deletions: 0,
      changed_files: 2,
      verified: true,
      href: `/pull/7/commits/${SHA_3}`,
      html_url: `https://github.com/octo/demo/pull/7/commits/${SHA_3}`,
    },
  ],
};

class FakeNode {
  constructor(tag) {
    this.tag = tag;
    this.attributes = new Map();
    this.children = [];
    this.listeners = new Map();
    this.parentNode = null;
    this.hidden = false;
  }
  get firstChild() {
    return this.children[0] ?? null;
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
    if (name === "hidden") {
      this.hidden = true;
    }
  }
  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  get className() {
    return this.attributes.get("class") ?? "";
  }
  set className(value) {
    this.attributes.set("class", value);
  }
  append(...items) {
    for (const item of items) {
      if (item === null || item === undefined) {
        continue;
      }
      if (typeof item === "string") {
        this.children.push(item);
      } else {
        item.parentNode = this;
        this.children.push(item);
      }
    }
  }
  replaceChildren(...items) {
    this.children = [];
    this.append(...items);
  }
  addEventListener(type, fn) {
    const list = this.listeners.get(type) ?? [];
    list.push(fn);
    this.listeners.set(type, list);
  }
  click() {
    for (const fn of this.listeners.get("click") ?? []) {
      fn({ button: 0, preventDefault() {} });
    }
  }
  cloneNode() {
    const copy = new FakeNode(this.tag);
    for (const [k, v] of this.attributes) {
      copy.attributes.set(k, v);
    }
    copy.children = this.children.map((c) => (typeof c === "string" ? c : c.cloneNode()));
    return copy;
  }
  get textContent() {
    return this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join("");
  }
  set textContent(value) {
    this.children = [String(value)];
  }
  findAll(pred, out = []) {
    if (pred(this)) {
      out.push(this);
    }
    for (const child of this.children) {
      if (typeof child !== "string") {
        child.findAll(pred, out);
      }
    }
    return out;
  }
}

function makeFakeDom() {
  globalThis.MouseEvent = class MouseEvent {};
  let parseCount = 0;
  const docListeners = new Map();
  globalThis.DOMParser = class DOMParser {
    parseFromString(markup) {
      const svg = new FakeNode("svg");
      svg.setAttribute("data-markup-len", String(markup.length));
      const match = /data-glyph="([^"]+)"/.exec(markup);
      if (match) {
        parseCount += 1;
        svg.setAttribute("data-glyph", match[1]);
      }
      return {
        body: {
          firstElementChild: svg,
          querySelector: () => svg,
        },
      };
    }
  };
  globalThis.document = {
    hidden: false,
    createElement: (tag) => new FakeNode(tag),
    importNode: (node) => node.cloneNode(),
    querySelector: () => null,
    addEventListener(type, fn, opts) {
      const list = docListeners.get(type) ?? [];
      list.push(fn);
      docListeners.set(type, list);
      opts?.signal?.addEventListener(
        "abort",
        () => {
          const cur = docListeners.get(type) ?? [];
          docListeners.set(
            type,
            cur.filter((f) => f !== fn),
          );
        },
        { once: true },
      );
    },
    /** The page goes behind another tab of the browser, or comes back. */
    hide(hidden) {
      this.hidden = hidden;
      for (const fn of [...(docListeners.get("visibilitychange") ?? [])]) {
        fn();
      }
    },
    dispatchKeydown(key) {
      let prevented = false;
      const event = {
        key,
        target: null,
        get defaultPrevented() {
          return prevented;
        },
        preventDefault() {
          prevented = true;
        },
      };
      for (const fn of [...(docListeners.get("keydown") ?? [])]) {
        fn(event);
      }
      return prevented;
    },
  };
  return { getParseCount: () => parseCount };
}

function makeSdk(diffEvents, mountedComparisons = []) {
  return {
    errors: window.metabrowser.errors,
    icons: { copy: "<svg></svg>" },
    pulseGlyph: (name) => `<svg data-glyph="${name}"></svg>`,
    shortCommit: (sha) => String(sha).slice(0, 7),
    formatInteger: (n) => Number(n).toLocaleString("en-US"),
    formatFileCount: (n) => `${n} ${n === 1 ? "file" : "files"}`,
    titleNodes: (text) => [String(text)],
    actorIdentity: (name, opts = {}) => {
      const wrap = new FakeNode("span");
      wrap.setAttribute("class", `actor-identity ${opts.className ?? ""}`.trim());
      wrap.setAttribute("data-avatar", opts.avatar ?? "placeholder");
      wrap.append(name);
      return wrap;
    },
    ageLabel: (_epoch, opts = {}) => {
      const el = new FakeNode("span");
      el.setAttribute("class", opts.className ?? "age");
      el.append("1d ago");
      return el;
    },
    formatTimestamp: (epoch) => `epoch:${epoch}`,
    createLoadingProgress: (_kind, label) => {
      const el = new FakeNode("div");
      el.setAttribute("class", "loading-progress");
      el.append(label);
      return el;
    },
    ensureKindAssets: async (kind) => {
      diffEvents.push(`assets:${kind}`);
    },
    getRegisteredView: (kind, id) => {
      if (kind !== "diff" || id !== "diff") {
        return null;
      }
      return {
        render: async (host, opts) => {
          mountedComparisons.push(opts.comparison);
          diffEvents.push(`mount:${opts.comparison.route}`);
          const rendered = new FakeNode("div");
          rendered.setAttribute("class", "fake-diff");
          rendered.append(`diff:${opts.comparison.right.slice(0, 7)}`);
          host.replaceChildren(rendered);
          return {
            dispose: () => {
              diffEvents.push(`dispose:${opts.comparison.right.slice(0, 7)}`);
            },
          };
        },
      };
    },
  };
}

async function view() {
  const domStats = makeFakeDom();
  globalThis.window = createSdkSandbox();
  const mod = await import(pathToFileURL(path.join(githubDir, "pull-commits-view.js")).href);

  // 1. Pure day grouping, detail-mode skip, failure mapping, and prefix resolution.
  const days = mod.groupCommitsByDay(SAMPLE_ENVELOPE.commits, {
    locale: "en-US",
    timeZone: "UTC",
  });
  assert.equal(days.length, 2);
  assert.equal(days[0].dayLabel, "Dec 23, 2026");
  assert.equal(days[0].commits.length, 2);
  assert.equal(days[1].dayLabel, "Dec 24, 2026");
  assert.equal(days[1].commits.length, 1);

  // In single-commit detail mode, day grouping is skipped (`days` is empty).
  const detailDesc = mod.describePullCommitsView(SAMPLE_ENVELOPE, SHA_2, {
    locale: "en-US",
    timeZone: "UTC",
  });
  assert.equal(detailDesc.mode, "detail");
  assert.deepEqual(detailDesc.days, []);

  // Actionable failure mapping for rate_limited / gh_too_old / not_logged_in.
  const rateLimitedDesc = mod.describePullCommitsView(
    {
      ...SAMPLE_ENVELOPE,
      state: "absent",
      commits: [],
      total: 0,
      last_refresh: { outcome: "rate_limited", at: "2026-12-24T12:00:00Z" },
    },
    "",
  );
  assert.match(rateLimitedDesc.noticeText ?? "", /rate limit/i);
  assert.equal(rateLimitedDesc.canRetry, true);

  const tooOldDesc = mod.describePullCommitsView(
    {
      ...SAMPLE_ENVELOPE,
      state: "absent",
      commits: [],
      total: 0,
      last_refresh: { outcome: "gh_too_old", at: "2026-12-24T12:00:00Z" },
    },
    "",
  );
  assert.match(tooOldDesc.noticeText ?? "", /Update.*GitHub CLI/i);
  assert.equal(tooOldDesc.canRetry, true);

  // Commit-scoped rendered_route / image_route helper rewrites left & right cleanly.
  assert.equal(
    mod.commitScopedRoute(
      `/api/plugin/github/pull-rendered-diff?number=7&left=${PARENT_0}&right=${SHA_3}&store=abcd`,
      SHA_1,
      SHA_2,
    ),
    `/api/plugin/github/pull-rendered-diff?number=7&left=${SHA_1}&right=${SHA_2}&store=abcd`,
  );

  const prefixMatch = mod.findCommitInList(SAMPLE_ENVELOPE.commits, "2222222");
  assert.equal(prefixMatch?.commit.sha, SHA_2);
  assert.equal(prefixMatch?.index, 1);

  // 2. Mount list view, toggle commit body disclosure, navigate into detail, Prev/Next, back, dispose.
  const requests = [];
  const diffEvents = [];
  const mountedComparisons = [];
  const routeNav = [];
  let servedEnvelope = SAMPLE_ENVELOPE;
  globalThis.fetch = async (url, init = {}) => {
    requests.push(`${init.method ?? "GET"} ${url}`);
    return {
      status: 200,
      ok: true,
      headers: { get: () => '"etag-v1"' },
      json: async () => servedEnvelope,
    };
  };

  const host = new FakeNode("div");
  const view = mod.mountPullCommitsView(host, {
    number: 7,
    mb: makeSdk(diffEvents, mountedComparisons),
    locale: "en-US",
    timeZone: "UTC",
    onOpenCommit: (sha) => routeNav.push(`commit:${sha.slice(0, 7)}`),
    onBackToList: () => routeNav.push("list"),
    onOpenAllChanges: () => routeNav.push("files"),
    getPullRoutes: () => ({
      image_route: `/api/plugin/github/pull-image?number=7&left=${PARENT_0}&right=${SHA_3}&store=deadbeef`,
      rendered_route: `/api/plugin/github/pull-rendered-diff?number=7&left=${PARENT_0}&right=${SHA_3}&store=deadbeef`,
    }),
  });
  await view.settled();
  await settle();

  const dayHeadings = host
    .findAll((n) => n.className.includes("github-commits-day-head"))
    .map((n) => n.textContent);
  const rows = host.findAll((n) => n.className === "github-commit-row");
  assert.equal(rows.length, 3);

  // SVG icons are parsed once per distinct markup (not once per day group).
  const initialParses = domStats.getParseCount();
  assert.ok(initialParses <= 2, `expected cached SVG parses, got ${initialParses}`);

  // Per-commit +/- stats sit inside `.change-line-stats` so shell status ink applies.
  const lineStatWraps = host.findAll((n) => n.className === "change-line-stats");
  assert.equal(lineStatWraps.length, 3);
  assert.ok(
    lineStatWraps[0].children.some((c) => typeof c !== "string" && c.className === "diff-stat-add"),
  );
  assert.ok(
    lineStatWraps[0].children.some((c) => typeof c !== "string" && c.className === "diff-stat-del"),
  );

  // Toggle first commit's expandable body & trailers.
  const toggleBtn = host.findAll((n) => n.className.includes("github-commit-body-toggle"))[0];
  const detailsBox = host.findAll((n) => n.className === "github-commit-details")[0];
  assert.equal(detailsBox.hidden, true);
  toggleBtn.click();
  assert.equal(detailsBox.hidden, false);
  assert.equal(toggleBtn.getAttribute("aria-expanded"), "true");

  // Reconciling rows in place across refresh preserves DOM identity and expanded disclosure.
  const firstRowBeforeReload = rows[0];
  servedEnvelope = {
    ...SAMPLE_ENVELOPE,
    head_checks: { total: 10, passed: 10, failed: 0, pending: 0, state: "pass" },
  };
  await view.reload();
  await settle();
  const rowsAfterReload = host.findAll((n) => n.className === "github-commit-row");
  assert.equal(rowsAfterReload[0], firstRowBeforeReload);
  assert.equal(detailsBox.hidden, false);

  // Verify all 4 backend head_checks states ("pass", "fail", "pending", "neutral").
  const observedCheckStates = [];
  for (const state of ["pass", "fail", "pending", "neutral"]) {
    servedEnvelope = {
      ...SAMPLE_ENVELOPE,
      head_checks: {
        total: 10,
        passed: 9,
        failed: state === "fail" ? 1 : 0,
        pending: state === "pending" ? 1 : 0,
        state,
      },
    };
    await view.reload();
    await settle();
    const pill = host.findAll((n) => n.className.includes("github-commit-checks-pill"))[0];
    const glyphNode = pill.findAll((n) => n.tag === "svg")[0] ?? null;
    observedCheckStates.push([
      state,
      pill.className,
      glyphNode?.getAttribute("data-glyph") ?? null,
    ]);
  }
  assert.deepEqual(observedCheckStates, [
    ["pass", "github-commit-checks-pill github-commit-checks-pass", "circleCheck"],
    ["fail", "github-commit-checks-pill github-commit-checks-fail", "circleX"],
    ["pending", "github-commit-checks-pill github-commit-checks-pending", "clock"],
    ["neutral", "github-commit-checks-pill github-commit-checks-neutral", null],
  ]);

  // Restore original envelope.
  servedEnvelope = SAMPLE_ENVELOPE;
  await view.reload();
  await settle();
  const initialRequests = [requests[0]];

  // Head checks pill appears on the head commit row.
  const checksPills = host
    .findAll((n) => n.className.includes("github-commit-checks-pill"))
    .map((n) => n.textContent);
  assert.deepEqual(checksPills, ["9/10"]);

  // Navigate to commit 2 via prefix SHA -> mounts diff plugin with commit-scoped routes.
  view.showCommit("2222222");
  await settle();
  const detail2 = view.state();
  assert.equal(detail2.mode, "detail");
  assert.equal(detail2.selectedIndex, 1);
  assert.equal(detail2.prevSha, SHA_1);
  assert.equal(detail2.nextSha, SHA_3);
  assert.equal(
    mountedComparisons[0].rendered_route,
    `/api/plugin/github/pull-rendered-diff?number=7&left=${SHA_1}&right=${SHA_2}&store=deadbeef`,
  );
  assert.equal(
    mountedComparisons[0].image_route,
    `/api/plugin/github/pull-image?number=7&left=${SHA_1}&right=${SHA_2}&store=deadbeef`,
  );

  // While keepDiff preserves the mounted diff, an envelope update refreshes the detail nav header.
  const diffCountBeforeUpdate = diffEvents.length;
  servedEnvelope = {
    ...SAMPLE_ENVELOPE,
    commits: SAMPLE_ENVELOPE.commits.slice(0, 2),
    total: 2,
  };
  await view.reload();
  await settle();
  assert.equal(diffEvents.length, diffCountBeforeUpdate);
  const updatedCounter = host.findAll((n) => n.className === "github-commit-detail-counter")[0];
  assert.equal(updatedCounter.textContent, "Commit 2 of 2");
  servedEnvelope = SAMPLE_ENVELOPE;
  await view.reload();
  await settle();
  assert.equal(diffEvents.length, diffCountBeforeUpdate);
  const restoredCounter = host.findAll((n) => n.className === "github-commit-detail-counter")[0];
  assert.equal(restoredCounter.textContent, "Commit 2 of 3");

  // Click Next -> disposes commit 2's diff and mounts commit 3's diff.
  const navBtns = host.findAll((n) => n.className.includes("github-commit-nav-btn"));
  navBtns[1].click();
  await settle();
  const detail3 = view.state();
  assert.equal(detail3.selectedIndex, 2);
  assert.equal(detail3.nextSha, null);

  // Press Escape -> returns to list cleanly (and disposes commit 3's diff).
  assert.equal(globalThis.document.dispatchKeydown("Escape"), true);
  await settle();
  assert.equal(view.state().mode, "list");

  // 3. Absent list triggers automatic POST pull-commits-refresh, and non-OK 429 POST surfaces notice.
  const absentRequests = [];
  globalThis.fetch = async (url, init = {}) => {
    absentRequests.push(`${init.method ?? "GET"} ${url}`);
    if ((init.method ?? "GET") === "POST") {
      return {
        status: 202,
        ok: true,
        headers: { get: () => null },
        json: async () => ({
          refresh: "started",
          commits: {
            ...SAMPLE_ENVELOPE,
            state: "pending",
            refreshing: true,
            commits: [],
            total: 0,
          },
        }),
      };
    }
    return {
      status: 200,
      ok: true,
      headers: { get: () => null },
      json: async () => ({
        ...SAMPLE_ENVELOPE,
        state: "absent",
        reason: "not_cached",
        commits: [],
        total: 0,
      }),
    };
  };
  const absentHost = new FakeNode("div");
  const absentView = mod.mountPullCommitsView(absentHost, {
    number: 99,
    mb: makeSdk([]),
    locale: "en-US",
    timeZone: "UTC",
  });
  await absentView.settled();
  await settle();

  // Verify 429 POST surfaces actionable status notice, and out-of-order slow GET is ignored.
  let resolveSlowGet = null;
  globalThis.fetch = async (_url, init = {}) => {
    if ((init.method ?? "GET") === "POST") {
      return { status: 429, ok: false, headers: { get: () => null }, json: async () => ({}) };
    }
    return new Promise((resolve) => {
      resolveSlowGet = () =>
        resolve({
          status: 200,
          ok: true,
          headers: { get: () => '"old-etag"' },
          json: async () => ({
            ...SAMPLE_ENVELOPE,
            state: "stale",
            total: 1,
            commits: [SAMPLE_ENVELOPE.commits[0]],
          }),
        });
    });
  };
  const slowGetPromise = absentView.reload();
  await absentView.refresh(true);
  resolveSlowGet?.();
  await slowGetPromise;
  await settle();
  const notices = absentHost.findAll((n) => n.className.includes("github-pull-notice"));
  assert.ok(notices.some((n) => n.textContent.includes("Too many requests")));

  // Verify no-local-history "View all changes" link inside warning notice keeps its click handler.
  let allChangesClicks = 0;
  globalThis.fetch = async () => ({
    status: 200,
    ok: true,
    headers: { get: () => null },
    json: async () => ({ ...SAMPLE_ENVELOPE, comparison_available: false }),
  });
  const restOnlyHost = new FakeNode("div");
  const restOnlyView = mod.mountPullCommitsView(restOnlyHost, {
    number: 7,
    mb: makeSdk([]),
    initialCommitSha: SHA_1,
    onOpenAllChanges: () => {
      allChangesClicks += 1;
    },
  });
  await restOnlyView.settled();
  await settle();
  const allChangesLinks = restOnlyHost.findAll((n) =>
    n.className.includes("github-commit-all-changes-link"),
  );
  assert.equal(allChangesLinks.length, 2);
  allChangesLinks[1].click();
  assert.equal(allChangesClicks, 1);

  restOnlyView.dispose();
  absentView.dispose();
  view.dispose();

  const summary = {
    dayHeadings,
    rowCount: rows.length,
    checksPills,
    requests: initialRequests,
    routeNav,
    diffEvents,
    detail2: {
      index: detail2.selectedIndex,
      prev: detail2.prevSha?.slice(0, 7),
      next: detail2.nextSha?.slice(0, 7),
    },
    detail3: {
      index: detail3.selectedIndex,
      prev: detail3.prevSha?.slice(0, 7),
      next: detail3.nextSha,
    },
    absentRequests,
  };
  return summary;
}

/** Past an answer that comes at once. */
const ANSWERED_S = 1;
/** Past the deadline of a request never answered (`COMMITS_RESPONSE_TIMEOUT_MS`). */
const GIVEN_UP_S = 61;
/** Past the longest a view waits to read again (`UNANSWERED_READ_MAX_MS`). */
const NEXT_READ_S = 31;
const MINUTES = 60;

/**
 * The recorded server, as `pull_commits_route.py` answers: a list that is not saved is
 * `absent`, or `pending` while the job that will save it runs, for `jobS` seconds. An ask by
 * itself for a list that is current starts none.
 */
function createServer({ clock, bounded }) {
  const server = Object.assign(recordRequests({ clock, bounded }), {
    /** @type {"absent" | "stale" | "current"} */
    saved: "absent",
    jobS: 2,
  });
  let running = false;

  const envelope = () => ({
    ...SAMPLE_ENVELOPE,
    ...(server.saved === "absent"
      ? { state: running ? "pending" : "absent", reason: running ? null : "not_cached" }
      : { state: server.saved }),
    ...(server.saved === "absent" ? { commits: [], total: 0, head_checks: null } : {}),
    refreshing: running,
    last_refresh: null,
  });

  async function fetch(url, init = {}) {
    const { method, signal } = init;
    const asReader = method === "POST" && JSON.parse(String(init.body)).retry === true;
    const what = method === "GET" ? "read" : asReader ? "ask, as the reader" : "ask by itself";
    const none = server.unanswered({ method }, what, signal);
    if (none !== null) {
      return none;
    }
    assert.match(String(url), method === "GET" ? /pull-commits\?number=7$/ : /commits-refresh$/);
    if (method === "POST") {
      const joined = running;
      if (!joined && (asReader || server.saved !== "current")) {
        running = true;
        clock.after(server.jobS * 1000, () => {
          running = false;
          server.saved = "current";
        });
      }
      const refresh = joined ? "joined" : running ? "started" : "not_due";
      server.sent(what, signal, refresh);
      return response(running ? 202 : 200, { refresh, commits: envelope() });
    }
    const answer = envelope();
    const etag = JSON.stringify([answer.state, answer.refreshing]);
    const same = init.headers["if-none-match"] === etag;
    server.sent(what, signal, same ? "304" : answer.state);
    return same ? response(304, null, { etag }) : response(200, answer, { etag });
  }

  return Object.assign(server, { fetch });
}

/** What the view asks for and says when a request of its own brings no answer. */
async function unanswered() {
  makeFakeDom();
  const clock = createClock({ settled: settle });
  const deadlines = clockDeadlines(clock);
  globalThis.window = createSdkSandbox({
    AbortSignal: deadlines.signals,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
  });
  const mod = await import(pathToFileURL(path.join(githubDir, "pull-commits-view.js")).href);

  /** Open the tab, or *sha*'s page, over a server that *prepare* makes what a story needs. */
  async function open(prepare, sha = "") {
    const server = createServer({ clock, bounded: deadlines.bounds });
    prepare(server);
    globalThis.fetch = server.fetch;
    const host = new FakeNode("div");
    const mounted = mod.mountPullCommitsView(host, {
      number: 7,
      mb: makeSdk([]),
      initialCommitSha: sha,
      locale: "en-US",
      timeZone: "UTC",
    });
    await settle();
    const all = (name) => host.findAll((n) => n.className.split(" ").includes(name));
    const button = () => all("github-pull-notice")[0]?.findAll((n) => n.tag === "button")[0];
    const shows = () => {
      const label = button()?.textContent;
      return {
        progress: all("loading-progress")[0]?.textContent,
        says: all("github-pull-notice")[0]
          ?.textContent.replace(label ?? "", "")
          .trim(),
        button: label,
        rows: all("github-commit-row").length || undefined,
        commit: all("github-commit-detail-title")[0]?.textContent,
      };
    };
    return {
      server,
      /** What the view shows now, and each request since the story last looked. */
      look: () => ({ asked: server.log.splice(0).map(({ line }) => line), ...shows() }),
      /** The same of a long wait: the second each read and each ask was sent. */
      sum() {
        const sent = server.log.splice(0).filter(({ line }) => !line.includes("given up"));
        const at = (kind) =>
          sent
            .filter(({ line }) => line.includes(` s ${kind}`))
            .map((entry) => entry.at)
            .join(" ");
        return { reads_at_s: at("read"), asks_at_s: at("ask"), ...shows() };
      },
      pass: (seconds) => clock.moveTo(clock.now() + seconds * 1000),
      async press() {
        button().click();
        await settle();
      },
      async hidePage(hidden) {
        document.hide(hidden);
        await settle();
      },
      close: () => mounted.dispose(),
    };
  }

  const ends = (fault) => (fault.startsWith("never") ? GIVEN_UP_S : ANSWERED_S);
  const ofEach = async (faults, story) => {
    const stories = [];
    for (const fault of faults) {
      stories.push({ fault, ...(await story(fault)) });
    }
    return stories;
  };

  return {
    "the first read brings no answer": await ofEach([...FAULTS, UNFINISHED], async (fault) => {
      const told = await open((server) => {
        server.saved = "current";
        server.fault = fault;
      });
      await told.pass(ends(fault));
      const opened = told.look();
      await told.pass(5 * MINUTES);
      const while_it_cannot = told.sum();
      told.server.fault = null;
      await told.pass(NEXT_READ_S + ends(fault));
      const at_last = told.sum();
      told.close();
      return { opened, while_it_cannot, at_last };
    }),
    "Retry is pressed after a read": await (async () => {
      const told = await open((server) => {
        server.saved = "current";
        server.fault = "never answered";
      });
      await told.pass(GIVEN_UP_S - 1);
      const failed = told.look();
      await told.press();
      const pressed = told.look();
      await told.pass(GIVEN_UP_S - 1);
      const waited_for = told.look();
      told.server.fault = null;
      await told.press();
      const answered = told.look();
      told.close();
      return { failed, pressed, waited_for, answered };
    })(),
    "a commit's page is opened": await (async () => {
      const told = await open((server) => {
        server.saved = "current";
        server.fault = "refused";
      }, SHA_2);
      const opened = told.look();
      told.server.fault = null;
      await told.press();
      const pressed = told.look();
      told.close();
      return { opened, pressed };
    })(),
    "the ask brings no answer": await ofEach([...FAULTS, UNFINISHED], async (fault) => {
      const told = await open((server) => {
        server.fault = fault;
        server.faulty = ({ method }) => method === "POST";
      });
      const asking = told.look();
      await told.pass(ends(fault));
      const failed = told.look();
      await told.pass(5 * MINUTES);
      const five_minutes = told.sum();
      told.server.fault = null;
      await told.press();
      await told.pass(told.server.jobS + ANSWERED_S);
      const pressed = told.look();
      told.close();
      return { asking, failed, five_minutes, pressed };
    }),
    "the ask for a newer list is refused": await (async () => {
      const told = await open((server) => {
        server.saved = "stale";
        server.fault = "refused";
        server.faulty = ({ method }) => method === "POST";
      });
      const failed = told.look();
      told.close();
      return { failed };
    })(),
    "the job's reads bring no answer": await ofEach([...FAULTS, UNFINISHED], async (fault) => {
      const told = await open(() => {});
      told.server.fault = fault;
      await told.pass(5 * MINUTES);
      const while_it_cannot = told.sum();
      told.server.fault = null;
      await told.pass(NEXT_READ_S + ends(fault));
      const at_last = told.sum();
      told.close();
      return { while_it_cannot, at_last };
    }),
    "a job runs for five minutes": await (async () => {
      const told = await open((server) => {
        server.jobS = 5 * MINUTES;
      });
      await told.pass(5 * MINUTES);
      const while_it_runs = told.sum();
      await told.pass(NEXT_READ_S);
      const at_last = told.sum();
      told.close();
      return { while_it_runs, at_last };
    })(),
    "the page is hidden while a job runs": await (async () => {
      const stories = [];
      for (const its_read of ["waits for its time", "is on its way"]) {
        const told = await open(() => {});
        if (its_read === "is on its way") {
          told.server.fault = "never answered";
          await told.pass(ANSWERED_S);
        }
        told.look();
        await told.hidePage(true);
        await told.hidePage(false);
        const shown_at_once = told.look();
        await told.hidePage(true);
        await told.pass(10 * MINUTES);
        const hidden = told.look();
        told.server.fault = null;
        await told.hidePage(false);
        const shown = told.look();
        told.close();
        stories.push({ its_read, shown_at_once, hidden, shown });
      }
      return stories;
    })(),
    "nothing is awaited": await (async () => {
      const told = await open((server) => {
        server.saved = "current";
      });
      const opened = told.look();
      await told.pass(10 * MINUTES);
      const ten_minutes = told.look();
      told.close();
      return { opened, ten_minutes };
    })(),
  };
}

const PARTS = { view, unanswered };

async function main() {
  const tell = PARTS[process.argv[2] ?? "view"];
  if (tell === undefined) {
    throw new Error(`no such part: ${process.argv[2]}`);
  }
  process.stdout.write(`${JSON.stringify(await tell(), null, 2)}\n`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
