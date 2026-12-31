// Browserless state-machine and invariant test session for static/warmup-scheduler.js.
//
// Runs the production warmup-scheduler.js over minimal DOM/timer doubles to prove:
// - strict T1 -> T2 -> T3 tier ordering + within-tier priority & FIFO tie-breaking
// - single-slot concurrency (1 task at a time) with `whenIdle` yields between tasks
// - idempotent `id` replacement & stale cancel-handle safety
// - T4 `pauseForNavigation()` aborting T2/T3 while respecting T1 `hard` flag
// - monotonic `generation()`
// - `visibilityState === "hidden"` gating and resume on `"visible"`
// - `cancelScope(scope)` exact + hierarchical prefix matching without sibling collisions
// - `PAUSE_SAFETY_MS` auto-resume watchdog & reset on nested pause
// - T4 passive capture `pointerdown`/`keydown` preemption on interactive nav targets
// - retries on non-abort failure (and zero retries on abort)
// - `window.metabrowser.warmup` singleton attachment and `reset()`/`dispose()` cleanup

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const { FakeDocument, FakeElement, element } = require("./key-reveal-dom.js");

const repoRoot = path.resolve(__dirname, "../..");
const staticDir = path.join(repoRoot, "src/metabrowser/static");
const schedulerSource = fs.readFileSync(path.join(staticDir, "warmup-scheduler.js"), "utf8");
const navigationSource = fs.readFileSync(path.join(staticDir, "navigation.js"), "utf8");
const formattersSource = fs.readFileSync(path.join(staticDir, "formatters.js"), "utf8");
const gitGraphSource = fs.readFileSync(path.join(staticDir, "git-graph.js"), "utf8");
const gitHistoryWindowSource = fs.readFileSync(
  path.join(staticDir, "git-history-window.js"),
  "utf8",
);
const gitPanelSource = fs.readFileSync(path.join(staticDir, "git-panel.js"), "utf8");

function plain(value) {
  return JSON.parse(JSON.stringify(value));
}

function flushMicrotasks(turns = 6) {
  let chain = Promise.resolve();
  for (let i = 0; i < turns; i += 1) {
    chain = chain.then(() => Promise.resolve());
  }
  return chain;
}

function createFakeClock() {
  let now = 0;
  let nextId = 1;
  /** @type {Map<number, { at: number, fn: () => void }>} */
  const timers = new Map();
  return {
    now: () => now,
    setTimer(fn, ms) {
      const id = nextId++;
      timers.set(id, { at: now + Math.max(0, ms), fn });
      return id;
    },
    clearTimer(id) {
      timers.delete(id);
    },
    advance(ms) {
      const target = now + ms;
      while (true) {
        let earliestId = null;
        let earliestAt = Infinity;
        for (const [id, entry] of timers) {
          if (entry.at <= target && entry.at < earliestAt) {
            earliestAt = entry.at;
            earliestId = id;
          }
        }
        if (earliestId === null) {
          break;
        }
        const entry = timers.get(earliestId);
        timers.delete(earliestId);
        now = entry.at;
        entry.fn();
      }
      now = target;
    },
    pendingCount: () => timers.size,
  };
}

function createFakeIdleQueue() {
  let nextId = 1;
  /** @type {Array<{ id: number, callback: () => void, timeout: number | undefined, cancelled: boolean }>} */
  const queue = [];
  const calls = [];
  return {
    calls,
    whenIdle(callback, options) {
      const entry = {
        id: nextId++,
        callback,
        timeout: options?.timeout,
        cancelled: false,
      };
      queue.push(entry);
      calls.push({ id: entry.id, timeout: entry.timeout });
      return () => {
        entry.cancelled = true;
      };
    },
    pending() {
      return queue.filter((e) => !e.cancelled);
    },
    runNext() {
      while (queue.length > 0) {
        const entry = queue.shift();
        if (!entry.cancelled) {
          entry.callback();
          return true;
        }
      }
      return false;
    },
    async drainAll(maxSteps = 50) {
      let ran = 0;
      while (ran < maxSteps) {
        if (!this.runNext()) {
          break;
        }
        ran += 1;
        await flushMicrotasks();
      }
      return ran;
    },
  };
}

function createFakeDocument(initialVisibility = "visible") {
  /** @type {Array<{ type: string, listener: Function, options: any }>} */
  const listeners = [];
  return {
    visibilityState: initialVisibility,
    listeners,
    addEventListener(type, listener, options) {
      listeners.push({ type, listener, options });
    },
    removeEventListener(type, listener, options) {
      const wantCapture = Boolean(typeof options === "boolean" ? options : options?.capture);
      for (let i = listeners.length - 1; i >= 0; i -= 1) {
        const item = listeners[i];
        const hasCapture = Boolean(
          typeof item.options === "boolean" ? item.options : item.options?.capture,
        );
        if (item.type === type && item.listener === listener && hasCapture === wantCapture) {
          listeners.splice(i, 1);
        }
      }
    },
    dispatch(type, event = {}) {
      for (const item of [...listeners]) {
        if (item.type === type) {
          item.listener(event);
        }
      }
    },
  };
}

function loadRuntime(initialMetabrowser = undefined) {
  const doc = createFakeDocument("visible");
  const windowObj = {
    document: doc,
    ...(initialMetabrowser !== undefined ? { metabrowser: initialMetabrowser } : {}),
  };
  const sandbox = {
    window: windowObj,
    document: doc,
    AbortController,
    queueMicrotask,
    setTimeout,
    clearTimeout,
    console,
  };
  vm.createContext(sandbox);
  vm.runInContext(schedulerSource, sandbox, { filename: "warmup-scheduler.js" });
  return {
    window: windowObj,
    document: doc,
    runtime: windowObj.MetabrowserWarmup,
  };
}

async function testTierOrderingAndPriority() {
  const { runtime } = loadRuntime();
  const idle = createFakeIdleQueue();
  const clock = createFakeClock();
  const doc = createFakeDocument("visible");
  const scheduler = runtime.createWarmupScheduler({
    whenIdle: idle.whenIdle,
    document: doc,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
  });

  const order = [];
  scheduler.registerWarmup("T3", "t3-a", () => {
    order.push("t3-a");
  });
  scheduler.registerWarmup("T2", "t2-low", () => {
    order.push("t2-low");
  });
  scheduler.registerWarmup(
    "T2",
    "t2-hi-1",
    () => {
      order.push("t2-hi-1");
      // Registering a T1 mid-drain must jump ahead of remaining T2 and T3 tasks.
      scheduler.registerWarmup("T1", "t1-late", () => {
        order.push("t1-late");
      });
    },
    { priority: 10 },
  );
  scheduler.registerWarmup(
    "T2",
    "t2-hi-2",
    () => {
      order.push("t2-hi-2");
    },
    { priority: 10 },
  );
  scheduler.registerWarmup("T1", "t1-first", () => {
    order.push("t1-first");
  });

  assert.deepEqual(plain(scheduler.snapshot().queued), {
    T1: ["t1-first"],
    T2: ["t2-hi-1", "t2-hi-2", "t2-low"],
    T3: ["t3-a"],
  });

  await idle.drainAll();

  assert.deepEqual(order, ["t1-first", "t2-hi-1", "t1-late", "t2-hi-2", "t2-low", "t3-a"]);
  assert.deepEqual(plain(scheduler.snapshot().queued), { T1: [], T2: [], T3: [] });
  scheduler.dispose();
  return { ok: true, order };
}

