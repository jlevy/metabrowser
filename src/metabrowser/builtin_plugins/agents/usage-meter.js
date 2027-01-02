// The Agents home's speedometer follows the live clock. Model history can hold its own time.
// All transient loading surfaces use the shell's shape-only loading controls.

import { mountTurnActivity } from "./turn-activity.js";
import { createModelTones, paintUsageTone, usageModelLabel } from "./usage-colors.js";
import { intervalLabel, mountHistory, timeInterval } from "./usage-history.js";
import {
  clockBins,
  DEFAULT_LIVE_BUCKET,
  discovering,
  groupKey,
  historyRangeLabel,
  LIVE_BUCKETS,
  METER_CEILINGS,
  meterCeilings,
  meterStartCeilings,
  packetParts,
  perMinute,
  RANGES,
} from "./usage-model.js";
import { createUsageState, DEFAULT_HISTORY_RANGE, USAGE_POLL_MS } from "./usage-state.js";

/** @typedef {import("./usage-model.js").Usage} Usage */
/** @typedef {import("./usage-state.js").UsageCacheSnapshot} UsageCacheSnapshot */

const SLOT_SLIDE_MS = 320;
const PART_REVEAL_MS = 180;
const PART_STAGGER_SPAN_MS = 200;
const MAX_USAGE_SNAPSHOTS = 8;
/** @type {WeakMap<MetabrowserPublicSdk, Map<string, UsageCacheSnapshot>>} */
const usageSnapshotsBySdk = new WeakMap();

/** @param {MetabrowserPublicSdk} mb */
function usageSnapshotStore(mb) {
  let map = usageSnapshotsBySdk.get(mb);
  if (!map) {
    map = new Map();
    usageSnapshotsBySdk.set(mb, map);
  }
  return map;
}

/** @param {MetabrowserPublicSdk} mb @param {string} folder @param {UsageCacheSnapshot} snap */
function saveUsageSnapshot(mb, folder, snap) {
  const map = usageSnapshotStore(mb);
  map.delete(folder);
  map.set(folder, snap);
  while (map.size > MAX_USAGE_SNAPSHOTS) {
    const oldest = map.keys().next().value;
    if (oldest === undefined) {
      break;
    }
    map.delete(oldest);
  }
}

const server =
  // Lucide `server`
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="20" height="8" x="2" y="2" rx="2"/><rect width="20" height="8" x="2" y="14" rx="2"/><path d="M6 6h.01M6 18h.01"/></svg>';
const laptop =
  // Lucide `laptop`
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 16V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10l2 3a1 1 0 0 1-.9 1H2.9a1 1 0 0 1-.9-1l2-3Zm0 0h16"/></svg>';

/**
 * @param {HTMLElement} root
 * @param {MetabrowserPublicSdk} mb
 * @param {string} folder
 * @param {ReturnType<typeof import('./poller.js').browserClock>} clock
 */
