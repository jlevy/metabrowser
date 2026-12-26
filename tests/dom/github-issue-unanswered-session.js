// Browserless session: what an issue's page asks for by itself when a refresh of the issue
// fails, or a request of the page's own brings no answer. The production controller
// (`createIssueController` in `issue-page.js`) sends its production requests
// (`issueRequest`) to a recorded server on a recorded clock, which is the page's timers and
// each request's deadline, so a story passes one by moving it.
//
// Every scene prints the requests since the one before, each at the second it was sent or
// given up, counted from the story's start, or, for a long wait, how many reads there were
// and when each ask was sent; then what the page's model says.
// `tests/test_github_issue_unanswered_session.py` holds the record to its invariants and
// `cli-ui-github-issue-unanswered.tryscript.md` pins it.
//
//   node tests/dom/github-issue-unanswered-session.js

const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createClock, iso, settle } = require("./github-refresh-recorded-server.js");
const { clockDeadlines } = require("./request-deadlines.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const githubDir = path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/github");

/** The ways a server that cannot answer is met. */
const FAULTS = ["refused", "answered 500", "never answered"];
/** The one more there is for what an answer carries: its body never ends. */
const UNFINISHED = "never finished";
/** How long an answer of the recorded server is fresh, and an attempt that failed holds. */
const WINDOW_MS = 60_000;
/** How long a refresh job of the recorded server runs. */
const JOB_MS = 800;
const MINUTES = 60;
/** Past the page's first ask and the job it starts. */
const FIRST_ASK_ENDS_S = 5;
/** Past the deadline of an ask never answered. */
const ASK_ENDS_S = 31;
/** Past the poll that finds an ask due, and its job: at most this long after a window. */
const NEXT_ASK_ENDS_S = 95;

/**
 * The recorded server, as `issue_route.py` answers: a saved issue is `current` for a
 * window after it was last checked and `stale` past that, or once the list has found it
 * `changed`. An ask by itself for a changed issue starts a job, and for an old one a probe,
 * which leaves no trace when it fails; within a window of an attempt that failed, and under
 * a rate limit, it is not due. `github` is how GitHub answers either: with the issue, or as
 * the outcome an attempt ends with. While `fault` is set, the requests `faulty` names get
 * no answer of the routes'.
 */
