// CodeRiver — Standalone Canvas2D ThemeRiver / Streamgraph Storyline Engine.
// Adapted from vizz/typescript/src/code_river.js for strict ES-module checkJs compliance,
// Metabrowser OKLCH host palettes, and icon-catalog hygiene.
//
// Supports:
//   - Layout modes: "silhouette" (centered ThemeRiver), "wiggle" (Byron-Wattenberg 2008),
//     "stacked" (cumulative zero-baseline), "normalized" (0-100% proportional share)
//   - Composable overlays: commit velocity histogram, deconflicted milestones,
//     shockwave diamond beacons, cross-stream currents, and 3-tier scalable PR
//     merge-line + file-lineage overlay (batched 5-strata strokes for 1,000+ PRs)
//   - Deterministic 5-tier hitTest returning stationary tooltip anchor rects

import {
  clamp01,
  escHtml,
  hexWithAlpha,
  hoverColor,
  parseHex,
  safeCssColor,
  truncateLabel,
} from "./viz-canvas.js";

/** @typedef {import("./viz-canvas.js").VizThemePalette} VizThemePalette */

export const VALID_RIVER_MODES = Object.freeze(["silhouette", "wiggle", "stacked", "normalized"]);

const VALID_MODE_SET = new Set(VALID_RIVER_MODES);

/**
 * @typedef {{
 *   id: string,
 *   label: string,
 *   short?: string,
 *   color: string,
 *   dark?: string,
 *   values: ReadonlyArray<number>,
 * }} RiverSeriesInput
 */

/**
 * @typedef {{
 *   id: string,
 *   num?: number | null,
 *   sha?: string,
 *   title?: string,
 *   merge_ts?: number,
 *   merge_t?: number,
 *   commit_t?: ReadonlyArray<number>,
 *   commit_count?: number,
 *   files_count?: number,
 *   ins?: number,
 *   del?: number,
 *   file_ids?: ReadonlyArray<number>,
 *   files?: ReadonlyArray<{ path: string, seriesId?: string | null, prevT?: ReadonlyArray<number> }>,
 * }} PullRequestRecord
 */

/** @param {unknown} mode @returns {"silhouette" | "wiggle" | "stacked" | "normalized"} */
export function normalizeRiverMode(mode) {
  if (typeof mode === "string" && VALID_MODE_SET.has(mode)) {
    return /** @type {"silhouette" | "wiggle" | "stacked" | "normalized"} */ (mode);
  }
  return "silhouette";
}

/** @param {unknown} raw */
function safeNonNegNum(raw) {
  const n = Number(raw);
  return Number.isFinite(n) && n > 0 ? n : 0;
}

/** @param {number} n */
function fmtCompact(n) {
  const v = Number.isFinite(n) ? n : 0;
  if (v >= 1e6) {
    return `${(v / 1e6).toFixed(2)}M`;
  }
  if (v >= 1e4) {
    return `${(v / 1e3).toFixed(1)}k`;
  }
  if (v >= 1e3) {
    return `${(v / 1e3).toFixed(2)}k`;
  }
  return String(Math.round(v));
}

