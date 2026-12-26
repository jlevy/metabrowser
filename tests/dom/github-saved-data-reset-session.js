// "Reset saved data", the page's one reset of saved GitHub data (`createSavedDataReset` in
// static/plugin-sdk-views.js), across every surface that shows saved GitHub data, on the exact
// production JavaScript: the shared object store and its GitHub projections, the folder
// views' notice painter and models, and the Pulls list, pull request page, and stack page
// controllers. One recorded server answers every route, and every request it is asked is
// printed. Each story starts from a repository whose saved data a newer Metabrowser wrote.
//
// What is pinned: a press on any surface sends one clear, however many surfaces press at
// once; once it clears, every surface asks again (held projections with an explicit retry,
// a projection no surface holds dropped and read afresh with its automatic refresh, the
// Pulls list with its Retry, the pull request page with its own retry, the stack page with a
// new read), and an answer on its way from before the clear is dropped; a surface that
// starts while the clear is on its way is asked again too; a clear the server refuses, or
// one that never reaches it, asks nothing more, and the surface pressed says the reset's
// fixed sentence, never the server's words, with its button back. An automatic refresh on its
// way when the clear lands is aborted, and the in-flight work it counted (`controls.track`)
// goes with it: each restarted projection reads in flight until its own refresh answers, then
// settled. A clear while the server holds GitHub refreshes leaves every folder surface with
// data or saying the hold, with Retry through its notice painter, never a skeleton or
// nothing. A restarted projection whose request is never answered ends at that request's
// deadline, so the reset answers and the surface offers its button again.
// tests/test_github_saved_data_reset_session.py checks this against
// tests/golden/cli-ui-github-saved-data-reset.tryscript.md.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createSdkSandbox } = require("./sdk-sandbox.js");
const { createNoticeDocument, noticeSlot, shown } = require("./notice-dom-fixture.js");
const { withOperationalRequests } = require("./operational-requests-fixture.js");
const { manualDeadlines } = require("./request-deadlines.js");

const root = path.resolve(__dirname, "../..");
// The plugins are ES modules the package does not mark as such; Node says so once each.
const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};
const fixture = (name) =>
  JSON.parse(fs.readFileSync(path.join(root, "tests/fixtures", name), "utf8"));
const panelRecorded = {
  ...fixture("github-pulls-panel-responses.json"),
  ...fixture("github-pulls-failures-responses.json"),
};
const pullRecorded = fixture("github-pull-page-responses.json");
const stackRecorded = fixture("github-stack-responses.json");
const NUMBER = pullRecorded.current.body.number;
const AT = "2026-09-17T12:00:00Z";
const SECRET = "SECRET catalog schema 9 is newer than this build";
/** The record a newer Metabrowser left: kept, with the failure that stops every refresh. */
const NEWER = { outcome: "newer_cache", message: SECRET, reset_at: null, at: AT };
const SUCCEEDED = { outcome: "succeeded", message: null, reset_at: null, at: AT };

/** A list answer from the recorded panel responses, with its rows decoded. */
function listAnswer(name) {
  const body = structuredClone(panelRecorded[name].body);
  body.rows = Array.isArray(body.rows) ? body.rows.map((row) => JSON.parse(row)) : [];
  if (body.facets && typeof body.facets === "object" && typeof body.facets.same_as === "string") {
    const ref = panelRecorded[body.facets.same_as];
    if (ref?.body?.facets) {
      body.facets = structuredClone(ref.body.facets);
    }
  }
  return body;
}

/** What each GitHub route holds before the clear, after it, and once refreshed. */
const ENVELOPES = {
  "repo-metadata": {
    key: "repo_metadata",
    shape: {
      repository: {
        type: "repository",
        id: "root",
        href: "/view/",
        title: "octo/demo",
        standing: { stars: 12, forks: 1, watchers: 2, visibility: "public" },
      },
      releases: [],
    },
  },
  activity: { key: "activity", shape: { events: [] } },
  contributors: {
    key: "contributors",
    shape: {
      attributions_by_oid: {},
      attributions_by_git_id: {},
      profiles: { octo: { login: "octo", name: "Octo Cat", avatar_url: null, is_bot: false } },
      pulls_by_login: {},
    },
  },
  releases: { key: "releases", shape: { releases: [], total: 0 } },
};

