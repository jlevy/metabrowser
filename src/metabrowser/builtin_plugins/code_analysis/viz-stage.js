// Band 2 visualization stage implementing `CodeAnalysisVizBridge`.
//
// Mounts the shared `mb.filterControls` plate switcher (`Terrain` | `Bow-Tie`, extended
// with `Karyotype` in Stage 2.3), contextual caption/legend, and a single resident
// 2-stage Canvas2D `createPlateHost` surface.

import {
  bowtieTooltipHtml,
  computeBowtieLayout,
  hitTestBowtie,
  paintBowtieBase,
  paintBowtieOverlay,
} from "./bowtie-layout.js";
import { hasSourceFiles } from "./code-analysis-model.js";
import {
  collectKaryoFiles,
  computeKaryotypeLayout,
  hitTestKaryotype,
  karyotypeTooltipHtml,
  paintKaryotypeBase,
  paintKaryotypeOverlay,
} from "./karyotype-layout.js";
import { createPlateHost } from "./plate-host.js";
import {
  computeTerrainLayout,
  hitTestTerrain,
  paintTerrainBase,
  paintTerrainOverlay,
  terrainTooltipHtml,
} from "./terrain-layout.js";

/** @type {import("./plate-host.js").CodeAnalysisPlate} */
const TERRAIN_PLATE = Object.freeze({
  id: "terrain",
  title: "Complexity & Coupling Terrain",
  height: 360,
  computeLayout: (data, dims) => computeTerrainLayout(data.report, data.graph, data.state, dims),
  paintBase: paintTerrainBase,
  paintOverlay: paintTerrainOverlay,
  hitTest: hitTestTerrain,
  tooltipHtml: terrainTooltipHtml,
});

/** @type {import("./plate-host.js").CodeAnalysisPlate} */
const BOWTIE_PLATE = Object.freeze({
  id: "bowtie",
  title: "Bow-Tie Dependency Well",
  height: 400,
  computeLayout: (data, dims) => computeBowtieLayout(data.graph, data.state, dims),
  paintBase: paintBowtieBase,
  paintOverlay: paintBowtieOverlay,
  hitTest: hitTestBowtie,
  tooltipHtml: bowtieTooltipHtml,
});

/** @type {import("./plate-host.js").CodeAnalysisPlate} */
const KARYOTYPE_PLATE = Object.freeze({
  id: "karyotype",
  title: "Codebase Karyotype & Symbol Micro-Locus Browser",
  height: 440,
  computeLayout: (data, dims) => computeKaryotypeLayout(data.report, data.graph, data.state, dims),
  paintBase: paintKaryotypeBase,
  paintOverlay: paintKaryotypeOverlay,
  hitTest: hitTestKaryotype,
  tooltipHtml: karyotypeTooltipHtml,
});

/** @type {ReadonlyArray<{ value: import("./code-analysis-model.js").VizMode, label: string, caption: string, plate: import("./plate-host.js").CodeAnalysisPlate }>} */
export const VIZ_PLATES = Object.freeze([
  Object.freeze({
    value: "terrain",
    label: "Terrain",
    caption:
      "File SLOC vs. structural coupling with KDE elevation contours — click any dot to open.",
    plate: TERRAIN_PLATE,
  }),
  Object.freeze({
    value: "bowtie",
    label: "Bow-Tie",
    caption:
      "Entry consumers, Core nucleus and cycles, and Bedrock foundations — hover to trace blast radius.",
    plate: BOWTIE_PLATE,
  }),
  Object.freeze({
    value: "karyotype",
    label: "Karyotype",
    caption:
      "Subdirectory chromosome tracks with Symbol-DNA barcodes — click any Micro-Locus symbol to open its lines in Source.",
    plate: KARYOTYPE_PLATE,
  }),
]);

/**
 * A native listbox gives keyboard and screen-reader users the same Source
 * destinations as the canvas, including symbols too small to draw. Only build
 * options while the disclosure is open, and only for one file at a time.
 *
 * @param {Document} doc
 * @param {import("./code-analysis-view.js").OpenPath} onOpenPath
 */
