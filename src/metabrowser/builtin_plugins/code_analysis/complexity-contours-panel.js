// Complexity Contours & Spatial Review Lens panel controller.
// Renders the Canvas2D KDE contour terrain, compact canvas-drawn legend bar, 1x-4x zoom/pan
// camera, anchored Metabrowser tooltips, and Tufte right-margin Spatial Review Notes with
// bidirectional sightlines into the terrain.

import { createStageCompositor } from "./canvas-motion.js";
import {
  COLOR_AXES,
  computeContoursLayout,
  drawContourGlyph,
  hitTestContours,
  isCycleAnnotation,
  paintContoursBase,
  paintContoursOverlay,
  postureColor,
  postureMeta,
  Y_AXES,
} from "./complexity-contours-engine.js";
import {
  clamp,
  createStageTooltipAnchor,
  escHtml,
  readHostVizTheme,
  setupHiDpiCanvas,
} from "./viz-canvas.js";

/** @typedef {import("./complexity-contours-engine.js").ContourAnnotation} ContourAnnotation */
/** @typedef {import("./complexity-contours-engine.js").ContourFile} ContourFile */
/** @typedef {import("./complexity-contours-engine.js").ContourGlyphShape} ContourGlyphShape */

const DEFAULT_STAGE_WIDTH = 680;
const DEFAULT_STAGE_HEIGHT = 480;
const EXPANDED_STAGE_HEIGHT = 640;
const MIN_ZOOM = 1;
const MAX_ZOOM = 4;

/** @param {MetabrowserProgressSnapshot | null | undefined} progress */
function hasMeasuredProgress(progress) {
  if (!progress || typeof progress !== "object") {
    return false;
  }
  const hasCount =
    typeof progress.count === "number" && Number.isFinite(progress.count) && progress.count > 0;
  const hasTotal =
    typeof progress.total === "number" && Number.isFinite(progress.total) && progress.total > 0;
  return hasCount || hasTotal || Boolean(progress.detail);
}

/**
 * @param {ReadonlyArray<string> | null | undefined} a
 * @param {ReadonlyArray<string> | null | undefined} b
 */
function samePathList(a, b) {
  if (a === b) {
    return true;
  }
  const lenA = Array.isArray(a) ? a.length : 0;
  const lenB = Array.isArray(b) ? b.length : 0;
  if (lenA !== lenB) {
    return false;
  }
  if (!a || !b) {
    return true;
  }
  for (let i = 0; i < lenA; i += 1) {
    if (a[i] !== b[i]) {
      return false;
    }
  }
  return true;
}

/** @type {ReadonlyArray<{ shape: ContourGlyphShape, label: string }>} */
const LEGEND_GLYPHS = Object.freeze([
  { shape: "circle", label: "Source" },
  { shape: "hexagon", label: "Monolith" },
  { shape: "square", label: "Test" },
  { shape: "diamond", label: "Wrapper" },
  { shape: "triangle", label: "Config" },
  { shape: "page", label: "Doc" },
]);

/**
 * @typedef {{
 *   doc: Document,
 *   mb: MetabrowserPublicSdk,
 *   openFile: (servedPath: string, fragment?: string) => void,
 *   openCycleInspector: (focusPath?: string | null) => void,
 * }} ContoursHostApi
 */

/**
 * @typedef {{
 *   path: string,
 *   graph: Record<string, unknown> | null,
 *   history: Record<string, unknown> | null,
 *   graphPending: boolean,
 *   graphProgress?: MetabrowserProgressSnapshot | null,
 *   graphError: string | null,
 *   activeLanguage: string | null,
 *   playheadCutoffTs: number | null,
 *   activeCyclePaths?: ReadonlyArray<string> | null,
 * }} ContoursPayload
 */

/** @param {ReturnType<typeof hitTestContours>} hit */
function hitKey(hit) {
  if (!hit) {
    return "";
  }
  if (hit.type === "file") {
    return `f:${hit.file.path}`;
  }
  return `a:${hit.annotation.id}:${hit.hitPart}`;
}

/**
 * Build anchored tooltip HTML for a hovered glyph or spatial review annotation.
 * @param {NonNullable<ReturnType<typeof hitTestContours>>} hit
 * @param {MetabrowserPublicSdk} mb
 * @param {boolean} gitAvailable
 */
function buildContourTooltipHtml(hit, mb, gitAvailable) {
  const fmt = (/** @type {number} */ n) => mb.formatInteger(n);
  if (hit.type === "annotation") {
    const ann = hit.annotation;
    const pm = postureMeta(ann.posture);
    const targetCount = Array.isArray(ann.targets) ? ann.targets.length : 0;
    const hint = hit.isCycleAnnotation
      ? "Click badge to focus note or inspect cycle links"
      : "Click badge to focus Spatial Review note";
    return [
      `<div class="ca-tip-card">`,
      `<div class="ca-tip-title">#${hit.annIndex} · ${escHtml(ann.title)}</div>`,
      `<div class="ca-tip-meta">${escHtml(pm.label)} · ${fmt(targetCount)} ${targetCount === 1 ? "file" : "files"}</div>`,
      ann.observation ? `<div class="ca-tip-body">${escHtml(ann.observation)}</div>` : "",
      `<div class="ca-tip-hint">${escHtml(hint)}</div>`,
      `</div>`,
    ].join("");
  }

  const f = hit.file;
  const slocLabel = f.code_lines !== null ? `${fmt(f.code_lines)} SLOC` : "unmeasured SLOC";
  const rows = [
    ["Lines", slocLabel],
    ["Symbols", fmt(f.symbol_count)],
    ["Fan-in / out", `${fmt(f.in_degree)} / ${fmt(f.out_degree)} (tangle ${fmt(f.tangle_index)})`],
    ["Blast radius", `${fmt(f.blast_radius)} upstream`],
    ["Depth", `L${f.layer}`],
  ];
  if (gitAvailable) {
    rows.push(["Git commits", fmt(f.commits)]);
  }
  const rowsHtml = rows
    .map(
      ([k, v]) =>
        `<div class="ca-tip-row"><span>${escHtml(k)}</span><strong>${escHtml(v)}</strong></div>`,
    )
    .join("");
  const hint = hit.isCycleFile
    ? "In circular dependency · Click to open Cycle Inspector"
    : "Click to open file";
  return [
    `<div class="ca-tip-card">`,
    `<div class="ca-tip-title">${escHtml(f.name)}</div>`,
    `<div class="ca-tip-meta">${escHtml(f.path)}</div>`,
    `<div class="ca-tip-rows">${rowsHtml}</div>`,
    `<div class="ca-tip-hint">${escHtml(hint)}</div>`,
    `</div>`,
  ].join("");
}

