// Reusable 2-stage memoized Canvas2D host for Code Analysis visualization plates.
//
// Owns:
// - DPR-aware backing stores (`paintBase` cached on an offscreen canvas; `paintOverlay`
//   redrawn over the cached base on hover at most once per animation frame),
// - pure OKLCH palette resolution from computed CSS custom properties + SDK file-type
//   distribution colors (re-reads automatically on `html[data-theme]` mutations),
// - ResizeObserver sizing with viewport bounds,
// - calm anchored native tooltips via `mb.tooltip.show(html, anchor)`,
// - surface retention lifecycle: `suspend()` disconnects observers, hides tooltips, and
//   releases GPU backing stores (`width = height = 0`); `resume()` restores and repaints.

/**
 * @typedef {{
 *   id: string,
 *   title: string,
 *   height?: number,
 *   computeLayout: (data: { report: Record<string, any> | null, graph: Record<string, any> | null, state: import("./code-analysis-model.js").CodeAnalysisState }, dims: { w: number, h: number }) => any,
 *   paintBase: (ctx: CanvasRenderingContext2D, layout: any, palette: import("./terrain-layout.js").PlatePalette) => void,
 *   paintOverlay: (ctx: CanvasRenderingContext2D, layout: any, hover: any, palette: import("./terrain-layout.js").PlatePalette) => void,
 *   hitTest: (layout: any, x: number, y: number) => any,
 *   tooltipHtml: (hit: any, esc: (s: string) => string) => string,
 * }} CodeAnalysisPlate
 */

/** @type {WeakMap<Element, () => Record<string, any>>} */
const plateInspectors = new WeakMap();

/**
 * Read live Canvas2D host diagnostics for automated browser verification.
 *
 * @param {Element | null | undefined} viewport
 */
export function inspectCodeAnalysisPlate(viewport) {
  if (!viewport) {
    return null;
  }
  const fn = plateInspectors.get(viewport);
  return fn ? fn() : null;
}

/** @param {string} str */
function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/**
 * Resolve all plate colors from live CSS custom properties and `mb.fileTypes`.
 *
 * @param {HTMLElement} host
 * @param {Document} doc
 * @param {MetabrowserPublicSdk} mb
 * @returns {import("./terrain-layout.js").PlatePalette}
 */
export function readPlatePalette(host, doc, mb) {
  const win = doc.defaultView;
  const isDark = doc.documentElement?.getAttribute?.("data-theme") === "dark";
  const styles = typeof win?.getComputedStyle === "function" ? win.getComputedStyle(host) : null;

  /** @param {string} prop @param {string} fallback */
  const token = (prop, fallback) => {
    const val = styles?.getPropertyValue(prop)?.trim();
    return val || fallback;
  };

  const bg = token("--bg", isDark ? "oklch(18% 0.008 255)" : "oklch(100% 0 0)");
  const surface = token(
    "--ca-plate-surface",
    isDark ? "oklch(21% 0.01 255)" : "oklch(98.5% 0.004 250)",
  );
  const border = token("--border", isDark ? "oklch(34% 0.012 255)" : "oklch(86% 0.008 250)");
  const borderSubtle = token(
    "--ca-plate-grid",
    isDark ? "oklch(28% 0.01 255)" : "oklch(92% 0.006 250)",
  );
  const text = token("--text", isDark ? "oklch(92% 0.006 250)" : "oklch(22% 0.01 255)");
  const textMuted = token("--muted", isDark ? "oklch(70% 0.01 250)" : "oklch(48% 0.012 255)");
  const link = token("--link", isDark ? "oklch(72% 0.14 245)" : "oklch(50% 0.16 248)");
  const cycle = token("--ca-viz-cycle", isDark ? "oklch(72% 0.16 32)" : "oklch(55% 0.19 28)");
  const contour = token("--ca-viz-contour", isDark ? "oklch(68% 0.10 235)" : "oklch(55% 0.11 235)");
  const upstream = token(
    "--ca-viz-upstream",
    isDark ? "oklch(74% 0.14 158)" : "oklch(50% 0.14 158)",
  );
  const downstream = token(
    "--ca-viz-downstream",
    isDark ? "oklch(74% 0.14 245)" : "oklch(52% 0.15 248)",
  );
  const dnaColors = {
    1: token("--ca-dna-type", isDark ? "oklch(76% 0.14 285)" : "oklch(52% 0.16 285)"),
    2: token("--ca-dna-fn", isDark ? "oklch(74% 0.14 240)" : "oklch(50% 0.15 240)"),
    3: token("--ca-dna-method", isDark ? "oklch(75% 0.13 175)" : "oklch(48% 0.13 175)"),
    4: token("--ca-dna-const", isDark ? "oklch(78% 0.13 78)" : "oklch(56% 0.14 75)"),
    5: token("--ca-dna-other", isDark ? "oklch(72% 0.11 335)" : "oklch(52% 0.13 335)"),
  };
  const fontSans = token("--font-sans", "system-ui, sans-serif");

  /** @param {string} key */
  const fileColor = (key) => {
    const fn = mb?.fileTypes?.distributionColor;
    if (typeof fn === "function") {
      const entry = fn(key);
      if (entry && typeof entry === "object") {
        return isDark ? entry.dark : entry.light;
      }
    }
    return textMuted;
  };

  return {
    isDark,
    bg,
    surface,
    border,
    borderSubtle,
    text,
    textMuted,
    link,
    cycle,
    contour,
    upstream,
    downstream,
    dnaColors,
    fontSans,
    fileColor,
  };
}

