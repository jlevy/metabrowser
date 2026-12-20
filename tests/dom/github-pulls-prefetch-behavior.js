const { withOperationalRequests } = require("./operational-requests-fixture.js");
// Background freshness in the browser: what the Pulls panel asks to prefetch and when, and what
// the pull-request page asks of the catalog, says of a record the catalog checked, and shows
// when the head moved. Both controllers load whole from the production modules; the clock,
// visibility, the network, and timers are injected, and every request is answered at once.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const root = path.resolve(__dirname, "../..");
const PREFETCH = "/api/plugin/github/pulls-prefetch";
const CATALOG = "/api/plugin/github/pulls-refresh";
const settle = async () => {
  for (let turn = 0; turn < 20; turn += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};

/** A Pulls list over pull requests 120 down to 101, as the route answers it. */
function listEnvelope(state, route) {
  const params = new URL(route, "http://localhost").searchParams;
  return {
    state: state.listState,
    reason: null,
    source: "https://github.com/octo/demo",
    list: params.get("state") ?? "open",
    fetched_at: state.fetchedAt,
    count_at: state.fetchedAt,
    reader: "gh:octo-reader",
    fresh_for_s: 60,
    refreshing: state.refreshing,
    last_refresh: state.lastRefresh,
    fetched: 20,
    total: 20,
    repository_total: 20,
    catalog_fetched: 20,
    generation: "epoch:1",
    complete: true,
    truncated: false,
    limit: 100,
    next_after: null,
    rows: Array.from({ length: 20 }, (_, index) => ({
      type: "pull-request",
      id: String(120 - index),
      href: `/pull/${120 - index}`,
      number: 120 - index,
      title: `PR ${120 - index}`,
      state: "open",
      actor: {
        name: "octo",
        login: "octo",
        avatar_url: null,
        is_bot: false,
        contributor_id: "gh:octo",
      },
      created_at: "2026-09-17T11:00:00Z",
      updated_at: "2026-09-17T11:00:00Z",
      closed_at: null,
      merged_at: null,
      base: { ref: "topic", sha: null, repository: null },
      head: { ref: `work-${120 - index}`, sha: "0".repeat(40), repository: "octo/demo" },
      labels: [],
    })),
  };
}

function panelRig(panel, { current = null } = {}) {
  const state = {
    now: Date.parse("2026-09-17T12:00:30Z"),
    visible: true,
    online: true,
    listState: "current",
    refreshing: false,
    fetchedAt: "2026-09-17T12:00:00Z",
    lastRefresh: {
      outcome: "succeeded",
      message: null,
      reset_at: null,
      at: "2026-09-17T12:00:00Z",
    },
  };
  const prefetches = [];
  // While `state.holdPrefetch` is set, a prefetch POST waits here until `release()`.
  const held = [];
  const opened = [];
  const openRoutes = [];
  const timers = new Map();
  let model = null;
  // What the lane reports when the panel follows it: the item running, and the queue.
  state.report = { running: null, queued: [] };
  const controller = panel.createPullsController(
    {
      async request(method, route, options) {
        if (route === PREFETCH && method === "GET") {
          return { status: 200, etag: null, body: state.report };
        }
        if (route === PREFETCH) {
          prefetches.push(options.body);
          const answer = { status: 202, etag: null, body: { prefetch: "started", queued: 1 } };
          if (state.holdPrefetch) {
            return new Promise((resolve) => held.push(() => resolve(answer)));
          }
          return answer;
        }
        if (method === "POST") {
          return { status: 200, etag: null, body: { pulls: listEnvelope(state, route) } };
        }
        if (route.startsWith("/api/plugin/github/pull?")) {
          return { status: 404, etag: null, body: null };
        }
        return { status: 200, etag: null, body: listEnvelope(state, route) };
      },
      schedule(callback, delayMs) {
        const id = Symbol();
        timers.set(id, { callback, delayMs });
        return id;
      },
      cancel: (id) => timers.delete(id),
      now: () => state.now,
      isVisible: () => state.visible,
      isOnline: () => state.online,
      formatTime: (at) => at,
      formatCount: (count) => count.toLocaleString("en-US"),
      render(painted) {
        model = painted;
      },
      markCurrent() {},
      markAnchor() {},
      reveal() {},
      open(route) {
        opened.push(route.number);
        openRoutes.push(route);
        // Opening a pull request replaces the address, which ends a landing.
        state.landing = false;
      },
      // Whether the address is a switch's landing on the list (main-tabs.js, openMainTab).
      landing: () => state.landing === true,
      filterChanged() {},
    },
    { filter: "open", current },
  );
  return {
    state,
    prefetches,
    opened,
    openRoutes,
    controller,
    model: () => model,
    async release() {
      for (const answer of held.splice(0)) {
        answer();
      }
      await settle();
    },
    async fire(delayMs) {
      const entries = [...timers.entries()].filter(([, timer]) => timer.delayMs === delayMs);
      for (const [id, timer] of entries) {
        timers.delete(id);
        timer.callback();
      }
      await settle();
    },
  };
}

/** A pull envelope the catalog vouched for, from the recorded page answers. */
function vouched(recorded, { checkedAt, fetchedAt }) {
  const envelope = structuredClone(recorded.current.body);
  delete envelope.refresh_timing;
  envelope.state = "current";
  envelope.refreshing = false;
  envelope.fetched_at = fetchedAt;
  envelope.record.fetched_at = fetchedAt;
  envelope.verified_at = checkedAt;
  envelope.verified_by = "catalog";
  envelope.head_moved = false;
  envelope.checks_pending = false;
  envelope.last_refresh = { outcome: "succeeded", message: null, reset_at: null, at: fetchedAt };
  return envelope;
}

function pageRig(page, envelope) {
  const state = { now: Date.parse("2026-09-17T12:00:10Z"), visible: true, online: true };
  const calls = [];
  const timers = new Map();
  let model = null;
  /** What the next GET answers: 200 with an envelope, or a 304, and the header it carries. */
  let next = { status: 200, verified: null, body: envelope };
  const controller = page.createPullController(
    {
      async request(method, route, options) {
        calls.push({ method, route, body: options.body });
        if (method === "POST" && route === CATALOG) {
          return { status: 202, etag: null, body: { refresh: "started" } };
        }
        if (method === "POST") {
          return { status: 200, etag: null, body: { refresh: "not_due", pull: envelope } };
        }
        if (next.status === 304) {
          return { status: 304, etag: '"pull"', body: null, verified: next.verified };
        }
        return { status: 200, etag: '"pull"', body: next.body, verified: next.verified };
      },
      schedule(callback, delayMs) {
        const id = Symbol();
        timers.set(id, { callback, delayMs });
        return id;
      },
      cancel: (id) => timers.delete(id),
      now: () => state.now,
      isVisible: () => state.visible,
      isOnline: () => state.online,
      render(painted) {
        model = painted;
      },
      renderMarkdown() {},
      reload() {},
      navigate() {},
    },
    { number: envelope.number, tab: "" },
  );
  return {
    state,
    calls,
    controller,
    model: () => model,
    answer(status, verified = null, body = envelope) {
      next = { status, verified, body };
    },
    /** The delays of the timers set, in order. */
    delays() {
      return [...timers.values()].map((timer) => timer.delayMs).sort((a, b) => a - b);
    },
    async fire(delayMs) {
      const entries = [...timers.entries()].filter(([, timer]) => timer.delayMs === delayMs);
      for (const [id, timer] of entries) {
        timers.delete(id);
        timer.callback();
      }
      await settle();
    },
    take() {
      return calls.splice(0).map((call) => `${call.method} ${call.route}`);
    },
  };
}

(async () => {
  const panel = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pulls-panel.js")).href
  ).then(withOperationalRequests);
  const pageModule = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pull-page.js")).href
  ).then(withOperationalRequests);
  const recorded = JSON.parse(
    fs.readFileSync(path.join(root, "tests/fixtures/github-pull-page-responses.json"), "utf8"),
  );
  const facts = {};

  // ── The Pulls panel ─────────────────────────────────────────

  // A scan the server finished: one prefetch of the top rows and what it found changed.
  const shown = panelRig(panel, { current: 118 });
  await shown.controller.start({ shown: true });
  await settle();
  assert.equal(shown.prefetches.length, 1, "a finished scan asks for one prefetch");
  facts.afterScan = shown.prefetches[0];
  assert.equal(shown.prefetches[0].changed, true);
  assert(!shown.prefetches[0].records.includes(118), "the open row's record is the page's own");
  await shown.controller.onVisibilityChange();
  await settle();
  facts.sameScanAsksOnce = shown.prefetches.length === 1;
  assert(facts.sameScanAsksOnce, "the same scan is not prefetched again");
  shown.state.fetchedAt = "2026-09-17T12:01:05Z";
  shown.state.now = Date.parse("2026-09-17T12:01:06Z");
  await shown.controller.onVisibilityChange();
  await settle();
  facts.nextScanAsksAgain = shown.prefetches.length === 2;
  assert(facts.nextScanAsksAgain, "the next scan is prefetched");

  // The reader lands on a row: its neighbours, the top rows, and its own files.
  shown.controller.activate(110);
  await settle();
  facts.afterLanding = shown.prefetches.at(-1);
  assert.deepEqual(shown.opened, [110]);
  assert.equal(facts.afterLanding.changed, false);
  assert.deepEqual(facts.afterLanding.files, [110, 111, 109]);

  // The panel follows the lane it started until the lane has nothing left, and the row
  // whose record it reads stays still: a read ahead nobody asked for runs without a word.
  const { PREFETCH_WATCH_MS } = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pulls-panel.js")).href
  ).then(withOperationalRequests);
  shown.state.report = {
    running: { kind: "record", number: 111 },
    queued: [{ kind: "record", number: 109 }],
  };
  await shown.fire(PREFETCH_WATCH_MS);
  facts.breathingWhileRead = shown.model().refreshingRows ?? [];
  // Offline, the panel stops following the lane.
  shown.state.online = false;
  shown.controller.onOffline();
  await settle();
  facts.breathingOffline = shown.model().refreshingRows ?? [];
  shown.state.online = true;
  shown.state.report = { running: null, queued: [] };
  await shown.fire(PREFETCH_WATCH_MS);
  facts.breathingAfter = shown.model().refreshingRows ?? [];
  assert.deepEqual(facts.breathingWhileRead, []);
  assert.deepEqual(facts.breathingOffline, []);
  assert.deepEqual(facts.breathingAfter, []);
  shown.controller.dispose();

  // A walk faster than the prefetch POST answers: each landing made while one is on its way
  // waits as the one pending ask, sent when it answers, from the row landed on last.
  const walk = panelRig(panel);
  await walk.controller.start({ shown: true });
  await settle();
  walk.prefetches.splice(0);
  walk.state.holdPrefetch = true;
  for (const number of [115, 114, 113]) {
    walk.controller.activate(number);
    await settle();
  }
  facts.walkAsksInFlight = walk.prefetches.length;
  walk.state.holdPrefetch = false;
  await walk.release();
  facts.walkFiles = walk.prefetches.map((ask) => ask.files);
  assert.equal(facts.walkAsksInFlight, 1, "one ask is on its way at a time");
  assert.deepEqual(facts.walkFiles, [
    [115, 116, 114],
    [113, 114, 112],
  ]);
  walk.controller.dispose();

  // A scan still running, a list whose refresh failed, a hidden panel, and offline.
  const quiet = {};
  for (const [name, change] of Object.entries({
    refreshing: (state) => {
      state.refreshing = true;
    },
    failed: (state) => {
      state.lastRefresh = {
        outcome: "network_error",
        message: "GitHub could not be reached",
        reset_at: null,
        at: "2026-09-17T12:00:00Z",
      };
    },
    hidden: (state) => {
      state.visible = false;
    },
    offline: (state) => {
      state.online = false;
    },
  })) {
    const rig = panelRig(panel);
    change(rig.state);
    await rig.controller.start({ shown: true });
    await settle();
    rig.controller.activate(115);
    await settle();
    quiet[name] = rig.prefetches.length;
    rig.controller.dispose();
  }
  facts.quiet = quiet;
  // A scan still running asks nothing of its own, but a reader's landing still does.
  assert.deepEqual(quiet, { refreshing: 1, failed: 0, hidden: 0, offline: 0 });

  // Read ahead of the tab while it is hidden: one files ask for the rows it draws first, in
  // its order, with no records, and the same ask is not sent again by the next poll. A
  // hidden panel not read ahead asks nothing.
  const ahead = panelRig(panel);
  await ahead.controller.start({ shown: false, refreshAhead: true });
  await settle();
  await ahead.controller.onVisibilityChange();
  await settle();
  facts.readAhead = ahead.prefetches;
  assert.equal(ahead.prefetches.length, 1, "read ahead, the tab's first rows are asked for once");
  assert.deepEqual(ahead.prefetches[0].records, []);
  assert.equal(ahead.prefetches[0].changed, false);
  assert.equal(ahead.prefetches[0].local, true, "a hidden tab spends no GitHub request");
  assert.deepEqual(
    ahead.prefetches[0].files,
    Array.from({ length: panel.PREFETCH_FILES }, (_, index) => 120 - index),
  );
  // The stacks index arrives while the tab is still hidden (pull-stacks.js, `readAhead`):
  // a stack of the newest row and the two at the list's end draws the three together at
  // its end, so the rows the tab draws first are others, asked for again in the new order.
  const { createStackIndex } = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pull-stacks.js")).href
  ).then(withOperationalRequests);
  ahead.controller.setStacks(
    createStackIndex({
      source: "https://github.com/octo/demo",
      reader: "gh:octo-reader",
      state: "current",
      reason: null,
      fetched_at: "2026-09-17T12:00:00Z",
      fresh_for_s: 300,
      refreshing: false,
      last_refresh: null,
      complete: true,
      stacks: [
        {
          number: 101,
          base_ref: "main",
          open: true,
          pulls: [101, 102, 120],
          titles: ["Base", "Middle", "Top"],
          authors: [null, null, null],
          avatars: [null, null, null],
        },
      ],
    }),
  );
  await settle();
  facts.readAheadRegrouped = ahead.prefetches.at(-1).files;
  // A switch to the tab lands on the first pull request it draws (`topPull`), which the
  // stack moved: #120 is drawn with its stack at the end, so #119 is first.
  facts.topPull = ahead.controller.topPull();
  assert.equal(facts.topPull, 119);
  assert.equal(ahead.prefetches.length, 2, "regrouped, the tab's first rows are asked again");
  assert.equal(ahead.prefetches[1].local, true);
  assert.deepEqual(
    ahead.prefetches[1].files,
    Array.from({ length: panel.PREFETCH_FILES }, (_, index) => 119 - index),
    "the newest row, drawn with its stack further down, gives way to the next",
  );
  ahead.controller.dispose();
  // A switch made before the list held a pull request landed on the list as a landing:
  // the first paint with a pull request lands on the top one, replacing the list's address,
  // once. A list shown without a landing opens nothing.
  const landing = panelRig(panel);
  landing.state.landing = true;
  await landing.controller.start({ shown: true });
  await settle();
  facts.landedOnTop = landing.openRoutes.map(({ number, tab, replace }) => ({
    number,
    tab,
    replace,
  }));
  assert.deepEqual(facts.landedOnTop, [{ number: 120, tab: "", replace: true }]);
  await landing.controller.refresh?.();
  await settle();
  assert.equal(landing.opened.length, 1, "the landing replaces the list's address once");
  landing.controller.dispose();
  const unlanded = panelRig(panel);
  await unlanded.controller.start({ shown: true });
  await settle();
  facts.shownWithoutLanding = unlanded.opened.length;
  assert.equal(facts.shownWithoutLanding, 0);
  unlanded.controller.dispose();
  const parked = panelRig(panel);
  assert.equal(parked.controller.topPull(), null, "a list not read yet lands on none");
  await parked.controller.start({ shown: false });
  await settle();
  facts.hiddenNotReadAhead = parked.prefetches.length;
  assert.equal(facts.hiddenNotReadAhead, 0);
  parked.controller.dispose();

  // ── The pull-request page ───────────────────────────────────

  const { describePull, SLOW_POLL_MS } = pageModule;
  const checkedAt = "2026-09-17T12:00:00Z";
  const fetchedAt = "2026-09-17T09:00:00Z";
  const envelope = vouched(recorded, { checkedAt, fetchedAt });
  const view = pageRig(pageModule, envelope);
  await view.controller.start();
  await settle();
  facts.firstRead = view.take();
  facts.checked = view.controller.refreshDetail();
  // A minute on, the record's check has lapsed: the page asks for the catalog's scan first,
  // then reads, and the read's 304 carries the next check in its header.
  view.state.now = Date.parse("2026-09-17T12:01:01Z");
  view.answer(304, "catalog 2026-09-17T12:01:01Z");
  await view.fire(SLOW_POLL_MS);
  facts.lapsedRead = view.take();
  facts.checkedAfter304 = view.controller.refreshDetail();
  // Within the window of that ask, nothing more is asked.
  view.state.now = Date.parse("2026-09-17T12:01:31Z");
  await view.fire(SLOW_POLL_MS);
  facts.withinWindow = view.take();
  view.controller.dispose();

  // The catalog's next scan running: its last check still vouches, the 304 says the scan
  // runs, and the page reads again in a fast poll, so a change that scan publishes is
  // refreshed then, not a slow poll later.
  const { FAST_POLL_MS: fastPoll } = pageModule;
  const scanning = pageRig(pageModule, envelope);
  await scanning.controller.start();
  await settle();
  scanning.take();
  scanning.state.now = Date.parse("2026-09-17T12:01:01Z");
  scanning.answer(304, `catalog ${checkedAt} scanning`);
  await scanning.fire(SLOW_POLL_MS);
  facts.scanningRead = scanning.take();
  facts.scanningNextPolls = scanning.delays();
  const changed = structuredClone(envelope);
  changed.state = "stale";
  changed.verified_by = "fetch";
  changed.verified_at = fetchedAt;
  scanning.answer(200, `fetch ${fetchedAt}`, changed);
  scanning.state.now = Date.parse("2026-09-17T12:01:02Z");
  await scanning.fire(fastPoll);
  await scanning.fire(pageModule.REFRESH_ASK_MS);
  facts.scanPublishedChange = scanning.take();
  facts.afterScanPolls = scanning.delays();
  assert(facts.scanningNextPolls.includes(fastPoll), "a running scan is polled fast");
  scanning.controller.dispose();

  // A record the catalog never vouched for, its checks still running: the page refreshes
  // it once a window instead, and never asks the catalog for it.
  const pending = structuredClone(envelope);
  pending.state = "stale";
  pending.verified_by = "fetch";
  pending.verified_at = fetchedAt;
  pending.checks_pending = true;
  const checks = pageRig(pageModule, pending);
  checks.state.now = Date.parse("2026-09-17T12:01:30Z");
  await checks.controller.start();
  await checks.fire(pageModule.REFRESH_ASK_MS);
  facts.pendingChecks = checks.take();
  facts.pendingFreshness = checks.model().freshness;
  checks.controller.dispose();

  // The head moved: the page says so over the diff it keeps, and the refresh offers the newer.
  const moved = { ...pending, checks_pending: false, head_moved: true };
  const page = { number: moved.number, tab: "files", nowMs: Date.parse("2026-09-17T12:01:30Z") };
  facts.headMoved = describePull(moved, { ...page, refreshDue: true }).newCommits;
  facts.headMovedOffline = describePull(moved, { ...page, online: false }).newCommits;
  facts.headStill = describePull({ ...moved, head_moved: false }, page).newCommits;

  console.log(JSON.stringify(facts, null, 2));
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
