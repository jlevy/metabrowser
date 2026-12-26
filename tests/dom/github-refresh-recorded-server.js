// The recorded server the GitHub sources' browserless sessions run against, on a recorded
// clock: the production object store and GitHub sources (`static/plugin-sdk-views.js`)
// with the store's revalidation timers, the sources' `now`, and the page's visibility in
// the session's hands. It answers the four sources' routes as the server does, and each
// way it can be made to hold, fail, or not answer is a field of `server`, described with
// `createWorld`.
//
// `github-refresh-hold-lift-session.js` and `github-source-deadline-session.js` tell their
// stories against it.

const { createSdkSandbox } = require("./sdk-sandbox.js");

const T0 = Date.parse("2026-12-20T15:00:00Z");
const LIFT = T0 + 10 * 60_000;
const SUCCEEDED = {
  outcome: "succeeded",
  message: null,
  reset_at: null,
  at: "2026-12-20T14:00:00Z",
};
// How long the recorded server refuses an automatic ask after a job that failed. The
// product's is each snapshot's freshness window; a page reads only the time a hold names.
const BACKOFF_MS = 3 * 60_000;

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

/**
 * What *name*'s route holds: saved data whose background update is due, or a fresh one,
 * and how its last refresh ended. The releases are one page, or with *page* the first
 * (`"first"`) or the second of two.
 */
