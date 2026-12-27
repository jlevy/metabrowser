// Browserless session: what an issue's page asks for by itself when a refresh of the issue
// fails, how it reads when a read of its own brings no answer, and when it asks again for
// the issue's events when they do not come. The production controller
// (`createIssueController` in `issue-page.js`) sends its production requests
// (`issueRequest`) to a recorded server on a recorded clock, which is the page's timers and
// each request's deadline, so a story passes one by moving it.
//
// Every scene prints the requests since the one before, each at the second it was sent or
// given up, counted from the story's start, or, for a long wait, how many reads there were
// and when each ask was sent; then what the page's model says.
// `tests/test_github_issue_unanswered_session.py` holds the record to its invariants and
// `cli-ui-github-issue-unanswered.tryscript.md` pins it, one console block a part.
//
//   node tests/dom/github-issue-unanswered-session.js         when it asks GitHub again
//   node tests/dom/github-issue-unanswered-session.js reads   how often it reads again
//   node tests/dom/github-issue-unanswered-session.js events  when it asks for the events again

const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createClock, iso, settleTurns: settle } = require("./github-refresh-recorded-server.js");
const { clockDeadlines } = require("./request-deadlines.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");
const { FAULTS, recordRequests, response, UNFINISHED } = require("./unanswered-requests.js");

const githubDir = path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/github");

/** How long an answer of the recorded server is fresh, and an attempt that failed holds. */
const WINDOW_MS = 60_000;
/** How long a refresh job of the recorded server runs, unless a story says otherwise. */
const JOB_MS = 800;
const MINUTES = 60;
/** Past the page's first ask and the job it starts. */
const FIRST_ASK_ENDS_S = 5;
/** Past the page's first slow read, half a second after its first ask, by less than one. */
const SLOW_READ_SENT_S = 31;
/** Past the deadline of an ask never answered. */
const ASK_ENDS_S = 31;
/** Past the poll that finds an ask due, and its job: at most this long after a window. */
const NEXT_ASK_ENDS_S = 95;
/** The longest the page waits to read again (`UNANSWERED_READ_MAX_MS`). */
const WIDEST_WAIT_S = 30;
/** While a job the page's first ask started runs. */
const JOB_RUNS_S = 1;
/** How long each answer of a slow server takes: longer than the page's fast poll waits. */
const SLOW_ANSWER_S = 2;
/** How long a job runs that outlasts the server's silence. */
const LONG_JOB_S = 50;
/** How long the page waits to read an issue that is current (`ISSUE_SLOW_POLL_MS`). */
const SLOW_POLL_S = 30;
/** How long a slow ask takes, within its deadline. */
const SLOW_ASK_S = 25;
/** How long after a read is sent the reader presses Refresh, for an ask that outlasts it. */
const PRESSED_AFTER_S = 10;
/** The wait a held answer names here: unlike a window, so what it is taken for shows. */
const HELD_S = 150;

/** What `issue_timeline.py` says of the issue's events, but for the events that come. */
const EVENTS = {
  "come in full": { state: "complete" },
  "come in part": { state: "partial", retryable: true },
  "cannot be read now": { state: "unavailable", retryable: true },
  "are held by the budget": { state: "unavailable", retryable: true, retry_after_s: HELD_S },
  "cannot be read": { state: "unavailable" },
};

/**
 * The recorded server, as `issue_route.py` answers: a saved issue is `current` for a
 * window after it was last checked and `stale` past that, or once the list has found it
 * `changed`. An ask by itself for a changed issue starts a job, and for an old one a probe,
 * which leaves no trace when it fails; within a window of an attempt that failed, and under
 * a rate limit, it is not due. `github` is how GitHub answers either: with the issue, or as
 * the outcome an attempt ends with. `events` is how the issue's events are answered for, one
 * more for each edition of it; `eventsAsked` is when they were asked for.
 */
