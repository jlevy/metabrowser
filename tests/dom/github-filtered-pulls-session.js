// Browserless session: the Pull requests page under a filter (mb-uuta), through the
// production code that decides when its rows are read and what may be said of them
// (builtin_plugins/github/filtered-pulls.js, `createFilteredPulls` and
// `describeFilteredPulls`, with `catalogKey` from pulls-panel.js).
//
// The server is a stand-in that answers `GET /api/plugin/github/pulls` from a small catalog:
// every third pull request is a bug and every fourth is in the milestone. A read waits until
// the session settles it, and `follow` is what the list's controller does each time it hears
// of the list. Each step says what it asked the server for, and what the page shows then:
// the header's line, the list, the status area, and the foot. A step that asks for nothing
// has no `asks`.
//
// `walk` puts random events through the same window, and counts what the invariants need:
// how many reads ran at once; how often one that failed was followed by another at once; how
// many walks read more often than something asked them to (the list moved, or the reader
// opened a filter, wanted more, or pressed Retry), and how many ended with no answer; how
// often rows at rest were older than the list; and how often what the page said was not
// true of the catalog its rows were read from, or kept back a failed read of its own and the
// Retry that reads it again, with how often each thing was said.
//
// `node tests/dom/github-filtered-pulls-session.js` prints the record;
// tests/test_github_filtered_pulls_session.py holds it to its invariants.

const path = require("node:path");
const { pathToFileURL } = require("node:url");
require("./operational-requests-fixture.js");

const github = path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/github");
globalThis.window ??= {};
globalThis.window.metabrowser ??= {};