async function testSingleSlotConcurrencyAndIdleYield() {
  const { runtime } = loadRuntime();
  const idle = createFakeIdleQueue();
  const doc = createFakeDocument("visible");
  const scheduler = runtime.createWarmupScheduler({
    whenIdle: idle.whenIdle,
    document: doc,
  });

  let active = 0;
  let maxActive = 0;
  /** @type {Array<() => void>} */
  const resolvers = [];
  const started = [];

  for (const id of ["a", "b", "c"]) {
    scheduler.registerWarmup("T2", id, () => {
      active += 1;
      maxActive = Math.max(maxActive, active);
      started.push(id);
      return new Promise((resolve) => {
        resolvers.push(() => {
          active -= 1;
          resolve();
        });
      });
    });
  }

  // First idle turn starts only "a".
  assert.equal(idle.pending().length, 1);
  assert.equal(idle.runNext(), true);
  assert.deepEqual(started, ["a"]);
  assert.equal(scheduler.snapshot().running, "a");
  assert.equal(idle.pending().length, 0);

  // While "a" is running, registering another task must NOT dispatch concurrently.
  scheduler.registerWarmup("T1", "urgent", () => {
    active += 1;
    maxActive = Math.max(maxActive, active);
    started.push("urgent");
    active -= 1;
  });
  assert.equal(idle.pending().length, 0);
  assert.deepEqual(started, ["a"]);

  // Finishing "a" schedules a fresh idle turn (does not run synchronously).
  resolvers.shift()();
  await flushMicrotasks();
  assert.equal(scheduler.snapshot().running, null);
  assert.equal(idle.pending().length, 1);
  assert.deepEqual(started, ["a"]);

  // Next idle turn runs "urgent" (T1 jumped ahead of "b" and "c").
  assert.equal(idle.runNext(), true);
  await flushMicrotasks();
  assert.deepEqual(started, ["a", "urgent"]);
  assert.equal(idle.pending().length, 1);

  // Next idle turn runs "b", then after resolve runs "c".
  assert.equal(idle.runNext(), true);
  assert.deepEqual(started, ["a", "urgent", "b"]);
  resolvers.shift()();
  await flushMicrotasks();
  assert.equal(idle.runNext(), true);
  assert.deepEqual(started, ["a", "urgent", "b", "c"]);
  resolvers.shift()();
  await flushMicrotasks();

  assert.equal(maxActive, 1);
  assert.equal(idle.pending().length, 0);
  scheduler.dispose();
  return { ok: true, maxActive, started };
}

async function testIdempotentReplacementAndCancelHandles() {
  const { runtime } = loadRuntime();
  const idle = createFakeIdleQueue();
  const doc = createFakeDocument("visible");
  const scheduler = runtime.createWarmupScheduler({
    whenIdle: idle.whenIdle,
    document: doc,
  });

  const ran = [];
  const cancelOld = scheduler.registerWarmup("T3", "dup", () => {
    ran.push("old");
  });
  const cancelNew = scheduler.registerWarmup("T1", "dup", () => {
    ran.push("new");
  });

  // Only one entry exists and it moved to T1.
  assert.deepEqual(plain(scheduler.snapshot().queued), { T1: ["dup"], T2: [], T3: [] });

  // Stale cancel handle must NOT cancel the replacement.
  cancelOld();
  assert.deepEqual(plain(scheduler.snapshot().queued), { T1: ["dup"], T2: [], T3: [] });

  // Already-aborted caller signal must not enqueue.
  const preAborted = new AbortController();
  preAborted.abort();
  scheduler.registerWarmup(
    "T1",
    "never",
    () => {
      ran.push("never");
    },
    { signal: preAborted.signal },
  );
  assert.deepEqual(plain(scheduler.snapshot().queued), { T1: ["dup"], T2: [], T3: [] });

  // Caller AbortSignal cancels pending task.
  const liveAbort = new AbortController();
  scheduler.registerWarmup(
    "T2",
    "abort-me",
    () => {
      ran.push("abort-me");
    },
    { signal: liveAbort.signal },
  );
  assert.deepEqual(plain(scheduler.snapshot().queued), { T1: ["dup"], T2: ["abort-me"], T3: [] });
  liveAbort.abort();
  assert.deepEqual(plain(scheduler.snapshot().queued), { T1: ["dup"], T2: [], T3: [] });

  await idle.drainAll();
  assert.deepEqual(ran, ["new"]);

  // Cancel handle aborts a running task too.
  let runningAborted = false;
  let releaseRunning = () => {};
  const cancelRunning = scheduler.registerWarmup("T2", "in-flight", ({ signal }) => {
    signal.addEventListener("abort", () => {
      runningAborted = true;
    });
    return new Promise((resolve) => {
      releaseRunning = resolve;
    });
  });
  assert.equal(idle.runNext(), true);
  assert.equal(scheduler.snapshot().running, "in-flight");
  cancelRunning();
  assert.equal(runningAborted, true);
  releaseRunning();
  await flushMicrotasks();

  // Calling cancelNew after completion is a safe no-op.
  cancelNew();
  scheduler.dispose();
  return { ok: true, ran, runningAborted };
}

async function testPausePreemptionGenerationAndHardFlag() {
  const { runtime } = loadRuntime();
  const idle = createFakeIdleQueue();
  const clock = createFakeClock();
  const doc = createFakeDocument("visible");
  const scheduler = runtime.createWarmupScheduler({
    whenIdle: idle.whenIdle,
    document: doc,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
  });

  assert.equal(scheduler.generation(), 0);
  assert.equal(scheduler.isPaused(), false);

  // 1) In-flight T2 task is immediately aborted on soft pause.
  let t2Aborted = false;
  let t2Gen = -1;
  let releaseT2 = () => {};
  scheduler.registerWarmup("T2", "t2-task", ({ signal, generation }) => {
    t2Gen = generation;
    signal.addEventListener("abort", () => {
      t2Aborted = true;
    });
    return new Promise((resolve) => {
      releaseT2 = resolve;
    });
  });
  scheduler.registerWarmup("T3", "t3-queued", () => {});

  assert.equal(idle.runNext(), true);
  assert.equal(t2Gen, 0);
  assert.equal(t2Aborted, false);

  const g1 = scheduler.pauseForNavigation("click");
  assert.equal(g1, 1);
  assert.equal(scheduler.generation(), 1);
  assert.equal(scheduler.isPaused(), true);
  assert.equal(scheduler.snapshot().paused, true);
  assert.equal(t2Aborted, true);

  releaseT2();
  await flushMicrotasks();
  // Queued T3 must not be scheduled while paused.
  assert.equal(idle.pending().length, 0);

  scheduler.resumeWhenIdle();
  assert.equal(scheduler.isPaused(), false);

  // 2) In-flight T3 task is immediately aborted on soft pause.
  let t3Aborted = false;
  let releaseT3 = () => {};
  scheduler.registerWarmup("T3", "t3-queued", ({ signal }) => {
    signal.addEventListener("abort", () => {
      t3Aborted = true;
    });
    return new Promise((resolve) => {
      releaseT3 = resolve;
    });
  });
  assert.equal(idle.runNext(), true);
  const g2 = scheduler.pauseForNavigation("tab-switch");
  assert.equal(g2, 2);
  assert.equal(t3Aborted, true);
  releaseT3();
  await flushMicrotasks();
  scheduler.resumeWhenIdle();

  // 3) In-flight T1 task is NOT aborted on soft pause, but next T1 waits for resume.
  let t1SoftAborted = false;
  let t1NextRan = false;
  let releaseT1Soft = () => {};
  scheduler.registerWarmup("T1", "t1-soft", ({ signal }) => {
    signal.addEventListener("abort", () => {
      t1SoftAborted = true;
    });
    return new Promise((resolve) => {
      releaseT1Soft = resolve;
    });
  });
  scheduler.registerWarmup("T1", "t1-next", () => {
    t1NextRan = true;
  });
  assert.equal(idle.runNext(), true);
  const g3 = scheduler.pauseForNavigation("soft-nav");
  assert.equal(g3, 3);
  assert.equal(t1SoftAborted, false);

  releaseT1Soft();
  await flushMicrotasks();
  assert.equal(t1NextRan, false);
  assert.equal(idle.pending().length, 0);

  scheduler.resumeWhenIdle();
  await idle.drainAll();
  assert.equal(t1NextRan, true);

  // 4) In-flight T1 task IS aborted when `hard: true`.
  let t1HardAborted = false;
  let releaseT1Hard = () => {};
  scheduler.registerWarmup("T1", "t1-hard", ({ signal }) => {
    signal.addEventListener("abort", () => {
      t1HardAborted = true;
    });
    return new Promise((resolve) => {
      releaseT1Hard = resolve;
    });
  });
  assert.equal(idle.runNext(), true);
  const g4 = scheduler.pauseForNavigation("root-swap", { hard: true });
  assert.equal(g4, 4);
  assert.equal(t1HardAborted, true);
  releaseT1Hard();
  await flushMicrotasks();

  scheduler.dispose();
  return {
    ok: true,
    generations: [g1, g2, g3, g4],
    t2Aborted,
    t3Aborted,
    t1SoftAborted,
    t1HardAborted,
  };
}

