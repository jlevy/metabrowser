// Unified top-down tiered warmup coordinator for browser background work.
//
// Enforces strict T1 -> T2 -> T3 priority ordering under single-slot execution
// (concurrency = 1), yields between tasks via `metabrowser.whenIdle`, gates
// dispatch on `document.visibilityState === "visible"`, and preempts T2/T3
// background work immediately on T4 user navigation intent.
//
// Loaded on demand inside `shell-tools` immediately after `surface-store.js`
// and `main-tabs.js` so eager startup scripts stay at zero added bytes.

(() => {
  if (window.MetabrowserWarmup) {
    return;
  }

  /**
   * Safety auto-resume ceiling (ms) when `pauseForNavigation()` is called without
   * a matching `resumeWhenIdle()` (e.g., cancelled or failed navigation).
   */
  const PAUSE_SAFETY_MS = 1500;

  /**
   * Default `metabrowser.whenIdle` deadlines per tier.
   *
   * @type {Readonly<Record<WarmupTier, number>>}
   */
  const DEFAULT_TIER_TIMEOUT_MS = Object.freeze({
    T1: 2000,
    T2: 3000,
    T3: 3000,
  });

  /**
   * Ordered tiers from highest to lowest priority.
   *
   * @type {readonly WarmupTier[]}
   */
  const TIER_ORDER = Object.freeze(/** @type {const} */ (["T1", "T2", "T3"]));

  /**
   * Interactive navigation targets whose capture `pointerdown` / `keydown`
   * immediately triggers T4 preemption.
   */
  const INTERACTIVE_NAV_SELECTOR = [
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
  ].join(", ");

  /** Modifier-only keys ignored by T4 capture keydown preemption. */
  const MODIFIER_KEYS = Object.freeze(new Set(["Shift", "Control", "Alt", "Meta"]));

  /**
   * @typedef {{
   *   tier: WarmupTier;
   *   id: string;
   *   fn: WarmupTaskFn;
   *   priority: number;
   *   seq: number;
   *   token: number;
   *   scope: string | null;
   *   timeoutMs: number;
   *   retriesRemaining: number;
   *   callerSignal: AbortSignal | null;
   *   callerAbortCleanup: (() => void) | null;
   * }} QueuedWarmupTask
   */

  /**
   * @typedef {{
   *   id: string;
   *   tier: WarmupTier;
   *   scope: string | null;
   *   token: number;
   *   controller: AbortController | null;
   *   generation: number;
   *   task: QueuedWarmupTask;
   * }} RunningWarmupTask
   */

  /**
   * Normalize a tier value; falls back to `"T3"` if an unknown value is passed.
   *
   * @param {WarmupTier} tier
   * @returns {WarmupTier}
   */
  function normalizeTier(tier) {
    if (tier === "T1" || tier === "T2" || tier === "T3") {
      return tier;
    }
    return "T3";
  }

  /**
   * Check whether `taskScope` matches `scope` exactly or as a hierarchical prefix.
   * Trailing `:` or `/` matches any scope beginning with that prefix; otherwise
   * matches exact equality or segment-boundary prefixes (`scope:` / `scope/`),
   * preventing `"pull:1"` from matching `"pull:12"`.
   *
   * @param {string | null} taskScope
   * @param {string} scope
   * @returns {boolean}
   */
  function matchesScope(taskScope, scope) {
    if (!taskScope || !scope) {
      return false;
    }
    if (taskScope === scope) {
      return true;
    }
    if (scope.endsWith(":") || scope.endsWith("/")) {
      return taskScope.startsWith(scope);
    }
    return taskScope.startsWith(`${scope}:`) || taskScope.startsWith(`${scope}/`);
  }

  /**
   * Sort comparator for tasks within one tier: higher priority first, then FIFO `seq`.
   *
   * @param {QueuedWarmupTask} a
   * @param {QueuedWarmupTask} b
   * @returns {number}
   */
  function compareTierTasks(a, b) {
    if (b.priority !== a.priority) {
      return b.priority - a.priority;
    }
    return a.seq - b.seq;
  }

  /**
   * True when `error` represents an expected AbortError.
   *
   * @param {unknown} error
   * @returns {boolean}
   */
  function isAbortError(error) {
    return (
      error !== null &&
      typeof error === "object" &&
      "name" in error &&
      /** @type {{ name?: unknown }} */ (error).name === "AbortError"
    );
  }

  /**
   * Create an independent warmup coordinator instance.
   *
   * @param {WarmupSchedulerDeps} [deps]
   * @returns {MetabrowserWarmup}
   */
  function createWarmupScheduler(deps = {}) {
    const doc =
      "document" in deps
        ? (deps.document ?? null)
        : typeof document !== "undefined"
          ? document
          : null;
    const setTimer =
      typeof deps.setTimer === "function"
        ? deps.setTimer
        : (/** @type {() => void} */ fn, /** @type {number} */ ms) => setTimeout(fn, ms);
    const clearTimer =
      typeof deps.clearTimer === "function"
        ? deps.clearTimer
        : (/** @type {unknown} */ handle) =>
            clearTimeout(/** @type {ReturnType<typeof setTimeout>} */ (handle));
    const pauseSafetyMs =
      typeof deps.pauseSafetyMs === "number" &&
      Number.isFinite(deps.pauseSafetyMs) &&
      deps.pauseSafetyMs >= 0
        ? deps.pauseSafetyMs
        : PAUSE_SAFETY_MS;
    const interactiveSelector =
      typeof deps.interactiveSelector === "string" && deps.interactiveSelector.length > 0
        ? deps.interactiveSelector
        : INTERACTIVE_NAV_SELECTOR;
    const shouldInstallListeners = deps.installListeners !== false;

    /** @type {Map<string, QueuedWarmupTask>} */
    const pending = new Map();
    /** @type {RunningWarmupTask | null} */
    let running = null;
    /** @type {(() => void) | null} */
    let cancelScheduledIdle = null;
    /** @type {number | null} */
    let scheduledTimeoutMs = null;
    /** @type {unknown} */
    let pauseWatchdogHandle = null;
    let paused = false;
    let gen = 0;
    let nextSeq = 0;
    let nextToken = 0;
    let disposed = false;

    /**
     * Resolve `whenIdle` lazily so callers can create the scheduler before or
     * alongside `window.metabrowser` without hard-binding an early fallback.
     *
     * @param {() => void} callback
     * @param {{ timeout?: number }} options
     * @returns {() => void}
     */
    function scheduleViaWhenIdle(callback, options) {
      const idleFn =
        typeof deps.whenIdle === "function" ? deps.whenIdle : window.metabrowser?.whenIdle;
      if (typeof idleFn === "function") {
        const cancel = idleFn(callback, options);
        return typeof cancel === "function" ? cancel : () => {};
      }
      const handle = setTimer(callback, 0);
      return () => clearTimer(handle);
    }

    /** @returns {boolean} */
    function isDocumentHidden() {
      if (!doc || typeof doc.visibilityState !== "string") {
        return false;
      }
      return doc.visibilityState !== "visible";
    }

    function clearIdleSchedule() {
      if (cancelScheduledIdle !== null) {
        const cancel = cancelScheduledIdle;
        cancelScheduledIdle = null;
        scheduledTimeoutMs = null;
        cancel();
      }
    }

    function clearPauseWatchdog() {
      if (pauseWatchdogHandle !== null) {
        const handle = pauseWatchdogHandle;
        pauseWatchdogHandle = null;
        clearTimer(handle);
      }
    }

    /** @param {QueuedWarmupTask} task */
    function detachCallerSignal(task) {
      if (task.callerAbortCleanup !== null) {
        const cleanup = task.callerAbortCleanup;
        task.callerAbortCleanup = null;
        cleanup();
      }
    }

    /** @returns {QueuedWarmupTask | null} */
    function peekNextTask() {
      for (const tier of TIER_ORDER) {
        /** @type {QueuedWarmupTask | null} */
        let best = null;
        for (const task of pending.values()) {
          if (task.tier !== tier) {
            continue;
          }
          if (best === null || compareTierTasks(task, best) < 0) {
            best = task;
          }
        }
        if (best !== null) {
          return best;
        }
      }
      return null;
    }

    function scheduleDrain() {
      if (disposed || running !== null || paused || isDocumentHidden() || pending.size === 0) {
        return;
      }
      const next = peekNextTask();
      if (next === null) {
        return;
      }
      // If a higher-priority task arrives with a tighter idle deadline, reschedule
      // the idle slot so T1 work is not delayed behind a longer T2/T3 deadline.
      if (cancelScheduledIdle !== null) {
        if (scheduledTimeoutMs !== null && next.timeoutMs < scheduledTimeoutMs) {
          clearIdleSchedule();
        } else {
          return;
        }
      }
      let ranSynchronously = false;
      scheduledTimeoutMs = next.timeoutMs;
      const cancel = scheduleViaWhenIdle(
        () => {
          ranSynchronously = true;
          void drainOne();
        },
        { timeout: next.timeoutMs },
      );
      if (!ranSynchronously) {
        cancelScheduledIdle = cancel;
      }
    }

    /**
     * Cancel a specific registration token whether pending or currently running.
     *
     * @param {string} id
     * @param {number} token
     */
    function cancelRegistration(id, token) {
      const queued = pending.get(id);
      if (queued && queued.token === token) {
        pending.delete(id);
        detachCallerSignal(queued);
        if (pending.size === 0) {
          clearIdleSchedule();
        }
      }
      if (running !== null && running.token === token) {
        running.controller?.abort();
      }
    }

    /**
     * Bind a caller AbortSignal to a queued/running task so aborting it removes
     * pending work or aborts the running task's controller.
     *
     * @param {QueuedWarmupTask} task
     */
    function attachCallerSignal(task) {
      const callerSignal = task.callerSignal;
      if (!callerSignal || typeof callerSignal.addEventListener !== "function") {
        return;
      }
      const onAbort = () => {
        task.callerAbortCleanup = null;
        cancelRegistration(task.id, task.token);
      };
      callerSignal.addEventListener("abort", onAbort, { once: true });
      task.callerAbortCleanup = () => {
        callerSignal.removeEventListener("abort", onAbort);
      };
    }

    async function drainOne() {
      cancelScheduledIdle = null;
      scheduledTimeoutMs = null;
      if (disposed || running !== null || paused || isDocumentHidden()) {
        return;
      }
      const task = peekNextTask();
      if (task === null) {
        return;
      }
      pending.delete(task.id);
      if (task.callerSignal?.aborted) {
        detachCallerSignal(task);
        scheduleDrain();
        return;
      }
      const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
      const runGeneration = gen;
      /** @type {RunningWarmupTask} */
      const active = {
        id: task.id,
        tier: task.tier,
        scope: task.scope,
        token: task.token,
        controller,
        generation: runGeneration,
        task,
      };
      running = active;
      let reenqueueRetry = false;
      try {
        const signal =
          controller !== null ? controller.signal : /** @type {AbortSignal} */ ({ aborted: false });
        await task.fn({ signal, generation: runGeneration });
      } catch (error) {
        const aborted =
          controller?.signal.aborted === true ||
          task.callerSignal?.aborted === true ||
          isAbortError(error);
        if (
          !aborted &&
          !disposed &&
          task.retriesRemaining > 0 &&
          !pending.has(task.id) &&
          running === active
        ) {
          reenqueueRetry = true;
        }
      } finally {
        if (running === active) {
          running = null;
        }
        if (reenqueueRetry && !disposed && !task.callerSignal?.aborted && !pending.has(task.id)) {
          nextSeq += 1;
          /** @type {QueuedWarmupTask} */
          const retryTask = {
            ...task,
            seq: nextSeq,
            retriesRemaining: task.retriesRemaining - 1,
          };
          pending.set(retryTask.id, retryTask);
        } else {
          detachCallerSignal(task);
        }
        // Yield one idle turn via `whenIdle` before the next task dispatches.
        if (!disposed && !paused && !isDocumentHidden() && pending.size > 0) {
          scheduleDrain();
        }
      }
    }

    /**
     * @param {WarmupTier} tier
     * @param {string} id
     * @param {WarmupTaskFn} fn
     * @param {WarmupRegistrationOptions} [options]
     * @returns {() => void}
     */
    function registerWarmup(tier, id, fn, options = {}) {
      if (disposed || typeof id !== "string" || id.length === 0 || typeof fn !== "function") {
        return () => {};
      }
      const callerSignal = options.signal ?? null;
      if (callerSignal?.aborted) {
        return () => {};
      }
      const normalizedTier = normalizeTier(tier);
      const existing = pending.get(id);
      if (existing) {
        pending.delete(id);
        detachCallerSignal(existing);
      }
      nextSeq += 1;
      nextToken += 1;
      const token = nextToken;
      const priority =
        typeof options.priority === "number" && Number.isFinite(options.priority)
          ? options.priority
          : 0;
      const timeoutMs =
        typeof options.timeoutMs === "number" &&
        Number.isFinite(options.timeoutMs) &&
        options.timeoutMs >= 0
          ? options.timeoutMs
          : DEFAULT_TIER_TIMEOUT_MS[normalizedTier];
      const retries =
        typeof options.retries === "number" &&
        Number.isFinite(options.retries) &&
        options.retries > 0
          ? Math.floor(options.retries)
          : 0;
      const scope =
        typeof options.scope === "string" && options.scope.length > 0 ? options.scope : null;

      /** @type {QueuedWarmupTask} */
      const task = {
        tier: normalizedTier,
        id,
        fn,
        priority,
        seq: nextSeq,
        token,
        scope,
        timeoutMs,
        retriesRemaining: retries,
        callerSignal,
        callerAbortCleanup: null,
      };
      attachCallerSignal(task);
      pending.set(id, task);
      scheduleDrain();

      return () => {
        cancelRegistration(id, token);
      };
    }

    /**
     * @param {string | undefined} _reason
     * @param {{ hard?: boolean; settleMs?: number }} options
     * @param {boolean} deferAbort
     * @returns {number}
     */
    function applyPause(_reason, options, deferAbort) {
      gen += 1;
      if (disposed) {
        return gen;
      }
      paused = true;
      clearIdleSchedule();
      clearPauseWatchdog();

      if (running !== null) {
        const shouldAbortRunning = running.tier !== "T1" || options.hard === true;
        if (shouldAbortRunning) {
          if (deferAbort) {
            const target = running;
            const abortDeferred = () => {
              if (!disposed && paused && running === target) {
                target.controller?.abort();
              }
            };
            if (typeof queueMicrotask === "function") {
              queueMicrotask(abortDeferred);
            } else {
              Promise.resolve().then(abortDeferred);
            }
          } else {
            running.controller?.abort();
          }
        }
      }

      const watchdogMs =
        typeof options.settleMs === "number" &&
        Number.isFinite(options.settleMs) &&
        options.settleMs >= 0
          ? options.settleMs
          : pauseSafetyMs;
      const pauseGen = gen;
      pauseWatchdogHandle = setTimer(() => {
        pauseWatchdogHandle = null;
        if (!disposed && paused && gen === pauseGen) {
          resumeWhenIdle();
        }
      }, watchdogMs);

      return gen;
    }

    /**
     * @param {string} [_reason]
     * @param {{ hard?: boolean; settleMs?: number }} [options]
     * @returns {number}
     */
    function pauseForNavigation(_reason, options = {}) {
      return applyPause(_reason, options, false);
    }

    function resumeWhenIdle() {
      if (disposed) {
        return;
      }
      clearPauseWatchdog();
      paused = false;
      scheduleDrain();
    }

    /** @param {string} scope */
    function cancelScope(scope) {
      if (typeof scope !== "string" || scope.length === 0) {
        return;
      }
      for (const [id, task] of pending) {
        if (matchesScope(task.scope, scope)) {
          pending.delete(id);
          detachCallerSignal(task);
        }
      }
      if (running !== null && matchesScope(running.scope, scope)) {
        running.controller?.abort();
      }
      if (pending.size === 0) {
        clearIdleSchedule();
      }
    }

    /** @returns {boolean} */
    function isPaused() {
      return paused || isDocumentHidden();
    }

    /** @returns {number} */
    function generation() {
      return gen;
    }

    /** @returns {WarmupSnapshot} */
    function snapshot() {
      /** @type {QueuedWarmupTask[]} */
      const t1 = [];
      /** @type {QueuedWarmupTask[]} */
      const t2 = [];
      /** @type {QueuedWarmupTask[]} */
      const t3 = [];
      for (const task of pending.values()) {
        if (task.tier === "T1") {
          t1.push(task);
        } else if (task.tier === "T2") {
          t2.push(task);
        } else {
          t3.push(task);
        }
      }
      t1.sort(compareTierTasks);
      t2.sort(compareTierTasks);
      t3.sort(compareTierTasks);
      return {
        paused: isPaused(),
        generation: gen,
        running: running !== null ? running.id : null,
        queued: {
          T1: t1.map((task) => task.id),
          T2: t2.map((task) => task.id),
          T3: t3.map((task) => task.id),
        },
      };
    }

    function reset() {
      gen += 1;
      clearIdleSchedule();
      clearPauseWatchdog();
      paused = false;
      for (const task of pending.values()) {
        detachCallerSignal(task);
      }
      pending.clear();
      if (running !== null) {
        running.controller?.abort();
      }
    }

    /**
     * Check whether an event targets an interactive navigation element.
     *
     * @param {Event | null | undefined} event
     * @returns {boolean}
     */
    function targetsInteractiveNav(event) {
      const target = /** @type {{ closest?: (selector: string) => unknown } | null} */ (
        /** @type {unknown} */ (event?.target ?? null)
      );
      if (!target || typeof target.closest !== "function") {
        return false;
      }
      try {
        return Boolean(target.closest(interactiveSelector));
      } catch {
        return false;
      }
    }

    function onVisibilityChange() {
      if (disposed) {
        return;
      }
      if (isDocumentHidden()) {
        clearIdleSchedule();
        if (running !== null && running.tier !== "T1") {
          running.controller?.abort();
        }
      } else if (!paused) {
        scheduleDrain();
      }
    }

    /** @param {Event} event */
    function onPointerDown(event) {
      if (disposed) {
        return;
      }
      const pointer = /** @type {{ button?: number }} */ (/** @type {unknown} */ (event));
      if (typeof pointer.button === "number" && pointer.button !== 0) {
        return;
      }
      if (targetsInteractiveNav(event)) {
        applyPause("t4:pointerdown", {}, true);
      }
    }

    /** @param {KeyboardEvent} event */
    function onKeyDown(event) {
      if (disposed) {
        return;
      }
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      if (typeof event.key === "string" && MODIFIER_KEYS.has(event.key)) {
        return;
      }
      if (targetsInteractiveNav(event)) {
        applyPause("t4:keydown", {}, true);
      }
    }

    /** @type {Array<() => void>} */
    const listenerDisposers = [];
    if (shouldInstallListeners && doc && typeof doc.addEventListener === "function") {
      const removeListener =
        typeof doc.removeEventListener === "function" ? doc.removeEventListener.bind(doc) : null;
      doc.addEventListener("visibilitychange", onVisibilityChange);
      doc.addEventListener("pointerdown", onPointerDown, { capture: true, passive: true });
      doc.addEventListener("keydown", onKeyDown, { capture: true, passive: true });
      if (removeListener) {
        listenerDisposers.push(
          () => removeListener("visibilitychange", onVisibilityChange),
          () => removeListener("pointerdown", onPointerDown, { capture: true }),
          () => removeListener("keydown", onKeyDown, { capture: true }),
        );
      }
    }

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      for (const remove of listenerDisposers.splice(0)) {
        remove();
      }
      reset();
    }

    return Object.freeze({
      registerWarmup,
      pauseForNavigation,
      resumeWhenIdle,
      cancelScope,
      isPaused,
      generation,
      snapshot,
      reset,
      dispose,
    });
  }

  /** @type {MetabrowserWarmup | null} */
  let shellSingleton = null;

  /** @returns {MetabrowserWarmup} */
  function shell() {
    if (shellSingleton === null) {
      shellSingleton = createWarmupScheduler();
    }
    return shellSingleton;
  }

  const runtime = Object.freeze({
    PAUSE_SAFETY_MS,
    DEFAULT_TIER_TIMEOUT_MS,
    INTERACTIVE_NAV_SELECTOR,
    createWarmupScheduler,
    shell,
  });

  window.MetabrowserWarmup = runtime;

  if (
    window.metabrowser &&
    typeof window.metabrowser === "object" &&
    Object.isExtensible(window.metabrowser) &&
    !window.metabrowser.warmup
  ) {
    window.metabrowser.warmup = shell();
  }
})();
