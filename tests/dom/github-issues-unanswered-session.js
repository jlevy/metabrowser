// Browserless session: what the Issues list does when a request of its own brings no answer.
// The production `/issues` page and Issues panel, each with its own controller
// (`issues-panel.js`), run on the page of github-issues-page-session.js against a recorded
// server on a recorded clock. The clock is the page's time, its timers, and each request's
// deadline, so a story passes one by moving it.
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
//   node tests/dom/github-issues-unanswered-session.js meanwhile  an ask after a failed read
//   node tests/dom/github-issues-unanswered-session.js polls  how often it reads again
//   node tests/dom/github-issues-unanswered-session.js asks   when it asks GitHub again

const { collectByClass, makeIssueObject, openPage } = require("./github-issues-page-session.js");
const { createClock, iso, settleTurns: settle } = require("./github-refresh-recorded-server.js");
const { FAULTS, recordRequests, response } = require("./unanswered-requests.js");

/** Past the deadline of a request never answered, so a scene after it sees its end. */
const REQUEST_ENDS_S = 11;
/** Past the list's next poll while a job runs. */
const POLL_S = 2;
/** The longest a list waits to read again (`UNANSWERED_READ_MAX_MS`). */
const WIDEST_WAIT_S = 30;
/** Past the polls that find a started job running, and then ended. */
const JOB_ENDS_S = 5;
/** Past the list's next ask, which it makes a window after the last, and the job it starts. */
const NEXT_ASK_ENDS_S = 70;
/** Past an ask never answered, so a long wait that ends this soon before one ends between two. */
const ASK_ENDS_S = 15;
const MINUTES = 60;
const DAYS = 24 * 60 * MINUTES;
/** How many rows the list reads at a time (`WINDOW_ROWS` in issues-panel.js). */
const WINDOW_ROWS = 100;
/** How long a list of the recorded server is fresh, and an attempt that failed holds. */
const WINDOW_MS = 60_000;

/**
 * The recorded server, as `issue_list_route.py` answers: a list that is not saved is
 * `absent`, or `pending` while a job that will save it runs, beside a `matched` of zero
 * nobody counted, and a saved one is `current` for a window and then `stale`. A job is
 * found running by the next `jobReads` reads, and `github` is how GitHub then answers it:
 * with the list, or as the outcome it ends with. An ask by itself is not due for a current
 * list or within a window of an attempt that failed, and none is under a rate limit. A
 * request takes no time here, so one sent as a window ends arrives as it does, where a real
 * one arrives after. `open` is how many open issues there are, which a read gets a window
 * of; `closed` is how many closed ones GitHub counts, and how many of them a job has read.
 * A read for labels gets the saved issues that carry them all: `bug` and `ui`, every one.
 */
