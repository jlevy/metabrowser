// Browserless session: what the Issues list does when a request of its own brings no answer.
// The production `/issues` page and Issues panel, each with its own controller
// (`issues-panel.js`), run on the page of github-issues-page-session.js against a recorded
// server on a recorded clock. The clock is the page's timers and each request's deadline,
// so a story passes one by moving it.
//
// Every scene prints the requests since the one before, each at the second it was sent or
// given up, counted from the story's start, and with the rows it is for when they are not
// the first hundred, then what the view shows, leaving out what it does not: its counts,
// its notice with the state of its Retry, its rows, which on the page are those in view,
// and what it says in place of rows. `tests/test_github_issues_unanswered_session.py`
// holds the record to its invariants and `cli-ui-github-issues-unanswered.tryscript.md`
// pins it, one console block a part.
//
//   node tests/dom/github-issues-unanswered-session.js        the first read, and Retry
//   node tests/dom/github-issues-unanswered-session.js held   an ask, Load more, a filter, a reset
//   node tests/dom/github-issues-unanswered-session.js polls  how often it reads again

const { collectByClass, makeIssueObject, openPage } = require("./github-issues-page-session.js");
const { createClock, settle } = require("./github-refresh-recorded-server.js");
const { FAULTS, recordRequests, response } = require("./unanswered-requests.js");

/** Past the deadline of a request never answered, so a scene after it sees its end. */
const REQUEST_ENDS_S = 11;
/** Past the list's next poll while a job runs. */
const POLL_S = 2;
/** The longest a list waits to read again (`UNANSWERED_READ_MAX_MS`). */
const WIDEST_WAIT_S = 30;
/** Past the polls that find a started job running, and then ended. */
const JOB_ENDS_S = 5;
/** How many rows the list reads at a time (`WINDOW_ROWS` in issues-panel.js). */
const WINDOW_ROWS = 100;

/**
 * The recorded server, as `issue_list_route.py` answers: a list that is not saved is
 * `absent`, or `pending` while a job that will save it runs, beside a `matched` of zero
 * nobody counted. A job is found running by the next `jobReads` reads and has then saved
 * the list, or, while `jobsFail`, could not reach GitHub. `open` is how many open issues
 * there are, which a read gets a window of; `closed` is how many closed ones GitHub counts,
 * and how many of them a job has read.
 */
function createServer({ clock, bounded }) {
  const server = Object.assign(recordRequests({ clock, bounded }), {
    saved: false,
    jobReads: 1,
    jobsFail: false,
    open: 2,
    closed: { github: 1, read: 1 },
  });
  let running = 0;
  /** @type {Record<string, unknown> | null} */
  let failure = null;
  const closedIssue = makeIssueObject(9, { state: "closed", closed_at: "2026-12-18T12:00:00Z" });
  const savedIssues = (state) =>
    state === "closed"
      ? [closedIssue].slice(0, server.closed.read)
      : Array.from({ length: server.open }, (_, at) => makeIssueObject(10 + server.open - at));

  /** The answer for the *limit* issues of *state* that follow the one numbered *after*. */
  function envelope(state, limit = WINDOW_ROWS, after = null) {
    const base = {
      source: "https://github.com/octo/demo",
      list: state,
      has_issues_enabled: true,
      fresh_for_s: 60,
      refreshing: running > 0,
      facets: { authors: [], labels: [], assignees: [], milestones: [], types: [] },
      backfill_capped: false,
      next_after: null,
    };
    if (!server.saved) {
      return {
        ...base,
        state: running > 0 ? "pending" : "absent",
        reason: running > 0 ? null : "not_cached",
        last_refresh: failure,
        total: null,
        repository_total: null,
        filter_totals: null,
        matched: 0,
        catalog_fetched: 0,
        complete: false,
        generation: null,
        rows: [],
      };
    }
    const { github, read } = server.closed;
    const totals = { open: server.open, closed: github, all: server.open + github };
    const saved = savedIssues(state);
    const from = after === null ? 0 : saved.findIndex(({ id }) => id === after) + 1;
    const rows = saved.slice(from, from + limit);
    return {
      ...base,
      state: "current",
      reason: null,
      last_refresh: {
        outcome: "succeeded",
        message: null,
        reset_at: null,
        at: "2026-12-20T15:00:00Z",
      },
      total: totals[state],
      repository_total: totals.all,
      filter_totals: totals,
      matched: saved.length,
      catalog_fetched: server.open + read,
      complete: read === github,
      generation: "g1",
      next_after: from + limit < saved.length ? rows[rows.length - 1].id : null,
      rows,
    };
  }

  async function fetch(url, init = {}) {
    const method = init.method ?? "GET";
    const { pathname, searchParams } = new URL(String(url), "http://localhost");
    const route = pathname.replace("/api/plugin/github/", "");
    const state = searchParams.get("state") ?? "open";
    if (route === "issues-prefetch") {
      return response(202, {});
    }
    if (route === "cache-clear") {
      server.saved = false;
      running = 0;
      server.note("the saved data is cleared");
      return response(200, {});
    }
    const body = init.body ? JSON.parse(String(init.body)) : null;
    const limit = Number(searchParams.get("limit"));
    const after = searchParams.get("after");
    const read = `${state}${after ? ` after #${after}` : limit > WINDOW_ROWS ? `, the first ${limit}` : ""}`;
    const asked = `${method} ${route} ${method === "GET" ? read : body.retry ? "by the reader" : "by itself"}`;
    const signal = init.signal ?? null;
    const say = (outcome) => server.sent(asked, signal, outcome);
    const none = server.unanswered({ method, route, state, after }, asked, signal);
    if (none !== null) {
      return none;
    }
    if (method === "POST") {
      const joined = running > 0;
      running = Math.max(running, server.jobReads);
      say(joined ? "joined" : "started");
      return response(202, { refresh: joined ? "joined" : "started", issues: envelope(state) });
    }
    const answer = envelope(state, limit, after);
    if (running > 0) {
      running -= 1;
      if (running === 0 && server.jobsFail) {
        failure = {
          outcome: "network_error",
          message: "could not connect",
          reset_at: null,
          at: "2026-12-20T15:00:00Z",
        };
      } else if (running === 0) {
        server.saved = true;
        failure = null;
      }
    }
    const etag = JSON.stringify([answer.state, answer.refreshing, state, limit, after]);
    if (init.headers?.["if-none-match"] === etag) {
      say("304");
      return response(304, null, { etag });
    }
    say(answer.state);
    return response(200, answer, { etag });
  }

  return Object.assign(server, { fetch });
}

