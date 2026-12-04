// The model history uses the shell's Chart.js renderer and tooltip. A chart's invisible
// anchor spans its plot height so either placement chosen by the shell clears the bars.
import { agentLabel } from "./support.js";
import { clockBins, discovering, groupKey, LANES } from "./usage-model.js";

/** @typedef {import('./usage-model.js').Usage} Usage */
/** @typedef {import('./usage-model.js').Group} Group */
/** @typedef {import('./usage-model.js').Metric} Metric */

const COLORS = ["info", "result", "thinking", "warning", "error", "info-soft", "success", "system"];
const compact = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const minute = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const second = new Intl.DateTimeFormat(undefined, {
  hour: "numeric",
  minute: "2-digit",
  second: "2-digit",
});
const weekday = new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric" });
const day = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });

/** @param {Group} group */
function label(group) {
  return `${agentLabel(group.agent)} · ${group.model ?? "Unknown model"}`;
}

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

/** @param {HTMLElement} host @param {MetabrowserPublicSdk} mb */
export function mountHistory(host, mb) {
  const doc = host.ownerDocument;
  const note = doc.createElement("p");
  note.className = "agents-muted agents-history-note";
  const plots = doc.createElement("div");
  plots.className = "agents-history-plots";
  host.append(note, plots);
  /** @type {Array<ReturnType<MetabrowserPublicSdk["chart"]>>} */
  let charts = [];
  let generation = 0;
  let signature = "";
  // Keep a model's color when range or volume changes during this view's lifetime.
  /** @type {Map<string,string>} */
  const colors = new Map();
  /** @param {Group} group */
  const color = (group) => {
    if (!group.model) {
      return "var(--chart-series-init)";
    }
    const key = groupKey(group);
    if (!colors.has(key)) {
      colors.set(key, `var(--chart-series-${COLORS[colors.size % COLORS.length]})`);
    }
    return colors.get(key);
  };
  function clear() {
    generation++;
    for (const chart of charts) {
      chart.destroy();
    }
    charts = [];
    mb.tooltip.hide(plots);
    plots.replaceChildren();
  }
  /** @param {string} message */
  function status(message) {
    clear();
    signature = "";
    note.textContent = message;
  }

  /** @param {Usage} usage */
  async function paint(usage) {
    const width = usage.bucket_seconds;
    const bins = clockBins(usage);
    const key = JSON.stringify([
      usage.range,
      bins.map((b) => [b.start, b.groups]),
      usage.groups,
      usage.coverage,
    ]);
    if (signature === key) {
      return;
    }
    clear();
    signature = key;
    const { responses, input, output } = usage.totals;
    const count = mb.formatInteger;
    const period = usage.range === "live" ? "1m" : usage.range;
    const coverage = usage.coverage.partial && usage.range !== "live" ? " · Partial coverage" : "";
    note.textContent = discovering(usage)
      ? "Looking for metered sessions…"
      : responses === 0
        ? `No metered responses in the last ${period}.${coverage}`
        : `${count(responses)} ${responses === 1 ? "response" : "responses"} · ${count(input)} input tokens · ${count(output)} output tokens over ${period} · ${intervalLabel(width)} intervals${coverage}`;
    if (responses === 0) {
      return;
    }
    const version = generation;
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
    const groups = usage.groups;
    const legend = doc.createElement("div");
    legend.className = "agents-history-legend";
    for (const group of groups) {
      const entry = doc.createElement("span");
      const mark = doc.createElement("i");
      mark.className = "agents-model-mark";
      mark.style.backgroundColor = color(group) ?? "";
      entry.append(mark, label(group));
      legend.append(entry);
    }
    plots.append(legend);
    const span = usage.now - usage.start;
    const formatter =
      span >= 30 * 86400 ? day : span >= 86400 ? weekday : width < 60 ? second : minute;
    const font = {
      size: parseFloat(getComputedStyle(host).getPropertyValue("--micro-font-size")),
      family: "var(--font-sans)",
    };
    for (const lane of LANES) {
      const timeline = lane.key === "responses";
      const ordered = [...groups].sort(
        (a, b) => b[lane.key] - a[lane.key] || label(a).localeCompare(label(b)),
      );
      const wrapper = doc.createElement("section");
      const title = doc.createElement("h5");
      title.className = "agents-chart-heading";
      title.textContent = `${lane.label} by model`;
      const box = doc.createElement("div");
      box.className = "agents-history-canvas";
      const canvas = doc.createElement("canvas");
      canvas.setAttribute("role", "img");
      canvas.setAttribute(
        "aria-label",
        `${title.textContent}, last ${period}: ${ordered.map((group) => `${label(group)} ${count(group[lane.key])}`).join("; ")}`,
      );
      let anchor = doc.createElement("span");
      anchor.className = "agents-chart-anchor";
      anchor.setAttribute("aria-hidden", "true");
      wrapper.append(title, box);
      box.append(canvas, anchor);
      plots.append(wrapper);
      const labels = timeline
        ? bins.map((b) => formatter.format(b.start * 1000))
        : ordered.map((group) => group.model ?? "Unknown model");
      const datasets = timeline
        ? groups.map((group) => ({
            label: label(group),
            backgroundColor: color(group),
            data: bins.map(
              (b) => b.groups.find((item) => groupKey(item) === groupKey(group))?.responses ?? 0,
            ),
          }))
        : [
            {
              label: lane.label,
              backgroundColor: ordered.map(color),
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
        // A new anchor starts a different tooltip in the shell, even if the prior tip
        // was already visible (show on the same anchor deliberately holds its content).
        const next = /** @type {HTMLSpanElement} */ (anchor.cloneNode(false));
        anchor.replaceWith(next);
        anchor = next;
        anchor.style.left = `${Math.min(box.clientWidth, Math.max(0, point.element.x))}px`;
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
                ? [detail("cached_input", "Cache read"), detail("cache_write_input", "Cache write")]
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
        ticks: { color: "var(--muted)", font, maxTicksLimit: 5, maxRotation: 0 },
      };
      const value = {
        stacked: timeline,
        beginAtZero: true,
        grid: { color: "var(--chart-grid)" },
        ticks: {
          color: "var(--muted)",
          font,
          maxTicksLimit: 4,
          precision: 0,
          callback: (/** @type {number} */ n) => compact.format(n),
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
  return { paint, status, dispose: clear };
}
