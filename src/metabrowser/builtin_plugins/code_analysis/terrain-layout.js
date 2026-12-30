// Pure, browserless layout, KDE contour grid, painting, and hit-testing for the
// Complexity & Coupling Terrain plate (emulating vizz `complexity_terrain`).
//
// Plots every analyzed file by source lines (log10 SLOC on Y) against structural
// coupling (log2(1 + in_degree + out_degree) on X, falling back cleanly to comment
// ratio on non-graph folders), overlays a 44×28 2D Gaussian KDE elevation field and
// median quadrant crosshairs, and never allows quadrant labels to collide with glyphs.

import {
  formatBytes,
  formatCount,
  joinServedPath,
  normalizeFolderPath,
} from "./code-analysis-model.js";

/** KDE elevation grid resolution (matches vizz complexity_terrain). */
const GX = 44;
const GY = 28;
const KDE_LEVELS = Object.freeze([0.16, 0.32, 0.5, 0.7, 0.86]);

/**
 * @typedef {{
 *   path: string,
 *   servedPath: string,
 *   name: string,
 *   dir: string,
 *   fileType: string,
 *   codeLines: number,
 *   commentLines: number,
 *   blankLines: number,
 *   bytes: number,
 *   inDegree: number,
 *   outDegree: number,
 *   coupling: number,
 *   blastRadius: number,
 *   downstreamReach: number,
 *   sccId: number | null,
 *   symbolCount: number,
 *   commentRatio: number,
 *   ageSeconds: number | null,
 *   matched: boolean,
 * }} TerrainFile
 */

/**
 * @typedef {{
 *   file: TerrainFile,
 *   x: number,
 *   y: number,
 *   xv: number,
 *   yv: number,
 *   r: number,
 * }} TerrainPoint
 */

/**
 * @typedef {{
 *   w: number,
 *   h: number,
 *   padL: number,
 *   padR: number,
 *   padT: number,
 *   padB: number,
 *   plotW: number,
 *   plotH: number,
 *   topGutter: number,
 *   botGutter: number,
 *   xMode: "coupling" | "comments",
 *   xLabel: string,
 *   yLabel: string,
 *   xMin: number,
 *   xMax: number,
 *   yMin: number,
 *   yMax: number,
 *   medX: number,
 *   medY: number,
 *   xTicks: Array<{ v: number, pos: number, label: string }>,
 *   yTicks: Array<{ v: number, pos: number, label: string }>,
 *   points: TerrainPoint[],
 *   pointByPath: Map<string, TerrainPoint>,
 *   neighborsByPath: Map<string, string[]>,
 *   kdeGrid: Float32Array,
 *   kdePeak: number,
 *   focalLabels: Array<{ pt: TerrainPoint, x: number, y: number, align: "left" | "right" }>,
 *   matchedCount: number,
 *   totalCount: number,
 * }} TerrainLayout
 */

/**
 * @typedef {{
 *   isDark: boolean,
 *   bg: string,
 *   surface: string,
 *   border: string,
 *   borderSubtle: string,
 *   text: string,
 *   textMuted: string,
 *   link: string,
 *   cycle: string,
 *   contour: string,
 *   upstream: string,
 *   downstream: string,
 *   dnaColors?: Record<number, string>,
 *   fontSans: string,
 *   fileColor: (key: string) => string,
 * }} PlatePalette
 */

/** @param {number} n @param {number} lo @param {number} hi */
function clamp(n, lo, hi) {
  return n < lo ? lo : n > hi ? hi : n;
}

/** Deterministic hash in `[0, 1)` for jitter placement. @param {number} seed */
function hash01(seed) {
  let x = (seed ^ 0x9e3779b9) >>> 0;
  x = Math.imul(x ^ (x >>> 16), 0x85ebca6b) >>> 0;
  x = Math.imul(x ^ (x >>> 13), 0xc2b2ae35) >>> 0;
  return ((x ^ (x >>> 16)) >>> 0) / 4294967296;
}

/** @param {string} str */
function strHash(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

/** @param {number[]} values */
function median(values) {
  if (!values.length) {
    return 0;
  }
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) * 0.5;
}