async function createTeller() {
  const clock = createClock();
  const page = await openPage(clock);
  const { doc, sandbox, pageMod, panelMod, deadlines } = page;
  /** @type {Set<() => void>} */
  const onVisibility = new Set();
  doc.addEventListener = (type, listener, { signal } = {}) => {
    if (type === "visibilitychange") {
      onVisibility.add(listener);
      signal?.addEventListener("abort", () => onVisibility.delete(listener), { once: true });
    }
  };
  const text = (el) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
  /** Press a control the story says is there: one that is not fails the session. */
  const press = (el) => {
    if (!el) {
      throw new Error("the control to press is not on the page");
    }
    el.dispatch("click");
  };
  const visible = (el) => {
    for (let at = el; at; at = at.parentNode) {
      if (at.hidden === true) {
        return false;
      }
    }
    return el !== undefined && el !== null;
  };

  /**
   * Everything a story needs of one view: how it is opened, where it says what, and the
   * navigation's Refresh, as the view registers it.
   */
  const VIEWS = {
    page() {
      const host = doc.createElement("div");
      let refresh = () => {};
      const { objects } = sandbox.metabrowser;
      const view = pageMod.mountIssuesPage(
        host,
        {},
        {
          ...sandbox.metabrowser,
          objects: {
            ...objects,
            registerRefreshPart(_name, handler) {
              refresh = handler;
              return () => {};
            },
          },
        },
      );
      return {
        host,
        refresh: () => refresh(),
        dispose: () => view.dispose(),
        choose: (state) =>
          press(collectByClass(host, "tab-btn").find((tab) => tab.dataset.issuesFilter === state)),
        more: () => collectByClass(host, "btn").find((el) => text(el) === "Load more issues"),
        counts: () => text(collectByClass(host, "view-header-line")[0]),
        rows: () => collectByClass(host, "github-issue-wide-number").map(text),
      };
    },
    panel() {
      const host = doc.createElement("div");
      const metadata = doc.createElement("div");
      const operationalStatus = doc.createElement("div");
      let refresh = () => {};
      const view = panelMod.mountIssuesPanel(
        host,
        {
          issuesNav: {
            filter: "open",
            current: null,
            shown: true,
            checkout: false,
            toolbar: doc.createElement("div"),
            metadata,
            operationalStatus,
            refreshParts: {
              provide(_name, handler) {
                refresh = handler;
                return () => {};
              },
            },
            scrollRoot: host,
            open() {},
            pageFor: () => null,
            onPageChange: () => () => {},
            filterChanged() {},
            onIssuesDisabled() {},
          },
        },
        sandbox.metabrowser,
      );
      return {
        host,
        status: operationalStatus,
        refresh: () => refresh(),
        show: (on) => view.setShown(on),
        dispose: () => view.dispose(),
        choose: (state) => view.setFilter(state),
        more: () => collectByClass(host, "btn").find((el) => text(el) === "Load more"),
        counts: () => text(metadata),
        rows: () => collectByClass(host, "github-issue-row-number").map(text),
      };
    },
  };

  /** Open *name* on a server of its own, which the story then makes answer or not. */
  async function open(name, prepare = () => {}) {
    const server = createServer({ clock, bounded: deadlines.bounds });
    prepare(server);
    page.serve(server.fetch);
    // The page takes its filter from the address, where the story before may have left one.
    sandbox.history.replaceState(null, "", "/issues");
    const view = VIEWS[name]();
    await settle();

    const notice = () =>
      collectByClass(view.status ?? view.host, "operational-status").find(visible);
    const retryButton = () => {
      const told = notice();
      return told && collectByClass(told, "btn").find((el) => visible(el) && text(el) === "Retry");
    };
    /** What the view shows now, and what its server was asked since the story last looked. */
    function look() {
      const told = notice();
      const button = retryButton();
      const rows = view.rows();
      return {
        asked: server.log.splice(0).map(({ line }) => line),
        counts: view.counts() || undefined,
        notice: told ? text(collectByClass(told, "mb-refreshing-muted")[0]) : undefined,
        retry: button && (button.getAttribute("aria-disabled") === "true" ? "waiting" : "ready"),
        rows:
          rows.length > 3
            ? `${rows.length}, ${rows[0]} to ${rows[rows.length - 1]}`
            : rows.join(" ") || undefined,
        in_place_of_rows:
          collectByClass(view.host, "github-pulls-empty").filter(visible).map(text).join(" ") ||
          undefined,
      };
    }
    const act = async (action) => {
      action();
      await settle();
    };
    return {
      server,
      look,
      choose: (state) => act(() => view.choose(state)),
      more: () => act(() => press(view.more())),
      retry: () => act(() => press(retryButton())),
      refresh: () => act(() => view.refresh()),
      show: (on) => act(() => view.show(on)),
      hidePage: (hidden) =>
        act(() => {
          doc.visibilityState = hidden ? "hidden" : "visible";
          for (const listener of [...onVisibility]) {
            listener();
          }
        }),
      reset: () => act(() => void sandbox.metabrowser.savedGitHubData.reset()),
      pass: (seconds) => clock.moveTo(clock.now() + seconds * 1000),
      close: () => view.dispose(),
    };
  }
  return { open };
}