function createServer({ clock, bounded }) {
  const server = {
    github: "answers",
    limitLifts: Number.NaN,
    /** @type {string | null} */
    fault: null,
    faulty: (_request) => true,
    log: /** @type {{at: number, method: string, line: string}[]} */ ([]),
    from: clock.now(),
    saved: true,
    changed: false,
    checkedAt: clock.now() - 10 * WINDOW_MS,
  };
  let revision = 1;
  let running = false;
  /** @type {{outcome: string, message: null, reset_at: string | null, at: string} | null} */
  let attempt = null;

  const failed = () => attempt !== null && attempt.outcome !== "succeeded";

  function envelope() {
    const stale = server.changed || clock.now() - server.checkedAt > WINDOW_MS;
    return {
      state: server.saved ? (stale ? "stale" : "current") : running ? "pending" : "absent",
      reason: server.saved || running ? null : "not_cached",
      source: "https://github.com/octo/demo",
      number: 42,
      has_issues_enabled: true,
      fetched_at: server.saved ? iso(server.checkedAt) : null,
      verified_at: server.saved ? iso(server.checkedAt) : null,
      verified_by: server.saved ? "fetch" : null,
      changed: server.changed,
      record_revision: server.saved ? String(revision).padStart(64, "0") : null,
      fresh_for_s: WINDOW_MS / 1000,
      refreshing: running,
      last_refresh: attempt,
      record: server.saved
        ? {
            issue: {
              number: 42,
              title: `Issue, edition ${revision}`,
              state: "open",
              author: "ada",
              created_at: "2026-12-01T09:00:00Z",
              updated_at: "2026-12-10T09:00:00Z",
            },
            comments: [],
          }
        : null,
    };
  }

  /** An attempt ends as `github` has it: the job that runs, or one from before the story. */
  function endJob(at = clock.now()) {
    running = false;
    const outcome = server.github === "answers" ? "succeeded" : server.github;
    attempt = {
      outcome,
      message: null,
      reset_at: outcome === "rate_limited" ? iso(server.limitLifts) : null,
      at: iso(at),
    };
    if (outcome === "succeeded") {
      revision += server.saved && !server.changed ? 0 : 1;
      Object.assign(server, { saved: true, changed: false, checkedAt: at });
    }
  }

  /** @param {boolean} retry @returns {string} */
  function ask(retry) {
    if (running) {
      return "joined";
    }
    if (!retry) {
      if (!server.saved) {
        return "not_cached";
      }
      const held = failed() && clock.now() - Date.parse(attempt.at) <= WINDOW_MS;
      if (held || (attempt?.reset_at && Date.parse(attempt.reset_at) > clock.now())) {
        return "not_due";
      }
      if (!server.changed) {
        if (server.github === "answers") {
          server.checkedAt = clock.now();
        }
        return "not_due";
      }
    }
    running = true;
    clock.after(JOB_MS, () => endJob());
    return "started";
  }

  const response = (status, body, etag = null) => ({
    ok: status >= 200 && status < 300,
    status,
    headers: {
      get: (name) =>
        name === "etag"
          ? etag
          : name === "x-metabrowser-verified" && server.saved
            ? `fetch ${iso(server.checkedAt)}`
            : null,
    },
    json: async () => {
      if (body === undefined) {
        throw new SyntaxError("Unexpected token 'S', \"Server got \"... is not valid JSON");
      }
      return body;
    },
  });

  async function fetch(url, init = {}) {
    const method = init.method ?? "GET";
    const route = String(url).replace("/api/plugin/github/", "").split("?")[0];
    if (route === "issue-timeline") {
      const { record_revision } = JSON.parse(String(init.body));
      return response(200, { record_revision, state: "complete", events: [] });
    }
    const body = init.body ? JSON.parse(String(init.body)) : null;
    const what = method === "GET" ? "read" : body.retry ? "ask, as the reader" : "ask by itself";
    const signal = init.signal ?? null;
    const note = (line) => {
      const at = (clock.now() - server.from) / 1000;
      server.log.push({ at, method, line: `${String(at).padStart(4)} s ${line}` });
    };
    const say = (outcome) =>
      note(`${what}${bounded(signal) ? "" : " (no deadline)"} -> ${outcome.replace("_", " ")}`);
    if (server.fault !== null && server.faulty({ method, route })) {
      say(server.fault);
      if (server.fault === "refused") {
        throw new TypeError("Failed to fetch");
      }
      if (server.fault === "answered 500") {
        return response(500, undefined);
      }
      const nothing = new Promise((_resolve, reject) => {
        signal?.addEventListener(
          "abort",
          () => {
            note(`given up: ${what}`);
            reject(signal.reason);
          },
          { once: true },
        );
      });
      return server.fault === UNFINISHED ? { ...response(200), json: () => nothing } : nothing;
    }
    if (method === "POST") {
      const refresh = ask(body.retry === true);
      say(refresh);
      const answer = envelope();
      const held = body.held !== undefined && body.held === answer.record_revision;
      return response(refresh === "started" || refresh === "joined" ? 202 : 200, {
        refresh,
        issue: held ? { ...answer, record: undefined, record_held: true } : answer,
      });
    }
    const answer = envelope();
    const etag = JSON.stringify([
      answer.state,
      answer.refreshing,
      answer.changed,
      answer.record_revision,
      answer.last_refresh,
    ]);
    if (init.headers?.["If-None-Match"] === etag) {
      say("304");
      return response(304, null, etag);
    }
    say(answer.state);
    return response(200, answer, etag);
  }

  return Object.assign(server, { endJob, fetch });
}