/** @param {string} relPath */
function baseName(relPath) {
  const idx = relPath.lastIndexOf("/");
  return idx >= 0 ? relPath.slice(idx + 1) : relPath;
}

/** @param {string} relPath */
function dirName(relPath) {
  const idx = relPath.lastIndexOf("/");
  return idx >= 0 ? relPath.slice(0, idx) : "";
}

/**
 * Check whether a file satisfies active language/directory cross-filters.
 *
 * @param {string} relPath
 * @param {string} fileType
 * @param {{ filterLanguage?: string | null, filterDir?: string | null }} state
 */
function matchesFilter(relPath, fileType, state) {
  if (state.filterLanguage && fileType !== state.filterLanguage) {
    return false;
  }
  if (state.filterDir !== null && state.filterDir !== undefined) {
    if (state.filterDir === "") {
      if (relPath.includes("/")) {
        return false;
      }
    } else if (relPath !== state.filterDir && !relPath.startsWith(`${state.filterDir}/`)) {
      return false;
    }
  }
  return true;
}

/**
 * Merge `/report` (`files` slice or `views.largest`) and `/graph` file entries into one
 * deduplicated list of TerrainFile records.
 *
 * @param {Record<string, any> | null} report
 * @param {Record<string, any> | null} graph
 * @param {import("./code-analysis-model.js").CodeAnalysisState} state
 * @returns {TerrainFile[]}
 */
export function collectTerrainFiles(report, graph, state) {
  const basePath = normalizeFolderPath(report?.path ?? graph?.path);
  /** @type {Map<string, TerrainFile>} */
  const byPath = new Map();

  const reportFiles = Array.isArray(report?.files)
    ? report.files
    : Array.isArray(report?.views?.largest?.files)
      ? report.views.largest.files
      : [];

  for (const raw of reportFiles) {
    if (!raw || typeof raw !== "object" || typeof raw.path !== "string" || !raw.path) {
      continue;
    }
    const cls =
      raw.classification && typeof raw.classification === "object" ? raw.classification : null;
    const allM = raw.metrics?.all && typeof raw.metrics.all === "object" ? raw.metrics.all : null;
    const fileType = String(raw.file_type ?? cls?.file_type ?? "unknown");
    const codeLines = Number(raw.code_lines ?? allM?.code_lines ?? 0) || 0;
    const commentLines = Number(raw.comment_lines ?? allM?.comment_lines ?? 0) || 0;
    const blankLines = Number(raw.blank_lines ?? allM?.code_blank_lines ?? 0) || 0;
    const physLines = Number(raw.physical_lines ?? allM?.physical_lines ?? 0) || 0;
    const bytes = Number(raw.bytes ?? 0) || 0;
    const totalLines = codeLines + commentLines + blankLines;
    const effectiveLines =
      codeLines > 0 ? codeLines : physLines > 0 ? physLines : Math.max(1, Math.round(bytes / 42));
    byPath.set(raw.path, {
      path: raw.path,
      servedPath: String(raw.served_path ?? joinServedPath(basePath, raw.path)),
      name: baseName(raw.path),
      dir: dirName(raw.path),
      fileType,
      codeLines: effectiveLines,
      commentLines,
      blankLines,
      bytes,
      inDegree: 0,
      outDegree: 0,
      coupling: 0,
      blastRadius: 0,
      downstreamReach: 0,
      sccId: null,
      symbolCount: 0,
      commentRatio: totalLines > 0 ? commentLines / totalLines : 0,
      ageSeconds: typeof raw.age_s === "number" ? raw.age_s : null,
      matched: matchesFilter(raw.path, fileType, state),
    });
  }

  const graphFiles = Array.isArray(graph?.files) ? graph.files : [];
  for (const gf of graphFiles) {
    if (!gf || typeof gf !== "object" || typeof gf.path !== "string" || !gf.path) {
      continue;
    }
    const existing = byPath.get(gf.path);
    const inDeg = Number(gf.in_degree) || 0;
    const outDeg = Number(gf.out_degree) || 0;
    const coupling = Number(gf.coupling ?? inDeg + outDeg) || 0;
    const lang = String(gf.language ?? existing?.fileType ?? "unknown");
    const codeLines = Number(gf.code_lines ?? existing?.codeLines ?? gf.physical_lines ?? 0) || 0;
    const commentLines = Number(gf.comment_lines ?? existing?.commentLines ?? 0) || 0;
    const blankLines = Number(gf.blank_lines ?? existing?.blankLines ?? 0) || 0;
    const totalLines = codeLines + commentLines + blankLines;
    const bytes = Number(gf.bytes ?? existing?.bytes ?? 0) || 0;
    const effectiveLines = codeLines > 0 ? codeLines : Math.max(1, Math.round(bytes / 42));
    byPath.set(gf.path, {
      path: gf.path,
      servedPath: String(
        gf.served_path ?? existing?.servedPath ?? joinServedPath(basePath, gf.path),
      ),
      name: baseName(gf.path),
      dir: String(gf.dir ?? existing?.dir ?? dirName(gf.path)),
      fileType: lang,
      codeLines: effectiveLines,
      commentLines,
      blankLines,
      bytes,
      inDegree: inDeg,
      outDegree: outDeg,
      coupling,
      blastRadius: Number(gf.blast_radius) || 0,
      downstreamReach: Number(gf.downstream_reach) || 0,
      sccId: typeof gf.scc_id === "number" ? gf.scc_id : null,
      symbolCount: Number(gf.symbol_count) || 0,
      commentRatio: totalLines > 0 ? commentLines / totalLines : (existing?.commentRatio ?? 0),
      ageSeconds: existing?.ageSeconds ?? null,
      matched: matchesFilter(gf.path, lang, state),
    });
  }

  return [...byPath.values()].sort((a, b) => a.path.localeCompare(b.path));
}

