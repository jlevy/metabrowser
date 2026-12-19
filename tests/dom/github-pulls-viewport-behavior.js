const { withOperationalRequests } = require("./operational-requests-fixture.js");
// Production mount with deterministic geometry; viewport growth must fill the newly visible area.
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const root = require("node:path").resolve(__dirname, "../..");
const { FakeNode, FakeElement } = require(`${root}/tests/dom/pulls-test-dom.js`);
const details = require("../fixtures/github-pull-page-responses.json");
const source = "https://github.com/octo/demo";
const observedAt = "2026-11-03T00:00:00Z";
const retitled = "Follow up on octo/demo#7";
const absent = { ...details.absent.body, number: 500, source };
const prepared = {
  ...absent,
  core_preview: {
    source,
    number: 500,
    reader: "gh:reader",
    observed_at: observedAt,
    revision: "a".repeat(64),
    comparison_state: "not_started",
    pull: {
      ...details.current.body.record.pull,
      number: 500,
      body: "Prepared visible description",
    },
  },
};
const controls = [],
  fileReads = [],
  detailReads = [],
  opened = [];
let readyCore = false,
  holdAdmission = false,
  refuseAdmission = null,
  finishAdmission;
const windowEvents = new Map();
let catalogTop = 500;
let rowRevision = 0;
let editedTitle = retitled;
let editedAt = "2026-11-03T00:01:00Z";
const created = new Map();
const answer = (body, status = 200) => ({
  status,
  headers: { get: () => null },
  json: async () => body,
});
const settle = async () => {
  for (let i = 0; i < 20; i++) {
    await new Promise(setImmediate);
  }
};
const perfEntries = [];
const perf = {
  measure(label, work) {
    const value = work();
    perfEntries.push(label);
    return value;
  },
  async measureAsync(label, work) {
    const value = await work();
    perfEntries.push(label);
    return value;
  },
};
// A closed row's height, the panel's `ROW_ESTIMATE_PX` once its module is read: a run of three
// lines and its last line, the height an unmeasured row is placed at.
let rowHeight = 0;
// About two and a half rows of 80.5 px, so three rows touch the view, as at the panel's scale.
const VIEW_HEIGHT = 200;
let viewHeight = VIEW_HEIGHT;
const body = new FakeElement("body"),
  scroll = new FakeElement("div"),
  container = new FakeElement("div");
body.append(scroll);
scroll.append(container);
scroll.scrollTop = 0;
// Both the list and its expanded trees subscribe to the same native scroll event.
const listen = scroll.addEventListener.bind(scroll);
scroll.addEventListener = (type, listener) => {
  const previous = scroll.listeners.get(type);
  listen(
    type,
    previous === undefined
      ? listener
      : (...args) => {
          previous(...args);
          listener(...args);
        },
  );
};
function height(node) {
  if (node.classList?.contains("github-pulls-spacer")) {
    return Number.parseFloat(node.style.height) || 0;
  }
  // A closed row (`ROW_ESTIMATE_PX`).
  if (node.classList?.contains("github-pulls-item")) {
    return rowHeight;
  }
  if (node.classList?.contains("github-pulls-list")) {
    return node.childNodes.reduce((n, c) => n + height(c), 0);
  }
  return 0;
}
FakeElement.prototype.getBoundingClientRect = function () {
  // A pull request's zone, its link, is its item's top (`.github-pulls-entry`, mb-1z7j,
  // mb-pw8t): the run and its last line.
  if (
    this.classList.contains("github-pulls-entry") ||
    this.classList.contains("github-pulls-row")
  ) {
    const { top, left, right, width } = this.parentNode.getBoundingClientRect();
    return { top, bottom: top + rowHeight, height: rowHeight, left, right, width };
  }
  let h = height(this),
    top = 0;
  if (this === scroll) {
    h = viewHeight;
  } else if (this.classList.contains("github-pulls-list")) {
    top = -scroll.scrollTop;
  } else if (this.parentNode?.classList?.contains("github-pulls-list")) {
    top = -scroll.scrollTop;
    for (const sibling of this.parentNode.childNodes) {
      if (sibling === this) {
        break;
      }
      top += height(sibling);
    }
  }
  return { top, bottom: top + h, height: h, left: 0, right: 800, width: 800 };
};
/** A list item's pull request row: the link, first in its zone (mb-1z7j). */
const rowOfItem = (item) => item?.firstElementChild.firstElementChild;
// A row's link holds its title's flow: the state icon, a stack member's place, and the title
// (pulls-panel.js, `buildRow`).
const headingOf = (row) => row.childNodes[0];
const titleIn = (row) =>
  headingOf(row)
    .childNodes.find((node) => node.classList?.contains("github-pull-row-copy"))
    .childNodes.find((node) => node.classList?.contains("github-pulls-title"));