async function createTeller() {
  const clock = createClock();
  const deadlines = clockDeadlines(clock);
  const sandbox = createSdkSandbox({ AbortSignal: deadlines.signals });
  globalThis.window = sandbox;
  const { createIssueController, issueRequest } = await import(
    pathToFileURL(path.join(githubDir, "issue-page.js")).href
  );

  /** Open the page of an issue, whose server *prepare* first makes what the story needs. */
  async function open(prepare = () => {}) {
    const server = createServer({ clock, bounded: deadlines.bounds });
    prepare(server);
    globalThis.fetch = server.fetch;
    const owner = new AbortController();
    let visible = true;
    let online = true;
    let shown = null;
    const controller = createIssueController(
      {
        request: issueRequest(sandbox.metabrowser, owner.signal),
        schedule: (fn, ms) => clock.setTimeout(fn, ms),
        cancel: (id) => clock.clearTimeout(id),
        now: clock.now,
        isVisible: () => visible,
        isOnline: () => online,
        render: (model) => {
          shown = model;
        },
        renderMarkdown() {},
        renderTimeline() {},
      },
      { number: 42 },
    );
    controller.start();
    await settle();

    const says = () => ({
      state: shown.status,
      issue: shown.issue?.title,
      says: shown.failure ?? shown.message ?? undefined,
      refreshing: shown.refreshing || undefined,
      can_refresh: shown.canRefresh,
    });
    const act = async (action) => {
      action();
      await settle();
    };
    return {
      server,
      /** What the page says now, and each request since the story last looked. */
      look: () => ({ asked: server.log.splice(0).map(({ line }) => line), ...says() }),
      /** The same of a long wait: its reads counted, and the second of each ask. */
      sum() {
        const sent = server.log.splice(0).filter(({ line }) => !line.includes("given up"));
        const asks = sent.filter(({ method }) => method === "POST");
        return {
          reads: sent.length - asks.length,
          asks_at_s: asks.map(({ at }) => at).join(" "),
          ...says(),
        };
      },
      refresh: () => act(() => controller.refresh()),
      hidePage: (hidden) =>
        act(() => {
          visible = !hidden;
          controller.onVisibility();
        }),
      /** The browser's `online` event wakes the page, as `mountIssuePage` wires it. */
      goOnline: (on) =>
        act(() => {
          online = on;
          if (on) {
            controller.onVisibility();
          }
        }),
      pass: (seconds) => clock.moveTo(clock.now() + seconds * 1000),
      close() {
        owner.abort();
        controller.dispose();
      },
    };
  }
  return { clock, open };
}

