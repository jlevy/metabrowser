// Request lifecycle shared by the mounted speedometer and its browserless session.
import { createPoller, isRetryable, PROGRESS_POLL_MS } from "./poller.js";
import { refusal } from "./support.js";
import { DEFAULT_LIVE_BUCKET, LIVE_BUCKETS, PRICING_RANGES, RANGES } from "./usage-model.js";

// A five-second bin can grow more than once before it rolls left. Hidden or inactive
// views do not poll. SSE `facts_delta` notifications nudge an immediate read between ticks.
export const USAGE_POLL_MS = 2000;
export const DEFAULT_HISTORY_RANGE = "15m";

/** @typedef {import("./usage-model.js").Usage} Usage */
/** @typedef {(typeof LIVE_BUCKETS)[number]} LiveBucket */
/** @typedef {{folder:string,range:string,bucket?:LiveBucket,now?:number,pricing?:string}} UsageFetchParams */
/** @typedef {{
 *   range: string,
 *   bucket: LiveBucket,
 *   live: Usage | null,
 *   historyByRange: Record<string, Usage>,
 * }} UsageCacheSnapshot */
/**
 * @param {string} folder
 * @param {ReturnType<typeof import('./poller.js').browserClock>} clock
 * @param {{
 *   fetch:(params:UsageFetchParams,signal:AbortSignal)=>Promise<Usage>,
 *   history:(usage:Usage)=>Promise<void>,
 *   live:(usage:Usage)=>void,
 *   following:(pressed:boolean)=>void,
 *   chosen:(range:string)=>void,
 *   bucketChosen:(bucket:LiveBucket)=>void,
 *   error:(message:string)=>void,
 *   historyStatus:(message:string,preserveCharts?:boolean,reading?:boolean)=>void
 * }} handlers
 * @param {{ cache?: UsageCacheSnapshot | null, onSnapshot?: (snap: UsageCacheSnapshot) => void }} [options]
 */
