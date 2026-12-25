// Browserless session: what each GitHub projection asks while the server holds its
// automatic ask, and when it asks again. The production object store and GitHub sources
// (`static/plugin-sdk-views.js`) run against one recorded server on one recorded clock:
// the store's revalidation timers, the sources' `now`, and the page's visibility are this
// session's, so a hold lifts when the session moves the clock to its `retry_at`.
//
// Every story prints the requests the server is asked, each at the recorded time it was
// asked, what `mb.refreshWork` says, and the revalidations the store has armed. `tests/test_github_refresh_hold_lift_session.py`
// holds the record to its invariants; `cli-ui-github-refresh-hold-lift.tryscript.md`
// pins it.
//
//   node tests/dom/github-refresh-hold-lift-session.js

const { createSdkSandbox } = require("./sdk-sandbox.js");

const T0 = Date.parse("2026-12-20T15:00:00Z");
const LIFT = T0 + 10 * 60_000;
const SUCCEEDED = {
  outcome: "succeeded",
  message: null,
  reset_at: null,
  at: "2026-12-20T14:00:00Z",
};

/** Each GitHub projection's routes and the key its POST answers under. */
const ROUTES = {
  "repo-metadata": { route: "/api/plugin/github/repo-metadata", key: "repo_metadata" },
  "github-activity": { route: "/api/plugin/github/activity", key: "activity" },
  "github-releases": { route: "/api/plugin/github/releases", key: "releases" },
  "github-contributors": { route: "/api/plugin/github/contributors", key: "contributors" },
};
const NAMES = Object.keys(ROUTES);

const iso = (ms) => new Date(ms).toISOString().replace(".000Z", "Z");
const clockTime = (ms) => new Date(ms).toISOString().slice(11, 19);

/** What *name*'s route holds: saved data whose background update is due, or a fresh one. */
function envelope(name, { fresh = false, refreshing = false, hold = null } = {}) {
  const state = fresh ? "current" : "stale";
  const base = {
    state,
    reason: null,
    freshness: state,
    refreshing,
    revision: `${name}-${fresh ? "fresh" : "saved"}`,
    hold: refreshing ? null : hold,
    last_refresh: SUCCEEDED,
  };
  switch (name) {
    case "repo-metadata":
      return { ...base, repository: null, releases: [], releases_total: 0 };
    case "github-activity":
      return { ...base, activity_items: [], event_items: [], releases: [] };
    case "github-releases":
      return { ...base, backing: "releases", generation: "g-1", rows: [], complete: true };
    default:
      // A profile past its freshness is what the automatic contributors ask is for.
      return {
        ...base,
        attributions_by_oid: {},
        attributions_by_git_id: {},
        profiles: { octocat: { login: "octocat", stale: !fresh } },
        pulls_by_login: {},
        recent_pulls: [],
        pulls_limited: false,
      };
  }
}

/** The session's clock and the timers the store arms on it. */
function createClock() {
  let now = T0;
  let nextId = 1;
  /** @type {Map<number, {at: number, fn: () => void}>} */
  const timers = new Map();
  return {
    now: () => now,
    setTimeout(fn, delayMs) {
      const id = nextId;
      nextId += 1;
      // A delay past a signed 32-bit millisecond count overflows the platform's timer, which
      // then fires at once, in browsers and in Node alike.
      timers.set(id, { at: now + (delayMs > 2 ** 31 - 1 ? 1 : delayMs), fn });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
    armed: () => [...timers.values()].map((timer) => iso(timer.at)),
    /** Move the clock to *ms*, firing each timer due by then at its own time, in order. */
    async moveTo(ms) {
      // A store that rearms at once would fire without end: a loop fails the move.
      for (let fired = 0; ; fired += 1) {
        if (fired > 1000) {
          throw new Error(`more than 1000 timers fired before ${iso(ms)}: a loop`);
        }
        let due = null;
        for (const [id, timer] of timers) {
          if (timer.at <= ms && (due === null || timer.at < due[1].at)) {
            due = [id, timer];
          }
        }
        if (due === null) {
          break;
        }
        timers.delete(due[0]);
        now = Math.max(now, due[1].at);
        due[1].fn();
        await settle();
      }
      now = ms;
      await settle();
    },
  };
}

async function settle() {
  for (let round = 0; round < 6; round += 1) {
    await new Promise((resolve) => setTimeout(resolve, 2));
    for (let turn = 0; turn < 10; turn += 1) {
      await new Promise((resolve) => setImmediate(resolve));
    }
  }
}

const response = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  headers: { get: () => null },
  json: async () => body,
});