const frames = new Map(),
  timers = new Map(),
  observers = [];
let serial = 0;
// Match Web Crypto on a trusted-network HTTP page: randomUUID is secure-context only.
Object.defineProperty(globalThis, "crypto", {
  value: {
    getRandomValues: require("node:crypto").webcrypto.getRandomValues.bind(
      require("node:crypto").webcrypto,
    ),
  },
});
Object.assign(globalThis, {
  document: {
    body,
    activeElement: body,
    visibilityState: "visible",
    addEventListener() {},
    createElement: (tag) => new FakeElement(tag),
    createDocumentFragment: () => new FakeNode("#fragment"),
    importNode: (node) => new FakeElement(node.localName),
  },
  window: {
    addEventListener(name, callback) {
      windowEvents.set(name, callback);
    },
    setTimeout(fn, delay) {
      const id = ++serial;
      timers.set(id, { fn, delay });
      return id;
    },
    clearTimeout: (id) => timers.delete(id),
    requestAnimationFrame(fn) {
      const id = ++serial;
      frames.set(id, fn);
      return id;
    },
    cancelAnimationFrame: (id) => frames.delete(id),
  },
  getComputedStyle: () => ({ getPropertyValue: () => "24px" }),
  HTMLElement: FakeElement,
  Element: FakeElement,
  DOMParser: class {
    parseFromString() {
      return { body: { firstElementChild: new FakeElement("svg") } };
    }
  },
  ResizeObserver: class {
    constructor(fn) {
      this.fn = fn;
      this.nodes = new Set();
      observers.push(this);
    }
    observe(node) {
      this.nodes.add(node);
    }
    unobserve(node) {
      this.nodes.delete(node);
    }
    disconnect() {
      this.nodes.clear();
    }
  },
  IntersectionObserver: class {
    takeRecords() {}
    observe() {}
    disconnect() {}
  },
  fetch: async (route, options) => {
    const url = new URL(route, "http://localhost");
    if (url.pathname === "/api/plugin/github/pull-cores-prepare") {
      const body = JSON.parse(options.body);
      controls.push(body);
      if (body.numbers.length === 0) {
        return answer({ preparation: "released" });
      }
      if (refuseAdmission !== null) {
        const preparation = refuseAdmission;
        refuseAdmission = null;
        return answer({
          preparation,
          ...(preparation === "ready" ? { ready_numbers: body.numbers, skipped_numbers: [] } : {}),
        });
      }
      if (holdAdmission) {
        holdAdmission = false;
        return new Promise((resolve) => {
          finishAdmission = (preparation = "started") =>
            resolve(answer({ preparation }, preparation === "started" ? 202 : 200));
        });
      }
      return answer({ preparation: "started" }, 202);
    }
    if (url.pathname === "/api/plugin/github/pull") {
      const number = Number(url.searchParams.get("number"));
      detailReads.push(number);
      return answer(readyCore && number === 500 ? prepared : { ...absent, number });
    }
    if (url.pathname.startsWith("/api/plugin/github/pull-files")) {
      fileReads.push(url.pathname);
      return answer({}, 500);
    }
    const q = url.searchParams,
      after = Number(q.get("after")),
      start = after ? catalogTop + 1 - after : 0,
      limit = Number(q.get("limit") ?? 100),
      count = Math.min(limit, catalogTop - start);
    return {
      status: 200,
      headers: { get: () => null },
      json: async () => ({
        state: "current",
        reason: null,
        source: "https://github.com/octo/demo",
        list: q.get("state") ?? "open",
        fetched_at: "2026-11-03T00:00:00Z",
        count_at: "2026-11-03T00:00:00Z",
        reader: "gh:reader",
        fresh_for_s: 60,
        refreshing: false,
        last_refresh: null,
        fetched: catalogTop,
        total: catalogTop,
        repository_total: catalogTop,
        catalog_fetched: catalogTop,
        generation: `epoch:${catalogTop + rowRevision}`,
        complete: true,
        truncated: false,
        limit,
        next_after: start + count < catalogTop ? catalogTop + 1 - start - count : null,
        rows: Array.from({ length: count }, (_, i) => {
          const number = catalogTop - start - i;
          const edited = number === 500 && catalogTop > 500;
          return {
            type: "pull-request",
            id: String(number),
            href: `/pull/${number}`,
            number,
            title: edited ? editedTitle : `PR ${number}`,
            state: edited ? "draft" : "open",
            actor: {
              name: "reader",
              login: "reader",
              avatar_url: null,
              is_bot: false,
              contributor_id: "gh:reader",
            },
            created_at: created.get(number) ?? observedAt,
            updated_at: edited ? editedAt : observedAt,
            closed_at: null,
            merged_at: null,
            base: { ref: "main", sha: null, repository: null },
            head: { ref: "branch", sha: null, repository: "octo/demo" },
            labels: [],
          };
        }),
      }),
    };
  },
});
async function paint() {
  for (let round = 0; round < 10 && frames.size; round++) {
    const ready = [...frames.values()];
    frames.clear();
    for (const fn of ready) {
      fn();
    }
    await settle();
  }
}
(async () => {
  const panel = await import(
    pathToFileURL(`${root}/src/metabrowser/builtin_plugins/github/pulls-panel.js`)
  ).then(withOperationalRequests);
  rowHeight = panel.ROW_ESTIMATE_PX;
  const refs = require("./sdk-ref-fixture.js").refHelpers(document);
  const handle = panel.mountPullsPanel(
    container,
    {
      kind: "pull-request-list",
      pullsNav: {
        filter: "open",
        current: null,
        shown: true,
        refreshAhead: false,
        scrollRoot: scroll,
        file: null,
        open(route) {
          opened.push(route);
        },
        fileHref: () => null,
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
      },
    },
    {
      perf,
      filterControls: { groupHtml: () => "", bind: () => () => {} },
      ...refs,
      ...require("./sdk-ref-fixture.js").agesFrom(document, () => ({
        label: "now",
        className: "",
      })),
      formatTimestamp: () => "",
    },
  );
  await settle();
  assert(perfEntries.includes("githubPulls:rowsReady"));
  assert.equal(controls.length, 0, "summary DOM commits before a preparation POST");
  async function sample() {
    await paint();
    const due = [...timers].find(([, timer]) => timer.delay === panel.PEEK_MS);
    assert.ok(due, "the quiet post-paint sample owns a timer");
    timers.delete(due[0]);
    due[1].fn();
    await settle();
  }
  await sample();
  assert.deepEqual(controls[0].numbers, [500, 499, 498], "overscan is outside the visible cohort");
  const list = container.childNodes.find((n) => n.classList?.contains("github-pulls-list"));
  const items = () => list.childNodes.filter((n) => n.classList?.contains("github-pulls-item"));
  for (const label of [
    "githubPulls:decode",
    "githubPulls:render",
    "githubPulls:window",
    "githubPulls:rowsReady",
    "githubPulls:catalogReady",
  ]) {
    assert(perfEntries.includes(label), `the existing profiler receives ${label}`);
  }
  const before = items().length;
  viewHeight = 3000;
  let observedRoot = 0;
  for (const observer of observers) {
    if (observer.nodes.has(scroll)) {
      observedRoot++;
      observer.fn([{ target: scroll, borderBoxSize: [{ blockSize: viewHeight }] }]);
    }
  }
  holdAdmission = true;
  await sample();
  const pending = controls.at(-1);
  assert.equal(pending.numbers.length, 8);
  assert.ok(finishAdmission);
  handle.setShown(false);
  assert.equal(controls.at(-1), pending, "release is ordered behind the admission");
  finishAdmission();
  await settle();
  assert.deepEqual(controls.at(-1), { ...pending, numbers: [] }, "hide releases its exact token");
  handle.setShown(true);
  await settle();
  await sample();
  assert.notEqual(controls.at(-1).window.id, pending.window.id);
  const after = items().length;
  const visibleGap = list.childNodes.find(
    (n) =>
      n.classList?.contains("github-pulls-spacer") && n.getBoundingClientRect().top < viewHeight,
  );
  const result = {
    case: "viewport-height-increase",
    before,
    after,
    observedRoot,
    gapStartsAt: visibleGap?.getBoundingClientRect().top ?? null,
    viewportHeight: viewHeight,
  };
  assert(
    !visibleGap,
    "resizing the viewport must not leave an unmounted spacer inside the visible area",
  );
  scroll.scrollTop = 10000;
  scroll.listeners.get("scroll")();
  await paint();
  const visible = items().find((item) => item.getBoundingClientRect().bottom > 0);
  const focused = rowOfItem(visible);
  focused.focus();
  scroll.scrollTop = 18000;
  scroll.listeners.get("scroll")();
  await paint();
  assert(list.contains(focused), "focused row remains mounted outside the viewport");
  assert.equal(document.activeElement, focused);
  await sample();
  assert(
    !controls.at(-1).numbers.includes(Number(focused.dataset.number)),
    "protected offscreen focus is outside the cohort",
  );
  assert(
    items().length < 160,
    "mounted DOM stays bounded after distant scrolling and protected focus",
  );
  assert.equal(focused.getAttribute("aria-setsize"), "500");
  assert(
    Number(focused.getAttribute("aria-posinset")) > 1,
    "ARIA position remains absolute in the catalog",
  );
  viewHeight = VIEW_HEIGHT;
  document.activeElement = body;
  scroll.scrollTop = 0;
  scroll.listeners.get("scroll")();
  await paint();
  const row = rowOfItem(items()[0]);
  list.listeners.get("focusin")({ target: row });
  await settle();
  assert.deepEqual(detailReads, [500]);
  readyCore = true;
  assert(handle.activateAnchor());
  await settle();
  assert.deepEqual(detailReads, [500, 500], "the absent peek cannot hide a prepared core on click");
  assert.equal(opened[0].reader.initial.body.core_preview.observed_at, observedAt);
  const page = await import(
    pathToFileURL(`${root}/src/metabrowser/builtin_plugins/github/pull-page.js`)
  ).then(withOperationalRequests);
  assert(page.isEnvelope(opened[0].reader.initial.body));
  const model = page.describePull(opened[0].reader.initial.body, {
    number: 500,
    tab: "",
    nowMs: Date.parse(observedAt) + 120_000,
  });
  assert.equal(model.canRefresh, true, "a prepared-only direct visit still offers Fetch");
  assert.equal(model.refreshing, false);
  assert.equal(model.freshness, null, "a cached description needs no routine header note");
  assert.equal(model.changesPending, false);

  const existingTimers = new Set(timers.keys());
  const retry = () =>
    [...timers].find(
      ([id, timer]) =>
        !existingTimers.has(id) &&
        [panel.CORE_BUSY_RETRY_MS, panel.CORE_BUSY_RETRY_MS * 2].includes(timer.delay),
    );
  const sampleAt = async (top) => {
    scroll.scrollTop = top;
    scroll.listeners.get("scroll")();
    await sample();
  };
  const previous = controls.at(-1);
  const beforeBusy = controls.length;
  refuseAdmission = "busy";
  await sample();
  const demand = controls.at(-1);
  assert.equal(controls.length, beforeBusy + 1, "busy scroll replacement keeps the old token");
  assert.notEqual(demand.window.id, previous.window.id);
  const delayed = retry();
  assert.ok(delayed, "a stable busy window gets one delayed retry");
  refuseAdmission = "busy";
  timers.delete(delayed[0]);
  delayed[1].fn();
  await settle();
  assert.equal(controls.length, beforeBusy + 2);
  assert.deepEqual(controls.at(-1), demand, "retry uses the exact original window");
  const afterSecondBusy = retry();
  assert.ok(afterSecondBusy, "a stable demand survives more than one busy response");
  assert.equal(afterSecondBusy[1].delay, panel.CORE_BUSY_RETRY_MS * 2);
  refuseAdmission = "ready";
  timers.delete(afterSecondBusy[0]);
  afterSecondBusy[1].fn();
  await settle();
  const prepareAttempts = controls.slice(beforeBusy).filter((body) => body.numbers.length > 0);
  assert.equal(prepareAttempts.length, 3);
  assert.deepEqual(
    prepareAttempts.at(-1),
    demand,
    "the eventual ready retry keeps its request token",
  );
  assert.deepEqual(
    controls.at(-1),
    { ...previous, numbers: [] },
    "a cache-only ready receipt releases the previous exact owner",
  );
  assert.equal(retry(), undefined, "settled coverage stops retrying");

  refuseAdmission = "not_owner";
  await sampleAt(600);
  const revokedRetry = retry();
  assert.ok(revokedRetry, "revoked ownership schedules a cache read before new admission");
  const afterRefusal = controls.length;
  refuseAdmission = "busy";
  await sampleAt(1000);
  assert.equal(timers.has(revokedRetry[0]), false, "a new viewport retires the revoked demand");
  assert.equal(controls.length, afterRefusal + 1, "only the replacement window asks for admission");
  assert.ok(retry());
  const oldRetry = retry();
  await sampleAt(1300);
  assert.equal(timers.has(oldRetry[0]), false, "a changed viewport cancels the previous retry");
  const currentOwner = controls.at(-1);

  holdAdmission = true;
  await sampleAt(1700);
  assert(handle.activateAnchor());
  finishAdmission("busy");
  await settle();
  assert.equal(retry(), undefined, "selection also disarms a busy reply still in flight");
  refuseAdmission = "busy";
  await sampleAt(2100);
  assert.ok(retry());
  handle.setShown(false);
  await settle();
  assert.equal(retry(), undefined, "hide cancels the queued retry");
  assert.deepEqual(
    controls.at(-1),
    { ...currentOwner, numbers: [] },
    "hide releases the old token",
  );
  // A real arrival paints once at the top. A retained row is patched in place,
  // and an offscreen arrival preserves the reader's position without flashing later.
  handle.setShown(true);
  await settle();
  const scrollTo = async (top) => {
    scroll.scrollTop = top;
    scroll.listeners.get("scroll")();
    await paint();
  };
  const rowFor = (number) =>
    rowOfItem(items().find((item) => item.dataset.number === String(number)));
  const publish = async () => {
    catalogTop += 1;
    created.set(catalogTop, new Date(Date.now() + catalogTop).toISOString());
    windowEvents.get("focus")();
    await settle();
    await paint();
  };
  await scrollTo(0);
  const retained = rowFor(500);
  retained.focus();
  await publish();
  assert.equal(scroll.scrollTop, 0, "a new leading PR stays visible when at the top");
  assert.equal(rowFor(500), retained);
  assert.equal(document.activeElement, retained);
  assert.equal(titleIn(retained).textContent, retitled);
  assert.equal(headingOf(retained).childNodes[0].dataset.state, "draft");
  const flash = "tree-item-flash-in";
  assert.equal(retained.classList.contains(flash), true, "retained visible data changes flash");
  refs.clearChangeHighlight(retained);
  const arriving = rowFor(501);
  assert.equal(arriving.classList.contains(flash), true, "uses Files' arrival flash");
  refs.clearChangeHighlight(arriving);
  assert.equal(arriving.classList.contains(flash), false);
  const refreshRows = async () => {
    rowRevision += 1;
    windowEvents.get("focus")();
    await settle();
    await paint();
  };
  await refreshRows();
  assert.equal(
    retained.classList.contains(flash),
    false,
    "a new generation with identical visible data is quiet",
  );
  editedAt = "2026-11-03T00:02:00Z";
  await refreshRows();
  assert.equal(retained.classList.contains(flash), false, "an age-only refresh is quiet");
  editedTitle += " again";
  await refreshRows();
  assert.equal(retained.classList.contains(flash), true, "a later real edit flashes again");
  assert.equal(rowFor(500), retained, "an update retains the selected link");
  assert.equal(document.activeElement, retained);
  assert.equal(scroll.scrollTop, 0);
  refs.clearChangeHighlight(retained);
  await scrollTo(10_000);
  const reading = items().find((item) => item.getBoundingClientRect().bottom > 0);
  const offset = reading.getBoundingClientRect().top;
  await publish();
  assert.equal(reading.getBoundingClientRect().top, offset, "the old reading place stays fixed");
  assert.equal(rowFor(502), undefined, "offscreen arrivals do not mount work");
  assert(items().length < 160, "the arrival keeps virtualized DOM bounded");
  await scrollTo(0);
  assert.equal(rowFor(502).classList.contains(flash), false, "scrolling back never replays it");
  assert.equal(rowFor(501).classList.contains(flash), false);
  assert.equal(document.activeElement, retained);
  await publish();
  const interrupted = rowFor(503);
  assert.equal(interrupted.classList.contains(flash), true);
  handle.setShown(false);
  assert.equal(interrupted.classList.contains(flash), false, "hiding ends an in-flight flash");
  handle.setShown(true);
  await settle();
  await paint();
  assert.equal(rowFor(503), interrupted);
  assert.equal(interrupted.classList.contains(flash), false, "reopening cannot restart the flash");
  const beforeArrows = opened.length;
  assert(handle.move(1));
  await settle();
  const preview = opened.at(-1);
  assert.equal(opened.length, beforeArrows + 1, "an arrow opens the normal PR preview");
  assert.equal(preview.tab, "");
  handle.setCurrent(preview.number);
  await settle();
  // The row's files open from its toggle, which an arrow and a route leave closed.
  const changeFor = (number) => {
    const found = (node) =>
      node.classList?.contains("github-pulls-change")
        ? node
        : (node.childNodes ?? []).reduce((hit, child) => hit ?? found(child), null);
    return found(rowOfItem(items().find((item) => item.dataset.number === String(number))));
  };
  assert.ok(changeFor(preview.number).classList.contains("collapsed"));
  assert.deepEqual(fileReads, [], "arrow and route selection read no changed-file metadata");

  // Which titles breathe ("Refreshing Content" in docs/design-system.md): those of the rows
  // whose cores GitHub is being read for, an admitted batch the panel still follows. A settled
  // receipt ends it, a replaced window moves it, and so does losing the network (A1 of review
  // A on #354: offline cancelled the retry but left the titles breathing). Titles are paint
  // only: no row is marked busy. A title drawn into a breathing window joins its beat.
  const titleOf = (item) => titleIn(rowOfItem(item));
  const breathingTitles = () =>
    items()
      .filter((item) => titleOf(item).classList.contains("mb-refreshing"))
      .map((item) => Number(item.dataset.number));
  const busyRows = () =>
    items().filter((item) => rowOfItem(item).getAttribute("aria-busy") !== null).length;
  const titleBreathing = {};
  // The stand-in has no Web Animations API; count the panel's calls to align the beat.
  let aligned = 0;
  list.getAnimations = () => {
    aligned += 1;
    return [];
  };
  refuseAdmission = null;
  await sampleAt(4000);
  const admitted = controls.at(-1).numbers;
  assert(admitted.length > 0, "the window asks for its cores");
  titleBreathing.admitted = { asked: admitted, breathing: breathingTitles(), busyRows: busyRows() };
  assert.deepEqual(breathingTitles(), admitted, "the admitted batch's titles breathe");
  assert.equal(busyRows(), 0, "a breathing row stays a usable link, not busy");
  assert(aligned > 0, "titles that start breathing are brought to one beat");
  const settling = retry();
  assert.ok(settling, "an admitted batch is polled until it settles");
  refuseAdmission = "ready";
  timers.delete(settling[0]);
  settling[1].fn();
  await settle();
  await paint();
  titleBreathing.settled = breathingTitles();
  assert.deepEqual(breathingTitles(), [], "a settled receipt stops them");
  await sampleAt(8000);
  const moved = controls.at(-1).numbers;
  titleBreathing.moved = { asked: moved, breathing: breathingTitles() };
  assert.deepEqual(breathingTitles(), moved, "a new window's batch breathes instead");
  assert(
    moved.every((number) => !admitted.includes(number)),
    "and none of the settled rows",
  );
  globalThis.window.navigator = { onLine: false };
  windowEvents.get("offline")();
  await settle();
  await paint();
  titleBreathing.offline = breathingTitles();
  assert.deepEqual(breathingTitles(), [], "offline, the panel reads nothing, so nothing breathes");
  for (let round = 0; round < 3; round += 1) {
    const due = [...timers.entries()].filter(
      ([, timer]) => timer.delay <= panel.CORE_BUSY_RETRY_MS * 2,
    );
    for (const [id, timer] of due) {
      timers.delete(id);
      timer.fn();
    }
    await settle();
    await paint();
  }
  assert.deepEqual(breathingTitles(), [], "and timers running on cannot restart it offline");
  globalThis.window.navigator = { onLine: true };
  windowEvents.get("online")();
  await settle();
  await paint();
  delete list.getAnimations;
  // The beat is the earliest breath's start; other animations and the beat itself are left be.
  const breaths = [
    { animationName: "mb-refreshing-text", startTime: 400 },
    { animationName: "mb-refreshing-text", startTime: 100 },
    { animationName: "tree-row-flash-in", startTime: 50 },
    { animationName: "mb-refreshing-text", startTime: null },
  ];
  page.alignRefreshing({ getAnimations: () => breaths });
  titleBreathing.beat = breaths.map((breath) => breath.startTime);
  assert.deepEqual(titleBreathing.beat, [100, 100, 50, 100], "one beat, the earliest");
  console.log(
    JSON.stringify({
      ...result,
      oneVisibleFlash: true,
      changedRowFlash: true,
      retainedReadingPlace: true,
      titleBreathing,
    }),
  );
  handle.dispose();
  assert.equal(frames.size, 0);
  assert.equal(timers.size, 0);
  assert(
    observers.every((observer) => observer.nodes.size === 0),
    "dispose releases row and viewport observers",
  );
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