async function testVisibilityGating() {
  const { runtime } = loadRuntime();
  const idle = createFakeIdleQueue();
  const doc = createFakeDocument("hidden");
  const scheduler = runtime.createWarmupScheduler({
    whenIdle: idle.whenIdle,
    document: doc,
  });

  const ran = [];
  assert.equal(scheduler.isPaused(), true);
  scheduler.registerWarmup("T1", "hidden-t1", () => {
    ran.push("hidden-t1");
  });
  scheduler.registerWarmup("T2", "hidden-t2", () => {
    ran.push("hidden-t2");
  });
  assert.equal(idle.pending().length, 0);
  await idle.drainAll();
  assert.deepEqual(ran, []);

  // Returning to visible resumes automatically.
  doc.visibilityState = "visible";
  doc.dispatch("visibilitychange");
  assert.equal(scheduler.isPaused(), false);
  assert.equal(idle.pending().length, 1);

  // Hiding again before the idle turn runs cancels dispatch.
  doc.visibilityState = "hidden";
  doc.dispatch("visibilitychange");
  assert.equal(scheduler.isPaused(), true);
  assert.equal(idle.pending().length, 0);
  await idle.drainAll();
  assert.deepEqual(ran, []);

  // Visible again drains both in tier order.
  doc.visibilityState = "visible";
  doc.dispatch("visibilitychange");
  await idle.drainAll();
  assert.deepEqual(ran, ["hidden-t1", "hidden-t2"]);

  // Transitioning to hidden aborts a running T2 task immediately.
  let hiddenT2Aborted = false;
  let releaseHiddenT2 = () => {};
  scheduler.registerWarmup("T2", "running-t2", ({ signal }) => {
    signal.addEventListener("abort", () => {
      hiddenT2Aborted = true;
    });
    return new Promise((resolve) => {
      releaseHiddenT2 = resolve;
    });
  });
  assert.equal(idle.runNext(), true);
  doc.visibilityState = "hidden";
  doc.dispatch("visibilitychange");
  assert.equal(hiddenT2Aborted, true);
  releaseHiddenT2();
  await flushMicrotasks();

  // Transitioning to hidden aborts a running T3 task immediately.
  doc.visibilityState = "visible";
  doc.dispatch("visibilitychange");
  let hiddenT3Aborted = false;
  let releaseHiddenT3 = () => {};
  scheduler.registerWarmup("T3", "running-t3", ({ signal }) => {
    signal.addEventListener("abort", () => {
      hiddenT3Aborted = true;
    });
    return new Promise((resolve) => {
      releaseHiddenT3 = resolve;
    });
  });
  assert.equal(idle.runNext(), true);
  doc.visibilityState = "hidden";
  doc.dispatch("visibilitychange");
  assert.equal(hiddenT3Aborted, true);
  releaseHiddenT3();
  await flushMicrotasks();

  // Transitioning to hidden leaves an in-flight T1 task alone, pausing only subsequent dispatch.
  doc.visibilityState = "visible";
  doc.dispatch("visibilitychange");
  let hiddenT1Aborted = false;
  let queuedT1AfterHideRan = false;
  let releaseHiddenT1 = () => {};
  scheduler.registerWarmup("T1", "running-t1", ({ signal }) => {
    signal.addEventListener("abort", () => {
      hiddenT1Aborted = true;
    });
    return new Promise((resolve) => {
      releaseHiddenT1 = resolve;
    });
  });
  scheduler.registerWarmup("T1", "queued-t1-after-hide", () => {
    queuedT1AfterHideRan = true;
  });
  assert.equal(idle.runNext(), true);
  doc.visibilityState = "hidden";
  doc.dispatch("visibilitychange");
  assert.equal(hiddenT1Aborted, false);
  releaseHiddenT1();
  await flushMicrotasks();
  assert.equal(queuedT1AfterHideRan, false);
  assert.equal(idle.pending().length, 0);

  doc.visibilityState = "visible";
  doc.dispatch("visibilitychange");
  await idle.drainAll();
  assert.equal(queuedT1AfterHideRan, true);

  scheduler.dispose();
  return { ok: true, ran, hiddenT2Aborted, hiddenT3Aborted, hiddenT1Aborted };
}

async function testSyncWhenIdleReentrancy() {
  const { runtime } = loadRuntime();
  const doc = createFakeDocument("visible");
  let syncCalls = 0;
  let cancelCalls = 0;
  const scheduler = runtime.createWarmupScheduler({
    whenIdle(callback) {
      syncCalls += 1;
      callback();
      return () => {
        cancelCalls += 1;
      };
    },
    document: doc,
  });

  let active = 0;
  let maxActive = 0;
  const ran = [];
  /** @type {Array<() => void>} */
  const releases = [];

  for (const [tier, id] of [
    ["T1", "sync-1"],
    ["T2", "sync-2"],
    ["T3", "sync-3"],
  ]) {
    scheduler.registerWarmup(tier, id, () => {
      active += 1;
      maxActive = Math.max(maxActive, active);
      ran.push(id);
      return new Promise((resolve) => {
        releases.push(() => {
          active -= 1;
          resolve();
        });
      });
    });
  }

  // First task started synchronously on registration; remaining two stay queued until it settles.
  assert.deepEqual(ran, ["sync-1"]);
  assert.equal(scheduler.snapshot().running, "sync-1");
  assert.deepEqual(plain(scheduler.snapshot().queued), {
    T1: [],
    T2: ["sync-2"],
    T3: ["sync-3"],
  });

  while (releases.length > 0) {
    releases.shift()();
    await flushMicrotasks();
  }

  assert.deepEqual(ran, ["sync-1", "sync-2", "sync-3"]);
  assert.equal(maxActive, 1);
  assert.equal(scheduler.snapshot().running, null);
  assert.equal(cancelCalls, 0);
  scheduler.dispose();
  return { ok: true, ran, maxActive, syncCalls, cancelCalls };
}