function envelope(
  name,
  {
    fresh = false,
    refreshing = false,
    hold = null,
    last = SUCCEEDED,
    page = null,
    partial = false,
  } = {},
) {
  const state = fresh ? "current" : "stale";
  const base = {
    state,
    reason: null,
    freshness: state,
    refreshing,
    revision: `${name}-${fresh ? "fresh" : "saved"}`,
    hold: refreshing ? null : hold,
    last_refresh: last,
  };
  switch (name) {
    case "repo-metadata":
      return { ...base, repository: null, releases: [], releases_total: 0 };
    case "github-activity":
      return { ...base, activity_items: [], event_items: [], releases: [] };
    case "github-releases":
      return {
        ...base,
        backing: partial ? "repo_metadata" : "releases",
        generation: "g-1",
        rows: page === null ? [] : [{ id: page === "first" ? "release-2" : "release-1" }],
        ...(page === null ? {} : { next_after: page === "first" ? "release-2" : null }),
        complete: !partial,
      };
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

/**
 * The session's clock and the timers the store arms on it. A timer of the session's own
 * (`after`: a request's deadline, a slow answer) fires in its turn with them, and is not
 * among those the store `armed`.
 */
function createClock() {
  let now = T0;
  let nextId = 1;
  /** @type {Map<number, {at: number, fn: () => void, own?: true}>} */
  const timers = new Map();
  return {
    now: () => now,
    after(delayMs, fn) {
      timers.set(nextId, { at: now + delayMs, fn, own: true });
      nextId += 1;
    },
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
    armed: () => [...timers.values()].filter((timer) => !timer.own).map((timer) => iso(timer.at)),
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
 * speculative one once `speculativeSpent`. A reader's retry and a contributor's `selected`
 * lookup pass every hold but a rate limit, as `bypasses_floor` does. Every envelope names
 * the hold the page's own automatic ask would meet, and the log says how each POST was
 * answered. The next `failedReads` reads answer 503.
 *
 * A job an ask starts is found running by the next `runningReads` reads, and then has
 * ended: with fresh data, or, while `jobsFail`, with GitHub unavailable, which leaves the
 * snapshot as it was and a backoff of `BACKOFF_MS` from then (`snapshot_verdict` in
 * builtin_plugins/github/repository_snapshot.py). With `retryAfterMs` GitHub refuses such a
 * job with a rate limit that lifts that long after (`Retry-After`), and the envelope names
 * that limit first and then what is left of the backoff. An ask that meets a running job
 * joins it.
 *
 * While `fail` is set the requests it names get no answer of the routes': the connection
 * is refused, as to a server that has stopped (`status` null), or the server answers that
 * status with no JSON, as it does for an error it did not expect. A source reads no body
 * of a 409 and no code of a 400 here: what it does with either, a refusal, does not depend
 * on them. None reaches a job, and the log says which in place of an answer. With
 * `onceRunning` it fails only from the read after one that found the projection's job
 * running.
 *
 * A request `unanswered` names is taken and never answered, and reaches no job; one it
 * names `"body"` is answered as any other, and the body of that answer never arrives.
 * Either waits as a request does: until the page gives it up, which the log says with why
 * (`TimeoutError` for its deadline, `AbortError` for a surface that went). Every answer
 * takes `answerAfterMs` on the session's clock, and the log then says when it was given.
 * With `releasesPaged` the releases are two pages, the second read by its cursor; with
 * `releasesPartial` they are the first of them only, from the repository's metadata.
 *
 * `openRepository` shows another repository, whose saved data is all due.
 * `retryElsewhere` presses Retry on another page of the same server, another tab or
 * `metab`: the server judges it as a reader's ask, and the log leaves it out.
 *
 * A world made with *deadlines* gives each request the deadline its source asks for on
 * the session's clock, so a story passes it by moving the clock, and `deadlines` holds the
 * lengths asked for; a request sent with none is logged as such. Any other world leaves
 * the deadline to the platform, which no story outlasts.
 */
function createWorld({ deadlines = false } = {}) {
  const clock = createClock();
  const server = {
    holdUntil: null,
    holdAheadMs: null,
    reason: "budget_floor",
    lagMs: 0,
    speculativeSpent: false,
    failedReads: 0,
    jobsFail: false,
    retryAfterMs: 0,
    runningReads: 0,
    /** @type {{method: "GET" | "POST" | "any", status: number | null, onceRunning?: boolean} | null} */
    fail: null,
    /** @type {((asked: {method: string, name: string, running: boolean}) => boolean | "body") | null} */
    unanswered: null,
    answerAfterMs: 0,
    releasesPaged: false,
    releasesPartial: false,
  };
  /** @type {Set<string>} */
  const refreshed = new Set();
  /** @type {Map<string, {reads: number, fails: boolean, found: boolean}>} each one's job */
  const jobs = new Map();
  /**
   * The stamp each projection's last job left, while that job failed.
   *
   * @type {Map<string, {outcome: string, message: string, reset_at: string | null, at: string}>}
   */
  const failures = new Map();
  /** @type {Set<() => void>} */
  const shownCallbacks = new Set();
  const page = { visible: true, online: true };
  const log = [];
  /** @type {number[]} the length of each deadline a request was given */
  const deadlineLengths = [];
  /** @type {WeakSet<AbortSignal>} the signals a deadline ends */
  const bounded = new WeakSet();

  const automaticHold = (name) => {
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
    const held =
      server.holdUntil !== null && serverNow < server.holdUntil
        ? { reason: server.reason, retry_at: iso(server.holdUntil) }
        : null;
    // A rate limit outranks the backoff a failed job left, which outranks the budget's.
    const failed = failures.get(name);
    if (held?.reason === "rate_limit" || failed === undefined) {
      return held;
    }
    if (failed.reset_at !== null && serverNow < Date.parse(failed.reset_at)) {
      return { reason: "rate_limit", retry_at: failed.reset_at };
    }
    const backoffLifts = Date.parse(failed.at) + BACKOFF_MS;
    return serverNow < backoffLifts ? { reason: "backoff", retry_at: iso(backoffLifts) } : held;
  };
  /** What *name*'s route answers now, its job *running* or ended, past the cursor *after*. */
  const current = (name, running = false, after = null) =>
    envelope(name, {
      fresh: refreshed.has(name),
      refreshing: running,
      hold: automaticHold(name),
      page: server.releasesPaged ? (after === null ? "first" : "second") : null,
      partial: server.releasesPartial,
      last: failures.get(name) ?? SUCCEEDED,
    });
  /** End *name*'s job: its data is fresh, or its failure is stamped at a whole second. */
  const endJob = (name) => {
    const job = jobs.get(name);
    jobs.delete(name);
    if (job.fails) {
      const at = Math.floor((clock.now() - server.lagMs) / 1000) * 1000;
      const limited = server.retryAfterMs > 0;
      failures.set(name, {
        outcome: limited ? "rate_limited" : "github_unavailable",
        message: limited ? "GitHub's API rate limit is exhausted" : "GitHub answered HTTP 500",
        reset_at: limited ? iso(at + server.retryAfterMs) : null,
        at: iso(at),
      });
    } else {
      failures.delete(name);
      refreshed.add(name);
    }
  };
  const nameOf = (pathname) =>
    NAMES.find(
      (name) => pathname === ROUTES[name].route || pathname === `${ROUTES[name].route}-refresh`,
    );

  const fetch = async (url, init = {}) => {
    const method = init.method ?? "GET";
    const { pathname, searchParams } = new URL(String(url), "http://localhost");
    const body = init.body ? JSON.parse(String(init.body)) : null;
    const after = searchParams.get("after");
    const request = `${method} ${pathname}${after === null ? "" : `?after=${after}`}${body === null ? "" : ` ${JSON.stringify(body)}`}`;
    const name = nameOf(pathname);
    if (name === undefined) {
      throw new Error(`Unexpected ${method} ${pathname}`);
    }
    const signal = init.signal ?? null;
    /** Wait as a request does: *ms* on the session's clock or for good, or until given up. */
    const wait = (ms) =>
      new Promise((resolve, reject) => {
        const givenUp = () => {
          log.push(`${clockTime(clock.now())} given up ${request}: ${signal.reason?.name}`);
          reject(signal.reason);
        };
        signal?.addEventListener("abort", givenUp, { once: true });
        if (ms !== null) {
          clock.after(ms, () => {
            signal?.removeEventListener("abort", givenUp);
            resolve(undefined);
          });
        }
      });
    const sent = `${clockTime(clock.now())} ${request}${deadlines && !bounded.has(signal) ? " (no deadline)" : ""}`;
    const lost = server.unanswered?.({ method, name, running: jobs.has(name) }) ?? false;
    if (lost === true) {
      log.push(`${sent} -> never answered`);
      return wait(null);
    }
    if (server.answerAfterMs > 0) {
      log.push(`${sent} -> takes ${server.answerAfterMs / 1000} s`);
      await wait(server.answerAfterMs);
    }
    const answered = answer(
      server.answerAfterMs > 0 ? `${clockTime(clock.now())} answered ${request}` : sent,
      { method, name, body, after },
    );
    if (lost === "body") {
      const said = log.pop();
      log.push(`${said}${said.includes(" -> ") ? ", and" : " ->"} its body never arrives`);
      return { ...answered, json: () => wait(null) };
    }
    return answered;
  };

  /** What the server answers a request, logged under *asked*. */
  const answer = (asked, { method, name, body, after }) => {
    if (
      server.fail !== null &&
      ["any", method].includes(server.fail.method) &&
      (server.fail.onceRunning !== true || jobs.get(name)?.found === true)
    ) {
      if (server.fail.status === null) {
        log.push(`${asked} -> no answer`);
        throw new TypeError("Failed to fetch");
      }
      log.push(`${asked} -> ${server.fail.status}`);
      return {
        ...response(server.fail.status, null),
        json: async () => {
          throw new SyntaxError("Unexpected token 'S', \"Server got \"... is not valid JSON");
        },
      };
    }
    if (method === "GET") {
      if (server.failedReads > 0) {
        server.failedReads -= 1;
        log.push(`${asked} -> 503`);
        return response(503, { error: "unavailable" });
      }
      const job = jobs.get(name);
      if (job === undefined) {
        log.push(asked);
        return response(200, current(name, false, after));
      }
      log.push(`${asked} -> running`);
      const running = current(name, true);
      job.found = true;
      job.reads -= 1;
      if (job.reads === 0) {
        endJob(name);
      }
      return response(200, running);
    }
    const { key } = ROUTES[name];
    if (jobs.has(name)) {
      log.push(`${asked} -> joined`);
      return response(202, { refresh: "joined", [key]: current(name, true) });
    }
    const readersOwn = body?.retry === true || body?.selected === true;
    const hold = automaticHold(name);
    const refused =
      body?.speculative === true && server.speculativeSpent
        ? { reason: "self_ceiling", retry_at: null }
        : readersOwn && hold?.reason !== "rate_limit"
          ? null
          : hold;
    if (refused !== null) {
      log.push(`${asked} -> not_due`);
      return response(200, { refresh: "not_due", [key]: current(name) });
    }
    log.push(`${asked} -> started`);
    const started = current(name, true);
    jobs.set(name, { reads: server.runningReads, fails: server.jobsFail, found: false });
    if (server.runningReads === 0) {
      endJob(name);
    }
    return response(202, { refresh: "started", [key]: started });
  };

  const sandbox = createSdkSandbox({
    METABROWSER_REPOSITORY_CONTEXT: {
      provider: "github",
      host: "github.com",
      owner: "octo",
      name: "demo",
      served_prefix: "",
    },
    ...(deadlines
      ? {
          AbortSignal: class extends AbortSignal {
            static any(signals) {
              const any = AbortSignal.any(signals);
              if (signals.some((signal) => bounded.has(signal))) {
                bounded.add(any);
              }
              return any;
            }
            static timeout(ms) {
              deadlineLengths.push(ms);
              const controller = new AbortController();
              bounded.add(controller.signal);
              clock.after(ms, () =>
                controller.abort(new DOMException("signal timed out", "TimeoutError")),
              );
              return controller.signal;
            }
          },
        }
      : {}),
  });
  const storeApi = sandbox.MetabrowserObjectStore;
  const store = storeApi.createObjectStore({
    getScope: () => ({ revision: "rev-1", repository: "github.com/octo/demo" }),
    now: clock.now,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    isVisible: () => page.visible,
    isOnline: () => page.online,
    whenVisible(callback) {
      shownCallbacks.add(callback);
      return () => shownCallbacks.delete(callback);
    },
  });
  // The polls of a running job take no recorded time. The longer wait after a poll that
  // failed is one a reader sits through, so it passes on the session's clock.
  const POLL_MS = 1;
  storeApi.registerPulseProjections(store, {
    fetch,
    now: clock.now,
    gitPollIntervalMs: POLL_MS,
    metadataPollIntervalMs: POLL_MS,
    setTimeout: (fn, delayMs) =>
      delayMs > POLL_MS ? clock.setTimeout(fn, delayMs) : setTimeout(fn, delayMs),
    clearTimeout: (timer) =>
      typeof timer === "number" ? clock.clearTimeout(timer) : clearTimeout(timer),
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
  const openRepository = (repository) => {
    refreshed.clear();
    store.setScope({ repository });
  };
  const retryElsewhere = async (name) => {
    const mark = log.length;
    await fetch(`${ROUTES[name].route}-refresh`, {
      method: "POST",
      body: JSON.stringify({ retry: true }),
    });
    log.splice(mark);
  };
  const hide = () => {
    page.visible = false;
    store.notifyVisibility(false);
  };
  /** The browser loses its connection, or has it back, as its events tell the store. */
  const connection = (online) => {
    page.online = online;
    store.notifyConnectivity(online);
  };
  const show = async () => {
    page.visible = true;
    store.notifyVisibility(true);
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
    work: (handle) => mb.refreshWork(handle).state,
    deadlines: () => [...new Set(deadlineLengths)],
    watch,
    connection,
    openRepository,
    retryElsewhere,
    hide,
    show,
    log,
    waiting: () => shownCallbacks.size,
  };
}

/** The reads and the asks among *lines*, and the seconds between one read and the next. */
function tally(lines) {
  const readsAt = lines
    .filter((line) => line.includes(" GET "))
    .map((line) => Date.parse(`2026-12-20T${line.split(" ")[0]}Z`) / 1000);
  return {
    reads: readsAt.length,
    asks: lines.filter((line) => line.includes(" POST ")).length,
    gaps: readsAt.slice(1).map((at, index) => at - readsAt[index]),
  };
}

/**
 * Two surfaces on *ref*'s one projection. The second presses Retry as it is shown a
 * failure, for the first *retries* failures it is shown.
 */
function twoSurfaces(world, ref, retries = 0) {
  const first = world.store.projection(ref);
  const second = world.store.projection(ref);
  const seen = [world.watch(first), world.watch(second)];
  let pressed = 0;
  second.subscribe(() => {
    if (pressed < retries && world.work(second) === "failed") {
      pressed += 1;
      void second.refresh().catch(() => {});
    }
  });
  return {
    first,
    second,
    pressed: () => pressed,
    shown: () => [...new Set(seen.flat())],
    release() {
      first.release();
      second.release();
    },
  };
}

module.exports = {
  BACKOFF_MS,
  LIFT,
  NAMES,
  ROUTES,
  T0,
  clockTime,
  createWorld,
  iso,
  settle,
  tally,
  twoSurfaces,
};
