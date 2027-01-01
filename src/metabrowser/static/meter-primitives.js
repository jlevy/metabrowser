// Shared MenuMeters-style speedometer primitives (on-demand, 0 eager startup bytes).
//
// Loaded directly before `static/health-status.js` in `shell-tools` and on demand via
// `mb.ensureAsset("meter-primitives")` by built-in plugin meters such as the Agents
// Token Speedometer (`builtin_plugins/agents/usage-meter.js`). Both meters share one
// monotonic conveyor clock, drift smoothing, 0%-CPU idle/hidden rAF lifecycle,
// reduced-motion guard, duration formatter, pixel-snapped horizontal glide math, and
// directional `data-zero` / `data-direction` state painter.
//
// Pure functions are exposed on `window.MetabrowserMeterPrimitives` and exercised
// browserlessly in `tests/dom/meter-primitives-session.js` and
// `tests/dom/health-status-session.js`.

(() => {
  const DEFAULT_BUCKET_MS = 10_000;
  const DEFAULT_DRIFT_SMOOTHING = 0.35;
  const DEFAULT_SNAP_DRIFT_RATIO = 0.5;
  const DEFAULT_SLIDE_MS = 320;

  /**
   * @typedef {"up" | "down"} MeterDirection
   * @typedef {{
   *   currentSlot: number,
   *   phase: number,
   *   rawPhase: number,
   *   bucketMs: number,
   *   active: boolean,
   *   reducedMotion: boolean,
   * }} ConveyorClockTick
   * @typedef {{
   *   headSlot?: number | null,
   *   slotOffsetMs?: number | null,
   *   receivedAtMs?: number,
   *   bucketMs?: number | null,
   * }} ConveyorAnchorInput
   * @typedef {{
   *   headSlot: number,
   *   bucketChanged: boolean,
   * }} ConveyorAnchorResult
   * @typedef {{
   *   now?: () => number,
   *   requestAnimationFrame?: (cb: (timestamp: number) => void) => number,
   *   cancelAnimationFrame?: (id: number) => void,
   *   prefersReducedMotion?: () => boolean,
   *   isHidden?: () => boolean,
   *   bucketMs?: number,
   *   driftSmoothing?: number,
   *   isActive?: (currentSlot: number) => boolean,
   *   onTick?: (tick: ConveyorClockTick) => void,
   * }} ConveyorClockDeps
   * @typedef {{
   *   text?: string,
   *   zero: boolean,
   *   direction?: MeterDirection | null,
   * }} DirectionalRateOptions
   * @typedef {{
   *   mode?: "integer" | "dpr",
   *   dpr?: number,
   * }} SnapConveyorOptions
   * @typedef {{
   *   durationMs?: number,
   *   easing?: string,
   *   reducedMotion?: boolean,
   *   win?: Window | null,
   * }} SlideTrackOptions
   */

  /** @returns {number} */
  function defaultNowMs() {
    if (typeof performance !== "undefined" && typeof performance.now === "function") {
      return performance.now();
    }
    return Date.now();
  }

  /**
   * Safely detect whether the user prefers reduced motion (`prefers-reduced-motion: reduce`).
   *
   * @param {Window | null | undefined} [win]
   * @returns {boolean}
   */
  function prefersReducedMotion(win) {
    const target = win !== undefined ? win : typeof window !== "undefined" ? window : null;
    try {
      return (
        target !== null &&
        typeof target.matchMedia === "function" &&
        target.matchMedia("(prefers-reduced-motion: reduce)").matches === true
      );
    } catch {
      return false;
    }
  }

  /**
   * Format a rolling window or bucket duration concisely (`120` -> `"2m"`, `60` -> `"60s"`,
   * `5` -> `"5s"`).
   *
   * @param {number} seconds
   * @returns {string}
   */
  function formatWindowDuration(seconds) {
    const safe =
      typeof seconds === "number" && Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
    if (safe >= 120 && safe % 60 === 0) {
      return `${Math.round(safe / 60)}m`;
    }
    return `${Math.round(safe)}s`;
  }

  /**
   * Apply standardized directional rate text and zero-muting attributes (`data-zero`,
   * `data-direction`) so active upload/input (`↑`) and download/output (`↓`) readouts
   * share MenuMeters directional color tokens and mute cleanly to `--muted` when zero.
   *
   * @param {HTMLElement} el
   * @param {DirectionalRateOptions} options
   */
  function applyDirectionalRate(el, options) {
    if (typeof options.text === "string") {
      el.textContent = options.text;
    }
    el.dataset.zero = options.zero ? "true" : "false";
    if (options.direction === "up" || options.direction === "down") {
      el.dataset.direction = options.direction;
    } else if (options.direction === null) {
      delete el.dataset.direction;
    }
  }

  /**
   * Snap horizontal conveyor glide to whole CSS pixels (`"integer"`) or physical device
   * pixels (`"dpr"`) so 1 px hairlines and fixed bricks stay crisp without resampling blur.
   *
   * @param {number} phase
   * @param {number} pitchPx
   * @param {SnapConveyorOptions} [options]
   * @returns {number}
   */
  function snapConveyorOffsetPx(phase, pitchPx, options = {}) {
    const safePhase = typeof phase === "number" && Number.isFinite(phase) && phase > 0 ? phase : 0;
    const safePitch =
      typeof pitchPx === "number" && Number.isFinite(pitchPx) && pitchPx > 0 ? pitchPx : 0;
    const rawOffsetPx = safePhase * safePitch;
    if (options.mode === "dpr") {
      const dpr =
        typeof options.dpr === "number" && Number.isFinite(options.dpr) && options.dpr > 0
          ? options.dpr
          : 0;
      return dpr > 0 ? Math.round(rawOffsetPx * dpr) / dpr : rawOffsetPx;
    }
    return Math.round(rawOffsetPx);
  }

  /**
   * Format a snapped horizontal pixel offset into a GPU-composited `translate3d` transform.
   *
   * @param {number} offsetPx
   * @returns {string}
   */
  function formatConveyorTransform(offsetPx) {
    return typeof offsetPx === "number" && Number.isFinite(offsetPx) && offsetPx > 0
      ? `translate3d(-${offsetPx.toFixed(3)}px, 0, 0)`
      : "translate3d(0px, 0, 0)";
  }

  /**
   * Reduced-motion-safe WAAPI slide transition for discrete slot or feed rows. Returns
   * `null` without allocating an animation when reduced motion is active or unavailable.
   *
   * @param {HTMLElement} el
   * @param {string} fromTransform
   * @param {SlideTrackOptions} [options]
   * @returns {Animation | null}
   */
  function slideTrackElement(el, fromTransform, options = {}) {
    const targetWin =
      options.win !== undefined ? options.win : (el.ownerDocument?.defaultView ?? undefined);
    const reduced =
      options.reducedMotion !== undefined ? options.reducedMotion : prefersReducedMotion(targetWin);
    if (reduced || typeof el.animate !== "function") {
      return null;
    }
    const duration =
      typeof options.durationMs === "number" &&
      Number.isFinite(options.durationMs) &&
      options.durationMs > 0
        ? options.durationMs
        : DEFAULT_SLIDE_MS;
    return el.animate([{ transform: fromTransform }, { transform: "none" }], {
      duration,
      easing: options.easing ?? "ease-out",
    });
  }

  /**
   * Pure, injectable monotonic conveyor phase clock with server-anchor drift smoothing,
   * reduced-motion phase clamping, document/view visibility pausing, and automatic 0%-CPU
   * `requestAnimationFrame` auto-stop when inactive.
   *
   * @param {ConveyorClockDeps} [deps]
   */
  function createConveyorClock(deps = {}) {
    const nowFn = deps.now ?? defaultNowMs;
    const rafImpl =
      deps.requestAnimationFrame ??
      (typeof globalThis.requestAnimationFrame === "function"
        ? globalThis.requestAnimationFrame.bind(globalThis)
        : null);
    const cafImpl =
      deps.cancelAnimationFrame ??
      (typeof globalThis.cancelAnimationFrame === "function"
        ? globalThis.cancelAnimationFrame.bind(globalThis)
        : null);
    const reducedMotionFn = deps.prefersReducedMotion ?? (() => prefersReducedMotion());
    const isHiddenFn =
      deps.isHidden ?? (() => (typeof document !== "undefined" ? document.hidden === true : false));
    const isActiveFn = deps.isActive ?? (() => true);
    const onTick = deps.onTick ?? null;
    const driftSmoothing =
      typeof deps.driftSmoothing === "number" &&
      Number.isFinite(deps.driftSmoothing) &&
      deps.driftSmoothing > 0 &&
      deps.driftSmoothing <= 1
        ? deps.driftSmoothing
        : DEFAULT_DRIFT_SMOOTHING;

    let bucketMs =
      typeof deps.bucketMs === "number" && Number.isFinite(deps.bucketMs) && deps.bucketMs > 0
        ? deps.bucketMs
        : DEFAULT_BUCKET_MS;
    /** @type {number | null} */
    let anchorSlot = null;
    let anchorOffsetMs = 0;
    let anchorTimeMs = 0;
    /** @type {number | null} */
    let lastPosMs = null;
    // Tracks explicit `setHidden(true)` overrides; live document/view visibility is checked
    // on every sample/tick via `isHiddenFn()` so constructing while hidden never latches.
    let hidden = false;
    /** @type {number | null} */
    let rafId = null;
    let disposed = false;

    /** @param {number | undefined} atMs @returns {number} */
    function resolveTimeMs(atMs) {
      if (typeof atMs === "number" && Number.isFinite(atMs)) {
        return atMs;
      }
      const fallback = nowFn();
      if (typeof fallback === "number" && Number.isFinite(fallback)) {
        return fallback;
      }
      return anchorTimeMs;
    }

    /** @param {number} atMs */
    function estimatedPosMs(atMs) {
      if (anchorSlot === null) {
        return 0;
      }
      return anchorSlot * bucketMs + anchorOffsetMs + Math.max(0, atMs - anchorTimeMs);
    }

    function cancelLoop() {
      if (rafId !== null) {
        cafImpl?.(rafId);
        rafId = null;
      }
    }

    /**
     * @param {number} [atMs]
     * @returns {ConveyorClockTick}
     */
    function sample(atMs) {
      const safeAtMs = resolveTimeMs(atMs);
      const reducedMotion = reducedMotionFn();
      let currentSlot = 0;
      let rawPhase = 0;
      if (anchorSlot !== null) {
        const rawPos = estimatedPosMs(safeAtMs);
        if (Number.isFinite(rawPos)) {
          const pos = lastPosMs === null ? rawPos : Math.max(lastPosMs, rawPos);
          lastPosMs = pos;
          currentSlot = Math.floor(pos / bucketMs);
          rawPhase = Math.max(0, Math.min(0.999999, (pos - currentSlot * bucketMs) / bucketMs));
        } else if (lastPosMs !== null && Number.isFinite(lastPosMs)) {
          currentSlot = Math.floor(lastPosMs / bucketMs);
          rawPhase = Math.max(
            0,
            Math.min(0.999999, (lastPosMs - currentSlot * bucketMs) / bucketMs),
          );
        }
      }
      const active = isActiveFn(currentSlot) === true;
      const phase = !active || reducedMotion ? 0 : rawPhase;
      return Object.freeze({
        currentSlot,
        phase,
        rawPhase,
        bucketMs,
        active,
        reducedMotion,
      });
    }

    /** @param {ConveyorClockTick} tick */
    function shouldAnimate(tick) {
      return (
        !disposed &&
        anchorSlot !== null &&
        !hidden &&
        !isHiddenFn() &&
        !tick.reducedMotion &&
        tick.active
      );
    }

    function scheduleTick() {
      if (rafId !== null || disposed || !rafImpl) {
        return;
      }
      rafId = rafImpl(() => {
        rafId = null;
        if (disposed) {
          return;
        }
        const tick = sample();
        onTick?.(tick);
        if (shouldAnimate(tick)) {
          scheduleTick();
        }
      });
    }

    /** @param {number} [atMs] */
    function syncLoop(atMs) {
      if (disposed) {
        cancelLoop();
        return;
      }
      const tick = sample(atMs);
      if (shouldAnimate(tick)) {
        scheduleTick();
      } else {
        cancelLoop();
      }
    }

    /**
     * Update the bucket duration in milliseconds, resetting the anchor cleanly when changed
     * so monotonic clamping from the previous interval never stalls the new interval.
     *
     * @param {number} nextBucketMs
     * @returns {boolean}
     */
    function setBucketMs(nextBucketMs) {
      if (
        disposed ||
        typeof nextBucketMs !== "number" ||
        !Number.isFinite(nextBucketMs) ||
        nextBucketMs <= 0 ||
        nextBucketMs === bucketMs
      ) {
        return false;
      }
      cancelLoop();
      bucketMs = nextBucketMs;
      anchorSlot = null;
      anchorOffsetMs = 0;
      anchorTimeMs = 0;
      lastPosMs = null;
      return true;
    }

    /**
     * Anchor or smoothly converge the clock against a server slot observation.
     *
     * @param {ConveyorAnchorInput} input
     * @returns {ConveyorAnchorResult}
     */
    function syncAnchor(input) {
      if (disposed) {
        return Object.freeze({ headSlot: anchorSlot ?? 0, bucketChanged: false });
      }
      const atMs = resolveTimeMs(input.receivedAtMs);
      const bucketChanged =
        typeof input.bucketMs === "number" && Number.isFinite(input.bucketMs) && input.bucketMs > 0
          ? setBucketMs(input.bucketMs)
          : false;

      const hasServerSlot =
        typeof input.headSlot === "number" &&
        Number.isSafeInteger(input.headSlot) &&
        Number.isFinite(input.headSlot * bucketMs);
      let headSlot = 0;
      if (hasServerSlot) {
        headSlot = /** @type {number} */ (input.headSlot);
        const offset = Math.max(
          0,
          Math.min(
            bucketMs - 1,
            typeof input.slotOffsetMs === "number" && Number.isFinite(input.slotOffsetMs)
              ? Math.floor(input.slotOffsetMs)
              : 0,
          ),
        );
        const targetPosMs = headSlot * bucketMs + offset;
        if (anchorSlot === null) {
          anchorSlot = headSlot;
          anchorOffsetMs = offset;
          anchorTimeMs = atMs;
          lastPosMs = targetPosMs;
        } else {
          const currentEst = estimatedPosMs(atMs);
          const driftMs = targetPosMs - currentEst;
          if (Math.abs(driftMs) >= bucketMs * DEFAULT_SNAP_DRIFT_RATIO) {
            anchorSlot = headSlot;
            anchorOffsetMs = offset;
            anchorTimeMs = atMs;
            lastPosMs = targetPosMs;
          } else {
            // Smoothly converge small network latency jitter without reversing phase.
            const adjustedPos = currentEst + driftMs * driftSmoothing;
            const adjustedSlot = Math.floor(adjustedPos / bucketMs);
            anchorSlot = adjustedSlot;
            anchorOffsetMs = adjustedPos - adjustedSlot * bucketMs;
            anchorTimeMs = atMs;
          }
        }
      } else if (anchorSlot !== null) {
        headSlot = Math.floor(estimatedPosMs(atMs) / bucketMs);
      } else {
        headSlot = Math.floor(atMs / bucketMs);
        anchorSlot = headSlot;
        anchorOffsetMs = Math.max(0, atMs - headSlot * bucketMs);
        anchorTimeMs = atMs;
        lastPosMs = atMs;
      }

      return Object.freeze({ headSlot, bucketChanged });
    }

    /**
     * Sample at *atMs*, emit `onTick`, and update the rAF loop state.
     *
     * @param {number} [atMs]
     * @returns {ConveyorClockTick}
     */
    function step(atMs) {
      const tick = sample(atMs);
      if (disposed) {
        return tick;
      }
      onTick?.(tick);
      if (shouldAnimate(tick)) {
        scheduleTick();
      } else {
        cancelLoop();
      }
      return tick;
    }

    /** @param {boolean} nextHidden */
    function setHidden(nextHidden) {
      if (disposed) {
        return;
      }
      hidden = Boolean(nextHidden);
      if (hidden || isHiddenFn()) {
        cancelLoop();
        return;
      }
      const tick = sample();
      onTick?.(tick);
      if (shouldAnimate(tick)) {
        scheduleTick();
      } else {
        cancelLoop();
      }
    }

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      cancelLoop();
    }

    return Object.freeze({
      syncAnchor,
      sample,
      step,
      syncLoop,
      setBucketMs,
      setHidden,
      isRunning: () => rafId !== null,
      dispose,
    });
  }

  /** @type {Record<string, unknown>} */ (
    /** @type {unknown} */ (window)
  ).MetabrowserMeterPrimitives = Object.freeze({
    prefersReducedMotion,
    formatWindowDuration,
    applyDirectionalRate,
    snapConveyorOffsetPx,
    formatConveyorTransform,
    slideTrackElement,
    createConveyorClock,
  });
})();
