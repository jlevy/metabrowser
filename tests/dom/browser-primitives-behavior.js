const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const repoRoot = path.resolve(process.argv[2]);
const failures = [];
const listeners = new Map();
let timers = [];
let timerDelays = [];

function check(name, condition, detail = "failed") {
  if (!condition) {
    failures.push(`${name}: ${detail}`);
  }
}

class CustomEvent {
  constructor(type, options = {}) {
    this.type = type;
    this.detail = options.detail;
  }
}

const sandbox = {
  console,
  Map,
  Set,
  WeakMap,
  Promise,
  Object,
  Array,
  Math,
  Number,
  Intl,
  Error,
  TypeError,
  AbortController,
  CustomEvent,
  setTimeout(callback, delay) {
    timers.push(callback);
    timerDelays.push(delay);
    return timers.length;
  },
  clearTimeout() {},
  addEventListener(type, callback) {
    const group = listeners.get(type) || [];
    group.push(callback);
    listeners.set(type, group);
  },
  removeEventListener(type, callback) {
    listeners.set(
      type,
      (listeners.get(type) || []).filter((item) => item !== callback),
    );
  },
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

function dispatch(type, detail) {
  for (const listener of listeners.get(type) || []) {
    listener(new CustomEvent(type, { detail }));
  }
}

for (const name of [
  "request-error.js",
  "formatters.js",
  "inventory-scope.js",
  "contribution-registry.js",
  "resource-context.js",
  "view-state.js",
]) {
  const source = fs.readFileSync(path.join(repoRoot, "src/metabrowser/static", name), "utf8");
  vm.runInContext(source, sandbox, { filename: name });
}

(async () => {
  check(
    "bytes reach GB at the first count past megabytes",
    sandbox.MetabrowserFormatters.formatBytes(1024 ** 3 - 1) === "1024.0 MB" &&
      sandbox.MetabrowserFormatters.formatBytes(1024 ** 3) === "1.0 GB",
  );
  check("file singular", sandbox.MetabrowserFormatters.formatFileCount(1).endsWith(" file"));
  check(
    "byte emphasis uses the shared navigation boundary",
    sandbox.MetabrowserFormatters.sizeClass(1024 ** 2) === "" &&
      sandbox.MetabrowserFormatters.sizeClass(1024 ** 2 + 1) === "size-large",
  );
  check(
    "file-count emphasis uses the shared navigation boundary",
    sandbox.MetabrowserFormatters.countClass(999) === "" &&
      sandbox.MetabrowserFormatters.countClass(1000) === "count-large",
  );
  const now = 1900000000000;
  sandbox.Date = class extends Date {
    static now() {
      return now;
    }
  };
  const age = sandbox.MetabrowserFormatters.age;
  for (const [seconds, expected] of [
    [now / 1000 - 7200, "2h ago"],
    [now / 1000 + 7200, "in 2h"],
    [now / 1000 - 5, "just now"],
    [now / 1000 + 5, "just now"],
    [0, ""],
    [NaN, ""],
    [now / 1000 - 60, "1m ago"],
    [now / 1000 - 365 * 86400, "1y ago"],
  ]) {
    check(`relative age ${seconds}`, age(seconds, { style: "relative" }).label === expected);
  }
  check("compact age remains abbreviated", age(now / 1000 - 7200).label === "2h");
  check(
    "styles share freshness",
    age(now / 1000 - 7200).className === age(now / 1000 - 7200, { style: "relative" }).className,
  );
  // The one age builder: whatever a call site asks, the drawn age carries the primitive's
  // own class beside the call site's, and telling it again swaps that class alone. Telling
  // an age again is the SDK views' (plugin-sdk-views.js), run here on the same clock.
  const { ageLabel, ageLabelHtml } = sandbox.MetabrowserFormatters;
  const sdk = createSdkSandbox();
  sdk.Date = sandbox.Date;
  const element = () => {
    const attributes = new Map();
    let children = [];
    let text = "";
    const node = {
      get textContent() {
        return children.length > 0 ? children.map((child) => child.textContent).join("") : text;
      },
      set textContent(value) {
        children = [];
        text = String(value);
      },
      get children() {
        return children.filter((child) => child.nodeType === 1);
      },
      get firstElementChild() {
        return this.children[0] ?? null;
      },
      nodeType: 1,
      getAttribute: (name) => attributes.get(name) ?? null,
      setAttribute: (name, value) => attributes.set(name, String(value)),
      replaceChildren: (...next) => {
        children = next;
        text = "";
      },
    };
    return node;
  };
  const doc = {
    createElement: element,
    createTextNode: (value) => ({ nodeType: 3, textContent: String(value) }),
  };
  sdk.document = doc;
  const { retellAge } = sdk.metabrowser;
  const hourAgo = now / 1000 - 7200;
  const drawn = ageLabel(doc, hourAgo, { className: "row-age", tip: "exact" });
  check(
    "a drawn age carries the primitive's class after the call site's",
    drawn.getAttribute("class") === `row-age ${age(hourAgo).className}` &&
      drawn.textContent === age(hourAgo).label &&
      drawn.firstElementChild === null &&
      drawn.getAttribute("data-tip-text") === "exact",
    drawn.getAttribute("class"),
  );
  const told = retellAge(drawn, now / 1000 - 30 * 86400);
  check(
    "telling an age again swaps its class and keeps the call site's",
    told === age(now / 1000 - 30 * 86400).label &&
      drawn.getAttribute("class") === `row-age ${age(now / 1000 - 30 * 86400).className}`,
    drawn.getAttribute("class"),
  );
  retellAge(drawn, null);
  check(
    "an age with no time is empty and has no freshness class",
    drawn.textContent === "" && drawn.getAttribute("class") === "row-age",
    drawn.getAttribute("class"),
  );
  check(
    "the markup and the element agree",
    ageLabelHtml(hourAgo, { className: "row-age", tip: '<"x">' }) ===
      `<span class="row-age ${age(hourAgo).className}" data-tip-text="&lt;&quot;x&quot;&gt;">${age(hourAgo).label}</span>` &&
      ageLabelHtml(0, { className: "row-age" }) === "",
  );
  const relPast = ageLabel(doc, hourAgo, { className: "row-age", style: "relative" });
  check(
    "relative past age wraps only the duration in [data-age-value]",
    relPast.textContent === "2h ago" &&
      relPast.firstElementChild?.getAttribute("data-age-value") === "" &&
      relPast.firstElementChild?.textContent === "2h" &&
      ageLabelHtml(hourAgo, { className: "row-age", style: "relative" }) ===
        `<span class="row-age ${age(hourAgo).className}"><span data-age-value>2h</span> ago</span>`,
    relPast.textContent,
  );
  const relFuture = ageLabel(doc, now / 1000 + 7200, { className: "row-age", style: "relative" });
  check(
    "relative future age wraps only the duration in [data-age-value]",
    relFuture.textContent === "in 2h" &&
      relFuture.firstElementChild?.getAttribute("data-age-value") === "" &&
      relFuture.firstElementChild?.textContent === "2h" &&
      ageLabelHtml(now / 1000 + 7200, { className: "row-age", style: "relative" }) ===
        `<span class="row-age ${age(now / 1000 + 7200).className}">in <span data-age-value>2h</span></span>`,
    relFuture.textContent,
  );
  const relNow = ageLabel(doc, now / 1000 - 5, { className: "row-age", style: "relative" });
  check(
    "relative just now has no [data-age-value] wrapper",
    relNow.textContent === "just now" &&
      relNow.firstElementChild === null &&
      ageLabelHtml(now / 1000 - 5, { className: "row-age", style: "relative" }) ===
        `<span class="row-age age-sec">just now</span>`,
    relNow.textContent,
  );
  retellAge(relNow, now / 1000 - 60, { style: "relative" });
  check(
    "retellAge transitions just now -> 1m ago with [data-age-value]",
    relNow.textContent === "1m ago" &&
      relNow.getAttribute("class") === "row-age age-min" &&
      relNow.firstElementChild?.textContent === "1m",
    relNow.textContent,
  );
  const kept = relNow.firstElementChild;
  retellAge(relNow, now / 1000 - 61, { style: "relative" });
  check("an age retold unchanged keeps its nodes", relNow.firstElementChild === kept);
  retellAge(relNow, now / 1000 - 30 * 86400, { style: "relative" });
  check(
    "retellAge transitions 1m ago -> 1mo ago with [data-age-value]",
    relNow.textContent === "1mo ago" &&
      relNow.getAttribute("class") === "row-age age-old" &&
      relNow.firstElementChild?.textContent === "1mo",
    relNow.textContent,
  );
  retellAge(relNow, null, { style: "relative" });
  check(
    "retellAge clears relative age cleanly",
    relNow.textContent === "" &&
      relNow.firstElementChild === null &&
      relNow.getAttribute("class") === "row-age",
    relNow.getAttribute("class"),
  );
  check(
    "an age is told as of the time it is given",
    age(hourAgo + 7200 - 600, { now: (now + 0) / 1000 }).label === "10m" &&
      age(1000, { now: 1000 + 3 * 86400, style: "relative" }).label === "3d ago",
  );
  sandbox.Date = Date;
  const retryable = sandbox.MetabrowserRequestErrors.classifyRequestError(
    new sandbox.MetabrowserRequestErrors.RequestError("safe", { status: 503 }),
  );
  check("server error retries", retryable.retryable === true);
  check(
    "scope intersection",
    sandbox.MetabrowserInventoryScope.pathsIntersectScope(["src/a.py"], "src"),
  );

  const watchResolvers = [];
  let watchFetches = 0;
  const watch = sandbox.MetabrowserInventoryScope.createInventoryWatch(
    "src",
    {
      fetch: () => {
        watchFetches += 1;
        return new Promise((resolve) => watchResolvers.push(resolve));
      },
    },
    () => {},
  );
  dispatch("metabrowser:inventory-change", { paths: ["src/a.py"] });
  const pendingTimers = timers;
  timers = [];
  pendingTimers.forEach((callback) => {
    callback();
  });
  watchResolvers[0]({ revision: 1 });
  await new Promise((resolve) => setImmediate(resolve));
  check("change during fetch schedules follow-up", watchFetches === 2, String(watchFetches));
  watchResolvers[1]({ revision: 2 });
  await new Promise((resolve) => setImmediate(resolve));
  watch.dispose();

  // An explicit reread during a background fetch waits for the next cycle it requested.
  const requestedReads = [];
  const updates = [];
  const errors = [];
  const requestedWatch = sandbox.MetabrowserInventoryScope.createInventoryWatch(
    "src",
    {
      fetch: (signal) =>
        new Promise((resolve, reject) => requestedReads.push({ resolve, reject, signal })),
      onError: (error) => errors.push(error.message),
    },
    (value) => updates.push(value.revision),
  );
  let explicitSettled = false;
  const requested = requestedWatch.refresh();
  const sameRequest = requestedWatch.refresh() === requested;
  void requested.then(() => {
    explicitSettled = true;
  });
  dispatch("metabrowser:inventory-change", { paths: ["src/a.py"] });
  const automatic = timers;
  timers = [];
  for (const callback of automatic) {
    callback();
  }
  requestedReads[0].resolve({ revision: 1 });
  await new Promise((resolve) => setImmediate(resolve));
  check(
    "explicit rereads share the queued cycle and wait for its result",
    sameRequest && !explicitSettled && requestedReads.length === 2,
  );
  requestedReads[1]?.resolve({ revision: 2 });
  await new Promise((resolve) => setImmediate(resolve));
  check(
    "the queued result settles the request and covers prior automatic changes",
    explicitSettled && updates.join(",") === "1,2" && requestedReads.length === 2,
  );

  let failureSettled = false;
  void requestedWatch.refresh().then(() => {
    failureSettled = true;
  });
  requestedReads[2]?.reject(new Error("inventory read failed"));
  await new Promise((resolve) => setImmediate(resolve));
  check(
    "a failed explicit cycle reports its error and settles",
    failureSettled && errors.join(",") === "inventory read failed",
  );

  let disposalSettled = 0;
  void requestedWatch.refresh().then(() => {
    disposalSettled += 1;
  });
  void requestedWatch.refresh().then(() => {
    disposalSettled += 1;
  });
  requestedWatch.dispose();
  await new Promise((resolve) => setImmediate(resolve));
  check(
    "disposal settles running and queued explicit reads without waiting for fetch",
    disposalSettled === 2 && requestedReads[3]?.signal.aborted === true,
  );
  requestedReads[3]?.resolve({ revision: 3 });
  await new Promise((resolve) => setImmediate(resolve));
  check(
    "a disposed watcher neither publishes its late result nor starts the queued read",
    updates.join(",") === "1,2" && requestedReads.length === 4,
  );

  // A crawl emits inventory changes continuously. A debounce that restarted
  // on every one would never fire until the stream paused, freezing a
  // folder's numbers for the whole scan; the wait is bounded by one window
  // so refreshes keep landing under a steady stream.
  timers = [];
  timerDelays = [];
  const steady = sandbox.MetabrowserInventoryScope.createInventoryWatch(
    "src",
    { debounceMs: 1000, fetch: () => new Promise(() => {}) },
    () => {},
  );
  dispatch("metabrowser:inventory-change", { paths: ["src/a.py"] });
  const firstDelay = timerDelays[timerDelays.length - 1];
  const startedAt = Date.now();
  while (Date.now() - startedAt < 4) {
    // Spin so measurable time passes inside the window before the next change.
  }
  dispatch("metabrowser:inventory-change", { paths: ["src/b.py"] });
  const secondDelay = timerDelays[timerDelays.length - 1];
  check(
    "a burst of changes coalesces into one window",
    firstDelay === 1000 && secondDelay <= 1000,
    `${firstDelay} then ${secondDelay}`,
  );
  check(
    "a later change cannot postpone the refresh past that window",
    secondDelay < firstDelay,
    `${firstDelay} then ${secondDelay}`,
  );
  steady.dispose();

  const registry = sandbox.MetabrowserContributionRegistry.createContributionRegistry({
    validate(id, spec) {
      if (!id || !spec.label) {
        throw new Error("invalid");
      }
    },
    compare: (left, right) => left.label.localeCompare(right.label),
  });
  const unregister = registry.register("z.last", { label: "Zulu" });
  registry.register("a.first", { label: "Alpha" });
  check("registry sorted", registry.list()[0].id === "a.first");
  check("descriptor frozen", Object.isFrozen(registry.list()[0]));
  let duplicate = false;
  try {
    registry.register("z.last", { label: "Again" });
  } catch (_error) {
    duplicate = true;
  }
  check("registry duplicate rejected", duplicate);
  unregister();
  check("registry unregister", registry.list().length === 1);

  let fetches = 0;
  const store = sandbox.MetabrowserResourceContext.createResourceContextStore({
    debounceMs: 1,
    pathsIntersect: sandbox.MetabrowserInventoryScope.pathsIntersectScope,
    async fetchEnvelope(resourcePath) {
      fetches += 1;
      return { path: resourcePath, revision: fetches };
    },
  });
  const received = [];
  store.seed("src", { path: "src", revision: 0 });
  const unsubscribeA = store.subscribe("src", (value) => received.push(value.revision));
  const unsubscribeB = store.subscribe("src", () => {});
  check("seed delivered immediately", received.join(",") === "0", received.join(","));
  dispatch("metabrowser:inventory-change", { paths: ["src/a.py"] });
  const pending = timers;
  timers = [];
  pending.forEach((callback) => {
    callback();
  });
  await new Promise((resolve) => setImmediate(resolve));
  check("context multiplexed refresh", fetches === 1, String(fetches));
  unsubscribeA();
  unsubscribeB();

  const events = [];
  const container = {
    dataset: {},
    dispatchEvent(event) {
      events.push(event);
      return true;
    },
  };
  const activeStates = [];
  const unsubscribeActive = sandbox.MetabrowserViewState.subscribeActive(container, (active) =>
    activeStates.push(active),
  );
  sandbox.MetabrowserViewState.setActive(container, true);
  sandbox.MetabrowserViewState.setActive(container, true);
  sandbox.MetabrowserViewState.setPrintState(container, {
    printable: true,
    profile: "document",
    runtime: "kpress",
  });
  check("active transition deduplicated", activeStates.join(",") === "false,true");
  check("active print event", events.length === 1 && events[0].detail.printable === true);
  unsubscribeActive();
  unsubscribeActive();
  store.dispose();

  // Live-update SDK primitives: comparison resolution, transition state machine, mount claim,
  // virtualized scroll anchor, and DOM scroll anchor.
  const {
    createMountClaim,
    resolveLiveComparison,
    transitionLiveComparison,
    anchoredScrollTop,
    preserveScrollAnchor,
  } = require("./sdk-sandbox.js").createSdkSandbox().metabrowser;
  check(
    "live comparison waits with neither drawn nor next",
    resolveLiveComparison({ drawnKey: null, nextKey: null }) === "wait",
  );
  check(
    "live comparison shows first arrival",
    resolveLiveComparison({ drawnKey: null, nextKey: "a" }) === "show",
  );
  check(
    "live comparison keeps drawn when next absent or unchanged",
    resolveLiveComparison({ drawnKey: "a", nextKey: null }) === "keep" &&
      resolveLiveComparison({ drawnKey: "a", nextKey: "a" }) === "keep",
  );
  check(
    "live comparison keeps equivalent pair when retained and follows when evicted",
    resolveLiveComparison({ drawnKey: "a", nextKey: "b", equivalent: true, kept: true }) ===
      "keep" &&
      resolveLiveComparison({ drawnKey: "a", nextKey: "b", equivalent: true, kept: false }) ===
        "follow",
  );
  check(
    "live comparison holds only while pending and retained, and follows when settled or evicted",
    resolveLiveComparison({ drawnKey: "a", nextKey: "b", pending: true, kept: true }) === "hold" &&
      resolveLiveComparison({ drawnKey: "a", nextKey: "b", pending: true, kept: false }) ===
        "follow" &&
      resolveLiveComparison({ drawnKey: "a", nextKey: "b", pending: false, kept: true }) ===
        "follow",
  );
  check(
    "live comparison offers strictly when explicitly pinned",
    resolveLiveComparison({ drawnKey: "a", nextKey: "b", pinned: true }) === "offer" &&
      resolveLiveComparison({ drawnKey: "a", nextKey: "b", pinned: false }) === "follow",
  );
  // createMountClaim: stale completions dispose immediately; replacement & invalidate dispose once.
  {
    const disposed = [];
    const makeHandle = (id) => ({
      id,
      dispose() {
        disposed.push(id);
      },
    });
    const mount = createMountClaim();
    const tA1 = mount.claim();
    const tB = mount.claim();
    check(
      "createMountClaim invalidates superseded token",
      !mount.isCurrent(tA1) && mount.isCurrent(tB),
    );
    const hB = makeHandle("B");
    check(
      "createMountClaim commits active token",
      mount.commit(tB, hB) === true && mount.currentHandle() === hB,
    );
    const tA2 = mount.claim();
    const hA2 = makeHandle("A2");
    check("createMountClaim replaces previous active handle once", mount.commit(tA2, hA2) === true);
    check(
      "createMountClaim disposed replaced handle B once",
      disposed.join(",") === "B",
      disposed.join(","),
    );
    const hA1 = makeHandle("A1");
    check(
      "createMountClaim rejects stale A1 and disposes it centrally",
      mount.commit(tA1, hA1) === false,
    );
    check(
      "createMountClaim kept A2 active and disposed stale A1",
      mount.currentHandle() === hA2 && disposed.join(",") === "B,A1",
      disposed.join(","),
    );
    mount.invalidate();
    mount.invalidate();
    check(
      "createMountClaim invalidate disposes active A2 exactly once",
      mount.currentHandle() === null && disposed.join(",") === "B,A1,A2",
      disposed.join(","),
    );

    // B3: commit() is re-entrancy-safe under invalidate(), claim()+commit(), and throwing dispose().
    const m1 = createMountClaim();
    const log1 = [];
    const r1 = m1.claim();
    m1.commit(r1, {
      dispose() {
        log1.push("H1");
        m1.invalidate();
      },
    });
    const r2 = m1.claim();
    const ok1 = m1.commit(r2, {
      dispose() {
        log1.push("H2");
      },
    });
    check(
      "createMountClaim commit handles re-entrant invalidate without double-dispose or stale install",
      ok1 === false && m1.currentHandle() === null && log1.join(",") === "H1,H2",
      `${ok1} ${log1.join(",")}`,
    );

    const m2 = createMountClaim();
    const log2 = [];
    const h3 = {
      id: "H3",
      dispose() {
        log2.push("H3");
      },
    };
    const s1 = m2.claim();
    m2.commit(s1, {
      dispose() {
        log2.push("H1");
        const s3 = m2.claim();
        m2.commit(s3, h3);
      },
    });
    const s2 = m2.claim();
    const ok2 = m2.commit(s2, {
      dispose() {
        log2.push("H2");
      },
    });
    check(
      "createMountClaim commit handles re-entrant claim+commit without leaking H3",
      ok2 === false && m2.currentHandle() === h3 && log2.join(",") === "H1,H2",
      `${ok2} ${m2.currentHandle()?.id} ${log2.join(",")}`,
    );

    const m3 = createMountClaim();
    const log3 = [];
    const e1 = m3.claim();
    m3.commit(e1, {
      dispose() {
        log3.push("H1");
        throw new Error("boom");
      },
    });
    const e2 = m3.claim();
    let threw = false;
    try {
      m3.commit(e2, {
        dispose() {
          log3.push("H2");
        },
      });
    } catch {
      threw = true;
    }
    check(
      "createMountClaim commit clears active and disposes incoming handle when previous dispose throws",
      threw && m3.currentHandle() === null && log3.join(",") === "H1,H2",
      `${threw} ${log3.join(",")}`,
    );
  }
  // transitionLiveComparison: unified view/history/offer invariants (D6, D8).
  {
    const A = { key: "A" };
    const B = { key: "B" };
    const C = { key: "C" };
    let st = { drawn: null, pinned: false, followed: null, offer: null };
    st = transitionLiveComparison(st, { type: "answer", next: A });
    check(
      "transitionLiveComparison shows first comparison unpinned without offer",
      st.action === "show" &&
        st.drawn === A &&
        !st.pinned &&
        st.followed === null &&
        st.offer === null,
    );
    st = transitionLiveComparison(st, { type: "answer", next: B });
    check(
      "transitionLiveComparison auto-follows B and records earlier A without offer",
      st.action === "follow" &&
        st.drawn === B &&
        !st.pinned &&
        st.followed === A &&
        st.offer === null,
    );
    st = transitionLiveComparison(st, { type: "goBack" });
    check(
      "transitionLiveComparison goBack is the sole creator of pinned state and offers B",
      st.action === "goBack" &&
        st.drawn === A &&
        st.pinned &&
        st.followed === null &&
        st.offer === B,
    );
    st = transitionLiveComparison(st, { type: "answer", next: C });
    check(
      "transitionLiveComparison offer always targets latest comparison C while pinned at A",
      st.action === "offer" && st.drawn === A && st.pinned && st.offer === C,
    );
    st = transitionLiveComparison(st, { type: "answer", next: A });
    check(
      "transitionLiveComparison clears pin and obsolete offer when upstream reverts to A",
      st.action === "keep" &&
        st.drawn === A &&
        !st.pinned &&
        st.followed === null &&
        st.offer === null,
    );
    st = transitionLiveComparison(st, { type: "answer", next: C });
    check(
      "transitionLiveComparison auto-follows next push C after reversion cleared pin",
      st.action === "follow" &&
        st.drawn === C &&
        !st.pinned &&
        st.followed === A &&
        st.offer === null,
    );
    st = transitionLiveComparison(st, { type: "retireEarlier" });
    check(
      "transitionLiveComparison retireEarlier clears dead earlier link while keeping drawn C",
      st.action === "retireEarlier" &&
        st.drawn === C &&
        !st.pinned &&
        st.followed === null &&
        st.offer === null,
    );
    st = transitionLiveComparison(st, { type: "goBack", target: A, offer: C });
    st = transitionLiveComparison(st, { type: "takeLatest" });
    check(
      "transitionLiveComparison takeLatest adopts latest C and clears pin and offer",
      st.action === "takeLatest" &&
        st.drawn === C &&
        !st.pinned &&
        st.followed === null &&
        st.offer === null,
    );
    st = transitionLiveComparison(st, { type: "reset" });
    check(
      "transitionLiveComparison reset clears all state",
      st.action === "reset" &&
        st.drawn === null &&
        !st.pinned &&
        st.followed === null &&
        st.offer === null,
    );
    // B4: goBack with candidateOffer matching earlier while drawn differs returns "follow", never "keep".
    const revertedGoBack = transitionLiveComparison(
      { drawn: B, pinned: false, followed: A, offer: null },
      { type: "goBack", offer: A },
    );
    check(
      "transitionLiveComparison goBack returns follow when offer already reverted to earlier",
      revertedGoBack.action === "follow" &&
        revertedGoBack.drawn === A &&
        !revertedGoBack.pinned &&
        revertedGoBack.followed === null &&
        revertedGoBack.offer === null,
      JSON.stringify(revertedGoBack),
    );
  }
  check(
    "anchoredScrollTop preserves virtual row offset and clamps at 0",
    anchoredScrollTop({ anchorIndex: 12, rowHeight: 24, offset: 6, fallbackTop: 50 }) === 294 &&
      anchoredScrollTop({ anchorIndex: -1, rowHeight: 24, offset: 6, fallbackTop: 50 }) === 50 &&
      anchoredScrollTop({ anchorIndex: 0, rowHeight: 24, offset: -10, fallbackTop: 50 }) === 0,
  );
  check(
    "anchoredScrollTop rejects non-finite inputs with a finite fallback",
    anchoredScrollTop({ anchorIndex: Number.NaN, rowHeight: 24, offset: 0, fallbackTop: 50 }) ===
      50 &&
      anchoredScrollTop({
        anchorIndex: 2,
        rowHeight: Number.POSITIVE_INFINITY,
        offset: 0,
        fallbackTop: 50,
      }) === 50 &&
      anchoredScrollTop({ anchorIndex: 2, rowHeight: 24, offset: Number.NaN, fallbackTop: 50 }) ===
        50 &&
      anchoredScrollTop({ anchorIndex: -1, rowHeight: 24, offset: 0, fallbackTop: Number.NaN }) ===
        0 &&
      anchoredScrollTop({
        anchorIndex: -1,
        rowHeight: 24,
        offset: 0,
        fallbackTop: Number.POSITIVE_INFINITY,
      }) === 0 &&
      anchoredScrollTop({ anchorIndex: 1e308, rowHeight: 10, offset: 0, fallbackTop: 40 }) === 40,
  );
  let anchorTop = 100;
  const scroller = {
    scrollTop: 240,
    getBoundingClientRect: () => ({ top: 20 }),
  };
  const anchorNode = {
    isConnected: true,
    getBoundingClientRect: () => ({ top: anchorTop }),
  };
  preserveScrollAnchor(
    scroller,
    () => anchorNode,
    () => {
      anchorTop += 72;
    },
  );
  check(
    "preserveScrollAnchor compensates scrollTop when content inserts above anchor",
    scroller.scrollTop === 312,
    String(scroller.scrollTop),
  );
  const topScroller = {
    scrollTop: 0,
    getBoundingClientRect: () => ({ top: 20 }),
  };
  preserveScrollAnchor(
    topScroller,
    () => anchorNode,
    () => {
      anchorTop += 48;
    },
  );
  check(
    "preserveScrollAnchor leaves scrollTop at 0 when reader is already at top",
    topScroller.scrollTop === 0,
    String(topScroller.scrollTop),
  );
  const detachedScroller = {
    scrollTop: 200,
    getBoundingClientRect: () => ({ top: 0 }),
  };
  let detachedMutated = false;
  preserveScrollAnchor(
    detachedScroller,
    () => ({
      element: { isConnected: false, getBoundingClientRect: () => ({ top: 0 }) },
      resolve: () => ({ isConnected: true, getBoundingClientRect: () => ({ top: 320 }) }),
    }),
    () => {
      detachedMutated = true;
    },
  );
  check(
    "preserveScrollAnchor skips scroll adjustment when before anchor is disconnected",
    detachedMutated && detachedScroller.scrollTop === 200,
    String(detachedScroller.scrollTop),
  );

  // ── mountInfiniteScrollSentinel (Automatic Scroll-Driven Pagination) ───────────
  {
    const { FakeElement } = require("./pulls-test-dom.js");
    const makeDom = () => {
      const domDoc = {
        defaultView: null,
        createElement(tag) {
          const el = new FakeElement(tag);
          el.ownerDocument = domDoc;
          el.scrollTop = 0;
          el.clientHeight = 0;
          el.scrollHeight = 0;
          const listenerMap = new Map();
          el.addEventListener = (type, fn) => {
            let set = listenerMap.get(type);
            if (!set) {
              set = new Set();
              listenerMap.set(type, set);
            }
            set.add(fn);
            el.listeners.set(type, fn);
          };
          el.removeEventListener = (type, fn) => {
            listenerMap.get(type)?.delete(fn);
          };
          el.dispatch = (type) => {
            for (const fn of [...(listenerMap.get(type) ?? [])]) {
              fn({ type, target: el });
            }
          };
          el.listenerCount = (type) => listenerMap.get(type)?.size ?? 0;
          return el;
        },
        createTextNode(text) {
          return String(text);
        },
      };
      domDoc.body = domDoc.createElement("body");
      return domDoc;
    };
    const flushMicrotasks = async () => {
      for (let i = 0; i < 6; i += 1) {
        await Promise.resolve();
      }
    };

    // 1. IntersectionObserver lookahead, compact rootMargin, persistent spinner, error Retry pause, & disposal.
    const ioInstances = [];
    class MockIntersectionObserver {
      constructor(callback, options) {
        this.callback = callback;
        this.options = options;
        this.observed = [];
        this.observeCalls = 0;
        this.disconnected = false;
        ioInstances.push(this);
      }
      observe(target) {
        this.observeCalls += 1;
        this.observed.push(target);
      }
      disconnect() {
        this.disconnected = true;
        this.observed = [];
      }
      fire(isIntersecting) {
        this.callback([{ isIntersecting }]);
      }
    }

    const ioDoc = makeDom();
    const ioSandbox = createSdkSandbox({
      document: ioDoc,
      IntersectionObserver: MockIntersectionObserver,
    });
    ioDoc.defaultView = ioSandbox;
    const scrollerEl = ioDoc.createElement("div");
    const hostEl = ioDoc.createElement("div");
    scrollerEl.append(hostEl);
    ioDoc.body.append(scrollerEl);

    let canMore = true;
    let loading = false;
    let errorMsg = null;
    let loadCalls = 0;
    let retryCalls = 0;
    const abortCtrl = new AbortController();

    const handle = ioSandbox.metabrowser.mountInfiniteScrollSentinel(hostEl, {
      scroller: scrollerEl,
      label: "Loading more rows",
      canLoadMore: () => canMore,
      isLoading: () => loading,
      hasError: () => errorMsg !== null,
      errorMessage: () => errorMsg,
      onLoadMore() {
        loadCalls += 1;
        loading = true;
        handle.sync();
      },
      onRetry() {
        retryCalls += 1;
        errorMsg = null;
        loading = true;
        handle.sync();
      },
      signal: abortCtrl.signal,
      doc: ioDoc,
    });

    const io = ioInstances.at(-1);
    check(
      "mountInfiniteScrollSentinel configures default 400px lookahead IO rooted at scroller",
      io?.options?.root === scrollerEl && io?.options?.rootMargin === "0px 0px 400px 0px",
      `rootMatch=${io?.options?.root === scrollerEl} rootMargin=${io?.options?.rootMargin}`,
    );
    check(
      "mountInfiniteScrollSentinel starts ready with hidden spinner and no error",
      handle.element.hidden === false &&
        handle.element.dataset.state === "ready" &&
        handle.element.childNodes[0].hidden === true &&
        handle.element.childNodes[1].hidden === true,
    );
    const spinnerNode = handle.element.childNodes[0];

    // Non-intersecting callback does not trigger.
    io.fire(false);
    check("non-intersecting IO callback does not trigger load", loadCalls === 0);

    // Entering lookahead band triggers once and shows persistent spinner.
    io.fire(true);
    io.fire(true);
    check(
      "intersecting IO callback triggers once while loading and keeps spinner node identity",
      loadCalls === 1 &&
        handle.element.dataset.state === "loading" &&
        handle.element.childNodes[0] === spinnerNode &&
        spinnerNode.hidden === false &&
        spinnerNode.getAttribute("aria-label") === "Loading more rows",
    );

    // Finishing load transitions loading -> ready and re-observes for short-viewport recheck.
    const observesBeforeFinish = io.observeCalls;
    loading = false;
    handle.sync();
    await flushMicrotasks();
    check(
      "finishing load returns to ready and re-observes sentinel for short-viewport check",
      handle.element.dataset.state === "ready" &&
        spinnerNode.hidden === true &&
        io.observeCalls > observesBeforeFinish,
    );

    // Error state pauses auto-load and renders inline Retry button.
    errorMsg = "Network hiccup.";
    handle.sync();
    io.fire(true);
    const retryBtn = (function findButton(node) {
      if (node.localName === "button") {
        return node;
      }
      for (const child of node.childNodes ?? []) {
        if (typeof child === "object" && child !== null) {
          const found = findButton(child);
          if (found) {
            return found;
          }
        }
      }
      return null;
    })(handle.element.childNodes[1]);
    check(
      "error state pauses automatic loads and renders inline Retry button",
      loadCalls === 1 &&
        handle.element.dataset.state === "error" &&
        handle.element.childNodes[1].hidden === false &&
        handle.element.childNodes[1].textContent.includes("Network hiccup.") &&
        retryBtn?.textContent === "Retry",
    );

    // Clicking Retry invokes onRetry and returns to loading state.
    retryBtn.listeners.get("click")();
    check(
      "clicking Retry invokes onRetry and resumes loading",
      retryCalls === 1 && handle.element.dataset.state === "loading",
    );

    // Exhausting pages hides sentinel cleanly.
    loading = false;
    canMore = false;
    handle.sync();
    check(
      "sentinel hides when no more pages remain",
      handle.element.hidden === true && handle.element.dataset.state === "idle",
    );

    // Signal abort disposes observer and removes sentinel node.
    abortCtrl.abort();
    canMore = true;
    io.fire(true);
    check(
      "AbortSignal disposal disconnects IO, removes sentinel, and ignores late callbacks",
      io.disconnected === true && hostEl.childNodes.length === 0 && loadCalls === 1,
    );

    // 2. Fallback geometry mode (no IntersectionObserver): short-viewport refill + scroll lookahead.
    const fbDoc = makeDom();
    const fbSandbox = createSdkSandbox({ document: fbDoc });
    fbDoc.defaultView = fbSandbox;
    const fbScroller = fbDoc.createElement("div");
    fbScroller.clientHeight = 900;
    fbScroller.scrollHeight = 400;
    fbScroller.scrollTop = 0;
    const fbHost = fbDoc.createElement("div");
    fbScroller.append(fbHost);
    fbDoc.body.append(fbScroller);

    let fbPages = 1;
    let fbLoading = false;
    const fbHandle = fbSandbox.metabrowser.mountInfiniteScrollSentinel(fbHost, {
      scroller: fbScroller,
      label: "Loading more entries",
      rootMargin: "0px 0px 160px 0px",
      canLoadMore: () => fbPages < 5,
      isLoading: () => fbLoading,
      onLoadMore() {
        fbLoading = true;
        fbHandle.sync();
        fbPages += 1;
        fbScroller.scrollHeight = fbPages === 2 ? 750 : fbPages === 3 ? 2200 : 3000;
        fbLoading = false;
        fbHandle.sync();
      },
      doc: fbDoc,
    });
    await flushMicrotasks();
    check(
      "short-viewport refill auto-fetches until content overflows scroller + lookahead",
      fbPages === 3,
      `fbPages=${fbPages} scrollHeight=${fbScroller.scrollHeight}`,
    );

    // Scrolling above lookahead (2200 - (500 + 900) = 800 > 160) does not trigger.
    fbScroller.scrollTop = 500;
    fbScroller.dispatch("scroll");
    await flushMicrotasks();
    check("scroll outside lookahead does not trigger load", fbPages === 3, `fbPages=${fbPages}`);

    // Scrolling inside 160px lookahead (2200 - (1200 + 900) = 100 <= 160) triggers page 4.
    fbScroller.scrollTop = 1200;
    fbScroller.dispatch("scroll");
    await flushMicrotasks();
    check(
      "scroll inside compact 160px lookahead triggers next page",
      fbPages === 4,
      `fbPages=${fbPages}`,
    );

    // Disposal removes fallback scroll listener cleanly.
    fbHandle.dispose();
    check(
      "dispose removes fallback scroll listener cleanly",
      fbScroller.listenerCount("scroll") === 0 && fbHost.childNodes.length === 0,
    );

    // 3. Zero-geometry fake DOM (clientHeight=0, scrollHeight=0) never spuriously auto-loads on sync().
    const zeroDoc = makeDom();
    const zeroSandbox = createSdkSandbox({ document: zeroDoc });
    zeroDoc.defaultView = zeroSandbox;
    const zeroScroller = zeroDoc.createElement("div");
    const zeroHost = zeroDoc.createElement("div");
    zeroScroller.append(zeroHost);
    zeroDoc.body.append(zeroScroller);
    let zeroLoads = 0;
    const zeroHandle = zeroSandbox.metabrowser.mountInfiniteScrollSentinel(zeroHost, {
      scroller: zeroScroller,
      label: "Loading more items",
      canLoadMore: () => true,
      isLoading: () => false,
      onLoadMore() {
        zeroLoads += 1;
      },
      doc: zeroDoc,
    });
    await flushMicrotasks();
    check(
      "zero-geometry hidden/fake scroller does not spuriously auto-load on mount/sync",
      zeroLoads === 0,
      `zeroLoads=${zeroLoads}`,
    );
    zeroHandle.check();
    check(
      "explicit check() advances pagination in minimal zero-geometry harnesses",
      zeroLoads === 1,
      `zeroLoads=${zeroLoads}`,
    );
    zeroHandle.dispose();

    // 3b. Zero-progress / early-return auto-loads pause instead of looping unboundedly (A2),
    // unexpected rejections surface error even with custom hasError (A2), Retry invokes once (A6),
    // and CSS-hidden inactive tabs (`style.display = "none"`) do not fetch on scroll (A7).
    {
      const guardDoc = makeDom();
      const guardSandbox = createSdkSandbox({ document: guardDoc });
      guardDoc.defaultView = guardSandbox;
      const guardScroller = guardDoc.createElement("div");
      guardScroller.clientHeight = 500;
      guardScroller.scrollHeight = 520;
      guardScroller.scrollTop = 20;
      const guardHost = guardDoc.createElement("div");
      guardScroller.append(guardHost);
      guardDoc.body.append(guardScroller);

      let earlyCalls = 0;
      const earlyHandle = guardSandbox.metabrowser.mountInfiniteScrollSentinel(guardHost, {
        scroller: guardScroller,
        label: "Loading more rows",
        canLoadMore: () => true,
        isLoading: () => false,
        async onLoadMore() {
          earlyCalls += 1;
          // Early return without height growth or loading state.
        },
        doc: guardDoc,
      });
      await flushMicrotasks();
      await flushMicrotasks();
      await flushMicrotasks();
      check(
        "early-return zero-progress onLoadMore pauses after one call instead of looping",
        earlyCalls === 1,
        `earlyCalls=${earlyCalls}`,
      );
      earlyHandle.dispose();

      // Unexpected rejection with custom hasError pauses auto-loading in error state.
      const errHost = guardDoc.createElement("div");
      guardScroller.append(errHost);
      let rejectCalls = 0;
      let retryCalls = 0;
      const errHandle = guardSandbox.metabrowser.mountInfiniteScrollSentinel(errHost, {
        scroller: guardScroller,
        label: "Loading more rows",
        canLoadMore: () => true,
        isLoading: () => false,
        hasError: () => false,
        onLoadMore() {
          rejectCalls += 1;
          return Promise.reject(new Error("boom"));
        },
        onRetry() {
          retryCalls += 1;
        },
        doc: guardDoc,
      });
      await flushMicrotasks();
      await flushMicrotasks();
      check(
        "unexpected rejection enters error state even when hasError is provided",
        rejectCalls === 1 && errHandle.element.dataset.state === "error",
        `rejectCalls=${rejectCalls} state=${errHandle.element.dataset.state}`,
      );
      const findRetry = (node) => {
        if (node?.tagName === "BUTTON") {
          return node;
        }
        for (const c of node?.childNodes ?? []) {
          const hit = findRetry(c);
          if (hit) {
            return hit;
          }
        }
        return null;
      };
      findRetry(errHandle.element)?.listeners?.get("click")?.();
      await flushMicrotasks();
      check(
        "Retry with void onRetry does not trigger duplicate onLoadMore",
        retryCalls === 1 && rejectCalls === 1,
        `retryCalls=${retryCalls} rejectCalls=${rejectCalls}`,
      );
      errHandle.dispose();

      // Inactive folder tab hidden via style.display = "none" does not load on scroll.
      const hiddenTab = guardDoc.createElement("div");
      hiddenTab.style.display = "none";
      const hiddenHost = guardDoc.createElement("div");
      hiddenTab.append(hiddenHost);
      guardScroller.append(hiddenTab);
      let hiddenLoads = 0;
      const hiddenHandle = guardSandbox.metabrowser.mountInfiniteScrollSentinel(hiddenHost, {
        scroller: guardScroller,
        label: "Loading hidden tab",
        canLoadMore: () => true,
        isLoading: () => false,
        onLoadMore() {
          hiddenLoads += 1;
        },
        doc: guardDoc,
      });
      guardScroller.dispatch("scroll");
      await flushMicrotasks();
      check(
        "style.display=none inactive tab sentinel ignores scroll events",
        hiddenLoads === 0,
        `hiddenLoads=${hiddenLoads}`,
      );
      hiddenHandle.dispose();
    }

    // 4. agents/session.js automatic scroll-driven pagination (auto-load, error Retry pause, completion, dispose).
    const { pathToFileURL } = require("node:url");
    const agentDoc = makeDom();
    const origDocument = globalThis.document;
    const origWindow = globalThis.window;
    const agentIoByTarget = new Map();
    class AgentMockIO {
      constructor(callback) {
        this.callback = callback;
        this.targets = new Set();
      }
      observe(target) {
        this.targets.add(target);
        agentIoByTarget.set(target, this);
      }
      disconnect() {
        for (const t of this.targets) {
          if (agentIoByTarget.get(t) === this) {
            agentIoByTarget.delete(t);
          }
        }
        this.targets.clear();
      }
      fire(isIntersecting) {
        this.callback([{ isIntersecting }]);
      }
    }
    const agentSandbox = createSdkSandbox({
      document: agentDoc,
      IntersectionObserver: AgentMockIO,
    });
    agentDoc.defaultView = agentSandbox;
    const baseCreateElement = agentDoc.createElement.bind(agentDoc);
    const makeRichEl = (tag) => {
      const el = baseCreateElement(tag);
      el._html = "";
      Object.defineProperty(el, "innerHTML", {
        get() {
          return el._html;
        },
        set(val) {
          el._html = String(val);
          el.childNodes = [];
          if (el._html.includes("agents-more")) {
            for (const cls of [
              "agents-session-header",
              "agents-event-filter",
              "agents-loading",
              "agents-empty",
              "agents-events",
              "agents-events-note",
              "agents-more",
            ]) {
              const child = makeRichEl(cls === "agents-events" ? "ol" : "div");
              child.className = cls;
              if (cls === "agents-more" || cls === "agents-empty" || cls === "agents-events-note") {
                child.hidden = true;
              }
              el.append(child);
            }
          }
        },
      });
      el.insertAdjacentHTML = (_pos, html) => {
        const matches = String(html).match(/<li\b/g) ?? [];
        for (let i = 0; i < matches.length; i += 1) {
          el.append(makeRichEl("li"));
        }
      };
      Object.defineProperty(el, "childElementCount", {
        get() {
          return el.childNodes.length;
        },
      });
      el.querySelector = (sel) => {
        const cls = sel.startsWith(".") ? sel.slice(1) : sel;
        const walk = (node) => {
          for (const child of node.childNodes ?? []) {
            if (child?.classes?.has?.(cls)) {
              return child;
            }
            const nested = walk(child);
            if (nested) {
              return nested;
            }
          }
          return null;
        };
        return walk(el);
      };
      return el;
    };
    agentDoc.createElement = makeRichEl;
    agentDoc.head = makeRichEl("head");
    const origHeadAppend = agentDoc.head.append.bind(agentDoc.head);
    agentDoc.head.append = (...nodes) => {
      origHeadAppend(...nodes);
      for (const n of nodes) {
        if (n?.localName === "link") {
          Promise.resolve().then(() => n.dispatch?.("load"));
        }
      }
    };
    agentDoc.getElementById = () => ({});
    agentDoc.body = makeRichEl("body");
    globalThis.document = agentDoc;
    globalThis.window = {
      location: { origin: "http://localhost" },
      setTimeout,
      clearTimeout,
      addEventListener() {},
      removeEventListener() {},
    };
    try {
      const sessionMod = await import(
        pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/agents/session.js")).href
      );
      const container = makeRichEl("div");
      container.id = "preview-pane";
      agentDoc.body.append(container);
      const requestedCursors = [];
      let failCursor20 = true;
      const agentMb = {
        ...agentSandbox.metabrowser,
        escapeHtml: (s) => String(s),
        formatInteger: (n) => String(n),
        formatSize: (n) => `${n} B`,
        ageLabelHtml: () => "1m ago",
        moduleUrl: (_p, rel) => `/${rel}`,
        async fetchPluginData(_plugin, route, params) {
          if (route === "records") {
            requestedCursors.push(params.cursor);
            if (params.cursor === 0) {
              return {
                events: [
                  { locator: "s:1", timestamp: 1, kind: "prompt", summary: "p1", replay: false },
                  { locator: "s:2", timestamp: 2, kind: "reply", summary: "r1", replay: false },
                ],
                next_cursor: 20,
                truncated: false,
              };
            }
            if (params.cursor === 20 && failCursor20) {
              failCursor20 = false;
              throw Object.assign(new Error("boom"), {
                payload: { error: "Temporary read error." },
              });
            }
            return {
              events: [
                { locator: "s:3", timestamp: 3, kind: "reply", summary: "r2", replay: false },
              ],
              next_cursor: null,
              truncated: false,
            };
          }
          throw new Error(`unexpected route ${route}`);
        },
      };
      const sessionHandle = sessionMod.mountSession(
        container,
        { path: "s.jsonl", kind: "agent-log" },
        agentMb,
        false,
      );
      await sessionHandle.ready;
      await flushMicrotasks();

      const moreHost = container.querySelector(".agents-more");
      const agentSentinel = moreHost?.querySelector(".mb-infinite-scroll-sentinel");
      const agentList = container.querySelector(".agents-events");
      check(
        "agents/session.js mounts infinite-scroll sentinel with no manual button after page 1",
        agentList?.childElementCount === 2 &&
          moreHost?.hidden === false &&
          agentSentinel?.dataset?.state === "ready" &&
          !moreHost.textContent.includes("Load more"),
      );

      // Intersecting triggers page 2 (which fails once -> error state with Retry).
      agentIoByTarget.get(agentSentinel)?.fire(true);
      await flushMicrotasks();
      await new Promise((r) => setImmediate(r));
      await flushMicrotasks();
      check(
        "agents/session.js enters error state with Retry on page 2 failure and pauses auto-load",
        agentSentinel?.dataset?.state === "error" &&
          agentSentinel.textContent.includes("Temporary read error.") &&
          requestedCursors.join(",") === "0,20",
        `state=${agentSentinel?.dataset?.state} cursors=${requestedCursors}`,
      );

      // Re-intersecting while errored does NOT loop.
      agentIoByTarget.get(agentSentinel)?.fire(true);
      await flushMicrotasks();
      check(
        "agents/session.js stays paused while errored",
        requestedCursors.length === 2,
        `cursors=${requestedCursors}`,
      );

      // Clicking Retry loads page 2 cleanly and hides sentinel when next_cursor === null.
      const agentRetryBtn = (function findBtn(node) {
        if (node?.localName === "button") {
          return node;
        }
        for (const child of node?.childNodes ?? []) {
          const found = findBtn(child);
          if (found) {
            return found;
          }
        }
        return null;
      })(agentSentinel);
      agentRetryBtn?.listeners?.get("click")?.();
      await flushMicrotasks();
      await new Promise((r) => setImmediate(r));
      await flushMicrotasks();
      check(
        "agents/session.js Retry appends final page and hides sentinel at end",
        agentList?.childElementCount === 3 &&
          moreHost?.hidden === true &&
          agentSentinel?.hidden === true &&
          agentSentinel?.dataset?.state === "idle",
        `count=${agentList?.childElementCount} hidden=${moreHost?.hidden} state=${agentSentinel?.dataset?.state}`,
      );

      sessionHandle.dispose();
    } finally {
      globalThis.document = origDocument;
      globalThis.window = origWindow;
    }
  }

  if (failures.length) {
    console.error(`browser primitives FAILURES:\n- ${failures.join("\n- ")}`);
    process.exit(1);
  }
  console.log("browser primitives OK");
})();
