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
  const fc = mb.filterControls;
  if (!fc?.liveToggle) {
    root.hidden = true;
    return;
  }
  const { formatInteger: count, formatNumber } = mb;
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
    `<span data-metric="input" data-axis="limit">↑ ${mb.escapeHtml(count(ceilings.input))}</span>` +
    '<span class="agents-meter-ruler-zero" data-metric="input" data-axis="zero">0</span>' +
    '<span class="agents-meter-ruler-zero" data-metric="output" data-axis="zero">0</span>' +
    `<span data-metric="output" data-axis="limit">↓ ${mb.escapeHtml(count(ceilings.output))}</span></div>` +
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
    value: el(`.agents-meter-reading[data-metric="${key}"] strong`),
  }));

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
        `<span aria-hidden="true">↑ ${mb.escapeHtml(count(packet.input))}</span>` +
        `<span aria-hidden="true">↓ ${mb.escapeHtml(count(packet.output))}</span>`;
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
          row.animate([{ transform: `translateY(${offset * 100}%)` }, { transform: "none" }], {
            duration: SLOT_SLIDE_MS,
            easing: "ease-out",
          });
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
    const pending = discovering(answer);
    const motion =
      hadLiveData && !pending && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    hadLiveData = !pending;
    const bins = clockBins(answer);
    if (plottedSeconds !== answer.bucket_seconds) {
      plottedSeconds = answer.bucket_seconds;
      ceilings = meterStartCeilings(plottedSeconds);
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
    for (const { key, value } of readings) {
      const rate = perMinute(answer.totals[key], answer);
      const average =
        key === "responses" ? formatNumber(rate, "one-decimal") : count(Math.round(rate));
      value.textContent = pending ? "—" : average;
      const label = key === "responses" ? "completed requests" : `${key} tokens`;
      value.dataset.tipText = pending
        ? "Session discovery in progress."
        : `${average} ${label} per minute. ${count(answer.totals[key])} in the last ${duration} min.`;
    }
    const intervalText = `${intervalLabel(answer.bucket_seconds)} per bar`;
    scaleText = `${intervalText} · Separate token scales`;
    scale.textContent = scaleText;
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
          bar.animate(
            [
              { transform: "translateX(calc(100% + var(--agents-meter-bin-gap)))" },
              { transform: "translateX(0)" },
            ],
            { duration: SLOT_SLIDE_MS, easing: "ease-out" },
          );
        }
        bar.toggleAttribute("data-current", bin === bins[bins.length - 1]);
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
  const view = doc.defaultView;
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