/**
 * Compute deterministic Complexity & Coupling Terrain layout, KDE elevation grid,
 * median crosshairs, and non-overlapping focal labels.
 *
 * @param {Record<string, any> | null} report
 * @param {Record<string, any> | null} graph
 * @param {import("./code-analysis-model.js").CodeAnalysisState} state
 * @param {{ w: number, h: number }} dims
 * @returns {TerrainLayout}
 */
export function computeTerrainLayout(report, graph, state, dims) {
  const w = Math.max(240, Math.round(dims.w || 760));
  const h = Math.max(220, Math.round(dims.h || 380));
  const padL = 58;
  const padR = 20;
  const padT = 22;
  const padB = 40;
  const topGutter = 18;
  const botGutter = 20;
  const plotW = Math.max(80, w - padL - padR);
  const plotH = Math.max(80, h - padT - padB);
  const innerH = Math.max(40, plotH - topGutter - botGutter);

  const files = collectTerrainFiles(report, graph, state);
  const hasCoupling = files.some((f) => f.coupling > 0);
  /** @type {"coupling" | "comments"} */
  const xMode = hasCoupling ? "coupling" : "comments";

  /** @param {TerrainFile} f */
  const xVal = (f) => (xMode === "coupling" ? Math.log2(1 + f.coupling) : f.commentRatio * 100);
  /** @param {TerrainFile} f */
  const yVal = (f) => Math.log10(Math.max(5, f.codeLines));

  let maxXv = xMode === "coupling" ? Math.log2(16) : 35;
  let maxYv = Math.log10(1000);
  for (const f of files) {
    const xv = xVal(f);
    const yv = yVal(f);
    if (xv > maxXv) {
      maxXv = xv;
    }
    if (yv > maxYv) {
      maxYv = yv;
    }
  }

  const xMin = xMode === "coupling" ? -0.18 : -2;
  const xMax =
    xMode === "coupling"
      ? Math.max(Math.log2(17) + 0.2, maxXv + 0.35)
      : Math.min(100, Math.max(40, maxXv + 6));
  const yMin = Math.log10(5) - 0.28;
  const yMax = maxYv + 0.18;

  /** @param {number} xv */
  const toX = (xv) => padL + ((xv - xMin) / Math.max(0.1, xMax - xMin)) * plotW;
  /** @param {number} yv */
  const toY = (yv) =>
    padT + topGutter + innerH - ((yv - yMin) / Math.max(0.1, yMax - yMin)) * innerH;

  const dense = files.length > 220;
  /** @type {TerrainPoint[]} */
  const points = [];
  /** @type {Map<string, TerrainPoint>} */
  const pointByPath = new Map();

  for (const f of files) {
    const xv = xVal(f);
    const yv = yVal(f);
    const seed = strHash(f.path);
    const isZeroX = xMode === "coupling" ? f.coupling === 0 : f.commentRatio === 0;
    const jx = isZeroX
      ? (hash01(seed * 37 + 3) - 0.5) * (dense ? 12 : 8)
      : (hash01(seed * 19 + 5) - 0.5) * 3;
    const jy = (hash01(seed * 29 + 7) - 0.5) * 3;
    const x = clamp(toX(xv) + jx, padL + 5, padL + plotW - 5);
    const y = clamp(toY(yv) + jy, padT + topGutter + 4, padT + plotH - botGutter - 4);
    const baseR = clamp(
      3.2 +
        Math.sqrt(Math.max(0, f.symbolCount)) * 0.44 +
        (f.coupling > 0 ? Math.log2(1 + f.coupling) * 0.28 : 0),
      3.2,
      8.5,
    );
    const r = dense ? baseR * 0.86 : baseR;
    const pt = { file: f, x, y, xv, yv, r };
    points.push(pt);
    pointByPath.set(f.path, pt);
  }

  // Build neighbor lookup from graph edges for hover lines.
  /** @type {Map<string, string[]>} */
  const neighborsByPath = new Map();
  const edges = Array.isArray(graph?.edges) ? graph.edges : [];
  for (const edge of edges) {
    if (!edge || typeof edge.source !== "string" || typeof edge.target !== "string") {
      continue;
    }
    if (!pointByPath.has(edge.source) || !pointByPath.has(edge.target)) {
      continue;
    }
    let a = neighborsByPath.get(edge.source);
    if (!a) {
      a = [];
      neighborsByPath.set(edge.source, a);
    }
    if (!a.includes(edge.target)) {
      a.push(edge.target);
    }
    let b = neighborsByPath.get(edge.target);
    if (!b) {
      b = [];
      neighborsByPath.set(edge.target, b);
    }
    if (!b.includes(edge.source)) {
      b.push(edge.source);
    }
  }

  // 44×28 2D Gaussian KDE elevation grid.
  const kdeGrid = new Float32Array(GX * GY);
  const rad = 3;
  const sigma2 = points.length < 18 ? 3.4 : 2.6;
  for (const pt of points) {
    const gx = ((pt.x - padL) / plotW) * (GX - 1);
    const gy = ((pt.y - padT) / plotH) * (GY - 1);
    const ix0 = Math.max(0, Math.floor(gx) - rad);
    const ix1 = Math.min(GX - 1, Math.ceil(gx) + rad);
    const iy0 = Math.max(0, Math.floor(gy) - rad);
    const iy1 = Math.min(GY - 1, Math.ceil(gy) + rad);
    for (let iy = iy0; iy <= iy1; iy += 1) {
      for (let ix = ix0; ix <= ix1; ix += 1) {
        const d2 = (ix - gx) * (ix - gx) + (iy - gy) * (iy - gy);
        if (d2 <= rad * rad + 1) {
          kdeGrid[iy * GX + ix] += Math.exp(-d2 / sigma2);
        }
      }
    }
  }
  let kdePeak = 1e-4;
  for (let i = 0; i < kdeGrid.length; i += 1) {
    if (kdeGrid[i] > kdePeak) {
      kdePeak = kdeGrid[i];
    }
  }

  // Median crosshairs (computed over matched points, or all points if filter empty).
  const activePts = points.filter((p) => p.file.matched);
  const medBasis = activePts.length ? activePts : points;
  const medXv = median(medBasis.map((p) => p.xv));
  const medYv = median(medBasis.map((p) => p.yv));
  const medX = clamp(toX(medXv), padL + 16, padL + plotW - 16);
  const medY = clamp(toY(medYv), padT + topGutter + 12, padT + plotH - botGutter - 12);

  // Axis ticks.
  /** @type {Array<{ v: number, pos: number, label: string }>} */
  const xTicks = [];
  if (xMode === "coupling") {
    for (const deg of [0, 1, 3, 7, 15, 31, 63]) {
      const lv = Math.log2(1 + deg);
      if (lv <= xMax + 0.05) {
        xTicks.push({ v: lv, pos: toX(lv), label: String(deg) });
      }
    }
  } else {
    for (const pct of [0, 10, 20, 30, 50, 75]) {
      if (pct <= xMax + 1) {
        xTicks.push({ v: pct, pos: toX(pct), label: `${pct}%` });
      }
    }
  }

  /** @type {Array<{ v: number, pos: number, label: string }>} */
  const yTicks = [];
  for (const loc of [10, 50, 100, 300, 1000, 3000, 10000]) {
    const lv = Math.log10(loc);
    if (lv >= yMin - 0.05 && lv <= yMax + 0.05) {
      yTicks.push({
        v: lv,
        pos: toY(lv),
        label: loc >= 1000 ? `${loc / 1000}k` : String(loc),
      });
    }
  }

  // Pick up to 4 non-overlapping focal callouts for the highest-leverage files.
  const focalCandidates = [...medBasis]
    .sort(
      (a, b) =>
        b.file.coupling * 2 +
        Math.log10(Math.max(5, b.file.codeLines)) * 3 +
        (b.file.sccId !== null ? 4 : 0) -
        (a.file.coupling * 2 +
          Math.log10(Math.max(5, a.file.codeLines)) * 3 +
          (a.file.sccId !== null ? 4 : 0)),
    )
    .slice(0, 8);
  /** @type {Array<{ pt: TerrainPoint, x: number, y: number, align: "left" | "right" }>} */
  const focalLabels = [];
  /** @type {Array<{ x: number, y: number, w: number, h: number }>} */
  const labelBoxes = [];
  for (const pt of focalCandidates) {
    if (focalLabels.length >= 4) {
      break;
    }
    const labelW = Math.min(132, pt.file.name.length * 6.2 + 12);
    const labelH = 14;
    const placeLeft = pt.x + pt.r + 6 + labelW > padL + plotW - 4;
    const lx = placeLeft ? pt.x - pt.r - 6 : pt.x + pt.r + 6;
    const ly = clamp(pt.y - 7, padT + topGutter + 2, padT + plotH - botGutter - labelH - 2);
    const box = { x: placeLeft ? lx - labelW : lx, y: ly, w: labelW, h: labelH };
    const collides = labelBoxes.some(
      (b) =>
        !(
          box.x + box.w + 4 < b.x ||
          b.x + b.w + 4 < box.x ||
          box.y + box.h + 3 < b.y ||
          b.y + b.h + 3 < box.y
        ),
    );
    if (!collides && box.x >= padL + 4 && box.x + box.w <= padL + plotW - 4) {
      labelBoxes.push(box);
      focalLabels.push({ pt, x: lx, y: ly + 10, align: placeLeft ? "right" : "left" });
    }
  }

  return {
    w,
    h,
    padL,
    padR,
    padT,
    padB,
    plotW,
    plotH,
    topGutter,
    botGutter,
    xMode,
    xLabel:
      xMode === "coupling"
        ? "Structural coupling (in + out internal deps, log₂)"
        : "Comment share (% of analyzed lines)",
    yLabel: "Source lines (log₁₀)",
    xMin,
    xMax,
    yMin,
    yMax,
    medX,
    medY,
    xTicks,
    yTicks,
    points,
    pointByPath,
    neighborsByPath,
    kdeGrid,
    kdePeak,
    focalLabels,
    matchedCount: activePts.length,
    totalCount: points.length,
  };
}