function createServer({ clock, bounded }) {
  const server = Object.assign(recordRequests({ clock, bounded }), {
    saved: false,
    savedAt: clock.now(),
    jobReads: 1,
    github: "answers",
    limitLifts: Number.NaN,
    open: 2,
    closed: { github: 1, read: 1 },
  });
  let running = 0;
  /** How the last attempt ended, or null when none has left a trace. */
  /** @type {{outcome: string, message: null, reset_at: string | null, at: string} | null} */
  let attempt = null;
  const closedIssue = (at) =>
    makeIssueObject(9 - at, { state: "closed", closed_at: "2026-12-18T12:00:00Z" });
  const savedIssues = (state) => {
    const open = Array.from({ length: server.open }, (_, at) =>
      makeIssueObject(10 + server.open - at),
    );
    const closed = Array.from({ length: server.closed.read }, (_, at) => closedIssue(at));
    return state === "closed" ? closed : state === "all" ? [...open, ...closed] : open;
  };

  /**
   * The answer for the *limit* issues of *state* with all of *labels* that follow the one
   * numbered *after*.
   */
  function envelope(state, limit = WINDOW_ROWS, after = null, labels = []) {
    const base = {
      source: "https://github.com/octo/demo",
      list: state,
      has_issues_enabled: true,
      fresh_for_s: WINDOW_MS / 1000,
      refreshing: running > 0,
      last_refresh: attempt,
      facets: { authors: [], labels: [], assignees: [], milestones: [], types: [] },
      backfill_capped: false,
      next_after: null,
    };
    if (!server.saved) {
      return {
        ...base,
        state: running > 0 ? "pending" : "absent",
        reason: running > 0 ? null : "not_cached",
        total: null,
        repository_total: null,
        filter_totals: null,
        matched: 0,
        catalog_fetched: 0,
        fetched: 0,
        complete: false,
        generation: null,
        rows: [],
      };
    }
    const { github, read } = server.closed;
    const totals = { open: server.open, closed: github, all: server.open + github };
    const saved = savedIssues(state);
    const matching = saved.filter((issue) =>
      labels.every((name) => issue.labels.some((label) => label.name === name)),
    );
    const from = after === null ? 0 : matching.findIndex(({ id }) => id === after) + 1;
    const rows = matching.slice(from, from + limit);
    return {
      ...base,
      state: current() ? "current" : "stale",
      reason: null,
      total: totals[state],
      repository_total: totals.all,
      filter_totals: totals,
      matched: matching.length,
      catalog_fetched: server.open + read,
      fetched: saved.length,
      complete: read === github,
      generation: "g1",
      next_after: rows.length > 0 && from + limit < matching.length ? rows.at(-1).id : null,
      rows,
    };
  }

  function current() {
    return server.saved && clock.now() - server.savedAt <= WINDOW_MS;
  }

  /** An attempt ends as `github` has it: this view's job, or one of somebody else's. */
  function endJob(at = clock.now()) {
    const outcome = server.github === "answers" ? "succeeded" : server.github;
    attempt = {
      outcome,
      message: null,
      reset_at: outcome === "rate_limited" ? iso(server.limitLifts) : null,
      at: iso(at),
    };
    if (outcome === "succeeded") {
      Object.assign(server, { saved: true, savedAt: at });
    }
  }

  /** @param {boolean} retry @param {boolean} [reconnect] @returns {string} */
  function ask(retry, reconnect = false) {
    if (running === 0) {
      const now = clock.now();
      const limited = attempt?.reset_at && Date.parse(attempt.reset_at) > now;
      const failed = attempt !== null && attempt.outcome !== "succeeded";
      const reconnecting = reconnect && attempt?.outcome === "network_error";
      const held = failed ? !reconnecting && now - Date.parse(attempt.at) < WINDOW_MS : current();
      if (limited || (!retry && held)) {
        return "not_due";
      }
    }
    const joined = running > 0;
    running = Math.max(running, server.jobReads);
    return joined ? "joined" : "started";
  }

  async function fetch(url, init = {}) {
    const method = init.method ?? "GET";
    const { pathname, searchParams } = new URL(String(url), "http://localhost");
    const route = pathname.replace("/api/plugin/github/", "");
    const state = searchParams.get("state") ?? "open";
    if (route === "issues-prefetch") {
      return response(202, {});
    }
    if (route === "status") {
      return response(200, {
        state: server.github === "answers" ? "ok" : server.github,
        gh_minimum: "2.81.0",
        remedy: null,
      });
    }
    if (route === "cache-clear") {
      server.saved = false;
      running = 0;
      attempt = null;
      server.note("the saved data is cleared");
      return response(200, {});
    }
    const body = init.body ? JSON.parse(String(init.body)) : null;
    const limit = Number(searchParams.get("limit"));
    const after = searchParams.get("after");
    const labels = searchParams.getAll("label");
    const labelled = labels.length > 0 ? ` labelled ${labels.join(", ")}` : "";
    const read = `${state}${labelled}${after ? ` after #${after}` : limit > WINDOW_ROWS ? `, the first ${limit}` : ""}`;
    const askHow = body?.retry ? "by the reader" : body?.reconnect ? "on reconnect" : "by itself";
    const asked = `${method} ${route} ${method === "GET" ? read : askHow}`;
    const signal = init.signal ?? null;
    const say = (outcome) => server.sent(asked, signal, outcome);
    const request = { method, route, state, after };
    const none = server.unanswered(request, asked, signal);
    if (none !== null) {
      return none;
    }
    if (method === "POST") {
      const refresh = ask(body.retry === true, body.reconnect === true);
      say(refresh.replace("_", " "));
      const answer = { refresh, issues: envelope(state, 0) };
      return server.answer(
        request,
        asked,
        signal,
        response(refresh === "not_due" ? 200 : 202, answer),
      );
    }
    const answer = envelope(state, limit, after, labels);
    if (running > 0) {
      running -= 1;
      if (running === 0) {
        endJob();
      }
    }
    const { refreshing, last_refresh } = answer;
    const etag = JSON.stringify([
      answer.state,
      refreshing,
      last_refresh,
      state,
      labels,
      limit,
      after,
    ]);
    if (init.headers?.["if-none-match"] === etag) {
      say("304");
      return server.answer(request, asked, signal, response(304, null, { etag }));
    }
    say(answer.state);
    return server.answer(request, asked, signal, response(200, answer, { etag }));
  }

  return Object.assign(server, { endJob, fetch });
}