/** @param {unknown} tsSec */
export function formatUtcDate(tsSec) {
  const n = Number(tsSec);
  if (!Number.isFinite(n) || n <= 0) {
    return "";
  }
  const d = new Date(n * 1000);
  if (Number.isNaN(d.getTime())) {
    return "";
  }
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, "0");
  const day = String(d.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

/** @param {PullRequestRecord} pr */
function prMergePos(pr) {
  return pr.merge_t ?? Number.NaN;
}

/** @param {PullRequestRecord} pr */
function prMergeTs(pr) {
  return pr.merge_ts ?? 0;
}

/**
 * @param {PullRequestRecord} pr
 * @param {(commit: string) => string} shortCommitFn
 */
function prShortId(pr, shortCommitFn) {
  return pr.sha ? shortCommitFn(String(pr.sha)) : "";
}

/** @param {PullRequestRecord} pr */
function prCommitPositions(pr) {
  return Array.isArray(pr.commit_t) ? pr.commit_t : [];
}

/** @param {PullRequestRecord} pr */
function prCommitCount(pr) {
  const raw = pr.commit_count;
  if (raw !== undefined && raw !== null) {
    return Math.max(1, Math.round(safeNonNegNum(raw)));
  }
  return Math.max(1, prCommitPositions(pr).length);
}

/** @param {PullRequestRecord} pr */
function prFileIds(pr) {
  return Array.isArray(pr.file_ids) ? pr.file_ids : [];
}

/** @param {PullRequestRecord} pr */
function prImpactFiles(pr) {
  const raw = pr.files_count;
  if (raw !== undefined && raw !== null) {
    return safeNonNegNum(raw);
  }
  const fids = prFileIds(pr);
  if (fids.length) {
    return fids.length;
  }
  if (Array.isArray(pr.files)) {
    return pr.files.length;
  }
  return 0;
}

/** @param {PullRequestRecord} pr */
function prImpactChurn(pr) {
  return safeNonNegNum(pr.ins) + safeNonNegNum(pr.del);
}

/**
 * Pure ThemeRiver / Streamgraph layout solver.
 *
 * @param {ReadonlyArray<RiverSeriesInput>} series
 * @param {string} [mode]
 */
export function computeRiverLayout(series, mode = "silhouette") {
  const m = normalizeRiverMode(mode);
  const validSeries = Array.isArray(series)
    ? series.filter((sr) => Boolean(sr && typeof sr === "object"))
    : [];
  const S = validSeries.length;
  let N = 0;
  for (let s = 0; s < S; s += 1) {
    const src = validSeries[s].values;
    if (Array.isArray(src) && src.length > N) {
      N = src.length;
    }
  }
  if (S === 0 || N === 0) {
    return {
      S: 0,
      N: 0,
      y0: /** @type {Float64Array[]} */ ([]),
      y1: /** @type {Float64Array[]} */ ([]),
      totals: new Float64Array(0),
      minY: 0,
      maxY: 1,
      mode: m,
    };
  }

  const vals = validSeries.map((sr) => {
    const out = new Float64Array(N);
    const src = Array.isArray(sr.values) ? sr.values : [];
    for (let t = 0; t < N; t += 1) {
      out[t] = safeNonNegNum(src[t]);
    }
    return out;
  });

  const totals = new Float64Array(N);
  for (let t = 0; t < N; t += 1) {
    let sum = 0;
    for (let s = 0; s < S; s += 1) {
      sum += vals[s][t];
    }
    totals[t] = sum;
  }

  const y0 = Array.from({ length: S }, () => new Float64Array(N));
  const y1 = Array.from({ length: S }, () => new Float64Array(N));

  if (m === "normalized") {
    for (let t = 0; t < N; t += 1) {
      const tot = totals[t] || 1;
      let acc = 0;
      for (let s = 0; s < S; s += 1) {
        y0[s][t] = acc;
        acc += vals[s][t] / tot;
        y1[s][t] = acc;
      }
    }
    return { S, N, y0, y1, totals, minY: 0, maxY: 1, mode: m };
  }

  const g0 = new Float64Array(N);
  if (m === "wiggle") {
    // Byron-Wattenberg (2008) minimum-wiggle streamgraph baseline (d3.stackOffsetWiggle).
    g0[0] = -totals[0] * 0.5;
    for (let t = 1; t < N; t += 1) {
      const tot = totals[t];
      if (tot <= 0) {
        g0[t] = g0[t - 1];
        continue;
      }
      let weightedSlope = 0;
      let cumDf = 0;
      for (let s = 0; s < S; s += 1) {
        const df = vals[s][t] - vals[s][t - 1];
        weightedSlope += (cumDf + 0.5 * df) * vals[s][t];
        cumDf += df;
      }
      g0[t] = g0[t - 1] - weightedSlope / tot;
    }
  } else if (m === "silhouette") {
    for (let t = 0; t < N; t += 1) {
      g0[t] = -totals[t] * 0.5;
    }
  }

  let minY = Number.POSITIVE_INFINITY;
  let maxY = Number.NEGATIVE_INFINITY;
  for (let t = 0; t < N; t += 1) {
    let acc = g0[t];
    if (acc < minY) {
      minY = acc;
    }
    for (let s = 0; s < S; s += 1) {
      y0[s][t] = acc;
      acc += vals[s][t];
      y1[s][t] = acc;
    }
    if (acc > maxY) {
      maxY = acc;
    }
  }

  if (!Number.isFinite(minY) || !Number.isFinite(maxY) || maxY <= minY) {
    minY = 0;
    maxY = 1;
  }
  return { S, N, y0, y1, totals, minY, maxY, mode: m };
}

/**
 * Deterministic PR cap selection: keep highest-impact PRs while always retaining active
 * and pinned PR IDs, then sort the result ascending by `merge_t`.
 *
 * @param {ReadonlyArray<PullRequestRecord>} prs
 * @param {number | null | undefined} maxVisible
 * @param {ReadonlyArray<string> | ReadonlySet<string> | string | null} [keepIds]
 * @returns {PullRequestRecord[]}
 */
export function selectVisiblePullRequests(prs, maxVisible, keepIds = null) {
  if (!Array.isArray(prs) || prs.length === 0) {
    return [];
  }
  /** @type {PullRequestRecord[]} */
  const valid = [];
  for (const pr of prs) {
    if (!pr || typeof pr !== "object") {
      continue;
    }
    if (!Number.isFinite(Number(prMergePos(pr)))) {
      continue;
    }
    valid.push(pr);
  }
  if (valid.length === 0) {
    return [];
  }

  /** @param {PullRequestRecord} a @param {PullRequestRecord} b */
  const byTime = (a, b) => {
    const dt = clamp01(Number(prMergePos(a))) - clamp01(Number(prMergePos(b)));
    if (Math.abs(dt) > 1e-9) {
      return dt;
    }
    return String(a.id || "").localeCompare(String(b.id || ""));
  };

  const rawCap = maxVisible === null || maxVisible === undefined ? 0 : Number(maxVisible);
  const cap = Number.isFinite(rawCap) && rawCap > 0 ? Math.max(1, Math.floor(rawCap)) : 0;
  if (cap === 0 || valid.length <= cap) {
    return valid.slice().sort(byTime);
  }

  /** @type {Map<string, number>} */
  const keepRank = new Map();
  if (typeof keepIds === "string" && keepIds) {
    keepRank.set(keepIds, 1);
  } else if (keepIds instanceof Set) {
    let r = 1;
    for (const k of keepIds) {
      if (k) {
        keepRank.set(String(k), r);
        r += 1;
      }
    }
  } else if (Array.isArray(keepIds)) {
    let r = 1;
    for (const k of keepIds) {
      if (k && !keepRank.has(String(k))) {
        keepRank.set(String(k), r);
        r += 1;
      }
    }
  }

  const ranked = valid.slice().sort((a, b) => {
    const ka = keepRank.get(String(a.id || "")) ?? 0;
    const kb = keepRank.get(String(b.id || "")) ?? 0;
    if (ka !== kb) {
      if (ka > 0 && kb > 0) {
        return ka - kb;
      }
      return ka > 0 ? -1 : 1;
    }
    const df = prImpactFiles(b) - prImpactFiles(a);
    if (df !== 0) {
      return df;
    }
    const dc = prImpactChurn(b) - prImpactChurn(a);
    if (dc !== 0) {
      return dc;
    }
    const dt = clamp01(Number(prMergePos(b))) - clamp01(Number(prMergePos(a)));
    if (Math.abs(dt) > 1e-9) {
      return dt;
    }
    return String(a.id || "").localeCompare(String(b.id || ""));
  });

  return ranked.slice(0, cap).sort(byTime);
}

/**
 * Smooth C1 midpoint cubic Bezier curve between equally spaced X samples.
 * @param {CanvasRenderingContext2D} ctx
 * @param {Float64Array} xs
 * @param {Float64Array} ys
 * @param {boolean} reverse
 */
function traceSmoothCurve(ctx, xs, ys, reverse) {
  const n = xs.length;
  if (n === 0) {
    return;
  }
  if (n === 1) {
    ctx.lineTo(xs[0], ys[0]);
    return;
  }
  if (!reverse) {
    ctx.moveTo(xs[0], ys[0]);
    for (let i = 0; i < n - 1; i += 1) {
      const x0 = xs[i];
      const x1 = xs[i + 1];
      const xm = (x0 + x1) * 0.5;
      ctx.bezierCurveTo(xm, ys[i], xm, ys[i + 1], x1, ys[i + 1]);
    }
  } else {
    ctx.lineTo(xs[n - 1], ys[n - 1]);
    for (let i = n - 1; i > 0; i -= 1) {
      const x1 = xs[i];
      const x0 = xs[i - 1];
      const xm = (x0 + x1) * 0.5;
      ctx.bezierCurveTo(xm, ys[i], xm, ys[i - 1], x0, ys[i - 1]);
    }
  }
}

/**
 * Render an interactive CodeRiver with composable analytical overlays and return a
 * deterministic 5-tier hit tester.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {{ x: number, y: number, w: number, h: number }} rect
 * @param {{
 *   labels: ReadonlyArray<string>,
 *   series: ReadonlyArray<RiverSeriesInput>,
 *   mode?: "silhouette" | "wiggle" | "stacked" | "normalized",
 *   unit?: string,
 *   labelValueMode?: "last" | "sum",
 *   pal: VizThemePalette,
 *   soloId?: string | null,
 *   hoverBucket?: number | null,
 *   hoverSeries?: number | null,
 *   playheadT?: number | null,
 *   padL?: number,
 *   padR?: number,
 *   padT?: number,
 *   padB?: number,
 *   enclosingId?: string,
 *   formatInteger?: (n: number) => string,
 *   shortCommit?: (commit: string) => string,
 *   overlays?: {
 *     prBars?: { values: ReadonlyArray<number>, label?: string, unit?: string, color?: string } | null,
 *     milestones?: ReadonlyArray<{ idx: number, label: string, kind?: string, color?: string }> | null,
 *     shockwaves?: ReadonlyArray<{ idx: number, files: number, title: string, month?: string }> | null,
 *     currents?: ReadonlyArray<{ fromIdx: number, toIdx: number, weight: number }> | null,
 *     pullRequests?: {
 *       prs: ReadonlyArray<PullRequestRecord>,
 *       paths?: ReadonlyArray<string>,
 *       fileSeriesIds?: ReadonlyArray<string> | null,
 *       fileModT?: ReadonlyArray<ReadonlyArray<number>>,
 *       maxVisible?: number | null,
 *       activePrId?: string | null,
 *       pinnedPrId?: string | null,
 *       activeFilePath?: string | null,
 *       color?: string,
 *     } | null,
 *   } | null,
 * }} config
 */
export function renderRiver(ctx, rect, config) {
  const pal = config.pal;
  const isDark = Boolean(pal.isDark);
  const fontSans = pal.fontSans;
  const fontMono = pal.fontMono;
  const wtBold = pal.weightBold;
  const wtMonoBold = pal.weightMonoBold;
  const textCol = pal.text;
  const textMuted = pal.textMuted;
  const borderSub = pal.borderSubtle;
  const surfaceCol = pal.surface;
  const accentCol = pal.accent;
  const dangerCol = pal.statusError;

  const series = Array.isArray(config.series) ? config.series : [];
  const labels = Array.isArray(config.labels) ? config.labels : [];
  const mode = normalizeRiverMode(config.mode);
  const unit = config.unit ?? "";
  const fmtInt =
    typeof config.formatInteger === "function"
      ? config.formatInteger
      : (/** @type {number} */ n) =>
          String(Math.round(Number.isFinite(n) ? n : 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const fmtShortCommit =
    typeof config.shortCommit === "function"
      ? config.shortCommit
      : (/** @type {string} */ commit) => String(commit ?? "");
  const ov = config.overlays ?? {};

  const layout = computeRiverLayout(series, mode);
  const { S, N, y0, y1, totals, minY, maxY } = layout;

  const hasPrBars = Boolean(
    ov.prBars && Array.isArray(ov.prBars.values) && ov.prBars.values.length === N,
  );
  const hasMilestones = Boolean(ov.milestones && ov.milestones.length > 0);
  const prOv = ov.pullRequests ?? null;
  const rawPrs = prOv && Array.isArray(prOv.prs) ? prOv.prs : [];
  const prActiveId = prOv?.activePrId ? String(prOv.activePrId) : null;
  const prPinnedId = prOv?.pinnedPrId ? String(prOv.pinnedPrId) : null;
  const prActiveFilePath = prOv?.activeFilePath ? String(prOv.activeFilePath) : null;
  /** @type {string[]} */
  const keepPrIds = [];
  if (prActiveId) {
    keepPrIds.push(prActiveId);
  }
  if (prPinnedId && prPinnedId !== prActiveId) {
    keepPrIds.push(prPinnedId);
  }
  const visiblePrs = prOv ? selectVisiblePullRequests(rawPrs, prOv.maxVisible, keepPrIds) : [];
  const hasPullRequests = visiblePrs.length > 0;

  const rectX = Number.isFinite(rect.x) ? rect.x : 0;
  const rectY = Number.isFinite(rect.y) ? rect.y : 0;
  const rectW = Number.isFinite(rect.w) ? Math.max(0, rect.w) : 0;
  const rectH = Number.isFinite(rect.h) ? Math.max(0, rect.h) : 0;

  const rawPadL = config.padL ?? 16;
  const rawPadR = config.padR ?? 16;
  const rawPadT = config.padT ?? (hasMilestones ? 38 : 24);
  const rawPrBandH = hasPrBars ? 42 : 0;
  const rawPadB = (config.padB ?? 24) + rawPrBandH;

  const padL = Math.min(rawPadL, rectW * 0.25);
  const padR = Math.min(rawPadR, rectW * 0.25);
  const padT = Math.min(rawPadT, rectH * 0.35);
  const padB = Math.min(rawPadB, rectH * 0.45);
  const prBandH = hasPrBars ? Math.min(rawPrBandH, Math.max(0, padB - 6)) : 0;

  const rx = rectX + padL;
  const rw = Math.max(1, rectW - padL - padR);
  const availPlotH = Math.max(1, rectH - padT - padB);
  const prRailH = hasPullRequests ? Math.min(18, Math.max(0, Math.floor(availPlotH * 0.25))) : 0;
  const prRailTop = rectY + padT;
  const prRailBot = prRailTop + prRailH;
  const prRailMidY = prRailTop + prRailH * 0.5;
  const ry = prRailBot;
  const rh = Math.max(1, rectH - padT - prRailH - padB);

  if (S === 0 || N === 0 || rectW <= 2 || rectH <= 2) {
    return {
      layout,
      plotRect: { x: rx, y: prRailTop, w: rw, h: prRailH + rh },
      prRailRect: hasPullRequests ? { x: rx, y: prRailTop, w: rw, h: prRailH } : null,
      visiblePrCount: visiblePrs.length,
      visiblePrIds: visiblePrs.map((p, i) => String(p.id || `pr-${i}`)),
      hitTest: () => null,
    };
  }

  const xs = new Float64Array(N);
  for (let t = 0; t < N; t += 1) {
    xs[t] = N === 1 ? rx + rw * 0.5 : rx + (t / (N - 1)) * rw;
  }

  const yRange = Math.max(1e-9, maxY - minY);
  /** @param {number} v */
  const mapY = (v) => ry + rh - ((v - minY) / yRange) * rh;

  ctx.save();
  ctx.fillStyle = surfaceCol;
  ctx.fillRect(rectX, rectY, rectW, rectH);

  // 1. Subtle architectural gridlines & collision-free X ticks
  ctx.strokeStyle = borderSub;
  ctx.lineWidth = 0.7;
  const tickStride = Math.max(1, Math.ceil(N / Math.max(4, Math.floor(rw / 86))));
  ctx.font = `${wtMonoBold} 9.5px ${fontMono}`;
  ctx.fillStyle = textMuted;
  ctx.textBaseline = "top";
  const tickY = ry + rh + prBandH + 6;
  const hasFinalTick = N > 1 && Boolean(labels[N - 1]);
  const finalLabel = hasFinalTick ? String(labels[N - 1]) : "";
  const finalW = hasFinalTick ? ctx.measureText(finalLabel).width : 0;
  const finalLeftX = hasFinalTick ? xs[N - 1] - finalW : Number.POSITIVE_INFINITY;
  let lastLabelRightX = Number.NEGATIVE_INFINITY;
  let drewFinalTick = false;

  /** @param {number} tx @param {number} w @param {CanvasTextAlign} align */
  const tickBounds = (tx, w, align) => {
    if (align === "left") {
      return { left: tx, right: tx + w };
    }
    if (align === "right") {
      return { left: tx - w, right: tx };
    }
    return { left: tx - w * 0.5, right: tx + w * 0.5 };
  };

  for (let t = 0; t < N; t += tickStride) {
    const tx = xs[t];
    ctx.beginPath();
    ctx.moveTo(tx, prRailTop);
    ctx.lineTo(tx, ry + rh + (hasPrBars ? prBandH : 0));
    ctx.stroke();
    if (labels[t]) {
      const lbl = String(labels[t]);
      const isLast = N > 1 && t === N - 1;
      /** @type {CanvasTextAlign} */
      const align = isLast ? "right" : N > 1 && t === 0 ? "left" : "center";
      const w = ctx.measureText(lbl).width;
      const bounds = tickBounds(tx, w, align);
      const collidesPrev = bounds.left < lastLabelRightX + 10;
      const collidesFinal = !isLast && t > 0 && hasFinalTick && bounds.right > finalLeftX - 12;
      if (!collidesPrev && !collidesFinal) {
        ctx.textAlign = align;
        ctx.fillText(lbl, tx, tickY);
        lastLabelRightX = bounds.right;
        if (isLast) {
          drewFinalTick = true;
        }
      }
    }
  }
  if (hasFinalTick && !drewFinalTick && finalLeftX >= lastLabelRightX + 10) {
    ctx.textAlign = "right";
    ctx.fillText(finalLabel, xs[N - 1], tickY);
  }

  // 2. Smooth ThemeRiver / Streamgraph ribbons
  const soloId = config.soloId || null;
  const hovS = config.hoverSeries ?? null;
  /** @type {Float64Array[]} */
  const screenY0 = [];
  /** @type {Float64Array[]} */
  const screenY1 = [];

  for (let s = 0; s < S; s += 1) {
    const sr = series[s];
    const topYs = new Float64Array(N);
    const botYs = new Float64Array(N);
    for (let t = 0; t < N; t += 1) {
      topYs[t] = mapY(y1[s][t]);
      botYs[t] = mapY(y0[s][t]);
    }
    screenY0.push(botYs);
    screenY1.push(topYs);

    const isSolo = soloId !== null && sr.id === soloId;
    const isDim = (soloId !== null && !isSolo) || (soloId === null && hovS !== null && hovS !== s);
    const rawCol = isDark && sr.dark ? sr.dark : sr.color;
    const col = safeCssColor(rawCol, accentCol);
    const activeCol = (isSolo || hovS === s) && parseHex(col) ? hoverColor(col, isDark) : col;

    ctx.beginPath();
    traceSmoothCurve(ctx, xs, topYs, false);
    traceSmoothCurve(ctx, xs, botYs, true);
    ctx.closePath();

    ctx.fillStyle = hexWithAlpha(
      activeCol,
      isDim ? (isDark ? 0.16 : 0.15) : isSolo || hovS === s ? 0.94 : 0.8,
    );
    ctx.fill();

    ctx.strokeStyle = isDark ? "rgba(15,23,42,0.55)" : "rgba(255,255,255,0.68)";
    ctx.lineWidth = isSolo || hovS === s ? 1.4 : 0.7;
    ctx.stroke();
  }

  // 3. In-stream proportional typography with contrast halo
  for (let s = 0; s < S; s += 1) {
    const sr = series[s];
    const topYs = screenY1[s];
    const botYs = screenY0[s];
    let bestT = -1;
    let bestH = 0;
    const marginIdx = Math.max(1, Math.floor(N * 0.08));
    for (let t = marginIdx; t < N - marginIdx; t += 1) {
      const hAt = botYs[t] - topYs[t];
      if (hAt > bestH) {
        bestH = hAt;
        bestT = t;
      }
    }
    if (bestT < 0) {
      bestT = N - 1;
      bestH = botYs[bestT] - topYs[bestT];
    }
    if (bestH >= 14) {
      const isSolo = soloId !== null && sr.id === soloId;
      const isDim =
        (soloId !== null && !isSolo) || (soloId === null && hovS !== null && hovS !== s);
      const fontPx = Math.min(12.5, Math.max(8.5, bestH * 0.38));
      ctx.font = `${wtBold} ${fontPx.toFixed(1)}px ${fontSans}`;
      const srVals = Array.isArray(sr.values) ? sr.values : [];
      let labelVal = 0;
      if (config.labelValueMode === "sum") {
        for (let t = 0; t < srVals.length; t += 1) {
          labelVal += safeNonNegNum(srVals[t]);
        }
      } else {
        labelVal = safeNonNegNum(srVals[N - 1]);
      }
      const tag = bestH >= 24 ? `${sr.label} (${fmtCompact(labelVal)})` : sr.short || sr.label;
      const minLx = rx + Math.min(42, rw * 0.5);
      const maxLx = rx + Math.max(rw * 0.5, rw - 64);
      const lx = Math.max(minLx, Math.min(maxLx, xs[bestT]));
      const ly = (topYs[bestT] + botYs[bestT]) * 0.5;
      const fittedTag = truncateLabel(ctx, tag, rw * 0.32);
      if (fittedTag) {
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.globalAlpha = isDim ? 0.3 : 0.96;
        ctx.strokeStyle = isDark ? "rgba(15,23,42,0.75)" : "rgba(255,255,255,0.82)";
        ctx.lineWidth = 2.6;
        ctx.lineJoin = "round";
        ctx.strokeText(fittedTag, lx, ly);
        ctx.fillStyle = isDark ? "#f8fafc" : "#0f172a";
        ctx.fillText(fittedTag, lx, ly);
        ctx.globalAlpha = 1;
      }
    }
  }

  // 4. Composable Overlay A: Cross-stream currents (optional)
  if (ov.currents && ov.currents.length > 0 && S >= 2) {
    const anchorT = Math.floor(N * 0.84);
    let maxW = 1;
    for (const cur of ov.currents) {
      if (Number.isFinite(cur.weight) && cur.weight > maxW) {
        maxW = cur.weight;
      }
    }
    for (const cur of ov.currents) {
      if (cur.fromIdx < 0 || cur.fromIdx >= S || cur.toIdx < 0 || cur.toIdx >= S) {
        continue;
      }
      const yA = (screenY0[cur.fromIdx][anchorT] + screenY1[cur.fromIdx][anchorT]) * 0.5;
      const yB = (screenY0[cur.toIdx][anchorT] + screenY1[cur.toIdx][anchorT]) * 0.5;
      const xA = xs[anchorT];
      const pull = Math.min(72, 18 + Math.abs(yB - yA) * 0.35);
      const sr = series[cur.fromIdx];
      const col = safeCssColor(isDark && sr.dark ? sr.dark : sr.color, accentCol);
      ctx.beginPath();
      ctx.moveTo(xA, yA);
      ctx.quadraticCurveTo(xA + pull, (yA + yB) * 0.5, xA, yB);
      ctx.strokeStyle = hexWithAlpha(col, 0.42);
      ctx.lineWidth = Math.max(1, (Math.max(1, cur.weight) / maxW) * 4.5);
      ctx.stroke();
    }
  }

  // 5. Composable Overlay B: Commit/PR velocity histogram band
  if (hasPrBars && ov.prBars && prBandH > 10) {
    const prY0 = ry + rh + 6;
    const prH = Math.max(2, prBandH - 10);
    const prVals = ov.prBars.values;
    let maxPr = 1;
    for (let t = 0; t < N; t += 1) {
      const v = Number(prVals[t]);
      if (Number.isFinite(v) && v > maxPr) {
        maxPr = v;
      }
    }
    const barW = Math.max(2, (rw / Math.max(1, N)) * 0.72);
    const prCol = safeCssColor(ov.prBars.color ?? accentCol, accentCol);

    ctx.strokeStyle = borderSub;
    ctx.lineWidth = 0.8;
    ctx.beginPath();
    ctx.moveTo(rx, prY0 + prH);
    ctx.lineTo(rx + rw, prY0 + prH);
    ctx.stroke();

    for (let t = 0; t < N; t += 1) {
      const safePv = safeNonNegNum(prVals[t]);
      const bh = Math.max(1, (safePv / maxPr) * prH);
      const isHovT = config.hoverBucket === t;
      ctx.fillStyle = hexWithAlpha(prCol, isHovT ? 0.95 : 0.42);
      ctx.fillRect(xs[t] - barW * 0.5, prY0 + prH - bh, barW, bh);
    }

    ctx.fillStyle = textMuted;
    ctx.font = `${wtMonoBold} 8.5px ${fontMono}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    const barLabel = (ov.prBars.label?.trim() || "COMMITS / BUCKET").toUpperCase();
    const peakSuffix = ov.prBars.unit ?? "";
    ctx.fillText(`${barLabel} · PEAK ${fmtInt(maxPr)}${peakSuffix}`, rx + 2, prY0 + 1);
  }

  // 6. Composable Overlay C: Refactoring shockwave beacons
  /** @type {Array<{ x: number, y: number, sw: { idx: number, files: number, title: string, month?: string } }>} */
  const shockHits = [];
  if (ov.shockwaves && ov.shockwaves.length > 0) {
    for (const sw of ov.shockwaves) {
      if (sw.idx < 0 || sw.idx >= N) {
        continue;
      }
      const sx = xs[sw.idx];
      const sy = ry + rh - 2;
      ctx.strokeStyle = hexWithAlpha(dangerCol, isDark ? 0.5 : 0.38);
      ctx.lineWidth = 1;
      ctx.setLineDash([2, 2]);
      ctx.beginPath();
      ctx.moveTo(sx, ry + 2);
      ctx.lineTo(sx, sy);
      ctx.stroke();
      ctx.setLineDash([]);

      ctx.fillStyle = dangerCol;
      ctx.beginPath();
      ctx.moveTo(sx, sy - 5);
      ctx.lineTo(sx + 4.5, sy);
      ctx.lineTo(sx, sy + 5);
      ctx.lineTo(sx - 4.5, sy);
      ctx.closePath();
      ctx.fill();
      shockHits.push({ x: sx, y: sy, sw });
    }
  }

  // Precompute playhead pill box so top-rim milestones never collide with it
  /** @type {{ x: number, y: number, w: number, h: number, px: number, pLbl: string } | null} */
  let playheadBox = null;
  if (
    typeof config.playheadT === "number" &&
    Number.isFinite(config.playheadT) &&
    config.playheadT >= 0 &&
    config.playheadT <= 1
  ) {
    const px = rx + config.playheadT * rw;
    const pIdx = Math.min(N - 1, Math.max(0, Math.round(config.playheadT * (N - 1))));
    const pLbl = labels[pIdx] || `${Math.round(config.playheadT * 100)}%`;
    ctx.font = `${wtMonoBold} 9px ${fontMono}`;
    const pw = ctx.measureText(pLbl).width + 12;
    const pbx = Math.max(rx, Math.min(rx + rw - pw, px - pw * 0.5));
    playheadBox = { x: pbx, y: prRailTop - 16, w: pw, h: 14, px, pLbl };
  }

  // 7. Composable Overlay D: Deconflicted milestone flags along top rim
  if (hasMilestones && ov.milestones) {
    /** @type {Array<{ x: number, y: number, w: number }>} */
    const placedFlags = playheadBox
      ? [{ x: playheadBox.x, y: playheadBox.y, w: playheadBox.w }]
      : [];
    ctx.font = `${wtMonoBold} 8.5px ${fontMono}`;
    for (const ms of ov.milestones) {
      if (ms.idx < 0 || ms.idx >= N) {
        continue;
      }
      const mx = xs[ms.idx];
      const flagCol = ms.color
        ? safeCssColor(ms.color, accentCol)
        : ms.kind === "peak"
          ? dangerCol
          : accentCol;
      ctx.strokeStyle = hexWithAlpha(flagCol, 0.52);
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(mx, prRailTop - 4);
      ctx.lineTo(mx, ry + rh);
      ctx.stroke();
      ctx.setLineDash([]);

      const lbl = truncateLabel(ctx, ms.label, 190);
      const fw = ctx.measureText(lbl).width + 10;
      let fx = Math.max(rx, Math.min(rx + rw - fw, mx - fw * 0.5));
      let fy = rectY + 6;
      /** @param {number} cx @param {number} cy */
      const collides = (cx, cy) =>
        placedFlags.some((p) => cx < p.x + p.w + 5 && cx + fw + 5 > p.x && Math.abs(cy - p.y) < 16);
      if (collides(fx, fy)) {
        fy = rectY + 21;
      }
      if (collides(fx, fy) && playheadBox && fx + fw + 5 > playheadBox.x) {
        fx = Math.max(rx, playheadBox.x - fw - 6);
      }
      if (!collides(fx, fy)) {
        placedFlags.push({ x: fx, y: fy, w: fw });
        ctx.fillStyle = surfaceCol;
        ctx.fillRect(fx, fy, fw, 14);
        ctx.strokeStyle = flagCol;
        ctx.lineWidth = 1;
        ctx.strokeRect(fx, fy, fw, 14);
        ctx.fillStyle = textCol;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(lbl, fx + 5, fy + 7.2);
      }
    }
  }

  // 7.5 Composable Overlay E: 3-tier scalable Pull Request Merge-Line & File-Lineage Overlay
  /** @type {Array<{ x: number, pr: PullRequestRecord, id: string, mergePos: number, filesCount: number }>} */
  const prHits = [];
  /** @type {Array<{ x: number, y: number, r: number, path: string, sIdx: number, seriesId: string | null, seriesLabel: string, color: string, prevCount: number, pr: PullRequestRecord, prId: string, mergePos: number }>} */
  const prFileHits = [];
  /** @type {{ x: number, pr: PullRequestRecord, id: string, mergePos: number, filesCount: number } | null} */
  let focusPrHit = null;
  const prCol = safeCssColor(prOv?.color ?? accentCol, accentCol);
  const prPathsArr = prOv && Array.isArray(prOv.paths) ? prOv.paths : [];
  const prSeriesIdsArr = prOv && Array.isArray(prOv.fileSeriesIds) ? prOv.fileSeriesIds : [];
  const prFileModTArr = prOv && Array.isArray(prOv.fileModT) ? prOv.fileModT : [];

  /** @param {PullRequestRecord} pr */
  function resolvePrFiles(pr) {
    /** @type {Array<{ path: string, seriesId: string | null, modT: ReadonlyArray<number> }>} */
    const out = [];
    if (Array.isArray(pr.files) && pr.files.length > 0) {
      const lim = Math.min(32, pr.files.length);
      for (let i = 0; i < lim; i += 1) {
        const item = pr.files[i];
        if (!item?.path) {
          continue;
        }
        out.push({
          path: String(item.path),
          seriesId: item.seriesId ? String(item.seriesId) : null,
          modT: Array.isArray(item.prevT) ? item.prevT : [],
        });
      }
      return out;
    }
    const fids = prFileIds(pr);
    const lim = Math.min(32, fids.length);
    for (let i = 0; i < lim; i += 1) {
      const fid = Number(fids[i]);
      if (!Number.isInteger(fid) || fid < 0 || fid >= prPathsArr.length) {
        continue;
      }
      const p = prPathsArr[fid];
      if (!p) {
        continue;
      }
      const sid =
        fid < prSeriesIdsArr.length && prSeriesIdsArr[fid] ? String(prSeriesIdsArr[fid]) : null;
      const mods =
        fid < prFileModTArr.length && Array.isArray(prFileModTArr[fid]) ? prFileModTArr[fid] : [];
      out.push({ path: String(p), seriesId: sid, modT: mods });
    }
    return out;
  }

  /** @param {number} sIdx @param {number} tNorm */
  function interpRibbonSpan(sIdx, tNorm) {
    const clampedT = clamp01(tNorm);
    const fIdx = N > 1 ? clampedT * (N - 1) : 0;
    const t0 = Math.min(N - 1, Math.max(0, Math.floor(fIdx)));
    const t1 = Math.min(N - 1, t0 + 1);
    const frac = fIdx - t0;
    if (sIdx >= 0 && sIdx < S) {
      const topY = screenY1[sIdx][t0] + (screenY1[sIdx][t1] - screenY1[sIdx][t0]) * frac;
      const botY = screenY0[sIdx][t0] + (screenY0[sIdx][t1] - screenY0[sIdx][t0]) * frac;
      return { topY: Math.min(topY, botY), botY: Math.max(topY, botY) };
    }
    let minTop = Number.POSITIVE_INFINITY;
    let maxBot = Number.NEGATIVE_INFINITY;
    for (let si = 0; si < S; si += 1) {
      const tY = screenY1[si][t0] + (screenY1[si][t1] - screenY1[si][t0]) * frac;
      const bY = screenY0[si][t0] + (screenY0[si][t1] - screenY0[si][t0]) * frac;
      if (tY < minTop) {
        minTop = tY;
      }
      if (bY > maxBot) {
        maxBot = bY;
      }
    }
    if (!Number.isFinite(minTop) || !Number.isFinite(maxBot) || maxBot <= minTop) {
      return { topY: ry + 4, botY: ry + rh - 4 };
    }
    return { topY: minTop, botY: maxBot };
  }

  if (hasPullRequests && prRailH > 0) {
    ctx.fillStyle = isDark ? "rgba(148,163,184,0.06)" : "rgba(15,23,42,0.025)";
    ctx.fillRect(rx, prRailTop, rw, prRailH);
    ctx.strokeStyle = borderSub;
    ctx.lineWidth = 0.7;
    ctx.beginPath();
    ctx.moveTo(rx, prRailTop);
    ctx.lineTo(rx + rw, prRailTop);
    ctx.moveTo(rx, prRailBot);
    ctx.lineTo(rx + rw, prRailBot);
    ctx.stroke();

    const prCount = visiblePrs.length;
    /** @type {PullRequestRecord | null} */
    let activePr = null;
    /** @type {PullRequestRecord | null} */
    let pinnedPr = null;

    for (let i = 0; i < prCount; i += 1) {
      const pr = visiblePrs[i];
      const prId = String(pr.id || `pr-${i}`);
      const mt = clamp01(Number(prMergePos(pr)));
      const px = rx + mt * rw;
      const fCnt = prImpactFiles(pr);
      const entry = { x: px, pr, id: prId, mergePos: mt, filesCount: fCnt };
      prHits.push(entry);
      if (prActiveId && prId === prActiveId) {
        activePr = pr;
      }
      if (prPinnedId && prId === prPinnedId) {
        pinnedPr = pr;
      }
    }
    const focusPr = activePr || pinnedPr;
    const focusPrId = focusPr ? String(focusPr.id || "") : null;
    if (focusPrId) {
      focusPrHit = prHits.find((p) => p.id === focusPrId) ?? null;
    }

    // 3 density tiers: <=40 diamonds + #NNN, <=200 ticks, >200 5-strata batched barcode
    if (prCount <= 40) {
      let lastPrLblRight = rx - 20;
      ctx.font = `${wtMonoBold} 8px ${fontMono}`;
      for (const ph of prHits) {
        const alpha = 0.22 + 0.1 * Math.min(1, Math.log1p(ph.filesCount) / 5.0);
        ctx.strokeStyle = hexWithAlpha(prCol, alpha);
        ctx.lineWidth = 1.0;
        ctx.beginPath();
        ctx.moveTo(ph.x, prRailMidY + 3);
        ctx.lineTo(ph.x, ry + rh);
        ctx.stroke();

        const r = 3.0;
        ctx.fillStyle = hexWithAlpha(prCol, 0.78);
        ctx.beginPath();
        ctx.moveTo(ph.x, prRailMidY - r);
        ctx.lineTo(ph.x + r, prRailMidY);
        ctx.lineTo(ph.x, prRailMidY + r);
        ctx.lineTo(ph.x - r, prRailMidY);
        ctx.closePath();
        ctx.fill();
        ctx.strokeStyle = surfaceCol;
        ctx.lineWidth = 0.8;
        ctx.stroke();

        if (ph.pr.num !== null && ph.pr.num !== undefined && ph.id !== focusPrId) {
          const tag = `#${ph.pr.num}`;
          const tw = ctx.measureText(tag).width;
          const lx = ph.x + 5;
          if (lx > lastPrLblRight + 8 && lx + tw < rx + rw - 2) {
            ctx.fillStyle = textMuted;
            ctx.textAlign = "left";
            ctx.textBaseline = "middle";
            ctx.fillText(tag, lx, prRailMidY + 0.5);
            lastPrLblRight = lx + tw;
          }
        }
      }
    } else if (prCount <= 200) {
      for (const ph of prHits) {
        const alpha = 0.12 + 0.1 * Math.min(1, Math.log1p(ph.filesCount) / 5.0);
        ctx.strokeStyle = hexWithAlpha(prCol, alpha);
        ctx.lineWidth = 0.8;
        ctx.beginPath();
        ctx.moveTo(ph.x, prRailBot);
        ctx.lineTo(ph.x, ry + rh);
        ctx.stroke();

        ctx.strokeStyle = hexWithAlpha(prCol, Math.min(0.68, alpha * 2.6));
        ctx.lineWidth = 1.0;
        ctx.beginPath();
        ctx.moveTo(ph.x, prRailTop + 4);
        ctx.lineTo(ph.x, prRailBot - 3);
        ctx.stroke();

        ctx.fillStyle = hexWithAlpha(prCol, Math.min(0.75, alpha * 2.8));
        ctx.beginPath();
        ctx.arc(ph.x, prRailTop + 4.5, 1.5, 0, Math.PI * 2);
        ctx.fill();
      }
    } else {
      const STRATA = 5;
      const strataAlphas = [0.055, 0.08, 0.11, 0.14, 0.17];
      /** @type {number[][]} */
      const strataXs = Array.from({ length: STRATA }, () => []);
      for (const ph of prHits) {
        const rawA = 0.05 + 0.12 * Math.min(1, Math.log1p(ph.filesCount) / 5.5);
        const bIdx = Math.min(
          STRATA - 1,
          Math.max(0, Math.floor(((rawA - 0.05) / 0.1201) * STRATA)),
        );
        strataXs[bIdx].push(ph.x);
      }
      for (let bi = 0; bi < STRATA; bi += 1) {
        const list = strataXs[bi];
        if (!list.length) {
          continue;
        }
        const a = strataAlphas[bi];
        ctx.strokeStyle = hexWithAlpha(prCol, a);
        ctx.lineWidth = 0.65;
        ctx.beginPath();
        for (const x of list) {
          ctx.moveTo(x, prRailBot);
          ctx.lineTo(x, ry + rh);
        }
        ctx.stroke();

        ctx.strokeStyle = hexWithAlpha(prCol, Math.min(0.58, a * 2.8));
        ctx.lineWidth = 0.75;
        ctx.beginPath();
        for (const x of list) {
          ctx.moveTo(x, prRailTop + 4);
          ctx.lineTo(x, prRailBot - 3);
        }
        ctx.stroke();
      }
    }

    if (pinnedPr && activePr && pinnedPr !== activePr) {
      const pinX = rx + clamp01(Number(prMergePos(pinnedPr))) * rw;
      ctx.strokeStyle = hexWithAlpha(prCol, 0.55);
      ctx.lineWidth = 1.2;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(pinX, prRailMidY);
      ctx.lineTo(pinX, ry + rh);
      ctx.stroke();
      ctx.setLineDash([]);

      ctx.fillStyle = surfaceCol;
      ctx.strokeStyle = prCol;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(pinX, prRailMidY - 4);
      ctx.lineTo(pinX + 4, prRailMidY);
      ctx.lineTo(pinX, prRailMidY + 4);
      ctx.lineTo(pinX - 4, prRailMidY);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    if (focusPr && focusPrId) {
      const mergePos = clamp01(Number(prMergePos(focusPr)));
      const mergeX = rx + mergePos * rw;

      ctx.strokeStyle = prCol;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(mergeX, prRailMidY);
      ctx.lineTo(mergeX, ry + rh);
      ctx.stroke();

      const rawCommitPos = prCommitPositions(focusPr);
      /** @type {number[]} */
      const commitPositions = [];
      for (const ctRaw of rawCommitPos) {
        const ct = Number(ctRaw);
        if (Number.isFinite(ct)) {
          commitPositions.push(clamp01(ct));
        }
      }
      if (!commitPositions.length) {
        commitPositions.push(mergePos);
      }
      commitPositions.sort((a, b) => a - b);
      const minCx = rx + Math.min(mergePos, commitPositions[0]) * rw;
      if (mergeX - minCx > 1) {
        ctx.strokeStyle = prCol;
        ctx.lineWidth = 2.0;
        ctx.beginPath();
        ctx.moveTo(minCx, prRailMidY);
        ctx.lineTo(mergeX, prRailMidY);
        ctx.stroke();
      }
      for (const ct of commitPositions) {
        const cx = rx + ct * rw;
        ctx.fillStyle = surfaceCol;
        ctx.strokeStyle = prCol;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(cx, prRailMidY, 2.6, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }

      const dr = 4.6;
      ctx.fillStyle = prCol;
      ctx.strokeStyle = surfaceCol;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(mergeX, prRailMidY - dr);
      ctx.lineTo(mergeX + dr, prRailMidY);
      ctx.lineTo(mergeX, prRailMidY + dr);
      ctx.lineTo(mergeX - dr, prRailMidY);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      /** @type {Map<string, number>} */
      const seriesIdxById = new Map();
      for (let si = 0; si < S; si += 1) {
        seriesIdxById.set(String(series[si].id), si);
      }
      const resolvedFiles = resolvePrFiles(focusPr);
      /** @type {Map<number, Array<{ path: string, seriesId: string | null, modT: ReadonlyArray<number> }>>} */
      const bySeries = new Map();
      for (const rf of resolvedFiles) {
        const sIdx =
          rf.seriesId !== null && seriesIdxById.has(rf.seriesId)
            ? (seriesIdxById.get(rf.seriesId) ?? -1)
            : -1;
        const bucket = bySeries.get(sIdx);
        if (bucket) {
          bucket.push(rf);
        } else {
          bySeries.set(sIdx, [rf]);
        }
      }

      /** @type {Array<{ x: number, y: number, u: number, sIdx: number, seriesId: string | null, seriesLabel: string, color: string, path: string, prevTs: number[] }>} */
      const placedFileDots = [];
      for (const [sIdx, group] of bySeries.entries()) {
        const spanAtMerge = interpRibbonSpan(sIdx, mergePos);
        const spanH = Math.max(0, spanAtMerge.botY - spanAtMerge.topY);
        const k = group.length;
        const sr = sIdx >= 0 && sIdx < S ? series[sIdx] : null;
        const dotCol = safeCssColor(sr ? (isDark && sr.dark ? sr.dark : sr.color) : prCol, prCol);
        const srLabel = sr ? sr.label || sr.id : "Unmapped";
        const midY = (spanAtMerge.topY + spanAtMerge.botY) * 0.5;
        const minPlotY = ry + 4;
        const maxPlotY = ry + rh - 4;

        for (let j = 0; j < k; j += 1) {
          const rf = group[j];
          const u = k === 1 ? 0.5 : (j + 1) / (k + 1);
          let dotY = midY;
          if (k === 1) {
            dotY = Math.max(minPlotY, Math.min(maxPlotY, midY));
          } else if (spanH >= k * 4.5) {
            const padY = Math.min(4, spanH * 0.14);
            const usable = Math.max(1, spanH - padY * 2);
            dotY = spanAtMerge.topY + padY + (j / (k - 1)) * usable;
          } else {
            const step = Math.min(6, Math.max(3.2, spanH / Math.max(1, k)));
            dotY = Math.max(minPlotY, Math.min(maxPlotY, midY + (j - (k - 1) * 0.5) * step));
          }

          /** @type {number[]} */
          const prevSet = [];
          for (const rawPt of rf.modT) {
            const pt = Number(rawPt);
            if (Number.isFinite(pt) && pt >= 0 && pt < mergePos - 1e-4) {
              prevSet.push(clamp01(pt));
            }
          }
          prevSet.sort((a, b) => a - b);
          const prevTs = prevSet.length > 16 ? prevSet.slice(prevSet.length - 16) : prevSet;
          placedFileDots.push({
            x: mergeX,
            y: dotY,
            u,
            sIdx,
            seriesId: sr ? sr.id : rf.seriesId,
            seriesLabel: srLabel,
            color: dotCol,
            path: rf.path,
            prevTs,
          });
        }
      }

      // Backward curved lineage arcs + past modification dots
      for (const item of placedFileDots) {
        const isFileHov = prActiveFilePath !== null && item.path === prActiveFilePath;
        const isFileDim = prActiveFilePath !== null && !isFileHov;
        const arcAlpha = isFileHov ? 0.85 : isFileDim ? 0.08 : 0.28;
        const arcLw = isFileHov ? 1.8 : isFileDim ? 0.75 : 1.05;
        const pastR = isFileHov ? 3.1 : 2.4;
        const pastAlpha = isFileHov ? 0.96 : isFileDim ? 0.16 : 0.78;

        for (const pt of item.prevTs) {
          const prevX = rx + pt * rw;
          const prevSpan = interpRibbonSpan(item.sIdx, pt);
          const prevH = Math.max(0, prevSpan.botY - prevSpan.topY);
          const prevY = Math.max(ry + 3, Math.min(ry + rh - 3, prevSpan.topY + item.u * prevH));
          const dx = mergeX - prevX;
          const arch = Math.min(24, Math.max(5, dx * 0.1));
          const cx1 = prevX + dx * 0.35;
          const cy1 = Math.max(
            ry + 2,
            Math.min(ry + rh - 2, prevY + (item.y - prevY) * 0.25 - arch),
          );
          const cx2 = prevX + dx * 0.72;
          const cy2 = Math.max(
            ry + 2,
            Math.min(ry + rh - 2, prevY + (item.y - prevY) * 0.75 - arch),
          );

          ctx.strokeStyle = hexWithAlpha(item.color, arcAlpha);
          ctx.lineWidth = arcLw;
          ctx.beginPath();
          ctx.moveTo(prevX, prevY);
          ctx.bezierCurveTo(cx1, cy1, cx2, cy2, mergeX, item.y);
          ctx.stroke();

          ctx.fillStyle = hexWithAlpha(item.color, pastAlpha);
          ctx.strokeStyle = hexWithAlpha(surfaceCol, isFileDim ? 0.3 : 0.92);
          ctx.lineWidth = 1.0;
          ctx.beginPath();
          ctx.arc(prevX, prevY, pastR, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        }
      }

      // Modified-file dots along merge line
      for (const item of placedFileDots) {
        const isFileHov = prActiveFilePath !== null && item.path === prActiveFilePath;
        const isFileDim = prActiveFilePath !== null && !isFileHov;
        const dotR = isFileHov ? 4.8 : 3.6;

        ctx.fillStyle = hexWithAlpha(item.color, isFileDim ? 0.45 : 0.96);
        ctx.strokeStyle = surfaceCol;
        ctx.lineWidth = isFileHov ? 2.0 : 1.5;
        ctx.beginPath();
        ctx.arc(item.x, item.y, dotR, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();

        if (isFileHov) {
          ctx.strokeStyle = textCol;
          ctx.lineWidth = 1.1;
          ctx.beginPath();
          ctx.arc(item.x, item.y, dotR + 1.6, 0, Math.PI * 2);
          ctx.stroke();
        }

        prFileHits.push({
          x: item.x,
          y: item.y,
          r: dotR,
          path: item.path,
          sIdx: item.sIdx,
          seriesId: item.seriesId,
          seriesLabel: item.seriesLabel,
          color: item.color,
          prevCount: item.prevTs.length,
          pr: focusPr,
          prId: focusPrId,
          mergePos,
        });
      }

      // Deconflicted active PR header pill
      const fCnt = prImpactFiles(focusPr);
      const cCnt = prCommitCount(focusPr);
      const sId = prShortId(focusPr, fmtShortCommit);
      const prTag =
        focusPr.num !== null && focusPr.num !== undefined
          ? `PR #${focusPr.num}`
          : sId
            ? `Merge ${sId}`
            : "PR";
      const pillText = `${prTag} · ${fCnt}f · ${cCnt} ${cCnt === 1 ? "commit" : "commits"}`;
      ctx.font = `${wtMonoBold} 8.5px ${fontMono}`;
      const fittedPill = truncateLabel(ctx, pillText, Math.min(240, rw - 8));
      if (fittedPill) {
        const pillW = ctx.measureText(fittedPill).width + 12;
        const pillH = 14;
        let pillX = Math.max(rx, Math.min(rx + rw - pillW, mergeX - pillW * 0.5));
        const pillY = prRailTop >= rectY + 18 ? prRailTop - 16 : prRailBot + 3;
        if (
          playheadBox &&
          Math.abs(pillY - playheadBox.y) < 15 &&
          pillX < playheadBox.x + playheadBox.w + 5 &&
          pillX + pillW + 5 > playheadBox.x
        ) {
          const leftCand = playheadBox.x - pillW - 6;
          const rightCand = playheadBox.x + playheadBox.w + 6;
          if (leftCand >= rx) {
            pillX = leftCand;
          } else if (rightCand + pillW <= rx + rw) {
            pillX = rightCand;
          }
        }
        ctx.fillStyle = surfaceCol;
        ctx.fillRect(pillX, pillY, pillW, pillH);
        ctx.strokeStyle = prCol;
        ctx.lineWidth = 1.2;
        ctx.strokeRect(pillX, pillY, pillW, pillH);
        ctx.fillStyle = textCol;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(fittedPill, pillX + 6, pillY + 7.2);
      }
    }
  }

  // 8. Hover hairline & interactive time playhead
  if (
    config.hoverBucket !== null &&
    config.hoverBucket !== undefined &&
    config.hoverBucket >= 0 &&
    config.hoverBucket < N
  ) {
    const hx = xs[config.hoverBucket];
    ctx.strokeStyle = hexWithAlpha(textCol, 0.45);
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(hx, ry);
    ctx.lineTo(hx, ry + rh + prBandH);
    ctx.stroke();
  }

  if (playheadBox) {
    ctx.strokeStyle = accentCol;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(playheadBox.px, prRailTop - 4);
    ctx.lineTo(playheadBox.px, ry + rh + prBandH);
    ctx.stroke();

    ctx.font = `${wtMonoBold} 9px ${fontMono}`;
    ctx.fillStyle = accentCol;
    ctx.fillRect(playheadBox.x, playheadBox.y, playheadBox.w, playheadBox.h);
    ctx.fillStyle = "#ffffff";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(playheadBox.pLbl, playheadBox.x + playheadBox.w * 0.5, playheadBox.y + 7);
  }

  ctx.restore();

  const plotRect = { x: rx, y: prRailTop, w: rw, h: prRailH + rh + prBandH };
  const prRailRect = hasPullRequests ? { x: rx, y: prRailTop, w: rw, h: prRailH } : null;
  const encId = config.enclosingId ?? "code-river";

  /** @param {{ x: number, pr: PullRequestRecord, id: string, mergePos: number, filesCount: number }} ph */
  function buildPrHit(ph) {
    const pr = ph.pr;
    const approxT = N > 1 ? Math.min(N - 1, Math.max(0, Math.round(ph.mergePos * (N - 1)))) : 0;
    const sId = prShortId(pr, fmtShortCommit);
    const prTag =
      pr.num !== null && pr.num !== undefined ? `PR #${pr.num}` : sId ? `Merge ${sId}` : "PR";
    const prTitle = String(pr.title || sId || prTag);
    const mergeDate = formatUtcDate(prMergeTs(pr)) || String(labels[approxT] ?? "");
    const cCnt = prCommitCount(pr);
    const fCnt = ph.filesCount;
    const ins = Math.round(safeNonNegNum(pr.ins));
    const dels = Math.round(safeNonNegNum(pr.del));
    const topFiles = resolvePrFiles(pr).slice(0, 5);
    const fileRows = topFiles
      .map((tf) => {
        const prevN = tf.modT.filter(
          (pt) => Number.isFinite(Number(pt)) && Number(pt) < ph.mergePos - 1e-4,
        ).length;
        return `<div class="ca-tip-row"><span>${escHtml(tf.path)}</span><strong>${prevN} prev</strong></div>`;
      })
      .join("");
    const html = [
      `<div class="ca-tip-card">`,
      `<div class="ca-tip-title">${escHtml(prTag)} · ${escHtml(prTitle)}</div>`,
      `<div class="ca-tip-meta">${mergeDate ? `${escHtml(mergeDate)} · ` : ""}${cCnt} ${cCnt === 1 ? "commit" : "commits"} · ${fCnt} ${fCnt === 1 ? "file" : "files"} · +${ins}/-${dels}</div>`,
      fileRows ? `<div class="ca-tip-rows">${fileRows}</div>` : "",
      `<div class="ca-tip-hint">Click marker to pin PR lineage</div>`,
      `</div>`,
    ].join("");
    return {
      id: `${encId}:pr:${ph.id}`,
      isPullRequest: true,
      isPrFileDot: false,
      pr,
      prId: ph.id,
      filePath: null,
      bucketIdx: approxT,
      seriesIdx: null,
      seriesId: null,
      scrubT: ph.mergePos,
      anchor: { x: ph.x - 7, y: prRailTop, w: 14, h: prRailH },
      structuredTip: {
        bucketIdx: approxT,
        label: mergeDate,
        total: totals[approxT] ?? 0,
        rows: [],
        prValue: null,
        pullRequest: {
          id: ph.id,
          num: pr.num ?? null,
          title: prTitle,
          mergeDate,
          commitCount: cCnt,
          filesCount: fCnt,
          ins,
          del: dels,
          prevCount: 0,
        },
        shockwave: null,
      },
      tipHtml: html,
    };
  }

  /** @param {(typeof prFileHits)[number]} fh */
  function buildPrFileHit(fh) {
    const pr = fh.pr;
    const approxT = N > 1 ? Math.min(N - 1, Math.max(0, Math.round(fh.mergePos * (N - 1)))) : 0;
    const sId = prShortId(pr, fmtShortCommit);
    const prTag =
      pr.num !== null && pr.num !== undefined ? `PR #${pr.num}` : sId ? `Merge ${sId}` : "PR";
    const prTitle = String(pr.title || sId || prTag);
    const mergeDate = formatUtcDate(prMergeTs(pr)) || String(labels[approxT] ?? "");
    const baseName = fh.path.split("/").pop() || fh.path;
    const html = [
      `<div class="ca-tip-card">`,
      `<div class="ca-tip-title">${escHtml(baseName)} · ${escHtml(prTag)}</div>`,
      `<div class="ca-tip-meta">${escHtml(fh.path)}</div>`,
      `<div class="ca-tip-rows">`,
      `<div class="ca-tip-row"><span>Prior edits</span><strong>${fh.prevCount}</strong></div>`,
      `<div class="ca-tip-row"><span>Stream</span><strong>${escHtml(fh.seriesLabel)}</strong></div>`,
      `</div>`,
      `<div class="ca-tip-hint">Click dot to open file</div>`,
      `</div>`,
    ].join("");
    return {
      id: `${encId}:pr-file:${fh.prId}:${fh.path}`,
      isPullRequest: true,
      isPrFileDot: true,
      pr,
      prId: fh.prId,
      filePath: fh.path,
      bucketIdx: approxT,
      seriesIdx: fh.sIdx >= 0 ? fh.sIdx : null,
      seriesId: fh.seriesId,
      scrubT: fh.mergePos,
      anchor: { x: fh.x - 7, y: fh.y - 7, w: 14, h: 14 },
      structuredTip: {
        bucketIdx: approxT,
        label: mergeDate,
        total: totals[approxT] ?? 0,
        rows: [],
        prValue: null,
        pullRequest: {
          id: fh.prId,
          num: pr.num ?? null,
          title: prTitle,
          mergeDate,
          commitCount: prCommitCount(pr),
          filesCount: prImpactFiles(pr),
          ins: Math.round(safeNonNegNum(pr.ins)),
          del: Math.round(safeNonNegNum(pr.del)),
          prevCount: fh.prevCount,
        },
        shockwave: null,
      },
      tipHtml: html,
    };
  }

  return {
    layout,
    plotRect,
    prRailRect,
    visiblePrCount: visiblePrs.length,
    visiblePrIds: prHits.map((ph) => ph.id),
    /** @param {number} mx @param {number} my */
    hitTest(mx, my) {
      if (mx < rx - 6 || mx > rx + rw + 6 || my < prRailTop - 6 || my > ry + rh + prBandH + 6) {
        return null;
      }

      // 1. Active/pinned PR file dots along vertical merge line
      if (prFileHits.length > 0) {
        let bestFh = null;
        let bestDist = 7.001;
        for (const fh of prFileHits) {
          const d = Math.hypot(mx - fh.x, my - fh.y);
          if (d < bestDist) {
            bestDist = d;
            bestFh = fh;
          }
        }
        if (bestFh) {
          return buildPrFileHit(bestFh);
        }
      }

      // 2. PR Marker Rail
      if (hasPullRequests && prRailH > 0 && my >= prRailTop - 4 && my <= prRailBot + 4) {
        let bestPh = null;
        let bestDx = 10.001;
        for (const ph of prHits) {
          const dx = Math.abs(mx - ph.x);
          if (
            dx <= 10 &&
            (!bestPh ||
              dx < bestDx - 1.5 ||
              (Math.abs(dx - bestDx) <= 1.5 && ph.filesCount > bestPh.filesCount))
          ) {
            bestPh = ph;
            bestDx = dx;
          }
        }
        if (bestPh) {
          return buildPrHit(bestPh);
        }
      }

      // 2.5 Sticky active/pinned PR merge line
      if (focusPrHit && my > prRailBot + 4 && my <= ry + rh && Math.abs(mx - focusPrHit.x) <= 6) {
        return buildPrHit(focusPrHit);
      }

      // 3. Shockwave diamond beacons
      for (const sh of shockHits) {
        if (Math.hypot(mx - sh.x, my - sh.y) <= 8) {
          const swMonth = sh.sw.month || String(labels[sh.sw.idx] ?? "");
          const html = [
            `<div class="ca-tip-card">`,
            `<div class="ca-tip-title">Large Commit · ${escHtml(swMonth)}</div>`,
            `<div class="ca-tip-meta">${fmtInt(sh.sw.files)} files touched</div>`,
            `<div class="ca-tip-body">${escHtml(sh.sw.title)}</div>`,
            `</div>`,
          ].join("");
          return {
            id: `${encId}:sw:${sh.sw.idx}`,
            isPullRequest: false,
            isPrFileDot: false,
            pr: null,
            prId: null,
            filePath: null,
            bucketIdx: sh.sw.idx,
            seriesIdx: null,
            seriesId: null,
            scrubT: N > 1 ? sh.sw.idx / (N - 1) : 1,
            anchor: { x: sh.x - 8, y: sh.y - 8, w: 16, h: 16 },
            structuredTip: {
              bucketIdx: sh.sw.idx,
              label: swMonth,
              total: totals[sh.sw.idx] ?? 0,
              rows: [],
              prValue:
                hasPrBars &&
                ov.prBars &&
                ov.prBars.values[sh.sw.idx] !== undefined &&
                ov.prBars.values[sh.sw.idx] !== null &&
                Number.isFinite(Number(ov.prBars.values[sh.sw.idx]))
                  ? Number(ov.prBars.values[sh.sw.idx])
                  : null,
              pullRequest: null,
              shockwave: {
                idx: sh.sw.idx,
                month: swMonth,
                files: sh.sw.files,
                title: sh.sw.title,
              },
            },
            tipHtml: html,
          };
        }
      }

      // 4. Sparse-mode PR vertical hairlines (<= 60 PRs)
      if (hasPullRequests && visiblePrs.length <= 60 && my > prRailBot + 4 && my <= ry + rh) {
        let bestLinePh = null;
        let bestLineDx = 3.001;
        for (const ph of prHits) {
          const dx = Math.abs(mx - ph.x);
          if (
            dx <= 3 &&
            (!bestLinePh ||
              dx < bestLineDx ||
              (dx === bestLineDx && ph.filesCount > bestLinePh.filesCount))
          ) {
            bestLinePh = ph;
            bestLineDx = dx;
          }
        }
        if (bestLinePh) {
          return buildPrHit(bestLinePh);
        }
      }

      // 5. Ribbon slice
      const frac = clamp01((mx - rx) / Math.max(1, rw));
      const t = Math.min(N - 1, Math.max(0, Math.round(frac * (N - 1))));
      /** @type {number | null} */
      let hitS = null;
      for (let s = 0; s < S; s += 1) {
        if (my >= screenY1[s][t] - 1 && my <= screenY0[s][t] + 1) {
          hitS = s;
          break;
        }
      }

      const tot = totals[t] ?? 0;
      const rankedRows = series
        .map((sr, si) => ({
          sr,
          si,
          v: safeNonNegNum(sr.values[t]),
        }))
        .filter((r) => r.v > 0)
        .sort((a, b) => b.v - a.v)
        .slice(0, 8);

      const structuredRows = rankedRows.map((r) => {
        const pctVal = tot > 0 ? (r.v / tot) * 100 : 0;
        const col = safeCssColor(isDark && r.sr.dark ? r.sr.dark : r.sr.color, accentCol);
        return {
          id: r.sr.id,
          label: r.sr.label,
          color: col,
          value: r.v,
          pct: Number(pctVal.toFixed(1)),
          isHovered: r.si === hitS,
        };
      });

      const prValNum =
        hasPrBars && ov.prBars && ov.prBars.values[t] !== undefined && ov.prBars.values[t] !== null
          ? Number.isFinite(Number(ov.prBars.values[t]))
            ? Number(ov.prBars.values[t])
            : 0
          : null;
      const prBarLabel =
        hasPrBars && ov.prBars?.label && ov.prBars.label.trim() !== ""
          ? ov.prBars.label.trim()
          : "Commits";
      const bucketLabel = String(labels[t] || `Slice ${t + 1}`);
      const rowsHtml = structuredRows
        .map((r) => {
          const cls = r.isHovered ? "ca-tip-row is-active" : "ca-tip-row";
          return `<div class="${cls}"><span class="ca-tip-swatch-label"><span class="ca-tip-swatch" style="background:${r.color}"></span>${escHtml(r.label)}</span><strong>${fmtInt(r.value)} (${r.pct.toFixed(1)}%)</strong></div>`;
        })
        .join("");
      const prLineHtml =
        prValNum !== null
          ? `<div class="ca-tip-meta">${escHtml(prBarLabel)}: <strong>${fmtInt(prValNum)}</strong></div>`
          : "";
      const html = [
        `<div class="ca-tip-card">`,
        `<div class="ca-tip-title">${escHtml(bucketLabel)}${hitS !== null ? ` · ${escHtml(series[hitS].label)}` : ""}</div>`,
        `<div class="ca-tip-meta">Total: ${fmtInt(tot)}${unit ? ` ${escHtml(unit)}` : ""}</div>`,
        rowsHtml ? `<div class="ca-tip-rows">${rowsHtml}</div>` : "",
        prLineHtml,
        `<div class="ca-tip-hint">Click stream to solo · Drag to scrub timeline</div>`,
        `</div>`,
      ].join("");

      return {
        id: `${encId}:t:${t}:s:${hitS ?? -1}`,
        isPullRequest: false,
        isPrFileDot: false,
        pr: null,
        prId: null,
        filePath: null,
        bucketIdx: t,
        seriesIdx: hitS,
        seriesId: hitS !== null ? series[hitS].id : null,
        scrubT: N > 1 ? t / (N - 1) : 1,
        anchor: { x: xs[t] - 6, y: ry, w: 12, h: rh + prBandH },
        structuredTip: {
          bucketIdx: t,
          label: bucketLabel,
          total: tot,
          rows: structuredRows,
          prValue: prValNum,
          pullRequest: null,
          shockwave: null,
        },
        tipHtml: html,
      };
    },
  };
}

/**
 * Compact Mini Code River sparkline renderer.
 * @param {CanvasRenderingContext2D | null | undefined} ctx
 * @param {{ x: number, y: number, w: number, h: number }} rect
 * @param {ReadonlyArray<number>} values
 * @param {string} color
 * @param {boolean} isDark
 */
export function drawMiniRiver(ctx, rect, values, color, isDark) {
  if (!ctx || !values || values.length < 2 || rect.w <= 0 || rect.h <= 0) {
    return;
  }
  const N = values.length;
  let maxV = 1;
  for (let i = 0; i < N; i += 1) {
    const v = Number(values[i]);
    if (Number.isFinite(v) && v > maxV) {
      maxV = v;
    }
  }
  const xs = new Float64Array(N);
  const topYs = new Float64Array(N);
  const botYs = new Float64Array(N);
  const midY = rect.y + rect.h * 0.5;
  for (let i = 0; i < N; i += 1) {
    xs[i] = rect.x + (i / (N - 1)) * rect.w;
    const half = Math.max(0.6, (safeNonNegNum(values[i]) / maxV) * (rect.h * 0.46));
    topYs[i] = midY - half;
    botYs[i] = midY + half;
  }
  ctx.save();
  ctx.beginPath();
  traceSmoothCurve(ctx, xs, topYs, false);
  traceSmoothCurve(ctx, xs, botYs, true);
  ctx.closePath();
  ctx.fillStyle = hexWithAlpha(color, isDark ? 0.72 : 0.68);
  ctx.fill();
  ctx.strokeStyle = hexWithAlpha(color, 0.95);
  ctx.lineWidth = 0.7;
  ctx.beginPath();
  ctx.moveTo(rect.x, midY);
  ctx.lineTo(rect.x + rect.w, midY);
  ctx.stroke();
  ctx.restore();
}
