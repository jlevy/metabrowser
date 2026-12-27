const { withOperationalRequests } = require("./operational-requests-fixture.js");
// Browserless session: the Pulls tab's list, driven through the production browser code.
//
// The panel talks to the server through two GitHub plugin routes, and reads a row's record
// through a third. Every list answer here is one the in-process application gave while it
// served the stand-in in tests/github_pull_fixture.py, recorded in
// the lifecycle, cached-window and changed-prefix fixtures; tests/test_github_pulls_panel_session.py
// replays that story and fails when the recording drifts, so this session never runs on an
// envelope a test wrote by hand. A row's record is the pull-request page's business and its
// recording's: an answer here stands for one, and only the fact that it was asked for counts.
//
// builtin_plugins/github/pulls-panel.js loads whole, as the shell loads the plugin. Timers,
// the clock, visibility, and paint are injected, and each request waits for the step to answer
// it, so a step can answer late or out of order. Each step prints the requests the panel made,
// the timer it left, how many times it painted, what it would paint, the row marks it made, and
// what it opened.

const fs = require("node:fs");
const optionalStacks = require("../fixtures/github-stacks-responses.json");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(__dirname, "../..");
const recorded = Object.assign(
  {},
  ...[
    "github-pulls-panel-responses.json",
    "github-pulls-failures-responses.json",
    "github-pulls-catalog-window-responses.json",
    "github-pulls-catalog-prefix-responses.json",
  ].map((name) => JSON.parse(fs.readFileSync(path.join(repoRoot, "tests/fixtures", name), "utf8"))),
);
// The recording holds each distinct window once: an answer whose rows an earlier answer carried
// names that answer, and reads here as those rows.
const heldRows = (rows) =>
  Array.isArray(rows)
    ? rows.map((row) => JSON.parse(row))
    : [rows.same_as].flat().flatMap((holder) => heldRows(recorded[holder].body.rows));
const answers = Object.values(recorded).filter((answer) => answer.body?.rows !== undefined);
const whole = answers.map((answer) => heldRows(answer.body.rows));
for (const [index, answer] of answers.entries()) {
  answer.body.rows = whole[index];
  if (answer.body.facets && typeof answer.body.facets.same_as === "string") {
    answer.body.facets = recorded[answer.body.facets.same_as].body.facets;
  }
}
const panelPath = path.join(repoRoot, "src/metabrowser/builtin_plugins/github/pulls-panel.js");
// A list of changed files as the route answered it, for the row whose page is shown.
const filesRecorded = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/github-pull-files-responses.json"), "utf8"),
);
for (const envelope of Object.values(filesRecorded)) {
  envelope.rows = envelope.rows.map((row) => JSON.parse(row));
}
const pagePath = path.join(repoRoot, "src/metabrowser/builtin_plugins/github/pull-page.js");
const PREFETCH_ROUTE = "/api/plugin/github/pulls-prefetch";
// What the server answers of a record, for a page a reader's selection opens.
const pageRecorded = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/github-pull-page-responses.json"), "utf8"),
);

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