async function createTeller() {
  const clock = createClock({ settled: settle });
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

  const triggerScrollMore = (host) => {
    const sentinel = collectByClass(host, "mb-infinite-scroll-sentinel")[0];
    if (!sentinel || !visible(sentinel)) {
      throw new Error("the control to press is not on the page");
    }
    if (sentinel.dataset.state === "error") {
      const retryBtn = collectByClass(sentinel, "btn").find((el) => text(el) === "Retry");
      press(retryBtn);
      return;
    }
    host.scrollHeight = 1000;
    host.scrollTop = 10;
    host.dispatch("scroll");
    host.scrollTop = 0;
    host.scrollHeight = 2000;
  };

  /**
   * Everything a story needs of one view: how it is opened, where it says what, and the
   * navigation's Refresh, as the view registers it.
   */
  const VIEWS = {
    page() {
      const host = doc.createElement("div");
      host.scrollHeight = 2000;
      host.scrollTop = 0;
      let refresh = () => {};
      /** @type {MetabrowserCollectionHandle | null} */
      let list = null;
      const { objects } = sandbox.metabrowser;
      /** @type {(() => any) | null} */
      let readHealth = null;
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
            registerHealthProvider(_name, fn) {
              readHealth = fn;
              return () => {
                if (readHealth === fn) {
                  readHealth = null;
                }
              };
            },
            mountList(listHost, options) {
              list = options.collection;
              return objects.mountList(listHost, options);
            },
          },
        },
      );
      return {
        host,
        refresh: () => refresh(),
        health: () => readHealth?.() ?? null,
        dispose: () => view.dispose(),
        choose: (state) =>
          press(collectByClass(host, "tab-btn").find((tab) => tab.dataset.issuesFilter === state)),
        more: () => triggerScrollMore(host),
        counts: () => text(collectByClass(host, "view-header-line")[0]),
        tabs: () => {
          const buttons = collectByClass(host, "tab-btn");
          const hasAnyCount = buttons.some(
            (b) => text(collectByClass(b, "github-pulls-filter-count")[0]) !== "",
          );
          return hasAnyCount ? buttons.map(text).join(" · ") : "";
        },
        emptyClass: "mb-object-empty",
        rows: () => collectByClass(host, "github-issue-wide-number").map(text),
        // `object-list.js` draws loading rows for a list with none that is pending, once a
        // delay on the real clock has passed: what it reads, not the rows, tells it here.
        loading: () => list?.rows().length === 0 && list.freshness() === "pending",
      };
    },
    panel() {
      const host = doc.createElement("div");
      host.scrollHeight = 2000;
      host.scrollTop = 0;
      const metadata = doc.createElement("div");
      const operationalStatus = doc.createElement("div");
      let refresh = () => {};
      /** @type {(() => any) | null} */
      let readHealth = null;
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
        {
          ...sandbox.metabrowser,
          objects: {
            ...sandbox.metabrowser.objects,
            registerHealthProvider(_name, fn) {
              readHealth = fn;
              return () => {
                if (readHealth === fn) {
                  readHealth = null;
                }
              };
            },
          },
        },
      );
      return {
        host,
        status: operationalStatus,
        refresh: () => refresh(),
        health: () => readHealth?.() ?? null,
        show: (on) => view.setShown(on),
        dispose: () => view.dispose(),
        choose: (state) => view.setFilter(state),
        more: () => triggerScrollMore(host),
        counts: () => text(metadata),
        emptyClass: "github-pulls-empty",
        rows: () => collectByClass(host, "github-issue-row-number").map(text),
        loading: () => collectByClass(host, "mb-loading-block").some(visible),
      };
    },
  };

  /** Open *name* on a server of its own, which the story then makes answer or not. */
  async function open(name, prepare = () => {}) {
    sandbox.__mbManualOffline = false;
    sandbox.navigator = { onLine: true };
    sandbox.metabrowser.forgetGithubSetupStatus?.();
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
      const healthSnap = view.health?.() ?? null;
      const healthLevel =
        healthSnap?.level && healthSnap.level !== "online"
          ? `${healthSnap.level}: ${healthSnap.summary}`
          : undefined;
      return {
        asked: server.log.splice(0).map(({ line }) => line),
        counts: view.counts() || undefined,
        tabs: view.tabs?.() || undefined,
        notice: told ? text(collectByClass(told, "mb-refreshing-muted")[0]) : undefined,
        health: !told && healthLevel ? healthLevel : undefined,
        retry: button && (button.getAttribute("aria-disabled") === "true" ? "waiting" : "ready"),
        rows:
          rows.length > 3
            ? `${rows.length}, ${rows[0]} to ${rows[rows.length - 1]}`
            : rows.join(" ") || undefined,
        in_place_of_rows:
          collectByClass(view.host, view.emptyClass).filter(visible).map(text).join(" ") ||
          undefined,
        loading_rows: view.loading?.() || undefined,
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
      /** Pick *name* in the page's label filter, as a reader does in its toolbar. */
      label: (name) => act(() => page.filterHandlers().onMenuPick("label", name)),
      more: () => act(() => view.more()),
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
      setOffline: (offline, { manual = false } = {}) =>
        act(() => {
          if (manual) {
            sandbox.__mbManualOffline = offline;
            for (const listener of [
              ...(page.windowListeners.get("metabrowser:connectivity") ?? []),
            ]) {
              listener();
            }
            return;
          }
          sandbox.navigator = { onLine: !offline };
          const type = offline ? "offline" : "online";
          for (const listener of [...(page.windowListeners.get(type) ?? [])]) {
            listener();
          }
        }),
      reset: () => act(() => void sandbox.metabrowser.savedGitHubData.reset()),
      pass: (seconds) => clock.moveTo(clock.now() + seconds * 1000),
      close: () => view.dispose(),
    };
  }
  return { clock, open };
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
          server.github = "network_error";
        });
        await told.pass(JOB_ENDS_S);
        const failed = told.look();
        told.server.github = "answers";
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
    // The panel has no filter but its state's, so this is the page's alone.
    "a filter over closed issues not all saved": await (async () => {
      const stories = [];
      for (const [saved, label] of [
        [0, "docs"],
        [1, "docs"],
        [1, "bug"],
        [3, "docs"],
      ]) {
        const told = await open("page", (server) => {
          server.saved = true;
          server.closed = { github: 3, read: saved };
        });
        await told.choose("closed");
        told.look();
        await told.label(label);
        stories.push({ github_counts: 3, saved, label, chosen: told.look() });
        told.close();
      }
      return stories;
    })(),
    // A list the server answered as pending, for a job that will save it, waits no more once
    // a read of it fails. The panel says so in its counts, which this page draws none of.
    "a poll brings no answer while the list waits for its job": await (async () => {
      const told = await open("page", (server) => {
        server.jobReads = 3;
      });
      await told.pass(POLL_S);
      const waiting = told.look();
      told.server.fault = "refused";
      await told.pass(POLL_S);
      const failed = told.look();
      told.close();
      return { waiting, failed };
    })(),
    "the view is closed while a read is on its way": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, (server) => {
          server.fault = "never answered";
        });
        told.look();
        told.close();
        await told.pass(REQUEST_ENDS_S);
        stories.push({
          view,
          closed: { asked: told.server.log.splice(0).map(({ line }) => line) },
        });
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
 * What a read that brought no answer leaves once another request of the list's own ends:
 * an ask answered, or one that failed too.
 */