/**
 * The recorded server: it holds every automatic ask until `holdUntil` on its own clock
 * (`lagMs` behind the session's), or always `holdAheadMs` past its clock, and every
 * speculative one once `speculativeSpent`. A reader's retry and a contributor's targeted
 * lookup pass every hold but a rate limit, as `bypasses_floor` does. Every envelope names
 * the hold the page's own automatic ask would meet, and the log says how each POST was
 * answered. The next `failedReads` reads answer 503.
 */
function createWorld() {
  const clock = createClock();
  const server = {
    holdUntil: null,
    holdAheadMs: null,
    reason: "budget_floor",
    lagMs: 0,
    speculativeSpent: false,
    failedReads: 0,
  };
  /** @type {Set<string>} */
  const refreshed = new Set();
  /** @type {Set<() => void>} */
  const shownCallbacks = new Set();
  const page = { visible: true };
  const log = [];

  const automaticHold = () => {
    if (server.holdUntil === Number.POSITIVE_INFINITY) {
      return { reason: "self_ceiling", retry_at: null };
    }
    const serverNow = clock.now() - server.lagMs;
    if (server.holdAheadMs !== null) {
      return {
        reason: server.reason,
        retry_at: new Date(serverNow + server.holdAheadMs).toISOString(),
      };
    }
    return server.holdUntil !== null && serverNow < server.holdUntil
      ? { reason: server.reason, retry_at: iso(server.holdUntil) }
      : null;
  };
  const nameOf = (pathname) =>
    NAMES.find(
      (name) => pathname === ROUTES[name].route || pathname === `${ROUTES[name].route}-refresh`,
    );

  const fetch = async (url, init = {}) => {
    const method = init.method ?? "GET";
    const { pathname } = new URL(String(url), "http://localhost");
    const body = init.body ? JSON.parse(String(init.body)) : null;
    const asked = `${clockTime(clock.now())} ${method} ${pathname}${body === null ? "" : ` ${JSON.stringify(body)}`}`;
    const name = nameOf(pathname);
    if (name === undefined) {
      throw new Error(`Unexpected ${method} ${pathname}`);
    }
    if (method === "GET") {
      if (server.failedReads > 0) {
        server.failedReads -= 1;
        log.push(`${asked} -> 503`);
        return response(503, { error: "unavailable" });
      }
      log.push(asked);
      return response(200, envelope(name, { fresh: refreshed.has(name), hold: automaticHold() }));
    }
    const { key } = ROUTES[name];
    const readersOwn =
      body?.retry === true ||
      (body?.speculative !== true && !body?.sample_oids && body?.logins?.length === 1);
    const held =
      body?.speculative === true && server.speculativeSpent
        ? { reason: "self_ceiling", retry_at: null }
        : readersOwn && server.reason !== "rate_limit"
          ? null
          : automaticHold();
    if (held !== null) {
      log.push(`${asked} -> not_due`);
      return response(200, {
        refresh: "not_due",
        [key]: envelope(name, { fresh: refreshed.has(name), hold: automaticHold() }),
      });
    }
    log.push(`${asked} -> started`);
    refreshed.add(name);
    return response(202, { refresh: "started", [key]: envelope(name, { refreshing: true }) });
  };

  const sandbox = createSdkSandbox({
    METABROWSER_REPOSITORY_CONTEXT: {
      provider: "github",
      host: "github.com",
      owner: "octo",
      name: "demo",
      served_prefix: "",
    },
  });
  const storeApi = sandbox.MetabrowserObjectStore;
  const store = storeApi.createObjectStore({
    getScope: () => ({ revision: "rev-1", repository: "github.com/octo/demo" }),
    now: clock.now,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    isVisible: () => page.visible,
    whenVisible(callback) {
      shownCallbacks.add(callback);
      return () => shownCallbacks.delete(callback);
    },
  });
  storeApi.registerPulseProjections(store, {
    fetch,
    now: clock.now,
    gitPollIntervalMs: 1,
    metadataPollIntervalMs: 1,
  });
  const mb = sandbox.metabrowser;

  /** Every `mb.refreshWork` state a subscriber of *handle* is shown from now on. */
  const watch = (handle) => {
    const seen = [];
    handle.subscribe(() => seen.push(mb.refreshWork(handle).state));
    return seen;
  };
  /** What the reader is shown of *handle* now, and what the session has seen since. */
  const look = (handle) => {
    const work = mb.refreshWork(handle);
    return {
      asked: log.splice(0),
      work: work.state,
      said: work.hold === null ? null : mb.refreshHoldText(work.hold, clock.now()),
      armed: clock.armed(),
    };
  };
  const hide = () => {
    page.visible = false;
  };
  const show = async () => {
    page.visible = true;
    for (const callback of [...shownCallbacks]) {
      shownCallbacks.delete(callback);
      callback();
    }
    await settle();
  };
  return {
    clock,
    server,
    store,
    look,
    watch,
    hide,
    show,
    log,
    waiting: () => shownCallbacks.size,
  };
}

