// Request lifecycle shared by the mounted speedometer and its browserless session.
import { createPoller } from "./poller.js";
import { refusal } from "./support.js";
import { RANGES } from "./usage-model.js";

// A five-second bin can grow more than once before it rolls left. A recent Codex home
// with 16 sampled sources took 82–108 ms warm and 252 ms on its first populated read
// (2026-12-04). Hidden or inactive views do not poll.
export const USAGE_POLL_MS = 2000;
export const DEFAULT_HISTORY_RANGE = "15m";

/** @typedef {import("./usage-model.js").Usage} Usage */
/** @param {string} folder
 * @param {ReturnType<typeof import('./poller.js').browserClock>} clock
 * @param {{fetch:(params:{folder:string,range:string,now?:number},signal:AbortSignal)=>Promise<Usage>, history:(usage:Usage)=>Promise<void>,live:(usage:Usage)=>void, following:(pressed:boolean)=>void,chosen:(range:string)=>void,error:(message:string)=>void,historyStatus:(message:string,reading?:boolean)=>void}} handlers
 */
export function createUsageState(folder, clock, handlers) {
  let following = true;
  let disposed = false;
  let range = DEFAULT_HISTORY_RANGE;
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
    historical?.abort();
    historical = null;
    if (range === "live") {
      if (current) {
        await drawHistory(current);
      }
      return;
    }
    const controller = new AbortController();
    historical = controller;
    const params = { folder, range, ...(current ? { now: current.now } : {}) };
    try {
      const result = await handlers.fetch(params, controller.signal);
      if (!controller.signal.aborted) {
        await drawHistory(result);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        handlers.historyStatus(refusal(error).message);
      }
    } finally {
      if (historical === controller) {
        historical = null;
      }
    }
  }
  /** @param {AbortSignal} signal */
  async function read(signal) {
    try {
      const result = await handlers.fetch({ folder, range: "live" }, signal);
      if (signal.aborted || disposed) {
        return;
      }
      const previous = current;
      current = result;
      handlers.live(current);
      if (range === "live") {
        await drawHistory(current);
      } else if (
        !historical &&
        (!previousHistory ||
          previousHistory.range !== range ||
          JSON.stringify(previous?.latest) !== JSON.stringify(current.latest) ||
          current.now - previousHistory.now >= previousHistory.bucket_seconds)
      ) {
        await loadHistory();
      }
    } catch (error) {
      if (!signal.aborted) {
        handlers.error(refusal(error).message);
        throw error;
      }
    }
  }
  const poll = createPoller({ ...clock, intervalMs: USAGE_POLL_MS, run: read });
  async function start() {
    const controller = new AbortController();
    initial = controller;
    try {
      await read(controller.signal);
    } catch {
      // The meter shows the route error. Its poll backs off on continued failures.
    } finally {
      if (!controller.signal.aborted && !disposed && following) {
        poll.start();
      }
      if (initial === controller) {
        initial = null;
      }
    }
  }
  /** @param {string} selected */
  function choose(selected) {
    if (selected === range || !RANGES.includes(selected)) {
      return;
    }
    range = selected;
    handlers.chosen(range);
    handlers.historyStatus("Reading model history…", true);
    void loadHistory();
  }

  function toggle() {
    following = !following;
    handlers.following(following);
    if (following) {
      void start();
    } else {
      initial?.abort();
      poll.stop();
      historical?.abort();
      if (range !== "live" && previousHistory?.range !== range) {
        void loadHistory();
      }
    }
  }

  return {
    start,
    toggle,
    choose,
    dispose() {
      disposed = true;
      poll.dispose();
      initial?.abort();
      historical?.abort();
    },
  };
}