async function meanwhile({ open }) {
  const saved = (server) => {
    server.saved = true;
  };
  return {
    // An ask's answer is no answer to Load more, which the list then reads again by itself.
    "Load more brings no answer, and then an ask is answered": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, (server) => {
          server.saved = true;
          server.open = 250;
        });
        told.look();
        told.server.fault = "answered 500";
        told.server.faulty = ({ after }) => after !== null;
        await told.more();
        const failed = told.look();
        told.server.fault = null;
        await told.refresh();
        await told.pass(POLL_S);
        const at_last = told.look();
        told.close();
        stories.push({ view, failed, at_last });
      }
      return stories;
    })(),
    // An ask's answer, or its failure, says nothing of the rows of a filter whose own read
    // failed: those held from the filter before stay off the page until that read is
    // answered.
    "an ask ends after a filter's read brought no answer": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        for (const ask of ["answered", "fails"]) {
          const told = await open(view, saved);
          told.look();
          told.server.fault = "answered 500";
          told.server.faulty = ({ method, state }) =>
            method === "POST" ? ask === "fails" : state === "closed";
          await told.choose("closed");
          const closed = told.look();
          await told.refresh();
          const asked = told.look();
          told.server.fault = null;
          await told.pass(WIDEST_WAIT_S);
          const read = told.look();
          told.close();
          stories.push({ view, ask, closed, asked, read });
        }
      }
      return stories;
    })(),
    // Switching from a failed filter to a third filter must not briefly show the first
    // filter's rows or counts while the third filter's read is on its way.
    "a third filter is chosen after another filter's read brought no answer": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, saved);
        told.look();
        told.server.fault = "answered 500";
        told.server.faulty = ({ state }) => state === "closed";
        await told.choose("closed");
        const closed = told.look();
        told.server.fault = null;
        told.server.late = ({ state }) => (state === "all" ? 2 : 0);
        await told.choose("all");
        const while_loading_all = told.look();
        await told.pass(2);
        const all_loaded = told.look();
        told.close();
        stories.push({ view, closed, while_loading_all, all_loaded });
      }
      // On the page, picking a toolbar filter triggers synchronous listHandle.sync() while
      // the new read is still in flight — held rows from Open must still stay off screen.
      const labelled = await open("page", saved);
      labelled.look();
      labelled.server.fault = "answered 500";
      labelled.server.faulty = ({ state }) => state === "closed";
      await labelled.choose("closed");
      const closed_before_label = labelled.look();
      labelled.server.fault = null;
      labelled.server.late = ({ method }) => (method === "GET" ? 2 : 0);
      await labelled.label("bug");
      const while_loading_label = labelled.look();
      await labelled.pass(2);
      const label_loaded = labelled.look();
      labelled.close();
      return {
        stories,
        labelled: { closed_before_label, while_loading_label, label_loaded },
      };
    })(),
    // The page asks by itself for a stale list as it opens, and its reader picks a label
    // before the answer arrives.
    "a label's read brings no answer while the list's own ask is on its way": await (async () => {
      const told = await open("page", (server) => {
        server.saved = true;
        server.savedAt -= 2 * WINDOW_MS;
        server.late = ({ method }) => (method === "POST" ? 1 : 0);
      });
      const opened = told.look();
      told.server.fault = "answered 500";
      told.server.faulty = ({ method }) => method === "GET";
      await told.label("bug");
      const labelled = told.look();
      await told.pass(1);
      const answered = told.look();
      told.server.fault = null;
      await told.pass(POLL_S);
      const read = told.look();
      told.close();
      return { opened, labelled, answered, read };
    })(),
    // What the last read said of a job is not known once it failed: an ask that fails after
    // it leaves nothing on its way, and its Retry is ready.
    "a poll and then the reader's Refresh bring no answer while a job runs": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, (server) => {
          server.saved = true;
          server.jobReads = 3;
        });
        await told.refresh();
        told.look();
        told.server.fault = "answered 500";
        await told.pass(POLL_S);
        const polled = told.look();
        await told.refresh();
        const failed = told.look();
        told.close();
        stories.push({ view, polled, failed });
      }
      return stories;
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
    "a read is on its way when Refresh starts a job": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, (server) => {
          server.saved = true;
        });
        told.look();
        told.server.late = ({ method }) => (method === "GET" ? 1 : 0);
        await told.choose("closed");
        await told.refresh();
        told.server.late = () => 0;
        const pressed = told.look();
        await told.pass(JOB_ENDS_S);
        const at_last = told.look();
        told.close();
        stories.push({ view, pressed, at_last });
      }
      return stories;
    })(),
    "a poll is on its way when Load more is pressed": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        const told = await open(view, (server) => {
          server.saved = true;
          server.open = 150;
          server.jobReads = 2;
        });
        await told.refresh();
        told.look();
        told.server.late = ({ after }) => (after === null ? 1 : 0);
        await told.pass(POLL_S);
        const polled = told.look();
        await told.more();
        told.server.late = () => 0;
        const pressed = told.look();
        await told.pass(JOB_ENDS_S);
        const at_last = told.look();
        told.close();
        stories.push({ view, polled, pressed, at_last });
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
        // The read has ended when the list goes out of sight, or it is still on its way.
        for (const fault of ["refused", "never answered"]) {
          const told = await open(view, (server) => {
            server.fault = fault;
          });
          told.look();
          await look(told, false);
          await told.pass(60 * 60);
          const unseen = told.look();
          await look(told, true);
          const seen = told.look();
          told.close();
          stories.push({ view, out_of_sight, fault, unseen, seen });
        }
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

