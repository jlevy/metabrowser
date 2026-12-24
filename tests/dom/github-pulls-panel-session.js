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
    formatTime: (iso) => new Date(iso).toISOString(),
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
      formatTime: (iso) => new Date(iso).toISOString(),
      formatCount: (count) => count.toLocaleString("en-US"),
      more: false,
      error: null,
    });
    failures[name.slice("failed ".length)] = {
      status: model.status,
      connection: model.connection,
      operation: model.operation,
      advisory: model.advisory,
    };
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

/** One element as a line: its tag, classes, and attributes. */
function described(element) {
  const attributes = [...element.attributes].map(([name, value]) => `${name}="${value}"`);
  return [
    element.localName,
    element.className && `.${[...element.classes].join(".")}`,
    ...attributes,
  ]
    .filter(Boolean)
    .join(" ");
}

function operationalStory() {
  const previous = Object.getOwnPropertyDescriptor(globalThis, "document");
  const document = { activeElement: null, createElement: (tag) => new FakeElement(tag) };
  globalThis.document = document;
  try {
    const { createLoadingProgress, mountOperationalStatus } =
      require("./sdk-ref-fixture.js").refHelpers(document);
    const missing = createLoadingProgress("missing", "Loading a list");
    assert(
      missing.childNodes.length === 1 &&
        missing.textContent === "" &&
        missing.getAttribute("aria-label") === "Loading a list",
      "a missing-content shape reserves space and carries only an accessible label",
    );
    const host = new FakeElement("div");
    const fallback = new FakeElement("button");
    let presses = 0;
    let restores = 0;
    const options = {
      scope: "github.pulls",
      activate: () => {
        presses += 1;
      },
      restoreFocus() {
        restores += 1;
        fallback.focus();
      },
    };
    const first = mountOperationalStatus(host, options);
    assert(host.hidden, "lazy operational state starts empty");
    const failed = {
      state: "degraded",
      text: "Could not refresh the list.",
      busy: false,
      retrying: false,
      action: { kind: "activate", label: "Retry", disabled: false },
      details: { at: "2026-09-17T12:00:00Z" },
    };
    first.update(failed);
    const [message, retry, _link, detailsToggle] = first.element.childNodes;
    assert(host.childNodes.length === 1, "one operational status owns the host");
    assert(message.getAttribute("role") === "status", "held rows use a polite status");
    assert(!detailsToggle.hidden, "failure operational status shows Details");
    assert(detailsToggle.getAttribute("aria-expanded") === "false", "Details starts collapsed");
    retry.focus();
    retry.listeners.get("click")();
    assert(presses === 1, "Retry invokes exactly the supplied operation");
    first.update({
      ...failed,
      busy: true,
      retrying: true,
      action: { kind: "activate", label: "Retry", disabled: true },
    });
    retry.listeners.get("click")();
    assert(presses === 1 && document.activeElement === retry, "retrying is inert and keeps focus");
    first.update(null);
    assert(
      host.hidden && restores === 1 && document.activeElement === fallback,
      "recovery restores focus before its control leaves",
    );
    first.update({ ...failed, state: "failed" });
    assert(
      message.getAttribute("role") === "alert",
      "an unavailable first list announces failure once",
    );
    const replacement = mountOperationalStatus(host, { ...options, scope: "files" });
    assert(
      !host.hidden && !first.element.hidden && replacement.element.hidden,
      "a hidden lazy scope cannot erase the active operational status",
    );
    replacement.update({
      state: "working",
      text: "Loading files…",
      busy: true,
      retrying: false,
      action: null,
      details: null,
    });
    const pending = replacement.element.childNodes.at(-1);
    replacement.update({
      state: "working",
      text: "Loading files…",
      busy: true,
      retrying: false,
      action: null,
      details: null,
    });
    assert(
      pending === replacement.element.childNodes.at(-1) &&
        pending.getAttribute("aria-label") === "Loading files…" &&
        pending.textContent === "" &&
        replacement.element.firstElementChild.hidden,
      "polling keeps one accessible progress mark and no message",
    );
    first.dispose();
    first.update(failed);
    assert(
      host.firstElementChild === replacement.element && !host.hidden,
      "old disposal cannot erase a replacement scope",
    );
    const delayed = pending.classList.contains("mb-delayed-loading");
    replacement.update(null);
    assert(host.hidden && pending.hidden, "quick completion clears the indicator");
    replacement.dispose();
    assert(host.hidden && host.childNodes.length === 0, "disposal releases the shared host");
    return {
      oneScopedStatus: true,
      retryInertWhileBusy: true,
      recoveryRestoresFocus: true,
      firstFailureAlerts: true,
      replacementSurvivesOldDisposal: true,
      loadingUsesSharedDelay: delayed,
      disposed: true,
    };
  } finally {
    if (previous === undefined) {
      delete globalThis.document;
    } else {
      Object.defineProperty(globalThis, "document", previous);
    }
  }
}