function sourceBrowser(doc, onOpenPath) {
  const details = doc.createElement("details");
  details.className = "ca-source-browser";
  const summary = doc.createElement("summary");
  summary.className = "disclosure-toggle";
  summary.textContent = "Browse symbols and dependencies";
  const file = doc.createElement("select");
  const target = doc.createElement("select");
  target.size = 6;
  const fileLabel = doc.createElement("label");
  fileLabel.append("Source file", file);
  const targetLabel = doc.createElement("label");
  targetLabel.append("Symbols and dependencies", target);
  const open = doc.createElement("button");
  open.className = "btn";
  open.type = "button";
  open.textContent = "Open in Source";
  details.append(summary, fileLabel, targetLabel, open);

  /** @type {import("./code-analysis-view.js").PlateData | null} */
  let data = null;
  /** @type {Map<string, import("./karyotype-layout.js").KaryoFile>} */
  const files = new Map();
  /** @type {Map<string, () => void>} */
  const actions = new Map();
  /** @type {HTMLElement | null} */
  let returnFocus = null;

  /** @param {string} value @param {string} name */
  function option(value, name) {
    const item = doc.createElement("option");
    item.value = value;
    item.textContent = name;
    return item;
  }

  function renderTargets() {
    const previous = target.value;
    target.replaceChildren();
    actions.clear();
    const current = files.get(file.value);
    target.disabled = open.disabled = !current;
    if (!current) {
      return;
    }
    target.append(option(current.path, current.path));
    actions.set(current.path, () => onOpenPath(current.servedPath, { source: true }));
    for (const symbol of current.symbols) {
      const { startLine: line, endLine } = symbol;
      const lines = line === endLine ? `line ${line}` : `lines ${line}–${endLine}`;
      const key = JSON.stringify([current.path, symbol.name, line, endLine]);
      target.append(option(key, `${symbol.kind} ${symbol.name}, ${lines}`));
      actions.set(key, () => onOpenPath(current.servedPath, { line, endLine }));
    }
    const edges = data?.graph?.edges;
    for (const edge of Array.isArray(edges) ? edges : []) {
      const outgoing = edge?.source === current.path;
      if (!outgoing && edge?.target !== current.path) {
        continue;
      }
      const related = files.get(outgoing ? edge.target : edge.source);
      if (related) {
        const key = JSON.stringify([current.path, outgoing, related.path]);
        target.append(option(key, `${outgoing ? "Depends on" : "Used by"} ${related.path}`));
        actions.set(key, () => onOpenPath(related.servedPath, { source: true }));
      }
    }
    target.value = actions.has(previous) ? previous : current.path;
  }

  function renderFiles() {
    const previous = file.value;
    file.replaceChildren();
    files.clear();
    if (details.open && data) {
      const rows = collectKaryoFiles(data.report, data.graph, data.state);
      rows.sort((a, b) => a.path.localeCompare(b.path));
      for (const row of rows) {
        files.set(row.path, row);
        if (row.matched) {
          file.append(option(row.path, row.path));
        }
      }
      const first =
        rows.find((row) => row.matched && row.symbols.length) ?? rows.find((row) => row.matched);
      file.disabled = !first;
      if (!first) {
        file.append(option("", "No files match the filters."));
      }
      file.value = files.get(previous)?.matched ? previous : (first?.path ?? "");
    }
    renderTargets();
  }

  function activate() {
    returnFocus = doc.activeElement === target ? target : open;
    actions.get(target.value)?.();
  }

  const listeners = new AbortController();
  const { signal } = listeners;
  details.addEventListener("toggle", renderFiles, { signal });
  file.addEventListener("change", renderTargets, { signal });
  open.addEventListener("click", activate, { signal });
  details.addEventListener(
    "keydown",
    (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      if (event.key === "Escape" && details.open) {
        event.preventDefault();
        event.stopPropagation();
        details.open = false;
        summary.focus();
      } else if (event.key === "Enter" && event.target === target) {
        event.preventDefault();
        event.stopPropagation();
        activate();
      }
    },
    { signal },
  );

  return {
    details,
    /** @param {import("./code-analysis-view.js").PlateData} next */
    update(next) {
      data = next;
      details.hidden = !hasSourceFiles(next.report, next.graph);
      if (details.hidden) {
        details.open = false;
        returnFocus = null;
      }
      renderFiles();
    },
    resume() {
      if (returnFocus && details.open && doc.activeElement === doc.body) {
        returnFocus.focus({ preventScroll: true });
      }
      returnFocus = null;
    },
    dispose() {
      listeners.abort();
      data = null;
      returnFocus = null;
      renderFiles();
      details.remove();
    },
  };
}

/**
 * Create the `CodeAnalysisVizBridge` passed to `mountCodeAnalysisView`.
 *
 * @param {MetabrowserPublicSdk} mb
 * @returns {import("./code-analysis-view.js").CodeAnalysisVizBridge}
 */
export function createCodeAnalysisVizBridge(mb) {
  return {
    mount(host, hooks) {
      const doc = host.ownerDocument ?? document;
      host.textContent = "";

      const header = doc.createElement("div");
      header.className = "ca-section-head";
      const heading = doc.createElement("h2");
      heading.className = "section-heading";
      heading.textContent = "Visualizations";
      const switcherSlot = doc.createElement("span");
      switcherSlot.className = "ca-chip-slot";
      header.append(heading, switcherSlot);

      const caption = doc.createElement("p");
      caption.className = "ca-viz-caption";

      const viewport = doc.createElement("div");
      viewport.className = "ca-plate-viewport";
      viewport.setAttribute("role", "img");
      viewport.setAttribute("aria-label", "Code analysis visualization");

      const browser = sourceBrowser(doc, hooks.onOpenPath);
      host.append(header, caption, browser.details, viewport);

      const plateHost = createPlateHost(viewport, mb, {
        doc,
        onActivate(hit) {
          if (hit?.servedPath) {
            hooks.onOpenPath(
              hit.servedPath,
              hit.line ? { line: hit.line, endLine: hit.endLine } : undefined,
            );
          }
        },
      });

      return {
        update(data) {
          const entry = VIZ_PLATES.find((p) => p.value === data.state.vizMode) ?? VIZ_PLATES[0];
          if (mb?.filterControls?.groupHtml) {
            const restore = mb.filterControls.keepFocus?.(switcherSlot);
            switcherSlot.innerHTML = mb.filterControls.groupHtml({
              key: "ca-viz-mode",
              select: "one",
              layout: "joined",
              label: "Visualization plate",
              options: VIZ_PLATES.map((p) => ({ value: p.value, label: p.label })),
              value: entry.value,
            });
            restore?.();
          }
          caption.textContent = entry.caption;
          viewport.setAttribute("aria-label", entry.plate.title);
          browser.update(data);
          plateHost.setPlateAndData(entry.plate, data);
        },
        suspend() {
          plateHost.suspend();
        },
        resume() {
          plateHost.resume();
          browser.resume();
        },
        dispose() {
          browser.dispose();
          plateHost.dispose();
        },
      };
    },
  };
}