export function createUsageState(folder, clock, handlers, options) {
  const initialCache = options?.cache ?? null;
  let disposed = false;
  let range =
    initialCache && RANGES.includes(initialCache.range)
      ? initialCache.range
      : DEFAULT_HISTORY_RANGE;
  /** @type {LiveBucket} */
  let bucket =
    initialCache && LIVE_BUCKETS.includes(initialCache.bucket)
      ? initialCache.bucket
      : DEFAULT_LIVE_BUCKET;
  /** @type {number|null} */
  let heldAt = null;
  /** @type {Usage|null} */
  let current = initialCache?.live ?? null;
  /** @type {AbortController|null} */
  let initial = null;
  /** @type {AbortController|null} */
  let historical = null;
  /** @type {Record<string, Usage>} */
  const historyByRange = initialCache ? { ...initialCache.historyByRange } : {};
  /** @type {Usage|null} */
  let previousHistory = historyByRange[range] ?? null;
  let hydrated = false;
  let revalidatedHistory = false;

  function emitSnapshot() {
    options?.onSnapshot?.({
      range,
      bucket,
      live: current,
      historyByRange: { ...historyByRange },
    });
  }

  /** @param {Usage} answer */
  async function drawHistory(answer) {
    previousHistory = answer;
    const existing = historyByRange[answer.range];
    const preserveSettled =
      existing?.coverage?.history_state === "ready" &&
      answer.coverage.history_state === "indexing" &&
      (answer.totals?.responses ?? 0) === 0;
    if (heldAt === null && answer.coverage.history_state !== "error" && !preserveSettled) {
      historyByRange[answer.range] = answer;
      emitSnapshot();
    }
    await handlers.history(answer);
  }
  async function loadHistory() {
    if (historical || disposed) {
      return;
    }
    const controller = new AbortController();
    historical = controller;
    // A moving query shares one background job as the live meter advances. Only a held
    // clock identifies a historical job by an exact timestamp. Cold ranges request optional
    // background urollup list-price enrichment.
    /** @type {UsageFetchParams} */
    const params = {
      folder,
      range,
      ...(heldAt === null ? {} : { now: heldAt }),
      ...(PRICING_RANGES.has(range) ? { pricing: "1" } : {}),
    };
    try {
      const result = await handlers.fetch(params, controller.signal);
      if (!controller.signal.aborted) {
        if (result.coverage.history_state === "indexing") {
          historyPoll.start();
        } else {
          historyPoll.stop();
        }
        await drawHistory(result);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        handlers.historyStatus(refusal(error).message, previousHistory?.range === range, false);
        if (isRetryable(error)) {
          historyPoll.start();
          throw error;
        }
        historyPoll.stop();
      }
    } finally {
      if (historical === controller) {
        historical = null;
      }
    }
  }
  const historyPoll = createPoller({ ...clock, intervalMs: PROGRESS_POLL_MS, run: loadHistory });
  function requestHistory() {
    void loadHistory().catch(() => {});
  }

  /** @param {AbortSignal} signal @param {boolean} [refreshHistory] */
  async function read(signal, refreshHistory = true) {
    try {
      const result = await handlers.fetch({ folder, range: "live", bucket }, signal);
      if (signal.aborted || disposed) {
        return;
      }
      const previous = current;
      current = result;
      emitSnapshot();
      handlers.live(current);
      if (
        refreshHistory &&
        heldAt === null &&
        !historical &&
        !historyPoll.state().running &&
        (!revalidatedHistory ||
          !previousHistory ||
          previousHistory.range !== range ||
          previousHistory.coverage.history_state === "indexing" ||
          JSON.stringify(previous?.latest) !== JSON.stringify(current.latest) ||
          current.now - previousHistory.now >= previousHistory.bucket_seconds)
      ) {
        revalidatedHistory = true;
        requestHistory();
      }
    } catch (error) {
      if (!signal.aborted) {
        handlers.error(refusal(error).message);
        throw error;
      }
    }
  }
  const poll = createPoller({ ...clock, intervalMs: USAGE_POLL_MS, run: read });

  /** @param {boolean} [refreshHistory] */
  async function start(refreshHistory = true) {
    if (disposed) {
      return;
    }
    if (!hydrated) {
      hydrated = true;
      if (current) {
        handlers.live(current);
      }
      if (previousHistory && previousHistory.range === range) {
        void handlers.history(previousHistory).catch(() => {});
      }
    }
    if (!clock.isVisible()) {
      poll.start();
      return;
    }
    initial?.abort();
    const controller = new AbortController();
    initial = controller;
    try {
      await read(controller.signal, refreshHistory);
    } catch {
      // The meter shows the route error. Its poll backs off on continued failures.
    } finally {
      if (!controller.signal.aborted && !disposed) {
        poll.start();
      }
      if (initial === controller) {
        initial = null;
      }
    }
  }

  /** Nudge an immediate single-flight live meter refresh when SSE reports new WAL facts. */
  function nudgeLive() {
    if (disposed || initial || !clock.isVisible()) {
      return;
    }
    poll.nudge();
  }

  /** Trigger one live refresh on view resume only when no request is already in flight. */
  function refreshIfIdle() {
    if (disposed || initial || poll.state().inFlight || !clock.isVisible()) {
      return;
    }
    poll.nudge();
  }

  function stopHistoryRead() {
    historyPoll.stop();
    historical?.abort();
    historical = null;
  }

  /** @param {string} selected */
  function choose(selected) {
    if (disposed || selected === range || !RANGES.includes(selected)) {
      return;
    }
    stopHistoryRead();
    range = selected;
    const cachedRange = heldAt === null ? (historyByRange[range] ?? null) : null;
    previousHistory = cachedRange;
    emitSnapshot();
    handlers.chosen(range);
    if (cachedRange) {
      void handlers.history(cachedRange).catch(() => {});
    } else {
      handlers.historyStatus("", true, true);
    }
    revalidatedHistory = true;
    requestHistory();
  }

  /** The chosen live interval never changes the independent model-history query.
   * @param {string} selected */
  function chooseBucket(selected) {
    const next = LIVE_BUCKETS.find((value) => value === selected);
    if (disposed || !next || next === bucket) {
      return;
    }
    initial?.abort();
    poll.stop();
    bucket = next;
    current = null;
    emitSnapshot();
    handlers.bucketChosen(bucket);
    void start(false);
  }

  function toggleHistory() {
    const resume = heldAt !== null;
    heldAt = resume ? null : (previousHistory?.now ?? current?.now ?? clock.now() / 1000);
    stopHistoryRead();
    handlers.following(resume);
    if (
      resume ||
      previousHistory?.range !== range ||
      previousHistory.coverage.history_state === "indexing"
    ) {
      requestHistory();
    }
  }

  return {
    start,
    nudgeLive,
    refreshIfIdle,
    toggleHistory,
    choose,
    chooseBucket,
    dispose() {
      disposed = true;
      poll.dispose();
      historyPoll.dispose();
      initial?.abort();
      historical?.abort();
    },
  };
}