async function testCancelScope() {
  const { runtime } = loadRuntime();
  const idle = createFakeIdleQueue();
  const doc = createFakeDocument("visible");
  const scheduler = runtime.createWarmupScheduler({
    whenIdle: idle.whenIdle,
    document: doc,
  });

  let runningGitAborted = false;
  let releaseRunningGit = () => {};
  const ran = [];

  scheduler.registerWarmup(
    "T2",
    "git-running",
    ({ signal }) => {
      signal.addEventListener("abort", () => {
        runningGitAborted = true;
      });
      return new Promise((resolve) => {
        releaseRunningGit = resolve;
      });
    },
    { scope: "panel:git" },
  );
  scheduler.registerWarmup("T2", "git-sub", () => ran.push("git-sub"), { scope: "panel:git:sub" });
  scheduler.registerWarmup("T2", "pull-1", () => ran.push("pull-1"), { scope: "pull:1" });
  scheduler.registerWarmup("T2", "pull-12", () => ran.push("pull-12"), { scope: "pull:12" });
  scheduler.registerWarmup("T3", "route-a", () => ran.push("route-a"), {
    scope: "route:/view/a.md",
  });
  scheduler.registerWarmup("T3", "keep", () => ran.push("keep"), { scope: "other" });

  // Start git-running.
  assert.equal(idle.runNext(), true);
  assert.equal(scheduler.snapshot().running, "git-running");

  // cancelScope("panel:git") aborts running git-running and removes panel:git:sub.
  scheduler.cancelScope("panel:git");
  assert.equal(runningGitAborted, true);
  releaseRunningGit();
  await flushMicrotasks();

  // cancelScope("pull:1") must NOT match "pull:12".
  scheduler.cancelScope("pull:1");
  // cancelScope("route:/view/") removes prefix match "route:/view/a.md".
  scheduler.cancelScope("route:/view/");

  assert.deepEqual(plain(scheduler.snapshot().queued), {
    T1: [],
    T2: ["pull-12"],
    T3: ["keep"],
  });

  await idle.drainAll();
  assert.deepEqual(ran, ["pull-12", "keep"]);
  scheduler.dispose();
  return { ok: true, runningGitAborted, ran };
}

async function testPauseSafetyWatchdog() {
  const { runtime } = loadRuntime();
  assert.equal(runtime.PAUSE_SAFETY_MS, 1500);
  const idle = createFakeIdleQueue();
  const clock = createFakeClock();
  const doc = createFakeDocument("visible");
  const scheduler = runtime.createWarmupScheduler({
    whenIdle: idle.whenIdle,
    document: doc,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
  });

  const ran = [];
  scheduler.registerWarmup("T2", "after-watchdog", () => {
    ran.push("after-watchdog");
  });

  scheduler.pauseForNavigation("abandoned-1");
  assert.equal(scheduler.isPaused(), true);
  clock.advance(1000);
  assert.equal(scheduler.isPaused(), true);

  // A second pause resets the watchdog deadline by another PAUSE_SAFETY_MS.
  scheduler.pauseForNavigation("abandoned-2");
  clock.advance(1000); // 2000ms since pause 1, but only 1000ms since pause 2.
  assert.equal(scheduler.isPaused(), true);
  assert.deepEqual(ran, []);

  clock.advance(499);
  assert.equal(scheduler.isPaused(), true);
  clock.advance(1);
  assert.equal(scheduler.isPaused(), false);
  assert.equal(idle.pending().length, 1);

  await idle.drainAll();
  assert.deepEqual(ran, ["after-watchdog"]);
  scheduler.dispose();
  return { ok: true, ran };
}

async function testT4InteractivePreemptionAndListeners() {
  const { runtime } = loadRuntime();
  const idle = createFakeIdleQueue();
  const clock = createFakeClock();
  const doc = createFakeDocument("visible");
  const scheduler = runtime.createWarmupScheduler({
    whenIdle: idle.whenIdle,
    document: doc,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
  });

  // Verify capture + passive listener registration on document.
  const pointerListener = doc.listeners.find((l) => l.type === "pointerdown");
  const keyListener = doc.listeners.find((l) => l.type === "keydown");
  const visListener = doc.listeners.find((l) => l.type === "visibilitychange");
  assert.ok(pointerListener?.options.capture && pointerListener.options.passive);
  assert.ok(keyListener?.options.capture && keyListener.options.passive);
  assert.ok(visListener);

  const makeTarget = (matchedSelector) => ({
    closest(selector) {
      return matchedSelector && selector.includes(matchedSelector)
        ? { selector: matchedSelector }
        : null;
    },
  });

  // Non-interactive target does not pause.
  doc.dispatch("pointerdown", { button: 0, target: makeTarget(null) });
  assert.equal(scheduler.isPaused(), false);
  assert.equal(scheduler.generation(), 0);

  // Right-click on interactive target does not pause.
  doc.dispatch("pointerdown", { button: 2, target: makeTarget(".tree-item") });
  assert.equal(scheduler.isPaused(), false);
  assert.equal(scheduler.generation(), 0);

  // Modifier-only keydown and modified chords on interactive target do not pause.
  doc.dispatch("keydown", { key: "Shift", target: makeTarget(".tree-item") });
  doc.dispatch("keydown", { key: "r", metaKey: true, target: makeTarget(".tree-item") });
  doc.dispatch("keydown", { key: "n", ctrlKey: true, target: makeTarget(".git-graph-row") });
  doc.dispatch("keydown", { key: "ArrowDown", altKey: true, target: makeTarget(".tab-btn") });
  assert.equal(scheduler.isPaused(), false);
  assert.equal(scheduler.generation(), 0);

  // Primary pointerdown on every required interactive nav selector preempts immediately.
  const requiredSelectors = [
    ".tab-btn",
    ".view-tab",
    ".tree-item",
    ".header-path",
    ".mb-object-item",
    ".github-pulls-row",
    ".github-issues-row",
    ".github-stack-row",
    "[data-stack]",
    ".git-commit-row",
    ".git-graph-row",
    "#settings-btn",
  ];
  for (const sel of requiredSelectors) {
    const beforeGen = scheduler.generation();
    doc.dispatch("pointerdown", { button: 0, target: makeTarget(sel) });
    assert.equal(scheduler.isPaused(), true, `expected pause on pointerdown for ${sel}`);
    assert.equal(scheduler.generation(), beforeGen + 1);
    scheduler.resumeWhenIdle();
    assert.equal(scheduler.isPaused(), false);
  }

  // Capture-phase pointerdown pauses synchronously but defers T2 abort via microtask
  // so element-level bubble handlers can join a ref-counted SharedFlight before abort.
  let sharedFlightWaiters = 0;
  let sharedFlightAborted = false;
  let t2SignalAborted = false;
  let releaseJoinedT2 = () => {};
  scheduler.registerWarmup("T2", "t2-shared-flight", ({ signal }) => {
    sharedFlightWaiters += 1;
    signal.addEventListener("abort", () => {
      t2SignalAborted = true;
      sharedFlightWaiters -= 1;
      if (sharedFlightWaiters === 0) {
        sharedFlightAborted = true;
      }
    });
    return new Promise((resolve) => {
      releaseJoinedT2 = resolve;
    });
  });
  assert.equal(idle.runNext(), true);
  doc.dispatch("pointerdown", { button: 0, target: makeTarget(".git-graph-row") });
  // Immediately after capture listener: paused is true, but abort is deferred!
  assert.equal(scheduler.isPaused(), true);
  assert.equal(t2SignalAborted, false, "capture pointerdown must defer abort to a microtask");
  // Bubble handler runs synchronously during the same event dispatch and joins the flight.
  sharedFlightWaiters += 1;
  await flushMicrotasks();
  // After microtask flush: T2 signal aborted (dropping warmup waiter), but SharedFlight survived!
  assert.equal(t2SignalAborted, true);
  assert.equal(sharedFlightWaiters, 1);
  assert.equal(sharedFlightAborted, false);
  releaseJoinedT2();
  await flushMicrotasks();
  scheduler.resumeWhenIdle();

  // If a bubble handler resumes synchronously before the microtask, abort does not fire.
  let resumedBeforeMicrotaskAborted = false;
  let releaseResumedT2 = () => {};
  scheduler.registerWarmup("T2", "t2-resumed", ({ signal }) => {
    signal.addEventListener("abort", () => {
      resumedBeforeMicrotaskAborted = true;
    });
    return new Promise((resolve) => {
      releaseResumedT2 = resolve;
    });
  });
  assert.equal(idle.runNext(), true);
  doc.dispatch("pointerdown", { button: 0, target: makeTarget(".mb-object-item") });
  assert.equal(scheduler.isPaused(), true);
  assert.equal(resumedBeforeMicrotaskAborted, false);
  scheduler.resumeWhenIdle();
  await flushMicrotasks();
  assert.equal(resumedBeforeMicrotaskAborted, false);
  releaseResumedT2();
  await flushMicrotasks();

  // Interactive keydown preempts an in-flight T2 task after microtask deferral.
  let abortedByKey = false;
  let release = () => {};
  scheduler.registerWarmup("T2", "t2-key", ({ signal }) => {
    signal.addEventListener("abort", () => {
      abortedByKey = true;
    });
    return new Promise((resolve) => {
      release = resolve;
    });
  });
  assert.equal(idle.runNext(), true);
  doc.dispatch("keydown", { key: "Enter", target: makeTarget(".git-graph-row") });
  assert.equal(scheduler.isPaused(), true);
  assert.equal(abortedByKey, false, "capture keydown must defer abort to a microtask");
  await flushMicrotasks();
  assert.equal(abortedByKey, true);
  release();
  await flushMicrotasks();

  // dispose() removes all 3 listeners cleanly.
  scheduler.dispose();
  assert.equal(doc.listeners.length, 0);
  return {
    ok: true,
    checkedSelectors: requiredSelectors.length,
    abortedByKey,
    sharedFlightAborted,
    resumedBeforeMicrotaskAborted,
  };
}