export function mountMeter(root, mb, folder, clock) {
  const doc = root.ownerDocument;
  const view = doc.defaultView;
  const fc = mb.filterControls;
  if (!fc?.liveToggle) {
    root.hidden = true;
    return;
  }
  const { formatInteger: count, formatNumber } = mb;
  let disposed = false;
  let hasActiveBins = false;
  /** @type {HTMLElement[]} */
  let currentBins = [];
  let lastPhaseStr = "";
  let latestLiveAtMs = 0;
  /** @type {MetabrowserConveyorClock | null} */
  let conveyorClock = null;
  /** @type {(() => void) | null} */
  let stopClockVisibility = null;

  /**
   * Paint the active slot's horizontal phase sweep directly on the two `[data-current]`
   * bin elements (avoiding full-subtree style invalidation on `.agents-meter-lanes`) and
   * skip redundant writes when the formatted phase is unchanged.
   *
   * @param {string} phaseStr
   * @param {boolean} [force]
   */
  function paintSlotPhase(phaseStr, force = false) {
    if (!force && phaseStr === lastPhaseStr) {
      return;
    }
    lastPhaseStr = phaseStr;
    for (const bin of currentBins) {
      bin.style.setProperty("--agents-meter-slot-phase", phaseStr);
    }
  }

  /** @returns {MetabrowserMeterPrimitivesRuntime | null} */
  function meterPrimitives() {
    return view?.MetabrowserMeterPrimitives ?? null;
  }

  /** @returns {boolean} */
  function isReducedMotion() {
    const primitives = meterPrimitives();
    if (primitives) {
      return primitives.prefersReducedMotion(view);
    }
    try {
      return Boolean(view?.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
    } catch {
      return false;
    }
  }

  /**
   * Apply directional rate attributes and zero-muting through the shared MenuMeters
   * primitive once loaded, with matching attribute state on immediate cache hydration.
   *
   * @param {HTMLElement} target
   * @param {{ text?: string, zero: boolean, direction?: "up" | "down" | null }} options
   */
  function applyRate(target, options) {
    const primitives = meterPrimitives();
    if (primitives) {
      primitives.applyDirectionalRate(target, options);
      return;
    }
    if (typeof options.text === "string") {
      target.textContent = options.text;
    }
    target.dataset.zero = options.zero ? "true" : "false";
    if (options.direction === "up" || options.direction === "down") {
      target.dataset.direction = options.direction;
    } else if (options.direction === null) {
      delete target.dataset.direction;
    }
  }

  /**
   * @param {HTMLElement} target
   * @param {string} fromTransform
   * @param {boolean} allowMotion
   */
  function slideSlot(target, fromTransform, allowMotion) {
    if (!allowMotion) {
      return;
    }
    const primitives = meterPrimitives();
    if (primitives) {
      primitives.slideTrackElement(target, fromTransform, {
        durationMs: SLOT_SLIDE_MS,
        easing: "ease-out",
        reducedMotion: false,
      });
      return;
    }
    if (typeof target.animate === "function") {
      target.animate([{ transform: fromTransform }, { transform: "none" }], {
        duration: SLOT_SLIDE_MS,
        easing: "ease-out",
      });
    }
  }
  root.setAttribute("aria-label", "Token speedometer");
  root.innerHTML =
    '<div class="agents-heading-row agents-meter-head"><h3 class="section-heading agents-heading">Token speedometer</h3>' +
    '<div class="agents-meter-bucket" data-fit-joined></div></div>' +
    '<div class="agents-meter-lanes"></div>' +
    '<div class="agents-meter-coverage agents-muted"></div>' +
    '<div class="agents-meter-history-head"><h3 class="section-heading agents-heading">Model history</h3>' +
    '<div class="agents-meter-history-controls"><div class="agents-meter-range" data-fit-joined></div></div></div>' +
    '<div class="agents-meter-history"></div>';
  const el = (/** @type {string} */ selector) =>
    /** @type {HTMLElement} */ (root.querySelector(selector));
  const liveButton = fc.liveToggle(doc, true);
  liveButton.setAttribute("aria-label", "Follow model history live");
  liveButton.dataset.tipText = "Follow model history live";
  el(".agents-meter-history-controls").append(liveButton);
  const bucketChooser = el(".agents-meter-bucket");
  const modelTones = createModelTones();
  const history = mountHistory(el(".agents-meter-history"), mb, modelTones);
  const activitySection = doc.createElement("section");
  activitySection.className = "agents-turn-activity";
  root.append(activitySection);
  const activity = mountTurnActivity(activitySection, mb, folder, clock);
  /** @type {Usage | undefined} */
  let latestHistory;
  const lanes = el(".agents-meter-lanes");
  const coverage = el(".agents-meter-coverage");
  const sources = doc.createElement("details");
  const sourceSummary = doc.createElement("summary");
  sourceSummary.className = "section-disclosure-trigger disclosure-toggle";
  sourceSummary.textContent = "Meter sources";
  sourceSummary.setAttribute("aria-expanded", "false");
  sources.addEventListener("toggle", () =>
    sourceSummary.setAttribute("aria-expanded", String(sources.open)),
  );
  const sourceContent = doc.createElement("div");
  sourceContent.append(mb.createLoadingProgress("missing", "Meter sources"));
  sources.append(sourceSummary, sourceContent);
  const failure = doc.createElement("span");
  failure.setAttribute("role", "status");
  coverage.append(sources, failure);
  const chooser = el(".agents-meter-range");
  const flow = doc.createElement("span");
  flow.className = "agents-meter-flow";
  flow.setAttribute("role", "img");
  flow.setAttribute(
    "aria-label",
    "Input to the server, output to the laptop, reported on completion",
  );
  flow.innerHTML =
    server +
    '<span class="agents-flow-arrows" aria-hidden="true"><span>↑<i></i></span><span>↓<i></i></span></span>' +
    laptop;
  const flowArrows = [...flow.querySelectorAll(".agents-flow-arrows > span")];
  for (const arrow of flowArrows) {
    if (arrow instanceof HTMLElement) {
      paintUsageTone(arrow, null);
    }
  }
  const feed = doc.createElement("div");
  feed.className = "agents-meter-feed";
  feed.innerHTML =
    '<ol aria-label="Recent requests"></ol>' +
    '<div class="agents-meter-feed-status agents-muted"></div>';
  const feedList = /** @type {HTMLOListElement} */ (feed.querySelector("ol"));
  const feedStatus = /** @type {HTMLElement} */ (feed.querySelector(".agents-meter-feed-status"));
  const feedPending = mb.createLoadingProgress("missing", "Recent requests");
  feedStatus.append(feedPending);
  let followingHistory = true;
  let previousPacket = "";
  let coverageKey = "";

  let plottedSeconds = 0;
  let hadLiveData = false;
  let ceilings = { ...METER_CEILINGS };
  const recorded = "A request counts when its response is recorded in the session log.";
  const rateReading = (/** @type {string} */ key, /** @type {string} */ label) =>
    `<div class="agents-meter-reading" data-metric="${key}"><span>${label} per minute</span><strong>—</strong></div>`;
  lanes.innerHTML =
    '<section class="agents-meter-lane" data-metric="responses">' +
    `<h4 class="section-heading agents-heading" data-tip-text="${recorded}">Completed requests</h4>` +
    '<div class="agents-meter-ruler" aria-hidden="true">' +
    `<span>${mb.escapeHtml(formatNumber(ceilings.responses, "compact"))}</span><span>0</span></div>` +
    `<div class="agents-meter-plot" data-ceiling="${ceilings.responses}" role="list"></div>` +
    rateReading("responses", "Requests") +
    "</section>" +
    '<section class="agents-meter-lane" data-metric="tokens">' +
    '<h4 class="section-heading agents-heading">Tokens</h4>' +
    '<div class="agents-meter-ruler" aria-hidden="true">' +
    `<span data-metric="input" data-axis="limit" data-direction="up">↑ ${mb.escapeHtml(count(ceilings.input))}</span>` +
    '<span class="agents-meter-ruler-zero" data-metric="input" data-axis="zero">0</span>' +
    '<span class="agents-meter-ruler-zero" data-metric="output" data-axis="zero">0</span>' +
    `<span data-metric="output" data-axis="limit" data-direction="down">↓ ${mb.escapeHtml(count(ceilings.output))}</span></div>` +
    `<div class="agents-meter-plot agents-meter-token-plot" data-input-ceiling="${ceilings.input}" data-output-ceiling="${ceilings.output}" role="list">` +
    '<span class="agents-meter-zero" data-metric="input" aria-hidden="true"></span>' +
    '<span class="agents-meter-zero" data-metric="output" aria-hidden="true"></span></div>' +
    '<div class="agents-meter-token-readings">' +
    rateReading("input", "Input tokens") +
    rateReading("output", "Output tokens") +
    "</div></section>" +
    '<div class="agents-meter-scale"></div>';
  lanes.prepend(feed, flow);
  const scale = el(".agents-meter-lanes > .agents-meter-scale");
  const scalePending = mb.createLoadingProgress("updating", "Live bar interval");
  let scaleText = "Per time bin · Separate token scales";
  scale.textContent = scaleText;
  const plotViews = /** @type {const} */ ([
    { metric: "responses", keys: ["responses"] },
    { metric: "tokens", keys: ["input", "output"] },
  ]).map((view) => {
    const node = el(`.agents-meter-lanes > [data-metric="${view.metric}"]`);
    return {
      ...view,
      node,
      plot: /** @type {HTMLElement} */ (node.querySelector(".agents-meter-plot")),
      ruler: /** @type {HTMLElement} */ (node.querySelector(".agents-meter-ruler")),
      bins: /** @type {Map<number, HTMLElement>} */ (new Map()),
    };
  });
  const readings = /** @type {const} */ (["responses", "input", "output"]).map((key) => ({
    key,
    direction: /** @type {"up" | "down" | null} */ (
      key === "input" ? "up" : key === "output" ? "down" : null
    ),
    value: el(`.agents-meter-reading[data-metric="${key}"] strong`),
  }));
  for (const { value, direction } of readings) {
    applyRate(value, { zero: true, direction });
  }

  /**
   * Bind the shared MenuMeters monotonic conveyor clock once `meter-primitives` is present.
   * Drives `--agents-meter-slot-phase` inside the live bin when active and pauses rAF
   * automatically (0% idle CPU) when all bins are idle, the tab/view is hidden or suspended,
   * or `prefers-reduced-motion: reduce` is active.
   */
  function ensureConveyorClock() {
    if (disposed || conveyorClock) {
      return conveyorClock;
    }
    const primitives = meterPrimitives();
    if (!primitives) {
      return null;
    }
    conveyorClock = primitives.createConveyorClock({
      now: () => clock.now(),
      requestAnimationFrame:
        typeof view?.requestAnimationFrame === "function"
          ? view.requestAnimationFrame.bind(view)
          : undefined,
      cancelAnimationFrame:
        typeof view?.cancelAnimationFrame === "function"
          ? view.cancelAnimationFrame.bind(view)
          : undefined,
      prefersReducedMotion: () => primitives.prefersReducedMotion(view),
      isHidden: () => !clock.isVisible(),
      bucketMs: plottedSeconds > 0 ? plottedSeconds * 1000 : 5000,
      isActive: () => hasActiveBins,
      onTick(tick) {
        paintSlotPhase(tick.phase.toFixed(3));
      },
    });
    stopClockVisibility = clock.subscribeVisibility(() => {
      conveyorClock?.setHidden(!clock.isVisible());
    });
    return conveyorClock;
  }

  /** @param {Usage} answer @param {number} [receivedAtMs] */
  function syncConveyorFromUsage(answer, receivedAtMs) {
    const conv = ensureConveyorClock();
    if (
      !conv ||
      !Number.isFinite(answer.bucket_seconds) ||
      answer.bucket_seconds <= 0 ||
      !Number.isFinite(answer.now)
    ) {
      return;
    }
    const bucketMs = answer.bucket_seconds * 1000;
    const headSlot = Math.floor(answer.now / answer.bucket_seconds);
    const slotOffsetMs = Math.max(
      0,
      Math.min(bucketMs - 1, Math.round((answer.now - headSlot * answer.bucket_seconds) * 1000)),
    );
    const anchorAtMs =
      typeof receivedAtMs === "number" && Number.isFinite(receivedAtMs)
        ? receivedAtMs
        : clock.now();
    conv.syncAnchor({
      headSlot,
      slotOffsetMs,
      receivedAtMs: anchorAtMs,
      bucketMs,
    });
    conv.step(clock.now());
  }

  if (!ensureConveyorClock() && typeof mb.ensureAsset === "function") {
    void mb
      .ensureAsset("meter-primitives")
      .then(() => {
        if (disposed) {
          return;
        }
        ensureConveyorClock();
        if (latestLive) {
          syncConveyorFromUsage(latestLive, latestLiveAtMs || clock.now());
        }
      })
      .catch(() => {});
  }

  let feedSignature = "";
  /** @type {Map<string, number>} */
  let feedSlots = new Map();

  /**
   * @param {import('./usage-model.js').RecentPacket[]} packets
   * @param {import('./usage-model.js').ModelIdentity[]} identities
   * @param {ReturnType<typeof modelTones.assign>} tones
   * @param {boolean} motion
   */
  function paintFeed(packets, identities, tones, motion) {
    const signature = JSON.stringify(packets);
    if (signature === feedSignature) {
      return;
    }
    feedSignature = signature;
    /** @type {Map<string, number>} */
    const nextSlots = new Map();
    const rows = packets.map((packet, index) => {
      const label = usageModelLabel(packet, identities);
      const input = `${count(packet.input)} input tokens`;
      const output = `${count(packet.output)} output tokens`;
      const row = doc.createElement("li");
      const details = [
        [packet.cached_input, "reused input tokens"],
        [packet.cache_write_input, "stored input tokens"],
        [packet.reasoning_output, "reasoning output tokens"],
      ].flatMap(([amount, description]) =>
        typeof amount === "number" ? [`${count(amount)} ${description}`] : [],
      );
      row.dataset.tipLines = JSON.stringify([label, input, output, ...details]);
      row.setAttribute("aria-label", `${label}, ${input}, ${output}`);
      row.innerHTML =
        `<span class="agents-meter-feed-model"><i class="agents-model-mark" aria-hidden="true"></i>${mb.escapeHtml(label)}</span>` +
        `<span class="agents-meter-feed-rate" aria-hidden="true"></span>` +
        `<span class="agents-meter-feed-rate" aria-hidden="true"></span>`;
      const [inputCell, outputCell] = /** @type {NodeListOf<HTMLElement>} */ (
        row.querySelectorAll(".agents-meter-feed-rate")
      );
      if (inputCell) {
        applyRate(inputCell, {
          text: `↑ ${count(packet.input)}`,
          zero: !(packet.input > 0),
          direction: "up",
        });
      }
      if (outputCell) {
        applyRate(outputCell, {
          text: `↓ ${count(packet.output)}`,
          zero: !(packet.output > 0),
          direction: "down",
        });
      }
      paintUsageTone(row, tones.get(groupKey(packet)) ?? null);
      nextSlots.set(packet.id, index - packets.length);
      return row;
    });
    for (const row of feedList.children) {
      if (row instanceof HTMLElement) {
        mb.tooltip.hide(row);
      }
    }
    feedList.replaceChildren(...rows);
    if (motion) {
      for (const [index, row] of rows.entries()) {
        const id = packets[index].id;
        const offset = (feedSlots.get(id) ?? 0) - (index - packets.length);
        if (offset !== 0) {
          slideSlot(row, `translateY(${offset * 100}%)`, motion);
        }
      }
    }
    feedSlots = nextSlots;
  }

  /** @param {HTMLElement} fill @param {import('./usage-model.js').Bucket} bin
   * @param {import('./usage-model.js').Metric} key @param {number} ceiling
   * @param {ReturnType<typeof modelTones.assign>} tones
   * @param {number|null} revealDelay */
  function paintParts(fill, bin, key, ceiling, tones, revealDelay) {
    const parts = packetParts(bin, key);
    const signature = JSON.stringify(parts);
    fill.dataset.ceiling = String(ceiling);
    fill.style.height = `${(bin[key] * 100) / ceiling}%`;
    if (fill.dataset.parts === signature) {
      return;
    }
    fill.dataset.parts = signature;
    const previous = new Map(
      [...fill.querySelectorAll("i[data-part-key]")]
        .filter((node) => node instanceof HTMLElement)
        .map((node) => [node.dataset.partKey, node]),
    );
    /** @type {Map<string, number>} */
    const occurrences = new Map();
    /** @type {Array<{node:HTMLElement,at:number}>} */
    const arrivals = [];
    const marks = parts.map(({ amount, group, combined, at }) => {
      const owner = group ? groupKey(group) : null;
      const identity = JSON.stringify([at, owner]);
      const occurrence = occurrences.get(identity) ?? 0;
      occurrences.set(identity, occurrence + 1);
      const id = `${identity}:${occurrence}`;
      const existing = previous.get(id);
      const part = existing ?? doc.createElement("i");
      part.className = "agents-meter-segment";
      part.dataset.partKey = id;
      part.style.flexGrow = String(amount);
      part.dataset.combined = String(combined);
      if (group) {
        part.dataset.agent = group.agent;
        part.dataset.model = group.model ?? "";
      }
      paintUsageTone(
        part,
        key === "responses" || owner === null ? null : (tones.get(owner) ?? null),
      );
      if (!existing && at !== undefined) {
        arrivals.push({ node: part, at });
      }
      return part;
    });
    fill.replaceChildren(...marks);
    if (revealDelay !== null) {
      const stagger = Math.min(60, PART_STAGGER_SPAN_MS / Math.max(1, arrivals.length));
      for (const [index, { node }] of arrivals.sort((a, b) => a.at - b.at).entries()) {
        node.animate([{ transform: "scaleY(0)" }, { transform: "scaleY(1)" }], {
          delay: revealDelay + index * stagger,
          duration: PART_REVEAL_MS,
          easing: "ease-out",
          fill: "backwards",
        });
      }
    }
  }

  /** @param {Usage} answer */
  function paintCoverage(answer) {
    const historyPricing = latestHistory?.pricing;
    const nextKey = JSON.stringify([answer.coverage, historyPricing ?? null]);
    if (coverageKey === nextKey) {
      return;
    }
    coverageKey = nextKey;
    const sampled = answer.coverage.sampled_files;
    sourceSummary.textContent = `Meter sources · ${count(sampled)} sampled${answer.coverage.partial ? " · Partial coverage" : ""}`;
    let pricingHtml = "";
    if (historyPricing) {
      if (historyPricing.available) {
        pricingHtml = `<p>Pricing engine: urollup (${mb.escapeHtml(historyPricing.version ?? "installed")}). Built-in WAL ledger token totals are never mixed with urollup totals.</p>`;
      } else if (historyPricing.reason) {
        const cmd = historyPricing.remedy?.command
          ? ` <code>${mb.escapeHtml(historyPricing.remedy.command)}</code>`
          : "";
        pricingHtml = `<p>${mb.escapeHtml(historyPricing.reason)}${cmd}</p>`;
      }
    }
    sourceContent.innerHTML =
      `<p>Built-in WAL ledger + live tail checks every ${USAGE_POLL_MS / 1000} seconds while this view is visible (nudged on live writes).</p>` +
      pricingHtml +
      (answer.coverage.notes.length
        ? `<ul>${answer.coverage.notes.map((note) => `<li>${mb.escapeHtml(note)}</li>`).join("")}</ul>`
        : "") +
      `<ul class="agents-meter-source-paths">${answer.coverage.sources.map((path) => `<li>${mb.escapeHtml(path)}</li>`).join("")}</ul>`;
  }

  /** @type {Usage | undefined} */
  let latestLive;

  /** @param {Usage} answer */
  function paintLive(answer) {
    latestLive = answer;
    latestLiveAtMs = clock.now();
    const pending = discovering(answer);
    const motion = hadLiveData && !pending && !isReducedMotion();
    hadLiveData = !pending;
    const bins = clockBins(answer);
    hasActiveBins =
      !pending && bins.some((bin) => bin.responses > 0 || bin.input > 0 || bin.output > 0);
    if (plottedSeconds !== answer.bucket_seconds) {
      plottedSeconds = answer.bucket_seconds;
      ceilings = meterStartCeilings(plottedSeconds);
      currentBins = [];
      lastPhaseStr = "";
      for (const view of plotViews) {
        for (const bar of view.bins.values()) {
          mb.tooltip.hide(bar);
          bar.remove();
        }
        view.bins.clear();
      }
    }
    ceilings = meterCeilings(ceilings, bins);
    const minutes = (answer.now - answer.start) / 60;
    const duration = count(minutes);
    lanes.removeAttribute("aria-busy");
    const recent = answer.recent ?? [];
    const identities = [
      ...answer.groups,
      ...bins.flatMap((bin) => [...bin.groups, ...bin.segments]),
      ...recent,
    ];
    const tones = modelTones.assign(identities);
    paintFeed(recent, identities, tones, motion);
    feedStatus.hidden = recent.length > 0;
    if (!feedStatus.hidden) {
      if (pending) {
        if (!feedStatus.contains(feedPending)) {
          feedStatus.replaceChildren(feedPending);
        }
      } else {
        feedStatus.textContent = "No recent requests";
      }
    }
    for (const { key, direction, value } of readings) {
      const rate = perMinute(answer.totals[key], answer);
      const average =
        key === "responses" ? formatNumber(rate, "one-decimal") : count(Math.round(rate));
      applyRate(value, {
        text: pending ? "—" : average,
        zero: pending || !(rate > 0),
        direction,
      });
      const label = key === "responses" ? "completed requests" : `${key} tokens`;
      value.dataset.tipText = pending
        ? "Session discovery in progress."
        : `${average} ${label} per minute. ${count(answer.totals[key])} in the last ${duration} min.`;
    }
    const intervalText = `${intervalLabel(answer.bucket_seconds)} per bar`;
    const scaleTextNext = `${intervalText} · Separate token scales`;
    scaleText = scaleTextNext;
    scale.textContent = scaleText;
    /** @type {HTMLElement[]} */
    const nextCurrentBins = [];
    for (const view of plotViews) {
      const { metric, plot, ruler, bins: nodes } = view;
      const tokens = metric === "tokens";
      if (tokens) {
        for (const key of view.keys) {
          const limit = ruler.querySelector(`[data-metric="${key}"][data-axis="limit"]`);
          if (limit) {
            limit.textContent = `${key === "input" ? "↑" : "↓"} ${count(ceilings[key])}`;
          }
        }
        plot.dataset.inputCeiling = String(ceilings.input);
        plot.dataset.outputCeiling = String(ceilings.output);
      } else {
        if (ruler.firstElementChild) {
          ruler.firstElementChild.textContent = formatNumber(ceilings.responses, "compact");
        }
        plot.dataset.ceiling = String(ceilings.responses);
      }
      const axis = tokens
        ? `Separate scales run from 0 to ${count(ceilings.input)} tokens upward for input and from 0 to ${count(ceilings.output)} tokens downward for output.`
        : `0 to ${count(ceilings.responses)} completed requests. ${recorded}`;
      plot.setAttribute(
        "aria-label",
        `${tokens ? "Input and output tokens" : "Completed requests"} per ${answer.bucket_seconds} seconds. ${axis}`,
      );
      plot.dataset.bucketSeconds = String(answer.bucket_seconds);
      let halfPixels = 0;
      const before = bins[0].start;
      const wasFirst = nodes.keys().next().value;
      const shift = motion && wasFirst !== undefined && before - wasFirst === answer.bucket_seconds;
      for (const [at, node] of nodes) {
        if (at < before || at > answer.now) {
          mb.tooltip.hide(node);
          node.remove();
          nodes.delete(at);
        }
      }
      for (const bin of bins) {
        let bar = nodes.get(bin.start);
        const reveal = motion && (bar !== undefined || shift) && bin === bins.at(-1);
        if (!bar) {
          bar = doc.createElement("div");
          bar.className = "agents-meter-bin";
          bar.dataset.start = String(bin.start);
          bar.setAttribute("role", "listitem");
          for (const key of view.keys) {
            const fill = doc.createElement("span");
            fill.className = "agents-meter-fill";
            fill.dataset.metric = key;
            if (tokens) {
              const half = doc.createElement("span");
              half.className = "agents-meter-half";
              half.dataset.metric = key;
              half.append(fill);
              bar.append(half);
            } else {
              bar.append(fill);
            }
          }
          plot.append(bar);
          nodes.set(bin.start, bar);
        }
        if (shift) {
          slideSlot(bar, "translateX(calc(100% + var(--agents-meter-bin-gap)))", motion);
        }
        const isCurrent = bin === bins[bins.length - 1];
        bar.toggleAttribute("data-current", isCurrent);
        if (isCurrent) {
          nextCurrentBins.push(bar);
        }
        if (!tokens) {
          bar.dataset.idle = bin.responses <= 0 ? "true" : "false";
        }
        const interval = timeInterval(
          Math.max(bin.start, answer.start),
          Math.min(bin.start + answer.bucket_seconds, answer.now),
          answer.bucket_seconds,
        );
        const lines = [
          interval,
          `${count(bin.responses)} completed ${bin.responses === 1 ? "request" : "requests"}`,
          `${count(bin.input)} input tokens`,
          `${count(bin.output)} output tokens`,
        ];
        if (bin.segments_omitted) {
          lines.push(`${count(bin.segments_omitted)} completed requests combined`);
        }
        for (const group of bin.groups) {
          lines.push(
            `${usageModelLabel(group, identities)}: ${count(group.input)} input tokens, ${count(group.output)} output tokens`,
          );
        }
        let subpixel = false;
        if (tokens) {
          if (bin === bins[0]) {
            halfPixels =
              bar.querySelector(".agents-meter-half")?.getBoundingClientRect().height ?? 0;
          }
          for (const key of view.keys) {
            const half = bar.querySelector(`.agents-meter-half[data-metric="${key}"]`);
            const tiny =
              halfPixels > 0 && bin[key] > 0 && (bin[key] / ceilings[key]) * halfPixels < 1;
            if (half instanceof HTMLElement) {
              half.dataset.ceiling = String(ceilings[key]);
              half.dataset.idle = bin[key] <= 0 ? "true" : "false";
            }
            half?.toggleAttribute("data-subpixel", tiny);
            subpixel ||= tiny;
          }
          if (subpixel) {
            lines.push(
              "A hairline marks nonzero tokens below one display pixel. Counts are exact.",
            );
          }
        }
        bar.setAttribute("aria-label", pending ? "Session activity" : lines.join(", "));
        bar.dataset.tipLines = pending ? "" : JSON.stringify(lines);
        for (const key of view.keys) {
          const fill = /** @type {HTMLElement} */ (
            bar.querySelector(`.agents-meter-fill[data-metric="${key}"]`)
          );
          paintParts(
            fill,
            bin,
            key,
            ceilings[key],
            tones,
            reveal ? (shift ? SLOT_SLIDE_MS : 0) : null,
          );
        }
      }
    }
    for (const oldBin of currentBins) {
      if (!nextCurrentBins.includes(oldBin)) {
        oldBin.style.removeProperty("--agents-meter-slot-phase");
      }
    }
    currentBins = nextCurrentBins;
    syncConveyorFromUsage(answer, latestLiveAtMs);
    if (!conveyorClock) {
      paintSlotPhase("0.000", true);
    } else if (lastPhaseStr) {
      paintSlotPhase(lastPhaseStr, true);
    }
    const packet = recent.at(-1);
    for (const arrow of flowArrows) {
      if (arrow instanceof HTMLElement) {
        paintUsageTone(arrow, packet ? (tones.get(groupKey(packet)) ?? null) : null);
        arrow.dataset.agent = packet?.agent ?? "";
        arrow.dataset.model = packet?.model ?? "";
      }
    }
    const flowLabel = packet
      ? `Latest completion from ${usageModelLabel(packet, identities)}. ${count(packet.input)} input tokens to the server, ${count(packet.output)} output tokens to the laptop.`
      : "No recent completed requests.";
    flow.setAttribute("aria-label", flowLabel);
    flow.dataset.tipText = flowLabel;
    if (packet) {
      const identity = packet.id;
      if (identity !== previousPacket) {
        if (previousPacket && motion) {
          for (const [index, dot] of [
            ...flow.querySelectorAll(".agents-flow-arrows i"),
          ].entries()) {
            if (packet[index === 0 ? "input" : "output"] === 0) {
              continue;
            }
            const offset = index === 0 ? 6 : -6;
            dot.animate(
              [
                { transform: `translateY(${offset}px)`, opacity: 0 },
                { offset: 0.18, opacity: 0.85 },
                { offset: 0.82, opacity: 0.85 },
                { transform: `translateY(${-offset}px)`, opacity: 0 },
              ],
              { duration: 1500 },
            );
          }
        }
        previousPacket = identity;
      }
    }
    paintCoverage(answer);
    failure.textContent = "";
  }

  /** @param {string} range */
  function updateChooser(range) {
    if (!fc) {
      return;
    }
    const restore = fc.keepFocus(chooser);
    chooser.innerHTML = fc.groupHtml({
      key: "usage-range",
      label: "Model history range",
      select: "one",
      layout: "joined",
      value: range,
      options: RANGES.map((value) => ({ value, label: historyRangeLabel(value) })),
    });
    restore();
    fc.fitJoinedGroups?.(chooser);
  }
  const cachedUsage = usageSnapshotStore(mb).get(folder) ?? null;
  updateChooser(cachedUsage?.range ?? DEFAULT_HISTORY_RANGE);

  /** @param {string} bucket */
  function updateBucketChooser(bucket) {
    if (!fc) {
      return;
    }
    const restore = fc.keepFocus(bucketChooser);
    bucketChooser.innerHTML = fc.groupHtml({
      key: "usage-bucket",
      label: "Live bar interval",
      select: "one",
      layout: "joined",
      value: bucket,
      options: LIVE_BUCKETS.map((value) => ({ value, label: value })),
    });
    restore();
    fc.fitJoinedGroups?.(bucketChooser);
  }
  updateBucketChooser(cachedUsage?.bucket ?? DEFAULT_LIVE_BUCKET);

  const state = createUsageState(
    folder,
    clock,
    {
      fetch: async (params, signal) =>
        /** @type {Usage} */ (
          /** @type {unknown} */ (await mb.fetchPluginData("agents", "usage", params, { signal }))
        ),
      live: paintLive,
      async history(answer) {
        latestHistory = answer;
        if (latestLive) {
          paintCoverage(latestLive);
        }
        activity.show(answer, followingHistory);
        await history.paint(answer);
      },
      historyStatus: history.status,
      error: (message) => {
        if (lanes.hasAttribute("aria-busy")) {
          lanes.removeAttribute("aria-busy");
          scale.textContent = scaleText;
        }
        failure.textContent = message;
        if (!feedStatus.hidden && feedStatus.contains(feedPending)) {
          feedStatus.textContent = "Activity unavailable.";
        }
      },
      chosen: updateChooser,
      bucketChosen: (bucket) => {
        updateBucketChooser(bucket);
        lanes.setAttribute("aria-busy", "true");
        scalePending.classList.remove("mb-delayed-loading");
        scale.replaceChildren(scalePending);
      },
      following: (pressed) => {
        followingHistory = pressed;
        fc.setTogglePressed?.(liveButton, pressed);
        if (!pressed && latestHistory) {
          activity.show(latestHistory, false);
        }
      },
    },
    {
      cache: cachedUsage,
      onSnapshot: (snap) => saveUsageSnapshot(mb, folder, snap),
    },
  );
  const unbind = fc.bind(chooser, { onChange: (_key, value) => state.choose(value) });
  const unbindBucket = fc.bind(bucketChooser, {
    onChange: (_key, value) => state.chooseBucket(value),
  });
  /** Keep joined chip groups wrapped whenever the meter pane is narrower than their row. */
  const fitChoosers = () => {
    fc.fitJoinedGroups?.(chooser);
    fc.fitJoinedGroups?.(bucketChooser);
  };
  /** @type {number | null} */
  let fitFrame = null;
  const chooserResize =
    view && typeof view.ResizeObserver === "function"
      ? new view.ResizeObserver(() => {
          if (fitFrame !== null) {
            return;
          }
          fitFrame = view.requestAnimationFrame(() => {
            fitFrame = null;
            fitChoosers();
          });
        })
      : null;
  chooserResize?.observe(root);
  fitChoosers();

  /** @param {MouseEvent} event */
  function hover(event) {
    const anchor = /** @type {HTMLElement|null} */ (
      event.target instanceof Element
        ? event.target.closest(".agents-meter-bin[data-tip-lines], .agents-meter-feed li")
        : null
    );
    if (
      !anchor?.dataset.tipLines ||
      (event.relatedTarget instanceof Node && anchor.contains(event.relatedTarget))
    ) {
      return;
    }
    if (event.type === "mouseout") {
      mb.tooltip.hide(anchor);
    } else {
      const [heading, ...facts] = /** @type {string[]} */ (JSON.parse(anchor.dataset.tipLines));
      mb.tooltip.show(
        `<div class="tip-name">${mb.escapeHtml(heading)}</div>` +
          facts.map((fact) => `<div class="tip-detail">${mb.escapeHtml(fact)}</div>`).join(""),
        anchor,
      );
    }
  }
  lanes.addEventListener("mouseover", hover);
  lanes.addEventListener("mouseout", hover);
  liveButton.addEventListener("click", state.toggleHistory);
  if (!cachedUsage?.historyByRange?.[cachedUsage.range]) {
    history.status("", true, true);
  }
  void state.start();

  return {
    /** @param {boolean} enabled */
    showTurnActivity(enabled) {
      activity.enable(enabled);
      if (latestHistory) {
        activity.show(latestHistory, followingHistory);
      }
    },
    nudge() {
      state.nudgeLive();
    },
    refreshIfIdle() {
      state.refreshIfIdle();
    },
    dispose() {
      disposed = true;
      currentBins = [];
      lastPhaseStr = "";
      stopClockVisibility?.();
      stopClockVisibility = null;
      conveyorClock?.dispose();
      conveyorClock = null;
      chooserResize?.disconnect();
      if (fitFrame !== null) {
        view?.cancelAnimationFrame(fitFrame);
        fitFrame = null;
      }
      activity.dispose();
      state.dispose();
      unbind();
      unbindBucket();
      lanes.removeEventListener("mouseover", hover);
      lanes.removeEventListener("mouseout", hover);
      history.dispose();
      modelTones.clear();
      mb.tooltip.hide(root);
      liveButton.removeEventListener("click", state.toggleHistory);
    },
  };
}
