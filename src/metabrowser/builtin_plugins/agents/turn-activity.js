// Turn occupancy uses observed start/finish intervals, independently of metered responses.
// Uses the shell's shape-only loading progress while querying isolated Codex history stores.

import { createPoller, isRetryable, LIVE_POLL_MS } from "./poller.js";
import { refusal } from "./support.js";
import { intervalLabel, timeInterval } from "./usage-history.js";
import { expandedCeiling } from "./usage-model.js";

/** @typedef {{start:number,end:number,peak:number,agent_seconds:number}} ActivityBucket */
/** @typedef {{range:string,bucket_seconds:number,buckets:ActivityBucket[],coverage:{
 *   state:"indexing"|"ready"|"unavailable",partial:boolean,notes:string[],
 * }}} ActivityAnswer */

/**
 * @param {HTMLElement} host
 * @param {MetabrowserPublicSdk} mb
 * @param {string} folder
 * @param {ReturnType<typeof import("./poller.js").browserClock>} clock
 */
export function mountTurnActivity(host, mb, folder, clock) {
  const doc = host.ownerDocument;
  host.hidden = true;
  host.innerHTML =
    '<h5 class="agents-chart-heading">Active Codex sessions</h5>' +
    '<div class="agents-muted agents-turn-description"></div>' +
    '<div class="agents-meter-plot agents-turn-plot" role="list" aria-label="Peak Codex sessions with a turn in flight"></div>' +
    '<p class="agents-muted agents-turn-scale"></p>';
  const detail = /** @type {HTMLElement} */ (host.querySelector(".agents-turn-description"));
  const plot = /** @type {HTMLElement} */ (host.querySelector(".agents-turn-plot"));
  const scale = /** @type {HTMLElement} */ (host.querySelector(".agents-turn-scale"));
  const pendingProgress = mb.createLoadingProgress("updating", "Codex turn activity");
  const detailText = doc.createElement("span");
  /** @type {HTMLElement | null} */
  let activeDetailNode = null;

  /** @param {HTMLElement | null} next */
  function showDetail(next) {
    if (next === activeDetailNode) {
      return;
    }
    activeDetailNode?.remove();
    if (next) {
      detail.append(next);
    }
    activeDetailNode = next;
  }

  /** @type {Map<string,number>} */
  const ceilings = new Map();
  /** @type {{range:string,now?:number}|undefined} */
  let query;
  /** @type {AbortController | undefined} */
  let first;
  let enabled = false;
  let painted = false;
  let disposed = false;
  let signature = "";

  /** @param {ActivityAnswer} answer */
  function paint(answer) {
    const peak = Math.max(0, ...answer.buckets.map((bucket) => bucket.peak));
    const ceiling = expandedCeiling(ceilings.get(answer.range) ?? 4, peak);
    ceilings.set(answer.range, ceiling);
    const key = JSON.stringify([answer.range, answer.buckets, answer.coverage]);
    if (key === signature) {
      return;
    }
    signature = key;
    painted = true;
    detailText.textContent = `Peak ${mb.formatInteger(peak)} · Recorded turns in flight${answer.coverage.partial ? " · Partial coverage" : ""}`;
    showDetail(detailText);
    scale.textContent = `${intervalLabel(answer.bucket_seconds)} per bar · 0–${mb.formatInteger(ceiling)} sessions`;
    mb.tooltip.hide(plot);
    plot.replaceChildren(
      ...answer.buckets.map((bucket) => {
        const bin = doc.createElement("div");
        bin.className = "agents-meter-bin";
        bin.setAttribute("role", "listitem");
        const interval = timeInterval(bucket.start, bucket.end, answer.bucket_seconds, true);
        const mean = bucket.agent_seconds / (bucket.end - bucket.start);
        const facts = [
          interval,
          `Peak ${mb.formatInteger(bucket.peak)}`,
          `Mean ${mean.toFixed(1)}`,
        ];
        bin.setAttribute("aria-label", facts.join(", "));
        const fill = doc.createElement("span");
        fill.className = "agents-meter-fill agents-turn-fill";
        fill.style.height = `${(bucket.peak * 100) / ceiling}%`;
        bin.append(fill);
        bin.addEventListener("mouseenter", () => {
          mb.tooltip.show(
            facts
              .map(
                (fact, index) =>
                  `<div class="${index ? "tip-detail" : "tip-name"}">${mb.escapeHtml(fact)}</div>`,
              )
              .join(""),
            bin,
          );
        });
        bin.addEventListener("mouseleave", () => mb.tooltip.hide(bin));
        return bin;
      }),
    );
  }

  /** @param {AbortSignal} signal */
  async function read(signal) {
    if (!enabled || !query || disposed) {
      return;
    }
    if (!painted) {
      showDetail(pendingProgress);
    }
    try {
      const result = /** @type {ActivityAnswer} */ (
        /** @type {unknown} */ (
          await mb.fetchPluginData("agents", "turn-activity", { folder, ...query }, { signal })
        )
      );
      if (signal.aborted || disposed) {
        return;
      }
      if (result.coverage.state === "indexing") {
        poll.start();
        return;
      }
      poll.stop();
      if (result.coverage.state === "unavailable") {
        detailText.textContent = result.coverage.notes[0] ?? "Turn activity is unavailable.";
        showDetail(detailText);
        return;
      }
      paint(result);
    } catch (error) {
      if (signal.aborted || disposed) {
        return;
      }
      if (!painted) {
        detailText.textContent = refusal(error).message;
        showDetail(detailText);
      }
      if (isRetryable(error)) {
        poll.start();
        throw error;
      }
      poll.stop();
    }
  }
  const poll = createPoller({ ...clock, intervalMs: LIVE_POLL_MS, run: read });

  return {
    /** @param {boolean} next */
    enable(next) {
      enabled = next;
      host.hidden = !next;
      if (!next) {
        first?.abort();
        poll.stop();
      }
    },
    /** @param {{range:string, now:number}} answer @param {boolean} following */
    show(answer, following) {
      if (!enabled || disposed) {
        return;
      }
      const next = { range: answer.range, ...(following ? {} : { now: answer.now }) };
      if (
        query?.range === next.range &&
        query?.now === next.now &&
        (first || poll.state().running)
      ) {
        return;
      }
      query = next;
      first?.abort();
      poll.stop();
      first = new AbortController();
      const controller = first;
      void read(controller.signal)
        .catch(() => {})
        .finally(() => {
          if (first === controller) {
            first = undefined;
          }
        });
    },
    dispose() {
      disposed = true;
      first?.abort();
      poll.dispose();
      mb.tooltip.hide(plot);
    },
  };
}