const settle = async () => {
  for (let turn = 0; turn < 6; turn += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};

/** What a row of the stand-in's catalog matches, by parameter. */
const MATCHES = {
  label: (row, value) => value === "bug" && row.number % 3 === 0,
  milestone: (row, value) => value === "v1" && row.number % 4 === 0,
};
/** The fields the rows an earlier version saved lack, as the route names them. */
const LATER = ["assignee", "milestone", "review"];

/** Nothing comes back to a read: it cannot be sent, or its deadline passes. */
const UNANSWERED = {
  unsent: () => new TypeError("Failed to fetch"),
  late: () => new DOMException("deadline", "TimeoutError"),
};
/**
 * What comes back is not the list. A route that raises, or answers a status of 500 or more,
 * reaches the browser as a 200 of this type (`_plugin_error_response` in
 * plugin_loader/static_assets.py), which a helper around `fetch` may throw instead.
 */
const ROUTE_FAILS = {
  raised: () => ({ status: 200, body: { type: "plugin_error", error: "staged" } }),
  thrown: () => new Error("staged"),
  refused: () => ({ status: 500, body: { error: "staged" } }),
};
const FAILS = Object.values({ ...UNANSWERED, ...ROUTE_FAILS });

/** A saved list, and the route over it. */
function createServer() {
  const catalog = {
    saved: false,
    newest: 0,
    oldest: 1,
    total: 0,
    generation: 0,
    scans: 0,
    complete: false,
    stale: false,
    fields: true,
  };
  const rows = () => {
    const out = [];
    for (let number = catalog.newest; catalog.saved && number >= catalog.oldest; number -= 1) {
      out.push({ number, type: "pull-request" });
    }
    return out;
  };
  const envelope = (found, matched, following, extra = {}) => ({
    state: catalog.saved ? (catalog.stale ? "stale" : "current") : "absent",
    reason: catalog.saved ? null : "not_cached",
    source: "https://github.com/octo/demo",
    list: "open",
    fetched_at: catalog.saved ? `scan ${catalog.scans}` : null,
    reader: catalog.saved ? "gh:ada" : null,
    refreshing: false,
    total: catalog.saved ? catalog.total : null,
    fetched: rows().length,
    catalog_fetched: rows().length,
    generation: catalog.saved ? `1:${catalog.generation}` : null,
    complete: catalog.complete,
    next_after: following,
    matched,
    facets: {
      authors: [],
      labels: [],
      assignees: catalog.fields ? [] : null,
      milestones: catalog.fields ? [] : null,
    },
    rows: found,
    ...extra,
  });
  return {
    catalog,
    envelope: () => envelope([], rows().length, null),
    /** @param {string} route */
    answer(route) {
      const params = new URL(route, "http://localhost").searchParams;
      const unknown = catalog.fields ? [] : LATER.filter((name) => params.has(name));
      if (!catalog.fields && ["comments", "reactions"].includes(params.get("sort"))) {
        unknown.push("sort");
      }
      if (unknown.length > 0) {
        return { status: 200, body: envelope([], null, null, { unknown }) };
      }
      const [generation, passed] = (params.get("after") ?? "").split("/");
      if (passed !== undefined && Number(generation) !== catalog.generation) {
        return { status: 409, body: { code: "catalog_stale" } };
      }
      const matching = rows().filter((row) =>
        Object.entries(MATCHES).every(
          ([name, matches]) => !params.has(name) || matches(row, params.get(name)),
        ),
      );
      const from = matching.filter((row) => passed === undefined || row.number < Number(passed));
      const page = from.slice(0, Number(params.get("limit")));
      return {
        status: 200,
        body: envelope(
          page,
          matching.length,
          from.length > page.length ? `${catalog.generation}/${page.at(-1).number}` : null,
        ),
      };
    },
  };
}

async function main() {
  const { createFilteredPulls, describeFilteredPulls, MAX_READ_ROWS, UNREAD_FIELDS } = await import(
    pathToFileURL(path.join(github, "filtered-pulls.js")).href
  );
  const { catalogKey, LAST_LOADED } = await import(
    pathToFileURL(path.join(github, "pulls-panel.js")).href
  );
  const { defaultListQuery } = await import(
    pathToFileURL(path.join(github, "github-list-chrome.js")).href
  );
  const query = (changes) => ({ ...defaultListQuery("pull"), ...changes });
  const BUGS = query({ labels: ["bug"] });
  const CLOSED_BUGS = query({ state: "closed", labels: ["bug"] });
  const MILESTONE = query({ milestone: "v1" });
  const NONE = query({ labels: ["nosuch"] });
  const AT_REST = { refreshing: false, failing: false, operation: null, empty: null };
  const LOADING = { refreshing: true };
  /** The list's own status, as `describeOperationalStatus` gives it. */
  const UNREACHED = {
    state: "degraded",
    text: "Could not reach GitHub. Showing the pull requests last loaded.",
    busy: false,
    retrying: false,
    action: { kind: "activate", label: "Retry", disabled: false },
    details: { at: null },
  };
  /** A failure the list says itself over its rows, which no Cloud Status tells. */
  const NOT_FOUND = {
    ...UNREACHED,
    text: `GitHub could not find this repository or grant access to it.${LAST_LOADED}`,
  };

  /** One page: the window, its server, the list beside it, and the reads on their way. */
  function mount() {
    const server = createServer();
    const asks = [];
    const reads = [];
    // The page's own controller, on its way to its first answer.
    let list = { ...AT_REST, state: null, refreshing: true };
    const filtered = createFilteredPulls({
      read(route, signal) {
        const read = { route, signal, ...Promise.withResolvers() };
        signal.addEventListener("abort", () => read.reject(signal.reason), { once: true });
        read.promise.catch(() => {});
        asks.push(decodeURIComponent(route.split("?")[1]));
        reads.push(read);
        return read.promise;
      },
      changed() {},
    });
    const page = {
      server,
      reads,
      filtered,
      steps: [],
      /** The catalog the rows shown were read from: whether it was whole, and what matched. */
      truth: null,
      /** Each state of the list told or read, oldest first, and the last one told. */
      states: [],
      told: -1,
      /** Which of them *envelope* is of. */
      stateOf({ facets, ...envelope }) {
        const key = catalogKey(envelope, facets);
        if (!page.states.includes(key)) {
          page.states.push(key);
        }
        return page.states.indexOf(key);
      },
      /** The list's controller hears of the list as it is, or that it does not answer. */
      follow({ answers = true, ...standing } = {}) {
        const envelope = server.envelope();
        const failing = (standing.operation ?? null) !== null;
        list = { ...AT_REST, failing, state: answers ? envelope.state : list.state, ...standing };
        if (answers) {
          page.told = page.stateOf(envelope);
        }
        filtered.follow(answers ? page.states[page.told] : null);
      },
      /** How many reads have been asked for since the last `say`. */
      asked: () => asks.length,
      /** Settle every read on its way: by the server, or as *how* says, an error thrown. */
      async land(how = (route) => server.answer(route)) {
        let landed = 0;
        while (reads.length > 0) {
          landed += 1;
          if (landed > 50) {
            throw new Error("a read that ends begins another, without end");
          }
          const read = reads.shift();
          const answer = how(read.route);
          if (answer.body?.rows && !read.signal.aborted && !read.route.includes("after=")) {
            page.truth = { whole: server.catalog.complete, matched: answer.body.matched };
            page.stateOf(answer.body);
          }
          if (answer instanceof Error) {
            read.reject(answer);
          } else {
            read.resolve({ etag: null, ...answer });
          }
          await settle();
        }
      },
      /** What the page holds and says now, beside its list. */
      view() {
        const shown = filtered.snapshot();
        return { shown, said: describeFilteredPulls(shown, list, String), list };
      },
      /** Record what the page asked for and shows now. */
      say(when) {
        const { shown, said } = page.view();
        const count = said.count?.map((part) => part.number ?? part).join("") ?? null;
        const mark = list.refreshing ? "Refreshing…" : said.replacing ? "(mark)" : null;
        const { rows } = shown;
        const { operation, empty } = said;
        page.steps.push({
          when,
          asks: asks.length > 0 ? asks.splice(0) : undefined,
          header: [count, mark].filter((part) => part !== null).join(" · "),
          list:
            said.freshness === "pending"
              ? "skeleton"
              : rows.length > 0
                ? `${rows.length} rows, #${rows[0].number} to #${rows.at(-1).number}`
                : `${empty.text}${empty.clear ? " [Clear filters]" : ""}`,
          status:
            operation === null
              ? undefined
              : `${operation.text} [${operation.action.label}${operation.busy ? ", busy" : ""}]`,
          foot: said.canLoadMore
            ? "[Load more]"
            : said.loadingMore
              ? "[Load more, busy]"
              : undefined,
        });
      },
    };
    return page;
  }

  const record = {};

  // A list nobody has saved yet, read page by page, newest first.
  {
    const page = mount();
    const { catalog } = page.server;
    page.filtered.open(BUGS);
    page.follow(LOADING);
    page.say("opened on a list nobody has saved");
    await page.land();
    page.say("nothing is saved to filter");
    page.follow(LOADING);
    page.say("the list is checked and has not moved");
    Object.assign(catalog, { saved: true, newest: 242, oldest: 241, total: 242 });
    page.follow(LOADING);
    await page.land();
    page.say("2 of 242 are saved, neither a bug");
    catalog.oldest = 143;
    page.follow(LOADING);
    page.say("100 are saved, older ones, which move no row");
    await page.land();
    page.say("they are read");
    catalog.oldest = 93;
    page.follow(LOADING);
    catalog.oldest = 43;
    page.follow(LOADING);
    page.say("two more pages land during one read");
    await page.land();
    page.say("what landed meanwhile is read once it ends");
    Object.assign(catalog, { oldest: 1, complete: true });
    page.follow();
    await page.land();
    page.say("the list is whole");
    page.follow();
    page.say("a check of a whole list");
    record.loading = page.steps;
  }

  // A list an earlier version saved: no row holds a milestone or a comment count.
  {
    const page = mount();
    const { catalog } = page.server;
    Object.assign(catalog, { saved: true, newest: 40, total: 40, complete: true });
    Object.assign(catalog, { stale: true, fields: false });
    page.follow(LOADING);
    page.filtered.open(MILESTONE);
    await page.land();
    page.say("a milestone, while the list is read again");
    catalog.generation += 1;
    page.follow(LOADING);
    await page.land();
    page.say("some rows are read again");
    page.follow();
    page.say("reading stops part way");
    page.follow({ operation: UNREACHED });
    page.say("GitHub cannot be reached");
    page.filtered.open(query({ milestone: "v1", assignee: "ada", review: "approved" }));
    await page.land();
    page.say("three fields the rows lack");
    page.filtered.open(query({ sort: "comments" }));
    await page.land();
    page.say("an order, with no filter to clear");
    page.filtered.open(BUGS);
    await page.land();
    page.say("a filter the saved rows do answer");
    page.filtered.open(MILESTONE);
    await page.land();
    page.follow(LOADING);
    page.say("the milestone again, and reading goes on");
    Object.assign(catalog, { fields: true, stale: false, scans: 1 });
    page.follow();
    await page.land();
    page.say("every row is read again");
    record.earlier_version = page.steps;
  }

  // None matches, and what is known about that.
  {
    const page = mount();
    const { catalog } = page.server;
    Object.assign(catalog, { saved: true, newest: 40, total: 40, complete: true });
    catalog.stale = true;
    page.filtered.open(NONE);
    await page.land();
    page.say("answered before the list itself, from a stale one");
    catalog.stale = false;
    page.follow();
    page.say("a whole list that is current");
    page.follow(LOADING);
    page.say("which a job reads again");
    catalog.stale = true;
    page.follow(LOADING);
    page.say("it is stale by then");
    Object.assign(catalog, { stale: false, scans: 1 });
    page.follow();
    page.say("the refresh ends and the filter is read again");
    await page.land();
    page.say("still none");
    catalog.stale = true;
    page.follow({ operation: UNREACHED });
    page.say("GitHub cannot be reached");
    page.follow({ failing: true, refreshing: true });
    page.say("which Cloud Status alone says, and it is tried again");
    Object.assign(catalog, { complete: false, total: 90 });
    page.follow({ operation: UNREACHED });
    await page.land();
    page.say("nor can the rest of the list");
    Object.assign(catalog, { saved: false, complete: false });
    page.follow({ operation: { ...UNREACHED, text: "Could not reach GitHub." } });
    await page.land();
    page.say("nor anything at all");
    page.follow({ empty: "This server serves no GitHub repository." });
    page.say("a server with no GitHub repository");
    record.none = page.steps;
  }

  // The route fails while the list answers: at the first read, at a later one, and under
  // Load more. Each is tried again by the reader, or because the list moved after it.
  const checks = async (page) => {
    for (let check = 0; check < 6; check += 1) {
      page.follow();
      await settle();
    }
  };
  const routeFails = async (how) => {
    const page = mount();
    const { catalog } = page.server;
    Object.assign(catalog, { saved: true, newest: 1800, total: 1800, complete: true });
    page.filtered.open(BUGS);
    await page.land(how);
    page.say("the first read fails before the list is heard of");
    await checks(page);
    page.say("six checks of a list that does not move");
    page.filtered.retry();
    page.filtered.retry();
    page.say("Retry, pressed twice");
    await page.land();
    page.say("it is answered");
    catalog.generation += 1;
    page.follow();
    catalog.generation += 1;
    page.follow();
    await page.land(how);
    page.say("the list moves twice, and the one read for it fails");
    await checks(page);
    page.say("six checks after that");
    catalog.generation += 1;
    page.follow();
    await page.land();
    page.say("it moves again");
    page.filtered.more();
    await page.land(how);
    page.say("Load more fails");
    await checks(page);
    page.say("six checks after Load more");
    page.filtered.more();
    await page.land();
    page.say("Load more again");
    return page.steps;
  };
  record.route_fails = await routeFails(ROUTE_FAILS.raised);
  const others = { thrown: ROUTE_FAILS.thrown, refused: ROUTE_FAILS.refused };
  record.route_fails_alike = {};
  for (const [name, how] of Object.entries(others)) {
    const steps = await routeFails(how);
    record.route_fails_alike[name] = JSON.stringify(steps) === JSON.stringify(record.route_fails);
  }

  // A failed initial filtered read over an empty open list: operational status explains the
  // failure, and the open list's empty sentence must not show beneath it.
  {
    const page = mount();
    const { catalog } = page.server;
    Object.assign(catalog, { saved: true, newest: 0, total: 0, complete: true });
    page.follow({ empty: "No open pull requests." });
    page.filtered.open(CLOSED_BUGS);
    await page.land(ROUTE_FAILS.raised);
    page.say("the first read fails over an empty open list");
    page.follow({ empty: "No open pull requests." });
    page.say("the open list is checked again");
    record.failed_over_empty_list = page.steps;
  }

  // The server stops, for the list and for the filter, in either order.
  {
    const page = mount();
    const { catalog } = page.server;
    const stopped = {
      answers: false,
      operation: { ...UNREACHED, text: "The list's own failure." },
    };
    Object.assign(catalog, { saved: true, newest: 40, total: 40, complete: true });
    page.follow();
    page.filtered.open(BUGS);
    page.say("opened");
    await page.land();
    page.say("it is answered");
    catalog.generation += 1;
    page.follow();
    await page.land(UNANSWERED.unsent);
    page.say("the list moves, and the read for it has no answer");
    page.follow(stopped);
    page.say("nor has the list");
    page.follow();
    page.say("the list answers again");
    await page.land();
    page.say("so the filter is read once more");
    catalog.generation += 1;
    page.follow();
    page.follow(stopped);
    await page.land(UNANSWERED.late);
    page.say("the list stops first, during a read, which has no answer either");
    page.follow();
    page.say("the list is back");
    await page.land();
    page.say("and so is the filter");
    page.follow(stopped);
    page.follow();
    page.say("the list goes and comes with these rows still its own");
    record.server_stops = page.steps;
  }

  // Load more, and a list that moves under it.
  {
    const page = mount();
    const { catalog } = page.server;
    Object.assign(catalog, { saved: true, newest: 1800, total: 1800, complete: true });
    page.follow();
    page.filtered.open(BUGS);
    await page.land();
    page.say("opened on 600 that match");
    page.filtered.more();
    page.say("Load more");
    await page.land();
    page.say("the next hundred");
    catalog.generation += 1;
    page.follow();
    page.say("the list moves");
    page.filtered.more();
    page.say("Load more, while it is read again");
    await page.land();
    page.say("the rows held, then the next hundred");
    catalog.generation += 1;
    page.follow();
    await page.land(UNANSWERED.unsent);
    page.say("the list moves, and the read for it has no answer");
    page.filtered.more();
    await page.land();
    page.say("Load more, from the top, since those held are no longer the list's");
    page.filtered.more();
    await page.land(UNANSWERED.unsent);
    page.say("Load more, which has no answer");
    page.follow({ answers: false });
    page.follow();
    page.say("the list goes, and comes back as it was");
    await page.land();
    page.say("so all that was wanted is read once more");
    page.filtered.more();
    catalog.generation += 1;
    await page.land();
    page.say("the list moves under a page, so all are read from the top");
    page.follow();
    page.say("which is what the list then says");
    await page.land();
    record.more = page.steps;
  }

  // More rows held than one read may ask for, and a list that moves between two pages.
  {
    const page = mount();
    const { catalog } = page.server;
    Object.assign(catalog, { saved: true, newest: 5000, total: 5000, complete: true });
    page.follow();
    page.filtered.open(BUGS);
    await page.land();
    for (let press = 0; press < 11; press += 1) {
      page.filtered.more();
      await page.land();
    }
    page.say("Load more, eleven times");
    page.steps.at(-1).asks = page.steps.at(-1).asks.length;
    catalog.generation += 1;
    page.follow();
    await page.land();
    page.say("the list moves");
    catalog.generation += 1;
    page.follow();
    await page.land((route) => {
      const answer = page.server.answer(route);
      if (!route.includes("after=")) {
        catalog.generation += 1;
      }
      return answer;
    });
    page.say("the list moves again between the two pages");
    page.follow();
    await page.land();
    page.say("and is read once more");
    record.many_rows = page.steps;
  }

  // Another filter: the rows shown stay until it answers, under no count.
  {
    const page = mount();
    const { catalog } = page.server;
    Object.assign(catalog, { saved: true, newest: 40, total: 40, complete: true });
    page.follow();
    page.filtered.open(BUGS);
    await page.land();
    page.say("bugs");
    page.filtered.open({ ...BUGS, density: "compact" });
    page.say("the same filter, drawn closer");
    page.filtered.open(MILESTONE);
    page.say("a milestone is chosen");
    const [late] = page.reads.splice(0);
    page.filtered.open(NONE);
    page.say("and another filter before it answers");
    late.resolve({ etag: null, ...page.server.answer(late.route) });
    await settle();
    page.say("the milestone's answer comes too late");
    await page.land();
    page.say("the last one chosen answers");
    page.filtered.open(BUGS);
    await page.land();
    page.filtered.open(MILESTONE);
    await page.land(UNANSWERED.unsent);
    page.say("bugs, then a milestone that has no answer");
    page.filtered.open(BUGS);
    page.filtered.close();
    await page.land();
    page.follow();
    record.another_filter = [
      ...page.steps,
      { when: "the filters are cleared", open: page.filtered.snapshot() !== null },
    ];
  }

  // Random events, from a fixed seed.
  {
    let seed = 20261226;
    const random = (below) => {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      return Math.floor((seed / 2147483648) * below);
    };
    const walk = {
      walks: 200,
      events: 0,
      reads: 0,
      most_at_once: 0,
      failed: 0,
      hasty: 0,
      unasked: 0,
      unended: 0,
      behind: 0,
      untrue: 0,
      said: {
        count: 0,
        at_least: 0,
        none: 0,
        unknown: 0,
        pending: 0,
        failure: 0,
        failure_beside_the_lists: 0,
      },
    };
    /** Count what *page* says now, and whether any of it is not so. */
    const judge = (page) => {
      const { shown, said, list } = page.view();
      const truth = page.truth ?? { whole: false, matched: null };
      const count = said.count?.[0].number ?? null;
      const none = said.empty?.text === "No pull requests match the current filters.";
      const pending = said.freshness === "pending";
      const { failure, reading, rows } = shown;
      walk.said.count += count !== null && !count.endsWith("+") ? 1 : 0;
      walk.said.at_least += count?.endsWith("+") ? 1 : 0;
      walk.said.none += none ? 1 : 0;
      walk.said.unknown += said.empty?.text.includes("have not been fetched") ? 1 : 0;
      walk.said.pending += pending ? 1 : 0;
      walk.said.failure += failure !== null ? 1 : 0;
      walk.said.failure_beside_the_lists += failure !== null && list.operation !== null ? 1 : 0;
      const untrue = [
        // A number that did not match, or was not all that might, or no number at all.
        count !== null && count !== `${truth.matched}${truth.whole ? "" : "+"}`,
        count === "0+",
        // None, of rows still to come, or of a list being replaced with no failure to say so.
        none && !(truth.whole && truth.matched === 0),
        none && list.state === "stale" && list.refreshing && !list.failing && failure === null,
        // None in the list and not in the header, or the other way round.
        none !== (count === "0"),
        // Rows on their way that nothing brings, or that a failure keeps away.
        pending && !reading && (!list.refreshing || list.failing),
        pending && failure !== null && answered(shown),
        // Rows with no word on how many there are, unless they wait to be replaced.
        rows.length > 0 && count === null && !said.replacing,
        // A failure of the window's own read kept from the reader, whatever the list says, or
        // with no Retry to read the window again, or that says rows are shown where none is.
        failure !== null && !retryable(said, shown),
        failure !== null &&
          said.operation?.text.endsWith(LAST_LOADED) !== (rows.length > 0 || none),
        // A failed read with no answer must not fall back to the list's own empty sentence.
        shown.answer === null &&
          failure !== null &&
          (describeFilteredPulls(shown, { ...list, empty: "No open pull requests." }, String).empty
            ?.text ?? "") !== "",
      ];
      walk.untrue += untrue.some(Boolean) ? 1 : 0;
      // At rest, with no failure to say so, rows older than the list last told of.
      const old = shown.answer !== null && page.stateOf(shown.answer) < page.told;
      walk.behind += old && !reading && failure === null ? 1 : 0;
    };
    const answered = (shown) => shown.answer !== null;
    /** Whether *said* tells the window's own failure, with a Retry held back only while it runs. */
    const retryable = ({ operation }, { failure, reading }) =>
      operation?.text.startsWith(failure) === true &&
      operation.action?.kind === "activate" &&
      (reading || operation.action.disabled !== true);
    for (let turn = 0; turn < walk.walks; turn += 1) {
      const page = mount();
      const { catalog } = page.server;
      const oldest = 1 + 100 * random(6);
      Object.assign(catalog, { saved: true, newest: 1500, oldest, total: 1500 });
      Object.assign(catalog, { complete: oldest === 1, fields: random(2) === 0 });
      let reads = 0;
      let causes = 0;
      const running = () => {
        const live = page.reads.filter((read) => !read.signal.aborted).length;
        walk.most_at_once = Math.max(walk.most_at_once, live);
      };
      /** Settle what runs, which is answered, or as a whole fails, in the way *fails*. */
      const land = async (fails) => {
        const asked = page.asked();
        const before = reads;
        await page.land((route) => {
          reads += 1;
          running();
          if (fails !== undefined) {
            return fails();
          }
          const answer = page.server.answer(route);
          // A refused page says the list moved under its cursor.
          causes += answer.status === 409 ? 1 : 0;
          return answer;
        });
        if (fails !== undefined && reads > before) {
          walk.failed += 1;
          walk.hasty += page.asked() > asked ? 1 : 0;
        }
      };
      // What may ask for a read, once each.
      const causing = [
        // The list: older pages arrive, a row changes, a scan finds nothing new, or the rows
        // an earlier version saved are read again.
        () => {
          catalog.oldest = Math.max(1, catalog.oldest - 100);
          catalog.complete = catalog.oldest === 1;
        },
        () => {
          catalog.generation += 1;
        },
        () => {
          catalog.scans += 1;
        },
        () => {
          catalog.fields = true;
        },
        // Or it stops answering, which lets a read that failed run once more.
        () => page.follow({ answers: false }),
        // The reader.
        () => page.filtered.more(),
        () => page.filtered.retry(),
        () => {
          const next = [BUGS, MILESTONE, NONE][random(3)];
          page.truth = page.filtered.snapshot().query === next ? page.truth : null;
          page.filtered.open(next);
        },
      ];
      page.filtered.open(BUGS);
      causes += 1;
      for (let step = 0; step < 40; step += 1) {
        const event = random(causing.length + 6);
        if (event < causing.length) {
          causing[event]();
          causes += 1;
        } else {
          // Heard of again: as it was, under a job, gone stale, or with a failure it says itself.
          catalog.stale = random(3) === 0;
          const operation = random(4) === 0 ? NOT_FOUND : null;
          const failing = operation !== null || random(4) === 0;
          page.follow({ refreshing: random(2) === 0, failing, operation });
        }
        running();
        judge(page);
        if (random(3) > 0) {
          await land(random(4) === 0 ? FAILS[random(FAILS.length)] : undefined);
          judge(page);
        }
        walk.events += 1;
      }
      page.follow();
      await land();
      if (page.filtered.snapshot().failure !== null) {
        page.filtered.retry();
        causes += 1;
        await land();
      }
      judge(page);
      const { answer, reading, failure } = page.filtered.snapshot();
      walk.unended += reading || answer === null || failure !== null ? 1 : 0;
      walk.reads += reads;
      walk.unasked += reads > causes ? 1 : 0;
    }
    record.walk = walk;
  }

  record.contract = { most_rows_a_read: MAX_READ_ROWS, fields: Object.keys(UNREAD_FIELDS) };

  // One step a line, so a changed step is one changed line.
  const parts = Object.entries(record).map(([name, value]) =>
    Array.isArray(value)
      ? `  ${JSON.stringify(name)}: [\n${value.map((step) => `    ${JSON.stringify(step)}`).join(",\n")}\n  ]`
      : `  ${JSON.stringify(name)}: ${JSON.stringify(value)}`,
  );
  process.stdout.write(`{\n${parts.join(",\n")}\n}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