/**
 * Draw marching-squares iso-contour segments over the 44×28 KDE grid.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {TerrainLayout} L
 * @param {PlatePalette} pal
 */
function paintKdeContours(ctx, L, pal) {
  if (!L.points.length) {
    return;
  }
  const cellW = L.plotW / (GX - 1);
  const cellH = L.plotH / (GY - 1);

  // Subtle shaded elevation fill per cell.
  for (let iy = 0; iy < GY - 1; iy += 1) {
    for (let ix = 0; ix < GX - 1; ix += 1) {
      const v =
        (L.kdeGrid[iy * GX + ix] +
          L.kdeGrid[iy * GX + ix + 1] +
          L.kdeGrid[(iy + 1) * GX + ix] +
          L.kdeGrid[(iy + 1) * GX + ix + 1]) /
        (4 * L.kdePeak);
      if (v < 0.1) {
        continue;
      }
      ctx.save();
      ctx.globalAlpha = clamp(v * (pal.isDark ? 0.18 : 0.12), 0.015, 0.18);
      ctx.fillStyle = pal.contour;
      ctx.fillRect(L.padL + ix * cellW, L.padT + iy * cellH, cellW + 0.6, cellH + 0.6);
      ctx.restore();
    }
  }

  // Iso-density contour strokes via linear edge interpolation.
  for (let li = 0; li < KDE_LEVELS.length; li += 1) {
    const threshold = KDE_LEVELS[li] * L.kdePeak;
    ctx.save();
    ctx.beginPath();
    for (let iy = 0; iy < GY - 1; iy += 1) {
      for (let ix = 0; ix < GX - 1; ix += 1) {
        const tl = L.kdeGrid[iy * GX + ix];
        const tr = L.kdeGrid[iy * GX + ix + 1];
        const br = L.kdeGrid[(iy + 1) * GX + ix + 1];
        const bl = L.kdeGrid[(iy + 1) * GX + ix];
        const x0 = L.padL + ix * cellW;
        const y0 = L.padT + iy * cellH;
        /** @type {Array<[number, number]>} */
        const crossings = [];
        if (tl >= threshold !== tr >= threshold) {
          const t = (threshold - tl) / (tr - tl || 1);
          crossings.push([x0 + t * cellW, y0]);
        }
        if (tr >= threshold !== br >= threshold) {
          const t = (threshold - tr) / (br - tr || 1);
          crossings.push([x0 + cellW, y0 + t * cellH]);
        }
        if (br >= threshold !== bl >= threshold) {
          const t = (threshold - bl) / (br - bl || 1);
          crossings.push([x0 + t * cellW, y0 + cellH]);
        }
        if (bl >= threshold !== tl >= threshold) {
          const t = (threshold - tl) / (bl - tl || 1);
          crossings.push([x0, y0 + t * cellH]);
        }
        if (crossings.length >= 2) {
          ctx.moveTo(crossings[0][0], crossings[0][1]);
          ctx.lineTo(crossings[1][0], crossings[1][1]);
        }
      }
    }
    ctx.globalAlpha = 0.18 + li * 0.07;
    ctx.strokeStyle = pal.contour;
    ctx.lineWidth = li >= 3 ? 1.1 : 0.75;
    ctx.stroke();
    ctx.restore();
  }
}