function createServer({ clock, bounded }) {
  const server = Object.assign(recordRequests({ clock, bounded }), {
    github: "answers",
    jobMs: JOB_MS,
    limitLifts: Number.NaN,
    saved: true,
    changed: false,
    checkedAt: clock.now() - 10 * WINDOW_MS,
    recoveredAt: Number.NaN,
    refuseRefreshCode: /** @type {string | null} */ (null),
    events: "come in full",
    eventsAsked: /** @type {number[]} */ ([]),
  });
  const from = clock.now();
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
      const recovered =
        attempt?.outcome === "network_error" &&
        Number.isFinite(server.recoveredAt) &&
        Date.parse(attempt.at) < server.recoveredAt;
      const held = failed() && !recovered && clock.now() - Date.parse(attempt.at) <= WINDOW_MS;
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
    clock.after(server.jobMs, () => endJob());
    return "started";
  }

  async function fetch(url, init = {}) {
    const method = init.method ?? "GET";
    const route = String(url).replace("/api/plugin/github/", "").split("?")[0];
    const body = init.body ? JSON.parse(String(init.body)) : null;
    if (route === "issue-timeline") {
      server.eventsAsked.push((clock.now() - from) / 1000);
      // Without GitHub it has only what it saved, which is nothing here.
      const said = EVENTS[body.cached_only ? "cannot be read" : server.events];
      const count = { complete: revision + 1, partial: 1, unavailable: 0 }[said.state];
      return (
        server.unanswered({ method, route }, "events", init.signal ?? null) ??
        response(200, {
          record_revision: body.record_revision,
          ...said,
          events: Array.from({ length: count }, (_, id) => ({ kind: "comment", id: `${id + 1}` })),
        })
      );
    }
    const what = method === "GET" ? "read" : body.retry ? "ask, as the reader" : "ask by itself";
    const signal = init.signal ?? null;
    const say = (outcome) => server.sent(what, signal, outcome.replace("_", " "));
    const request = { method, route };
    const none = server.unanswered(request, what, signal);
    if (none !== null) {
      return none;
    }
    if (method === "POST") {
      if (server.refuseRefreshCode !== null) {
        say("refused 429");
        return server.answer(
          request,
          what,
          signal,
          response(429, { code: server.refuseRefreshCode }),
        );
      }
      const refresh = ask(body.retry === true);
      say(refresh);
      const answer = envelope();
      const held = body.held !== undefined && body.held === answer.record_revision;
      const status = refresh === "started" || refresh === "joined" ? 202 : 200;
      return server.answer(
        request,
        what,
        signal,
        response(status, {
          refresh,
          issue: held ? { ...answer, record: undefined, record_held: true } : answer,
        }),
      );
    }
    const answer = envelope();
    const etag = JSON.stringify([
      answer.state,
      answer.refreshing,
      answer.changed,
      answer.record_revision,
      answer.last_refresh,
    ]);
    const headers = {
      etag,
      ...(server.saved ? { "x-metabrowser-verified": `fetch ${iso(server.checkedAt)}` } : {}),
    };
    if (init.headers?.["If-None-Match"] === etag) {
      say("304");
      return server.answer(request, what, signal, response(304, null, headers));
    }
    say(answer.state);
    return server.answer(request, what, signal, response(200, answer, headers));
  }

  return Object.assign(server, { endJob, fetch });
}