/**
 * The server: routes answer from the saved data's state, `cache-clear` as the story says, and
 * a request a story holds waits until it is answered.
 */
function createServer({ start = "newer", held = null } = {}) {
  const log = [];
  /** @type {"newer" | "cleared"} */
  let saved = start;
  const refreshed = new Set();
  /** @type {"ok" | "refused" | "offline"} */
  let clearMode = "ok";
  /** @type {Array<{match: (line: string) => boolean, release: Promise<void>, waiting: Array<() => void>}>} */
  const holds = [];

  function envelope(kind) {
    const { shape } = ENVELOPES[kind];
    if (saved === "newer") {
      return {
        state: "stale",
        reason: "newer_cache",
        refreshing: false,
        last_refresh: NEWER,
        ...shape,
      };
    }
    if (refreshed.has(kind)) {
      return {
        state: "current",
        reason: null,
        refreshing: false,
        last_refresh: SUCCEEDED,
        ...shape,
      };
    }
    // Nothing saved: no repository and no profiles, as the server's absent envelopes say.
    const empty =
      kind === "contributors"
        ? { ...shape, profiles: {} }
        : kind === "repo-metadata"
          ? { ...shape, repository: null }
          : shape;
    return {
      state: "absent",
      reason: "not_cached",
      refreshing: false,
      last_refresh: null,
      ...(held === null ? {} : { hold: held }),
      ...empty,
    };
  }

  /** The pull request page's record, and the stack it belongs to. */
  function pull() {
    const body = structuredClone(pullRecorded.current.body);
    body.last_refresh = saved === "newer" ? NEWER : refreshed.has("pull") ? SUCCEEDED : null;
    return body;
  }

  function answer(line, method, route, body) {
    if (route === "/api/plugin/github/cache-clear") {
      if (clearMode === "offline") {
        throw new TypeError("Failed to fetch");
      }
      if (clearMode === "refused") {
        return [409, { error: SECRET, code: "cache_unwritable" }];
      }
      saved = "cleared";
      refreshed.clear();
      return [200, { cleared: 1, source: "https://github.com/octo/demo" }];
    }
    const kind = route
      .slice("/api/plugin/github/".length)
      .split("?")[0]
      .replace(/-refresh$/, "");
    if (kind in ENVELOPES) {
      // A held refresh is not due: a rate limit holds a reader's retry too, and any other
      // hold only an automatic ask (`snapshot_verdict` in repository_snapshot.py).
      const retry = typeof body === "string" && body.includes('"retry":true');
      if (method === "POST" && held !== null && (held.reason === "rate_limit" || !retry)) {
        return [200, { refresh: "not_due", [ENVELOPES[kind].key]: envelope(kind) }];
      }
      if (method === "POST" && saved === "cleared") {
        refreshed.add(kind);
      }
      return method === "POST"
        ? [202, { refresh: "started", [ENVELOPES[kind].key]: envelope(kind) }]
        : [200, envelope(kind)];
    }
    if (route.startsWith("/api/plugin/github/pulls-prefetch")) {
      return [200, { prefetch: "not_due" }];
    }
    if (route.startsWith("/api/plugin/github/pulls-refresh")) {
      return [202, { refresh: "started", pulls: { ...listAnswer("absent"), refreshing: true } }];
    }
    if (route.startsWith("/api/plugin/github/pulls")) {
      return [200, saved === "newer" ? listAnswer("failed newer_cache") : listAnswer("absent")];
    }
    if (route.startsWith("/api/plugin/github/pull-refresh")) {
      if (saved === "cleared") {
        refreshed.add("pull");
      }
      return [202, { refresh: "started", pull: { ...pull(), refreshing: true } }];
    }
    if (route.startsWith("/api/plugin/github/pull")) {
      return [200, pull()];
    }
    if (route.startsWith("/api/plugin/github/stack")) {
      return [200, stackRecorded.current];
    }
    throw new Error(`no answer for ${line}`);
  }

  async function serve(method, route, body, signal) {
    const shownBody = body === undefined || body === "{}" ? (body ?? "") : body;
    const line = `${method} ${route}${shownBody ? ` ${typeof shownBody === "string" ? shownBody : JSON.stringify(shownBody)}` : ""}`;
    log.push(line);
    const hold = holds.find((held) => held.match(line));
    if (hold) {
      holds.splice(holds.indexOf(hold), 1);
      if (hold.stale) {
        hold.answer = answer(line, method, route, body);
      }
      await new Promise((resolve, reject) => {
        hold.waiting.push(resolve);
        signal?.addEventListener("abort", () => {
          log.push(`aborted ${line}`);
          reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
        });
      });
      // A stale hold answers with what the route held when the request left; any other,
      // with what it holds when the story lets it answer.
      return hold.stale ? hold.answer : answer(line, method, route, body);
    }
    return answer(line, method, route, body);
  }

  return {
    log,
    requests: () => log.splice(0),
    set clearMode(mode) {
      clearMode = mode;
    },
    /**
     * Hold the next request whose line matches until the story releases it; a *stale* one
     * then answers with what the route held when the request was asked.
     */
    hold(pattern, { stale = false } = {}) {
      const held = { match: (line) => line.includes(pattern), stale, waiting: [], answer: null };
      holds.push(held);
      return {
        release() {
          for (const resolve of held.waiting.splice(0)) {
            resolve();
          }
        },
      };
    },
    async fetch(route, init = {}) {
      const [status, body] = await serve(init.method ?? "GET", route, init.body, init.signal);
      return {
        ok: status >= 200 && status < 300,
        status,
        headers: { get: () => null },
        json: async () => body,
        text: async () => JSON.stringify(body),
      };
    },
    async request(method, route, options = {}) {
      const [status, body] = await serve(method, route, options.body, options.signal);
      return { status, etag: null, body };
    },
  };
}

