// The GitHub contributors routes as the server answers them, on a session's recorded
// clock, for the sessions that run the production Contributors tab and Overview panel
// against them (`contributors-identity-stories.js`, `repo-pulse-session.js`).
//
// Every rule here was read off the real server, a served checkout with a fake `gh`
// (2026-12-25), and names the code that makes it, in
// `builtin_plugins/github/contributors.py` unless it says otherwise:
//
// - The envelope (`build_contributors_envelope`) is `absent` with nothing saved, its
//   reason the last failure or `not_cached`. It is `current` with an attribution or a
//   profile saved and the last refresh not failed, and otherwise `stale`, which pull
//   request counts alone make. Its `hold` is the one the page's own automatic ask would
//   meet, and null while a job runs. A commit GitHub does not have is remembered and
//   never listed.
// - A POST (`refresh_verdict`, `start_refresh`) that names nothing is `not_due`. While a
//   job runs every ask is `joined`, and that job reads only what its own ask named; the
//   answer's envelope shows the job it joined. A held ask is `not_due`, and so is one
//   with nothing due. Any other is `started`.
// - Holds (`refresh_hold`, `gh_budget.py`): a failed job backs automatic asks off for one
//   freshness window; over the hourly ceiling they are refused with no time named; a
//   speculative ask is refused without a hold once its share is spent. A reader's `retry`
//   passes all three.
// - Due targets (`filter_due_targets`): a commit GitHub answered for is not asked for
//   again, linked or not, nor one it lacked within the freshness window, unless `retry`.
//   A profile is asked for again once it is stale (`_is_profile_stale`), an hour after it
//   was fetched, which the envelope says of it and is `stale` for.
// - A contributor's own `selected` lookup (`start_refresh`, `_is_refreshing`) is a job of
//   its own beside the batch job: it joins only a lookup of the same contributor, passes
//   every hold as a reader's ask does, and reads that contributor's profile. Every envelope
//   but another contributor's says `refreshing` while it runs.
// - A job that reaches a failing GitHub writes nothing but its failure.
// - `POST cache-clear` (`cache_clear_handler` in `sidekick.py`, `clear_pulls` in
//   `pull_record.py`; read off the real server on 2026-12-26) answers `cleared` and drops
//   everything saved for the repository: attributions, profiles, the commits GitHub
//   lacked, the last refresh, and the Pulls catalog's counts. The envelope is then
//   `absent` and `not_cached`, and every target is due again.
// - A route that raises answers HTTP 200 with the dispatcher's `plugin_error` body
//   (`_plugin_error_response` in `plugin_loader/static_assets.py`, read off the real
//   server on 2026-12-26): the server answers no plugin route with a 5xx. A request to a
//   stopped server gets no answer, which Chromium's `fetch` rejects with a `TypeError`.
//
// A request this server cannot answer as the real one does fails the session: `asked`
// throws what went wrong, since a view swallows a failed request. So does a page that
// asks without end (`BURST_CAP`).

const ROUTE = "/api/plugin/github/contributors";
const REFRESH_ROUTE = `${ROUTE}-refresh`;
const CLEAR_ROUTE = "/api/plugin/github/cache-clear";
const SOURCE = "https://github.com/octo/demo";
const READER = "gh:octo-reader";
const T0 = Date.parse("2026-12-20T15:00:00Z");
// The server's freshness window (`FRESHNESS_WINDOW_S` in `mirror_refresh.py`): how long a
// failed job backs automatic asks off, and how long a commit GitHub lacked is remembered.
// `tests/test_contributors_session.py` holds this copy to the server's constant.
const FRESHNESS_WINDOW_MS = 60_000;
// How long a profile stays fresh (`CONTRIBUTOR_PROFILES_TTL_S` in `settings.py`), held to
// the server's constant by the same test.
const PROFILE_TTL_MS = 3_600_000;
// A page that asks again as each request fails asks without end, and the recorded clock
// moves only when a story moves it. More requests than this at one instant fail the
// session, and the request over the cap is never answered, which is what ends the loop.
const BURST_CAP = 20;
// Pull request counts the Pulls catalog saved, for an author who is none of a session's
// contributors: what makes an envelope `stale` before any identity is known.
const PULL_COUNTS = { contributor: { open: 2, merged: 0, closed: 0, total: 2, reviews: null } };