async function testRetriesAndSingletonAttachment() {
  const { runtime } = loadRuntime();
  const idle = createFakeIdleQueue();
  const doc = createFakeDocument("visible");
  const scheduler = runtime.createWarmupScheduler({
    whenIdle: idle.whenIdle,
    document: doc,
  });

  // Retries on non-abort error up to `retries`.
  let attempts = 0;
  scheduler.registerWarmup(
    "T2",
    "flaky",
    () => {
      attempts += 1;
      if (attempts < 3) {
        throw new Error(`transient-${attempts}`);
      }
    },
    { retries: 2 },
  );
  await idle.drainAll();
  assert.equal(attempts, 3);

  // Aborted task does NOT retry.
  let abortAttempts = 0;
  scheduler.registerWarmup(
    "T2",
    "abort-no-retry",
    ({ signal }) => {
      abortAttempts += 1;
      return new Promise((_, reject) => {
        signal.addEventListener("abort", () => {
          const err = new Error("aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    },
    { retries: 3 },
  );
  assert.equal(idle.runNext(), true);
  scheduler.pauseForNavigation("preempt");
  await flushMicrotasks();
  scheduler.resumeWhenIdle();
  await idle.drainAll();
  assert.equal(abortAttempts, 1);

  const genBeforeReset = scheduler.generation();
  scheduler.reset();
  assert.equal(scheduler.generation(), genBeforeReset + 1);
  assert.deepEqual(plain(scheduler.snapshot().queued), { T1: [], T2: [], T3: [] });
  scheduler.dispose();

  // Verify browser singleton mounts onto pre-existing window.metabrowser.warmup.
  const fakeMb = { whenIdle: idle.whenIdle };
  const attached = loadRuntime(fakeMb);
  assert.equal(attached.window.metabrowser.warmup, attached.runtime.shell());
  assert.equal(typeof attached.window.metabrowser.warmup.registerWarmup, "function");
  attached.window.metabrowser.warmup.dispose();

  return { ok: true, attempts, abortAttempts, singletonAttached: true };
}

async function testGitPanelWarmupIntegration() {
  const SHA_1 = "11".repeat(20);
  const SHA_2 = "22".repeat(20);
  const SHA_3 = "33".repeat(20);
  const commits = [
    {
      id: SHA_1,
      short_id: SHA_1.slice(0, 7),
      parent_ids: [SHA_2],
      subject: "feat: head commit",
      author: { name: "Ada", email: "ada@example.com" },
      committed_at: 1_700_000_003,
      refs: [{ name: "main", kind: "head", is_head: true, id: SHA_1 }],
    },
    {
      id: SHA_2,
      short_id: SHA_2.slice(0, 7),
      parent_ids: [SHA_3],
      subject: "fix: second commit",
      author: { name: "Ada", email: "ada@example.com" },
      committed_at: 1_700_000_002,
      refs: [],
    },
    {
      id: SHA_3,
      short_id: SHA_3.slice(0, 7),
      parent_ids: [],
      subject: "docs: third commit",
      author: { name: "Ada", email: "ada@example.com" },
      committed_at: 1_700_000_001,
      refs: [],
    },
  ];
  const makeDetail = (commit) => ({
    is_repo: true,
    commit,
    body: "",
    stats: {
      files_changed: 1,
      files_added: 0,
      files_deleted: 0,
      files_modified: 1,
      additions: 4,
      deletions: 1,
    },
    files: [],
    files_truncated: false,
  });
  const detailsBySha = new Map(commits.map((c) => [c.id, makeDetail(c)]));

  const document = new FakeDocument();
  document.visibilityState = "visible";
  document.createElementNS = (_ns, tag) => document.createElement(tag);
  const treeContent = element(document, "div", { id: "tree-content" });
  treeContent.scrollTop = 0;
  treeContent.clientHeight = 600;
  // Commits tab starts hidden (Files tab is active) so scheduleIdleWarmup runs.
  const tabGit = element(document, "div", { id: "tab-git", "data-tab-content": "git" });
  tabGit.style.display = "none";
  const preview = element(document, "div", { id: "preview-pane", class: "preview-pane" });
  treeContent.append(tabGit);
  document.body.append(treeContent, preview);

  const idle = createFakeIdleQueue();
  const detailFetchCounts = new Map();
  let sha1SizeDeferred = null;
  let sha1ComparisonDeferred = null;
  let sha2DetailDeferred = null;
  let sha2ComparisonSignal = null;
  let releaseSha2Comparison = null;
  let sha2ComparisonCall = 0;
  let sha3ComparisonSignal = null;
  let releaseSha3Comparison = null;
  let sha3ComparisonCall = 0;

  const listeners = new Map();
  const sandbox = {
    AbortController,
    Array,
    CustomEvent: class CustomEvent {
      constructor(type, init = {}) {
        this.type = type;
        this.detail = init.detail;
      }
    },
    Date,
    Element: FakeElement,
    Error,
    HTMLElement: FakeElement,
    Map,
    Number,
    Object,
    Promise,
    Set,
    String,
    TypeError,
    URL,
    URLSearchParams,
    clearTimeout,
    console,
    document,
    history: { state: null, pushState() {}, replaceState() {} },
    location: {
      pathname: "/view/",
      search: "",
      hash: "",
      href: "http://localhost/view/",
    },
    performance: { now: () => Date.now() },
    queueMicrotask,
    setTimeout,
    addEventListener(type, fn) {
      if (!listeners.has(type)) {
        listeners.set(type, new Set());
      }
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    dispatchEvent(event) {
      for (const fn of [...(listeners.get(event.type) ?? [])]) {
        fn(event);
      }
      return true;
    },
    METABROWSER_SOURCE_KIND: "filesystem",
    METABROWSER_SETTINGS: {
      CAPABILITIES: { active_content: false, mutations: false },
      GIT_HOVER_DEBOUNCE_MS: 0,
    },
    fetch: async (url) => {
      const parsed = new URL(String(url), "http://localhost");
      const p = parsed.pathname;
      if (p === "/api/git/repo") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            head: { revision: SHA_1, ref: "main", unborn: false },
          }),
        };
      }
      if (p === "/api/git/refs") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            refs: [{ name: "main", kind: "head", is_head: true, id: SHA_1 }],
          }),
        };
      }
      if (p === "/api/git/summary") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            commit_count: commits.length,
            first_commit_at: 1_700_000_000,
          }),
        };
      }
      if (p === "/api/git/contributors") {
        return { ok: true, status: 200, json: async () => ({ contributors: [] }) };
      }
      if (p === "/api/git/log") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            page: 0,
            commits,
            cursor: null,
            scope_fingerprint: "scope-1",
            graph_checkpoint: {
              version: 1,
              scope_fingerprint: "scope-1",
              head_revision: SHA_1,
              color_index: 0,
              prior_swimlanes: [],
            },
          }),
        };
      }
      if (p.startsWith("/api/git/commit-size/")) {
        const rev = p.slice("/api/git/commit-size/".length);
        if (rev === SHA_1 && sha1SizeDeferred) {
          await sha1SizeDeferred.promise;
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            size: { state: "measured", pushed_bytes: 100, diff_bytes: 200, commits: 1 },
          }),
        };
      }
      if (p.startsWith("/api/git/commit/")) {
        const rev = p.slice("/api/git/commit/".length);
        detailFetchCounts.set(rev, (detailFetchCounts.get(rev) ?? 0) + 1);
        if (rev === SHA_2 && sha2DetailDeferred) {
          const payload = await sha2DetailDeferred.promise;
          return { ok: true, status: 200, json: async () => payload };
        }
        return { ok: true, status: 200, json: async () => detailsBySha.get(rev) ?? null };
      }
      return { ok: false, status: 404, json: async () => ({}) };
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);

  // Install minimal window.metabrowser before warmup-scheduler.js so singleton attaches cleanly.
  sandbox.metabrowser = {
    whenIdle: idle.whenIdle,
    icons: { copy: "<svg></svg>" },
    delegateOwnerAttribute: () => "",
    ensureAsset: async () => {},
    ensureKindAssets: async () => {},
    loadKpressAssets: async () => {},
    loadRepositoryLinks: async () => null,
    previewLink() {},
    disposePreviews() {},
    decorateExternalLink() {},
    actorIdentityHtml: (name) => `<span>${name}</span>`,
    getRegisteredView: () => ({
      render: async () => ({ dispose() {} }),
      preloadChanges: async () => {},
    }),
    fetchPluginData: async (_plugin, _route, params, opts) => {
      if (params?.revision === SHA_1 && sha1ComparisonDeferred) {
        await sha1ComparisonDeferred.promise;
        return { files: [] };
      }
      if (params?.revision === SHA_2) {
        sha2ComparisonCall += 1;
        if (sha2ComparisonCall === 1) {
          sha2ComparisonSignal = opts?.signal ?? null;
          return new Promise((resolve, reject) => {
            releaseSha2Comparison = () => resolve({ files: [] });
            opts?.signal?.addEventListener("abort", () => {
              const err = new Error("aborted");
              err.name = "AbortError";
              reject(err);
            });
          });
        }
      }
      if (params?.revision === SHA_3) {
        sha3ComparisonCall += 1;
        if (sha3ComparisonCall === 1) {
          sha3ComparisonSignal = opts?.signal ?? null;
          return new Promise((resolve, reject) => {
            releaseSha3Comparison = () => resolve({ files: [] });
            opts?.signal?.addEventListener("abort", () => {
              const err = new Error("aborted");
              err.name = "AbortError";
              reject(err);
            });
          });
        }
      }
      return { files: [] };
    },
    mountRefMenus: () => () => {},
    refChipHtml: (name) => `<span>${name}</span>`,
    mountCounterpart: () => Promise.resolve(),
    titleNodes: (title) => [title],
    shortCommit: (sha) => sha.slice(0, 7),
    changeLine: () => ({ parts: [] }),
    changeLineNodes: () => [],
    changeSizeLine: () => ({}),
    changeSizeLineNodes: () => [],
    changeSizeLineHtml: () => "<span></span>",
    escapeHtml: (s) => String(s),
    tooltip: { show() {}, hide() {} },
  };

  vm.runInContext(navigationSource, sandbox, { filename: "navigation.js" });
  vm.runInContext(formattersSource, sandbox, { filename: "formatters.js" });
  vm.runInContext(schedulerSource, sandbox, { filename: "warmup-scheduler.js" });
  vm.runInContext(gitGraphSource, sandbox, { filename: "git-graph.js" });
  vm.runInContext(gitHistoryWindowSource, sandbox, { filename: "git-history-window.js" });
  vm.runInContext(gitPanelSource, sandbox, { filename: "git-panel.js" });

  let claimSeq = 0;
  let activeClaim = 0;
  sandbox.MetabrowserShell = {
    registerNavPanel() {},
    removeNavPanel() {},
    activateNavPanel() {},
    rememberMainTabAddress() {},
    isGitHistoryLanding: () => false,
    rereadFiles: async () => {},
    sourceFreshness: async () => null,
    claimPreview() {
      claimSeq += 1;
      activeClaim = claimSeq;
      return activeClaim;
    },
    isPreviewClaimCurrent(claim) {
      return claim === activeClaim;
    },
    beginPreviewNavigation() {},
    endPreviewNavigation() {},
    renderPreviewHtml(html) {
      preview.innerHTML = html;
      return true;
    },
    renderPreviewNode() {
      return true;
    },
    stagePreviewNode() {
      return () => {};
    },
    escapeHtml: (s) => String(s),
  };

  const warmup = sandbox.metabrowser.warmup;
  assert.ok(warmup, "window.metabrowser.warmup must attach");

  await sandbox.MetabrowserGitPanel.init();
  await flushMicrotasks();

  // T1 "git:head-and-log" must be queued in T1 (not T2/T3).
  assert.deepEqual(plain(warmup.snapshot().queued), {
    T1: ["git:head-and-log"],
    T2: [],
    T3: [],
  });

  // Defer SHA_1 comparison and size to verify runIdleWarmup holds T1 slot until settled.
  let resolveSha1Comparison = () => {};
  sha1ComparisonDeferred = {
    promise: new Promise((resolve) => {
      resolveSha1Comparison = resolve;
    }),
  };
  let resolveSha1Size = () => {};
  sha1SizeDeferred = {
    promise: new Promise((resolve) => {
      resolveSha1Size = resolve;
    }),
  };

  // Drain T1 -> must hold single concurrency slot while HEAD comparison & size are pending.
  assert.equal(idle.runNext(), true);
  await flushMicrotasks(12);
  assert.equal(
    warmup.snapshot().running,
    "git:head-and-log",
    "T1 runIdleWarmup must hold single-slot concurrency while HEAD comparison & size are in flight",
  );
  assert.deepEqual(plain(warmup.snapshot().queued), { T1: [], T2: [], T3: [] });

  resolveSha1Comparison();
  await flushMicrotasks(8);
  assert.equal(
    warmup.snapshot().running,
    "git:head-and-log",
    "T1 runIdleWarmup must still hold slot while HEAD commit-size fetch is in flight",
  );

  resolveSha1Size();
  await flushMicrotasks(12);
  assert.equal(warmup.snapshot().running, null);
  assert.deepEqual(plain(warmup.snapshot().queued), {
    T1: [],
    T2: ["git:commits-batch"],
    T3: [],
  });

  // Defer SHA_2 detail + comparison so we can preempt mid-flight!
  let resolveSha2Detail = () => {};
  sha2DetailDeferred = {
    promise: new Promise((resolve) => {
      resolveSha2Detail = resolve;
    }),
  };

  // Start T2 "git:commits-batch" warming SHA_2.
  assert.equal(idle.runNext(), true);
  await flushMicrotasks(6);
  assert.equal(warmup.snapshot().running, "git:commits-batch");
  assert.equal(detailFetchCounts.get(SHA_2), 1);
  assert.ok(sha2ComparisonSignal, "T2 comparison fetch must receive coordinator AbortSignal");
  assert.equal(sha2ComparisonSignal.aborted, false);

  // T4 preemption aborts the T2 comparison signal immediately while keeping detailInFlight alive!
  warmup.pauseForNavigation("t4:pointerdown");
  assert.equal(sha2ComparisonSignal.aborted, true);
  assert.equal(warmup.isPaused(), true);

  // Clicking SHA_2 joins the already-in-flight detail fetch (still only 1 fetch for SHA_2!).
  tabGit.style.display = "";
  const selectPromise = sandbox.MetabrowserGitPanel.prefetchCommit(SHA_2);
  await flushMicrotasks(4);
  assert.equal(
    detailFetchCounts.get(SHA_2),
    1,
    "clicking/prefetching commit mid-warm must join detailInFlight without duplicate fetch",
  );

  resolveSha2Detail(detailsBySha.get(SHA_2));
  releaseSha2Comparison?.();
  await selectPromise;
  await flushMicrotasks(8);
  warmup.resumeWhenIdle();

  // Verify scheduleHover joins an in-flight T2 SharedComparisonFlight BEFORE pausing warmup!
  const rows = tabGit.querySelectorAll(".git-graph-row");
  const row2 = rows.find((el) => el.dataset?.revision === SHA_2);
  const row3 = rows.find((el) => el.dataset?.revision === SHA_3);
  assert.ok(row2, "expected rendered commit row for SHA_2");
  assert.ok(row3, "expected rendered commit row for SHA_3");
  // Select SHA_2 so git-panel schedules adjacent neighbor SHA_3 in T2 "git:commits-batch".
  warmup.cancelScope("panel:git");
  row2.dispatchEvent({ type: "click" });
  await flushMicrotasks(12);
  await new Promise((resolve) => setTimeout(resolve, 25));
  await flushMicrotasks(8);
  assert.equal(warmup.isPaused(), false);
  // Drain T2 "git:commits-batch" scheduled for neighbor SHA_3.
  assert.equal(idle.runNext(), true);
  await flushMicrotasks(8);
  assert.equal(warmup.snapshot().running, "git:commits-batch");
  assert.equal(sha3ComparisonCall, 1);
  assert.ok(sha3ComparisonSignal, "T2 SHA_3 comparison must be in flight");
  assert.equal(sha3ComparisonSignal.aborted, false);

  // Hover row3 -> scheduleHover joins SHA_3's SharedComparisonFlight BEFORE pausing warmup!
  const genBeforeHover = warmup.generation();
  row3.dispatchEvent({ type: "mouseenter" });
  await new Promise((resolve) => setTimeout(resolve, 15));
  await flushMicrotasks(8);
  assert.ok(warmup.generation() > genBeforeHover, "hover must pause warmup");
  assert.equal(
    sha3ComparisonSignal.aborted,
    false,
    "scheduleHover must join in-flight T2 SharedComparisonFlight BEFORE pauseForNavigation",
  );
  assert.equal(sha3ComparisonCall, 1, "hover must reuse single shared comparison flight");
  releaseSha3Comparison?.();
  await flushMicrotasks(12);
  assert.equal(warmup.isPaused(), false, "warmup must resume after hover preparation settles");

  // Pointerdown on row3 cancelled via pointercancel must resume warmup immediately.
  const listEl = tabGit.querySelector(".git-graph-list");
  assert.ok(listEl, "expected .git-graph-list");
  listEl.dispatchEvent({ type: "pointerdown", button: 0, target: row3 });
  assert.equal(warmup.isPaused(), true, "pointerdown on commit row must pause warmup");
  sandbox.dispatchEvent({ type: "pointercancel" });
  assert.equal(
    warmup.isPaused(),
    false,
    "pointercancel must resume warmup without waiting for safety watchdog",
  );

  // Clicking a rendered commit row pauses warmup for navigation and resumes once settled.
  const genBeforeClick = warmup.generation();
  row3.dispatchEvent({ type: "click" });
  await flushMicrotasks(12);
  // Let afterNextPaint() / setTimeout settle if any.
  await new Promise((resolve) => setTimeout(resolve, 25));
  await flushMicrotasks(8);
  assert.ok(
    warmup.generation() > genBeforeClick,
    "commit click must pause warmup and advance generation",
  );
  assert.equal(warmup.isPaused(), false, "warmup must resume once commit selection settles");

  warmup.dispose();
  sandbox.MetabrowserGitPanel._internals.teardown();
  return {
    ok: true,
    t1Queued: true,
    t1HeldSlotUntilSettled: true,
    t2QueuedAfterT1: true,
    t2ComparisonAbortedOnT4: sha2ComparisonSignal.aborted,
    sha2DetailFetchCount: detailFetchCounts.get(SHA_2),
    hoverJoinedInFlightComparison: !sha3ComparisonSignal.aborted && sha3ComparisonCall === 1,
    pointerCancelResumed: true,
    commitClickPausedAndResumed: true,
  };
}

