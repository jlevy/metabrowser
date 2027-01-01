// The model history uses the shell's Chart.js renderer and tooltip. Loading states use
// the shell's shape-only progress controls (`createLoadingProgress` / `renderIndexProgress`).
import { paintUsageTone, usageModelLabel } from "./usage-colors.js";
import {
  clockBins,
  discovering,
  expandedCeiling,
  groupKey,
  historyRangeLabel,
  LANES,
} from "./usage-model.js";

/** @typedef {import('./usage-model.js').Usage} Usage */
/** @typedef {import('./usage-model.js').Group} Group */
/** @typedef {import('./usage-model.js').Metric} Metric */

const minute = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const second = new Intl.DateTimeFormat(undefined, {
  hour: "numeric",
  minute: "2-digit",
  second: "2-digit",
});
const weekday = new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric" });
const day = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });

/** @param {number} seconds */
export function intervalLabel(seconds) {
  if (seconds < 60) {
    return `${seconds} s`;
  }
  if (seconds < 3600) {
    return `${seconds / 60} min`;
  }
  if (seconds < 86400) {
    return `${seconds / 3600} h`;
  }
  return `${seconds / 86400} d`;
}

/** @param {number} start @param {number} end @param {number} width */
export function timeInterval(start, end, width, showDay = false) {
  const format = width < 60 ? second : minute;
  const begins = start * 1000;
  const ends = end * 1000;
  const date = (/** @type {number} */ time) => day.format(time);
  const includeDate = showDay || width >= 86400 || date(begins) !== date(ends);
  return `${includeDate ? `${date(begins)} ` : ""}${format.format(begins)} – ${includeDate ? `${date(ends)} ` : ""}${format.format(ends)}`;
}

/** @param {number} usd */
function formatUsd(usd) {
  if (usd < 0.01 && usd > 0) {
    return `$${usd.toFixed(4)}`;
  }
  return `$${usd.toFixed(2)}`;
}

/** @param {HTMLElement} host @param {MetabrowserPublicSdk} mb
 * @param {ReturnType<typeof import("./usage-colors.js").createModelTones>} modelTones */