/** What the page asks for by itself, once an ask of its own has brought nothing. */
async function asks({ clock, open }) {
  const posts = ({ method }) => method === "POST";
  const changed = (server) => {
    server.changed = true;
  };
  const unsaved = (server) => {
    server.saved = false;
  };
  const ofEach = async (key, values, story) => {
    const stories = [];
    for (const value of values) {
      stories.push({ [key]: value, ...(await story(value)) });
    }
    return stories;
  };

  return {
    "GitHub cannot be reached for five minutes": await ofEach(
      "the_issue",
      ["was changed", "is old"],
      async (stale) => {
        const told = await open((server) => {
          server.changed = stale === "was changed";
          server.github = "network_error";
        });
        await told.pass(FIRST_ASK_ENDS_S);
        const first = told.look();
        await told.pass(5 * MINUTES - FIRST_ASK_ENDS_S);
        const while_it_cannot = told.sum();
        told.server.github = "answers";
        await told.pass(NEXT_ASK_ENDS_S);
        const at_last = told.sum();
        told.close();
        return { first, while_it_cannot, at_last };
      },
    ),
    "the ask brings no answer for five minutes": await ofEach("fault", FAULTS, async (fault) => {
      const told = await open((server) => {
        changed(server);
        server.fault = fault;
        server.faulty = posts;
      });
      const ends = fault === "never answered" ? ASK_ENDS_S : FIRST_ASK_ENDS_S;
      await told.pass(ends);
      const first = told.look();
      await told.pass(5 * MINUTES - ends);
      const while_it_cannot = told.sum();
      told.server.fault = null;
      await told.pass(NEXT_ASK_ENDS_S);
      const at_last = told.sum();
      told.close();
      return { first, while_it_cannot, at_last };
    }),
    "nothing is answered for five minutes": await ofEach(
      "fault",
      [...FAULTS, UNFINISHED],
      async (fault) => {
        const told = await open(changed);
        told.server.fault = fault;
        await told.pass(5 * MINUTES);
        const while_it_cannot = told.sum();
        told.server.fault = null;
        await told.pass(NEXT_ASK_ENDS_S);
        const at_last = told.sum();
        told.close();
        return { while_it_cannot, at_last };
      },
    ),
    "asking again would not mend what failed": await ofEach(
      "outcome",
      ["gh_missing", "gh_too_old", "not_logged_in", "not_found_or_private", "cache_unwritable"],
      async (outcome) => {
        const told = await open((server) => {
          changed(server);
          server.github = outcome;
        });
        await told.pass(10 * MINUTES);
        const ten_minutes = told.sum();
        told.server.github = "answers";
        await told.refresh();
        await told.pass(FIRST_ASK_ENDS_S);
        const refreshed = told.sum();
        told.close();
        return { ten_minutes, refreshed };
      },
    ),
    "it opens after nobody was signed in": await (async () => {
      const told = await open((server) => {
        changed(server);
        server.github = "not_logged_in";
        server.endJob(server.checkedAt);
        server.github = "answers";
      });
      await told.pass(FIRST_ASK_ENDS_S);
      const opened = told.look();
      told.close();
      return { opened };
    })(),
    "GitHub limits the rate for ten minutes": await (async () => {
      const told = await open((server) => {
        changed(server);
        server.github = "rate_limited";
        server.limitLifts = clock.now() + 10 * MINUTES * 1000;
      });
      await told.pass(10 * MINUTES);
      const until_it_lifts = told.sum();
      told.server.github = "answers";
      await told.pass(NEXT_ASK_ENDS_S);
      const at_last = told.sum();
      told.close();
      return { until_it_lifts, at_last };
    })(),
    "the reader's own Refresh fails later than the page's ask": await (async () => {
      const told = await open((server) => {
        changed(server);
        server.github = "network_error";
      });
      await told.pass(50);
      told.look();
      await told.refresh();
      await told.pass(5 * MINUTES - 50);
      const after_it = told.sum();
      told.close();
      return { after_it };
    })(),
    "an issue that is not saved": await ofEach(
      "its_first_fetch",
      ["fails", ...FAULTS.map((fault) => `is asked for, and the ask is ${fault}`)],
      async (how) => {
        const fault = FAULTS.find((one) => how.endsWith(one));
        const told = await open((server) => {
          unsaved(server);
          server.fault = fault ?? null;
          server.faulty = posts;
          server.github = "network_error";
        });
        await told.pass(5 * MINUTES);
        const while_it_cannot = told.sum();
        Object.assign(told.server, { fault: null, github: "answers" });
        await told.pass(NEXT_ASK_ENDS_S);
        const once_it_can = told.sum();
        told.close();
        return { while_it_cannot, once_it_can };
      },
    ),
    "nothing is asked": await ofEach(
      "while",
      ["the page is hidden", "the browser is offline"],
      async (out) => {
        const told = await open((server) => {
          changed(server);
          server.github = "network_error";
        });
        await told.pass(FIRST_ASK_ENDS_S);
        told.look();
        const away = (on) =>
          out === "the page is hidden" ? told.hidePage(on) : told.goOnline(!on);
        await away(true);
        told.server.github = "answers";
        await told.pass(10 * MINUTES);
        const ten_minutes = told.sum();
        await away(false);
        await told.pass(FIRST_ASK_ENDS_S);
        const back = told.look();
        told.close();
        return { ten_minutes, back };
      },
    ),
    "it changes again soon after the page's ask": await (async () => {
      const told = await open(changed);
      await told.pass(FIRST_ASK_ENDS_S);
      const first = told.look();
      changed(told.server);
      await told.pass(30);
      const again = told.look();
      told.close();
      return { first, again };
    })(),
    "ten minutes with nothing wrong": await (async () => {
      const told = await open();
      await told.pass(10 * MINUTES);
      const ten_minutes = told.sum();
      told.close();
      return { ten_minutes };
    })(),
  };
}

const PARTS = { asks };

async function main() {
  const tell = PARTS[process.argv[2] ?? "asks"];
  if (tell === undefined) {
    throw new Error(`no such part: ${process.argv[2]}`);
  }
  const record = await tell(await createTeller());
  process.stdout.write(`${JSON.stringify(record, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