async function settle() {
  for (let turn = 0; turn < 20; turn += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

/** What a reader would see, a line per item; rows by their ends, as a full page is long. */
function summarize(model) {
  const rows = model.rows;
  const shown = rows.length > 4 ? [...rows.slice(0, 2), null, ...rows.slice(-2)] : rows;
  return present({
    filter: model.filter,
    status: model.status,
    listName: model.listName,
    summary:
      model.countSummary === null
        ? null
        : [...model.countSummary.total, ...(model.countSummary.scope ?? [])]
            .map((part) => (typeof part === "string" ? part : (part.number ?? part.separator)))
            .join(""),
    connection: model.connection,
    operation: model.operation,
    advisory: model.advisory,
    empty: model.empty,
    progress: model.progress,
    github: model.github,
    live: model.live || null,
    rowsHeld: rows.length || null,
    rows:
      shown.length > 0
        ? shown.map((row) =>
            row === null ? "…" : `[${row.stateLabel}] ${row.title} | ${row.meta} | ${row.href}`,
          )
        : null,
  });
}

/** An object without what is empty: a transcript's length is bounded, and silence says as much. */
function present(fields) {
  return Object.fromEntries(
    Object.entries(fields).filter(
      ([, value]) => value !== null && !(Array.isArray(value) && value.length === 0),
    ),
  );
}

function createPage() {
  const log = [];
  const waiting = [];
  const timers = new Map();
  const probeTimers = new Map();
  let nextTimer = 1;
  const clock = { now: Date.parse("2026-09-17T12:00:30Z") };
  let visible = true;
  let model = null;
  let paints = 0;
  const marks = [];
  const reveals = [];
  const opened = [];
  const filters = [];

  const deps = {
    request(method, route, options) {
      const body = options.body === undefined ? "" : ` ${JSON.stringify(options.body)}`;
      const etag = options.etag ? ` if-none-match ${options.etag}` : "";
      const line = `${method} ${route}${body}${etag}`;
      log.push(line);
      if (route === PREFETCH_ROUTE) {
        // Background work the server admits on its own terms; the panel reads nothing from
        // the answer, so the session answers at once and only the request counts.
        return Promise.resolve({ status: 200, etag: null, body: { prefetch: "not_due" } });
      }
      return new Promise((resolve, reject) => {
        const request = { route, method, etag: options.etag, resolve, reject };
        waiting.push(request);
        // As fetch does: an aborted request settles at once with an AbortError.
        options.signal?.addEventListener("abort", () => {
          const at = waiting.indexOf(request);
          if (at >= 0) {
            waiting.splice(at, 1);
            log.push(`aborted ${method} ${route}`);
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
          }
        });
      });
    },
    schedule(callback, delayMs, what) {
      const handle = nextTimer;
      nextTimer += 1;
      // The probe ask's timer is kept apart: a step fires the poll's, or names this one.
      (what === "probe" ? probeTimers : timers).set(handle, { callback, delayMs });
      return handle;
    },
    cancel(handle) {
      timers.delete(handle);
      probeTimers.delete(handle);
    },
    now: () => clock.now,
    isVisible: () => visible,
    formatCount: (count) => count.toLocaleString("en-US"),
    render(next) {
      model = next;
      paints += 1;
    },
    markCurrent(previous, next) {
      marks.push(`current ${previous} -> ${next}`);
    },
    markAnchor(previous, next, focus) {
      marks.push(`anchor ${previous} -> ${next}${focus ? " focus" : ""}`);
    },
    reveal(number) {
      reveals.push(number);
    },
    open(route) {
      opened.push({
        number: route.number,
        tab: route.tab,
        // A key's skim replaces the history entry, and a click or Enter pushes one.
        history: route.replace ? "replace" : "push",
        fetchAfterMs: route.reader.fetchAfterMs,
        initial: route.reader.initial === null ? null : "the record read for it",
      });
    },
    filterChanged(state) {
      filters.push(state);
    },
  };

  return {
    deps,
    clock,
    setVisible(value) {
      visible = value;
    },
    /** Answer the oldest waiting request (or the one at *index*) with a recorded answer. */
    async answer(recording, index = 0) {
      assert(waiting.length > index, "no request is waiting for an answer");
      const [request] = waiting.splice(index, 1);
      request.resolve({ status: recording.status, etag: recording.etag, body: recording.body });
      await settle();
    },
    /** Reject the oldest read as fetch does when the connection fails. */
    async reject() {
      assert(waiting.length > 0, "no request is waiting for rejection");
      waiting.shift().reject(new Error("connection failed"));
      await settle();
    },
    /**
     * Answer the oldest waiting poll as the route does when the list file is *recording*'s: a
     * 304 to the tag that file has, and that answer to any other tag.
     */
    async poll(recording) {
      assert(waiting.length > 0, "no request is waiting for an answer");
      const [request] = waiting.splice(0, 1);
      request.resolve(
        request.etag === recording.etag
          ? { status: 304, etag: request.etag, body: null }
          : { status: recording.status, etag: recording.etag, body: recording.body },
      );
      await settle();
    },
    /** Whether the list the panel would paint holds pull request *number*. */
    holds: (number) => model?.rows.some((row) => row.number === number) ?? false,
    /** The requests made since the last look. */
    requests: () => log.splice(0),
    /** Answer as the route does to a tag it still holds. */
    async notModified(index = 0) {
      assert(waiting.length > index, "no request is waiting for an answer");
      const [request] = waiting.splice(index, 1);
      assert(request.etag, "a 304 answers a request that named a tag");
      request.resolve({ status: 304, etag: request.etag, body: null });
      await settle();
    },
    /** Answer a read of a row's record: what is in it is the page's, and not asserted here. */
    async record(index = 0) {
      assert(waiting.length > index, "no request is waiting for an answer");
      const [request] = waiting.splice(index, 1);
      assert(request.route.startsWith("/api/plugin/github/pull?"), "not a read of a record");
      const number = Number(new URL(request.route, "http://localhost").searchParams.get("number"));
      const current = pageRecorded.current.body;
      request.resolve({
        status: 200,
        etag: '"record"',
        body: {
          ...current,
          number,
          record: { ...current.record, number, pull: { ...current.record.pull, number } },
        },
      });
      await settle();
    },
    waitingCount: () => waiting.length,
    /** The title of the first row the panel would paint, or null. */
    firstTitle: () => model?.rows[0]?.title ?? null,
    rowsVersion: () => model?.rowsVersion,
    filterTotals: () => model?.filterTotals,
    /** Run the timer with this delay, or the only one. */
    async fire(delayMs) {
      const match = [...timers.entries()].filter(
        ([, timer]) => delayMs === undefined || timer.delayMs === delayMs,
      );
      assert(match.length === 1, `expected one timer, found ${match.length}`);
      const [handle, timer] = match[0];
      timers.delete(handle);
      timer.callback();
      await settle();
    },
    timerDelays: () => [...timers.values()].map((timer) => timer.delayMs),
    /** The delay of the timer that waits to send the list's next probe ask, or null. */
    probeDelay: () => [...probeTimers.values()].map((timer) => timer.delayMs)[0] ?? null,
    /** Run the probe ask's timer, after moving the clock on by its delay. */
    async fireProbe() {
      assert(probeTimers.size === 1, `expected one probe timer, found ${probeTimers.size}`);
      const [[handle, timer]] = [...probeTimers.entries()];
      probeTimers.delete(handle);
      clock.now += timer.delayMs;
      timer.callback();
      await settle();
    },
    /** What one step did, and everything it left behind. */
    observe(step, controller, options = {}) {
      const snapshot = controller.snapshot();
      const observed = {
        step,
        requests: log.splice(0),
        ...present({
          timer: snapshot.timer,
          marks: options.countMarks ? marks.length : [...marks],
          reveals: reveals.splice(0),
          opened: opened.splice(0),
          filterChanged: filters.splice(0),
        }),
        painted: paints,
      };
      if (options.paint !== false) {
        observed.paint = summarize(model);
      }
      paints = 0;
      marks.length = 0;
      return observed;
    },
  };
}

async function run() {
  const panel = await import(pathToFileURL(panelPath).href).then(withOperationalRequests);
  if (process.argv.includes("selection")) {
    return { selection: await paintStory(panel, true) };
  }
  const steps = [];

  // Restoring the tab's saved scroll should not jump to an older row when its
  // cached window arrives. A new ordinary address still reveals its selected row.
  {
    const page = createPage();
    const top = recorded.large_0;
    const next = recorded.large_1;
    const older = next.body.rows[0].number;
    const controller = panel.createPullsController(page.deps, { filter: "all", current: null });
    void controller.start({ shown: true });
    await page.answer({ ...top, body: { ...top.body, list: "all" } });
    assert(page.waitingCount() === 1, "the older window is held");
    controller.setCurrent(older, { preserveScroll: true });
    controller.setCurrent(older); // A duplicate route notification leaves the policy in place.
    await page.answer({ ...next, body: { ...next.body, list: "all" } });
    assert(page.holds(older), "the restored PR arrived in the held window");
    const restored = page.observe("restored", controller, { paint: false });
    assert(!restored.reveals, "a late cached page cannot scroll the restored tab");
    const ordinary = top.body.rows[0].number;
    controller.setCurrent(ordinary);
    const selected = page.observe("selected", controller, { paint: false });
    assert(selected.reveals?.[0] === ordinary, "an ordinary address still reveals its row");
    controller.dispose();
  }
  let page = createPage();
  let controller = panel.createPullsController(page.deps, { filter: "all", current: null });
  void controller.start({ shown: false });
  await settle();
  await page.answer(recorded.absent);
  steps.push(page.observe("hidden: one cache read and no provider work", controller));
  controller.setShown(true);
  await settle();
  await page.notModified();
  steps.push(page.observe("opening starts the all-history catalog job", controller));
  await page.answer(recorded.refresh_started);
  await page.fire(1000);
  await page.answer(recorded.pending);
  assert(controller.refreshDetail() === null, "a pending scan is not a completed refresh");
  steps.push(page.observe("the catalog runs independently of the panel", controller));
  await page.fire(1000);
  await page.answer(recorded.current);
  const refreshDetail = controller.refreshDetail();
  assert(
    refreshDetail === recorded.current.body.refresh_timing && refreshDetail.duration_ms === 300,
    "the hint reports the completed operation's measurement",
  );
  steps.push({ ...page.observe("the top cache page arrives", controller), refreshDetail });
  await page.answer(recorded.more_window);
  steps.push(page.observe("cached windows fill only the display budget", controller));
  assert(controller.snapshot().rows === 102, "the real catalog holds 102 rows");
  controller.setShown(false);
  steps.push(page.observe("hidden: no presentation timer", controller, { paint: false }));
  controller.setShown(true);
  await settle();
  await page.notModified();
  steps.push(page.observe("reopening reads one tagged cache window", controller, { paint: false }));
  controller.setFilter("open");
  await settle();
  assert(page.waitingCount() === 1, "switching filters does not read separate counts");
  assert(
    page.filterTotals() === recorded.current.body.filter_totals,
    "counts stay while switching",
  );
  await page.answer(recorded.open_current);
  steps.push(page.observe("Open has its exact matching count", controller));
  controller.setFilter("closed");
  await settle();
  const waitingForClosed = page.observe(
    "Closed uses the known tally while its list loads",
    controller,
  );
  assert(
    waitingForClosed.paint.summary === "102 pull requests · 2 closed",
    "the cached tally follows the new filter before its list arrives",
  );
  assert(
    waitingForClosed.paint.status === "loading" &&
      waitingForClosed.paint.connection.state === "working",
    "the list still reports that it is loading",
  );
  steps.push(waitingForClosed);
  controller.setFilter("all", { fromAddress: true });
  await settle();
  await page.notModified();
  steps.push(page.observe("leaving a filter aborts its read", controller, { paint: false }));
  controller.dispose();

  // A large real catalog is read in bounded cache pages. Older backfill progress does not
  // replace the prefix or read rows ahead of the reader; scrolling reads them, a page at a time.
  page = createPage();
  page.clock.now = Date.parse(recorded.large_0.body.fetched_at) + 30_000;
  controller = panel.createPullsController(page.deps, { filter: "closed", current: null });
  void controller.start({ shown: true });
  await settle();
  for (let index = 0; index < 5; index += 1) {
    await page.answer(recorded[`large_${index}`]);
  }
  assert(controller.snapshot().rows === 500, "initial display must stop at 500");
  assert(page.filterTotals()?.open === 0, "a known empty filter retains its zero");
  steps.push(page.observe("500 shown while the catalog continues in the background", controller));
  await page.answer(recorded.large_resume_started);
  const beforeProgress = page.rowsVersion();
  controller.onVisibilityChange();
  await settle();
  await page.answer(recorded.large_progress);
  assert(controller.snapshot().rows === 500, "catalog growth must not grow display");
  assert(page.rowsVersion() === beforeProgress, "older appends preserve prefix identity");
  steps.push(page.observe("6,000 cached: the same 500 rows stay in place", controller));
  for (let index = 5; index < 10; index += 1) {
    const approach = controller.reachedEnd();
    await settle();
    assert(page.waitingCount() === 1, "each approach to the tail reads one page");
    if (index === 5) {
      const reading = page.observe("nearing the tail reads the next cached page", controller);
      assert(
        reading.paint.progress?.count === null,
        "a page on its way shows the crawl's indicator below the rows",
      );
      steps.push(reading);
    }
    await page.answer(recorded[`large_${index}`]);
    await approach;
  }
  assert(controller.snapshot().rows === 1000, "five approaches read five more pages");
  assert(page.filterTotals()?.all === 6000, "an older append cannot roll back newer tallies");
  const moreCached = page.observe(
    "scrolling to the tail five times reads 500 more cached rows without provider work",
    controller,
  );
  assert(
    moreCached.paint.listName.endsWith("6,000 pull requests"),
    "the selected total stays current",
  );
  assert(
    !JSON.stringify(moreCached.paint).match(/Showing last|cached|Fetch more/u),
    "no notice says how many rows are held",
  );
  assert(
    moreCached.paint.progress === undefined,
    "every row is cached: the next page waits for the reader, with nothing below the rows",
  );
  assert(
    moreCached.paint.connection.state === "connected" &&
      moreCached.paint.connection.refreshing === true &&
      moreCached.paint.connection.text === "",
    "the refresh still runs while the rows stay in place",
  );
  assert(moreCached.timer === "fast", "the append does not slow the refresh poll");
  assert(
    moreCached.requests.every((request) => request.startsWith("GET ")),
    "cached append makes only local reads",
  );
  steps.push(moreCached);
  controller.onVisibilityChange();
  await settle();
  await page.answer(recorded.moved_0);
  assert(controller.snapshot().rows === 1000, "a changed prefix is staged before replacement");
  for (let index = 1; index < 10; index += 1) {
    await page.answer(recorded[`moved_${index}`]);
  }
  assert(page.holds(6001), "coherent staged prefix must include the new PR");
  steps.push(
    page.observe("a new PR revalidates the display through ten bounded cache pages", controller),
  );
  controller.dispose();

  // A cached page can arrive with an older successful refresh stamp.
  page = createPage();
  controller = panel.createPullsController(page.deps, { filter: "all", current: null });
  void controller.start({ shown: true });
  await settle();
  await page.answer({
    ...recorded.current,
    body: {
      ...recorded.current.body,
      last_refresh: {
        ...recorded["failed gh_failed"].body.last_refresh,
        outcome: "cache_unwritable",
      },
    },
  });
  const failedTop = page.observe("Metabrowser could not save the updated Pulls list", controller);
  await page.answer(recorded.more_window);
  const failedMore = page.observe("cached rows append despite the provider failure", controller);
  assert(failedMore.paint.rowsHeld === 102, "cached rows append after provider failure");
  assert(failedTop.paint.connection.state === "paused", "the failed refresh is visible");
  assert(
    failedTop.paint.operation?.text.includes("Could not save the GitHub update."),
    "the failed cache write explains what happened to the refresh",
  );
  assert(
    failedMore.paint.connection.text === failedTop.paint.connection.text,
    "the append cannot clear the newer failure",
  );
  assert(failedMore.requests.length === 0, "a cached append should not ask the provider");
  steps.push(failedTop, failedMore);
  controller.dispose();

  // Holding a key marks only the two changed rows, with one cache-only detail read at rest.
  page = createPage();
  controller = panel.createPullsController(page.deps, { filter: "all", current: null });
  void controller.start({ shown: true });
  await settle();
  await page.answer(recorded.current);
  await page.answer(recorded.more_window);
  page.observe("ready", controller, { paint: false });
  controller.move(-1);
  steps.push(page.observe("Up at the first row is clamped", controller, { paint: false }));
  controller.move(1);
  await settle();
  await page.record();
  steps.push(page.observe("one press opens with its cached record", controller, { paint: false }));
  for (let step = 0; step < 40; step += 1) {
    controller.move(1, { repeat: true });
  }
  await settle();
  steps.push(
    page.observe("a key held for 40 rows", controller, { countMarks: true, paint: false }),
  );
  controller.released();
  await settle();
  steps.push(page.observe("the key is let go", controller, { paint: false }));
  await page.record();
  steps.push(page.observe("the row it stopped on opens", controller, { paint: false }));
  controller.move(1);
  await settle();
  controller.setCurrent(70);
  await page.record();
  steps.push(page.observe("Back wins over a pending row opening", controller, { paint: false }));
  controller.peek(80);
  controller.peek(80);
  await settle();
  await page.record();
  controller.activate(80);
  await settle();
  steps.push(
    page.observe("a repeated hover and click reuse one cached record", controller, {
      paint: false,
    }),
  );
  controller.dispose();

  const failures = {};
  for (const [name, answer] of Object.entries(recorded)) {
    if (!name.startsWith("failed ")) {
      continue;
    }
    const model = panel.describePulls(answer.body, {
      filter: "all",
      rows: answer.body.rows.map((row) => panel.describeRow(row)),
      rowsVersion: 1,
      nowMs: Date.parse(answer.body.fetched_at) + 30_000,
      formatCount: (count) => count.toLocaleString("en-US"),
      more: false,
      error: null,
    });
    const outcome = answer.body.last_refresh.outcome;
    const op = model.operation;
    const health = panel.describePullsHealth(model, answer.body);
    assert(
      model.connection.failureAt === answer.body.last_refresh.at,
      `${name}: connection.failureAt must match last_refresh.at`,
    );
    assert(
      model.connection.canRefresh === (outcome !== "rate_limited"),
      `${name}: connection.canRefresh mismatch for ${outcome}`,
    );
    assert(model.advisory === null, `${name}: failure must stay separate from content advisories`);
    assert(health.level !== "online", `${name}: health provider must report degraded/offline`);
    if (panel.AMBIENT_PULLS_OUTCOMES.has(outcome) && answer.body.fetched > 0) {
      assert(op === null, `${name}: ambient connectivity failure must stay out of inline banner`);
      // Empty list still surfaces the notice inline (Tier 2), without Details.
      const emptyModel = panel.describePulls(
        { ...answer.body, state: "absent", fetched: 0, complete: false, total: null, rows: [] },
        {
          filter: "all",
          rows: [],
          rowsVersion: 1,
          nowMs: Date.parse(answer.body.fetched_at) + 30_000,
          formatCount: (count) => count.toLocaleString("en-US"),
          more: false,
          error: null,
        },
      );
      assert(emptyModel.operation !== null, `${name}: empty list must render Tier 2 notice`);
      assert(emptyModel.operation.details === null, `${name}: Tier 2 notice omits inline Details`);
      failures[name.slice("failed ".length)] =
        `${model.status} | health:${health.level} | ${health.summary}`;
    } else {
      assert(op !== null, `${name}: expected operational status`);
      assert(op.busy === false, `${name}: failure operational status must not stay busy`);
      assert(op.retrying === false, `${name}: failure operational status must not claim retrying`);
      assert(
        op.text === model.connection.text,
        `${name}: operation text must match connection text`,
      );
      assert(op.details === null, `${name}: operational status must not carry inline Details`);
      if (op.action?.kind === "activate") {
        assert(op.action.disabled === false, `${name}: activate action must be enabled`);
      } else if (op.action?.kind === "link") {
        assert(
          op.action.href === "https://cli.github.com/",
          `${name}: link action must point to cli.github.com`,
        );
      }
      const action = op.action === null ? "none" : `${op.action.kind}:${op.action.label}`;
      failures[name.slice("failed ".length)] =
        `${model.status} | ${op.state} | ${action} | ${op.text}`;
    }
  }
  // Reset saved data on `newer_cache`, through the page's one reset that both lists share, as
  // the Pulls tab and `/pulls` do: a refusal says the fixed sentence on the list pressed and
  // reads nothing; presses on both lists clear once, and each list asks for its refresh.
  {
    const nodeAssert = require("node:assert/strict");
    const storeApi = require("./sdk-sandbox.js").createSdkSandbox().MetabrowserObjectStore;
    const clears = [];
    let clearStatus = 409;
    const savedData = storeApi.createSavedDataReset(storeApi.createObjectStore(), {
      async fetch(route, init) {
        clears.push({ route, method: init.method, body: init.body });
        return {
          ok: clearStatus === 200,
          status: clearStatus,
          json: async () =>
            clearStatus === 200
              ? { cleared: 1, source: "https://github.com/octo/demo" }
              : { error: "SECRET_CACHE_CLEAR_ERROR", code: "cache_unwritable" },
        };
      },
    });
    /** A list whose refresh asks answer at once, as a started job does. */
    const list = () => {
      const page = createPage();
      const asks = [];
      const read = page.deps.request;
      page.deps.savedData = savedData;
      page.deps.request = (method, route, options = {}) => {
        if (route === "/api/plugin/github/pulls-refresh") {
          asks.push(options.body);
          return Promise.resolve({
            status: 202,
            etag: null,
            body: { refresh: "started", pulls: { ...recorded.absent.body, refreshing: true } },
          });
        }
        return read(method, route, options);
      };
      const ctrl = panel.createPullsController(page.deps, { filter: "all", current: null });
      return { page, asks, ctrl };
    };
    const tab = list();
    const pullsPage = list();
    for (const { page, ctrl } of [tab, pullsPage]) {
      void ctrl.start({ shown: true });
      await settle();
      await page.answer(recorded["failed newer_cache"]);
    }
    for (const { ctrl } of [tab, pullsPage]) {
      nodeAssert.equal(ctrl.model().connection?.action, "reset_data");
      nodeAssert.deepEqual(ctrl.model().operation?.action, {
        kind: "activate",
        label: "Reset saved data",
        disabled: false,
      });
    }
    const said = pullsPage.ctrl.model().connection?.text;
    await tab.ctrl.resetSavedData();
    await settle();
    nodeAssert.equal(tab.ctrl.model().connection?.text, "Could not reset saved GitHub data.");
    nodeAssert.ok(
      !tab.ctrl.model().connection.text.includes("SECRET_CACHE_CLEAR_ERROR"),
      "reset error must ignore server body text",
    );
    nodeAssert.equal(tab.ctrl.model().connection?.action, "reset_data");
    nodeAssert.equal(pullsPage.ctrl.model().connection?.text, said, "the other list says its own");
    nodeAssert.deepEqual(
      [tab.asks.length, pullsPage.asks.length],
      [0, 0],
      "a refusal reads nothing",
    );
    clearStatus = 200;
    await Promise.all([tab.ctrl.resetSavedData(), pullsPage.ctrl.resetSavedData()]);
    await settle();
    nodeAssert.deepEqual(clears, [
      { route: "/api/plugin/github/cache-clear", method: "POST", body: "{}" },
      { route: "/api/plugin/github/cache-clear", method: "POST", body: "{}" },
    ]);
    for (const { asks, ctrl } of [tab, pullsPage]) {
      nodeAssert.deepEqual(asks, [{ state: "all", target: 500, retry: true }]);
      nodeAssert.notEqual(ctrl.model().connection?.action, "reset_data");
    }
    // A list that went hears no later reset; the one left reads again.
    pullsPage.ctrl.dispose();
    nodeAssert.equal(await savedData.reset(), true);
    await settle();
    nodeAssert.deepEqual([tab.asks.length, pullsPage.asks.length], [2, 1]);
    tab.ctrl.dispose();
  }
  for (const [name, context] of [
    ["a server with no GitHub repository", {}],
    ["a checkout whose origin cannot be listed", { checkout: true }],
  ]) {
    page = createPage();
    controller = panel.createPullsController(page.deps, {
      filter: "open",
      current: null,
      ...context,
    });
    void controller.start({ shown: true });
    await settle();
    await page.answer(recorded.not_github);
    steps.push(page.observe(name, controller));
    controller.dispose();
  }
  page = createPage();
  controller = panel.createPullsController(page.deps, { filter: "all", current: null });
  void controller.start({ shown: true });
  await settle();
  controller.dispose();
  await settle();
  steps.push({
    ...page.observe("dispose aborts presentation reads", controller, { paint: false }),
    timers: page.timerDelays(),
  });

  const hostile = panel.describeRow({
    type: "pull-request",
    id: "7",
    href: "/pull/7",
    number: 7,
    title: '<img src=x onerror="alert(1)"> & "quotes"',
    state: "merged",
    actor: null,
    created_at: "2026-09-17T12:00:00Z",
    updated_at: "2026-09-17T12:00:00Z",
    closed_at: "2026-09-17T12:00:00Z",
    merged_at: "2026-09-17T12:00:00Z",
    base: { ref: "main", sha: null, repository: null },
    head: { ref: "<b>topic</b>", sha: null, repository: null },
    labels: [],
  });
  return {
    steps,
    provider_calls: recorded.provider_calls,
    failures,
    hostile,
    revealRecovery: await revealRecoveryStory(panel),
    probes: await probeStory(panel),
    reader: await readerStory(),
    operationalStatus: operationalStory(),
    operationalVisibility: await paintStory(panel, false, true),
    paint: await paintStory(panel),
    numbers: await numberStory(panel),
  };
}

/** A revision changes between the top and the page holding a navigation's row. */
async function revealRecoveryStory(panel) {
  const story = {};
  const revised = (answer, revision) => ({
    ...answer,
    etag: `"reveal-${answer.body.list}-${revision}"`,
    body: { ...answer.body, generation: `reveal:${revision}` },
  });
  const located = (
    revision,
    answer = recorded.more_window,
    position = recorded.current.body.rows.length,
  ) => ({
    ...revised(answer, revision),
    body: {
      ...revised(answer, revision).body,
      rows: answer.body.rows.slice(0, 1),
      position,
    },
  });
  for (const mode of [
    "stable",
    "changing",
    "polling",
    "newSeek",
    "focusMoved",
    "noSeek",
    "probe304",
    "probe200",
    "probe202",
    "staging",
    "awaitedWindow",
  ]) {
    const page = createPage();
    let focus = "list";
    let filter = "open";
    const render = page.deps.render;
    page.deps.render = (model) => {
      if (model.filter !== filter) {
        filter = model.filter;
        focus = "body";
      }
      render(model);
    };
    const markAnchor = page.deps.markAnchor;
    page.deps.markAnchor = (previous, next, focused) => {
      markAnchor(previous, next, focused);
      if (focused) {
        focus = `row ${next}`;
      }
    };
    page.deps.focusPlace = () => (focus === "list" || focus === "body" ? focus : "elsewhere");
    const seeking = mode !== "noSeek";
    const controller = panel.createPullsController(page.deps, {
      filter: seeking && mode !== "awaitedWindow" ? "open" : "all",
      current: mode === "awaitedWindow" ? 8 : seeking ? 106 : null,
    });
    void controller.start({ shown: true });
    if (mode === "awaitedWindow") {
      await page.answer(revised(recorded.current, 1));
      // The row's location read is still held, so the top poll itself awaits this window.
      await page.answer(revised(recorded.more_window, 2), 1);
      assert(page.timerDelays().length === 0, "the outer poll waits behind the replay");
      await page.answer(revised(recorded.current, 2), 1);
      await page.answer(revised(recorded.more_window, 2), 1);
      await page.answer(located(2));
      assert(page.holds(8) && page.waitingCount() === 0, "the awaited window recovers once");
      const reads = page.requests();
      story[mode] = {
        topReads: reads.filter(
          (request) => request.startsWith("GET ") && !/[?&](at|after)=/.test(request),
        ).length,
        windowReads: reads.filter((request) => request.includes("&after=")).length,
        refreshAsks: reads.filter((request) =>
          request.startsWith("POST /api/plugin/github/pulls-refresh"),
        ).length,
        timers: page.timerDelays(),
      };
      controller.dispose();
      continue;
    }
    if (mode === "staging") {
      // This recorded catalog contains only closed rows; its completed backfill is All.
      const pages = Array.from({ length: 5 }, (_, at) => {
        const answer = recorded[`large_${at}`];
        return { ...answer, body: { ...answer.body, list: "all", complete: true } };
      });
      const target = pages[2].body.rows[0].number;
      await page.answer(revised(recorded.open_current, 0));
      controller.setCurrent(target);
      await page.answer(located(1, pages[2], 200));
      await page.answer(revised(pages[0], 1));
      await page.answer(revised(pages[1], 1));
      controller.onFocus();
      await settle();
      // Two held pages make the changed top stage its second page before committing.
      await page.answer(revised(pages[0], 2), 1);
      await page.fireProbe();
      const post = recorded.probe_unchanged;
      assert(page.waitingCount() === 3, "a probe overlaps the continuation and staged prefix");
      await page.answer(
        { ...post, body: { ...post.body, pulls: { ...revised(pages[0], 3).body, rows: [] } } },
        2,
      );
      await page.answer(revised(pages[2], 3));
      assert(!page.holds(target), "the changed continuation is still rejected while staging");
      await page.answer(revised(pages[1], 2));
      assert(page.waitingCount() === 1, "superseded staging hands off the pending mismatch");
      const requests = page.requests();
      assert(
        requests.at(-1) === "GET /api/plugin/github/pulls?state=all&limit=100",
        "superseded staging replays the top without a conditional tag",
      );
      await page.answer(revised(pages[0], 3));
      for (const answer of pages.slice(1)) {
        await page.answer(revised(answer, 3));
      }
      assert(page.waitingCount() === 0, "a staged handoff does not duplicate continuation reads");
      assert(page.holds(target) && focus === `row ${target}`, "staged recovery restores focus");
      const reads = [...requests, ...page.requests()].filter((request) =>
        request.startsWith("GET "),
      );
      story[mode] = {
        topReads: reads.filter((request) => !/[?&](at|after)=/.test(request)).length,
        windowReads: reads.filter((request) => request.includes("&after=")).length,
        current: target,
        focus,
        timers: page.timerDelays(),
      };
      controller.dispose();
      continue;
    }
    if (seeking) {
      await page.answer(revised(recorded.open_current, 1));
      controller.setCurrent(8);
      await page.answer(located(1));
    }
    const probe = mode.startsWith("probe");
    const top = revised(recorded.current, 1);
    if (probe) {
      top.body.probe_every_s = recorded.probe_unchanged.body.pulls.probe_every_s;
    }
    await page.answer(top);
    if (mode === "polling") {
      // The top read is already in flight when the older cached window mismatches.
      await page.fire(30_000);
    } else if (probe) {
      controller.onFocus();
      await settle();
      await page.fireProbe();
      const post = recorded[mode === "probe202" ? "probe_changed" : "probe_unchanged"];
      await page.answer(
        { ...post, body: { ...post.body, pulls: { ...post.body.pulls, generation: "reveal:2" } } },
        2,
      );
    }
    await page.answer(revised(recorded.more_window, 2));
    assert(!page.holds(8), "a mismatched page must not mix generations");
    if (!seeking) {
      assert(page.waitingCount() === 0, "ordinary cache filling adds no immediate retry");
    } else {
      assert(page.waitingCount() === 1, "a pending reveal has an immediate top read");
      if (mode === "polling") {
        await page.answer(revised(recorded.current, 1));
        await page.answer(revised(recorded.more_window, 2));
        assert(page.waitingCount() === 1, "an overlapping poll does not spend the retry");
      } else if (probe) {
        // A probe's receipt superseded this top read before it could chase the sought row.
        if (mode === "probe200") {
          await page.answer(top);
        } else {
          await page.notModified();
        }
        assert(page.waitingCount() === 1, "a superseded top read hands off the mismatch");
      }
      await page.answer(revised(recorded.current, 2));
      if (mode === "focusMoved") {
        focus = "elsewhere";
      }
      const changing = mode === "changing" || mode === "newSeek";
      await page.answer(revised(recorded.more_window, changing ? 3 : 2));
      assert(page.waitingCount() === 0, "repeated mismatches cannot loop immediate reads");
      assert(page.holds(8) !== changing, "a coherent retry alone restores the current row");
      if (mode === "newSeek") {
        controller.setCurrent(106);
        controller.setCurrent(8);
        await page.answer(located(3));
        await page.answer(revised(recorded.more_window, 3)); // Its held prefix is older.
        assert(page.waitingCount() === 1, "a new seek gets its own recovery attempt");
        await page.answer(revised(recorded.current, 3));
        await page.answer(revised(recorded.more_window, 3));
        assert(page.holds(8), "a new seek recovers without waiting for a timer");
      } else if (!changing) {
        assert(
          focus === (mode === "focusMoved" ? "elsewhere" : "row 8"),
          "the reveal restores only focus the reader has not moved",
        );
      }
    }
    const reads = page.requests().filter((request) => request.startsWith("GET "));
    const tops = reads.filter((request) => !/[?&](at|after)=/.test(request));
    assert(!tops.at(-1).includes("if-none-match"), "retry clears the tag");
    story[mode] = {
      topReads: tops.length,
      windowReads: reads.filter((request) => request.includes("&after=")).length,
      row8: page.holds(8),
      focus,
      timers: page.timerDelays(),
    };
    controller.dispose();
  }
  return story;
}

/**
 * The asks of a shown list the server probes (`probe_every_s`): one every interval on a timer
 * of its own, current or stale, with no read of the list unless an ask started a scan; none
 * while the page is hidden or the tab is not shown; and one at once when it shows again.
 */
async function probeStory(panel) {
  const page = createPage();
  page.clock.now = Date.parse(recorded.refreshed.body.fetched_at) + 5_000;
  const controller = panel.createPullsController(page.deps, { filter: "all", current: null });
  const story = [];
  const look = (step) => {
    const snapshot = controller.snapshot();
    story.push({
      step,
      requests: page.requests(),
      poll: snapshot.timer,
      probeInMs: page.probeDelay(),
      firstRow: page.firstTitle(),
    });
  };
  void controller.start({ shown: true });
  await settle();
  await page.answer(recorded.refreshed);
  await page.answer(recorded.more_window);
  look("a current list is shown: its first probe ask is due at once");
  await page.fireProbe();
  look("the ask is sent");
  await page.answer(recorded.probe_unchanged);
  look("GitHub has nothing new: nothing is read, and the next ask waits an interval");
  await page.fireProbe();
  await page.answer(recorded.probe_changed);
  look("the next ask finds a change, and its scan starts: the poll turns fast");
  await page.fireProbe();
  look("an ask due while that scan runs is not sent, and the next waits an interval");
  await page.fire(1000);
  await page.answer(recorded.probe_scanned);
  await page.answer(recorded.probe_scanned_more);
  look("the scan's rows are read");
  page.setVisible(false);
  controller.onVisibilityChange();
  await settle();
  look("hidden: no timer waits to ask");
  page.clock.now += 60_000;
  page.setVisible(true);
  controller.onVisibilityChange();
  await settle();
  await page.poll(recorded.probe_scanned);
  look("visible again a minute later: the list is read, and a probe ask is due at once");
  controller.setShown(false);
  await settle();
  look("the tab is not shown: no timer waits to ask");
  controller.dispose();
  // Pausing or disposing the panel clears an ask that waits (review A12 of #737).
  for (const stop of ["pause", "dispose"]) {
    const other = createPage();
    other.clock.now = page.clock.now;
    const stopped = panel.createPullsController(other.deps, { filter: "all", current: null });
    void stopped.start({ shown: true });
    await settle();
    await other.answer(recorded.refreshed);
    await other.answer(recorded.more_window);
    await other.fireProbe();
    await other.answer(recorded.probe_unchanged);
    const waited = other.probeDelay();
    stopped[stop]();
    await settle();
    story.push({
      step: `${stop} while the next ask waits ${waited} ms: no timer waits to ask`,
      probeInMs: other.probeDelay(),
    });
    stopped.dispose();
  }
  return story;
}

/**
 * How a visible cold direct page or a reader's row selection fills the record cache,
 * and what the page says when it reaches the job limit.
 */
async function readerStory() {
  const page = await import(pathToFileURL(pagePath).href).then(withOperationalRequests);
  const story = [];
  /** One page, with the answers it gets by the order it asks. */
  async function opened(name, reader, answers, letGo = null) {
    const asked = [];
    let shown = null;
    const timers = new Map();
    let next = 1;
    const controller = page.createPullController(
      {
        request(method, route, options) {
          asked.push(`${method} ${route}${options.body ? ` ${JSON.stringify(options.body)}` : ""}`);
          const answer = method === "POST" ? answers.refresh : answers.pull;
          return Promise.resolve({ status: answer.status, etag: answer.etag, body: answer.body });
        },
        schedule(callback, delayMs) {
          const handle = next;
          next += 1;
          timers.set(handle, { callback, delayMs });
          return handle;
        },
        cancel: (handle) => timers.delete(handle),
        now: () => Date.parse("2026-09-17T12:00:30Z"),
        isVisible: () => true,
        render: (model) => {
          shown = model;
        },
        renderMarkdown() {},
        reload() {},
        navigate() {},
      },
      { number: 7, tab: "", reader },
    );
    await controller.start();
    await settle();
    const before = {
      message: shown.message,
      canRefresh: shown.canRefresh,
      revalidating: shown.revalidating,
    };
    const waits = [...timers.values()].map((timer) => timer.delayMs);
    for (const [handle, timer] of [...timers.entries()]) {
      if (timer.delayMs !== page.SLOW_POLL_MS && timer.delayMs !== page.FAST_POLL_MS) {
        timers.delete(handle);
        timer.callback();
      }
    }
    await settle();
    const entry = {
      name,
      asked: asked.splice(0),
      waits,
      before,
      after: {
        message: shown.message,
        canRefresh: shown.canRefresh,
        revalidating: shown.revalidating,
      },
    };
    if (letGo !== null) {
      // The key is let go where it opened this page: its wait runs out once more, and it asks.
      letGo();
      for (const [handle, timer] of [...timers.entries()]) {
        if (timer.delayMs !== page.SLOW_POLL_MS && timer.delayMs !== page.FAST_POLL_MS) {
          timers.delete(handle);
          timer.callback();
        }
      }
      await settle();
      entry["once let go"] = {
        asked: asked.splice(0),
        message: shown.message,
        revalidating: shown.revalidating,
      };
    }
    story.push(entry);
    controller.dispose();
  }
  const { absent, refresh_started: started, too_many: tooMany, current } = pageRecorded;
  await opened("a visible cold direct link fills the cache", null, {
    pull: absent,
    refresh: started,
  });
  await opened(
    "a click on a row with no record fetches it at once",
    { fetchAfterMs: 0, initial: null },
    { pull: absent, refresh: started },
  );
  await opened(
    "a key stopping on one waits, so tapping past it spends nothing",
    { fetchAfterMs: page.REFRESH_ASK_MS, initial: null },
    { pull: absent, refresh: started },
  );
  let holding = true;
  await opened(
    "a key still held waits out the page it opened, however long: it fetches nothing",
    { fetchAfterMs: page.REFRESH_ASK_MS, initial: null, walking: () => holding },
    { pull: absent, refresh: started },
    () => {
      holding = false;
    },
  );
  await opened(
    "past the bound on jobs it says why, and offers Fetch",
    { fetchAfterMs: 0, initial: null },
    { pull: absent, refresh: tooMany },
  );
  // A current record is probed at once (`probe_every_s`): GitHub answers the server's
  // conditional read unchanged, so nothing is fetched.
  await opened(
    "a row with a current record is probed at once, and an unchanged probe fetches nothing",
    { fetchAfterMs: 0, initial: { etag: current.etag, body: current.body } },
    { pull: { status: 304, etag: current.etag, body: null }, refresh: pageRecorded.probed },
  );
  // A stale record is shown at once and refreshed behind it, with nothing to press: a click
  // asks at once, a key that stops on the row after the same wait as a fetch, and a key still
  // held not until it is let go. Each is painted revalidating from its first paint.
  const { stale, refresh_again: refreshAgain } = pageRecorded;
  const staleRow = { etag: stale.etag, body: stale.body };
  const staleAnswers = {
    pull: { status: 304, etag: stale.etag, body: null },
    refresh: refreshAgain,
  };
  await opened(
    "a click on a row whose record is stale refreshes it at once",
    { fetchAfterMs: 0, initial: staleRow },
    staleAnswers,
  );
  await opened(
    "a key stopping on a stale row refreshes it after the wait",
    { fetchAfterMs: page.REFRESH_ASK_MS, initial: staleRow },
    staleAnswers,
  );
  holding = true;
  await opened(
    "a key still held over a stale row refreshes nothing until it is let go",
    { fetchAfterMs: page.REFRESH_ASK_MS, initial: staleRow, walking: () => holding },
    staleAnswers,
    () => {
      holding = false;
    },
  );
  return story;
}

// ── The paint ──────────────────────────────────────────────────
//
// mountPullsPanel builds the list's elements. Here it builds them in a stand-in for the DOM,
// just enough of one to hold elements, attributes, and text, so what the rows are made of is
// read back from the production code: the tree's roles, a title that is markup painted as
// text, an append that builds only the rows it adds, and ages told again as time passes. What
// only a browser has -- layout, focus rings, scrolling -- stays the paint exemption's.

const { FakeNode, FakeElement } = require("./pulls-test-dom.js");

const { createPaintStories } = require("./github-pulls-panel-paint-story.js");
const { operationalStory, paintStory } = createPaintStories({
  assert,
  settle,
  recorded,
  optionalStacks,
  filesRecorded,
  pagePath,
  PREFETCH_ROUTE,
});

// ── The numbers ────────────────────────────────────────────────
//
// The state chips and Refresh are situational, so each takes a number from its place on screen
// through the SDK's shortcut surface (docs/design-system.md, "Keyboard Shortcuts"). The
// shortcut stand-in is the production registry and plugin facade, static/keyboard-shortcuts.js
// and static/plugin-shortcuts.js, loaded whole into a realm of their own as `shell-tools` loads
// them, and the panel's `mb.shortcuts.attach` is the facade's. Around the panel is a page
// shaped as the shell's: the navigation pane, with its header's Refresh, which the production
// refresh plan (static/refresh-plan.js) runs and the shell numbers through `attachNumbered()`
// as static/shell-keymap.js does, the Files tab's filter bar, whose triggers the shell numbers
// the same way, and the Pulls tab, before the main pane, with a pull request header's Browse
// code. Switching tabs hides the other with `display: none`, as main-tabs.js does. The
// elements answer what the registry reads of one in a browser: connection, `hidden` and
// `display: none` up the tree, `inert`, and document order.

async function numberStory(panel) {
  const vm = require("node:vm");
  let filterOptions = [];
  class NumberedElement extends FakeElement {
    get parentElement() {
      return this.parentNode instanceof FakeElement ? this.parentNode : null;
    }
    get inert() {
      return this.attributes.has("inert");
    }
    hasAttribute(name) {
      return this.attributes.has(name);
    }
    checkVisibility() {
      for (let node = this; node; node = node.parentNode) {
        if (
          node.hidden === true ||
          node.attributes?.has("hidden") ||
          node.style?.display === "none"
        ) {
          return false;
        }
      }
      return true;
    }
    compareDocumentPosition(other) {
      let root = this;
      while (root.parentNode) {
        root = root.parentNode;
      }
      const order = [];
      const visit = (node) => {
        order.push(node);
        for (const child of node.childNodes) {
          visit(child);
        }
      };
      visit(root);
      // Node.DOCUMENT_POSITION_FOLLOWING, or PRECEDING.
      return order.indexOf(other) > order.indexOf(this) ? 4 : 2;
    }
    set innerHTML(markup) {
      super.innerHTML = markup;
      if (this.classList.contains("github-pulls-filters")) {
        for (const option of filterOptions) {
          const chip = new NumberedElement("button");
          chip.dataset.chipValue = option.value;
          chip.append(option.label);
          this.append(chip);
        }
      }
    }
    querySelectorAll(selector) {
      if (selector === "button" && this.classList.contains("github-pulls-filters")) {
        return this.childNodes;
      }
      return super.querySelectorAll();
    }
  }
  /** A control's own label: its first text, before a tally or a badge, or a glyph's name. */
  const name = (node) => node.childNodes[0]?.textContent.trim() || node.getAttribute("aria-label");
  const element = (tag, label) => {
    const made = new NumberedElement(tag);
    made.append(label);
    return made;
  };
  const listeners = [];
  const body = new NumberedElement("body");
  const document = {
    activeElement: null,
    visibilityState: "visible",
    body,
    addEventListener(type, listener, options) {
      const entry = { type, listener };
      listeners.push(entry);
      options?.signal?.addEventListener("abort", () => {
        listeners.splice(listeners.indexOf(entry), 1);
      });
    },
    removeEventListener(type, listener) {
      const at = listeners.findIndex((entry) => entry.type === type && entry.listener === listener);
      if (at >= 0) {
        listeners.splice(at, 1);
      }
    },
    createElement: (tag) => new NumberedElement(tag),
    createDocumentFragment: () => new FakeNode("#fragment"),
    importNode: (node) => new NumberedElement(node.localName),
  };
  // What the panel asked the server, and the answers it waits for.
  const asked = [];
  const answers = [];
  const saved = {};
  const globals = {
    document,
    window: {
      addEventListener() {},
      setTimeout: () => 0,
      clearTimeout() {},
    },
    getComputedStyle: () => ({ getPropertyValue: () => "24" }),
    HTMLElement: NumberedElement,
    Element: NumberedElement,
    MouseEvent: class {},
    DOMParser: class {
      parseFromString() {
        return { body: { firstElementChild: new NumberedElement("svg") } };
      }
    },
    fetch(route, init = {}) {
      if (route === "/api/plugin/github/stacks") {
        return Promise.resolve({
          status: optionalStacks.missing.status,
          headers: { get: () => optionalStacks.missing.etag },
          json: async () => optionalStacks.missing.body,
        });
      }
      if (route === PREFETCH_ROUTE) {
        return Promise.resolve({
          status: 200,
          headers: { get: () => null },
          json: async () => ({ prefetch: "not_due" }),
        });
      }
      asked.push(`${init.method ?? "GET"} ${route}${init.body ? ` ${init.body}` : ""}`);
      return new Promise((resolve) => {
        answers.push({ route, resolve });
      });
    },
  };
  for (const [key, value] of Object.entries(globals)) {
    saved[key] = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
  }
  const realNow = Date.now;
  Date.now = () => Date.parse(recorded.more_done.body.fetched_at) + 30_000;
  const shell = { console, document, HTMLElement: NumberedElement };
  shell.window = shell;
  vm.createContext(shell);
  for (const file of ["keyboard-shortcuts.js", "plugin-shortcuts.js"]) {
    const source = path.join(repoRoot, "src/metabrowser/static", file);
    vm.runInContext(fs.readFileSync(source, "utf8"), shell, { filename: source });
  }
  const registry = shell.MetabrowserKeyboardShortcuts.create({ document });
  const facade = shell.MetabrowserPluginShortcuts;
  const detachRegistry = facade.attachShortcutRegistry(registry);
  try {
    const recency = element("button", "Modified within");
    const types = element("button", "File type");
    const filterBar = new NumberedElement("div");
    filterBar.append(recency, types);
    const filesTab = new NumberedElement("div");
    const pullsTab = new NumberedElement("div");
    // The header's Refresh, as server.py draws it on every tab, named and offered, run by the
    // production plan in a realm of its own with no document, so it does not mount itself.
    // The Pulls tab is in front and no pull request holds the pane, so the list is the part on
    // screen: the button waits while the list's refresh is on its way.
    const refresh = new NumberedElement("button");
    refresh.setAttribute("aria-label", "Refresh");
    const planFile = path.join(repoRoot, "src/metabrowser/static/refresh-plan.js");
    const planRealm = { console, Promise };
    planRealm.window = planRealm;
    vm.createContext(planRealm);
    vm.runInContext(fs.readFileSync(planFile, "utf8"), planRealm, { filename: planFile });
    const runtime = planRealm.MetabrowserRefreshPlan;
    // The tab in front, as `show` below puts it; no pull request holds the pane.
    let front = "pulls";
    const plan = runtime.createPlan({
      shown: (id) => runtime.isShown(id, { front, owner: "none" }),
      waiting(on) {
        if (on) {
          refresh.setAttribute("aria-disabled", "true");
        } else {
          refresh.removeAttribute("aria-disabled");
        }
      },
    });
    refresh.addEventListener("click", () => void plan.press());
    const header = new NumberedElement("header");
    header.append(refresh);
    const navigation = new NumberedElement("div");
    navigation.append(header, filterBar, filesTab, pullsTab);
    const browseCode = element("a", "Browse code");
    const main = new NumberedElement("div");
    main.append(browseCode);
    body.append(navigation, main);
    const show = (tab) => {
      front = tab;
      filterBar.style.display = tab === "files" ? "" : "none";
      filesTab.style.display = tab === "files" ? "" : "none";
      pullsTab.style.display = tab === "pulls" ? "" : "none";
    };
    // What the shell's filter menus and the page's link were asked to do.
    const ran = [];
    // Attached before the panel mounts, and after it in the page: the place decides.
    registry.attachNumbered(refresh, {
      activate() {
        void plan.press();
        return true;
      },
      placement: "beside",
    });
    for (const trigger of [recency, types]) {
      registry.attachNumbered(trigger, { activate: () => ran.push(name(trigger)) });
    }
    facade.attachShortcut(browseCode, {
      activate: () => ran.push(name(browseCode)),
      id: "github.pull.header.browse",
      numbered: true,
    });
    const heard = [];
    let chipChange = null;
    const mb = {
      ...require("./sdk-ref-fixture.js").refHelpers(document),
      perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
      filterControls: {
        groupHtml({ options }) {
          filterOptions = options;
          return "<div></div>";
        },
        bind(_root, handlers) {
          chipChange = handlers.onChange;
          return () => {};
        },
      },
      formatTimestamp: (seconds) => new Date(seconds * 1000).toISOString(),
      shortcuts: { attach: facade.attachShortcut },
    };
    show("pulls");
    const mounted = panel.mountPullsPanel(
      pullsTab,
      {
        kind: "pull-request-list",
        pullsNav: {
          filter: "all",
          current: null,
          shown: true,
          refreshAhead: false,
          refreshParts: plan,
          scrollRoot: null,
          open() {},
          file: null,
          fileHref: () => null,
          pageFor: () => null,
          onPageChange: () => () => {},
          filterChanged: (state) => heard.push(state),
        },
      },
      mb,
    );
    await settle();
    const filters = pullsTab.childNodes.find((node) =>
      node.classList?.contains("github-pulls-filters"),
    );
    const chips = filters.childNodes.filter((node) => node.dataset.chipValue !== undefined);
    const chip = (value) => chips.find((node) => node.dataset.chipValue === value);
    const numbers = () => registry.liveNumbers().map((node, at) => `${at + 1} ${name(node)}`);
    /** What one act asked of the server and the list, what else ran, and where it moved focus. */
    async function acted(what, act) {
      asked.length = 0;
      heard.length = 0;
      ran.length = 0;
      const before = document.activeElement;
      const handled = act();
      await settle();
      return present({
        what,
        handled,
        asked: [...asked],
        list: heard.length > 0 ? heard.join(", ") : null,
        ran: [...ran],
        focused: document.activeElement === before ? null : name(document.activeElement),
      });
    }
    /** A digit typed outside a text field, through every document listener as a browser would. */
    const press = (digit) =>
      acted(`press ${digit}`, () => {
        const event = {
          type: "keydown",
          key: digit,
          code: "",
          altKey: false,
          ctrlKey: false,
          metaKey: false,
          shiftKey: false,
          repeat: false,
          isComposing: false,
          target: body,
          defaultPrevented: false,
          preventDefault() {
            this.defaultPrevented = true;
          },
        };
        for (const entry of listeners.filter((candidate) => candidate.type === "keydown")) {
          entry.listener(event);
        }
        return event.defaultPrevented;
      });
    // A click on a segment, as static/filter-controls.js reports one: nothing for the chip
    // already chosen, else the group's change. A click on Refresh is the plan's listener.
    const clickChip = (value) =>
      acted(`click ${name(chip(value))}`, () => {
        if (chip(value).getAttribute("aria-checked") !== "true") {
          chipChange("github-pulls-filter", value, "one");
        }
      });
    const clickRefresh = () => acted("click Refresh", () => refresh.listeners.get("click")());
    /** Answer the oldest request waiting on *route* with a recorded answer. */
    async function answer(route, recording) {
      const at = answers.findIndex((waiting) => waiting.route.split("?")[0] === route);
      assert(at >= 0, `no request waits on ${route}`);
      const [{ resolve }] = answers.splice(at, 1);
      resolve({
        status: recording.status,
        headers: { get: () => recording.etag },
        json: async () => recording.body,
      });
      await settle();
    }

    const story = {};
    // The Pulls tab shows, the Files tab's filter bar is hidden, and the list is loading.
    story["the Pulls tab, loading"] = numbers();
    assert(
      numbers().join() === "1 Refresh,2 Open,3 Closed,4 All,5 Browse code",
      "Refresh and the chips take 1 to 4 in reading order, before the page's link",
    );
    assert(
      plan.parts().join() === "page,pulls",
      "the list lends the page beside it and itself to the one Refresh",
    );
    // While the list loads it has nothing to refresh: a press asks the server nothing, and
    // the button is offered again at once.
    const whileLoading = [await press("1"), await clickRefresh()];
    story["Refresh while the list loads"] = whileLoading;
    assert(
      whileLoading.every((step) => step.asked === undefined) && !plan.waiting(),
      "positive control: a press while the list loads asks nothing",
    );
    await answer("/api/plugin/github/pulls", recorded.more_done);
    story["the Pulls tab, settled"] = numbers();
    const byKey = await press("1");
    const waited = refresh.getAttribute("aria-disabled");
    await answer("/api/plugin/github/pulls-refresh", recorded.not_due);
    const offered = refresh.getAttribute("aria-disabled");
    const byClick = await clickRefresh();
    story.Refresh = [byKey, byClick];
    story["the button while the list's refresh is on its way, then once it is answered"] = [
      waited,
      offered,
    ];
    assert(
      waited === "true" && offered === null,
      "the button waits while the list's refresh is on its way, and only then",
    );
    assert(
      byKey.asked.length === 1 && JSON.stringify(byKey.asked) === JSON.stringify(byClick.asked),
      "Refresh's number asks for what its click asks for",
    );
    // Each chip's number, then each chip's click, from the same list: the same asks in the
    // same order. Then the chip already chosen: its number, like its click, asks for nothing.
    const chosen = [];
    for (const act of [
      () => press("2"),
      () => press("3"),
      () => press("4"),
      () => clickChip("open"),
      () => clickChip("closed"),
      () => clickChip("all"),
      () => press("4"),
      () => clickChip("all"),
    ]) {
      chosen.push(await act());
    }
    story["the state chips"] = chosen;
    const asks = (step) => JSON.stringify([step.asked, step.list]);
    assert(
      [0, 1, 2].every((at) => chosen[at].asked && asks(chosen[at]) === asks(chosen[at + 3])),
      "a chip's number asks for the list its click asks for",
    );
    assert(
      chosen
        .slice(0, 3)
        .map((step) => step.list)
        .join() === "open,closed,all",
      "2, 3, and 4 are Open, Closed, and All",
    );
    assert(
      asks(chosen[6]) === asks({}) && asks(chosen[7]) === asks({}),
      "the chosen chip's number asks for nothing, as its click does",
    );
    assert(
      chosen
        .slice(0, 3)
        .map((step) => step.focused)
        .join() === "Open,Closed,All",
      "a chip's number moves focus to the chip",
    );
    // Holding Shift shows each live number on its control.
    registry.setRevealed(true);
    // A badge is in its control, or, placed beside it as Refresh's is, in the control's
    // parent (static/keyboard-shortcuts.js, `mountBadge`).
    const isBadge = (child, placement) =>
      child.classList?.contains("kbd-badge") &&
      (placement === undefined || child.dataset.kbdPlacement === placement);
    story["the keycaps while Shift is held"] = [refresh, ...chips, recency, types, browseCode]
      .map((node) => {
        const badge =
          node.childNodes.find((child) => isBadge(child)) ??
          (node === refresh
            ? node.parentNode.childNodes.find((child) => isBadge(child, "beside"))
            : undefined);
        return `${name(node)} ${badge?.textContent ?? "none"}`;
      })
      .join(", ");
    registry.setRevealed(false);
    // The Files tab shows: the hidden panel's controls give up their numbers, and the
    // navigation's Refresh, on every tab, keeps 1.
    show("files");
    story["the Files tab"] = numbers();
    assert(
      numbers().join() === "1 Refresh,2 Modified within,3 File type,4 Browse code",
      "the hidden panel's controls hold no number",
    );
    story["on the Files tab"] = [await press("2"), await press("4"), await press("5")];
    // Behind the Files tab the list is a part not on screen: a press runs it after what is,
    // and it asks the catalog job as it does in front, so Pulls is fresh when it shows.
    mounted.setShown(false);
    const listAsks = () =>
      answers.filter(
        (waiting) => waiting.route.split("?")[0] === "/api/plugin/github/pulls-refresh",
      ).length;
    // The click's refresh, still on its way, is answered first: a part already on its way
    // asks again for nothing.
    while (listAsks() > 0) {
      await answer("/api/plugin/github/pulls-refresh", recorded.not_due);
    }
    const asksBefore = listAsks();
    const behind = await press("1");
    // The parts not on screen run after the press is handled, the page's first.
    await settle();
    const listAsked = listAsks() === asksBefore + 1;
    assert(listAsked, "a press behind another tab refreshes the list");
    story["Refresh behind the Files tab"] = {
      ...behind,
      "then the list's catalog job": listAsked ? "asked" : "not asked",
    };
    show("pulls");
    assert(numbers().length === 5, "the Pulls tab shows its numbers again");
    // Disposal ends the chips' numbers and takes the list's parts back from the plan, and the
    // page's link moves up to 2, after the shell's Refresh. Put back in the page, the disposed
    // panel's controls still hold none: their numbers were let go.
    mounted.dispose();
    story["the Pulls tab, disposed"] = numbers();
    pullsTab.append(filters);
    assert(
      numbers().join() === "1 Refresh,2 Browse code",
      "a disposed panel's chips hold no number",
    );
    assert(plan.parts().length === 0, "a disposed list takes its parts back from the plan");
    filters.remove();
    story["after disposal"] = [await press("2"), await press("3")];
    show("files");
    story["the Files tab, after disposal"] = numbers();
    return story;
  } finally {
    detachRegistry();
    registry.dispose();
    Date.now = realNow;
    for (const [key, descriptor] of Object.entries(saved)) {
      if (descriptor === undefined) {
        delete globalThis[key];
      } else {
        Object.defineProperty(globalThis, key, descriptor);
      }
    }
  }
}

// A step that awaits an answer nobody gives ends the process quietly, with nothing printed.
let finished = false;
process.on("beforeExit", () => {
  if (!finished) {
    process.stderr.write("the session stopped on a request no step answered\n");
    process.exitCode = 1;
  }
});

// Printed in two parts: this script prints the steps, and github-pulls-panel-second-session.js,
// which runs this same session, the rest. tryscript matches a command's expected output as one
// regular expression, and the whole transcript in one block is larger than V8 compiles.
// `--part 2` selects the second here, and `--part all` prints everything, for a reader.
run()
  .then((transcript) => {
    finished = true;
    const { steps, ...rest } = transcript;
    const part = process.argv.indexOf("--part");
    const wanted = part === -1 ? "1" : process.argv[part + 1];
    const chosen =
      wanted === "all" || wanted === "selection" ? transcript : wanted === "2" ? rest : { steps };
    process.stdout.write(`${JSON.stringify(chosen, null, 2)}\n`);
  })
  .catch((error) => {
    process.stderr.write(`${error.stack || error}\n`);
    process.exitCode = 1;
  });