export function mountHistory(host, mb, modelTones) {
  const doc = host.ownerDocument;
  const note = doc.createElement("p");
  note.className = "agents-muted agents-history-note";
  const progress = doc.createElement("div");
  progress.className = "agents-muted agents-history-progress";
  progress.setAttribute("role", "status");
  const progressPending = mb.createLoadingProgress("updating", "Indexing model history");
  const progressCount = doc.createElement("span");
  progressCount.className = "agents-index-status";
  const progressText = doc.createElement("span");
  /** @type {HTMLElement | null} */
  let activeProgressNode = null;

  /** @param {HTMLElement | null} next */
  function showProgressNode(next) {
    if (next === activeProgressNode) {
      return;
    }
    activeProgressNode?.remove();
    if (next) {
      progress.append(next);
    }
    activeProgressNode = next;
  }

  const plots = doc.createElement("div");
  plots.className = "agents-history-plots";
  const legend = doc.createElement("div");
  legend.className = "agents-history-legend";
  plots.append(legend);
  // The chart frames are part of the page layout even before the first data arrives.
  const frames = LANES.map((lane) => {
    const wrapper = doc.createElement("section");
    const title = doc.createElement("h5");
    title.className = "agents-chart-heading";
    title.textContent = `${lane.key === "responses" ? "Completed requests" : lane.label} by model`;
    const box = doc.createElement("div");
    box.className = "agents-history-canvas";
    if (lane.key !== "responses") {
      box.classList.add("agents-history-model-bars");
    }
    wrapper.append(title, box);
    plots.append(wrapper);
    return { lane, title, box };
  });
  host.append(note, progress, plots);
  /** @type {Array<ReturnType<MetabrowserPublicSdk["chart"]>>} */
  let charts = [];
  let generation = 0;
  let signature = "";
  let settledRange = "";
  /** @type {Map<string,number>} */
  const tokenCeilings = new Map();

  function clearPlots() {
    for (const chart of charts) {
      chart.destroy();
    }
    charts = [];
    mb.tooltip.hide(plots);
    legend.replaceChildren();
    for (const { box } of frames) {
      box.replaceChildren();
    }
  }

  /** @param {string} message @param {boolean} [_preserveCharts] @param {boolean} [reading] */
  function status(message, _preserveCharts = false, reading = false) {
    plots.setAttribute("aria-busy", String(reading));
    if (reading) {
      generation++;
      signature = "";
      progressPending.classList.remove("mb-delayed-loading");
      showProgressNode(progressPending);
      return;
    }
    progressText.textContent = message;
    showProgressNode(message ? progressText : null);
  }

  /** @param {Usage} usage */
  async function paint(usage) {
    const width = usage.bucket_seconds;
    const bins = clockBins(usage);
    const { responses, input, output } = usage.totals;
    const count = mb.formatInteger;
    const period = historyRangeLabel(usage.range);
    const coverage = usage.coverage;
    const indexing = coverage.history_state === "indexing";
    const incomplete = coverage.history_state === "error";
    plots.setAttribute("aria-busy", String(indexing));

    if (indexing) {
      const total = coverage.history_files_total ?? 0;
      if (total > 0) {
        mb.renderIndexProgress(
          progressCount,
          {
            label: `Indexing ${period} model history`,
            count: coverage.history_files_done ?? 0,
            total,
            unit: "file",
            verb: "indexed",
            showUnit: true,
          },
          { delayed: true },
        );
        showProgressNode(progressCount);
      } else {
        showProgressNode(progressPending);
      }
    } else {
      const detail = [];
      if (incomplete) {
        detail.push("History index stopped before completion.");
      }
      if (coverage.partial && usage.range !== "live") {
        detail.push("Partial coverage.");
      }
      if (coverage.oldest_response_at != null) {
        detail.push(`Oldest: ${mb.formatTimestamp(coverage.oldest_response_at)}.`);
      }
      const pricing = usage.pricing;
      if (pricing?.available && pricing.pricing?.cost_usd != null) {
        const priced = pricing.pricing.priced_requests;
        const unpriced = pricing.pricing.unpriced_requests;
        const suffix = unpriced > 0 ? `, ${count(unpriced)} unpriced` : "";
        detail.push(
          `Est. list price: ${formatUsd(pricing.pricing.cost_usd)} (urollup · ${count(priced)} priced${suffix}).`,
        );
      }
      const limits = usage.rate_limits ?? [];
      if (limits.length > 0) {
        const parts = limits
          .filter((item) => item.used_pct != null)
          .map((item) => `${item.agent} ${item.window}: ${Math.round(item.used_pct ?? 0)}% used`);
        if (parts.length > 0) {
          detail.push(`Rate limits: ${parts.join(", ")}.`);
        }
      }
      const message = detail.join(" ");
      progressText.textContent = message;
      showProgressNode(message ? progressText : null);
    }

    // Keep a complete chart visible while the same range refreshes. On the first scan of a
    // different range, useful results paint progressively.
    if (indexing && charts.length && (responses === 0 || settledRange === usage.range)) {
      return;
    }
    const rangeSummary = usage.range === "all" ? "all recorded history" : `the last ${period}`;
    note.textContent =
      discovering(usage) && !indexing
        ? ""
        : responses > 0
          ? `${count(responses)} completed ${responses === 1 ? "request" : "requests"} · ${count(input)} input tokens · ${count(output)} output tokens over ${usage.range === "all" ? "all time" : period} · ${intervalLabel(width)} intervals`
          : indexing || incomplete
            ? ""
            : `No metered responses in ${rangeSummary}.`;
    // A file finishing without new observations only changes progress. Leave that chart
    // and its tooltip mounted while the remaining files are read.
    const key = JSON.stringify([usage.range, bins.map((b) => [b.start, b.groups]), usage.groups]);
    settledRange = indexing || incomplete ? "" : usage.range;
    if (signature === key) {
      return;
    }
    signature = key;
    const version = ++generation;
    try {
      await mb.ensureAsset("chart");
    } catch {
      if (generation === version) {
        note.append(" Model charts unavailable.");
        signature = "";
      }
      return;
    }
    if (generation !== version) {
      return;
    }
    clearPlots();
    const groups = usage.groups;
    plots.style.setProperty("--agents-history-model-rows", String(groups.length));
    /** @param {Group} group */
    const label = (group) => usageModelLabel(group, groups);
    const tones = modelTones.assign(groups);
    /** @type {Map<string, HTMLElement>} */
    const marks = new Map();
    for (const group of groups) {
      const entry = doc.createElement("span");
      const mark = doc.createElement("i");
      mark.className = "agents-model-mark";
      paintUsageTone(mark, tones.get(groupKey(group)) ?? null);
      marks.set(groupKey(group), mark);
      entry.append(mark, label(group));
      legend.append(entry);
    }
    // Canvas cannot resolve a mark-scoped CSS property. Read the painted mark once per
    // model and theme, and use that same color for every lane.
    /** @type {Map<string, {base: string, hover: string}>} */
    const colors = new Map();
    let theme = doc.documentElement.dataset.theme;
    /** @param {Group} group */
    const color = (group) => {
      if (theme !== doc.documentElement.dataset.theme) {
        theme = doc.documentElement.dataset.theme;
        colors.clear();
      }
      const key = groupKey(group);
      let value = colors.get(key);
      const mark = marks.get(key);
      if (!value && mark) {
        const style = getComputedStyle(mark);
        const base = style.backgroundColor;
        value = {
          base,
          hover:
            theme === "dark"
              ? `color-mix(in srgb, ${base} 85%, white)`
              : `color-mix(in srgb, ${base} 85%, black)`,
        };
        colors.set(key, value);
      }
      return value;
    };
    const span = usage.now - usage.start;
    const formatter =
      span >= 30 * 86400 ? day : span >= 86400 ? weekday : width < 60 ? second : minute;
    const font = {
      size: parseFloat(getComputedStyle(host).getPropertyValue("--ui-small-font-size")),
      family: "var(--font-sans)",
    };
    for (const { lane, title, box } of frames) {
      const timeline = lane.key === "responses";
      const ordered = [...groups].sort(
        (a, b) => b[lane.key] - a[lane.key] || label(a).localeCompare(label(b)),
      );
      const canvas = doc.createElement("canvas");
      canvas.setAttribute("role", "img");
      canvas.setAttribute(
        "aria-label",
        `${title.textContent}, ${usage.range === "all" ? "all time" : `last ${period}`}: ${ordered.map((group) => `${label(group)} ${count(group[lane.key])}`).join("; ")}`,
      );
      let anchor = doc.createElement("span");
      anchor.className = "agents-chart-anchor";
      anchor.setAttribute("aria-hidden", "true");
      box.append(canvas, anchor);
      const labels = timeline
        ? bins.map((b) => formatter.format(b.start * 1000))
        : ordered.map(label);
      const datasets = timeline
        ? groups.map((group) => ({
            label: label(group),
            backgroundColor: () => color(group)?.base,
            hoverBackgroundColor: () => color(group)?.hover,
            data: bins.map(
              (b) => b.groups.find((item) => groupKey(item) === groupKey(group))?.responses ?? 0,
            ),
          }))
        : [
            {
              label: lane.label,
              backgroundColor: (/** @type {{dataIndex:number}} */ context) => {
                const group = ordered[context.dataIndex];
                return group ? color(group)?.base : undefined;
              },
              hoverBackgroundColor: (/** @type {{dataIndex:number}} */ context) => {
                const group = ordered[context.dataIndex];
                return group ? color(group)?.hover : undefined;
              },
              data: ordered.map((group) => group[lane.key]),
            },
          ];
      let shown = -1;
      /** @param {{tooltip:{opacity:number, dataPoints?:Array<{dataIndex:number,element:{x:number}}>}}} context */
      function tip({ tooltip }) {
        const point = tooltip.dataPoints?.[0];
        if (!tooltip.opacity || !point) {
          mb.tooltip.hide(anchor);
          shown = -1;
          return;
        }
        const index = point.dataIndex;
        if (shown === index) {
          return;
        }
        shown = index;
        const next = /** @type {HTMLSpanElement} */ (anchor.cloneNode(false));
        anchor.replaceWith(next);
        anchor = next;
        anchor.style.setProperty("--agents-chart-anchor-x", `${point.element.x}px`);
        const bin = bins[index];
        const row = ordered[index];
        const heading = timeline
          ? timeInterval(
              Math.max(usage.start, bin.start),
              Math.min(usage.now, bin.start + width),
              width,
              span >= 86400,
            )
          : label(row);
        /** @param {import("./usage-model.js").Subclass} field @param {string} title */
        const detail = (field, title) => {
          const part = row.details[field];
          return part.reported === 0
            ? `${title} unreported`
            : `${title} ${count(part.tokens)}${part.reported < row.responses ? ` (${part.reported} of ${row.responses} responses)` : ""}`;
        };
        const lines = timeline
          ? bin.groups.length
            ? bin.groups.map(
                (group) =>
                  `${label(group)} · ${count(group.responses)} ${group.responses === 1 ? "response" : "responses"}`,
              )
            : ["0 responses"]
          : [
              `${count(row[lane.key])} ${lane.label.toLowerCase()}`,
              ...(lane.key === "input"
                ? [
                    detail("cached_input", "Reused input"),
                    detail("cache_write_input", "Input saved for reuse"),
                  ]
                : [detail("reasoning_output", "Reasoning")]),
            ];
        mb.tooltip.show(
          `<div class="tip-name">${mb.escapeHtml(heading)}</div>` +
            lines.map((line) => `<div class="tip-detail">${mb.escapeHtml(line)}</div>`).join(""),
          anchor,
        );
      }
      const cat = {
        stacked: timeline,
        grid: { display: false },
        ticks: {
          color: "var(--muted)",
          font,
          maxRotation: 0,
          ...(timeline ? { maxTicksLimit: 5 } : { autoSkip: false }),
        },
      };
      const peak = Math.max(...ordered.map((group) => group[lane.key]), 1);
      const scaleKey = `${usage.range}:${lane.key}`;
      const earlier = tokenCeilings.get(scaleKey) ?? 10 ** Math.floor(Math.log10(peak));
      const ceiling = timeline ? undefined : expandedCeiling(earlier, peak);
      if (ceiling !== undefined) {
        tokenCeilings.set(scaleKey, ceiling);
      }
      const value = {
        stacked: timeline,
        beginAtZero: true,
        max: ceiling,
        grid: { color: "var(--chart-grid)" },
        ticks: {
          color: "var(--muted)",
          font,
          maxTicksLimit: 4,
          precision: 0,
          callback: (/** @type {number} */ n) => mb.formatInteger(n),
        },
      };
      const chart = mb.chart(
        canvas,
        "bar",
        { labels, datasets },
        {
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          indexAxis: timeline ? "x" : "y",
          scales: timeline ? { x: cat, y: value } : { x: value, y: cat },
          interaction: { mode: "index", axis: timeline ? "x" : "y", intersect: false },
          plugins: { legend: { display: false }, tooltip: { enabled: false, external: tip } },
        },
      );
      charts.push(chart);
    }
  }
  return {
    paint,
    status,
    dispose() {
      generation++;
      clearPlots();
    },
  };
}
