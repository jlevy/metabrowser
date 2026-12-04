// Mounted only in a folder offering the Agents home. A stopped meter holds its last
// observation, including when asking for another history range at that observation time.

import { agentLabel } from "./support.js";
import { mountTurnActivity } from "./turn-activity.js";
import { paintUsageTone } from "./usage-colors.js";
import { intervalLabel, mountHistory, timeInterval } from "./usage-history.js";
import {
  clockBins,
  discovering,
  expandedCeiling,
  LANES,
  packetParts,
  RANGES,
} from "./usage-model.js";
import { createUsageState, DEFAULT_HISTORY_RANGE, USAGE_POLL_MS } from "./usage-state.js";

/** @typedef {import("./usage-model.js").Usage} Usage */

const laneFamilies = { responses: "go", input: "shell", output: "powershell" };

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
  const count = mb.formatInteger;
  root.setAttribute("aria-label", "Token speedometer");
  root.innerHTML =
    '<div class="agents-heading-row agents-meter-head"><h3 class="section-heading agents-heading">Token speedometer</h3></div>' +
    '<div class="agents-meter-latest"></div>' +
    '<div class="agents-meter-lanes"></div>' +
    '<div class="agents-meter-coverage agents-muted"></div>' +
    '<div class="agents-meter-history-head"><h4 class="section-heading agents-heading">Model history</h4><div class="agents-meter-range" data-fit-joined></div></div>' +
    '<div class="agents-meter-history"></div>';
  const el = (/** @type {string} */ selector) =>
    /** @type {HTMLElement} */ (root.querySelector(selector));
  const liveButton = fc.liveToggle(doc, true);
  el(".agents-meter-head").append(liveButton);
  const history = mountHistory(el(".agents-meter-history"), mb);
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
  for (const [index, arrow] of [...flow.querySelectorAll(".agents-flow-arrows > span")].entries()) {
    if (arrow instanceof HTMLElement) {
      paintUsageTone(arrow, {
        family: index === 0 ? laneFamilies.input : laneFamilies.output,
        strength: 100,
      });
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
  scope.textContent = "Last 60 seconds";
  latest.append(scope, flow, last);
  let following = true;
  let previousPacket = "";
  let coverageKey = "";

  const laneViews = LANES.map((lane) => {
    const node = doc.createElement("section");
    node.className = "agents-meter-lane";
    node.dataset.metric = lane.key;
    paintUsageTone(node, { family: laneFamilies[lane.key], strength: 100 });
    node.innerHTML =
      `<h4 class="section-heading agents-heading">${lane.label}</h4><div class="agents-meter-reading"><strong>—</strong><span> / min</span></div>` +
      '<div class="agents-meter-plot" role="list"></div><div class="agents-meter-scale"></div>';
    lanes.append(node);
    return {
      lane,
      plot: /** @type {HTMLElement} */ (node.querySelector(".agents-meter-plot")),
      value: /** @type {HTMLElement} */ (node.querySelector("strong")),
      scale: /** @type {HTMLElement} */ (node.querySelector(".agents-meter-scale")),
      bins: /** @type {Map<number,HTMLElement>} */ (new Map()),
      ceiling: /** @type {number} */ (lane.ceiling),
    };
  });

  /** @param {Usage} answer */
  function paintLive(answer) {
    const pending = discovering(answer);
    const motion = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    const bins = clockBins(answer);
    for (const view of laneViews) {
      const { lane, plot, value, scale, bins: nodes } = view;
      view.ceiling = expandedCeiling(view.ceiling, Math.max(...bins.map((bin) => bin[lane.key])));
      const unit = lane.key === "responses" ? "responses" : "tokens";
      value.textContent = pending ? "—" : count(answer.totals[lane.key]);
      scale.textContent = `${intervalLabel(answer.bucket_seconds)} per bar · 0–${mb.formatInteger(view.ceiling)} ${unit}`;
      scale.setAttribute(
        "aria-label",
        `${intervalLabel(answer.bucket_seconds)} per bar, scale 0 to ${count(view.ceiling)} ${unit}`,
      );
      plot.setAttribute("aria-label", `${lane.label} per ${answer.bucket_seconds} seconds`);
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
        if (!bar) {
          bar = doc.createElement("div");
          bar.className = "agents-meter-bin";
          bar.setAttribute("role", "listitem");
          const fill = doc.createElement("span");
          fill.className = "agents-meter-fill";
          bar.append(fill);
          plot.append(bar);
          nodes.set(bin.start, bar);
        }
        const total = bin[lane.key];
        if (shift) {
          bar.animate(
            [{ transform: "translateX(calc(100% + 2px))" }, { transform: "translateX(0)" }],
            { duration: 320, easing: "ease-out" },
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
          `${count(bin.responses)} ${bin.responses === 1 ? "response" : "responses"}`,
          `${count(bin.input)} input tokens`,
          `${count(bin.output)} output tokens`,
        ];
        if (bin.segments_omitted) {
          lines.push(`${count(bin.segments_omitted)} responses combined`);
        }
        bar.setAttribute("aria-label", pending ? "Looking for sessions" : lines.join(", "));
        // Each fact gets its own detail line, with the full-height bin as the anchor.
        bar.dataset.tipLines = pending ? "" : JSON.stringify(lines);
        const parts = packetParts(bin, lane.key);
        const signature = parts.join(",");
        const fill = /** @type {HTMLElement} */ (bar.firstElementChild);
        const height = `${(total * 100) / view.ceiling}%`;
        if (fill.style.height !== height) {
          fill.style.height = height;
        }
        if (bar.dataset.parts === signature) {
          continue;
        }
        bar.dataset.parts = signature;
        fill.replaceChildren();
        for (const amount of parts) {
          const part = doc.createElement("i");
          part.className = "agents-meter-segment";
          part.style.flexGrow = String(amount);
          fill.append(part);
        }
      }
    }
    const packet = answer.latest;
    if (packet) {
      const identity = JSON.stringify(packet);
      if (identity !== previousPacket) {
        if (previousPacket && following && motion) {
          for (const [index, dot] of [
            ...flow.querySelectorAll(".agents-flow-arrows i"),
          ].entries()) {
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
      model.innerHTML =
        `<strong>${mb.escapeHtml(packet.model ?? "Unknown model")}</strong> · ${mb.escapeHtml(agentLabel(packet.agent))} · ` +
        mb.ageLabelHtml(packet.at, { now: answer.now });
    } else {
      model.textContent = pending ? "Checking activity…" : "No recent response";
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
      options: RANGES.map((value) => ({ value, label: value === "live" ? "1m" : value })),
    });
    restore();
  }
  updateChooser(DEFAULT_HISTORY_RANGE);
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
      failure.textContent = message;
    },
    chosen: updateChooser,
    following: (pressed) => {
      following = pressed;
      fc.setTogglePressed(liveButton, pressed);
    },
  });
  const unbind = fc.bind(chooser, { onChange: (_key, value) => state.choose(value) });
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
  model.textContent = "Checking activity…";
  history.status("Reading model history…", true);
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
      lanes.removeEventListener("mouseover", hover);
      lanes.removeEventListener("mouseout", hover);
      history.dispose();
      mb.tooltip.hide(root);
      liveButton.removeEventListener("click", state.toggle);
    },
  };
}