async function settle(rounds = 12) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
}

async function main() {
  // A projection's request passes its deadline when a story says so, not by the clock.
  const requestDeadlines = manualDeadlines();
  const sandbox = createSdkSandbox({ AbortSignal: requestDeadlines.signals });
  const storeApi = sandbox.MetabrowserObjectStore;
  globalThis.window = { metabrowser: sandbox.metabrowser };
  const load = (file) => import(pathToFileURL(path.join(root, "src/metabrowser", file)).href);
  const notice = await load("builtin_plugins/folder/github-notice.js");
  const { describeRepoPulse } = await load("builtin_plugins/folder/repo-pulse-panel.js");
  const { describeGitHubActivityNotice } = await load("builtin_plugins/folder/pulse-model.js");
  const { describeContributorsView } = await load("builtin_plugins/folder/contributors-model.js");
  const pulls = await load("builtin_plugins/github/pulls-panel.js").then(withOperationalRequests);
  const pullPage = await load("builtin_plugins/github/pull-page.js").then(withOperationalRequests);
  const stackPage = await load("builtin_plugins/github/stack-page.js").then(
    withOperationalRequests,
  );
  const formatInteger = sandbox.metabrowser.formatInteger;

  /** The folder views' notices, each from its own model, as the views paint them. */
  const DESCRIBE = {
    overview(meta, metadataWork) {
      const status = describeRepoPulse(null, meta, null, {
        isGithub: true,
        formatInteger,
        metadataWork,
      }).metadataStatus;
      return {
        show: status.showNotice,
        severity: status.severity,
        message: status.noticeText,
        actionLabel: status.actionLabel,
        actionKind: status.actionKind,
      };
    },
    pulse: (activity) => describeGitHubActivityNotice(activity, { isGithub: true }),
    activity: (activity) => describeGitHubActivityNotice(activity, { isGithub: true }),
    contributors: (gh) =>
      describeContributorsView({ rows: [], has_more: false }, gh, {}, { isGithub: true })
        .githubNotice,
  };
  const REFS = {
    overview: { name: "repo-metadata" },
    pulse: { name: "github-activity", params: { window: "30d" } },
    activity: { name: "github-activity", params: { window: "30d" } },
    contributors: { name: "github-contributors" },
  };

  /** A page: one store, its projections, its reset, and the surfaces a story opens. */
  function createWorld(serverOptions) {
    const server = createServer(serverOptions);
    const doc = createNoticeDocument();
    const store = storeApi.createObjectStore({
      getScope: () => ({ revision: "rev-a", repository: "github.com/octo/demo" }),
    });
    const fetch = (route, init) => server.fetch(route, init);
    storeApi.registerPulseProjections(store, {
      fetch,
      gitPollIntervalMs: 0,
      metadataPollIntervalMs: 0,
    });
    // The clear's deadline passes when a story says so, not by the clock.
    const deadlines = [];
    const savedData = storeApi.createSavedDataReset(store, {
      fetch,
      deadline: () => {
        const controller = new AbortController();
        deadlines.push(controller);
        return controller.signal;
      },
    });
    let online = true;

    /** A folder view's notice over its projection, painted from the view's own model. */
    function folder(name) {
      const { slot } = noticeSlot(doc);
      const paint = notice.createGitHubNoticePainter(slot, `notice ${name}-notice`, savedData);
      const handle = store.projection(REFS[name]);
      const repaint = () =>
        paint(
          DESCRIBE[name](handle.get(), sandbox.metabrowser.refreshWork(handle)),
          notice.retryWith(handle),
        );
      const unsubscribe = handle.subscribe(repaint);
      repaint();
      return {
        handle,
        look: () => shown(slot),
        /** What its request is doing, the only reason a surface may show a skeleton. */
        work: () => sandbox.metabrowser.refreshWork(handle).state,
        press: () => slot.children[0]?.children[1]?.click(),
        dispose() {
          unsubscribe();
          handle.release();
        },
      };
    }

    function pullsList() {
      let model = null;
      const controller = pulls.createPullsController(
        {
          savedData,
          request: (method, route, options) => server.request(method, route, options),
          schedule: () => 0,
          cancel() {},
          now: () => Date.parse(AT),
          isVisible: () => true,
          isOnline: () => online,
          formatCount: (count) => String(count),
          render(next) {
            model = next;
          },
          markCurrent() {},
          markAnchor() {},
          reveal() {},
          open() {},
          filterChanged() {},
        },
        { filter: "all", current: null },
      );
      void controller.start({ shown: true });
      return {
        look: () => ({
          text: model?.connection?.text ?? null,
          action: model?.operation?.action?.label ?? null,
        }),
        press: () => controller.resetSavedData(),
        dispose: () => controller.dispose(),
      };
    }

    function pullRecord() {
      let model = null;
      const controller = pullPage.createPullController(
        {
          savedData,
          request: (method, route, options) => server.request(method, route, options),
          schedule: () => 0,
          cancel() {},
          now: () => Date.parse(AT),
          isVisible: () => true,
          render(next) {
            model = next;
          },
          renderMarkdown() {},
          reload() {},
          navigate() {},
        },
        { number: NUMBER, tab: "conversation", nowMs: Date.parse(AT) },
      );
      void controller.start();
      return {
        look: () => ({
          failure: model?.failure ?? null,
          message: model?.message ?? null,
          action: model?.failureAction ?? null,
        }),
        press: () => controller.resetSavedData(),
        dispose: () => controller.dispose(),
      };
    }

    function stack() {
      let model = null;
      const controller = stackPage.createStackController(
        {
          savedData,
          request: (method, route, options) => server.request(method, route, options),
          schedule: () => 0,
          cancel() {},
          now: () => Date.parse(AT),
          isVisible: () => true,
          since: () => null,
          render(next) {
            model = next;
          },
        },
        { number: stackRecorded.current.number },
      );
      void controller.start();
      return {
        look: () => ({ state: model?.envelope?.state ?? null, error: model?.error ?? null }),
        dispose: () => controller.dispose(),
      };
    }

    return {
      server,
      store,
      savedData,
      folder,
      pullsList,
      pullRecord,
      stack,
      setOnline(value) {
        online = value;
      },
      passDeadline() {
        for (const controller of deadlines.splice(0)) {
          controller.abort();
        }
      },
      /** Every request a projection is waiting for passes its deadline. */
      passRequestDeadlines: () => requestDeadlines.expireAll(),
    };
  }

  /** Every surface a story opened, as each shows now. */
  const looks = (surfaces) =>
    Object.fromEntries(Object.entries(surfaces).map(([name, surface]) => [name, surface.look()]));

  /** Open every surface that shows saved GitHub data, and a releases read nobody holds now. */
  async function openAll(world) {
    const surfaces = {
      overview: world.folder("overview"),
      pulse: world.folder("pulse"),
      activity: world.folder("activity"),
      contributors: world.folder("contributors"),
      pullsTab: world.pullsList(),
      pullsPage: world.pullsList(),
      pull: world.pullRecord(),
      stack: world.stack(),
    };
    const releases = world.store.projection({ name: "github-releases" });
    await settle();
    releases.release();
    return surfaces;
  }

  const steps = [];

  // 1. One press on Overview, and presses on Contributors and the Pulls tab at once, clear
  // once; every surface asks again, and the answers on their way from before are dropped.
  {
    const world = createWorld();
    const surfaces = await openAll(world);
    const before = looks(surfaces);
    world.server.requests();
    // A refresh of the activity started before the clear, and a poll of the Pulls tab, are on
    // their way, and would answer with what the server held before.
    const staleActivity = world.server.hold("POST /api/plugin/github/activity-refresh", {
      stale: true,
    });
    const activityHandle = world.store.projection(REFS.activity);
    void activityHandle.refresh({ retry: true }).catch(() => undefined);
    await settle();
    surfaces.overview.press();
    surfaces.contributors.press();
    void surfaces.pullsTab.press();
    await settle(2);
    const during = looks(surfaces);
    await settle();
    staleActivity.release();
    await settle();
    const after = looks(surfaces);
    activityHandle.release();
    // A releases read afresh after the clear starts the automatic refresh a first read may.
    const releases = world.store.projection({ name: "github-releases" });
    await settle();
    const requests = world.server.requests();
    releases.release();
    steps.push({
      step: "one press clears once for every surface, which asks again past answers from before",
      before,
      during,
      requests,
      after,
      releasesAfter: releases.freshness(),
    });
    assert.equal(requests.filter((line) => line.includes("cache-clear")).length, 1);
    assert.ok(!JSON.stringify(after).includes("SECRET"));
    for (const surface of Object.values(surfaces)) {
      surface.dispose();
    }
  }

  // 2. A surface that starts while the clear is on its way is asked again with the rest; one
  // that starts once it cleared, while the refresh is on its way, joins that refresh and shows
  // what was held until it answers.
  {
    const world = createWorld();
    const overview = world.folder("overview");
    await settle();
    world.server.requests();
    const clear = world.server.hold("POST /api/plugin/github/cache-clear");
    const refetch = world.server.hold("POST /api/plugin/github/repo-metadata-refresh");
    overview.press();
    await settle();
    const contributors = world.folder("contributors");
    await settle();
    const duringClear = { overview: overview.look(), contributors: contributors.look() };
    clear.release();
    await settle();
    const second = world.folder("overview");
    await settle();
    // Its press joins the reset still settling, and sends no second clear.
    second.press();
    const duringRefetch = { overview: overview.look(), secondOverview: second.look() };
    refetch.release();
    await settle();
    steps.push({
      step: "surfaces started while the clear or its refresh is on its way are asked again",
      duringClear,
      duringRefetch,
      requests: world.server.requests(),
      after: {
        overview: overview.look(),
        secondOverview: second.look(),
        contributors: contributors.look(),
      },
    });
    for (const surface of [overview, second, contributors]) {
      surface.dispose();
    }
  }

  // 3. A clear the server refuses asks nothing more: the surface pressed says the reset's
  // sentence, never the server's, with its button back; the others keep their own notice.
  // 4. A clear that never reaches the server, offline, says the same; the Pulls list, which
  // knows it is offline, sends nothing.
  for (const [mode, label] of [
    ["refused", "a clear the server refuses asks nothing more and says the fixed sentence"],
    ["offline", "a clear that never reaches the server asks nothing more"],
  ]) {
    const world = createWorld();
    const pulse = world.folder("pulse");
    const contributors = world.folder("contributors");
    const pullsTab = world.pullsList();
    const pull = world.pullRecord();
    await settle();
    world.server.requests();
    world.server.clearMode = mode;
    if (mode === "offline") {
      world.setOnline(false);
    }
    // Three surfaces press at once; Contributors, not pressed, keeps its own notice.
    pulse.press();
    await Promise.all([pullsTab.press(), pull.press()]);
    await settle();
    const after = {
      pulse: pulse.look(),
      contributors: contributors.look(),
      pullsTab: pullsTab.look(),
      pull: pull.look(),
    };
    const requests = world.server.requests();
    steps.push({ step: label, requests, after });
    assert.ok(!JSON.stringify(after).includes("SECRET"));
    assert.ok(!requests.some((line) => line.includes("-refresh")));
    assert.ok(requests.filter((line) => line.includes("cache-clear")).length <= 1);
    for (const surface of [pulse, contributors, pullsTab, pull]) {
      surface.dispose();
    }
  }

  // 5. A clear that is never answered ends at its deadline: the button comes back, and the
  // next press sends a clear of its own.
  {
    const world = createWorld();
    const pulse = world.folder("pulse");
    await settle();
    world.server.requests();
    world.server.hold("POST /api/plugin/github/cache-clear");
    pulse.press();
    await settle();
    const waiting = pulse.look();
    world.passDeadline();
    await settle();
    const after = pulse.look();
    const requests = world.server.requests();
    pulse.press();
    await settle();
    steps.push({
      step: "a clear never answered ends at its deadline, and the next press clears",
      waiting,
      after,
      requests,
      again: { requests: world.server.requests(), look: pulse.look() },
    });
    pulse.dispose();
  }

  // 6. A surface that went hears no later clear.
  {
    const world = createWorld();
    const overview = world.folder("overview");
    const pullsTab = world.pullsList();
    await settle();
    pullsTab.dispose();
    overview.dispose();
    world.server.requests();
    const cleared = await world.savedData.reset();
    await settle();
    steps.push({
      step: "surfaces that went hear no later clear",
      cleared,
      requests: world.server.requests(),
    });
  }

  // 7. An automatic refresh on its way when the clear lands is aborted with the in-flight
  // work it counted (`controls.track`): until the restarted refresh answers each surface reads
  // in flight, and once it answers, settled, never one before the other.
  {
    const world = createWorld({ start: "cleared" });
    const routes = { overview: "repo-metadata-refresh", activity: "activity-refresh" };
    for (const route of Object.values(routes)) {
      world.server.hold(`POST /api/plugin/github/${route}`);
    }
    const surfaces = Object.fromEntries(
      Object.keys(routes).map((name) => [name, world.folder(name)]),
    );
    await settle();
    /** @param {{handle: {freshness: () => string}, work: () => string}} surface */
    const read = (surface) => ({ freshness: surface.handle.freshness(), work: surface.work() });
    const readAll = () =>
      Object.fromEntries(Object.entries(surfaces).map(([name, surface]) => [name, read(surface)]));
    const tracked = readAll();
    const asked = world.server.requests();
    /** @type {Record<string, Array<{freshness: string, work: string}>>} */
    const seen = {};
    const unsubscribers = Object.entries(surfaces).map(([name, surface]) => {
      seen[name] = [];
      return surface.handle.subscribe(() => seen[name].push(read(surface)));
    });
    const clear = world.server.hold("POST /api/plugin/github/cache-clear");
    const restarted = Object.values(routes).map((route) =>
      world.server.hold(`${route} {"retry":true}`),
    );
    const resetting = world.savedData.reset();
    await settle(2);
    clear.release();
    await settle();
    const during = readAll();
    for (const hold of restarted) {
      hold.release();
    }
    const cleared = await resetting;
    await settle();
    for (const unsubscribe of unsubscribers) {
      unsubscribe();
    }
    steps.push({
      step: "an automatic refresh on its way when the clear lands is aborted with its in-flight count",
      asked,
      tracked,
      during,
      cleared,
      seen,
      requests: world.server.requests(),
      after: readAll(),
    });
    for (const surface of Object.values(surfaces)) {
      surface.dispose();
    }
  }

  // 8. A clear while the server holds GitHub refreshes: every folder surface shows data or says
  // the hold, with its Retry through the notice painter, and none shows a skeleton, since
  // nothing is on its way. A rate limit holds the restarted refreshes too; a budget floor
  // holds only an automatic ask, so a surface whose restart asks with a retry goes past it,
  // and Contributors, whose restart only reads, says the floor.
  for (const held of [
    { reason: "rate_limit", retry_at: "2026-09-17T13:00:00Z" },
    { reason: "budget_floor", retry_at: "2026-09-17T13:00:00Z" },
  ]) {
    const world = createWorld({ start: "cleared", held });
    const surfaces = {
      overview: world.folder("overview"),
      pulse: world.folder("pulse"),
      activity: world.folder("activity"),
      contributors: world.folder("contributors"),
    };
    await settle();
    world.server.requests();
    const cleared = await world.savedData.reset();
    await settle();
    const after = Object.fromEntries(
      Object.entries(surfaces).map(([name, surface]) => [
        name,
        {
          notice: surface.look(),
          work: surface.work(),
          state: surface.handle.get()?.state ?? null,
        },
      ]),
    );
    const requests = world.server.requests();
    // Each hold's Retry is its painter's button: it asks again, and the hold it meets is said
    // again with the button back.
    /** @type {Record<string, {requests: string[], after: unknown}>} */
    const retried = {};
    for (const [name, surface] of Object.entries(surfaces)) {
      if (surface.look()?.button !== "Retry") {
        continue;
      }
      surface.press();
      await settle();
      retried[name] = { requests: world.server.requests(), after: surface.look() };
    }
    steps.push({
      step: `a clear under a ${held.reason} hold leaves every surface with data or the hold`,
      cleared,
      requests,
      after,
      holdText: sandbox.metabrowser.refreshHoldText(held),
      retried,
    });
    for (const surface of Object.values(surfaces)) {
      surface.dispose();
    }
  }

  // 9. A restarted projection whose request is never answered. The reset waits for the
  // projections it restarted, so it answers when that request passes its deadline: the
  // data was cleared, the surface says so with its Retry, and the press asks again.
  {
    const world = createWorld();
    const overview = world.folder("overview");
    await settle();
    world.server.requests();
    world.server.hold('repo-metadata-refresh {"retry":true}');
    overview.press();
    // The reset the press started, joined to hear its answer.
    /** @type {boolean | "not yet"} */
    let cleared = "not yet";
    void world.savedData.reset().then((answer) => {
      cleared = answer;
    });
    await settle();
    const waiting = { cleared, work: overview.work(), look: overview.look() };
    world.passRequestDeadlines();
    await settle();
    const after = { cleared, work: overview.work(), look: overview.look() };
    const requests = world.server.requests();
    overview.press();
    await settle();
    steps.push({
      step: "a restarted projection never answered ends at its deadline, and the reset answers",
      waiting,
      after,
      requests,
      again: { requests: world.server.requests(), work: overview.work(), look: overview.look() },
    });
    overview.dispose();
  }

  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