let panelSeq = 0;

/**
 * Mount the interactive Complexity Contours & Spatial Review Lens panel inside `host`.
 *
 * @param {HTMLElement} host
 * @param {ContoursHostApi} api
 */
export function mountComplexityContoursPanel(host, api) {
  const { doc, mb } = api;
  const colorMenuId = `ca-contours-color-menu-${++panelSeq}`;

  /** @type {{ yAxis: "mass" | "churn" | "depth", roleScope: "authored" | "all", colorAxis: string, colorMenuOpen: boolean, showReviewLens: boolean, expanded: boolean, postureFilter: string, selectedAnnotationId: string | null }} */
  const state = {
    yAxis: "mass",
    roleScope: "all",
    colorAxis: "filetype",
    colorMenuOpen: false,
    showReviewLens: true,
    expanded: false,
    postureFilter: "all",
    selectedAnnotationId: null,
  };

  /** @type {ContoursPayload} */
  let payload = {
    path: "",
    graph: null,
    history: null,
    graphPending: false,
    graphProgress: null,
    graphError: null,
    activeLanguage: null,
    playheadCutoffTs: null,
  };

  let lastPath = "";
  let disposed = false;
  let suspended = false;
  let themeRevision = 0;
  /** @type {MetabrowserTallyProgressHandle | null} */
  let graphTally = null;

  // Camera zoom & pan state
  const cam = { zoom: 1, panX: 0, panY: 0 };
  let dragging = false;
  let dragMoved = false;
  let dragX = 0;
  let dragY = 0;
  let startPanX = 0;
  let startPanY = 0;

  // Hover & layout caches
  /** @type {ReturnType<typeof computeContoursLayout> | null} */
  let cachedLayout = null;
  let cachedLayoutKey = "";
  /** @type {HTMLCanvasElement | null} */
  let baseCanvas = null;
  let baseCacheKey = "";
  /** @type {ReturnType<typeof hitTestContours>} */
  let pointerHit = null;
  /** @type {string | null} */
  let hoveredNoteId = null;
  /** @type {number | null} */
  let hoveredNoteY = null;

  // Build structural DOM
  host.textContent = "";
  const section = doc.createElement("section");
  section.className = "ca-section ca-contours-section";
  section.setAttribute("data-section", "complexity-contours");

  const headingRow = doc.createElement("div");
  headingRow.className = "ca-heading-row";
  const heading = doc.createElement("h2");
  heading.className = "section-heading";
  heading.textContent = "Complexity Contours";

  const toolbar = doc.createElement("div");
  toolbar.className = "ca-viz-toolbar";
  headingRow.append(heading, toolbar);

  const noteBanner = doc.createElement("p");
  noteBanner.className = "ca-section-note ca-contours-note";
  noteBanner.hidden = true;

  const loadingSurface = doc.createElement("div");
  loadingSurface.className = "ca-loading-surface ca-contours-loading-surface";
  loadingSurface.setAttribute("aria-hidden", "true");
  loadingSurface.hidden = true;

  const split = doc.createElement("div");
  split.className = "ca-contours-split";

  const stageCol = doc.createElement("div");
  stageCol.className = "ca-contours-stage-col";

  const stageEl = doc.createElement("div");
  stageEl.className = "ca-contours-stage";
  const canvas = doc.createElement("canvas");
  canvas.className = "ca-viz-canvas";
  canvas.setAttribute("aria-label", "Complexity Contours density map");
  stageEl.append(canvas);

  const legendBar = doc.createElement("div");
  legendBar.className = "ca-contours-legend";
  legendBar.setAttribute("aria-label", "Complexity Contours legend");

  stageCol.append(stageEl, legendBar);

  // Right-margin Tufte Spatial Review Notes column
  const notesCol = doc.createElement("aside");
  notesCol.className = "ca-marginalia";
  notesCol.setAttribute("aria-label", "Spatial Review Notes");

  const notesHead = doc.createElement("div");
  notesHead.className = "ca-marginalia-head";
  const notesTitleRow = doc.createElement("div");
  notesTitleRow.className = "ca-marginalia-title-row";
  const notesCountEl = doc.createElement("span");
  notesCountEl.className = "ca-marginalia-count";
  const notesProvEl = doc.createElement("span");
  notesProvEl.className = "ca-marginalia-prov";
  notesTitleRow.append(notesCountEl, notesProvEl);
  const postureFilterSlot = doc.createElement("div");
  postureFilterSlot.className = "ca-posture-filter";
  notesHead.append(notesTitleRow, postureFilterSlot);

  const notesList = doc.createElement("div");
  notesList.className = "ca-marginalia-list";
  notesCol.append(notesHead, notesList);

  split.append(stageCol, notesCol);
  section.append(headingRow, noteBanner, loadingSurface, split);
  host.append(section);

  const compositor = createStageCompositor(canvas, { doc });
  const tipAnchor = createStageTooltipAnchor(doc, stageEl, mb);

  /** @type {(() => void) | null} */
  let unbindToolbar = null;
  /** @type {(() => void) | null} */
  let unbindPosture = null;

  /** @type {HTMLButtonElement | null} */
  let zoomResetBtn = null;

  function renderToolbar() {
    unbindToolbar?.();
    unbindToolbar = null;
    toolbar.textContent = "";

    const gitAvailable = Boolean(payload.history?.git_available);
    const yOptions = gitAvailable ? Y_AXES : Y_AXES.filter((ya) => ya.id !== "churn");
    if (mb.filterControls) {
      const ySlot = doc.createElement("span");
      ySlot.className = "ca-toolbar-slot";
      ySlot.innerHTML = mb.filterControls.groupHtml({
        key: "ca-contours-yaxis",
        select: "one",
        layout: "joined",
        label: "Complexity Contours Y axis",
        options: yOptions.map((ya) => ({
          value: ya.id,
          label: ya.label,
        })),
        value: state.yAxis,
      });

      const roleSlot = doc.createElement("span");
      roleSlot.className = "ca-toolbar-slot";
      roleSlot.innerHTML = mb.filterControls.groupHtml({
        key: "ca-contours-roles",
        select: "one",
        layout: "joined",
        label: "Complexity Contours file roles",
        options: [
          { value: "all", label: "All Roles" },
          { value: "authored", label: "Authored" },
        ],
        value: state.roleScope,
      });

      const colorSlot = doc.createElement("span");
      colorSlot.className = "ca-toolbar-slot";
      colorSlot.innerHTML = mb.filterControls.menuGroupHtml({
        key: "ca-contours-color",
        label: "Color by",
        select: "one",
        menuId: colorMenuId,
        anyLabel: "File Type",
        anyValue: "filetype",
        open: state.colorMenuOpen,
        value: state.colorAxis,
        options: COLOR_AXES.filter((c) => c.id !== "filetype").map((c) => ({
          value: c.id,
          label: c.label,
        })),
      });

      const lensSlot = doc.createElement("span");
      lensSlot.className = "ca-toolbar-slot";
      lensSlot.innerHTML = mb.filterControls.toggleHtml({
        key: "ca-contours-lens",
        label: "Review Lens",
        pressed: state.showReviewLens,
      });

      toolbar.append(ySlot, roleSlot, colorSlot, lensSlot);
      unbindToolbar = mb.filterControls.bind(toolbar, {
        onChange(key, value) {
          if (disposed) {
            return;
          }
          if (key === "ca-contours-yaxis") {
            if (value === "mass" || value === "depth" || (value === "churn" && gitAvailable)) {
              state.yAxis = value;
              renderToolbar();
              paint("layout");
              renderLegend();
            }
          } else if (key === "ca-contours-roles") {
            state.roleScope = value === "authored" ? "authored" : "all";
            renderToolbar();
            paint("layout");
            renderLegend();
            renderMarginalia();
          }
        },
        onMenuToggle(key, open) {
          if (disposed) {
            return;
          }
          if (key === "ca-contours-color") {
            state.colorMenuOpen = open;
            renderToolbar();
          }
        },
        onMenuPick(key, value) {
          if (disposed) {
            return;
          }
          if (key === "ca-contours-color") {
            state.colorAxis = value || "filetype";
            state.colorMenuOpen = false;
            renderToolbar();
            paint("layout");
          }
        },
        onToggle(key, pressed) {
          if (disposed) {
            return;
          }
          if (key === "ca-contours-lens") {
            state.showReviewLens = pressed;
            renderToolbar();
            paint("layout");
            renderMarginalia();
          }
        },
      });
    }

    // Zoom controls (1x - 4x)
    const zoomGroup = doc.createElement("span");
    zoomGroup.className = "ca-zoom-group";
    const zoomOut = doc.createElement("button");
    zoomOut.type = "button";
    zoomOut.className = "chip ca-zoom-btn";
    zoomOut.textContent = "-";
    zoomOut.setAttribute("aria-label", "Zoom out Complexity Contours");
    zoomOut.addEventListener("click", () => setZoom(cam.zoom / 1.3));

    zoomResetBtn = doc.createElement("button");
    zoomResetBtn.type = "button";
    zoomResetBtn.className = "chip ca-zoom-btn ca-zoom-pct";
    zoomResetBtn.textContent = `${Math.round(cam.zoom * 100)}%`;
    zoomResetBtn.setAttribute("aria-label", "Reset Complexity Contours zoom");
    zoomResetBtn.addEventListener("click", () => resetZoom());

    const zoomIn = doc.createElement("button");
    zoomIn.type = "button";
    zoomIn.className = "chip ca-zoom-btn";
    zoomIn.textContent = "+";
    zoomIn.setAttribute("aria-label", "Zoom in Complexity Contours");
    zoomIn.addEventListener("click", () => setZoom(cam.zoom * 1.3));

    zoomGroup.append(zoomOut, zoomResetBtn, zoomIn);
    toolbar.append(zoomGroup);

    const expandBtn = doc.createElement("button");
    expandBtn.type = "button";
    expandBtn.className = "chip ca-expand-btn";
    expandBtn.textContent = state.expanded ? "Compact" : "Expand";
    expandBtn.setAttribute("aria-pressed", String(state.expanded));
    expandBtn.setAttribute("aria-label", "Toggle Complexity Contours height");
    expandBtn.addEventListener("click", () => {
      state.expanded = !state.expanded;
      stageEl.classList.toggle("is-expanded", state.expanded);
      split.classList.toggle("is-expanded", state.expanded);
      renderToolbar();
      paint("none");
    });
    toolbar.append(expandBtn);
  }

  function syncZoomUi() {
    if (zoomResetBtn) {
      zoomResetBtn.textContent = `${Math.round(cam.zoom * 100)}%`;
    }
    stageEl.classList.toggle("is-zoomed", cam.zoom > 1.01);
  }

  function clampPan() {
    if (cam.zoom <= 1.01) {
      cam.panX = 0;
      cam.panY = 0;
      return;
    }
    const w = stageEl.clientWidth || DEFAULT_STAGE_WIDTH;
    const h = stageEl.clientHeight || DEFAULT_STAGE_HEIGHT;
    cam.panX = clamp(cam.panX, -w * (cam.zoom - 1) * 0.55, w * (cam.zoom - 1) * 0.55);
    cam.panY = clamp(cam.panY, -h * (cam.zoom - 1) * 0.55, h * (cam.zoom - 1) * 0.55);
  }

  /** @param {number} nextZoom @param {"none" | "layout"} [transition] */
  function setZoom(nextZoom, transition = "layout") {
    cam.zoom = clamp(Math.round(nextZoom * 100) / 100, MIN_ZOOM, MAX_ZOOM);
    clampPan();
    syncZoomUi();
    paint(transition);
  }

  function resetZoom() {
    cam.zoom = 1;
    cam.panX = 0;
    cam.panY = 0;
    syncZoomUi();
    paint("layout");
  }

  function renderLegend() {
    legendBar.textContent = "";
    const theme = readHostVizTheme(doc, mb);

    const row1 = doc.createElement("div");
    row1.className = "ca-legend-row";

    const glyphGroup = doc.createElement("span");
    glyphGroup.className = "ca-legend-group";
    const glyphKicker = doc.createElement("span");
    glyphKicker.className = "ca-legend-kicker";
    glyphKicker.textContent = "Glyphs";
    glyphGroup.append(glyphKicker);

    /** @type {Set<ContourGlyphShape>} */
    const presentShapes = new Set();
    let hasCycleNodes = false;
    if (cachedLayout && cachedLayout.pts.length > 0) {
      for (const pt of cachedLayout.pts) {
        presentShapes.add(pt.shape);
        if (pt.f.scc_id !== null) {
          hasCycleNodes = true;
        }
      }
    }
    const visibleGlyphs =
      presentShapes.size > 0
        ? LEGEND_GLYPHS.filter((item) => presentShapes.has(item.shape))
        : LEGEND_GLYPHS.slice(0, 1);

    for (const item of visibleGlyphs) {
      const entry = doc.createElement("span");
      entry.className = "ca-legend-item";
      const iconCanvas = doc.createElement("canvas");
      iconCanvas.className = "ca-legend-glyph-canvas";
      iconCanvas.width = 14;
      iconCanvas.height = 14;
      iconCanvas.setAttribute("aria-hidden", "true");
      const ictx = typeof iconCanvas.getContext === "function" ? iconCanvas.getContext("2d") : null;
      if (ictx) {
        drawContourGlyph(ictx, 7, 7, 4.4, item.shape, theme.accent, theme, {});
      }
      entry.append(iconCanvas, item.label);
      glyphGroup.append(entry);
    }

    if (hasCycleNodes) {
      const entry = doc.createElement("span");
      entry.className = "ca-legend-item";
      const iconCanvas = doc.createElement("canvas");
      iconCanvas.className = "ca-legend-glyph-canvas";
      iconCanvas.width = 16;
      iconCanvas.height = 16;
      iconCanvas.setAttribute("aria-hidden", "true");
      const ictx = typeof iconCanvas.getContext === "function" ? iconCanvas.getContext("2d") : null;
      if (ictx) {
        drawContourGlyph(ictx, 8, 8, 3.2, "circle", theme.accent, theme, {
          ring: true,
          ringColor: theme.statusError,
        });
      }
      entry.append(iconCanvas, "In cycle");
      glyphGroup.append(entry);
    }

    const densityGroup = doc.createElement("span");
    densityGroup.className = "ca-legend-group";
    const densityKicker = doc.createElement("span");
    densityKicker.className = "ca-legend-kicker";
    densityKicker.textContent = "Contours";
    const ramp = doc.createElement("span");
    ramp.className = "ca-density-ramp";
    ramp.setAttribute("aria-hidden", "true");
    for (let i = 1; i <= 4; i += 1) {
      const step = doc.createElement("span");
      step.className = `ca-density-step ca-density-s${i}`;
      ramp.append(step);
    }
    const densityLabel = doc.createElement("span");
    densityLabel.className = "ca-legend-item";
    densityLabel.append(ramp, "File density");
    densityGroup.append(densityKicker, densityLabel);

    row1.append(glyphGroup, densityGroup);

    const row2 = doc.createElement("div");
    row2.className = "ca-legend-row";

    const outlineGroup = doc.createElement("span");
    outlineGroup.className = "ca-legend-group";
    const outlineKicker = doc.createElement("span");
    outlineKicker.className = "ca-legend-kicker";
    outlineKicker.textContent = "Outlines";
    outlineGroup.append(outlineKicker);
    for (const [cls, label] of [
      ["ca-legend-outline-solid", "Anchor"],
      ["ca-legend-outline-dashed", "Multi-file cluster"],
      ["ca-legend-outline-dotted", "After playhead"],
    ]) {
      const item = doc.createElement("span");
      item.className = "ca-legend-item";
      const sw = doc.createElement("span");
      sw.className = `ca-legend-outline ${cls}`;
      sw.setAttribute("aria-hidden", "true");
      item.append(sw, label);
      outlineGroup.append(item);
    }

    const guide = doc.createElement("span");
    guide.className = "ca-legend-hint";
    guide.textContent =
      "Size encodes symbols · Click a file to open, a cycle node to inspect links, or a numbered badge to focus its note";
    row2.append(outlineGroup, guide);

    legendBar.append(row1, row2);
  }

  /**
   * @param {HTMLElement} targetHost
   * @param {"missing" | "busy"} kind
   * @param {string} accessibleLabel
   * @returns {MetabrowserTallyProgressHandle}
   */
  function mountTallyProgress(targetHost, kind, accessibleLabel) {
    if (typeof mb.createTallyProgress === "function") {
      return mb.createTallyProgress(targetHost, { kind, label: accessibleLabel, doc });
    }
    const element = mb.createLoadingProgress(
      kind === "busy" ? "updating" : "missing",
      accessibleLabel,
      doc,
    );
    targetHost.append(element);
    return {
      element,
      update() {},
      clear() {
        element.remove();
      },
      dispose() {
        element.remove();
      },
    };
  }

  function disposeGraphTally() {
    graphTally?.dispose();
    graphTally = null;
  }

  function renderBanner() {
    if (payload.graphPending && !payload.graph) {
      noteBanner.hidden = false;
      split.hidden = true;
      if (!graphTally) {
        noteBanner.replaceChildren();
        graphTally = mountTallyProgress(noteBanner, "missing", "Graphing code structure");
      }
      if (payload.graphProgress) {
        graphTally.update(payload.graphProgress);
      }
      loadingSurface.hidden = !hasMeasuredProgress(payload.graphProgress);
      return;
    }
    disposeGraphTally();
    loadingSurface.hidden = true;
    if (payload.graphError && !payload.graph) {
      split.hidden = true;
      noteBanner.hidden = false;
      noteBanner.textContent = payload.graphError;
      return;
    }
    split.hidden = false;
    const omitted = cachedLayout?.omittedUnmeasuredCount ?? 0;
    const totals = /** @type {Record<string, unknown> | null} */ (payload.graph?.totals ?? null);
    const truncated = Boolean(totals?.files_truncated);
    /** @type {string[]} */
    const notes = [];
    if (omitted > 0 && state.yAxis === "mass") {
      notes.push(
        `${mb.formatInteger(omitted)} unmeasured ${omitted === 1 ? "file" : "files"} omitted on Mass (LOC) axis (switch Y-Axis to Depth or Churn to include all graph files).`,
      );
    }
    if (truncated) {
      const shown = typeof totals?.shown_files === "number" ? totals.shown_files : 0;
      const total = typeof totals?.files === "number" ? totals.files : shown;
      notes.push(
        `Showing top ${mb.formatInteger(shown)} of ${mb.formatInteger(total)} source files by coupling and measured lines.`,
      );
    }
    if (notes.length) {
      noteBanner.hidden = false;
      noteBanner.textContent = notes.join(" ");
    } else {
      noteBanner.hidden = true;
      noteBanner.replaceChildren();
    }
  }

  /**
   * Scroll only the `.ca-marginalia` column to reveal *noteEl*, clearing the sticky header
   * without hijacking the outer page scroll position (ported from vizz 0b6a9c4).
   *
   * @param {HTMLElement | null} noteEl
   * @param {{ smooth?: boolean, alignTop?: boolean }} [opts]
   */
  function scrollMarginaliaToNote(noteEl, opts = {}) {
    if (!noteEl || !notesCol) {
      return;
    }
    const smooth = Boolean(opts.smooth);
    const alignTop = Boolean(opts.alignTop);
    const reduced =
      typeof doc.defaultView?.matchMedia === "function" &&
      doc.defaultView.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const headH = Number(notesHead.offsetHeight) || 56;
    const cur = Number(notesCol.scrollTop) || 0;
    const vh = Number(notesCol.clientHeight) || 480;
    /** @type {number | null} */
    let relTop = null;
    let elH = Number(noteEl.offsetHeight) || 96;
    if (
      typeof noteEl.getBoundingClientRect === "function" &&
      typeof notesCol.getBoundingClientRect === "function"
    ) {
      const er = noteEl.getBoundingClientRect();
      const cr = notesCol.getBoundingClientRect();
      if ((cr && cr.height > 0) || (er && er.height > 0)) {
        relTop = cur + (er.top - cr.top);
        if (er && er.height > 0) {
          elH = er.height;
        }
      }
    }
    if (relTop === null && typeof noteEl.offsetTop === "number") {
      const colOff = typeof notesCol.offsetTop === "number" ? notesCol.offsetTop : 0;
      relTop =
        noteEl.offsetParent === notesCol
          ? noteEl.offsetTop
          : Math.max(0, noteEl.offsetTop - colOff);
    }
    if (relTop === null || !Number.isFinite(relTop)) {
      return;
    }
    /** @type {number | null} */
    let nextScroll = null;
    if (alignTop) {
      nextScroll = Math.max(0, Math.round(relTop - headH - 8));
    } else {
      const topEdge = relTop - headH - 6;
      const botEdge = relTop + elH;
      if (topEdge < cur) {
        nextScroll = Math.max(0, Math.round(topEdge));
      } else if (botEdge > cur + vh) {
        nextScroll = Math.max(0, Math.round(botEdge - vh + 8));
      }
    }
    if (nextScroll === null) {
      return;
    }
    const scrollH = Number(notesCol.scrollHeight) || 0;
    if (scrollH > vh) {
      nextScroll = Math.min(nextScroll, Math.max(0, scrollH - vh));
    }
    if (typeof notesCol.scrollTo === "function") {
      try {
        notesCol.scrollTo({ top: nextScroll, behavior: smooth && !reduced ? "smooth" : "auto" });
        return;
      } catch {
        // Fall back to direct scrollTop assignment in minimal DOM environments.
      }
    }
    notesCol.scrollTop = nextScroll;
  }

  /** @param {string | null} annId @param {boolean} [shouldScroll] */
  function highlightMarginNote(annId, shouldScroll = false) {
    /** @type {HTMLElement | null} */
    let linked = null;
    const cards = notesList.querySelectorAll(".ca-margin-note");
    for (const card of cards) {
      const matched = Boolean(annId && card.getAttribute("data-ann-id") === annId);
      card.classList.toggle("is-linked", matched);
      if (matched) {
        linked = /** @type {HTMLElement} */ (card);
      }
    }
    if (shouldScroll && linked) {
      scrollMarginaliaToNote(linked, { smooth: false, alignTop: false });
    }
  }

  /** @param {string} annId */
  function focusMarginNote(annId) {
    state.selectedAnnotationId = annId;
    const rawAnns = Array.isArray(payload.graph?.annotations)
      ? /** @type {ContourAnnotation[]} */ (payload.graph.annotations)
      : [];
    const matchedAnn = rawAnns.find((a) => a?.id === annId);
    if (matchedAnn && state.postureFilter !== "all" && matchedAnn.posture !== state.postureFilter) {
      state.postureFilter = "all";
      renderMarginalia();
    }
    tipAnchor.hide();
    /** @type {HTMLElement | null} */
    let matchedEl = null;
    for (const card of notesList.querySelectorAll(".ca-margin-note")) {
      const isMatch = card.getAttribute("data-ann-id") === annId;
      card.classList.toggle("is-selected", isMatch);
      if (isMatch) {
        matchedEl = /** @type {HTMLElement} */ (card);
      }
    }
    if (matchedEl) {
      scrollMarginaliaToNote(matchedEl, { smooth: true, alignTop: true });
      if (typeof matchedEl.focus === "function") {
        try {
          matchedEl.focus({ preventScroll: true });
        } catch {
          // Ignore non-focusable stubs.
        }
      }
    }
  }

  function renderMarginalia() {
    if (payload.graphPending && !payload.graph) {
      return;
    }
    unbindPosture?.();
    unbindPosture = null;
    postureFilterSlot.textContent = "";
    notesList.textContent = "";

    const rawAnns = Array.isArray(payload.graph?.annotations)
      ? /** @type {ContourAnnotation[]} */ (payload.graph.annotations)
      : [];
    const rawFiles = Array.isArray(payload.graph?.files) ? payload.graph.files : [];
    /** @type {Map<string, string>} */
    const servedByRel = new Map();
    for (const f of rawFiles) {
      if (f && typeof f === "object" && typeof f.path === "string") {
        servedByRel.set(f.path, typeof f.served_path === "string" ? f.served_path : f.path);
      }
    }

    /** @type {string[]} */
    const presentPostures = [];
    /** @type {Map<string, number>} */
    const counts = new Map();
    for (const ann of rawAnns) {
      if (ann?.posture) {
        if (!counts.has(ann.posture)) {
          presentPostures.push(ann.posture);
        }
        counts.set(ann.posture, (counts.get(ann.posture) ?? 0) + 1);
      }
    }
    if (state.postureFilter !== "all" && !counts.has(state.postureFilter)) {
      state.postureFilter = "all";
    }

    if (mb.filterControls && presentPostures.length > 0) {
      postureFilterSlot.innerHTML = mb.filterControls.groupHtml({
        key: "ca-contours-posture",
        select: "one",
        label: "Filter Spatial Review Notes by posture",
        options: [
          { value: "all", label: `All (${rawAnns.length})` },
          ...presentPostures.map((p) => ({
            value: p,
            label: `${postureMeta(p).label} (${counts.get(p) ?? 0})`,
          })),
        ],
        value: state.postureFilter,
      });
      unbindPosture = mb.filterControls.bind(postureFilterSlot, {
        onChange(key, value) {
          if (key === "ca-contours-posture" && !disposed) {
            state.postureFilter = value || "all";
            renderMarginalia();
          }
        },
      });
    }

    const entries = rawAnns
      .map((ann, idx) => ({ ann, num: idx + 1 }))
      .filter(({ ann }) => state.postureFilter === "all" || ann.posture === state.postureFilter);

    notesCountEl.textContent = `Review Notes (${entries.length}/${rawAnns.length})${state.showReviewLens ? "" : " · Lens Off"}`;
    notesProvEl.textContent = rawAnns.length ? "Static + Graph" : "";

    if (!entries.length) {
      const empty = doc.createElement("p");
      empty.className = "ca-marginalia-empty";
      empty.textContent = rawAnns.length
        ? "No review notes match this posture filter."
        : "No structural review notes detected for this scope.";
      notesList.append(empty);
      return;
    }

    const theme = readHostVizTheme(doc, mb);
    for (const { ann, num } of entries) {
      const pm = postureMeta(ann.posture);
      const card = doc.createElement("article");
      card.className = "ca-margin-note";
      card.tabIndex = -1;
      card.setAttribute("data-ann-id", ann.id);
      if (state.selectedAnnotationId === ann.id) {
        card.classList.add("is-selected");
      }

      const top = doc.createElement("div");
      top.className = "ca-margin-note-top";
      const badge = doc.createElement("span");
      badge.className = "ca-note-num";
      badge.textContent = String(num);
      badge.style.setProperty("--ca-note-accent", postureColor(ann.posture, theme.isDark));

      const title = doc.createElement("span");
      title.className = "ca-note-title";
      title.textContent = ann.title;

      const postureTag = doc.createElement("span");
      postureTag.className = `ca-note-posture ca-tone-${pm.tone}`;
      postureTag.textContent = pm.label;

      top.append(badge, title, postureTag);
      card.append(top);

      if (ann.observation) {
        const obs = doc.createElement("p");
        obs.className = "ca-note-body";
        obs.textContent = ann.observation;
        card.append(obs);
      }
      if (ann.why_it_matters) {
        const why = doc.createElement("p");
        why.className = "ca-note-why";
        why.textContent = ann.why_it_matters;
        card.append(why);
      }

      const totals = /** @type {Record<string, unknown> | null} */ (payload.graph?.totals ?? null);
      const hasCycles = typeof totals?.cycles === "number" && totals.cycles > 0;
      if (isCycleAnnotation(ann) && hasCycles) {
        const actions = doc.createElement("div");
        actions.className = "ca-note-actions";
        const inspectBtn = doc.createElement("button");
        inspectBtn.type = "button";
        inspectBtn.className = "chip ca-cycle-inspect-btn";
        inspectBtn.textContent = "Inspect Cycle Links";
        inspectBtn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          api.openCycleInspector(ann.targets?.[0] ?? null);
        });
        actions.append(inspectBtn);
        card.append(actions);
      }

      const targets = Array.isArray(ann.targets) ? ann.targets : [];
      if (targets.length) {
        const filesRow = doc.createElement("div");
        filesRow.className = "ca-note-files";
        for (const tp of targets.slice(0, 4)) {
          const btn = doc.createElement("button");
          btn.type = "button";
          btn.className = "ca-inline-file-link ca-note-file-btn";
          btn.textContent = tp;
          btn.addEventListener("click", (ev) => {
            ev.stopPropagation();
            api.openFile(servedByRel.get(tp) ?? tp);
          });
          filesRow.append(btn);
        }
        if (targets.length > 4) {
          const more = doc.createElement("span");
          more.className = "ca-note-more";
          more.textContent = `+${targets.length - 4} more`;
          filesRow.append(more);
        }
        card.append(filesRow);
      }

      card.addEventListener("mouseenter", () => {
        if (!state.showReviewLens) {
          return;
        }
        hoveredNoteId = ann.id;
        const cardRect = card.getBoundingClientRect?.();
        const stageRect = stageEl.getBoundingClientRect?.();
        if (cardRect && stageRect && stageRect.height > 0) {
          hoveredNoteY = cardRect.top + cardRect.height * 0.5 - stageRect.top;
        } else {
          hoveredNoteY = null;
        }
        paint("hover");
      });
      card.addEventListener("mouseleave", () => {
        if (hoveredNoteId === ann.id) {
          hoveredNoteId = null;
          hoveredNoteY = null;
          paint("hover");
        }
      });
      card.addEventListener("click", () => {
        state.selectedAnnotationId = ann.id;
        for (const sibling of notesList.querySelectorAll(".ca-margin-note")) {
          sibling.classList.toggle("is-selected", sibling === card);
        }
      });

      notesList.append(card);
    }
  }

  /** @param {number} cw @param {number} ch */
  function ensureLayout(cw, ch) {
    const graphFilesLen = Array.isArray(payload.graph?.files) ? payload.graph.files.length : 0;
    const graphAnnsLen = Array.isArray(payload.graph?.annotations)
      ? payload.graph.annotations.length
      : 0;
    const gitFlag = payload.history?.git_available ? 1 : 0;
    const key = [
      payload.path,
      graphFilesLen,
      graphAnnsLen,
      gitFlag,
      state.yAxis,
      state.roleScope,
      state.colorAxis,
      state.showReviewLens ? 1 : 0,
      payload.activeLanguage ?? "",
      payload.playheadCutoffTs ?? "",
      cw,
      ch,
    ].join("|");
    if (!cachedLayout || cachedLayoutKey !== key) {
      cachedLayout = computeContoursLayout(
        payload.graph,
        payload.history,
        {
          yAxis: state.yAxis,
          roleScope: state.roleScope,
          colorAxis: state.colorAxis,
          showReviewLens: state.showReviewLens,
          activeLanguage: payload.activeLanguage,
          playheadCutoffTs: payload.playheadCutoffTs,
        },
        { w: cw, h: ch },
      );
      cachedLayoutKey = key;
      baseCacheKey = "";
    }
    return cachedLayout;
  }

  /** @param {"none" | "hover" | "layout"} [transition] */
  function paint(transition = "none") {
    if (disposed || suspended) {
      return;
    }
    if ((payload.graphPending || payload.graphError) && !payload.graph) {
      renderBanner();
      return;
    }
    const defaultStageH = state.expanded ? EXPANDED_STAGE_HEIGHT : DEFAULT_STAGE_HEIGHT;
    const stageRect = stageEl.getBoundingClientRect?.();
    const cw = Math.max(
      240,
      Math.round(stageRect?.width || stageEl.clientWidth || DEFAULT_STAGE_WIDTH),
    );
    const ch = Math.max(
      200,
      Math.round(stageRect?.height || stageEl.clientHeight || defaultStageH),
    );
    const dpr = Math.min(3, Math.max(1, doc.defaultView?.devicePixelRatio || 1));
    const tw = Math.max(1, Math.round(cw * dpr));
    const th = Math.max(1, Math.round(ch * dpr));

    const layout = ensureLayout(cw, ch);
    renderBanner();
    const theme = readHostVizTheme(doc, mb);

    const bKey = `${cachedLayoutKey}|t:${themeRevision}|${theme.isDark ? "d" : "l"}|${tw}x${th}`;
    if (!baseCanvas && typeof doc.createElement === "function") {
      baseCanvas = doc.createElement("canvas");
    }
    if (baseCanvas && baseCacheKey !== bKey) {
      const bSetup = setupHiDpiCanvas(baseCanvas, cw, ch, dpr);
      if (bSetup) {
        bSetup.ctx.clearRect(0, 0, cw, ch);
        paintContoursBase(bSetup.ctx, layout, theme);
        baseCacheKey = bKey;
      }
    }

    const activeCyclePaths =
      Array.isArray(payload.activeCyclePaths) && payload.activeCyclePaths.length > 0
        ? payload.activeCyclePaths
        : null;
    const activeHover =
      pointerHit || hoveredNoteId || activeCyclePaths
        ? {
            ...(pointerHit ?? {}),
            hoveredAnnotationId: hoveredNoteId,
            noteY: hoveredNoteY,
            activeCyclePaths,
          }
        : null;

    compositor.render({
      tw,
      th,
      transition,
      paint(ctx) {
        ctx.save();
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        if (cam.zoom > 1.001) {
          ctx.beginPath();
          ctx.rect(0, 0, cw, ch);
          ctx.clip();
          ctx.translate(cw * 0.5 + cam.panX, ch * 0.5 + cam.panY);
          ctx.scale(cam.zoom, cam.zoom);
          ctx.translate(-cw * 0.5, -ch * 0.5);
        }
        if (baseCanvas && baseCacheKey === bKey && baseCanvas.width > 0 && baseCanvas.height > 0) {
          ctx.drawImage(baseCanvas, 0, 0, cw, ch);
        } else {
          paintContoursBase(ctx, layout, theme);
        }
        if (activeHover) {
          paintContoursOverlay(ctx, layout, activeHover, theme);
        }
        ctx.restore();
      },
    });
  }

  /** @param {number} clientX @param {number} clientY */
  function hitTestClient(clientX, clientY) {
    if (!cachedLayout) {
      return null;
    }
    const rect = canvas.getBoundingClientRect?.();
    if (!rect || rect.width <= 0 || rect.height <= 0) {
      return null;
    }
    const lx = clientX - rect.left;
    const ly = clientY - rect.top;
    if (cam.zoom > 1.001) {
      const wx = (lx - rect.width * 0.5 - cam.panX) / cam.zoom + rect.width * 0.5;
      const wy = (ly - rect.height * 0.5 - cam.panY) / cam.zoom + rect.height * 0.5;
      return hitTestContours(cachedLayout, wx, wy);
    }
    return hitTestContours(cachedLayout, lx, ly);
  }

  /** @param {{ x: number, y: number, w: number, h: number }} worldRect */
  function worldToStageRect(worldRect) {
    if (cam.zoom <= 1.001) {
      return worldRect;
    }
    const cw = stageEl.clientWidth || cachedLayout?.w || DEFAULT_STAGE_WIDTH;
    const ch = stageEl.clientHeight || cachedLayout?.h || DEFAULT_STAGE_HEIGHT;
    return {
      x: (worldRect.x - cw * 0.5) * cam.zoom + cw * 0.5 + cam.panX,
      y: (worldRect.y - ch * 0.5) * cam.zoom + ch * 0.5 + cam.panY,
      w: worldRect.w * cam.zoom,
      h: worldRect.h * cam.zoom,
    };
  }

  /** @param {MouseEvent} ev */
  const onMouseMove = (ev) => {
    if (dragging) {
      return;
    }
    const hit = hitTestClient(ev.clientX, ev.clientY);
    const changed = hitKey(pointerHit) !== hitKey(hit);
    pointerHit = hit;
    canvas.style.cursor = hit ? "pointer" : cam.zoom > 1.01 ? "grab" : "default";
    if (changed) {
      const linkedAnnId = hit?.annotation && state.showReviewLens ? hit.annotation.id : null;
      highlightMarginNote(linkedAnnId, Boolean(linkedAnnId));
      paint("hover");
    }
    if (hit) {
      tipAnchor.show(
        hitKey(hit),
        worldToStageRect(hit.rect),
        buildContourTooltipHtml(hit, mb, Boolean(payload.history?.git_available)),
      );
    } else {
      tipAnchor.hide();
    }
  };

  const onMouseLeave = () => {
    canvas.style.cursor = cam.zoom > 1.01 ? "grab" : "default";
    if (pointerHit) {
      pointerHit = null;
      highlightMarginNote(null);
      paint("hover");
    }
    tipAnchor.hide();
  };

  /** @param {MouseEvent} ev */
  const onClick = (ev) => {
    if (dragMoved) {
      return;
    }
    const hit = hitTestClient(ev.clientX, ev.clientY);
    if (!hit) {
      return;
    }
    if (hit.type === "annotation") {
      focusMarginNote(hit.annotation.id);
      return;
    }
    if (hit.isCycleFile) {
      api.openCycleInspector(hit.file.path);
      return;
    }
    api.openFile(hit.file.served_path);
  };

  /** @param {WheelEvent} ev */
  const onWheel = (ev) => {
    if (!ev.ctrlKey && !ev.metaKey) {
      return;
    }
    ev.preventDefault();
    setZoom(cam.zoom * (ev.deltaY < 0 ? 1.16 : 0.86), "none");
  };

  /** @param {MouseEvent} ev */
  const onMouseDown = (ev) => {
    if (ev.button !== 0 || cam.zoom <= 1.01) {
      return;
    }
    dragging = true;
    dragMoved = false;
    dragX = ev.clientX;
    dragY = ev.clientY;
    startPanX = cam.panX;
    startPanY = cam.panY;
    stageEl.classList.add("is-panning");
  };

  /** @param {MouseEvent} ev */
  const onWinMouseMove = (ev) => {
    if (!dragging) {
      return;
    }
    const dx = ev.clientX - dragX;
    const dy = ev.clientY - dragY;
    if (Math.hypot(dx, dy) > 4) {
      dragMoved = true;
    }
    cam.panX = startPanX + dx;
    cam.panY = startPanY + dy;
    clampPan();
    paint("none");
  };

  const onWinMouseUp = () => {
    if (!dragging) {
      return;
    }
    dragging = false;
    stageEl.classList.remove("is-panning");
    if (dragMoved) {
      setTimeout(() => {
        dragMoved = false;
      }, 0);
    }
  };

  canvas.addEventListener("mousemove", onMouseMove);
  canvas.addEventListener("mouseleave", onMouseLeave);
  canvas.addEventListener("click", onClick);
  canvas.addEventListener("wheel", onWheel, { passive: false });
  canvas.addEventListener("mousedown", onMouseDown);
  const win = doc.defaultView;
  win?.addEventListener("mousemove", onWinMouseMove);
  win?.addEventListener("mouseup", onWinMouseUp);

  /** @type {ResizeObserver | null} */
  let resizeObserver = null;
  if (typeof ResizeObserver === "function") {
    resizeObserver = new ResizeObserver(() => {
      if (!disposed && !suspended) {
        clampPan();
        paint("none");
      }
    });
    resizeObserver.observe(stageEl);
  }

  /** @type {MutationObserver | null} */
  let themeObserver = null;
  if (typeof MutationObserver === "function" && doc.documentElement) {
    themeObserver = new MutationObserver(() => {
      if (disposed) {
        return;
      }
      themeRevision += 1;
      baseCacheKey = "";
      renderLegend();
      renderMarginalia();
      if (!suspended) {
        paint("none");
      }
    });
    themeObserver.observe(doc.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
  }

  renderToolbar();
  renderLegend();

  return Object.freeze({
    /** @param {MetabrowserProgressSnapshot | null} snapshot */
    setProgress(snapshot) {
      if (disposed) {
        return;
      }
      payload = { ...payload, graphProgress: snapshot };
      if (payload.graphPending && !payload.graph) {
        renderBanner();
      }
    },
    /** @param {ContoursPayload} next */
    update(next) {
      if (disposed) {
        return;
      }
      const scopeChanged = next.path !== lastPath;
      const graphChanged = next.graph !== payload.graph;
      const historyChanged = next.history !== payload.history;
      const gitChanged =
        Boolean(next.history?.git_available) !== Boolean(payload.history?.git_available);
      const langChanged = next.activeLanguage !== payload.activeLanguage;
      const playheadChanged = next.playheadCutoffTs !== payload.playheadCutoffTs;
      const cyclePathsChanged = !samePathList(next.activeCyclePaths, payload.activeCyclePaths);
      const pendingChanged = next.graphPending !== payload.graphPending;
      const errorChanged = next.graphError !== payload.graphError;
      const progressChanged = next.graphProgress !== payload.graphProgress;

      if (
        !scopeChanged &&
        !graphChanged &&
        !historyChanged &&
        !langChanged &&
        !playheadChanged &&
        !cyclePathsChanged &&
        !pendingChanged &&
        !errorChanged
      ) {
        payload = next;
        if (progressChanged && payload.graphPending && !payload.graph) {
          renderBanner();
        }
        return;
      }

      payload = next;
      lastPath = next.path;

      // Loading with no graph yet: show calm breathing box / live tally and never paint empty prose.
      if (payload.graphPending && !payload.graph) {
        if (scopeChanged) {
          disposeGraphTally();
          state.selectedAnnotationId = null;
          state.postureFilter = "all";
          pointerHit = null;
          hoveredNoteId = null;
          hoveredNoteY = null;
          cam.zoom = 1;
          cam.panX = 0;
          cam.panY = 0;
          syncZoomUi();
          cachedLayout = null;
          cachedLayoutKey = "";
          baseCacheKey = "";
          renderToolbar();
        }
        renderBanner();
        return;
      }

      // Fast path 1: Cycle Inspector selection toggle -> overlay repaint only.
      if (
        !scopeChanged &&
        !graphChanged &&
        !historyChanged &&
        !langChanged &&
        !playheadChanged &&
        !pendingChanged &&
        !errorChanged &&
        cyclePathsChanged
      ) {
        paint("hover");
        return;
      }

      // Fast path 2: 60fps Code River playhead scrub -> reuse marginalia, legend, and toolbar.
      if (
        !scopeChanged &&
        !graphChanged &&
        !historyChanged &&
        !langChanged &&
        !pendingChanged &&
        !errorChanged &&
        playheadChanged
      ) {
        paint("none");
        return;
      }

      if (scopeChanged) {
        disposeGraphTally();
        state.selectedAnnotationId = null;
        state.postureFilter = "all";
        pointerHit = null;
        hoveredNoteId = null;
        hoveredNoteY = null;
        cam.zoom = 1;
        cam.panX = 0;
        cam.panY = 0;
        syncZoomUi();
      }
      if (state.yAxis === "churn" && !payload.history?.git_available) {
        state.yAxis = "mass";
      }
      if (gitChanged || scopeChanged) {
        renderToolbar();
      }
      cachedLayoutKey = "";
      baseCacheKey = "";
      renderBanner();
      renderMarginalia();
      paint("layout");
      renderLegend();
    },
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      disposeGraphTally();
      pointerHit = null;
      hoveredNoteId = null;
      hoveredNoteY = null;
      tipAnchor.hide();
      compositor.suspend();
      if (baseCanvas) {
        baseCanvas.width = 0;
        baseCanvas.height = 0;
        baseCacheKey = "";
      }
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      paint("none");
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      disposeGraphTally();
      unbindToolbar?.();
      unbindPosture?.();
      resizeObserver?.disconnect();
      themeObserver?.disconnect();
      canvas.removeEventListener("mousemove", onMouseMove);
      canvas.removeEventListener("mouseleave", onMouseLeave);
      canvas.removeEventListener("click", onClick);
      canvas.removeEventListener("wheel", onWheel);
      canvas.removeEventListener("mousedown", onMouseDown);
      win?.removeEventListener("mousemove", onWinMouseMove);
      win?.removeEventListener("mouseup", onWinMouseUp);
      tipAnchor.dispose();
      compositor.destroy();
      if (baseCanvas) {
        baseCanvas.width = 0;
        baseCanvas.height = 0;
        baseCanvas = null;
      }
    },
  });
}
