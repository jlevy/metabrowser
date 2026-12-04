// Mounted only in a folder offering the Agents home. A stopped meter holds its last
// observation, including when asking for another history range at that observation time.

import { paintIndexStatus } from "./support.js";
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
  packetFlowScales,
  packetParts,
  perMinute,
  RANGES,
} from "./usage-model.js";
import { createUsageState, DEFAULT_HISTORY_RANGE, USAGE_POLL_MS } from "./usage-state.js";

/** @typedef {import("./usage-model.js").Usage} Usage */

const SLOT_SLIDE_MS = 320;
const PART_REVEAL_MS = 180;
const PART_STAGGER_SPAN_MS = 200;

const deviceStroke =
  'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"';
const server =
  // Lucide `server`
  `<svg ${deviceStroke}><rect width="20" height="8" x="2" y="2" rx="2"/><rect width="20" height="8" x="2" y="14" rx="2"/><path d="M6 6h.01M6 18h.01"/></svg>`;
const laptop =
  // Lucide `laptop`
  `<svg ${deviceStroke}><path d="M4 16V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10l2 3a1 1 0 0 1-.9 1H2.9a1 1 0 0 1-.9-1l2-3Zm0 0h16"/></svg>`;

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
    '<div class="agents-meter-live-controls"><div class="agents-meter-bucket" data-fit-joined></div></div></div>' +
    '<div class="agents-meter-latest"></div>' +
    '<div class="agents-meter-lanes"></div>' +
    '<div class="agents-meter-coverage agents-muted"></div>' +
    '<div class="agents-meter-history-head"><h3 class="section-heading agents-heading">Model history</h3><div class="agents-meter-range" data-fit-joined></div></div>' +
    '<div class="agents-meter-history"></div>';
  const el = (/** @type {string} */ selector) =>
    /** @type {HTMLElement} */ (root.querySelector(selector));
  const liveButton = fc.liveToggle(doc, true);
  el(".agents-meter-live-controls").append(liveButton);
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
  const latest = el(".agents-meter-latest");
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
  sourceContent.textContent = "Reading metering sources…";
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
  const last = doc.createElement("div");
  last.className = "agents-meter-packet";
  last.innerHTML =
    '<div class="agents-meter-packet-heading"><span class="agents-meter-label">Latest response</span>' +
    '<span class="agents-meter-model">Waiting for activity…</span></div>' +
    '<dl class="agents-meter-packet-values"></dl>';
  const model = /** @type {HTMLElement} */ (last.querySelector(".agents-meter-model"));
  const packetValues = /** @type {HTMLElement} */ (last.querySelector("dl"));
  const packetLabels = ["Input", "Output", "Reused input", "Stored input", "Reasoning"];
  packetValues.innerHTML = packetLabels
    .map((label) => `<div><dt>${label}</dt><dd data-tip-text="Unreported">—</dd></div>`)
    .join("");
  const values = [...packetValues.querySelectorAll("dd")];
  const scope = doc.createElement("p");
  scope.className = "agents-meter-scope agents-muted";
  scope.textContent = "Live window";
  latest.append(scope, flow, last);
  let following = true;
  let previousPacket = "";
  let coverageKey = "";

  let plottedSeconds = 0;
  let hadLiveData = false;
  let ceilings = { ...METER_CEILINGS };
  const recorded = "A request counts when its response is recorded in the session log.";
  lanes.innerHTML =
    '<section class="agents-meter-lane" data-metric="responses">' +
    `<h4 class="section-heading agents-heading" data-tip-text="${recorded}">Completed requests</h4>` +
    '<div class="agents-meter-reading"><strong>—</strong><span> / min</span></div>' +
    '<div class="agents-meter-chart"><div class="agents-meter-ruler" aria-hidden="true">' +
    `<span>${mb.escapeHtml(formatNumber(ceilings.responses, "compact"))}</span><span>0</span></div>` +
    `<div class="agents-meter-plot" data-ceiling="${ceilings.responses}" role="list"></div></div>` +
    '<div class="agents-meter-scale">Per time bin</div></section>' +
    '<section class="agents-meter-lane" data-metric="tokens">' +
    '<h4 class="section-heading agents-heading">Tokens</h4>' +
    '<div class="agents-meter-rate-spacer" aria-hidden="true"></div>' +
    '<div class="agents-meter-chart agents-meter-token-chart"><div class="agents-meter-ruler" aria-hidden="true">' +
    `<span data-metric="input" data-axis="limit">↑ ${mb.escapeHtml(formatNumber(ceilings.input, "compact"))}</span>` +
    '<span class="agents-meter-ruler-zero" data-metric="input" data-axis="zero">0</span>' +
    '<span class="agents-meter-ruler-zero" data-metric="output" data-axis="zero">0</span>' +
    `<span data-metric="output" data-axis="limit">↓ ${mb.escapeHtml(formatNumber(ceilings.output, "compact"))}</span></div>` +
    `<div class="agents-meter-plot agents-meter-token-plot" data-input-ceiling="${ceilings.input}" data-output-ceiling="${ceilings.output}" role="list">` +
    '<span class="agents-meter-break" aria-hidden="true"></span>' +
    '<span class="agents-meter-zero" data-metric="input" aria-hidden="true"></span>' +
    '<span class="agents-meter-zero" data-metric="output" aria-hidden="true"></span></div>' +
    '<div class="agents-meter-token-readings">' +
    '<div class="agents-meter-reading" data-metric="input"><span>Input ↑ / min</span><strong>—</strong></div>' +
    '<div class="agents-meter-reading" data-metric="output"><span>Output ↓ / min</span><strong>—</strong></div></div></div>' +
    '<div class="agents-meter-scale">Separate token scales</div></section>';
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
      scale: /** @type {HTMLElement} */ (node.querySelector(".agents-meter-scale")),
      bins: /** @type {Map<number, HTMLElement>} */ (new Map()),
    };
  });
  const readings = /** @type {const} */ (["responses", "input", "output"]).map((key) => ({
    key,
    value: el(`.agents-meter-lanes [data-metric="${key}"] strong`),
  }));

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
    // Packet observations have a timestamp and model. Preserve their order even when
    // more than one shares that timestamp, or a poll discovers an older packet late.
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
  function paintLive(answer) {
    const pending = discovering(answer);
    const motion =
      hadLiveData &&
      !pending &&
      following &&
      !matchMedia("(prefers-reduced-motion: reduce)").matches;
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
    paintIndexStatus(scope, mb, `Last ${duration} min`, false);
    scope.setAttribute(
      "aria-label",
      `Live window: ${duration} minutes. Rates are per-minute averages over this window.`,
    );
    const identities = [
      ...answer.groups,
      ...bins.flatMap((bin) => [...bin.groups, ...bin.segments]),
      ...(answer.latest ? [answer.latest] : []),
    ];
    const tones = modelTones.assign(identities);
    for (const { key, value } of readings) {
      const average = formatNumber(perMinute(answer.totals[key], answer));
      value.textContent = pending ? "—" : average;
      const label = key === "responses" ? "completed requests" : `${key} tokens`;
      value.dataset.tipText = pending
        ? "Checking activity…"
        : `${average} ${label} per minute. ${count(answer.totals[key])} in the last ${duration} min.`;
    }
    for (const view of plotViews) {
      const { metric, plot, ruler, scale, bins: nodes } = view;
      const tokens = metric === "tokens";
      if (tokens) {
        for (const key of view.keys) {
          const limit = ruler.querySelector(`[data-metric="${key}"][data-axis="limit"]`);
          if (limit) {
            limit.textContent = `${key === "input" ? "↑" : "↓"} ${formatNumber(ceilings[key], "compact")}`;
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
      const intervalText = `${intervalLabel(answer.bucket_seconds)} per bar`;
      scale.textContent = tokens
        ? `${intervalText} · Separate token scales`
        : `${intervalText} · 0–${count(ceilings.responses)} requests`;
      const axis = tokens
        ? `Separate scales run from 0 to ${count(ceilings.input)} tokens upward for input and from 0 to ${count(ceilings.output)} tokens downward for output.`
        : `0 to ${count(ceilings.responses)} completed requests. ${recorded}`;
      scale.setAttribute("aria-label", `${intervalText}. ${axis}`);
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
        bar.setAttribute("aria-label", pending ? "Looking for sessions" : lines.join(", "));
        // Each fact gets its own detail line, with the full-height bin as the anchor.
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
    const packet = answer.latest;
    const flowScales = packetFlowScales(packet);
    for (const [index, arrow] of flowArrows.entries()) {
      if (arrow instanceof HTMLElement) {
        const direction = index === 0 ? "input" : "output";
        arrow.style.setProperty("--agents-flow-scale", String(flowScales[direction]));
        paintUsageTone(arrow, packet ? (tones.get(groupKey(packet)) ?? null) : null);
        arrow.dataset.agent = packet?.agent ?? "";
        arrow.dataset.model = packet?.model ?? "";
      }
    }
    const flowLabel = packet
      ? `Latest completion from ${usageModelLabel(packet, identities)}. ${count(packet.input)} input tokens to the server, ${count(packet.output)} output tokens to the laptop.`
      : pending
        ? "Waiting for a completed request."
        : `No completed request in the last ${duration} min.`;
    flow.setAttribute("aria-label", flowLabel);
    flow.dataset.tipText = flowLabel;
    if (packet) {
      const identity = JSON.stringify(packet);
      if (identity !== previousPacket) {
        if (previousPacket && following && motion) {
          for (const [index, dot] of [
            ...flow.querySelectorAll(".agents-flow-arrows i"),
          ].entries()) {
            if (!flowScales[index === 0 ? "input" : "output"]) {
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
      paintIndexStatus(model, mb, "", false);
      model.removeAttribute("role");
      model.removeAttribute("aria-live");
      model.innerHTML =
        `<strong>${mb.escapeHtml(usageModelLabel(packet, identities))}</strong> · ` +
        mb.ageLabelHtml(packet.at, { now: answer.now });
    } else {
      paintIndexStatus(model, mb, pending ? "Checking activity…" : "No recent response", pending);
    }
    const amounts = [
      packet?.input,
      packet?.output,
      packet?.cached_input,
      packet?.cache_write_input,
      packet?.reasoning_output,
    ];
    for (const [index, value] of values.entries()) {
      const amount = amounts[index];
      const text = amount == null ? "—" : count(amount);
      if (value.textContent !== text) {
        value.textContent = text;
        value.dataset.tipText = amount == null ? "Unreported" : text;
      }
    }
    const nextKey = JSON.stringify(answer.coverage);
    if (coverageKey !== nextKey) {
      coverageKey = nextKey;
      const sampled = answer.coverage.sampled_files;
      sourceSummary.textContent = `Meter sources · ${count(sampled)} sampled${answer.coverage.partial ? " · Partial coverage" : ""}`;
      sourceContent.innerHTML =
        `<p>Live checks every ${USAGE_POLL_MS / 1000} seconds while this view is visible.</p>` +
        (answer.coverage.notes.length
          ? `<ul>${answer.coverage.notes.map((note) => `<li>${mb.escapeHtml(note)}</li>`).join("")}</ul>`
          : "") +
        `<ul class="agents-meter-source-paths">${answer.coverage.sources.map((path) => `<li>${mb.escapeHtml(path)}</li>`).join("")}</ul>`;
    }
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
  }
  updateChooser(DEFAULT_HISTORY_RANGE);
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
  }
  updateBucketChooser(DEFAULT_LIVE_BUCKET);
  const state = createUsageState(folder, clock, {
    fetch: async (params, signal) =>
      /** @type {Usage} */ (
        /** @type {unknown} */ (await mb.fetchPluginData("agents", "usage", params, { signal }))
      ),
    live: paintLive,
    async history(answer) {
      latestHistory = answer;
      activity.show(answer, following);
      await history.paint(answer);
    },
    historyStatus: history.status,
    error: (message) => {
      if (lanes.hasAttribute("aria-busy")) {
        lanes.removeAttribute("aria-busy");
        paintIndexStatus(scope, mb, "Previous window", false);
        scope.removeAttribute("aria-label");
      }
      failure.textContent = message;
      if (model.classList.contains("index-progress")) {
        paintIndexStatus(model, mb, "Activity unavailable.", false);
      }
    },
    chosen: updateChooser,
    bucketChosen: (bucket) => {
      updateBucketChooser(bucket);
      lanes.setAttribute("aria-busy", "true");
      scope.removeAttribute("aria-label");
      paintIndexStatus(scope, mb, `Loading ${bucket} bars…`, true);
      scope.classList.remove("mb-delayed-loading");
    },
    following: (pressed) => {
      following = pressed;
      fc.setTogglePressed(liveButton, pressed);
      if (!pressed && model.classList.contains("index-progress")) {
        paintIndexStatus(model, mb, "Activity paused.", false);
      }
    },
  });
  const unbind = fc.bind(chooser, { onChange: (_key, value) => state.choose(value) });
  const unbindBucket = fc.bind(bucketChooser, {
    onChange: (_key, value) => state.chooseBucket(value),
  });
  /** @param {MouseEvent} event */
  function hover(event) {
    const bar = /** @type {HTMLElement|null} */ (
      event.target instanceof Element ? event.target.closest(".agents-meter-bin") : null
    );
    if (
      !bar?.dataset.tipLines ||
      (event.relatedTarget instanceof Node && bar.contains(event.relatedTarget))
    ) {
      return;
    }
    if (event.type === "mouseout") {
      mb.tooltip.hide(bar);
    } else {
      const [interval, ...facts] = /** @type {string[]} */ (JSON.parse(bar.dataset.tipLines));
      mb.tooltip.show(
        `<div class="tip-name">${mb.escapeHtml(interval)}</div>` +
          facts.map((fact) => `<div class="tip-detail">${mb.escapeHtml(fact)}</div>`).join(""),
        bar,
      );
    }
  }
  lanes.addEventListener("mouseover", hover);
  lanes.addEventListener("mouseout", hover);
  liveButton.addEventListener("click", state.toggle);
  paintIndexStatus(model, mb, "Checking activity…", true);
  history.status(`Reading ${historyRangeLabel(DEFAULT_HISTORY_RANGE)} history…`, true, true);
  void state.start();
  return {
    /** @param {boolean} enabled */
    showTurnActivity(enabled) {
      activity.enable(enabled);
      if (latestHistory) {
        activity.show(latestHistory, following);
      }
    },
    dispose() {
      activity.dispose();
      state.dispose();
      unbind();
      unbindBucket();
      lanes.removeEventListener("mouseover", hover);
      lanes.removeEventListener("mouseout", hover);
      history.dispose();
      modelTones.clear();
      mb.tooltip.hide(root);
      liveButton.removeEventListener("click", state.toggle);
    },
  };
}