// Three authors for a session's rows. Alice's commit is on GitHub under her account. Bob's
// is there, and GitHub links its author to no account. Fae has not pushed hers.
const ALICE = "a11ce".padEnd(40, "0");
const BOB = "b0b".padEnd(40, "0");
const FAE = "fae".padEnd(40, "0");
/** The contributor ID Git gives the author of *oid*. */
const gitIdOf = (oid) => `git:${oid.slice(0, 12)}`;
/** What GitHub knows of them as a story begins; a story that pushes a commit adds it. */
const knownToGitHub = () => ({
  commits: new Map([
    [ALICE, { login: "octo-alice", gitId: gitIdOf(ALICE) }],
    [BOB, { login: null, gitId: gitIdOf(BOB) }],
  ]),
  names: { "octo-alice": "Alice", "octo-fae": "Fae", "octo-zed": "Zed" },
});

const iso = (ms) => new Date(ms).toISOString().replace(".000Z", "Z");
/** *ms* on the session's clock as the time since the session began. */
const since = (ms) => `+${((ms - T0) / 1000).toFixed(2)}s`;
/** *text* with every full commit ID cut to its first seven characters. */
const shortOids = (text) => text.replace(/\b([0-9a-f]{7})[0-9a-f]{33}\b/g, "$1");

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
 * The session's clock, the timers armed on it, and a `Date` that reads it, for the SDK a
 * session loads (`createSdkSandbox({ Date: clock.Date })`), so the page's clock and the
 * server's are this one.
 */