/**
 * Mount a 2-stage memoized Canvas2D host inside *viewport*.
 *
 * @param {HTMLElement} viewport
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   doc?: Document,
 *   onActivate?: (hit: any) => void,
 * }} [options]
 */
export function createPlateHost(viewport, mb, options = {}) {
  const doc = options.doc ?? viewport.ownerDocument ?? document;
  const win = doc.defaultView;

  viewport.textContent = "";
  const canvas = /** @type {HTMLCanvasElement} */ (doc.createElement("canvas"));
  canvas.className = "ca-plate-canvas";
  const anchor = doc.createElement("div");
  anchor.className = "ca-tooltip-anchor";
  anchor.setAttribute("aria-hidden", "true");
  viewport.append(canvas, anchor);

  const offscreen = /** @type {HTMLCanvasElement} */ (doc.createElement("canvas"));

  /** @type {CodeAnalysisPlate | null} */
  let activePlate = null;
  /** @type {{ report: Record<string, any> | null, graph: Record<string, any> | null, state: import("./code-analysis-model.js").CodeAnalysisState } | null} */
  let activeData = null;
  /** @type {any} */
  let layout = null;
  /** @type {any} */
  let hoveredHit = null;
  /** @type {string | null} */
  let hoveredId = null;
  /** @type {import("./terrain-layout.js").PlatePalette | null} */
  let lastPalette = null;
  let baseDirty = true;
  let suspended = false;
  let disposed = false;
  let cssWidth = 760;
  let cssHeight = 380;
  let dpr = 1;
  let rafId = 0;

  /** @type {ResizeObserver | null} */
  let resizeObserver = null;
  /** @type {MutationObserver | null} */
  let themeObserver = null;

  function measureSize() {
    const rect =
      typeof viewport.getBoundingClientRect === "function"
        ? viewport.getBoundingClientRect()
        : null;
    const measuredW = rect && rect.width > 120 ? Math.round(rect.width) : 760;
    const targetH = activePlate?.height ?? 380;
    const nextDpr = Math.min(3, Math.max(1, Number(win?.devicePixelRatio) || 1));
    if (measuredW !== cssWidth || targetH !== cssHeight || nextDpr !== dpr) {
      cssWidth = measuredW;
      cssHeight = targetH;
      dpr = nextDpr;
      baseDirty = true;
    }
  }

  function releaseBackingStores() {
    canvas.width = 0;
    canvas.height = 0;
    offscreen.width = 0;
    offscreen.height = 0;
  }

  function syncBackingStores() {
    const pw = Math.max(1, Math.round(cssWidth * dpr));
    const ph = Math.max(1, Math.round(cssHeight * dpr));
    if (canvas.width !== pw || canvas.height !== ph) {
      canvas.width = pw;
      canvas.height = ph;
      canvas.style.width = `${cssWidth}px`;
      canvas.style.height = `${cssHeight}px`;
    }
    if (offscreen.width !== pw || offscreen.height !== ph) {
      offscreen.width = pw;
      offscreen.height = ph;
      baseDirty = true;
    }
  }

  function paintNow() {
    rafId = 0;
    if (disposed || suspended || !activePlate || !activeData) {
      return;
    }
    measureSize();
    syncBackingStores();

    const ctx = canvas.getContext("2d");
    const offCtx = offscreen.getContext("2d");
    if (!ctx || !offCtx) {
      return;
    }

    const palette = readPlatePalette(viewport, doc, mb);
    lastPalette = palette;

    if (baseDirty || !layout) {
      layout = activePlate.computeLayout(activeData, { w: cssWidth, h: cssHeight });
      offCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      offCtx.clearRect(0, 0, cssWidth, cssHeight);
      activePlate.paintBase(offCtx, layout, palette);
      baseDirty = false;
    }

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(offscreen, 0, 0);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    activePlate.paintOverlay(ctx, layout, hoveredHit, palette);
  }

  function schedulePaint() {
    if (disposed || suspended) {
      return;
    }
    if (typeof win?.requestAnimationFrame === "function") {
      if (!rafId) {
        rafId = win.requestAnimationFrame(paintNow);
      }
    } else {
      paintNow();
    }
  }

  function clearHover() {
    if (!hoveredHit && hoveredId === null) {
      return;
    }
    hoveredHit = null;
    hoveredId = null;
    canvas.style.cursor = "";
    mb?.tooltip?.hide?.(viewport);
    schedulePaint();
  }

  /** @param {MouseEvent} event */
  function pointerCoords(event) {
    const rect = canvas.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  }

  /** @param {MouseEvent} event */
  function onPointerMove(event) {
    if (disposed || suspended || !activePlate || !layout) {
      return;
    }
    const { x, y } = pointerCoords(event);
    const hit = activePlate.hitTest(layout, x, y);
    const nextId = hit ? String(hit.id ?? "") : null;
    if (!hit) {
      clearHover();
      return;
    }
    if (nextId === hoveredId) {
      return;
    }
    hoveredHit = hit;
    hoveredId = nextId;
    canvas.style.cursor = "pointer";
    if (hit.rect) {
      anchor.style.left = `${Math.round(hit.rect.x)}px`;
      anchor.style.top = `${Math.round(hit.rect.y)}px`;
      anchor.style.width = `${Math.max(4, Math.round(hit.rect.w))}px`;
      anchor.style.height = `${Math.max(4, Math.round(hit.rect.h))}px`;
    }
    const html = activePlate.tooltipHtml(hit, mb?.escapeHtml ?? escapeHtml);
    mb?.tooltip?.show?.(html, anchor);
    schedulePaint();
  }

  /** @param {MouseEvent} event */
  function onClick(event) {
    if (disposed || suspended || !activePlate || !layout) {
      return;
    }
    const { x, y } = pointerCoords(event);
    const hit = activePlate.hitTest(layout, x, y);
    if (hit && options.onActivate) {
      options.onActivate(hit);
    }
  }

  function startObservers() {
    if (!resizeObserver && typeof win?.ResizeObserver === "function") {
      resizeObserver = new win.ResizeObserver(() => {
        baseDirty = true;
        schedulePaint();
      });
      resizeObserver.observe(viewport);
    }
    if (!themeObserver && typeof win?.MutationObserver === "function" && doc.documentElement) {
      themeObserver = new win.MutationObserver(() => {
        baseDirty = true;
        schedulePaint();
      });
      themeObserver.observe(doc.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme"],
      });
    }
  }

  function stopObservers() {
    resizeObserver?.disconnect();
    resizeObserver = null;
    themeObserver?.disconnect();
    themeObserver = null;
  }

  canvas.addEventListener("mousemove", onPointerMove);
  canvas.addEventListener("mouseleave", clearHover);
  canvas.addEventListener("click", onClick);
  startObservers();

  plateInspectors.set(viewport, () => ({
    plateId: activePlate?.id ?? null,
    suspended,
    cssWidth,
    cssHeight,
    dpr,
    backingWidth: canvas.width,
    backingHeight: canvas.height,
    offscreenWidth: offscreen.width,
    offscreenHeight: offscreen.height,
    theme: doc.documentElement?.getAttribute?.("data-theme") ?? "light",
    palette: lastPalette
      ? {
          bg: lastPalette.bg,
          surface: lastPalette.surface,
          cycle: lastPalette.cycle,
          upstream: lastPalette.upstream,
          downstream: lastPalette.downstream,
        }
      : null,
    layout,
    hoveredId,
  }));

  return Object.freeze({
    /**
     * Set active plate & data, invalidating cached base layer and repainting.
     *
     * @param {CodeAnalysisPlate} plate
     * @param {{ report: Record<string, any> | null, graph: Record<string, any> | null, state: import("./code-analysis-model.js").CodeAnalysisState }} data
     */
    setPlateAndData(plate, data) {
      if (disposed) {
        return;
      }
      layout = null;
      hoveredHit = null;
      hoveredId = null;
      canvas.style.cursor = "";
      mb?.tooltip?.hide?.(viewport);
      if (!data.report && !data.graph) {
        activePlate = null;
        activeData = null;
        releaseBackingStores();
        return;
      }
      activePlate = plate;
      activeData = data;
      baseDirty = true;
      schedulePaint();
    },
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      if (rafId && typeof win?.cancelAnimationFrame === "function") {
        win.cancelAnimationFrame(rafId);
        rafId = 0;
      }
      stopObservers();
      mb?.tooltip?.hide?.(viewport);
      releaseBackingStores();
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      baseDirty = true;
      startObservers();
      schedulePaint();
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      suspended = false;
      if (rafId && typeof win?.cancelAnimationFrame === "function") {
        win.cancelAnimationFrame(rafId);
        rafId = 0;
      }
      stopObservers();
      canvas.removeEventListener("mousemove", onPointerMove);
      canvas.removeEventListener("mouseleave", clearHover);
      canvas.removeEventListener("click", onClick);
      mb?.tooltip?.hide?.(viewport);
      releaseBackingStores();
      plateInspectors.delete(viewport);
    },
  });
}