/** What a long wait comes to: how many reads there were, and the second of each ask. */
function counted(lines) {
  const sent = lines.filter((line) => !line.includes("given up"));
  const asks = sent.filter((line) => line.includes(" POST "));
  return {
    reads: sent.length - asks.length,
    asks_at_s: asks.map((line) => Number.parseFloat(line)).join(" "),
  };
}

/** What the list asks GitHub for by itself, once an ask has brought it nothing. */
async function asks({ clock, open }) {
  const old = (server) => {
    Object.assign(server, { saved: true, savedAt: clock.now() - 10 * WINDOW_MS });
  };
  const saved = (server) => {
    server.saved = true;
  };
  const sum = (told) => {
    const { asked, ...shown } = told.look();
    return { ...counted(asked), ...shown };
  };
  const ofEach = async (key, values, story) => {
    const stories = [];
    for (const value of values) {
      stories.push({ [key]: value, ...(await story(value)) });
    }
    return stories;
  };
  /** Five minutes in which no ask brings the list anything, and then one that does. */
  const fiveMinutes = async (told, mended) => {
    await told.pass(5 * MINUTES - ASK_ENDS_S);
    const while_it_cannot = sum(told);
    Object.assign(told.server, mended);
    await told.pass(NEXT_ASK_ENDS_S);
    const at_last = sum(told);
    told.close();
    return { while_it_cannot, at_last };
  };

  return {
    "GitHub cannot be reached for five minutes": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        for (const the_list of ["is not saved", "is old"]) {
          const told = await open(view, (server) => {
            if (the_list === "is old") {
              old(server);
            }
            server.github = "network_error";
          });
          stories.push({ view, the_list, ...(await fiveMinutes(told, { github: "answers" })) });
        }
      }
      return stories;
    })(),
    "the ask brings no answer for five minutes": await ofEach("fault", FAULTS, async (fault) =>
      fiveMinutes(
        await open("page", (server) => {
          server.fault = fault;
          server.faulty = ({ method }) => method === "POST";
        }),
        { fault: null },
      ),
    ),
    "the reader refreshes a current list": await ofEach(
      "but",
      ["GitHub cannot be reached", "the ask is refused"],
      async (but) => {
        const told = await open("page", (server) => {
          saved(server);
          server.faulty = ({ method }) => method === "POST";
        });
        const failing =
          but === "the ask is refused" ? { fault: "refused" } : { github: "network_error" };
        Object.assign(told.server, failing);
        await told.pass(10);
        await told.refresh();
        return fiveMinutes(told, { fault: null, github: "answers" });
      },
    ),
    "a list opens after a refresh that failed": await ofEach(
      "the_list",
      ["is current", "is not saved", "is old, and nobody was signed in"],
      async (the_list) => {
        const told = await open("page", (server) => {
          server.github = "network_error";
          if (the_list === "is current") {
            saved(server);
          }
          if (the_list === "is old, and nobody was signed in") {
            old(server);
            server.github = "not_logged_in";
          }
          server.endJob(the_list.startsWith("is old") ? server.savedAt : clock.now());
          server.github = "answers";
        });
        const opened = told.look();
        await told.pass(NEXT_ASK_ENDS_S);
        const at_last = sum(told);
        told.close();
        return { opened, at_last };
      },
    ),
    "asking again would not mend what failed": await ofEach(
      "outcome",
      ["gh_missing", "not_logged_in", "not_found_or_private", "newer_cache", "cache_unwritable"],
      async (outcome) => {
        const told = await open("page", (server) => {
          server.github = outcome;
        });
        await told.pass(10 * MINUTES);
        const ten_minutes = sum(told);
        told.server.github = "answers";
        await told.refresh();
        await told.pass(JOB_ENDS_S);
        const refreshed = sum(told);
        told.close();
        return { ten_minutes, refreshed };
      },
    ),
    // The second is past the longest delay a browser's timer takes.
    "GitHub limits the rate": await ofEach("for_s", [10 * MINUTES, 40 * DAYS], async (seconds) => {
      const lifts = clock.now() + seconds * 1000;
      const told = await open("page", (server) => {
        old(server);
        Object.assign(server, { github: "rate_limited", limitLifts: lifts });
      });
      await told.pass(10 * MINUTES - ASK_ENDS_S);
      const until_then = sum(told);
      told.server.github = "answers";
      await clock.moveTo(lifts + JOB_ENDS_S * 1000);
      const once_it_lifts = sum(told);
      told.close();
      return { until_then, once_it_lifts };
    }),
    "Refresh starts nothing": await ofEach(
      "meanwhile",
      ["more rows were loaded", "Load more is on its way"],
      async (meanwhile) => {
        const told = await open("panel", (server) => {
          saved(server);
          Object.assign(server, {
            open: 150,
            github: "rate_limited",
            limitLifts: clock.now() + 10 * MINUTES * 1000,
          });
        });
        await told.refresh();
        await told.pass(JOB_ENDS_S);
        told.look();
        told.server.late = ({ after }) =>
          after !== null && meanwhile === "Load more is on its way" ? 1 : 0;
        await told.more();
        await told.refresh();
        const pressed = told.look();
        await told.pass(JOB_ENDS_S);
        const at_last = told.look();
        told.close();
        return { pressed, at_last };
      },
    ),
    "nobody looks once a refresh has failed": await ofEach(
      "out_of_sight",
      ["the page is hidden", "another tab is shown"],
      async (where) => {
        const told = await open("panel", (server) => {
          server.github = "network_error";
        });
        const look = (on) => (where === "the page is hidden" ? told.hidePage(!on) : told.show(on));
        await told.pass(JOB_ENDS_S);
        told.look();
        await look(false);
        await told.pass(JOB_ENDS_S);
        await look(true);
        await told.pass(NEXT_ASK_ENDS_S - JOB_ENDS_S);
        const a_window_later = sum(told);
        await look(false);
        told.server.github = "answers";
        await told.pass(60 * MINUTES);
        const unseen = told.look();
        await look(true);
        await told.pass(JOB_ENDS_S);
        const seen = told.look();
        told.close();
        return { a_window_later, unseen, seen };
      },
    ),
    "another filter is chosen": await ofEach(
      "once",
      ["a refresh has failed", "the list has gone stale"],
      async (once) => {
        const told = await open("page", (server) => {
          saved(server);
          server.github = "network_error";
        });
        if (once === "a refresh has failed") {
          await told.refresh();
        }
        await told.pass(once === "a refresh has failed" ? 30 : 10 * MINUTES);
        told.look();
        await told.choose("closed");
        const chosen = told.look();
        told.close();
        return { chosen };
      },
    ),
    "nothing is asked while offline, and reconnect recovers at once": await (async () => {
      const stories = [];
      for (const view of ["page", "panel"]) {
        for (const mode of ["Work offline", "browser offline"]) {
          const manual = mode === "Work offline";
          const told = await open(view, (server) => {
            server.github = "network_error";
          });
          await told.pass(JOB_ENDS_S);
          told.look();
          await told.setOffline(true, { manual });
          await told.pass(5 * MINUTES);
          const while_offline = sum(told);
          told.server.github = "answers";
          await told.setOffline(false, { manual });
          await told.pass(JOB_ENDS_S);
          const reconnected = told.look();
          told.close();
          stories.push({ view, mode, while_offline, reconnected });
        }
      }
      // Also verify quick reconnect inside the freshness window recovers immediately.
      const quick = await open("page", (server) => {
        server.github = "network_error";
      });
      await quick.pass(JOB_ENDS_S);
      quick.look();
      await quick.setOffline(true, { manual: true });
      await quick.pass(5);
      quick.server.github = "answers";
      await quick.setOffline(false, { manual: true });
      await quick.pass(JOB_ENDS_S);
      const quick_reconnected = quick.look();
      quick.close();
      return { stories, quick_reconnected };
    })(),
  };
}

const PARTS = { first, held, meanwhile, polls, asks };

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
