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
import {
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

      host.append(header, caption, viewport);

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
          plateHost.setPlateAndData(entry.plate, data);
        },
        suspend() {
          plateHost.suspend();
        },
        resume() {
          plateHost.resume();
        },
        dispose() {
          plateHost.dispose();
        },
      };
    },
  };
}