async function testGitPanelIdleWarmupSkipsBatchWhenPanelOpenedMidFlight() {
  const SHA_1 = "aa".repeat(20);
  const SHA_2 = "bb".repeat(20);
  const commits = [
    {
      id: SHA_1,
      short_id: SHA_1.slice(0, 7),
      parent_ids: [SHA_2],
      subject: "feat: head",
      author: { name: "Ada", email: "ada@example.com" },
      committed_at: 1_700_000_002,
      refs: [{ name: "main", kind: "head", is_head: true, id: SHA_1 }],
    },
    {
      id: SHA_2,
      short_id: SHA_2.slice(0, 7),
      parent_ids: [],
      subject: "fix: second",
      author: { name: "Ada", email: "ada@example.com" },
      committed_at: 1_700_000_001,
      refs: [],
    },
  ];
  const document = new FakeDocument();
  document.visibilityState = "visible";
  document.createElementNS = (_ns, tag) => document.createElement(tag);
  const treeContent = element(document, "div", { id: "tree-content" });
  treeContent.scrollTop = 0;
  treeContent.clientHeight = 600;
  const tabGit = element(document, "div", { id: "tab-git", "data-tab-content": "git" });
  tabGit.style.display = "none";
  const preview = element(document, "div", { id: "preview-pane", class: "preview-pane" });
  treeContent.append(tabGit);
  document.body.append(treeContent, preview);

  const idle = createFakeIdleQueue();
  let resolveHeadComparison = () => {};
  const headComparisonPromise = new Promise((resolve) => {
    resolveHeadComparison = resolve;
  });

  const sandbox = {
    AbortController,
    Array,
    CustomEvent: class CustomEvent {
      constructor(type, init = {}) {
        this.type = type;
        this.detail = init.detail;
      }
    },
    Date,
    Element: FakeElement,
    Error,
    HTMLElement: FakeElement,
    Map,
    Number,
    Object,
    Promise,
    Set,
    String,
    TypeError,
    URL,
    URLSearchParams,
    clearTimeout,
    console,
    document,
    history: { state: null, pushState() {}, replaceState() {} },
    location: { pathname: "/view/", search: "", hash: "", href: "http://localhost/view/" },
    performance: { now: () => Date.now() },
    queueMicrotask,
    setTimeout,
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent() {
      return true;
    },
    METABROWSER_SOURCE_KIND: "filesystem",
    METABROWSER_SETTINGS: { CAPABILITIES: { active_content: false, mutations: false } },
    fetch: async (url) => {
      const p = new URL(String(url), "http://localhost").pathname;
      if (p === "/api/git/repo") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            head: { revision: SHA_1, ref: "main", unborn: false },
          }),
        };
      }
      if (p === "/api/git/refs") {
        return { ok: true, status: 200, json: async () => ({ refs: [] }) };
      }
      if (p === "/api/git/summary") {
        return {
          ok: true,
          status: 200,
          json: async () => ({ is_repo: true, commit_count: 2, first_commit_at: 1_700_000_000 }),
        };
      }
      if (p === "/api/git/contributors") {
        return { ok: true, status: 200, json: async () => ({ contributors: [] }) };
      }
      if (p === "/api/git/log") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            page: 0,
            commits,
            cursor: null,
            scope_fingerprint: "scope-2",
            graph_checkpoint: {
              version: 1,
              scope_fingerprint: "scope-2",
              head_revision: SHA_1,
              color_index: 0,
              prior_swimlanes: [],
            },
          }),
        };
      }
      if (p.startsWith("/api/git/commit-size/")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            size: { state: "measured", pushed_bytes: 10, diff_bytes: 20, commits: 1 },
          }),
        };
      }
      if (p.startsWith("/api/git/commit/")) {
        const rev = p.slice("/api/git/commit/".length);
        const commit = commits.find((c) => c.id === rev) ?? commits[0];
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            commit,
            body: "",
            stats: {
              files_changed: 1,
              files_added: 0,
              files_deleted: 0,
              files_modified: 1,
              additions: 1,
              deletions: 0,
            },
            files: [],
            files_truncated: false,
          }),
        };
      }
      return { ok: false, status: 404, json: async () => ({}) };
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  sandbox.metabrowser = {
    whenIdle: idle.whenIdle,
    icons: { copy: "<svg></svg>" },
    delegateOwnerAttribute: () => "",
    ensureAsset: async () => {},
    ensureKindAssets: async () => {},
    loadKpressAssets: async () => {},
    loadRepositoryLinks: async () => null,
    previewLink() {},
    disposePreviews() {},
    decorateExternalLink() {},
    actorIdentityHtml: (name) => `<span>${name}</span>`,
    getRegisteredView: () => ({
      render: async () => ({ dispose() {} }),
      preloadChanges: async () => {},
    }),
    fetchPluginData: async (_plugin, _route, params) => {
      if (params?.revision === SHA_1) {
        await headComparisonPromise;
      }
      return { files: [] };
    },
    mountRefMenus: () => () => {},
    refChipHtml: (name) => `<span>${name}</span>`,
    mountCounterpart: () => Promise.resolve(),
    titleNodes: (title) => [title],
    shortCommit: (sha) => sha.slice(0, 7),
    changeLine: () => ({ parts: [] }),
    changeLineNodes: () => [],
    changeSizeLine: () => ({}),
    changeSizeLineNodes: () => [],
    changeSizeLineHtml: () => "<span></span>",
    escapeHtml: (s) => String(s),
    tooltip: { show() {}, hide() {} },
  };
  vm.runInContext(navigationSource, sandbox, { filename: "navigation.js" });
  vm.runInContext(formattersSource, sandbox, { filename: "formatters.js" });
  vm.runInContext(schedulerSource, sandbox, { filename: "warmup-scheduler.js" });
  vm.runInContext(gitGraphSource, sandbox, { filename: "git-graph.js" });
  vm.runInContext(gitHistoryWindowSource, sandbox, { filename: "git-history-window.js" });
  vm.runInContext(gitPanelSource, sandbox, { filename: "git-panel.js" });
  sandbox.MetabrowserShell = {
    registerNavPanel() {},
    removeNavPanel() {},
    activateNavPanel() {},
    rememberMainTabAddress() {},
    isGitHistoryLanding: () => false,
    rereadFiles: async () => {},
    sourceFreshness: async () => null,
    claimPreview: () => 1,
    isPreviewClaimCurrent: () => true,
    beginPreviewNavigation() {},
    endPreviewNavigation() {},
    renderPreviewHtml: () => true,
    renderPreviewNode: () => true,
    stagePreviewNode: () => () => {},
    escapeHtml: (s) => String(s),
  };

  const warmup = sandbox.metabrowser.warmup;
  await sandbox.MetabrowserGitPanel.init();
  await flushMicrotasks();

  // Start T1 runIdleWarmup while HEAD comparison is still pending.
  assert.equal(idle.runNext(), true);
  await flushMicrotasks(10);
  assert.equal(warmup.snapshot().running, "git:head-and-log");

  // User switches to the Commits tab mid-flight!
  tabGit.style.display = "";
  resolveHeadComparison();
  await flushMicrotasks(12);

  // Because panelInFront() is now true, runIdleWarmup must NOT schedule T2 "git:commits-batch".
  assert.deepEqual(plain(warmup.snapshot().queued), { T1: [], T2: [], T3: [] });

  warmup.dispose();
  sandbox.MetabrowserGitPanel._internals.teardown();
  return { ok: true, skippedBatchWhenPanelOpened: true };
}

async function main() {
  const report = {
    tierOrderingAndPriority: await testTierOrderingAndPriority(),
    singleSlotConcurrencyAndIdleYield: await testSingleSlotConcurrencyAndIdleYield(),
    idempotentReplacementAndCancelHandles: await testIdempotentReplacementAndCancelHandles(),
    pausePreemptionGenerationAndHardFlag: await testPausePreemptionGenerationAndHardFlag(),
    visibilityGating: await testVisibilityGating(),
    syncWhenIdleReentrancy: await testSyncWhenIdleReentrancy(),
    cancelScope: await testCancelScope(),
    pauseSafetyWatchdog: await testPauseSafetyWatchdog(),
    t4InteractivePreemptionAndListeners: await testT4InteractivePreemptionAndListeners(),
    retriesAndSingletonAttachment: await testRetriesAndSingletonAttachment(),
    gitPanelWarmupIntegration: await testGitPanelWarmupIntegration(),
    gitPanelIdleWarmupSkipsBatchWhenPanelOpenedMidFlight:
      await testGitPanelIdleWarmupSkipsBatchWhenPanelOpenedMidFlight(),
  };
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