async function paintStory(panel, selection = false, visibility = false) {
  const { SLOW_POLL_MS, FAST_POLL_MS } = await import(pathToFileURL(pagePath).href).then(
    withOperationalRequests,
  );
  const answers = [];
  const browserFailures = [];
  let lastResponse = null;
  const pageChanges = new Set();
  let pageHost = null;
  const timers = new Map();
  let nextTimer = 1;
  let now = Date.parse(recorded.more_done.body.fetched_at) + 30_000;
  let built = 0;
  // The work an append could spend on rows already painted: ages told, and rows keyed.
  let aged = 0;
  let keyed = 0;
  let filterOptions = [];
  class PanelElement extends FakeElement {
    set innerHTML(markup) {
      super.innerHTML = markup;
      if (this.classList.contains("github-pulls-filters")) {
        for (const option of filterOptions) {
          const chip = new FakeElement("button");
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
  const document = {
    activeElement: null,
    visibilityState: "visible",
    addEventListener() {},
    createElement(tag) {
      if (tag === "li") {
        built += 1;
      }
      return new PanelElement(tag);
    },
    createDocumentFragment: () => new FakeNode("#fragment"),
    importNode: (node) => new FakeElement(node.localName),
  };
  /** @type {((entries: {isIntersecting: boolean}[]) => void) | null} */
  const saved = {};
  const globals = {
    document,
    window: {
      addEventListener() {},
      requestAnimationFrame: (paint) => setImmediate(paint),
      cancelAnimationFrame: clearImmediate,
      setTimeout(callback, delayMs) {
        timers.set(nextTimer, { callback, delayMs });
        nextTimer += 1;
        return nextTimer - 1;
      },
      clearTimeout: (handle) => timers.delete(handle),
    },
    getComputedStyle: () => ({ getPropertyValue: () => "24" }),
    HTMLElement: FakeElement,
    Element: FakeElement,
    MouseEvent: class {},
    DOMParser: class {
      parseFromString() {
        return { body: { firstElementChild: new FakeElement("svg") } };
      }
    },
    IntersectionObserver: class {
      takeRecords() {}
      observe() {}
      disconnect() {}
    },
    fetch: (route, init) =>
      route === "/api/plugin/github/stacks"
        ? Promise.resolve({
            status: optionalStacks.missing.status,
            headers: { get: () => optionalStacks.missing.etag },
            json: async () => optionalStacks.missing.body,
          })
        : route === PREFETCH_ROUTE
          ? Promise.resolve({
              status: 200,
              headers: { get: () => null },
              json: async () => ({ prefetch: "not_due" }),
            })
          : new Promise((resolve) => {
              answers.push({ route, init, resolve });
            }),
  };
  for (const [name, value] of Object.entries(globals)) {
    saved[name] = Object.getOwnPropertyDescriptor(globalThis, name);
    Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  }
  const realNow = Date.now;
  Date.now = () => now;
  async function answer(recording, index = 0) {
    const [{ resolve }] = answers.splice(index, 1);
    lastResponse = {
      status: recording.status,
      headers: { get: () => recording.etag },
      json: async () => recording.body,
    };
    resolve(lastResponse);
    await settle();
  }
  try {
    const ages = require("./sdk-ref-fixture.js").ageHelpers(document, () => now);
    const mb = {
      eventReports: {
        failure(subject, detail) {
          browserFailures.push({ subject, detail });
          return true;
        },
      },
      ...require("./sdk-ref-fixture.js").refHelpers(document),
      perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
      filterControls: {
        groupHtml({ options }) {
          filterOptions = options;
          return "<div></div>";
        },
        bind: () => () => {},
      },
      // The shell's one age builder, as of the session's clock, counting each age it tells.
      ageLabel(...args) {
        aged += 1;
        return ages.ageLabel(...args);
      },
      retellAge(...args) {
        aged += 1;
        return ages.retellAge(...args);
      },
      formatTimestamp: (seconds) => new Date(seconds * 1000).toISOString(),
    };
    // What the server answered, but with the first row's title written as markup: what is under
    // test is how a title is painted, and every title GitHub sends is a user's text.
    const first = structuredClone(recorded.more_done);
    first.body.rows[0].title = '<img src=x onerror="alert(1)"> & <b>bold</b>';
    first.body.rows[0].base.ref = "release/←base";
    first.body.rows[0].head.ref = "feature/←<literal>";
    first.body.rows[0].head.repository = "fork/demo";
    const container = new FakeElement("div");
    if (selection) {
      document.body = container;
      container.bounds = () => ({
        top: 0,
        bottom: 700,
        height: 700,
        left: 0,
        right: 800,
        width: 800,
      });
    }
    const opened = [];
    const current = first.body.rows[1].number;
    // The navigation's one Refresh (static/refresh-plan.js), to which the list lends its parts:
    // what it lends, and what each asks when the plan runs it.
    const lent = new Map();
    const refreshParts = {
      provide(id, run) {
        lent.set(id, run);
        return () => {
          if (lent.get(id) === run) {
            lent.delete(id);
          }
        };
      },
    };
    const operationalHost = new FakeElement("div");
    const mounted = panel.mountPullsPanel(
      container,
      {
        kind: "pull-request-list",
        pullsNav: {
          operationalStatus: operationalHost,
          filter: "all",
          current,
          shown: true,
          refreshAhead: false,
          refreshParts,
          scrollRoot: selection ? container : null,
          open: (route) => opened.push(route.number),
          file: selection ? "src/app.txt" : null,
          fileHref: (number, path) => `/pull/${number}/files/${path}`,
          pageFor: (number) => pageHost?.pageFor(number) ?? null,
          stackFor: (number) => pageHost?.stackFor(number) ?? null,
          onPageChange: (listener) => {
            pageChanges.add(listener);
            return () => pageChanges.delete(listener);
          },
          filterChanged() {},
        },
      },
      mb,
    );
    await settle();
    const connection = operationalHost.firstElementChild;
    const [connectionText] = connection.childNodes;
    const [spinner, message] = connectionText.childNodes;
    const pending = container.childNodes.find((node) =>
      node.classList?.contains("github-pulls-foot"),
    )?.firstElementChild;
    assert(connection.hidden && pending?.textContent === "", "the cold list has one shape");
    if (!selection) {
      mounted.setShown(true);
      assert(operationalHost.hidden, "restoring a cold tab does not resurrect another indicator");
    }
    // The status line is there before the list answers, holding its line, so the list and
    // the connection line under it never move when it fills (they dropped 24 px).
    const statusLine = container.childNodes.find((node) =>
      node.classList?.contains("github-pulls-status"),
    );
    assert(
      !statusLine.hidden && statusLine.textContent.length > 0,
      "the status line holds its line before the list answers",
    );
    assert(
      !container.contains(connection) && operationalHost.contains(connection),
      "operational state is outside the list and count metadata",
    );
    // The list lends the page beside it and itself as it mounts; its own part, while the list
    // loads, asks the server nothing.
    const lentWhileLoading = [...lent.keys()];
    const askedBeforeRefresh = answers.length;
    await lent.get("pulls")();
    const listPartWhileLoading =
      answers.length === askedBeforeRefresh ? "asks nothing" : "asks for a refresh";
    assert(
      lentWhileLoading.join() === "page,pulls" && listPartWhileLoading === "asks nothing",
      "the list lends its parts as it mounts, and its own asks nothing while the list loads",
    );
    const live = container.childNodes.filter((node) => node.getAttribute("aria-live") === "polite");
    assert(
      live.length === 1 && live[0].textContent === "" && pending.getAttribute("role") === "status",
      "one operational announcement",
    );
    const loading = pending.getAttribute("aria-label");
    const pane = new FakeElement("div");
    const beforeLanding = answers.length;
    const pullsPageModule = await import(
      pathToFileURL(path.join(path.dirname(panelPath), "pulls-page.js")).href
    );
    const landingHandle = pullsPageModule.mountPullsPage(pane, {}, mb);
    await settle();
    const landingMounted =
      pane.firstElementChild?.classList?.contains("github-pulls-page") === true;
    assert(
      landingMounted && answers.length === beforeLanding,
      "the /pulls page shares the Pulls tab session with no independent list read",
    );
    landingHandle.dispose();
    const filters = container.childNodes.find((node) =>
      node.classList?.contains("github-pulls-filters"),
    );
    const filterChips = [...filters.querySelectorAll("button")].filter(
      (node) => node.dataset.chipValue !== undefined,
    );
    assert(filterChips.length === 3, "all filter chips have a tally");
    for (const chip of filterChips) {
      const tally = chip.childNodes.at(-1);
      assert(tally.classList.contains("tally-pending"), "unknown tally uses the shared pulse");
      assert(tally.textContent === "", "unknown count is never zero");
      assert(
        chip.getAttribute("aria-label").endsWith("count pending"),
        "unknown count is announced",
      );
    }
    filterChips.at(-1).focus();
    await answer(first);
    assert(
      spinner.hidden && !container.childNodes.includes(connection),
      "the connection line leaves after a successful load",
    );
    assert(document.activeElement === filterChips.at(-1), "tallies leave the focused chip mounted");
    const filterTallies = filterChips.map((chip) => chip.textContent);
    assert(
      filterTallies.join("|") === "Open 100|Closed 2|All 102",
      "each filter uses its provider total from the first envelope",
    );
    assert(
      filterChips[1].getAttribute("aria-label") === "Closed, 2 pull requests",
      "tally is named",
    );
    const list = container.childNodes.find((node) => node.localName === "ul");
    const [hostile, shown] = list.childNodes;
    // A pull request is one zone, its item's first child (mb-1z7j): the row, the link and the
    // tree's item, which owns its files, whose run ends with the author, and whose last line is
    // their toggle, its lines and the chevron after them, and the age at the row's end (mb-pw8t,
    // mb-rb3n).
    const row = (item) => item.firstElementChild.firstElementChild;
    /** The first element under *node*, at any depth, with the class *name*. */
    const deep = (node, name) => {
      for (const part of node.childNodes ?? []) {
        if (part.classList?.contains(name)) {
          return part;
        }
        const found = deep(part, name);
        if (found !== undefined) {
          return found;
        }
      }
      return undefined;
    };
    const change = (item) => deep(row(item), "github-pulls-change");
    const fileWindow = () => answers.findIndex((request) => request.route.includes("/pull-files?"));
    // The row says whether its files are open: its change line is hidden from assistive
    // technology, and only turns its chevron (mb-1z7j).
    const previewDisclosure = row(shown).getAttribute("aria-expanded");
    if (!selection) {
      assert(previewDisclosure === "false", "a PR preview stays collapsed");
      assert(fileWindow() === -1, "a PR preview reads no changed-file metadata");
      // Right on a row opens its files, as on a folder's (mb-1z7j).
      mounted.expand();
      await settle();
      assert(
        document.activeElement !== change(shown),
        "Right on a row leaves the focus off its toggle, which is no stop",
      );
      const group = shown.childNodes.find((node) => node.classList?.contains("github-pull-files"));
      const [progress] = group.firstElementChild.childNodes;
      assert(!progress.hidden && progress.firstElementChild.classList.contains("spinner"));
    }
    const fileRead = fileWindow();
    assert(fileRead >= 0, "expansion reads the file list");
    const filesRead = answers[fileRead].route;
    await answer({ status: 200, etag: null, body: filesRecorded.comparison }, fileRead);
    assert(!answers.some((request) => request.route.includes("/pull-files-refresh")));
    if (selection) {
      if (answers[0]?.route.includes("/pulls?")) {
        await answer(recorded.more_window);
      }
      const vm = require("node:vm");
      const runtime = {
        Object,
        Array,
        String,
        Error,
        TypeError,
        URIError,
        atob,
        btoa,
        TextDecoder,
        TextEncoder,
        Uint8Array,
        URLSearchParams,
      };
      runtime.window = runtime;
      for (const name of ["navigation.js", "pull-route.js", "refresh-plan.js"]) {
        vm.runInNewContext(
          fs.readFileSync(path.join(repoRoot, "src/metabrowser/static", name), "utf8"),
          runtime,
        );
      }
      const routes = runtime.MetabrowserPullRoute;
      const handles = new Map();
      const other = Number(row(hostile).dataset.number);
      let pathname = `/pull/${current}/files/src/app.txt`;
      let claim = 0;
      let releaseNext;
      let delayNext = false;
      function makePage(route) {
        let path = route.file ?? "src/app.txt";
        const listeners = [];
        const handle = {
          callbacks: listeners,
          onCurrentFile(listener) {
            listeners.push(listener);
            listener(path === null ? null : { path });
            return () => {};
          },
          emit(next) {
            path = next;
            for (const listener of listeners) {
              listener(path === null ? null : { path });
            }
          },
          // What the navigation's Refresh reads and runs of the page beside the list, as the
          // page's part (static/refresh-plan.js).
          refreshes: 0,
          offered: true,
          canRefresh: () => handle.offered,
          refresh() {
            handle.refreshes += 1;
          },
          fileForPath: (path) => ({ kind: "file", path }),
          scrollToFile: (path) => ({ kind: "file", path }),
          // A jump may report later; its explicit address must win while unavailable.
          showFile() {},
          setTab() {},
          land() {},
          flush() {},
          dispose() {},
        };
        handles.set(route.stack ? `stack:${route.number}` : route.number, handle);
        return handle;
      }
      function address(href) {
        pathname = href;
        const route = routes.parsePull(href);
        mounted.setCurrent(route?.number ?? null, route?.file || null, {
          stack: routes.parseStack(href)?.number ?? null,
        });
      }
      pageHost = routes.createPullPageHost({
        claim: () => ++claim,
        isCurrent: (ticket) => ticket === claim,
        pathname: () => pathname,
        pushHref: address,
        replaceHref: address,
        mount(_claim, route) {
          return delayNext && route.number === other
            ? new Promise((resolve) => {
                releaseNext = () => resolve(makePage(route));
              })
            : Promise.resolve(makePage(route));
        },
        mountList: async () => null,
      });
      const off = routes.onPageChange(() => {
        for (const listener of pageChanges) {
          listener();
        }
      });
      await pageHost.open({ number: current, tab: "files", file: "src/app.txt" });
      await settle();
      const walk = (node) => [node, ...node.childNodes.flatMap(walk)];
      const files = (number) =>
        walk(container).filter(
          (node) =>
            node.classList?.contains("github-pull-file-row") &&
            node.closest(".github-pull-files")?.getAttribute("id") ===
              `github-pull-files-${number}`,
        );
      const selected = (number) =>
        files(number)
          .filter((node) => node.getAttribute("aria-selected") === "true")
          .map((node) => node.getAttribute("href"));
      assert(selected(current).length === 1, "initial page observation selects its actual file");
      list.listeners.get("focusin")({ target: row(shown) });
      // Right on the row, whose files the address opened: into its files, as on a folder's.
      mounted.expand();
      const oldAnchor = walk(container).find(
        (node) =>
          node.getAttribute?.("tabindex") === "0" &&
          node.closest?.(".github-pull-files")?.getAttribute("id") ===
            `github-pull-files-${current}`,
      );
      assert(oldAnchor !== undefined, "positive control: reader has a roving anchor");
      const observations = { initial: selected(current) };
      mounted.setCurrent(current, null);
      observations.repeat = selected(current);
      handles.get(current).emit("src/app.txt");
      assert(
        selected(current).length === 1,
        "positive control: restore old active file before leaving",
      );
      delayNext = true;
      const opening = pageHost.open({
        number: other,
        tab: "files",
        file: "src/app.txt",
        reader: { fetchAfterMs: 0, initial: null },
      });
      await settle();
      observations.leaving = selected(current);
      assert(
        row(shown).getAttribute("aria-expanded") === "true",
        "reader-expanded old tree remains open",
      );
      assert(oldAnchor.getAttribute("tabindex") === "0", "leaving keeps the old roving anchor");
      handles.get(current).emit("docs/new.md");
      observations.ignoredOld = selected(current);
      releaseNext();
      await opening;
      await settle();
      const fileRequest = answers.findIndex((request) =>
        request.route.includes(`/pull-files?number=${other}`),
      );
      if (fileRequest !== -1) {
        const [request] = answers.splice(fileRequest, 1);
        request.resolve({
          status: 200,
          headers: { get: () => null },
          json: async () => ({ ...filesRecorded.comparison, number: other }),
        });
        await settle();
      }
      observations.arriving = selected(other);
      mounted.setCurrent(other, null);
      const rebound = handles.get(other);
      const staleSameHandle = rebound.callbacks.at(-1);
      // Rebinding the same handle creates a new subscription owner, not just the same PR.
      mounted.setCurrent(other, null);
      observations.sameHandle = selected(other);
      await pageHost.open({ number: other, tab: "files", file: "docs/new.md" });
      staleSameHandle({ path: "src/app.txt" });
      observations.explicit = selected(other);
      rebound.emit(null);
      observations.unavailable = selected(other);
      rebound.emit("docs/new.md");
      observations.reported = selected(other);
      delayNext = false;
      pathname = `/pull/${current}/files/src/app.txt`;
      const back = pageHost.onHistory(pathname, false);
      address(pathname);
      await settle();
      observations.history = selected(current);
      handles.get(other).emit("src/app.txt");
      observations.lateAfterHistory = selected(other);
      // The one Refresh (mb-ablv): the plan runs the page beside the list, the page the list's
      // current row names, through the page's own refresh, and the list through its catalog
      // job, each as a part of its own; a part whose refresh is already on its way asks again
      // for nothing.
      const beside = handles.get(current);
      const listRefreshes = () =>
        answers.filter((request) => request.route === "/api/plugin/github/pulls-refresh").length;
      const listBefore = listRefreshes();
      await lent.get("page")();
      void lent.get("pulls")();
      await settle();
      assert(
        beside.refreshes === 1 && listRefreshes() === listBefore + 1,
        "the page's part refreshes the page beside the list, and the list's part the list",
      );
      await lent.get("page")();
      void lent.get("pulls")();
      await settle();
      assert(
        beside.refreshes === 2 && listRefreshes() === listBefore + 1,
        "a press while the list's refresh is on its way refreshes the page alone",
      );
      beside.offered = false;
      await lent.get("page")();
      assert(beside.refreshes === 2, "a page with nothing to refresh is asked nothing");

      const stackNumber = 867;
      await pageHost.open({ number: stackNumber, tab: "changes", stack: true });
      const stack = handles.get(`stack:${stackNumber}`);
      assert(pageHost.stackFor(stackNumber) === stack, "the visible stack owns the page part");
      assert(pageHost.pageFor(stackNumber) === null, "a stack is not a pull request");
      const refreshPlan = runtime.MetabrowserRefreshPlan.createPlan({
        waiting() {},
        failed(_part, error) {
          throw error;
        },
        shown: (part) =>
          runtime.MetabrowserRefreshPlan.isShown(part, { front: "pulls", owner: "pull-request" }),
      });
      refreshPlan.provide("page", lent.get("page"));
      await refreshPlan.press();
      assert(stack.refreshes === 1, "the navigation's Refresh reaches the visible stack");
      assert(beside.refreshes === 2, "the previous pull request is no longer refreshed");
      mounted.dispose();
      assert(lent.size === 0, "a disposed list takes its parts back");
      handles.get(current).emit("docs/new.md");
      pageHost.dispose();
      off();
      assert(observations.repeat.length === 1, "same-page route retains current diff selection");
      assert(
        observations.leaving.length === 0 && observations.ignoredOld.length === 0,
        "inactive page selection clears and ignores a stale callback",
      );
      assert(
        observations.arriving.length === 1 && observations.sameHandle.length === 1,
        "new and repeated active page observations select their file",
      );
      assert(
        observations.explicit[0]?.endsWith("/docs/new.md") &&
          observations.unavailable[0]?.endsWith("/docs/new.md"),
        "explicit file survives an unavailable jump report",
      );
      assert(
        observations.history.length === 1 && observations.lateAfterHistory.length === 0,
        "Back restores old page selection without a late new-page callback",
      );
      return {
        observations,
        back: back.action,
        readerExpansionRetained: true,
        rovingAnchorRetained: true,
        disposed: container.childNodes.length,
      };
    }

    /** @param {any} parent @param {string} name */
    const child = (parent, name) =>
      parent.childNodes.find((node) => node.classList?.contains(name));
    // The row's run holds the title, a stack member's place, the number, and the author; its
    // last line, the lines changed with the chevron after them, and the age at its end
    // (mb-rb3n). A row names no branches; the pull request's page does.
    const heading = child(row(hostile), "github-pulls-heading");
    const copy = child(heading, "github-pull-row-copy");
    const tail = child(row(hostile), "github-pulls-tail");
    const end = child(tail, "github-pull-row-end");
    const numberLabel = child(end, "github-pulls-number");
    const by = child(copy, "github-pulls-by");
    // The stylesheet lays the run out as one flow (mb-85op, mb-pw8t, mb-rb3n): the state icon,
    // then the title, the place, the number, and the author, a dot before each part after the
    // title, every line of it in the text column; then the last line, the toggle and the age.
    // tests/dom/github-pulls-row-lines-chrome.mjs lays these rows out in Chrome.
    const classesOf = (node) =>
      node.childNodes
        .filter((child) => typeof child.className === "string")
        .map(
          (child) =>
            child.className.split(" ").find((name) => name.startsWith("github-pull")) ??
            child.className,
        );
    assert(
      JSON.stringify(classesOf(row(hostile))) ===
        JSON.stringify(["github-pulls-heading", "github-pulls-tail", "sr-only"]),
      `the row's link is its run, its last line, and its number, author, and age in words: ${classesOf(row(hostile))}`,
    );
    assert(
      JSON.stringify(classesOf(heading)) ===
        JSON.stringify([
          "github-pull-state-icon",
          "github-pull-readiness-said",
          "github-pull-row-copy",
        ]),
      JSON.stringify(classesOf(heading)),
    );
    assert(
      JSON.stringify(classesOf(copy)) ===
        JSON.stringify(["github-pulls-title", "github-pulls-place", "github-pulls-by"]),
      JSON.stringify(classesOf(copy)),
    );
    assert(
      JSON.stringify(classesOf(end)) ===
        JSON.stringify(["github-pull-stack-dot", "github-pulls-readiness", "github-pulls-number"]),
      JSON.stringify(classesOf(end)),
    );
    assert(
      JSON.stringify(classesOf(by)) ===
        JSON.stringify(["github-pull-stack-dot", "github-pull-identity"]),
      "the author follows a bullet",
    );
    const identity = child(by, "github-pull-identity");
    const authorLabel = child(identity, "github-pulls-author");
    const firstAuthor = first.body.rows[0].actor?.login ?? first.body.rows[0].actor?.name;
    assert(authorLabel?.textContent === firstAuthor, "the identity preserves the login");
    assert(child(identity, "actor-avatar"), "the avatar follows the bullet");
    assert(by.getAttribute("aria-hidden") === "true", "the row supplies the author’s name");
    // The number holds its text alone, and the last line is the toggle, the lines, then the
    // chevron after them, then their words for a screen reader (mb-f0pz, mb-pw8t), then the
    // readiness's column (mb-3n21), and the age at the row's end, hidden, since the link's
    // name says it (mb-rb3n).
    const toggle = child(tail, "github-pulls-change");
    const tailAge = child(tail, "github-pulls-age");
    assert(
      classesOf(numberLabel).length === 0 &&
        JSON.stringify(classesOf(tail)) ===
          JSON.stringify(["github-pulls-change", "github-pulls-age", "github-pull-row-end"]) &&
        tailAge.getAttribute("aria-hidden") === "true" &&
        JSON.stringify(classesOf(toggle)) ===
          JSON.stringify([
            "github-pulls-change-line",
            "github-pulls-toggle",
            "github-pulls-change-words",
          ]),
      `the number is its text, and the toggle is the lines, the chevron, and their words: ${classesOf(toggle)}`,
    );
    assert(
      JSON.stringify(classesOf(hostile).slice(0, 1)) === JSON.stringify(["github-pulls-entry"]) &&
        JSON.stringify(classesOf(hostile.firstElementChild)) ===
          JSON.stringify(["github-pulls-row"]) &&
        JSON.stringify(classesOf(change(hostile))) ===
          JSON.stringify([
            "github-pulls-change-line",
            "github-pulls-toggle",
            "github-pulls-change-words",
          ]),
      "one zone, the link: its run ends with the author, and its last line is the toggle, the lines, the chevron after them, and their words, which describe the row, and the age",
    );
    assert(
      child(copy, "github-pulls-place").hidden &&
        child(copy, "github-pulls-place").textContent === "",
      "the place, after the title, is empty and hidden while no stack holds the row",
    );
    assert(
      numberLabel.firstChild.textContent === `#${first.body.rows[0].number}` &&
        by.textContent.includes(firstAuthor),
      "the summary line shows the number and the heading holds the author identity",
    );
    assert(
      !heading.textContent.includes("→") && !tail.textContent.includes("→"),
      "the row names no merge",
    );
    assert(
      child(row(hostile), "sr-only").textContent.startsWith(
        `${firstAuthor} · #${first.body.rows[0].number}`,
      ),
      "the link says the number, the author, and the age, which its run shows hidden",
    );
    const status = container.childNodes.find((node) =>
      node.classList?.contains("github-pulls-status"),
    );
    const total = status.firstElementChild;
    // The shared metadata line and tally painter keep both counts bold, the words
    // regular, and the separator muted.
    const [lead, scope] = total.childNodes;
    const [allCount, noun] = lead.childNodes;
    const [dot, pause, openCount, state] = scope.childNodes;
    assert(
      status.classList.contains("nav-metadata") &&
        allCount.classList.contains("summary-number") &&
        allCount.textContent === "102" &&
        openCount.classList.contains("summary-number") &&
        openCount.textContent === String(first.body.filter_totals.open),
      "the repository and open totals are both bold",
    );
    assert(
      noun.nodeName === "#text" &&
        noun.textContent === " pull requests" &&
        dot.classList.contains("summary-punctuation") &&
        dot.getAttribute("aria-hidden") === "true" &&
        pause.classList.contains("visually-hidden") &&
        pause.textContent === "," &&
        state.nodeName === "#text" &&
        state.textContent === " open",
      "the shared painter keeps plain words and a muted separator with a spoken pause",
    );
    const story = {
      "loading status": loading,
      "lent to the one Refresh": lentWhileLoading,
      "the list's part while the list loads": listPartWhileLoading,
      landing: landingMounted ? "shared github-pulls-page" : "missing",
      "filter tallies": filterTallies,
      "both counts are bold": [...lead.childNodes, ...scope.childNodes].map((node) => ({
        node: node.nodeName,
        text: node.textContent,
      })),
      "the list": described(list),
      "a row": [described(hostile), described(row(hostile))],
      "the row whose page is shown": described(row(shown)),
      "its parts": row(shown).childNodes.map(described),
      // The title is the row's first text, after the state icon and a stack member's place
      // (mb-vkhd). This reads the text, not the accessible name, which gives the state icon's
      // label first and then the title.
      "its text leads with its title": row(shown)
        .textContent.trim()
        .startsWith(
          child(
            child(child(row(shown), "github-pulls-heading"), "github-pull-row-copy"),
            "github-pulls-title",
          ).textContent,
        ),
      "a PR preview leaves its files expanded": previewDisclosure === "true",
      "Right on its row opens its cached changed files": filesRead,
      "they hang under its item as a group": shown.childNodes.map(described),
      "its row owns them, and its toggle, hidden, only turns its chevron": [
        described(row(shown)),
        described(change(shown)),
      ],
      "a title written as markup is one text node": child(
        copy,
        "github-pulls-title",
      ).childNodes.map((node) => ({ node: node.nodeName, data: node.data })),
      "rows built for the first window": built,
    };
    // The end of the list comes into view: the next window is appended, and only its rows are
    // built, aged, and keyed, and none of the hundred already painted.
    built = 0;
    aged = 0;
    const stringify = JSON.stringify;
    JSON.stringify = (value, ...rest) => {
      if (value !== null && typeof value === "object" && "href" in value && "number" in value) {
        keyed += 1;
      }
      return stringify(value, ...rest);
    };
    try {
      // Initial cache filling already requested this second window.
      await settle();
      await answer(recorded.more_window);
    } finally {
      JSON.stringify = stringify;
    }
    story["a cached window of 2 auto-fills the budget: rows built, aged, keyed"] = [
      built,
      aged,
      keyed,
    ];
    story["rows held"] = list.childNodes.length;
    // Two hours on, the list unchanged: a poll's answer moves the freshness, and with it each
    // row's age, in place.
    const age = () => deep(row(shown), "github-pulls-age").textContent;
    story["an age, before"] = age();
    built = 0;
    now += 2 * 60 * 60 * 1000;
    const poll = [...timers.entries()].find(([, timer]) => timer.delayMs === SLOW_POLL_MS);
    timers.delete(poll[0]);
    poll[1].callback();
    await settle();
    answers.shift().resolve({ status: 304, headers: { get: () => null }, json: async () => null });
    await settle();
    story["an age, two hours on"] = age();
    story["rows built to tell it"] = built;
    const due = [...timers.entries()].find(([, timer]) => timer.delayMs === SLOW_POLL_MS);
    timers.delete(due[0]);
    due[1].callback();
    await settle();
    const outage = {
      ...first.body,
      last_refresh: {
        ...recorded["failed network_error"].body.last_refresh,
        at: new Date(now - 61_000).toISOString(),
      },
    };
    await answer({ status: 200, etag: null, body: outage });
    assert(answers[0].init.method === "POST", "watch starts a passive retry");
    const retryMessage = "Could not reach GitHub. Showing the pull requests last loaded.";
    const assertRetry = () => {
      assert(message.textContent === retryMessage, "the outage text stays visible");
      assert(live[0].textContent === "", "only the shared status announces the outage");
      assert(!connectionText.classList.contains("mb-delayed-loading"), "nothing waits to appear");
      assert(spinner.hidden, "no spinner over the cached rows");
      assert(
        message.classList.contains("mb-refreshing") &&
          message.classList.contains("mb-refreshing-muted") &&
          connectionText.getAttribute("aria-busy") === "true" &&
          connection.getAttribute("aria-busy") === null,
        "the outage breathes, muted, and its text, not the row's Refresh, is busy",
      );
    };
    assertRetry();
    // The list's part asks nothing while the passive retry runs: the retry is already the ask.
    const askedDuringRetry = answers.length;
    await lent.get("pulls")();
    assert(answers.length === askedDuringRetry, "the list's refresh waits for the retry");
    await answer({
      status: 202,
      etag: null,
      body: { pulls: { ...outage, refreshing: true, rows: [] } },
    });
    assertRetry();
    story["a passive retry over cached rows breathes the announced outage, with no spinner"] =
      retryMessage;
    assert(browserFailures.length === 0, "semantic failures belong to the backend job event");
    if (visibility) {
      window.requestAnimationFrame = () => 1;
      window.cancelAnimationFrame = () => {};
      mounted.setShown(false);
      assert(operationalHost.hidden, "a hidden Pulls tab releases the operational surface");
      mounted.setShown(true);
      await settle();
      const returnedReadAt = answers.findIndex(
        (pending) =>
          pending.route.split("?")[0] === "/api/plugin/github/pulls" &&
          !pending.init.signal?.aborted,
      );
      assert(returnedReadAt >= 0, "returning to Pulls revalidates the cached list");
      const [returnedRead] = answers.splice(returnedReadAt, 1);
      returnedRead.resolve({ status: 304, headers: { get: () => null }, json: async () => null });
      await settle();
      assert(
        !operationalHost.hidden && !connection.hidden && message.textContent === retryMessage,
        "returning to an unchanged cached outage restores its operational status",
      );
      const returned = message.textContent;
      mounted.dispose();
      mounted.setShown(true);
      assert(operationalHost.hidden, "a disposed panel cannot restore an operational status");
      return { hiddenWhileAway: true, returned, unchangedRead: 304, disposed: true };
    }
    const beforeRecovery = list.childNodes.length;
    const nextRead = [...timers.entries()].find(([, timer]) => timer.delayMs === FAST_POLL_MS);
    assert(nextRead !== undefined, "a retrying list keeps its poll");
    timers.delete(nextRead[0]);
    nextRead[1].callback();
    await settle();
    await answer({ status: 200, etag: null, body: { invalid: "<private response>" } });
    assert(
      browserFailures.length === 1 && browserFailures[0].subject === lastResponse,
      "an invalid successful response retains the original response for correlation",
    );
    assert(
      JSON.stringify(browserFailures[0].detail) ===
        JSON.stringify({
          action: "refresh",
          scope: "github.pulls",
          code: "invalid_response",
        }),
      "browser diagnostics contain only typed operation metadata",
    );
    const settledRead = [...timers.entries()].find(([, timer]) => timer.delayMs === SLOW_POLL_MS);
    assert(settledRead !== undefined, "a failed read keeps polling the active operation");
    timers.delete(settledRead[0]);
    settledRead[1].callback();
    await settle();
    await answer({
      status: 200,
      etag: null,
      body: {
        ...outage,
        refreshing: false,
        last_refresh: { ...outage.last_refresh, at: new Date(now).toISOString() },
      },
    });
    const retry = connection.childNodes[1];
    retry.focus();
    const requestsBeforeRetry = answers.length;
    retry.listeners.get("click")();
    await settle();
    assert(answers.length === requestsBeforeRetry + 1, "Retry starts exactly one operation");
    assert(
      retry.getAttribute("aria-disabled") === "true" && document.activeElement === retry,
      "retrying retains keyboard focus and prevents a second operation",
    );
    retry.listeners.get("click")();
    assert(answers.length === requestsBeforeRetry + 1, "a busy Retry is inert");
    await answer({
      status: 200,
      etag: null,
      body: { pulls: { ...first.body, truncated: true, rows: [] } },
    });
    assert(
      operationalHost.hidden &&
        document.activeElement !== retry &&
        list.contains(document.activeElement),
      "successful recovery clears status and restores focus to the retained list",
    );
    assert(list.childNodes.length === beforeRecovery, "a failed read and recovery keep held rows");
    const advisories = container.childNodes.filter((node) =>
      node.classList?.contains("github-pulls-advisory"),
    );
    assert(
      advisories.length === 1 &&
        advisories[0].classList.contains("notice") &&
        !operationalHost.contains(advisories[0]),
      "one content advisory stays with the list after the operation has recovered",
    );
    story["operational recovery"] = {
      heldRows: beforeRecovery,
      browserFailure: browserFailures[0].detail,
      retryKeptFocus: true,
      retryWasInert: true,
      focusReturnedToList: true,
      statusCleared: true,
      contentAdvisorySeparate: true,
    };
    // Reader-opened trees can all be expanded together. Closing them must apply the bound
    // immediately, without waiting for another tree to be created.
    const many = list.childNodes
      .filter((item) => Number(row(item).dataset.number) !== current)
      .slice(0, 12);
    // A press on a row's toggle toggles its files; a press elsewhere on the row opens it.
    const click = (item) =>
      list.listeners.get("click")({ target: change(item), preventDefault() {} });
    const retained = () =>
      list.childNodes.filter((item) =>
        item.childNodes.some(
          (child) => child instanceof FakeElement && child.classList.contains("github-pull-files"),
        ),
      ).length;
    for (const item of many) {
      click(item);
    }
    for (const item of many.slice(0, -1)) {
      click(item);
    }
    const whileExpanded = retained();
    assert(
      whileExpanded === panel.MAX_HELD_TREES + 2,
      "expanded and current trees must survive trimming",
    );
    click(many.at(-1));
    const afterClosingAll = retained();
    assert(afterClosingAll === panel.MAX_HELD_TREES + 1, "closed trees must be bounded on close");
    assert(
      row(many[0]).getAttribute("aria-owns") === null,
      "the longest-closed tree must go first",
    );
    assert(row(shown).getAttribute("aria-owns") !== null, "the shown page's tree must remain");
    assert(
      row(many.at(-1)).getAttribute("aria-owns") !== null,
      "the most recently closed tree must remain",
    );
    story["closing twelve expanded trees enforces retention immediately"] = {
      whileExpanded,
      afterClosingAll,
    };
    mounted.dispose();
    story["disposed: what is left in the tab"] = container.childNodes.length;
    // With the host's toolbar, the filters are the tab's toolbar in the navigation's slot,
    // and the list starts with its status line; a disposed list leaves the slot.
    const slot = new FakeElement("div");
    const slotted = new FakeElement("div");
    const inSlot = panel.mountPullsPanel(
      slotted,
      {
        kind: "pull-request-list",
        pullsNav: {
          filter: "all",
          current: null,
          shown: true,
          refreshAhead: false,
          toolbar: slot,
          scrollRoot: null,
          open() {},
          file: null,
          fileHref: () => null,
          pageFor: () => null,
          onPageChange: () => () => {},
          filterChanged() {},
        },
      },
      mb,
    );
    await settle();
    assert(
      slot.childNodes.length === 1 && slot.childNodes[0].classList.contains("github-pulls-filters"),
      "the filters fill the host's toolbar",
    );
    assert(
      slotted.childNodes[0].classList.contains("github-pulls-status") &&
        !slotted.childNodes.some((node) => node.classList?.contains("github-pulls-filters")),
      "the list under the toolbar starts with its status line",
    );
    inSlot.dispose();
    assert(slot.childNodes.length === 0, "a disposed list leaves the toolbar");
    // With the band under the toolbar too, as the shell draws it (server.py), the count
    // is the band's, outside the scroller that holds the list, so its rule
    // runs the pane's width and they stay in view while the list scrolls (mb-vgx3); a
    // disposed list leaves the band as it leaves the slot.
    const bandSlot = new FakeElement("div");
    const band = new FakeElement("div");
    const banded = new FakeElement("div");
    const inBand = panel.mountPullsPanel(
      banded,
      {
        kind: "pull-request-list",
        pullsNav: {
          filter: "all",
          current: null,
          shown: true,
          refreshAhead: false,
          toolbar: bandSlot,
          metadata: band,
          scrollRoot: null,
          open() {},
          file: null,
          fileHref: () => null,
          pageFor: () => null,
          onPageChange: () => () => {},
          filterChanged() {},
        },
      },
      mb,
    );
    await settle();
    const firstClass = (node) => node.className.split(" ")[0];
    story["with the host's toolbar and band: what each holds"] = {
      toolbar: bandSlot.childNodes.map(firstClass),
      band: band.childNodes.map(firstClass),
      tab: banded.childNodes.slice(0, 2).map(firstClass),
    };
    assert(
      band.childNodes.length === 1 && band.childNodes[0].classList.contains("github-pulls-status"),
      "the count band contains no operational message",
    );
    assert(
      !banded.childNodes.some((node) => node.classList?.contains("nav-metadata")),
      "the list's container holds no metadata line",
    );
    inBand.dispose();
    story["with the host's toolbar and band: what each holds once disposed"] = {
      toolbar: bandSlot.childNodes.length,
      band: band.childNodes.length,
      tab: banded.childNodes.length,
    };
    assert(band.childNodes.length === 0, "a disposed list leaves the band");
    return story;
  } finally {
    Date.now = realNow;
    for (const [name, descriptor] of Object.entries(saved)) {
      if (descriptor === undefined) {
        delete globalThis[name];
      } else {
        Object.defineProperty(globalThis, name, descriptor);
      }
    }
  }
}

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