async function createTeller() {
  const clock = createClock({ settled: settle });
  const deadlines = clockDeadlines(clock);
  const sandbox = createSdkSandbox({ AbortSignal: deadlines.signals });
  globalThis.window = sandbox;
  const { createIssueController, issueRequest } = await import(
    pathToFileURL(path.join(githubDir, "issue-page.js")).href
  );

  /** Open the page of an issue, whose server *prepare* first makes what the story needs. */
  async function open(prepare = () => {}, { online = true } = {}) {
    const server = createServer({ clock, bounded: deadlines.bounds });
    prepare(server);
    globalThis.fetch = server.fetch;
    const owner = new AbortController();
    let visible = true;
    let shown = null;
    let eventsShown = 0;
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
        renderTimeline: ({ events }) => {
          eventsShown = events.length;
        },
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
      offers: shown.remedy ?? undefined,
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
        const asks = sent.filter(({ line }) => line.includes(" ask"));
        return {
          reads: sent.length - asks.length,
          asks_at_s: asks.map(({ at }) => at).join(" "),
          ...says(),
        };
      },
      /** When the issue's events were asked for since the story last looked, and how many show. */
      events: () => ({
        asked_at_s: server.eventsAsked.splice(0).join(" "),
        on_show: eventsShown,
      }),
      refresh: () => act(() => controller.refresh()),
      /** Retry, where the page offers to read again. */
      retry: () => act(() => controller.start()),
      hidePage: (hidden) =>
        act(() => {
          visible = !hidden;
          controller.onVisibility();
        }),
      /** The browser's connectivity events wake or pause the page, as `mountIssuePage` wires them. */
      goOnline: (on) =>
        act(() => {
          online = on;
          if (on) {
            server.recoveredAt = clock.now();
          }
          controller.onConnectivityChange();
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

/** What a story makes only the page's asks for the issue fail with. */
const asking = ({ route }) => route === "issue-refresh";

/** GitHub has changed the issue since it was saved, so a page that opens asks for it. */
function changed(server) {
  server.changed = true;
}

async function ofEach(key, values, story) {
  const stories = [];
  for (const value of values) {
    stories.push({ [key]: value, ...(await story(value)) });
  }
  return stories;
}

/** How often the page reads while a read of its own brings no answer, and what it offers. */
async function reads({ clock, open }) {
  return {
    "the first read brings no answer": await ofEach(
      "fault",
      [...FAULTS, UNFINISHED],
      async (fault) => {
        const told = await open((server) => {
          server.fault = fault;
        });
        await told.pass(5 * MINUTES);
        const while_it_cannot = told.sum();
        await told.retry();
        const pressed = told.look();
        told.server.fault = null;
        await told.pass(fault === "never answered" || fault === UNFINISHED ? ASK_ENDS_S : 0);
        await told.pass(WIDEST_WAIT_S);
        const by_itself = told.look();
        told.close();
        return { while_it_cannot, pressed, by_itself };
      },
    ),
    "Retry is pressed once the server answers": await (async () => {
      const told = await open((server) => {
        server.fault = "refused";
      });
      await told.pass(MINUTES);
      told.look();
      told.server.fault = null;
      await told.retry();
      const pressed = told.look();
      told.close();
      return { pressed };
    })(),
    "the server stops while a refresh runs": await ofEach("fault", FAULTS, async (fault) => {
      const told = await open(changed);
      await told.pass(JOB_RUNS_S);
      told.look();
      told.server.fault = fault;
      await told.pass(5 * MINUTES - JOB_RUNS_S);
      const while_it_cannot = told.sum();
      told.server.fault = null;
      await told.pass(WIDEST_WAIT_S + (fault === "never answered" ? ASK_ENDS_S : 0));
      const at_last = told.look();
      changed(told.server);
      await told.refresh();
      await told.pass(FIRST_ASK_ENDS_S);
      const changed_again = told.look();
      told.close();
      return { while_it_cannot, at_last, changed_again };
    }),
    // It has read the job running once, so what answers it first after that is a 304.
    "a refresh runs on after the server was away": await (async () => {
      const told = await open((server) => {
        changed(server);
        server.jobMs = LONG_JOB_S * 1000;
      });
      await told.pass(2 * JOB_RUNS_S);
      const before = told.look();
      told.server.fault = "refused";
      await told.pass(WIDEST_WAIT_S - 2 * JOB_RUNS_S);
      told.server.fault = null;
      await told.pass(LONG_JOB_S - WIDEST_WAIT_S);
      const while_it_runs = told.sum();
      await told.pass(FIRST_ASK_ENDS_S);
      const at_last = told.look();
      told.close();
      return { before, while_it_runs, at_last };
    })(),
    // A read that fails while the reader's ask is on its way is answered by the ask, which
    // brings the issue as a read does. One that would come due meanwhile is not sent.
    "a read would fail while the reader's Refresh is on its way": await ofEach(
      "the_read",
      ["comes due during the ask", "is on its way as the reader presses Refresh"],
      async (read) => {
        const during = read === "comes due during the ask";
        const told = await open((server) => {
          server.checkedAt = clock.now();
        });
        told.look();
        Object.assign(told.server, {
          fault: during ? "answered 500" : "never answered",
          faulty: ({ method }) => method === "GET",
          late: ({ method }) => (method === "POST" ? SLOW_ASK_S : 0),
        });
        // Refresh is pressed just before the read of a current issue is due, or once that
        // read is on its way, so that it is given up before the ask is answered.
        await told.pass(during ? SLOW_POLL_S - 1 : SLOW_POLL_S + PRESSED_AFTER_S);
        await told.refresh();
        await told.pass(SLOW_ASK_S);
        const answered = told.look();
        told.close();
        return { answered };
      },
    ),
    "a server is slow to answer": await ofEach(
      "and",
      [
        "another tab is looked at meanwhile",
        "the reader's Refresh is refused meanwhile",
        "the reader presses Retry, for it had refused the first read",
      ],
      async (and) => {
        const retries = and.startsWith("the reader presses Retry");
        const told = await open((server) => {
          server.late = ({ method }) => (method === "GET" ? SLOW_ANSWER_S : 0);
          server.fault = retries ? "refused" : null;
        });
        await told.pass(SLOW_ANSWER_S / 4);
        if (retries) {
          told.server.fault = null;
          await told.retry();
        } else if (and.startsWith("another tab")) {
          await told.hidePage(true);
          await told.pass(SLOW_ANSWER_S / 4);
          await told.hidePage(false);
        } else {
          Object.assign(told.server, { fault: "refused", faulty: asking });
          await told.refresh();
          told.server.fault = null;
        }
        await told.pass(5 * SLOW_ANSWER_S);
        const ten_seconds = told.look();
        told.close();
        return { ten_seconds };
      },
    ),
    // Read failures and 429 refresh refusals take precedence over `canRefresh` and older
    // `last_refresh` outcomes on both absent and saved issues.
    "a read or refused Refresh fails over an absent issue or prior refresh failure": await ofEach(
      "case",
      [
        "absent issue, read fails",
        "saved issue with prior refresh failure, read fails",
        "saved issue with prior refresh failure, Refresh returns 429",
      ],
      async (which) => {
        const absent = which.startsWith("absent");
        const told = await open(
          (server) => {
            if (absent) {
              server.saved = false;
            } else {
              changed(server);
              server.github = "network_error";
            }
          },
          { online: !absent },
        );
        if (absent) {
          told.look();
          told.server.fault = "refused";
          told.server.faulty = ({ method }) => method === "GET";
          await told.goOnline(true);
        } else {
          await told.pass(FIRST_ASK_ENDS_S);
          told.look();
          if (which.includes("429")) {
            told.server.refuseRefreshCode = "too_many";
            await told.refresh();
          } else {
            told.server.fault = "refused";
            told.server.faulty = ({ method }) => method === "GET";
            await told.pass(SLOW_POLL_S);
          }
        }
        const failed = told.look();
        told.close();
        return { failed };
      },
    ),
    // An in-flight poll is aborted when an ask starts, and neither schedulePoll nor a tab
    // returning sends extra polls during the ask or erases a 429 refusal.
    "an ask replaces an in-flight read and keeps its refusal": await (async () => {
      const duringAsk = await open((server) => {
        server.saved = false;
        server.late = ({ method }) => (method === "GET" ? 1 : 5);
      });
      await duringAsk.pass(0.5);
      duringAsk.look();
      await duringAsk.refresh();
      await duringAsk.pass(1);
      await duringAsk.hidePage(true);
      await duringAsk.hidePage(false);
      await duringAsk.pass(5);
      const no_overlap = duringAsk.look();
      duringAsk.close();

      const refused = await open((server) => {
        server.checkedAt = clock.now();
      });
      refused.look();
      refused.server.late = ({ method }) => (method === "GET" ? 2 : 0);
      await refused.pass(SLOW_POLL_S + 0.5);
      refused.server.refuseRefreshCode = "too_many";
      await refused.refresh();
      await refused.pass(5);
      const kept_refusal = refused.look();
      refused.close();
      return { no_overlap, kept_refusal };
    })(),
  };
}

/** What the page asks for by itself, once an ask of its own has brought nothing. */
async function asks({ clock, open }) {
  const unsaved = (server) => {
    server.saved = false;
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
        server.faulty = asking;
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
          server.faulty = asking;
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
    "a read is on its way when the reader presses Refresh": await (async () => {
      const told = await open();
      await told.pass(FIRST_ASK_ENDS_S);
      told.server.late = ({ method }) => (method === "GET" ? 1 : 0);
      await told.pass(SLOW_READ_SENT_S - FIRST_ASK_ENDS_S);
      told.look();
      changed(told.server);
      told.server.late = () => 0;
      await told.refresh();
      const pressed = told.look();
      await told.pass(FIRST_ASK_ENDS_S);
      const at_last = told.look();
      told.close();
      return { pressed, at_last };
    })(),
    "a manual Refresh fails before any automatic ask": await ofEach(
      "outcome",
      ["not_logged_in", "network_error"],
      async (outcome) => {
        const told = await open((server) => {
          server.checkedAt = clock.now();
          server.github = outcome;
        });
        told.look();
        told.server.changed = true;
        await told.refresh();
        await told.pass(outcome === "not_logged_in" ? 10 * MINUTES : 30);
        const after_refresh = told.sum();
        told.close();
        return { after_refresh };
      },
    ),
    "connectivity recovers soon after network_error": await ofEach(
      "the_issue",
      ["is stale", "is absent"],
      async (kind) => {
        const told = await open((server) => {
          if (kind === "is absent") {
            unsaved(server);
          } else {
            changed(server);
          }
          server.github = "network_error";
        });
        await told.pass(FIRST_ASK_ENDS_S);
        const failed = told.look();
        await told.goOnline(false);
        told.server.github = "answers";
        await told.pass(5);
        await told.goOnline(true);
        await told.pass(FIRST_ASK_ENDS_S);
        const recovered = told.look();
        told.close();
        return { failed, recovered };
      },
    ),
    "ten minutes with nothing wrong": await (async () => {
      const told = await open();
      await told.pass(10 * MINUTES);
      const ten_minutes = told.sum();
      told.close();
      return { ten_minutes };
    })(),
  };
}

/** When the page asks for the issue's events again, and which of them it shows meanwhile. */
async function events({ open }) {
  const answers = (server, how) => {
    const unanswered = FAULTS.includes(how);
    Object.assign(server, {
      events: unanswered ? "come in full" : how,
      fault: unanswered ? how : null,
      faulty: ({ route }) => route === "issue-timeline",
    });
  };
  /** A story's page, for whose events the server answers as *how* until they come at last. */
  async function awaited(how, seconds) {
    const told = await open((server) => answers(server, how));
    await told.pass(seconds);
    const until_then = told.events();
    answers(told.server, "come in full");
    await told.pass(Math.max(HELD_S, ASK_ENDS_S) + NEXT_ASK_ENDS_S);
    const at_last = told.events();
    told.close();
    return { until_then, at_last };
  }

  return {
    "they come in full only after five minutes": await ofEach(
      "until_then_they",
      ["cannot be read now", "come in part"],
      (how) => awaited(how, 5 * MINUTES),
    ),
    "the ask for them brings no answer for five minutes": await ofEach("fault", FAULTS, (fault) =>
      awaited(fault, 5 * MINUTES),
    ),
    "the budget holds them for ten minutes": {
      wait_named_s: HELD_S,
      ...(await awaited("are held by the budget", 10 * MINUTES)),
    },
    "asking again would not bring them": await (async () => {
      const told = await open((server) => answers(server, "cannot be read"));
      await told.pass(10 * MINUTES);
      const ten_minutes = told.events();
      told.close();
      return { ten_minutes };
    })(),
    "the issue changes, and its new events cannot be read at first": await (async () => {
      const told = await open();
      await told.pass(FIRST_ASK_ENDS_S);
      const before = told.events();
      changed(told.server);
      answers(told.server, "cannot be read now");
      await told.refresh();
      await told.pass(FIRST_ASK_ENDS_S);
      const at_first = told.events();
      answers(told.server, "come in full");
      await told.pass(NEXT_ASK_ENDS_S);
      const at_last = told.events();
      told.close();
      return { before, at_first, at_last };
    })(),
    "they are due while the server answers no read": await (async () => {
      const told = await open((server) => answers(server, "cannot be read now"));
      await told.pass(FIRST_ASK_ENDS_S);
      const before = told.events();
      Object.assign(told.server, { fault: "refused", faulty: () => true, events: "come in full" });
      await told.pass(5 * MINUTES);
      const while_it_cannot = told.events();
      told.server.fault = null;
      await told.pass(WIDEST_WAIT_S);
      const at_last = told.events();
      told.close();
      return { before, while_it_cannot, at_last };
    })(),
    "the browser is offline when the page opens": await (async () => {
      const told = await open(() => {}, { online: false });
      await told.pass(5 * MINUTES);
      const offline = told.events();
      await told.goOnline(true);
      const online_again = told.events();
      told.close();
      return { offline, online_again };
    })(),
    "ten minutes with nothing wrong": await (async () => {
      const told = await open();
      await told.pass(10 * MINUTES);
      const ten_minutes = told.events();
      told.close();
      return { ten_minutes };
    })(),
  };
}

const PARTS = { asks, reads, events };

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