/** Tell *story* of both views and every way a server that cannot answer is met. */
async function ofEach(story) {
  const stories = [];
  for (const view of ["page", "panel"]) {
    for (const fault of FAULTS) {
      stories.push({ view, fault, ...(await story(view, fault)) });
    }
  }
  return stories;
}

/** The first read of the list brings no answer, and the reader presses Retry. */
async function first({ open }) {
  return {
    "the first read brings no answer": await ofEach(async (view, fault) => {
      const told = await open(view, (server) => {
        server.fault = fault;
      });
      const opened = told.look();
      await told.pass(REQUEST_ENDS_S);
      const failed = told.look();
      await told.retry();
      const pressed = told.look();
      await told.pass(REQUEST_ENDS_S);
      const failed_again = told.look();
      told.server.fault = null;
      await told.retry();
      const answered = told.look();
      await told.pass(JOB_ENDS_S);
      const at_last = told.look();
      told.close();
      return { opened, failed, pressed, failed_again, answered, at_last };
    }),
  };
}

/** What a view holds, when a later request of its own brings no answer. */
async function held({ open }) {
  const saved = (server) => {
    server.saved = true;
  };
  return {
    "the ask for a list that is not saved brings no answer": await ofEach(async (view, fault) => {
      const told = await open(view, (server) => {
        server.fault = fault;
        server.faulty = ({ method }) => method === "POST";
      });
      const opened = told.look();
      await told.pass(REQUEST_ENDS_S);
      const failed = told.look();
      told.server.fault = null;
      await told.retry();
      const pressed = told.look();
      told.close();
      return { opened, failed, pressed };
    }),
    "the job for a list that is not saved cannot reach GitHub": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, (server) => {
          server.jobsFail = true;
        });
        await told.pass(JOB_ENDS_S);
        const failed = told.look();
        told.server.jobsFail = false;
        await told.retry();
        const pressed = told.look();
        told.close();
        stories.push({ view, failed, pressed });
      }
      return stories;
    })(),
    "a reader's Refresh brings no answer": await ofEach(async (view, fault) => {
      const told = await open(view, saved);
      const opened = told.look();
      told.server.fault = fault;
      await told.refresh();
      await told.pass(REQUEST_ENDS_S);
      const failed = told.look();
      told.close();
      return { opened, failed };
    }),
    "Load more brings no answer": await ofEach(async (view, fault) => {
      const told = await open(view, (server) => {
        server.saved = true;
        server.open = 250;
      });
      const opened = told.look();
      const fail = async () => {
        told.server.fault = fault;
        await told.more();
        if (fault === "never answered") {
          await told.pass(REQUEST_ENDS_S);
        }
        told.server.fault = null;
        return told.look();
      };
      const failed = await fail();
      await told.retry();
      const pressed = told.look();
      const failed_again = await fail();
      await told.pass(WIDEST_WAIT_S);
      const at_last = told.look();
      told.close();
      return { opened, failed, pressed, failed_again, at_last };
    }),
    "a filter's read brings no answer": await ofEach(async (view, fault) => {
      const told = await open(view, saved);
      told.look();
      told.server.fault = fault;
      told.server.faulty = ({ state }) => state === "closed";
      await told.choose("closed");
      await told.pass(REQUEST_ENDS_S);
      const closed = told.look();
      await told.choose("open");
      const open_again = told.look();
      told.close();
      return { closed, open_again };
    }),
    "another filter is chosen while Load more is on its way": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, (server) => {
          server.saved = true;
          server.open = 150;
        });
        told.look();
        told.server.fault = "never answered";
        await told.more();
        await told.choose("closed");
        stories.push({ view, chosen: told.look() });
        told.close();
      }
      return stories;
    })(),
    "a saved list holds no closed issues": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        for (const github of [1, 0]) {
          const told = await open(view, (server) => {
            server.saved = true;
            server.closed = { github, read: 0 };
          });
          told.look();
          await told.choose("closed");
          stories.push({ view, github_counts: github, closed: told.look() });
          told.close();
        }
      }
      return stories;
    })(),
    "the saved data is reset while a read is on its way": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, (server) => {
          server.fault = "never answered";
          server.faulty = ({ method }) => method === "GET";
        });
        told.look();
        told.server.fault = null;
        await told.reset();
        const reset = told.look();
        await told.pass(JOB_ENDS_S);
        const at_last = told.look();
        told.close();
        stories.push({ view, reset, at_last });
      }
      return stories;
    })(),
    "the saved data is reset while the panel is not shown": await (async () => {
      const told = await open("panel", saved);
      told.look();
      await told.show(false);
      await told.reset();
      const reset = told.look();
      await told.show(true);
      const shown = told.look();
      await told.pass(JOB_ENDS_S);
      const at_last = told.look();
      told.close();
      return { reset, shown, at_last };
    })(),
  };
}