/**
 * Paint static terrain base layer onto the cached offscreen canvas.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {TerrainLayout} L
 * @param {PlatePalette} pal
 */
export function paintTerrainBase(ctx, L, pal) {
  ctx.fillStyle = pal.bg;
  ctx.fillRect(0, 0, L.w, L.h);

  // Plot frame.
  ctx.fillStyle = pal.surface;
  ctx.fillRect(L.padL, L.padT, L.plotW, L.plotH);

  if (!L.points.length) {
    ctx.strokeStyle = pal.border;
    ctx.lineWidth = 1;
    ctx.strokeRect(L.padL + 0.5, L.padT + 0.5, L.plotW - 1, L.plotH - 1);
    ctx.fillStyle = pal.textMuted;
    ctx.font = `500 12px ${pal.fontSans}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(
      "No analyzed files to plot for this selection.",
      L.padL + L.plotW * 0.5,
      L.padT + L.plotH * 0.5,
    );
    return;
  }

  // KDE contours clipped to plot box.
  ctx.save();
  ctx.beginPath();
  ctx.rect(L.padL, L.padT, L.plotW, L.plotH);
  ctx.clip();
  paintKdeContours(ctx, L, pal);

  // Subtle tick gridlines.
  ctx.strokeStyle = pal.borderSubtle;
  ctx.lineWidth = 0.75;
  for (const tk of L.xTicks) {
    ctx.beginPath();
    ctx.moveTo(Math.round(tk.pos) + 0.5, L.padT);
    ctx.lineTo(Math.round(tk.pos) + 0.5, L.padT + L.plotH);
    ctx.stroke();
  }
  for (const tk of L.yTicks) {
    ctx.beginPath();
    ctx.moveTo(L.padL, Math.round(tk.pos) + 0.5);
    ctx.lineTo(L.padL + L.plotW, Math.round(tk.pos) + 0.5);
    ctx.stroke();
  }

  // Dashed median quadrant crosshairs.
  ctx.save();
  ctx.setLineDash([4, 4]);
  ctx.strokeStyle = pal.border;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(Math.round(L.medX) + 0.5, L.padT + L.topGutter);
  ctx.lineTo(Math.round(L.medX) + 0.5, L.padT + L.plotH - L.botGutter);
  ctx.moveTo(L.padL, Math.round(L.medY) + 0.5);
  ctx.lineTo(L.padL + L.plotW, Math.round(L.medY) + 0.5);
  ctx.stroke();
  ctx.restore();

  // Quadrant captions anchored cleanly inside top and bottom gutters (zero glyph collision).
  ctx.fillStyle = pal.textMuted;
  ctx.font = `600 11px ${pal.fontSans}`;
  ctx.textBaseline = "middle";
  ctx.textAlign = "left";
  ctx.fillText(
    L.xMode === "coupling" ? "Large · Isolated" : "Large · Sparse comments",
    L.padL + 8,
    L.padT + 9,
  );
  ctx.fillText(
    L.xMode === "coupling" ? "Small · Quiet" : "Small · Sparse comments",
    L.padL + 8,
    L.padT + L.plotH - 9,
  );
  ctx.textAlign = "right";
  ctx.fillText(
    L.xMode === "coupling" ? "Hotspots (Large · Coupled)" : "Large · Well-commented",
    L.padL + L.plotW - 8,
    L.padT + 9,
  );
  ctx.fillText(
    L.xMode === "coupling" ? "Hubs (Small · Coupled)" : "Small · Well-commented",
    L.padL + L.plotW - 8,
    L.padT + L.plotH - 9,
  );

  // Paint file glyphs (unmatched first at reduced opacity, matched on top).
  for (const pass of [false, true]) {
    for (const pt of L.points) {
      if (pt.file.matched !== pass) {
        continue;
      }
      const fill = pal.fileColor(pt.file.fileType);
      ctx.save();
      ctx.globalAlpha = pass ? 0.88 : 0.16;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, pt.r, 0, Math.PI * 2);
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.lineWidth = pt.file.sccId !== null ? 1.8 : 0.85;
      ctx.strokeStyle = pt.file.sccId !== null ? pal.cycle : pal.bg;
      ctx.stroke();
      ctx.restore();
    }
  }

  // Focal callout labels.
  ctx.font = `500 11px ${pal.fontSans}`;
  ctx.textBaseline = "alphabetic";
  ctx.fillStyle = pal.text;
  for (const lbl of L.focalLabels) {
    ctx.textAlign = lbl.align;
    ctx.fillText(lbl.pt.file.name, lbl.x, lbl.y);
  }
  ctx.restore();

  // Plot border.
  ctx.strokeStyle = pal.border;
  ctx.lineWidth = 1;
  ctx.strokeRect(L.padL + 0.5, L.padT + 0.5, L.plotW - 1, L.plotH - 1);

  // Axis tick labels & titles.
  ctx.fillStyle = pal.textMuted;
  ctx.font = `500 11px ${pal.fontSans}`;
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (const tk of L.xTicks) {
    ctx.fillText(tk.label, tk.pos, L.padT + L.plotH + 5);
  }
  ctx.fillText(L.xLabel, L.padL + L.plotW * 0.5, L.h - 14);

  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const tk of L.yTicks) {
    ctx.fillText(tk.label, L.padL - 7, tk.pos);
  }
  ctx.save();
  ctx.translate(14, L.padT + L.plotH * 0.5);
  ctx.rotate(-Math.PI / 2);
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  ctx.fillText(L.yLabel, 0, 0);
  ctx.restore();
}

/**
 * Paint instant hover overlay on top of the cached terrain base image.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {TerrainLayout} L
 * @param {{ type: string, file?: TerrainFile, point?: TerrainPoint } | null} hover
 * @param {PlatePalette} pal
 */
export function paintTerrainOverlay(ctx, L, hover, pal) {
  if (hover?.type !== "file" || !hover.point) {
    return;
  }
  const pt = hover.point;
  const neighbors = L.neighborsByPath.get(pt.file.path) ?? [];

  ctx.save();
  ctx.beginPath();
  ctx.rect(L.padL, L.padT, L.plotW, L.plotH);
  ctx.clip();

  // Direct neighbor arcs inside the scatter.
  for (let i = 0; i < Math.min(neighbors.length, 32); i += 1) {
    const other = L.pointByPath.get(neighbors[i]);
    if (!other) {
      continue;
    }
    ctx.beginPath();
    ctx.moveTo(pt.x, pt.y);
    ctx.lineTo(other.x, other.y);
    ctx.strokeStyle = pal.link;
    ctx.globalAlpha = 0.45;
    ctx.lineWidth = 1.1;
    ctx.stroke();

    ctx.beginPath();
    ctx.arc(other.x, other.y, other.r + 2, 0, Math.PI * 2);
    ctx.globalAlpha = 0.85;
    ctx.strokeStyle = pal.link;
    ctx.lineWidth = 1.4;
    ctx.stroke();
  }

  // Crisp focus halo around hovered file.
  ctx.globalAlpha = 1;
  ctx.beginPath();
  ctx.arc(pt.x, pt.y, pt.r + 4, 0, Math.PI * 2);
  ctx.strokeStyle = pal.link;
  ctx.lineWidth = 2;
  ctx.stroke();

  ctx.beginPath();
  ctx.arc(pt.x, pt.y, pt.r + 1, 0, Math.PI * 2);
  ctx.fillStyle = pal.fileColor(pt.file.fileType);
  ctx.fill();
  ctx.restore();
}

/**
 * Hit-test the terrain scatter at CSS pixel coordinates `(x, y)`.
 *
 * @param {TerrainLayout} L
 * @param {number} x
 * @param {number} y
 */
export function hitTestTerrain(L, x, y) {
  if (!L || !Number.isFinite(x) || !Number.isFinite(y)) {
    return null;
  }
  /** @type {TerrainPoint | null} */
  let best = null;
  let bestScore = Infinity;
  for (const pt of L.points) {
    const dist = Math.hypot(x - pt.x, y - pt.y);
    const maxR = Math.max(pt.r + 5, 9);
    if (dist <= maxR) {
      const score = dist + (pt.file.matched ? 0 : 100);
      if (score < bestScore) {
        bestScore = score;
        best = pt;
      }
    }
  }
  if (!best) {
    return null;
  }
  return {
    type: /** @type {const} */ ("file"),
    id: best.file.path,
    file: best.file,
    point: best,
    servedPath: best.file.servedPath,
    rect: { x: best.x - best.r, y: best.y - best.r, w: best.r * 2, h: best.r * 2 },
  };
}

/**
 * Build calm escaped tooltip HTML for a hovered Terrain file.
 *
 * @param {{ file: TerrainFile }} hit
 * @param {(s: string) => string} esc
 */
export function terrainTooltipHtml(hit, esc) {
  const f = hit.file;
  const cycleTag = f.sccId !== null ? ` · cycle #${f.sccId + 1}` : "";
  const couplingLine =
    f.coupling > 0 || f.symbolCount > 0
      ? `${f.inDegree} in · ${f.outDegree} out · blast ${f.blastRadius} · ${f.symbolCount} symbols${cycleTag}`
      : `${formatBytes(f.bytes)} · ${(f.commentRatio * 100).toFixed(0)}% comments`;
  return (
    `<div class="tip-name">${esc(f.path)}</div>` +
    `<div class="tip-detail">${esc(f.fileType)} · ${esc(formatCount(f.codeLines))} SLOC</div>` +
    `<div class="tip-detail">${esc(couplingLine)}</div>`
  );
}
