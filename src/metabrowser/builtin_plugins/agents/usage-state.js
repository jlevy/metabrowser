// Request lifecycle shared by the mounted speedometer and its browserless session.
import { createPoller, isRetryable, PROGRESS_POLL_MS } from "./poller.js";
import { refusal } from "./support.js";
import { DEFAULT_LIVE_BUCKET, historyRangeLabel, LIVE_BUCKETS, RANGES } from "./usage-model.js";

// A five-second bin can grow more than once before it rolls left. A recent Codex home
// with 16 sampled sources took 82–108 ms warm and 252 ms on its first populated read
// (2026-12-04). Hidden or inactive views do not poll.
export const USAGE_POLL_MS = 2000;
export const DEFAULT_HISTORY_RANGE = "15m";

/** @typedef {import("./usage-model.js").Usage} Usage */
/** @typedef {(typeof LIVE_BUCKETS)[number]} LiveBucket */
/** @param {string} folder
 * @param {ReturnType<typeof import('./poller.js').browserClock>} clock
 * @param {{fetch:(params:{folder:string,range:string,bucket?:LiveBucket,now?:number},signal:AbortSignal)=>Promise<Usage>, history:(usage:Usage)=>Promise<void>,live:(usage:Usage)=>void, following:(pressed:boolean)=>void,chosen:(range:string)=>void,bucketChosen:(bucket:LiveBucket)=>void,error:(message:string)=>void,historyStatus:(message:string,preserveCharts?:boolean,reading?:boolean)=>void}} handlers
 */
export function createUsageState(folder, clock, handlers) {
  let disposed = false;
  let range = DEFAULT_HISTORY_RANGE;
  /** @type {LiveBucket} */
  let bucket = DEFAULT_LIVE_BUCKET;
  /** @type {number|null} */
  let heldAt = null;
  /** @type {Usage|null} */
  let current = null;
  /** @type {AbortController|null} */
  let initial = null;
  /** @type {AbortController|null} */
  let historical = null;
  /** @type {Usage|null} */
  let previousHistory = null;

  /** @param {Usage} answer */
  async function drawHistory(answer) {
    previousHistory = answer;
    await handlers.history(answer);
  }
  async function loadHistory() {
    if (historical || disposed) {
      return;
    }
    const controller = new AbortController();
    historical = controller;
    // A moving query shares one background job as the live meter advances. Only a
    // held clock identifies a historical job by an exact timestamp.
    const params = { folder, range, ...(heldAt === null ? {} : { now: heldAt }) };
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
        handlers.historyStatus(refusal(error).message, previousHistory?.range === range);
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
  // History discovery can finish while its time is held. Use the same
  // visibility, disposal and backoff rules as the catalog progress poll.
  const historyPoll = createPoller({ ...clock, intervalMs: PROGRESS_POLL_MS, run: loadHistory });
  function requestHistory() {
    // A retryable read has already displayed its error and armed the progress poll.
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
      handlers.live(current);
      if (
        refreshHistory &&
        heldAt === null &&
        !historical &&
        !historyPoll.state().running &&
        (!previousHistory ||
          previousHistory.range !== range ||
          JSON.stringify(previous?.latest) !== JSON.stringify(current.latest) ||
          current.now - previousHistory.now >= previousHistory.bucket_seconds)
      ) {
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
    previousHistory = null;
    range = selected;
    handlers.chosen(range);
    handlers.historyStatus(`Reading ${historyRangeLabel(range)} history…`, true, true);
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