async function main() {
  const stories = [];

  // 1. Overview's warm-up spends its own share; the page that opens next still asks.
  for (const name of ["github-activity", "github-releases"]) {
    const world = createWorld();
    world.server.speculativeSpent = true;
    const warmUp = world.store.projection({ name }, { speculative: true });
    await settle();
    const warmed = world.look(warmUp);
    const opened = world.store.projection({ name });
    await settle();
    stories.push({
      story: "a warm-up refused by its own share leaves the page's ask free",
      name,
      warmed,
      opened: world.look(opened),
    });
    warmUp.release();
    opened.release();
  }

  // 2. Each projection held at once asks again when its hold's time comes, not before.
  for (const name of NAMES) {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    const handle = world.store.projection({ name });
    await settle();
    const held = world.look(handle);
    await world.clock.moveTo(LIFT - 1000);
    const before = world.look(handle);
    await world.clock.moveTo(LIFT);
    stories.push({
      story: "a hold lifts at its time",
      name,
      held,
      before,
      lifted: world.look(handle),
    });
    handle.release();
  }

  // 3. A server whose clock is behind still names the hold at its time: the projection is
  // read again after a wait, longer each time, until the server lets the ask through.
  {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    world.server.lagMs = 5000;
    const handle = world.store.projection({ name: "github-activity" });
    await settle();
    world.look(handle);
    await world.clock.moveTo(LIFT);
    const atLift = world.look(handle);
    await world.clock.moveTo(LIFT + 60_000);
    stories.push({
      story: "a server whose clock is behind is read again until it lets the ask through",
      name: "github-activity",
      atLift,
      minuteLater: world.look(handle),
    });
    handle.release();
  }

  // 3b. A read at the lift that fails is tried again after the same wait.
  {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    const handle = world.store.projection({ name: "repo-metadata" });
    await settle();
    world.look(handle);
    world.server.failedReads = 1;
    await world.clock.moveTo(LIFT);
    const atLift = world.look(handle);
    await world.clock.moveTo(LIFT + 60_000);
    stories.push({
      story: "a read at the lift that fails is tried again",
      name: "repo-metadata",
      atLift,
      minuteLater: world.look(handle),
    });
    handle.release();
  }

  // 3c. A server that always names a time a moment ahead is read at a widening interval.
  {
    const world = createWorld();
    world.server.holdAheadMs = 1;
    const handle = world.store.projection({ name: "github-activity" });
    const seen = world.watch(handle);
    await settle();
    await world.clock.moveTo(T0 + 10 * 60_000);
    const asked = world.log.splice(0);
    stories.push({
      story: "a server naming a time a moment ahead is read at a widening interval",
      name: "github-activity",
      readsAt: asked.filter((line) => line.includes(" GET ")).map((line) => line.split(" ")[0]),
      posts: asked.filter((line) => line.includes(" POST ")).length,
      seen: [...new Set(seen)],
      armed: world.clock.armed().length,
    });
    handle.release();
  }

  // 4. The hourly ceiling names no time: read again only when a surface takes it.
  {
    const world = createWorld();
    world.server.holdUntil = Number.POSITIVE_INFINITY;
    const first = world.store.projection({ name: "repo-metadata" });
    await settle();
    const held = world.look(first);
    await world.clock.moveTo(T0 + 2 * 3_600_000);
    const hoursLater = world.look(first);
    const second = world.store.projection({ name: "repo-metadata" });
    await settle();
    const secondTaken = world.look(second);
    first.release();
    second.release();
    world.server.holdUntil = null;
    const third = world.store.projection({ name: "repo-metadata" });
    await settle();
    stories.push({
      story: "a hold naming no time is read again when a surface takes it",
      name: "repo-metadata",
      held,
      hoursLater,
      secondTaken,
      takenAfterLift: world.look(third),
    });
    third.release();
  }

  // 5. The timer exists while a surface holds the projection, and per run. A rate limit
  // holds the restart's retry too, so its answer arms the timer again.
  {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    world.server.reason = "rate_limit";
    const handle = world.store.projection({ name: "github-releases" });
    await settle();
    const held = world.look(handle);
    handle.release();
    const released = world.look(handle);
    await world.clock.moveTo(LIFT - 60_000);
    const retaken = world.store.projection({ name: "github-releases" });
    await settle();
    const taken = world.look(retaken);
    const restarted = world.store.restartProjections(["github-releases"]);
    const duringRestart = world.clock.armed();
    await restarted;
    await settle();
    const afterRestart = world.look(retaken);
    world.store.invalidateScope("repository");
    const invalidated = world.look(retaken);
    retaken.release();
    stories.push({
      story: "a revalidation belongs to a held surface and its run",
      name: "github-releases",
      held,
      released,
      taken,
      duringRestart,
      afterRestart,
      invalidated,
    });
  }

  // 6. A hold that lifts while the page is hidden is read once the page is shown.
  {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    const handle = world.store.projection({ name: "github-contributors" });
    await settle();
    world.look(handle);
    world.hide();
    await world.clock.moveTo(LIFT);
    const hidden = { ...world.look(handle), waiting: world.waiting() };
    await world.show();
    const shown = world.look(handle);

    const other = createWorld();
    other.server.holdUntil = LIFT;
    const left = other.store.projection({ name: "github-contributors" });
    await settle();
    other.look(left);
    other.hide();
    await other.clock.moveTo(LIFT);
    left.release();
    const leftWaiting = other.waiting();
    await other.show();
    stories.push({
      story: "a hold that lifts on a hidden page is read when the page is shown",
      name: "github-contributors",
      hidden,
      shown,
      releasedWhileHidden: { waiting: leftWaiting, asked: other.look(left).asked },
    });
  }

  // 7. A contributor's own page asks for that contributor whatever the hold: the server
  // judges a reader's own ask, and holds it only for a rate limit.
  for (const reason of ["budget_floor", "rate_limit"]) {
    const world = createWorld();
    world.server.holdUntil = LIFT;
    world.server.reason = reason;
    const handle = world.store.projection({
      name: "github-contributors",
      params: { login: "octocat" },
    });
    await settle();
    stories.push({
      story: "a contributor's own lookup is the server's to hold",
      name: "github-contributors",
      reason,
      taken: world.look(handle),
    });
    handle.release();
  }

  // 8. A lift asks as eagerly as the surfaces that hold the projection when it lifts:
  // speculatively only when every one took it so, as Overview's warm-up does, however
  // eager one that has left was.
  for (const name of ["github-activity", "github-releases"]) {
    for (const holders of [
      ["speculative"],
      ["speculative", "eager"],
      ["speculative", "eager, released"],
    ]) {
      const world = createWorld();
      world.server.holdUntil = LIFT;
      const handles = holders.map((holder) =>
        world.store.projection({ name }, holder === "speculative" ? { speculative: true } : {}),
      );
      await settle();
      holders.forEach((holder, index) => {
        if (holder.endsWith("released")) {
          handles[index].release();
        }
      });
      world.look(handles[0]);
      await world.clock.moveTo(LIFT);
      stories.push({
        story: "a lift asks as eagerly as its holders",
        name,
        holders,
        lifted: world.look(handles[0]),
      });
      for (const handle of handles) {
        handle.release();
      }
    }
  }

  // 9. A hold weeks ahead waits within what the platform's timer can count, and then waits
  // again: it is not read in a loop.
  {
    const world = createWorld();
    world.server.holdUntil = T0 + 60 * 24 * 3_600_000;
    world.server.reason = "rate_limit";
    const handle = world.store.projection({ name: "repo-metadata" });
    await settle();
    const held = world.look(handle);
    await world.clock.moveTo(T0 + 24 * 3_600_000);
    const dayLater = world.look(handle);
    const bound = Date.parse(dayLater.armed[0] ?? "");
    await world.clock.moveTo(bound);
    stories.push({
      story: "a hold weeks ahead waits within the platform's timer",
      name: "repo-metadata",
      held,
      dayLater,
      atBound: world.look(handle),
    });
    handle.release();
  }

  process.stdout.write(`${JSON.stringify({ lift: iso(LIFT), stories }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