/**
 * What a long run of requests comes to: the reads, the asks, and the seconds from the end
 * of one read, answered or given up, to the next.
 */
function tally(lines) {
  const reads = lines.filter((line) => line.includes(" GET "));
  const at = (line) => Number.parseFloat(line);
  const waits = [];
  let ended = null;
  for (const line of reads) {
    if (!line.includes("given up") && ended !== null) {
      waits.push(at(line) - ended);
    }
    ended = at(line);
  }
  return {
    reads: reads.filter((line) => !line.includes("given up")).length,
    asks: lines.filter((line) => line.includes(" POST ")).length,
    seconds_between_them: waits.join(" "),
  };
}

/** How often the list reads again when a read brings no answer, and when it does not. */
async function polls({ open }) {
  const reads = ({ method }) => method === "GET";
  return {
    "one poll brings no answer while a job runs": await ofEach(async (view, fault) => {
      const told = await open(view);
      told.look();
      told.server.fault = fault;
      told.server.faulty = reads;
      await told.pass(POLL_S);
      if (fault === "never answered") {
        await told.pass(REQUEST_ENDS_S);
      }
      const failed = told.look();
      told.server.fault = null;
      await told.pass(JOB_ENDS_S);
      const at_last = told.look();
      told.close();
      return { failed, at_last };
    }),
    "nothing is answered for five minutes": await ofEach(async (view, fault) => {
      const told = await open(view);
      told.look();
      told.server.fault = fault;
      await told.pass(5 * 60);
      const { asked, ...shown } = told.look();
      told.server.fault = null;
      await told.pass(WIDEST_WAIT_S + JOB_ENDS_S);
      const at_last = told.look();
      told.close();
      return { while_it_cannot: { ...tally(asked), ...shown }, at_last };
    }),
    "Refresh is pressed once the server can answer again": await ofEach(async (view, fault) => {
      const told = await open(view);
      told.server.fault = fault;
      await told.pass(5 * 60);
      told.look();
      told.server.fault = null;
      await told.refresh();
      await told.pass(JOB_ENDS_S);
      const at_last = told.look();
      told.close();
      return { at_last };
    }),
    "a poll brings no answer once more rows were loaded": await ofEach(async (view, fault) => {
      const told = await open(view, (server) => {
        server.saved = true;
        server.open = 150;
      });
      await told.more();
      await told.refresh();
      const grown = told.look();
      told.server.fault = fault;
      await told.pass(POLL_S);
      if (fault === "never answered") {
        await told.pass(REQUEST_ENDS_S);
      }
      const failed = told.look();
      told.server.fault = null;
      await told.retry();
      const pressed = told.look();
      told.close();
      return { grown, failed, pressed };
    }),
    "Load more is not answered while a job runs": await (async () => {
      const stories = [];
      // Each has the list read again by itself when no read of it is on its way.
      for (const [view, meanwhile] of [
        ["page", "the next poll comes due"],
        ["panel", "the next poll comes due"],
        ["page", "Refresh is pressed"],
        ["panel", "the page is hidden, and shown again"],
      ]) {
        const told = await open(view, (server) => {
          server.saved = true;
          server.open = 150;
          server.jobReads = 3;
        });
        await told.refresh();
        told.look();
        told.server.fault = "never answered";
        told.server.faulty = ({ after }) => after !== null;
        await told.more();
        if (meanwhile === "Refresh is pressed") {
          await told.refresh();
        } else if (meanwhile === "the page is hidden, and shown again") {
          await told.hidePage(true);
          await told.hidePage(false);
        }
        await told.pass(REQUEST_ENDS_S - 2);
        const waited_for = told.look();
        await told.pass(2);
        const failed = told.look();
        told.server.fault = null;
        await told.pass(WIDEST_WAIT_S);
        const at_last = told.look();
        told.close();
        stories.push({ view, meanwhile, waited_for, failed, at_last });
      }
      return stories;
    })(),
    "Retry is pressed while the list reads again by itself": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        for (const failed of ["the first read", "Load more"]) {
          const told = await open(view, (server) => {
            server.saved = true;
            server.open = 150;
            server.fault = failed === "the first read" ? "never answered" : null;
          });
          if (failed === "Load more") {
            told.server.fault = "never answered";
            await told.more();
          }
          await told.pass(REQUEST_ENDS_S + 3);
          const reading = told.look();
          told.server.fault = null;
          await told.retry();
          const pressed = told.look();
          told.close();
          stories.push({ view, failed, reading, pressed });
        }
      }
      return stories;
    })(),
    "nothing is answered while nobody looks": await (async () => {
      const stories = [];
      for (const [view, out_of_sight] of [
        ["page", "the page is hidden"],
        ["panel", "the page is hidden"],
        ["panel", "another tab is shown"],
      ]) {
        const look = (told, on) =>
          out_of_sight === "the page is hidden" ? told.hidePage(!on) : told.show(on);
        const told = await open(view, (server) => {
          server.fault = "refused";
        });
        told.look();
        await look(told, false);
        await told.pass(60 * 60);
        const unseen = told.look();
        await look(told, true);
        const seen = told.look();
        told.close();
        stories.push({ view, out_of_sight, unseen, seen });
      }
      return stories;
    })(),
    "a list with nothing to wait for": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, (server) => {
          server.saved = true;
        });
        const opened = told.look();
        await told.pass(60 * 60);
        const an_hour_later = told.look();
        told.close();
        stories.push({ view, opened, an_hour_later });
      }
      return stories;
    })(),
  };
}

const PARTS = { first, held, polls };

async function main() {
  const tell = PARTS[process.argv[2] ?? "first"];
  if (tell === undefined) {
    throw new Error(`no such part: ${process.argv[2]}`);
  }
  const RealDateNow = Date.now;
  const record = await tell(await createTeller());
  Date.now = RealDateNow;
  process.stdout.write(`${JSON.stringify(record, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