function createRecordedClock() {
  let now = T0;
  let nextId = 1;
  /** @type {Map<number, {at: number, fn: () => void}>} */
  const timers = new Map();
  const clock = {
    now: () => now,
    setTimeout(fn, delayMs = 0) {
      const id = nextId;
      nextId += 1;
      timers.set(id, { at: now + delayMs, fn });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
    /** Move the clock to *ms*, firing each timer due by then at its own time, in order. */
    async moveTo(ms) {
      // A page that rearms at once would fire without end: a loop fails the move.
      for (let fired = 0; ; fired += 1) {
        if (fired > 2000) {
          throw new Error(`more than 2000 timers fired before ${since(ms)}: a loop`);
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
    /** Move the clock *ms* on. */
    advance: (ms) => clock.moveTo(now + ms),
  };
  clock.Date = class RecordedDate extends Date {
    constructor(...args) {
      if (args.length === 0) {
        super(now);
      } else {
        super(...args);
      }
    }
    static now() {
      return now;
    }
  };
  return clock;
}

/**
 * The recorded server for one repository.
 *
 * @param {ReturnType<typeof createRecordedClock>} clock
 * @param {{
 *   commits: Map<string, {login: string | null, gitId: string}>,
 *   names: Record<string, string>,
 * }} github what GitHub knows: the commits it has, each with its author's account or null
 *   for none, and each account's display name. A commit it does not have is not pushed.
 * @param {{pullCounts?: boolean, jobMs?: number}} [options] whether the Pulls catalog has
 *   saved pull request counts, as a page that has loaded has, and how long a job takes
 */
function createContributorsServer(clock, github, options = {}) {
  let pullCounts = options.pullCounts !== false;
  const jobMs = options.jobMs ?? 2000;
  const server = {
    /** GitHub answers every query HTTP 500. */
    githubDown: false,
    /** The hourly ceiling on automatic asks is spent. */
    overCeiling: false,
    /** The share kept for speculative asks is spent. */
    shareSpent: false,
    /** How far the server's clock is behind the session's. */
    lagMs: 0,
    /** The contributors routes raise, and each answers the dispatcher's `plugin_error`. */
    raising: false,
    /**
     * What becomes of a request on its way to the server: null for nothing; "no answer"
     * when the server is stopped; "HTTP 500" when something in front of it answers in
     * its place, as a proxy does, since the server itself never answers these routes so;
     * "aborted" when it is given up with an `AbortError` that nothing in the page asked
     * for and no other request follows, as a deadline that aborts does to a request.
     *
     * @type {null | "no answer" | "HTTP 500" | "aborted"}
     */
    lost: null,
  };
  /** @type {Map<string, string | null>} */
  const byOid = new Map();
  /** @type {Map<string, string>} */
  const byGitId = new Map();
  /** @type {Map<string, string>} login -> when its profile was fetched */
  const profiles = new Map();
  /** @type {Map<string, number>} commit GitHub lacked -> when it said so, on the server's clock */
  const lacked = new Map();
  let lastRefresh = null;
  /** @type {number | null} */
  let backoffUntil = null;
  /**
   * The jobs running: the one batch job under `BATCH`, and a contributor's own lookup
   * under its login.
   *
   * @type {Map<string, {oids: string[], logins: string[]}>}
   */
  const jobs = new Map();
  const BATCH = "";
  let revision = 0;
  /** @type {unknown[]} */
  const failures = [];
  /** @type {{at: number, text: string, poll: boolean, count: number, last: number}[]} */
  const log = [];
  /** @type {{arrived: Promise<void>, arrive: () => void} | null} */
  let delayed = null;
  // The requests made at one instant of the clock, counted against `BURST_CAP`.
  let burstAt = Number.NaN;
  let burst = 0;

  const serverNow = () => clock.now() - server.lagMs;

  /**
   * Record *text* at the clock's time. A read that says what an earlier read of the same
   * run of reads said, as a poll of a running job does, is counted on that line.
   *
   * @param {string} text
   * @param {boolean} [poll] whether this is a read
   */
  const note = (text, poll = false) => {
    if (poll) {
      for (let index = log.length - 1; index >= 0 && log[index].poll; index -= 1) {
        if (log[index].text === text) {
          log[index].count += 1;
          log[index].last = clock.now();
          return;
        }
      }
    }
    log.push({ at: clock.now(), text, poll, count: 1, last: clock.now() });
  };

  const automaticHold = () => {
    if (server.overCeiling) {
      return { reason: "self_ceiling", retry_at: null };
    }
    return backoffUntil !== null && serverNow() < backoffUntil
      ? { reason: "backoff", retry_at: iso(backoffUntil) }
      : null;
  };

  /** @param {string} fetchedAt when a profile was fetched */
  const profileStale = (fetchedAt) => serverNow() - Date.parse(fetchedAt) >= PROFILE_TTL_MS;

  /** @param {string | null} [login] the contributor whose page asks, or null for none */
  const envelope = (login = null) => {
    const refreshing = jobs.has(BATCH) || (login === null ? jobs.size > 0 : jobs.has(login));
    const hold = refreshing ? null : automaticHold();
    const hasRows = byOid.size > 0 || profiles.size > 0;
    const failed = lastRefresh !== null && lastRefresh.outcome !== "succeeded";
    const anyStale = [...profiles.values()].some(profileStale);
    if (!hasRows && byGitId.size === 0 && !pullCounts) {
      return {
        state: "absent",
        reason: failed ? lastRefresh.outcome : "not_cached",
        freshness: "absent",
        source: SOURCE,
        reader: null,
        revision: null,
        refreshing,
        hold,
        last_refresh: lastRefresh,
        attributions_by_oid: {},
        attributions_by_git_id: {},
        profiles: {},
        pulls_by_login: {},
        pulls_limited: false,
        recent_pulls: [],
      };
    }
    const freshness = hasRows && !failed && !anyStale ? "current" : "stale";
    return {
      state: freshness,
      reason: null,
      freshness,
      source: SOURCE,
      reader: READER,
      revision: `rev-${revision}`,
      refreshing,
      hold,
      last_refresh: lastRefresh,
      attributions_by_oid: Object.fromEntries(byOid),
      attributions_by_git_id: Object.fromEntries(byGitId),
      profiles: Object.fromEntries(
        [...profiles].map(([login, fetchedAt]) => [
          login,
          {
            login,
            name: github.names[login] ?? null,
            avatar_url: null,
            avatar_url_large: null,
            is_bot: false,
            bio: null,
            company: null,
            location: null,
            website_url: null,
            html_url: `https://github.com/${login}`,
            followers: null,
            public_repos: null,
            created_at: null,
            fetched_at: fetchedAt,
            stale: profileStale(fetchedAt),
          },
        ]),
      ),
      pulls_by_login: pullCounts ? PULL_COUNTS : {},
      pulls_limited: false,
      recent_pulls: [],
    };
  };

  /** What an envelope says, for the log. */
  const said = (env) =>
    [
      env.state,
      env.refreshing ? "a job is running" : null,
      env.hold === null
        ? null
        : env.hold.retry_at === null
          ? `held (${env.hold.reason})`
          : `held (${env.hold.reason}) until ${since(Date.parse(env.hold.retry_at))}`,
    ]
      .filter(Boolean)
      .join(", ");

  /**
   * The job under *key* ends: it reads GitHub for what its own ask named, and saves the
   * answer.
   *
   * @param {string} key
   */
  const finishJob = (key) => {
    const ended = /** @type {{oids: string[], logins: string[]}} */ (jobs.get(key));
    jobs.delete(key);
    const at = iso(serverNow());
    const asked = shortOids(JSON.stringify([...ended.oids, ...ended.logins]));
    if (server.githubDown) {
      note(`GitHub is asked about ${asked} and answers HTTP 500`);
      lastRefresh = {
        outcome: "github_unavailable",
        message: "GitHub answered HTTP 500",
        reset_at: null,
        at,
      };
      backoffUntil = serverNow() + FRESHNESS_WINDOW_MS;
      return;
    }
    note(`GitHub is asked about ${asked} and answers`);
    for (const oid of ended.oids) {
      const commit = github.commits.get(oid);
      if (commit === undefined) {
        lacked.set(oid, serverNow());
        continue;
      }
      lacked.delete(oid);
      byOid.set(oid, commit.login);
      if (commit.login !== null) {
        byGitId.set(commit.gitId, commit.login);
        profiles.set(commit.login, at);
      }
    }
    for (const login of ended.logins) {
      if (Object.hasOwn(github.names, login)) {
        profiles.set(login, at);
      }
    }
    revision += 1;
    lastRefresh = { outcome: "succeeded", message: null, reset_at: null, at };
    backoffUntil = null;
  };

  /**
   * Judge one ask as `refresh_verdict` and `start_refresh` do.
   *
   * @param {Record<string, unknown>} body
   * @returns {"started" | "joined" | "not_due"}
   */
  const judge = (body) => {
    const oids = Array.isArray(body.sample_oids) ? body.sample_oids : [];
    const logins = Array.isArray(body.logins) ? body.logins : [];
    if (oids.length === 0 && logins.length === 0) {
      return "not_due";
    }
    const key = body.selected === true ? String(logins[0]) : BATCH;
    if (jobs.has(key)) {
      return "joined";
    }
    const retry = body.retry === true;
    const readersOwn = retry || body.selected === true;
    if (
      !readersOwn &&
      ((body.speculative === true && server.shareSpent) || automaticHold() !== null)
    ) {
      return "not_due";
    }
    const dueOids = oids.filter((oid) => {
      if (byOid.has(oid)) {
        return retry && byOid.get(oid) === null;
      }
      const lackedAt = lacked.get(oid);
      return lackedAt === undefined || retry || serverNow() >= lackedAt + FRESHNESS_WINDOW_MS;
    });
    const dueLogins = logins.filter((login) => {
      const fetchedAt = profiles.get(login);
      return retry || fetchedAt === undefined || profileStale(fetchedAt);
    });
    if (dueOids.length === 0 && dueLogins.length === 0) {
      return "not_due";
    }
    jobs.set(key, { oids: dueOids, logins: dueLogins });
    clock.setTimeout(() => finishJob(key), jobMs);
    return "started";
  };

  /**
   * Discard everything saved for the repository, as a reset of saved GitHub data asks.
   * Only the clear read off the real server is answered: one that finds every job ended
   * and no hold standing.
   */
  const clearSavedData = () => {
    if (
      server.lost !== null ||
      server.raising ||
      jobs.size > 0 ||
      lastRefresh === null ||
      automaticHold() !== null
    ) {
      throw server.fail(new Error("a cache-clear no recorded answer fits"));
    }
    byOid.clear();
    byGitId.clear();
    profiles.clear();
    lacked.clear();
    lastRefresh = null;
    backoffUntil = null;
    pullCounts = false;
    note("POST cache-clear -> cleared");
    return response(200, { cleared: 1, source: SOURCE });
  };

  /**
   * Answer a request to a contributors route or the clear of saved data, or null for any
   * other route.
   *
   * @param {unknown} url
   * @param {{method?: string, body?: unknown, signal?: AbortSignal}} [init]
   */
  server.fetch = async (url, init = {}) => {
    const { pathname, search, searchParams } = new URL(String(url), "http://localhost");
    const method = init.method ?? "GET";
    if (method === "POST" && pathname === CLEAR_ROUTE) {
      return clearSavedData();
    }
    const reads = method === "GET" && pathname === ROUTE;
    if (!reads && (method !== "POST" || pathname !== REFRESH_ROUTE)) {
      return null;
    }
    const body = reads ? null : JSON.parse(String(init.body));
    const asked = reads ? `GET contributors${search}` : `POST ${shortOids(JSON.stringify(body))}`;
    if (clock.now() !== burstAt) {
      burstAt = clock.now();
      burst = 0;
    }
    burst += 1;
    if (burst > BURST_CAP) {
      if (burst === BURST_CAP + 1) {
        server.fail(new Error(`more than ${BURST_CAP} requests at ${since(clock.now())}: a loop`));
      }
      return new Promise(() => {});
    }
    if (!reads && delayed !== null) {
      const { arrived } = delayed;
      delayed = null;
      note(`${asked} is on its way`);
      const aborted = await new Promise((resolve) => {
        init.signal?.addEventListener("abort", () => resolve(true), { once: true });
        void arrived.then(() => resolve(init.signal?.aborted === true));
      });
      if (aborted) {
        note(`${asked} is abandoned before it arrives`);
        throw new DOMException("The request was aborted.", "AbortError");
      }
    }
    // What the request meets where it arrives, which a server stopped since it was sent
    // is not there to answer.
    if (server.lost === "no answer") {
      note(`${asked} gets no answer`);
      throw new TypeError("Failed to fetch");
    }
    if (server.lost === "aborted") {
      note(`${asked} is aborted`);
      throw new DOMException("The operation was aborted.", "AbortError");
    }
    if (server.lost === "HTTP 500") {
      note(`${asked} -> HTTP 500`);
      return {
        ok: false,
        status: 500,
        headers: { get: () => null },
        json: async () => {
          throw new SyntaxError("Unexpected token 'I', \"Internal S\"... is not valid JSON");
        },
      };
    }
    if (server.raising) {
      note(`${asked} -> plugin_error`);
      return response(200, {
        type: "plugin_error",
        plugin: "github",
        route: reads ? "contributors" : "contributors-refresh",
        error: "Could not load this view's data.",
        detail: "RuntimeError: the route raised",
        warning:
          "Metabrowser returned a degraded plugin warning instead of a server 500. " +
          "Check the server log for the traceback.",
      });
    }
    if (reads) {
      const env = envelope(searchParams.get("login"));
      note(`GET contributors${search} -> ${said(env)}`, true);
      return response(200, env);
    }
    const verdict = judge(body);
    note(`${asked} -> ${verdict}`);
    return response(verdict === "not_due" ? 200 : 202, {
      refresh: verdict,
      contributors: envelope(body.selected === true ? String(body.logins[0]) : null),
      status_route: ROUTE,
    });
  };

  /** Fail the session with *error*: a request that no recorded answer fits. */
  server.fail = (error) => {
    failures.push(error);
    return error;
  };

  /** Another page of the same repository asks, as a tab open elsewhere does. */
  server.otherPageAsks = (body) => {
    note(`(another page) POST ${shortOids(JSON.stringify(body))} -> ${judge(body)}`);
  };

  /**
   * Write what the page's reader *did* among the requests, at the time they did it: a
   * view sends a reader's Refresh as it sends a Retry, so only the story can say which.
   *
   * @param {string} did
   */
  server.reader = (did) => {
    note(`the reader ${did}`);
  };

  /**
   * Keep the page's next POST on its way until the returned function is called: the
   * server has not seen it, and never does if the page abandons it first.
   */
  server.delayNextPost = () => {
    /** @type {() => void} */
    let arrive = () => {};
    const arrived = new Promise((resolve) => {
      arrive = () => resolve(undefined);
    });
    delayed = { arrived, arrive };
    return arrive;
  };

  /** The requests since the last call, each at the time it was made. */
  server.asked = () => {
    if (failures.length > 0) {
      throw failures[0];
    }
    return log
      .splice(0)
      .map((entry) =>
        entry.count === 1
          ? `${since(entry.at)} ${entry.text}`
          : `${since(entry.at)} ${entry.text} (${entry.count} times, the last at ${since(entry.last)})`,
      );
  };

  return server;
}

module.exports = {
  ALICE,
  BOB,
  FAE,
  FRESHNESS_WINDOW_MS,
  PROFILE_TTL_MS,
  T0,
  gitIdOf,
  knownToGitHub,
  createContributorsServer,
  createRecordedClock,
  response,
  settle,
  since,
};
