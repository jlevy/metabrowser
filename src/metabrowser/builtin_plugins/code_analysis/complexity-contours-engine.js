// Complexity Contours & Spatial Review Lens — Canvas2D layout, KDE isolines,
// 3-way spatial annotation classifier, zero-occlusion radial label solver, and hit tester.
// Adapted from vizz/typescript/src/dossier_plates_arch.js (makeComplexityTerrainPlate)
// for Metabrowser's /api/plugin/code-analysis/graph + /history contracts and OKLCH theme.

import {
  clamp,
  drawCrispRect,
  drawGracefulArc,
  drawPill,
  hexWithAlpha,
  hoverColor,
  pickReadableInk,
  truncateLabel,
} from "./viz-canvas.js";

/** @typedef {import("./viz-canvas.js").VizThemePalette} VizThemePalette */

export const KDE_GRID_X = 44;
export const KDE_GRID_Y = 28;
export const CONTOUR_LEVELS = Object.freeze([0.12, 0.28, 0.48, 0.68, 0.85]);

export const Y_AXES = Object.freeze([
  Object.freeze({ id: "mass", label: "Mass (LOC)" }),
  Object.freeze({ id: "churn", label: "Churn" }),
  Object.freeze({ id: "depth", label: "Depth" }),
]);

export const COLOR_AXES = Object.freeze([
  Object.freeze({ id: "filetype", label: "File Type" }),
  Object.freeze({ id: "role", label: "Role" }),
  Object.freeze({ id: "group", label: "Folder" }),
  Object.freeze({ id: "coupling", label: "Coupling Heat" }),
  Object.freeze({ id: "age", label: "File Age" }),
  Object.freeze({ id: "posture", label: "Posture" }),
]);

export const POSTURE_META = Object.freeze({
  "boundary-friction": Object.freeze({ label: "Boundary Friction", tone: "error" }),
  "possible-accidental": Object.freeze({ label: "Accidental Mass", tone: "warn" }),
  "essential-core": Object.freeze({ label: "Essential Core", tone: "ok" }),
  "clean-piercing": Object.freeze({ label: "Clean Piercing", tone: "accent" }),
  "transitional-overlap": Object.freeze({ label: "Transitional", tone: "neutral" }),
  "verification-gap": Object.freeze({ label: "Verification Gap", tone: "warn" }),
  "structural-note": Object.freeze({ label: "Structural Note", tone: "neutral" }),
});

/** @type {Readonly<{ light: Record<string, string>, dark: Record<string, string> }>} */
const POSTURE_COLORS = Object.freeze({
  light: Object.freeze({
    "essential-core": "#157a4c",
    "clean-piercing": "#007e8c",
    "possible-accidental": "#c45d14",
    "boundary-friction": "#c93b2b",
    "transitional-overlap": "#6b57c7",
    "verification-gap": "#a66d08",
    "structural-note": "#4e647a",
  }),
  dark: Object.freeze({
    "essential-core": "#4fd18e",
    "clean-piercing": "#2ec9d6",
    "possible-accidental": "#f3a74d",
    "boundary-friction": "#f27468",
    "transitional-overlap": "#b493f5",
    "verification-gap": "#e6b84c",
    "structural-note": "#8fa8c2",
  }),
});

/** @type {Readonly<{ light: Record<string, string>, dark: Record<string, string> }>} */
const ROLE_COLORS = Object.freeze({
  light: Object.freeze({
    "authored-source": "#0285d5",
    test: "#9055ce",
    doc: "#0070b6",
    "config-ci": "#cc5121",
    fixture: "#00999c",
    "generated-harness": "#6d767e",
  }),
  dark: Object.freeze({
    "authored-source": "#5caef3",
    test: "#b386ec",
    doc: "#2c98eb",
    "config-ci": "#ed845f",
    fixture: "#00c6ca",
    "generated-harness": "#a4acb7",
  }),
});

const GROUP_PALETTE = Object.freeze({
  light: Object.freeze([
    "#0079c3",
    "#098b47",
    "#b45700",
    "#7562c2",
    "#008686",
    "#ba4c42",
    "#6e7e00",
    "#a4509a",
    "#0081a0",
    "#996a00",
    "#00896d",
    "#506ec9",
  ]),
  dark: Object.freeze([
    "#5ab2fa",
    "#61c380",
    "#ed9055",
    "#aa9bfa",
    "#00c3c3",
    "#f4877a",
    "#a3b64a",
    "#dc89d1",
    "#0fbde7",
    "#d99f36",
    "#2ac6a1",
    "#87a7ff",
  ]),
});

const COUPLING_RAMPS = Object.freeze({
  light: Object.freeze(["#7b848e", "#008491", "#b87408", "#cc5121", "#c93b2b"]),
  dark: Object.freeze(["#8f99a4", "#2ec9d6", "#f0b443", "#ed845f", "#f27468"]),
});

/** @type {WeakMap<object, { key: string, grid: Float32Array, peak: number }>} */
const kdeCache = new WeakMap();

/**
 * @typedef {{
 *   path: string,
 *   served_path: string,
 *   name: string,
 *   group: string,
 *   family: string,
 *   distribution_key: string,
 *   language: string,
 *   role: string,
 *   is_wrapper: boolean,
 *   is_monolith: boolean,
 *   code_lines: number | null,
 *   physical_lines: number | null,
 *   symbol_count: number,
 *   in_degree: number,
 *   out_degree: number,
 *   tangle_index: number,
 *   blast_radius: number,
 *   blast_radius_loc: number,
 *   downstream_reach: number,
 *   layer: number,
 *   scc_id: number | null,
 *   time_s: number | null,
 *   age_s: number | null,
 *   commits: number,
 *   born_ts: number | null,
 *   mod_ts: number | null,
 * }} ContourFile
 */

/**
 * @typedef {{
 *   id: string,
 *   title: string,
 *   posture: string,
 *   scope: string,
 *   provenance: string,
 *   observation: string,
 *   why_it_matters: string,
 *   targets: string[],
 *   line_range?: number[] | null,
 * }} ContourAnnotation
 */

/**
 * @typedef {"circle" | "square" | "diamond" | "hexagon" | "page" | "triangle"} ContourGlyphShape
 */

/**
 * @typedef {{
 *   f: ContourFile,
 *   x: number,
 *   y: number,
 *   xv: number,
 *   yv: number,
 *   r: number,
 *   shape: ContourGlyphShape,
 *   primaryAnn: ContourAnnotation | null,
 *   primaryAnnIndex: number | null,
 * }} ContourPoint
 */

/**
 * @typedef {{
 *   kind: "anchor" | "local_cluster" | "constellation",
 *   subKind: "single" | "capsule" | "hull",
 *   annotation: ContourAnnotation,
 *   annIndex: number,
 *   members: ContourPoint[],
 *   memberSet: Set<string>,
 *   anchor: ContourPoint,
 *   primaryFile: ContourFile,
 *   cx: number,
 *   cy: number,
 *   haloR: number,
 *   poly: Array<{ x: number, y: number }>,
 *   capA: { x: number, y: number } | null,
 *   capB: { x: number, y: number } | null,
 *   capR: number,
 *   area: number,
 *   constellationArcs: Array<[ContourPoint, ContourPoint]>,
 *   labelText: string,
 *   labelW: number,
 *   isFocal: boolean,
 *   showLabel: boolean,
 *   isCycleAnnotation: boolean,
 *   badgeX: number,
 *   badgeY: number,
 *   badgeBox: { x: number, y: number, w: number, h: number } | null,
 *   labelBox: { x: number, y: number, w: number, h: number } | null,
 *   labelLeft: boolean,
 *   leaderFrom: { x: number, y: number } | null,
 *   leaderTo: { x: number, y: number } | null,
 * }} ContourAnnotationItem
 */

/** @param {string} posture @param {boolean} isDark */
export function postureColor(posture, isDark) {
  const table = isDark ? POSTURE_COLORS.dark : POSTURE_COLORS.light;
  return table[posture] ?? table["structural-note"];
}

/** @param {string} posture */
export function postureMeta(posture) {
  const map = /** @type {Record<string, { label: string, tone: string }>} */ (POSTURE_META);
  return map[posture] ?? map["structural-note"];
}

/** @param {number} n */
function fmtCompact(n) {
  const v = Math.max(0, Number(n) || 0);
  if (v >= 1000) {
    return `${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}k`;
  }
  return String(Math.round(v));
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

/** @param {number} seed */
function hash01(seed) {
  let x = (seed | 0) ^ 0x9e3779b9;
  x = Math.imul(x ^ (x >>> 16), 0x85ebca6b);
  x = Math.imul(x ^ (x >>> 13), 0xc2b2ae35);
  return ((x ^ (x >>> 16)) >>> 0) / 4294967296;
}

/** @param {number | null | undefined} ts */
function normCutoff(ts) {
  if (ts === null || ts === undefined) {
    return null;
  }
  const n = Number(ts);
  if (!Number.isFinite(n) || n <= 0) {
    return null;
  }
  return n > 1e12 ? n / 1000 : n;
}

/** @param {ContourFile} file @param {number | null} cutoffTs */
export function isPostCutoffFile(file, cutoffTs) {
  if (cutoffTs === null) {
    return false;
  }
  const born =
    typeof file.born_ts === "number" && file.born_ts > 0
      ? file.born_ts
      : typeof file.mod_ts === "number" && file.mod_ts > 0
        ? file.mod_ts
        : 0;
  return born > 0 && born > cutoffTs;
}

/**
 * @param {{ x: number, y: number, w: number, h: number }} a
 * @param {{ x: number, y: number, w: number, h: number }} b
 * @param {number} [pad]
 */
function rectsOverlap(a, b, pad = 0) {
  return (
    a.x < b.x + b.w + pad && a.x + a.w + pad > b.x && a.y < b.y + b.h + pad && a.y + a.h + pad > b.y
  );
}

/**
 * @param {number} px
 * @param {number} py
 * @param {{ x: number, y: number, w: number, h: number } | null} box
 * @param {number} [pad]
 */
function pointInBox(px, py, box, pad = 0) {
  if (!box) {
    return false;
  }
  return (
    px >= box.x - pad && px <= box.x + box.w + pad && py >= box.y - pad && py <= box.y + box.h + pad
  );
}

/**
 * @param {number} px
 * @param {number} py
 * @param {number} ax
 * @param {number} ay
 * @param {number} bx
 * @param {number} by
 */
function distPointToSeg(px, py, ax, ay, bx, by) {
  const vx = bx - ax;
  const vy = by - ay;
  const denom = vx * vx + vy * vy || 1;
  const t = clamp(((px - ax) * vx + (py - ay) * vy) / denom, 0, 1);
  return Math.hypot(px - (ax + t * vx), py - (ay + t * vy));
}

/** @param {ReadonlyArray<{ x: number, y: number }>} pts */
function convexHull(pts) {
  /** @type {Array<{ x: number, y: number }>} */
  const uniq = [];
  const sorted = pts.slice().sort((a, b) => a.x - b.x || a.y - b.y);
  for (const p of sorted) {
    const last = uniq[uniq.length - 1];
    if (!last || Math.hypot(p.x - last.x, p.y - last.y) > 0.5) {
      uniq.push({ x: p.x, y: p.y });
    }
  }
  if (uniq.length <= 2) {
    return uniq;
  }
  /**
   * @param {{ x: number, y: number }} o
   * @param {{ x: number, y: number }} a
   * @param {{ x: number, y: number }} b
   */
  const cross = (o, a, b) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
  /** @type {Array<{ x: number, y: number }>} */
  const lo = [];
  /** @type {Array<{ x: number, y: number }>} */
  const hi = [];
  for (const p of uniq) {
    while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) {
      lo.pop();
    }
    lo.push(p);
  }
  for (let i = uniq.length - 1; i >= 0; i -= 1) {
    const p = uniq[i];
    while (hi.length >= 2 && cross(hi[hi.length - 2], hi[hi.length - 1], p) <= 0) {
      hi.pop();
    }
    hi.push(p);
  }
  lo.pop();
  hi.pop();
  return lo.concat(hi);
}

/** @param {ReadonlyArray<{ x: number, y: number }>} hull @param {number} pad */
function expandHull(hull, pad) {
  const n = hull.length;
  if (n < 3) {
    return hull.slice();
  }
  let area2 = 0;
  for (let i = 0; i < n; i += 1) {
    const a = hull[i];
    const b = hull[(i + 1) % n];
    area2 += a.x * b.y - b.x * a.y;
  }
  const pts = area2 < 0 ? hull.slice().reverse() : hull;
  const norms = pts.map((a, i) => {
    const b = pts[(i + 1) % n];
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const len = Math.hypot(dx, dy) || 1;
    return { x: dy / len, y: -dx / len };
  });
  return pts.map((p, i) => {
    const n0 = norms[(i + n - 1) % n];
    const n1 = norms[i];
    let bx = n0.x + n1.x;
    let by = n0.y + n1.y;
    const bl = Math.hypot(bx, by);
    if (bl < 1e-4) {
      bx = n1.x;
      by = n1.y;
    } else {
      bx /= bl;
      by /= bl;
    }
    const d = Math.min(pad * 1.65, pad / Math.max(0.55, bx * n1.x + by * n1.y));
    return { x: p.x + bx * d, y: p.y + by * d };
  });
}

/** @param {ReadonlyArray<{ x: number, y: number }>} pts */
function polyArea(pts) {
  let a = 0;
  for (let i = 0; i < pts.length; i += 1) {
    const p = pts[i];
    const q = pts[(i + 1) % pts.length];
    a += p.x * q.y - q.x * p.y;
  }
  return Math.abs(a) * 0.5;
}

/** @param {number} px @param {number} py @param {ReadonlyArray<{ x: number, y: number }>} poly */
function pointInPoly(px, py, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i, i += 1) {
    const xi = poly[i].x;
    const yi = poly[i].y;
    const xj = poly[j].x;
    const yj = poly[j].y;
    if (yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi || 1e-9) + xi) {
      inside = !inside;
    }
  }
  return inside;
}

/** @param {CanvasRenderingContext2D} ctx @param {ReadonlyArray<{ x: number, y: number }>} poly */
function traceSmoothPoly(ctx, poly) {
  const n = poly.length;
  if (n < 3) {
    return;
  }
  const mid = (
    /** @type {{ x: number, y: number }} */ a,
    /** @type {{ x: number, y: number }} */ b,
  ) => ({
    x: (a.x + b.x) * 0.5,
    y: (a.y + b.y) * 0.5,
  });
  const start = mid(poly[n - 1], poly[0]);
  ctx.beginPath();
  ctx.moveTo(start.x, start.y);
  for (let i = 0; i < n; i += 1) {
    const m = mid(poly[i], poly[(i + 1) % n]);
    ctx.quadraticCurveTo(poly[i].x, poly[i].y, m.x, m.y);
  }
  ctx.closePath();
}

/**
 * @param {CanvasRenderingContext2D} ctx
 * @param {{ x: number, y: number }} a
 * @param {{ x: number, y: number }} b
 * @param {number} r
 */
function traceCapsule(ctx, a, b, r) {
  const ang = Math.atan2(b.y - a.y, b.x - a.x);
  ctx.beginPath();
  ctx.arc(a.x, a.y, r, ang + Math.PI * 0.5, ang + Math.PI * 1.5);
  ctx.arc(b.x, b.y, r, ang - Math.PI * 0.5, ang + Math.PI * 0.5);
  ctx.closePath();
}

/**
 * Prim's MST yields exactly N-1 crisp, non-hairball constellation filaments.
 * @param {ReadonlyArray<ContourPoint>} members
 * @param {boolean} isSeam
 * @returns {Array<[ContourPoint, ContourPoint]>}
 */
function buildConstellationArcs(members, isSeam) {
  const n = members.length;
  if (n < 2) {
    return [];
  }
  if (n === 2) {
    return [[members[0], members[1]]];
  }
  if (isSeam && n <= 4) {
    /** @type {Array<[ContourPoint, ContourPoint]>} */
    const star = [];
    for (let i = 1; i < n; i += 1) {
      star.push([members[0], members[i]]);
    }
    return star;
  }
  const inTree = new Uint8Array(n);
  const minDist = new Float64Array(n).fill(Number.POSITIVE_INFINITY);
  const parent = new Int32Array(n).fill(-1);
  inTree[0] = 1;
  for (let i = 1; i < n; i += 1) {
    minDist[i] = Math.hypot(members[i].x - members[0].x, members[i].y - members[0].y);
    parent[i] = 0;
  }
  /** @type {Array<[ContourPoint, ContourPoint]>} */
  const arcs = [];
  for (let step = 1; step < n; step += 1) {
    let best = -1;
    let bestD = Number.POSITIVE_INFINITY;
    for (let i = 0; i < n; i += 1) {
      if (!inTree[i] && minDist[i] < bestD) {
        bestD = minDist[i];
        best = i;
      }
    }
    if (best < 0) {
      break;
    }
    inTree[best] = 1;
    if (parent[best] >= 0) {
      arcs.push([members[parent[best]], members[best]]);
    }
    for (let i = 0; i < n; i += 1) {
      if (!inTree[i]) {
        const d = Math.hypot(members[i].x - members[best].x, members[i].y - members[best].y);
        if (d < minDist[i]) {
          minDist[i] = d;
          parent[i] = best;
        }
      }
    }
  }
  return arcs;
}

/** @param {ContourAnnotation} ann */
export function isCycleAnnotation(ann) {
  const id = String(ann?.id ?? "");
  if (id === "code-cycles" || id === "h-code-cycles") {
    return true;
  }
  const text = `${id} ${String(ann?.title ?? "")}`;
  if (/\b0\s+(?:code\s+)?cycles?\b/i.test(text)) {
    return false;
  }
  return /cycle|scc/i.test(text);
}

/** @param {ContourAnnotation} ann @param {ReadonlyArray<ContourPoint>} members */
function shortAnnLabel(ann, members) {
  const raw = String(ann?.title ?? "").trim();
  if (!raw) {
    return members.length === 1 ? members[0].f.name : "Review note";
  }
  const colonIdx = raw.indexOf(":");
  if (colonIdx > 3 && colonIdx <= 30) {
    const pref = raw.slice(0, colonIdx).trim();
    const words = pref.split(/\s+/).slice(0, 3).join(" ");
    if (words.length <= 22) {
      return words;
    }
  }
  const cleaned = raw
    .replace(/\([^)]*\)/g, "")
    .replace(/^\d+(?:\.\d+)?(?:k|%|:\d+)?\s+(?:LOC\s+of\s+)?/i, "")
    .trim();
  const words = cleaned.split(/\s+/).filter((w) => w && !/^\d+$/.test(w));
  /** @type {string[]} */
  const out = [];
  for (let i = 0; i < words.length && out.length < 3; i += 1) {
    if (out.concat(words[i]).join(" ").length > 24 && out.length >= 1) {
      break;
    }
    out.push(words[i]);
  }
  while (
    out.length > 1 &&
    /^(in|of|on|to|for|with|from|into|ahead|inside|over|under|by|&)$/i.test(out[out.length - 1])
  ) {
    out.pop();
  }
  const res = out.length === 1 ? out[0].slice(0, 24) : out.join(" ");
  return res ? res[0].toUpperCase() + res.slice(1) : "Review note";
}

/** @param {ContourFile} f @returns {ContourGlyphShape} */
export function glyphShapeForFile(f) {
  if (f.is_wrapper) {
    return "diamond";
  }
  if (f.role === "test") {
    return "square";
  }
  if (f.is_monolith) {
    return "hexagon";
  }
  if (f.role === "doc") {
    return "page";
  }
  if (f.role === "config-ci") {
    return "triangle";
  }
  return "circle";
}

/**
 * Draw one Complexity Contours file glyph. Exported so the compact legend bar renders
 * tiny 12x12 canvas samples through the exact same geometry path as the main terrain.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {number} x
 * @param {number} y
 * @param {number} r
 * @param {ContourGlyphShape} shape
 * @param {string} col
 * @param {VizThemePalette} theme
 * @param {{ alpha?: number, highlight?: boolean, outlineOnly?: boolean, ring?: boolean, ringColor?: string }} [opts]
 */
export function drawContourGlyph(ctx, x, y, r, shape, col, theme, opts = {}) {
  const ghost = Boolean(opts.outlineOnly);
  const highlight = Boolean(opts.highlight);
  ctx.save();
  if (opts.alpha !== undefined) {
    ctx.globalAlpha = opts.alpha;
  }
  if (ghost && typeof ctx.setLineDash === "function") {
    ctx.setLineDash([2, 2]);
  }
  if (shape === "diamond") {
    ctx.beginPath();
    ctx.moveTo(x, y - r * 1.18);
    ctx.lineTo(x + r * 0.84, y);
    ctx.lineTo(x, y + r * 1.18);
    ctx.lineTo(x - r * 0.84, y);
    ctx.closePath();
    ctx.strokeStyle = col;
    ctx.lineWidth = ghost ? 1.0 : highlight ? 1.8 : 1.3;
    if (!ghost) {
      ctx.fillStyle = hexWithAlpha(col, highlight ? 0.45 : theme.isDark ? 0.26 : 0.2);
      ctx.fill();
    }
    ctx.stroke();
  } else if (shape === "page") {
    const w = r * 1.55;
    const h = r * 1.88;
    const fold = Math.max(2.2, r * 0.55);
    const x0 = x - w * 0.5;
    const y0 = y - h * 0.5;
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x0 + w - fold, y0);
    ctx.lineTo(x0 + w, y0 + fold);
    ctx.lineTo(x0 + w, y0 + h);
    ctx.lineTo(x0, y0 + h);
    ctx.closePath();
    ctx.strokeStyle = col;
    ctx.lineWidth = ghost ? 0.95 : highlight ? 1.7 : 1.2;
    if (!ghost) {
      ctx.fillStyle = hexWithAlpha(col, highlight ? 0.4 : theme.isDark ? 0.22 : 0.16);
      ctx.fill();
    }
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(x0 + w - fold, y0);
    ctx.lineTo(x0 + w - fold, y0 + fold);
    ctx.lineTo(x0 + w, y0 + fold);
    ctx.stroke();
  } else if (shape === "triangle") {
    ctx.beginPath();
    ctx.moveTo(x, y - r * 1.15);
    ctx.lineTo(x + r * 1.05, y + r * 0.86);
    ctx.lineTo(x - r * 1.05, y + r * 0.86);
    ctx.closePath();
    if (!ghost) {
      ctx.fillStyle = hexWithAlpha(col, highlight ? 0.96 : 0.82);
      ctx.fill();
    }
    ctx.strokeStyle = ghost ? col : highlight ? theme.text : theme.surface;
    ctx.lineWidth = ghost ? 1.0 : highlight ? 1.4 : 0.85;
    ctx.stroke();
  } else if (shape === "hexagon") {
    const hr = r * 1.12;
    ctx.beginPath();
    for (let i = 0; i < 6; i += 1) {
      const ang = (Math.PI / 3) * i - Math.PI / 6;
      const hx = x + Math.cos(ang) * hr;
      const hy = y + Math.sin(ang) * hr;
      if (i === 0) {
        ctx.moveTo(hx, hy);
      } else {
        ctx.lineTo(hx, hy);
      }
    }
    ctx.closePath();
    if (!ghost) {
      ctx.fillStyle = hexWithAlpha(col, highlight ? 0.96 : 0.84);
      ctx.fill();
    }
    ctx.strokeStyle = ghost ? col : highlight ? theme.text : theme.text;
    ctx.lineWidth = ghost ? 1.0 : highlight ? 1.8 : 1.15;
    ctx.stroke();
  } else if (shape === "square") {
    const s = r * 1.62;
    ctx.strokeStyle = col;
    ctx.lineWidth = ghost ? 1.0 : highlight ? 1.85 : 1.35;
    if (!ghost) {
      ctx.fillStyle = hexWithAlpha(col, highlight ? 0.42 : theme.isDark ? 0.24 : 0.18);
      ctx.fillRect(x - s * 0.5, y - s * 0.5, s, s);
    }
    ctx.strokeRect(x - s * 0.5, y - s * 0.5, s, s);
  } else {
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    if (!ghost) {
      ctx.fillStyle = hexWithAlpha(col, highlight ? 0.98 : 0.86);
      ctx.fill();
    }
    ctx.strokeStyle = ghost ? col : highlight ? theme.text : theme.surface;
    ctx.lineWidth = ghost ? 1.0 : highlight ? 1.4 : 0.85;
    ctx.stroke();
  }
  if (ghost && typeof ctx.setLineDash === "function") {
    ctx.setLineDash([]);
  }
  if (opts.ring) {
    ctx.beginPath();
    ctx.arc(x, y, r + 4.5, 0, Math.PI * 2);
    ctx.strokeStyle = opts.ringColor || col;
    ctx.lineWidth = 1.6;
    ctx.stroke();
  }
  ctx.restore();
}

/**
 * Resolve one file's fill/stroke hex color under the active Color Axis.
 * `filetype` resolves strictly through Metabrowser's official file-type family colors;
 * `age` resolves strictly through Metabrowser's live OKLCH `--file-age-*` tokens.
 *
 * @param {ContourFile} file
 * @param {string} colorAxis
 * @param {VizThemePalette} theme
 * @param {{ groupColorIdx: ReadonlyMap<string, number>, pathToAnn: ReadonlyMap<string, ContourAnnotation> }} idx
 */
export function resolveContourFileColor(file, colorAxis, theme, idx) {
  const mode = theme.isDark ? "dark" : "light";
  const key = String(colorAxis || "filetype").toLowerCase();
  if (key === "filetype" || key === "family") {
    return theme.resolveFamilyHex(file.family || file.language);
  }
  if (key === "role") {
    return ROLE_COLORS[mode][file.role] ?? theme.textMuted;
  }
  if (key === "group") {
    const pal = GROUP_PALETTE[mode];
    const ci = idx.groupColorIdx.get(file.group) ?? strHash(file.group || "root");
    return pal[ci % pal.length];
  }
  if (key === "coupling") {
    const ramp = COUPLING_RAMPS[mode];
    const t = file.tangle_index;
    const deg = file.in_degree + file.out_degree;
    if (t >= 16) {
      return ramp[4];
    }
    if (t >= 9) {
      return ramp[3];
    }
    if (t >= 3 || deg >= 8) {
      return ramp[2];
    }
    if (deg > 0) {
      return ramp[1];
    }
    return ramp[0];
  }
  if (key === "age") {
    const age = file.age_s;
    if (typeof age !== "number" || !Number.isFinite(age) || age < 0) {
      return theme.ageColors.undated;
    }
    if (age <= 90) {
      return theme.ageColors.live;
    }
    if (age < 3600) {
      return theme.ageColors.hour;
    }
    if (age < 86400) {
      return theme.ageColors.day;
    }
    if (age < 86400 * 7) {
      return theme.ageColors.week;
    }
    if (age < 86400 * 30) {
      return theme.ageColors.month;
    }
    return theme.ageColors.older;
  }
  if (key === "posture") {
    if (file.scc_id !== null) {
      return postureColor("boundary-friction", theme.isDark);
    }
    const ann = idx.pathToAnn.get(file.path);
    if (ann?.posture) {
      return postureColor(ann.posture, theme.isDark);
    }
    if (file.is_monolith) {
      return postureColor("possible-accidental", theme.isDark);
    }
    if (file.blast_radius >= 6) {
      return postureColor("essential-core", theme.isDark);
    }
    return postureColor("structural-note", theme.isDark);
  }
  return theme.resolveFamilyHex(file.family || file.language);
}

/**
 * @param {ContourAnnotationItem} item
 * @param {boolean} seenBoundaryFriction
 */
function focalPriority(item, seenBoundaryFriction) {
  const pos = item.annotation.posture;
  if (item.kind === "anchor" && pos === "essential-core") {
    return 100;
  }
  if (item.kind === "anchor" && pos === "possible-accidental") {
    return 90;
  }
  if (pos === "boundary-friction") {
    return seenBoundaryFriction ? 55 : item.annotation.scope === "seam" ? 86 : 82;
  }
  if (pos === "clean-piercing") {
    return 46;
  }
  if (pos === "possible-accidental") {
    return 40;
  }
  if (pos === "verification-gap" || pos === "transitional-overlap") {
    return 30;
  }
  return 20;
}

/**
 * Compute full Complexity Contours layout (points, KDE grid, annotations, radial labels, ticks).
 *
 * @param {Record<string, unknown> | null} graph
 * @param {Record<string, unknown> | null} history
 * @param {{
 *   yAxis?: "mass" | "churn" | "depth",
 *   roleScope?: "authored" | "all",
 *   colorAxis?: string,
 *   showReviewLens?: boolean,
 *   activeLanguage?: string | null,
 *   playheadCutoffTs?: number | null,
 * }} state
 * @param {{ w: number, h: number }} dims
 */
export function computeContoursLayout(graph, history, state, dims) {
  const w = Math.max(240, Math.round(dims.w || 640));
  const h = Math.max(200, Math.round(dims.h || 480));
  const padL = 54;
  const padR = 20;
  const padT = 22;
  const padB = 40;
  const plotW = Math.max(80, w - padL - padR);
  const plotH = Math.max(80, h - padT - padB);
  const topGutter = 16;
  const botGutter = 20;

  const gitAvailable = Boolean(history?.git_available);
  const requestedY = state.yAxis ?? "mass";
  const yAxis =
    requestedY === "churn" && gitAvailable ? "churn" : requestedY === "depth" ? "depth" : "mass";
  const roleScope = state.roleScope === "authored" ? "authored" : "all";
  const colorAxis = state.colorAxis ?? "filetype";
  const showReviewLens = state.showReviewLens !== false;
  const activeLanguage = state.activeLanguage || null;
  const timeCutoffTs = normCutoff(state.playheadCutoffTs);

  const fileChurnMap =
    /** @type {Record<string, { commits?: number, born_ts?: number, mod_ts?: number }>} */ (
      history?.file_churn && typeof history.file_churn === "object" ? history.file_churn : {}
    );

  const rawFiles = Array.isArray(graph?.files) ? graph.files : [];
  const rawEdges = Array.isArray(graph?.edges) ? graph.edges : [];
  const rawAnns = Array.isArray(graph?.annotations)
    ? /** @type {ContourAnnotation[]} */ (graph.annotations)
    : [];

  /** @type {ContourFile[]} */
  const allFiles = [];
  for (const item of rawFiles) {
    if (!item || typeof item !== "object" || typeof item.path !== "string") {
      continue;
    }
    const ch = fileChurnMap[item.path];
    const rel = item.path;
    allFiles.push({
      path: rel,
      served_path: typeof item.served_path === "string" ? item.served_path : rel,
      name: rel.split("/").pop() || rel,
      group: typeof item.group === "string" ? item.group : "root",
      family: typeof item.family === "string" ? item.family : String(item.language ?? "other"),
      distribution_key: typeof item.distribution_key === "string" ? item.distribution_key : "other",
      language: typeof item.language === "string" ? item.language : "other",
      role: typeof item.role === "string" ? item.role : "authored-source",
      is_wrapper: Boolean(item.is_wrapper),
      is_monolith: Boolean(item.is_monolith),
      code_lines:
        typeof item.code_lines === "number" && Number.isFinite(item.code_lines)
          ? item.code_lines
          : null,
      physical_lines:
        typeof item.physical_lines === "number" && Number.isFinite(item.physical_lines)
          ? item.physical_lines
          : null,
      symbol_count: typeof item.symbol_count === "number" ? item.symbol_count : 0,
      in_degree: typeof item.in_degree === "number" ? item.in_degree : 0,
      out_degree: typeof item.out_degree === "number" ? item.out_degree : 0,
      tangle_index: typeof item.tangle_index === "number" ? item.tangle_index : 0,
      blast_radius: typeof item.blast_radius === "number" ? item.blast_radius : 0,
      blast_radius_loc: typeof item.blast_radius_loc === "number" ? item.blast_radius_loc : 0,
      downstream_reach: typeof item.downstream_reach === "number" ? item.downstream_reach : 0,
      layer: typeof item.layer === "number" ? item.layer : 0,
      scc_id: typeof item.scc_id === "number" ? item.scc_id : null,
      time_s: typeof item.time_s === "number" ? item.time_s : null,
      age_s: typeof item.age_s === "number" ? item.age_s : null,
      commits: typeof ch?.commits === "number" ? ch.commits : 0,
      born_ts: typeof ch?.born_ts === "number" ? ch.born_ts : null,
      mod_ts: typeof ch?.mod_ts === "number" ? ch.mod_ts : null,
    });
  }

  /** @type {Set<string>} */
  const annTargetPaths = new Set();
  if (showReviewLens) {
    for (const ann of rawAnns) {
      if (Array.isArray(ann?.targets)) {
        for (const tp of ann.targets) {
          if (typeof tp === "string" && tp) {
            annTargetPaths.add(tp);
          }
        }
      }
    }
  }

  const nonHarness = allFiles.filter((f) => f.role !== "generated-harness" && f.role !== "fixture");
  let roleFiltered =
    roleScope === "all"
      ? nonHarness
      : nonHarness.filter(
          (f) => f.role === "authored-source" || (showReviewLens && annTargetPaths.has(f.path)),
        );
  if (!roleFiltered.length && nonHarness.length) {
    roleFiltered = nonHarness;
  }

  // Measured-SLOC honesty: never plot unmeasured files at a fabricated Mass (LOC) coordinate.
  let omittedUnmeasuredCount = 0;
  let visFiles = roleFiltered;
  if (yAxis === "mass") {
    visFiles = roleFiltered.filter((f) => {
      if (f.code_lines === null) {
        omittedUnmeasuredCount += 1;
        return false;
      }
      return true;
    });
  }

  // Stable group palette index & primary annotation lookup
  /** @type {Map<string, number>} */
  const groupColorIdx = new Map();
  const uniqueGroups = [...new Set(allFiles.map((f) => f.group))].sort();
  for (let idx = 0; idx < uniqueGroups.length; idx += 1) {
    groupColorIdx.set(uniqueGroups[idx], idx);
  }

  /** @type {Map<string, ContourAnnotation>} */
  const pathToAnn = new Map();
  for (const ann of rawAnns) {
    if (Array.isArray(ann?.targets)) {
      for (const tp of ann.targets) {
        if (tp && !pathToAnn.has(tp)) {
          pathToAnn.set(tp, ann);
        }
      }
    }
  }

  /** @param {ContourFile} f */
  const xVal = (f) =>
    Math.log2(
      1 + Math.max(0, f.in_degree) + Math.max(0, f.out_degree) + 0.5 * Math.max(0, f.tangle_index),
    );
  /** @type {(f: ContourFile) => number} */
  const yVal =
    yAxis === "churn"
      ? (f) => Math.log1p(Math.max(0, f.commits))
      : yAxis === "depth"
        ? (f) => Math.max(0, f.layer)
        : (f) => Math.log10(Math.max(5, f.code_lines ?? 5));

  let maxXv = 3.2;
  let maxYv = yAxis === "churn" ? Math.log1p(10) : yAxis === "depth" ? 2 : Math.log10(1000);
  const scalePool = yAxis === "mass" ? visFiles : nonHarness;
  for (const f of scalePool) {
    const xv = xVal(f);
    const yv = yVal(f);
    if (xv > maxXv) {
      maxXv = xv;
    }
    if (yv > maxYv) {
      maxYv = yv;
    }
  }

  const xMin = -0.18;
  const xMax = Math.max(Math.log2(31) + 0.3, maxXv + 0.35);
  let yMin = Math.log10(5) - 0.32;
  let yMax = maxYv + 0.18;
  if (yAxis === "churn") {
    yMin = -0.18;
    yMax = maxYv + 0.18;
  } else if (yAxis === "depth") {
    yMin = -0.35;
    yMax = Math.ceil(maxYv) + 0.35;
  }

  const innerH = Math.max(40, plotH - topGutter - botGutter);
  /** @param {number} xv */
  const toX = (xv) => padL + ((xv - xMin) / Math.max(0.1, xMax - xMin)) * plotW;
  /** @param {number} yv */
  const toY = (yv) =>
    padT + topGutter + innerH - ((yv - yMin) / Math.max(0.1, yMax - yMin)) * innerH;

  const denseTerrain = visFiles.length > 220;
  const veryDenseTerrain = visFiles.length > 400;
  const depthJyAmp =
    yAxis === "depth"
      ? Math.min(7, Math.max(3, (innerH / Math.max(3, Math.ceil(maxYv) + 2)) * 0.22))
      : 3;

  /** @type {ContourPoint[]} */
  const pts = [];
  /** @type {Map<string, ContourPoint>} */
  const ptByPath = new Map();
  for (let i = 0; i < visFiles.length; i += 1) {
    const f = visFiles[i];
    const xv = xVal(f);
    const yv = yVal(f);
    const seed = strHash(f.path);
    const isUncoupled = f.in_degree + f.out_degree === 0;
    const jx = isUncoupled
      ? (hash01(seed ^ 0x37) - 0.5) * (denseTerrain ? 14 : 9)
      : (hash01(seed ^ 0x19) - 0.5) * 3;
    const jy = (hash01(seed ^ 0x29) - 0.5) * depthJyAmp;
    const x = clamp(toX(xv) + jx, padL + 5, padL + plotW - 5);
    const y = clamp(toY(yv) + jy, padT + topGutter + 4, padT + plotH - botGutter - 4);
    const shape = glyphShapeForFile(f);
    const baseR = clamp(3.0 + Math.sqrt(Math.max(0, f.symbol_count)) * 0.42, 3.2, 8.5);
    const isAnnTarget = showReviewLens && annTargetPaths.has(f.path);
    const scaledR = veryDenseTerrain && !isAnnTarget ? baseR * 0.85 : baseR;
    const r = shape === "circle" ? scaledR : Math.max(3.6, scaledR);
    /** @type {ContourPoint} */
    const pt = {
      f,
      x,
      y,
      xv,
      yv,
      r,
      shape,
      primaryAnn: null,
      primaryAnnIndex: null,
    };
    pts.push(pt);
    ptByPath.set(f.path, pt);
  }

  // Cached 44x28 2D Gaussian KDE elevation grid
  const kdeKey = `${yAxis}|${roleScope}|${showReviewLens ? 1 : 0}|${pts.length}|${Math.round(plotW)}x${Math.round(plotH)}`;
  let kde = graph && typeof graph === "object" ? kdeCache.get(graph) : undefined;
  if (!kde || kde.key !== kdeKey) {
    const grid = new Float32Array(KDE_GRID_X * KDE_GRID_Y);
    const rad = 3;
    const sigma2 = pts.length < 18 ? 3.4 : 2.6;
    for (let i = 0; i < pts.length; i += 1) {
      const pt = pts[i];
      const gx = ((pt.x - padL) / plotW) * (KDE_GRID_X - 1);
      const gy = ((pt.y - padT) / plotH) * (KDE_GRID_Y - 1);
      const ix0 = Math.max(0, Math.floor(gx) - rad);
      const ix1 = Math.min(KDE_GRID_X - 1, Math.ceil(gx) + rad);
      const iy0 = Math.max(0, Math.floor(gy) - rad);
      const iy1 = Math.min(KDE_GRID_Y - 1, Math.ceil(gy) + rad);
      for (let iy = iy0; iy <= iy1; iy += 1) {
        for (let ix = ix0; ix <= ix1; ix += 1) {
          const d2 = (ix - gx) * (ix - gx) + (iy - gy) * (iy - gy);
          if (d2 <= rad * rad + 1) {
            grid[iy * KDE_GRID_X + ix] += Math.exp(-d2 / sigma2);
          }
        }
      }
    }
    let peak = 1e-4;
    for (let i = 0; i < grid.length; i += 1) {
      if (grid[i] > peak) {
        peak = grid[i];
      }
    }
    kde = { key: kdeKey, grid, peak };
    if (graph && typeof graph === "object") {
      kdeCache.set(graph, kde);
    }
  }

  // 3-way Spatial Review Lens classification: Anchor Halo | Tight Local Cluster | Dispersed Constellation
  const plotDiag = Math.hypot(plotW, plotH) || 1;
  /** @type {ContourAnnotationItem[]} */
  const annItems = [];
  for (let i = 0; i < rawAnns.length; i += 1) {
    const ann = rawAnns[i];
    if (!ann || typeof ann !== "object") {
      continue;
    }
    /** @type {ContourPoint[]} */
    const members = [];
    /** @type {Set<string>} */
    const memberSet = new Set();
    for (const tp of ann.targets ?? []) {
      const pt = ptByPath.get(tp);
      if (pt && !memberSet.has(pt.f.path)) {
        memberSet.add(pt.f.path);
        members.push(pt);
      }
    }
    if (!members.length) {
      continue;
    }
    const annIndex = i + 1;
    for (const mp of members) {
      if (!mp.primaryAnn) {
        mp.primaryAnn = ann;
        mp.primaryAnnIndex = annIndex;
      }
    }
    const anchor = members[0];
    const labelText = shortAnnLabel(ann, members);
    const labelW = Math.min(136, Math.max(54, labelText.length * 5.6 + 10));

    /** @type {"anchor" | "local_cluster" | "constellation"} */
    let kind = "anchor";
    /** @type {"single" | "capsule" | "hull"} */
    let subKind = "single";
    /** @type {Array<{ x: number, y: number }>} */
    let poly = [];
    /** @type {{ x: number, y: number } | null} */
    let capA = null;
    /** @type {{ x: number, y: number } | null} */
    let capB = null;
    const capR = 11;
    let area = Math.PI * (anchor.r + 5) * (anchor.r + 5);

    if (members.length >= 2) {
      let minX = Number.POSITIVE_INFINITY;
      let maxX = Number.NEGATIVE_INFINITY;
      let minY = Number.POSITIVE_INFINITY;
      let maxY = Number.NEGATIVE_INFINITY;
      for (const mp of members) {
        if (mp.x < minX) {
          minX = mp.x;
        }
        if (mp.x > maxX) {
          maxX = mp.x;
        }
        if (mp.y < minY) {
          minY = mp.y;
        }
        if (mp.y > maxY) {
          maxY = mp.y;
        }
      }
      const diag = Math.hypot(maxX - minX, maxY - minY);
      const hull = convexHull(members);
      if (hull.length <= 1) {
        kind = "anchor";
      } else if (ann.scope !== "seam" && diag <= 0.24 * plotDiag) {
        if (hull.length === 2) {
          capA = hull[0];
          capB = hull[1];
          let bystanders = 0;
          for (const pt of pts) {
            if (
              !memberSet.has(pt.f.path) &&
              distPointToSeg(pt.x, pt.y, capA.x, capA.y, capB.x, capB.y) <= capR
            ) {
              bystanders += 1;
            }
          }
          if (bystanders <= 3) {
            kind = "local_cluster";
            subKind = "capsule";
            area = Math.hypot(capB.x - capA.x, capB.y - capA.y) * capR * 2 + Math.PI * capR * capR;
          } else {
            kind = "constellation";
          }
        } else {
          const candPoly = expandHull(hull, 12);
          let bystanders = 0;
          for (const pt of pts) {
            if (!memberSet.has(pt.f.path) && pointInPoly(pt.x, pt.y, candPoly)) {
              bystanders += 1;
            }
          }
          if (bystanders <= 3) {
            kind = "local_cluster";
            subKind = "hull";
            poly = candPoly;
            area = polyArea(candPoly);
          } else {
            kind = "constellation";
          }
        }
      } else {
        kind = "constellation";
      }
    }

    annItems.push({
      kind,
      subKind,
      annotation: ann,
      annIndex,
      members,
      memberSet,
      anchor,
      primaryFile: anchor.f,
      cx: anchor.x,
      cy: anchor.y,
      haloR: anchor.r + 5,
      poly,
      capA,
      capB,
      capR,
      area,
      constellationArcs:
        members.length >= 2 ? buildConstellationArcs(members, ann.scope === "seam") : [],
      labelText,
      labelW,
      isFocal: false,
      showLabel: false,
      isCycleAnnotation: isCycleAnnotation(ann),
      badgeX: anchor.x,
      badgeY: anchor.y,
      badgeBox: null,
      labelBox: null,
      labelLeft: false,
      leaderFrom: null,
      leaderTo: null,
    });
  }

  // Two-tier resting prominence: top 4-5 highest-leverage focal labels + quiet 15px pins
  const maxFocal = plotW < 520 ? 4 : 5;
  let seenBF = false;
  const scored = annItems
    .map((it) => {
      const sc = focalPriority(it, seenBF);
      if (it.annotation.posture === "boundary-friction") {
        seenBF = true;
      }
      return { it, sc };
    })
    .sort(
      (a, b) =>
        b.sc - a.sc ||
        (b.it.primaryFile.code_lines ?? 0) - (a.it.primaryFile.code_lines ?? 0) ||
        a.it.annIndex - b.it.annIndex,
    );
  for (let fi = 0; fi < Math.min(maxFocal, scored.length); fi += 1) {
    scored[fi].it.isFocal = true;
  }

  // 12-direction zero-glyph-occlusion radial solver
  const plotInner = {
    x: padL + 4,
    y: padT + topGutter + 1,
    w: Math.max(20, plotW - 8),
    h: Math.max(20, plotH - topGutter - botGutter - 2),
  };
  const glyphBoxes = pts.map((pt) => ({
    x: pt.x - pt.r - 2.5,
    y: pt.y - pt.r - 2.5,
    w: pt.r * 2 + 5,
    h: pt.r * 2 + 5,
  }));
  const placed = [
    { x: padL + 4, y: padT + 2, w: Math.min(180, plotW * 0.45), h: 16 },
    {
      x: padL + plotW - Math.min(200, plotW * 0.48) - 4,
      y: padT + 2,
      w: Math.min(200, plotW * 0.48),
      h: 16,
    },
    { x: padL + 4, y: padT + plotH - 18, w: Math.min(185, plotW * 0.45), h: 16 },
    {
      x: padL + plotW - Math.min(205, plotW * 0.48) - 4,
      y: padT + plotH - 18,
      w: Math.min(205, plotW * 0.48),
      h: 16,
    },
  ];
  /** @param {{ x: number, y: number, w: number, h: number }} b */
  const inPlot = (b) =>
    b.x >= plotInner.x &&
    b.x + b.w <= plotInner.x + plotInner.w &&
    b.y >= plotInner.y &&
    b.y + b.h <= plotInner.y + plotInner.h;
  /** @type {ReadonlyArray<[number, number, boolean | null]>} */
  const dirs = [
    [1, -0.55, false],
    [-1, -0.55, true],
    [1, 0.55, false],
    [-1, 0.55, true],
    [1, 0, false],
    [-1, 0, true],
    [0.45, -1, false],
    [-0.45, -1, true],
    [0.45, 1, false],
    [-0.45, 1, true],
    [0, -1, null],
    [0, 1, null],
  ];

  const placeOrder = annItems
    .slice()
    .sort((a, b) => (b.isFocal ? 1 : 0) - (a.isFocal ? 1 : 0) || a.annIndex - b.annIndex);
  for (const it of placeOrder) {
    const ax = it.anchor.x;
    const ay = it.anchor.y;
    const minDist = it.anchor.r + 13;
    const rings = it.isFocal
      ? [minDist, minDist + 14, minDist + 28, minDist + 44, minDist + 62, minDist + 82]
      : [minDist, minDist + 11, minDist + 23, minDist + 36, minDist + 52];
    /** @type {{ bx: number, by: number, left: boolean, showLabel: boolean, box: { x: number, y: number, w: number, h: number }, gHits: number, sc: number } | null} */
    let best = null;
    let bestSc = Number.POSITIVE_INFINITY;

    /**
     * @param {number} bx
     * @param {number} by
     * @param {boolean} withLabel
     * @param {boolean | null} forceLeft
     */
    const evalBox = (bx, by, withLabel, forceLeft) => {
      const left = forceLeft !== null ? forceLeft : bx + 12 + it.labelW > plotInner.x + plotInner.w;
      const box = withLabel
        ? { x: left ? bx - 10 - it.labelW : bx - 8, y: by - 8.5, w: it.labelW + 18, h: 17 }
        : { x: bx - 8.5, y: by - 8.5, w: 17, h: 17 };
      if (!inPlot(box)) {
        return null;
      }
      if (placed.some((p) => rectsOverlap(box, p, 2.5))) {
        return null;
      }
      let gHits = 0;
      for (let gi = 0; gi < glyphBoxes.length; gi += 1) {
        if (rectsOverlap(box, glyphBoxes[gi], 1)) {
          gHits += 1;
        }
      }
      const d = Math.hypot(bx - ax, by - ay);
      const sc = gHits * 500 + d + (withLabel ? 0 : 1200);
      return { bx, by, left, showLabel: withLabel, box, gHits, sc };
    };

    for (const rad of rings) {
      for (const [ux, uy, lf] of dirs) {
        const norm = Math.hypot(ux, uy) || 1;
        const bx = clamp(ax + (ux / norm) * rad, plotInner.x + 9, plotInner.x + plotInner.w - 9);
        const by = clamp(ay + (uy / norm) * rad, plotInner.y + 9, plotInner.y + plotInner.h - 9);
        const cand = evalBox(bx, by, it.isFocal, lf);
        if (cand && cand.sc < bestSc) {
          bestSc = cand.sc;
          best = cand;
        }
      }
      if (best && best.gHits === 0) {
        break;
      }
    }

    if (!best || (it.isFocal && best.gHits > 0)) {
      for (const rad of rings) {
        for (const [ux, uy] of dirs) {
          const norm = Math.hypot(ux, uy) || 1;
          const bx = clamp(ax + (ux / norm) * rad, plotInner.x + 9, plotInner.x + plotInner.w - 9);
          const by = clamp(ay + (uy / norm) * rad, plotInner.y + 9, plotInner.y + plotInner.h - 9);
          const cand = evalBox(bx, by, false, null);
          if (cand && (!best || cand.gHits < best.gHits)) {
            best = cand;
            if (cand.gHits === 0) {
              break;
            }
          }
        }
        if (best && best.gHits === 0) {
          break;
        }
      }
    }

    if (!best) {
      const bx = clamp(ax + minDist, plotInner.x + 9, plotInner.x + plotInner.w - 9);
      const by = clamp(ay - 10, plotInner.y + 9, plotInner.y + plotInner.h - 9);
      best = {
        bx,
        by,
        left: bx + 12 + it.labelW > plotInner.x + plotInner.w,
        showLabel: false,
        box: { x: bx - 8.5, y: by - 8.5, w: 17, h: 17 },
        gHits: 0,
        sc: 0,
      };
    }

    placed.push(best.box);
    it.badgeX = best.bx;
    it.badgeY = best.by;
    it.labelLeft = best.left;
    it.showLabel = best.showLabel;
    it.badgeBox = { x: best.bx - 10, y: best.by - 10, w: 20, h: 20 };
    it.labelBox = best.showLabel
      ? {
          x: best.left ? best.bx - 10 - it.labelW : best.bx + 10,
          y: best.by - 8,
          w: it.labelW,
          h: 16,
        }
      : null;
    const dist = Math.hypot(best.bx - ax, best.by - ay);
    if (dist > it.anchor.r + 9) {
      const ux = (best.bx - ax) / dist;
      const uy = (best.by - ay) / dist;
      const startOff = it.kind === "anchor" ? it.haloR : it.anchor.r + 2.5;
      const endOff = 8.2;
      if (dist > startOff + endOff + 2) {
        it.leaderFrom = { x: ax + ux * startOff, y: ay + uy * startOff };
        it.leaderTo = { x: best.bx - ux * endOff, y: best.by - uy * endOff };
      }
    }
  }

  // Dynamic ticks and quadrant labels per Y-axis
  const xTickVals = [0, 1, 3, 7, 15, 30, 63, 127].filter((v) => Math.log2(1 + v) <= xMax - 0.08);
  const xTicks = xTickVals.map((v, i) => ({
    v,
    x: toX(Math.log2(1 + v)),
    label: v === 30 && i === xTickVals.length - 1 ? "30+" : String(v),
  }));

  /** @type {Array<{ v: number, y: number, label: string }>} */
  let yTicks = [];
  let qyVal = Math.log10(250);
  let yAxisLabel = "Code Mass (Measured SLOC, log10)";
  let yShortLabel = "SLOC";
  let quadLabels = {
    tl: "ISOLATED HEAVYWEIGHTS",
    tr: "COUPLED HUBS & ORCHESTRATORS",
    bl: "SMALL LEAVES & PRIMITIVES",
    br: "HIGH-FANIN UTILITIES & BRIDGES",
  };

  if (yAxis === "churn") {
    const rawChurn = [0, 1, 3, 7, 15, 30, 60, 120, 250, 500, 1000].filter(
      (v) => Math.log1p(v) <= yMax - 0.04,
    );
    let lastTickY = Number.POSITIVE_INFINITY;
    for (const v of rawChurn) {
      const ty = toY(Math.log1p(v));
      if (Math.abs(lastTickY - ty) >= 18) {
        yTicks.push({ v, y: ty, label: fmtCompact(v) });
        lastTickY = ty;
      }
    }
    qyVal = clamp(Math.log1p(5), yMin + (yMax - yMin) * 0.32, yMin + (yMax - yMin) * 0.66);
    yAxisLabel = "Git Churn (log commits)";
    yShortLabel = "CHURN";
    quadLabels = {
      tl: "ISOLATED HOTSPOTS",
      tr: "HIGH-CHURN HUBS & ORCHESTRATORS",
      bl: "STABLE LEAVES & PRIMITIVES",
      br: "STABLE HIGH-FANIN BRIDGES",
    };
  } else if (yAxis === "depth") {
    const maxD = Math.max(2, Math.ceil(maxYv));
    const step = maxD > 8 ? Math.ceil(maxD / 6) : 1;
    for (let lv = 0; lv <= maxD; lv += step) {
      yTicks.push({ v: lv, y: toY(lv), label: `L${lv}` });
    }
    if (yTicks.length && yTicks[yTicks.length - 1].v !== maxD) {
      yTicks.push({ v: maxD, y: toY(maxD), label: `L${maxD}` });
    }
    qyVal = maxD * 0.5;
    yAxisLabel = "Topological Depth (L0 to Lmax)";
    yShortLabel = "DEPTH";
    quadLabels = {
      tl: "ISOLATED ENTRYPOINTS (HIGH DEPTH)",
      tr: "COUPLED ORCHESTRATORS (HIGH DEPTH)",
      bl: "BEDROCK LEAVES (L0)",
      br: "HIGH-FANIN BEDROCK UTILITIES",
    };
  } else {
    const rawLoc = [10, 50, 200, 1000, 4000, 10000].filter(
      (v) => Math.log10(v) >= yMin + 0.14 && Math.log10(v) <= yMax,
    );
    yTicks = rawLoc.map((v) => ({ v, y: toY(Math.log10(v)), label: fmtCompact(v) }));
    qyVal = clamp(Math.log10(250), yMin + (yMax - yMin) * 0.32, yMin + (yMax - yMin) * 0.66);
  }

  /** @type {Array<{ source: string, target: string, in_cycle: boolean }>} */
  const edges = [];
  for (const e of rawEdges) {
    if (
      e &&
      typeof e === "object" &&
      typeof e.source === "string" &&
      typeof e.target === "string"
    ) {
      edges.push({
        source: e.source,
        target: e.target,
        in_cycle: Boolean(e.in_cycle),
      });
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
    qx: toX(clamp(Math.log2(8), xMin + (xMax - xMin) * 0.34, xMin + (xMax - xMin) * 0.68)),
    qy: toY(qyVal),
    xTicks,
    yTicks,
    yAxis,
    yAxisLabel,
    yShortLabel,
    quadLabels,
    roleScope,
    colorAxis,
    showReviewLens,
    activeLanguage,
    timeCutoffTs,
    gitAvailable,
    omittedUnmeasuredCount,
    denseTerrain,
    veryDenseTerrain,
    pts,
    ptByPath,
    kde,
    annItems,
    edges,
    idx: { groupColorIdx, pathToAnn },
  };
}

/**
 * @param {CanvasRenderingContext2D} ctx
 * @param {string} text
 * @param {number} x
 * @param {number} y
 * @param {number} maxW
 * @param {string} font
 * @param {string} fill
 * @param {CanvasTextAlign} [align]
 * @param {CanvasTextBaseline} [baseline]
 */
function drawTxt(ctx, text, x, y, maxW, font, fill, align = "left", baseline = "top") {
  if (maxW <= 4 || !text) {
    return;
  }
  ctx.save();
  ctx.font = font;
  ctx.fillStyle = fill;
  ctx.textAlign = align;
  ctx.textBaseline = baseline;
  const s = truncateLabel(ctx, text, maxW);
  if (s) {
    ctx.fillText(s, x, y);
  }
  ctx.restore();
}

/**
 * @param {CanvasRenderingContext2D} ctx
 * @param {number} x
 * @param {number} y
 * @param {number} num
 * @param {string} col
 * @param {VizThemePalette} theme
 * @param {boolean} active
 * @param {number} [radius]
 */
function drawNumBadge(ctx, x, y, num, col, theme, active, radius) {
  const r = radius ?? (active ? 9.2 : 7.5);
  ctx.save();
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fillStyle = active ? col : theme.surfaceRaised;
  ctx.fill();
  ctx.strokeStyle = active ? col : hexWithAlpha(col, 0.88);
  ctx.lineWidth = active ? 1.8 : 1.2;
  ctx.stroke();
  ctx.font = `${theme.weightBold} ${num >= 10 ? 8 : 9}px ${theme.fontSans}`;
  ctx.fillStyle = active ? pickReadableInk(col, "#11161c", "#ffffff") : col;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(String(num), x, y + 0.4);
  ctx.restore();
}

/**
 * @param {CanvasRenderingContext2D} ctx
 * @param {ContourAnnotationItem} item
 * @param {VizThemePalette} theme
 */
function drawRestingAnnotation(ctx, item, theme) {
  const col = postureColor(item.annotation.posture, theme.isDark);
  ctx.save();
  if (item.kind === "anchor") {
    ctx.beginPath();
    ctx.arc(item.cx, item.cy, item.haloR, 0, Math.PI * 2);
    ctx.strokeStyle = hexWithAlpha(col, 0.24);
    ctx.lineWidth = 1.15;
    ctx.stroke();
  } else if (item.kind === "local_cluster") {
    ctx.fillStyle = hexWithAlpha(col, 0.05);
    ctx.strokeStyle = hexWithAlpha(col, theme.isDark ? 0.48 : 0.42);
    ctx.lineWidth = 0.85;
    ctx.setLineDash([3.5, 3]);
    if (item.subKind === "capsule" && item.capA && item.capB) {
      traceCapsule(ctx, item.capA, item.capB, item.capR);
      ctx.fill();
      ctx.stroke();
    } else if (item.poly.length >= 3) {
      traceSmoothPoly(ctx, item.poly);
      ctx.fill();
      ctx.stroke();
    }
    ctx.setLineDash([]);
  }
  if (item.leaderFrom && item.leaderTo) {
    ctx.beginPath();
    ctx.moveTo(item.leaderFrom.x, item.leaderFrom.y);
    ctx.lineTo(item.leaderTo.x, item.leaderTo.y);
    ctx.strokeStyle = hexWithAlpha(col, theme.isDark ? 0.46 : 0.38);
    ctx.lineWidth = 0.75;
    ctx.stroke();
  }
  ctx.restore();

  drawNumBadge(ctx, item.badgeX, item.badgeY, item.annIndex, col, theme, false, 7.5);

  if (item.showLabel && item.labelText) {
    const lx = item.labelLeft ? item.badgeX - 10 : item.badgeX + 10;
    ctx.save();
    ctx.font = `${theme.weightMedium} 9.5px ${theme.fontSans}`;
    const txt = truncateLabel(ctx, item.labelText, item.labelW);
    const tw = Math.ceil(ctx.measureText(txt).width) + 8;
    const rx = item.labelLeft ? lx - tw : lx;
    item.labelBox = { x: rx, y: item.badgeY - 8, w: tw, h: 16 };
    drawCrispRect(ctx, rx, item.badgeY - 8, tw, 16, {
      fillStyle: hexWithAlpha(theme.surfaceRaised, 0.92),
      strokeStyle: hexWithAlpha(col, 0.36),
      lineWidth: 0.75,
    });
    ctx.fillStyle = theme.text;
    ctx.textAlign = item.labelLeft ? "right" : "left";
    ctx.textBaseline = "middle";
    ctx.fillText(txt, item.labelLeft ? lx - 4 : lx + 4, item.badgeY + 0.3);
    ctx.restore();
  }
}

/**
 * @param {CanvasRenderingContext2D} ctx
 * @param {ContourAnnotationItem} item
 * @param {ReturnType<typeof computeContoursLayout>} layout
 * @param {VizThemePalette} theme
 */
function drawActiveConstellation(ctx, item, layout, theme) {
  const col = postureColor(item.annotation.posture, theme.isDark);
  const { padL, padT, plotW, plotH } = layout;

  ctx.save();
  if (item.kind === "anchor") {
    ctx.beginPath();
    ctx.arc(item.cx, item.cy, item.haloR + 3, 0, Math.PI * 2);
    ctx.fillStyle = hexWithAlpha(col, theme.isDark ? 0.14 : 0.1);
    ctx.fill();
    ctx.strokeStyle = hexWithAlpha(col, 0.85);
    ctx.lineWidth = 1.4;
    ctx.stroke();
  } else if (item.kind === "local_cluster") {
    ctx.fillStyle = hexWithAlpha(col, theme.isDark ? 0.15 : 0.1);
    ctx.strokeStyle = hexWithAlpha(col, 0.9);
    ctx.lineWidth = 1.5;
    ctx.setLineDash([4, 3]);
    if (item.subKind === "capsule" && item.capA && item.capB) {
      traceCapsule(ctx, item.capA, item.capB, item.capR);
      ctx.fill();
      ctx.stroke();
    } else if (item.poly.length >= 3) {
      traceSmoothPoly(ctx, item.poly);
      ctx.fill();
      ctx.stroke();
    }
    ctx.setLineDash([]);
  }
  ctx.restore();

  if (item.constellationArcs.length) {
    const isSeam = item.annotation.scope === "seam";
    for (let ai = 0; ai < item.constellationArcs.length; ai += 1) {
      const [pa, pb] = item.constellationArcs[ai];
      drawGracefulArc(ctx, pa.x, pa.y, pb.x, pb.y, {
        curvature: ai % 2 === 0 ? 0.16 : -0.16,
        maxOffset: 34,
        color: col,
        alpha: 0.86,
        lineWidth: isSeam ? 1.75 : 1.4,
        dash: [5, 3],
        arrow: isSeam ? { size: 6.5, fill: true } : false,
      });
    }
  }

  for (const pt of item.members) {
    const baseCol = resolveContourFileColor(pt.f, layout.colorAxis, theme, layout.idx);
    drawContourGlyph(
      ctx,
      pt.x,
      pt.y,
      pt.r + 1.2,
      pt.shape,
      hoverColor(baseCol, theme.isDark),
      theme,
      {
        highlight: true,
        ring: true,
        ringColor: col,
      },
    );
  }

  if (item.leaderFrom && item.leaderTo) {
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(item.leaderFrom.x, item.leaderFrom.y);
    ctx.lineTo(item.leaderTo.x, item.leaderTo.y);
    ctx.strokeStyle = hexWithAlpha(col, 0.85);
    ctx.lineWidth = 1.1;
    ctx.stroke();
    ctx.restore();
  }
  drawNumBadge(ctx, item.badgeX, item.badgeY, item.annIndex, col, theme, true, 9.2);

  const title = `#${item.annIndex} · ${item.annotation.title || item.labelText}`;
  ctx.save();
  ctx.font = `${theme.weightBold} 9.5px ${theme.fontSans}`;
  const maxW = Math.min(270, Math.max(110, plotW * 0.56));
  const fitted = truncateLabel(ctx, title, maxW - 14);
  const tw = Math.min(maxW, Math.ceil(ctx.measureText(fitted).width) + 14);
  const th = 19;
  const preferRight = item.badgeX + 13 + tw <= padL + plotW - 6;
  const px = clamp(
    preferRight ? item.badgeX + 13 : item.badgeX - 13 - tw,
    padL + 6,
    Math.max(padL + 6, padL + plotW - tw - 6),
  );
  const py = clamp(item.badgeY - th * 0.5, padT + 6, Math.max(padT + 6, padT + plotH - th - 6));
  drawPill(ctx, px, py, tw, th, {
    radius: 3,
    fillStyle: theme.surfaceRaised,
    strokeStyle: col,
    lineWidth: 1.35,
    label: fitted,
    font: `${theme.weightBold} 9.5px ${theme.fontSans}`,
    textColor: col,
    alpha: 0.98,
    padX: 6,
  });
  ctx.restore();
  return { x: px, y: py, w: tw, h: th };
}

/**
 * Margin-to-Terrain Sightline Hairline linking a hovered right-margin Tufte sidenote to
 * its exact anchor glyph on the terrain.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {ContourAnnotationItem} item
 * @param {number | null | undefined} noteY
 * @param {ReturnType<typeof computeContoursLayout>} layout
 * @param {VizThemePalette} theme
 */
function drawSightline(ctx, item, noteY, layout, theme) {
  const col = postureColor(item.annotation.posture, theme.isDark);
  const ax = item.anchor.x;
  const ay = item.anchor.y;
  const bx = layout.w - 1;
  const by =
    typeof noteY === "number" && Number.isFinite(noteY)
      ? clamp(noteY, layout.padT + 8, layout.padT + layout.plotH - 8)
      : clamp(ay, layout.padT + 8, layout.padT + layout.plotH - 8);
  const entryX = Math.max(ax + 16, Math.min(layout.padL + layout.plotW - 4, bx - 16));
  const dx = ax - entryX;
  const dy = ay - by;
  const dist = Math.hypot(dx, dy) || 1;
  const stopR = item.anchor.r + 6.5;
  const tx = dist > stopR ? ax - (dx / dist) * stopR : ax;
  const ty = dist > stopR ? ay - (dy / dist) * stopR : ay;

  ctx.save();
  ctx.beginPath();
  ctx.moveTo(bx, by);
  if (Math.abs(by - ay) <= 3) {
    ctx.lineTo(tx, ay);
  } else {
    ctx.lineTo(entryX, by);
    ctx.lineTo(tx, ty);
  }
  ctx.strokeStyle = hexWithAlpha(col, theme.isDark ? 0.72 : 0.62);
  ctx.lineWidth = 1;
  ctx.stroke();

  ctx.beginPath();
  ctx.arc(layout.w - 2, by, 1.8, 0, Math.PI * 2);
  ctx.fillStyle = col;
  ctx.fill();
  ctx.restore();
}

/**
 * Paint static terrain base layer (cacheable into an offscreen HiDPI bitmap).
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {ReturnType<typeof computeContoursLayout>} layout
 * @param {VizThemePalette} theme
 */
export function paintContoursBase(ctx, layout, theme) {
  const { padL, padT, plotW, plotH } = layout;
  drawCrispRect(ctx, 0, 0, layout.w, layout.h, { fillStyle: theme.bg, lineWidth: 0 });
  drawCrispRect(ctx, padL, padT, plotW, plotH, {
    fillStyle: theme.surface,
    strokeStyle: theme.border,
    lineWidth: 1,
  });

  if (!layout.pts.length) {
    const emptyMsg =
      layout.yAxis === "mass" && layout.omittedUnmeasuredCount > 0
        ? "No files with measured source lines for Mass (LOC) axis. Switch Y-Axis to Depth or Churn."
        : "No source files match the current Complexity Contours filters.";
    drawTxt(
      ctx,
      emptyMsg,
      layout.w * 0.5,
      layout.h * 0.5,
      Math.max(40, layout.w - 48),
      `${theme.weightMedium} 12px ${theme.fontSans}`,
      theme.textMuted,
      "center",
      "middle",
    );
    return;
  }

  const { grid, peak } = layout.kde;
  const cellW = plotW / (KDE_GRID_X - 1);
  const cellH = plotH / (KDE_GRID_Y - 1);
  const tone = theme.isDark ? "#98b0cb" : "#4f6277";

  ctx.save();
  ctx.beginPath();
  ctx.rect(padL + 1, padT + 1, Math.max(0, plotW - 2), Math.max(0, plotH - 2));
  ctx.clip();

  // 1. Shaded elevation cells
  for (let iy = 0; iy < KDE_GRID_Y - 1; iy += 1) {
    for (let ix = 0; ix < KDE_GRID_X - 1; ix += 1) {
      const v =
        (grid[iy * KDE_GRID_X + ix] +
          grid[iy * KDE_GRID_X + ix + 1] +
          grid[(iy + 1) * KDE_GRID_X + ix] +
          grid[(iy + 1) * KDE_GRID_X + ix + 1]) /
        (4 * peak);
      if (v < CONTOUR_LEVELS[0]) {
        continue;
      }
      let lvl = 0;
      for (let li = 0; li < CONTOUR_LEVELS.length; li += 1) {
        if (v >= CONTOUR_LEVELS[li]) {
          lvl = li + 1;
        }
      }
      ctx.fillStyle = hexWithAlpha(tone, (theme.isDark ? 0.03 : 0.022) * lvl);
      ctx.fillRect(padL + ix * cellW, padT + iy * cellH, cellW + 0.6, cellH + 0.6);
    }
  }

  // 2. 5-level Marching Squares isolines
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (let li = 0; li < CONTOUR_LEVELS.length; li += 1) {
    const thr = CONTOUR_LEVELS[li] * peak;
    ctx.beginPath();
    for (let iy = 0; iy < KDE_GRID_Y - 1; iy += 1) {
      const y0 = padT + iy * cellH;
      const y1 = y0 + cellH;
      for (let ix = 0; ix < KDE_GRID_X - 1; ix += 1) {
        const v0 = grid[iy * KDE_GRID_X + ix];
        const v1 = grid[iy * KDE_GRID_X + ix + 1];
        const v2 = grid[(iy + 1) * KDE_GRID_X + ix + 1];
        const v3 = grid[(iy + 1) * KDE_GRID_X + ix];
        const mask =
          (v0 >= thr ? 1 : 0) | (v1 >= thr ? 2 : 0) | (v2 >= thr ? 4 : 0) | (v3 >= thr ? 8 : 0);
        if (mask === 0 || mask === 15) {
          continue;
        }
        const x0 = padL + ix * cellW;
        const x1 = x0 + cellW;
        const interp = (/** @type {number} */ a, /** @type {number} */ b) =>
          Math.abs(b - a) < 1e-6 ? 0.5 : (thr - a) / (b - a);
        /** @type {[number, number]} */
        const top = [x0 + interp(v0, v1) * cellW, y0];
        /** @type {[number, number]} */
        const right = [x1, y0 + interp(v1, v2) * cellH];
        /** @type {[number, number]} */
        const bot = [x0 + interp(v3, v2) * cellW, y1];
        /** @type {[number, number]} */
        const left = [x0, y0 + interp(v0, v3) * cellH];
        const seg = (/** @type {[number, number]} */ a, /** @type {[number, number]} */ b) => {
          ctx.moveTo(a[0], a[1]);
          ctx.lineTo(b[0], b[1]);
        };
        switch (mask) {
          case 1:
          case 14:
            seg(left, top);
            break;
          case 2:
          case 13:
            seg(top, right);
            break;
          case 3:
          case 12:
            seg(left, right);
            break;
          case 4:
          case 11:
            seg(right, bot);
            break;
          case 5:
            seg(left, top);
            seg(right, bot);
            break;
          case 6:
          case 9:
            seg(top, bot);
            break;
          case 7:
          case 8:
            seg(left, bot);
            break;
          case 10:
            seg(top, right);
            seg(left, bot);
            break;
        }
      }
    }
    ctx.strokeStyle = hexWithAlpha(tone, (theme.isDark ? 0.36 : 0.34) + li * 0.068);
    ctx.lineWidth = li === CONTOUR_LEVELS.length - 1 ? 1.45 : 1.05;
    ctx.stroke();
  }

  // 3. Gridlines & dashed quadrant crosshairs
  ctx.strokeStyle = theme.borderSubtle;
  ctx.lineWidth = 0.7;
  for (const tk of layout.xTicks) {
    ctx.beginPath();
    ctx.moveTo(tk.x, padT);
    ctx.lineTo(tk.x, padT + plotH);
    ctx.stroke();
  }
  for (const tk of layout.yTicks) {
    ctx.beginPath();
    ctx.moveTo(padL, tk.y);
    ctx.lineTo(padL + plotW, tk.y);
    ctx.stroke();
  }
  ctx.setLineDash([4, 4]);
  ctx.strokeStyle = hexWithAlpha(theme.borderStrong, 0.75);
  ctx.lineWidth = 0.9;
  ctx.beginPath();
  ctx.moveTo(layout.qx, padT);
  ctx.lineTo(layout.qx, padT + plotH);
  ctx.moveTo(padL, layout.qy);
  ctx.lineTo(padL + plotW, layout.qy);
  ctx.stroke();
  ctx.setLineDash([]);

  // 4. Quadrant corner labels
  const qInk = hexWithAlpha(theme.textMuted, theme.isDark ? 0.64 : 0.68);
  const qFont = `${theme.weightBold} 8.5px ${theme.fontSans}`;
  drawTxt(ctx, layout.quadLabels.tl, padL + 8, padT + 5, plotW * 0.45, qFont, qInk, "left", "top");
  drawTxt(
    ctx,
    layout.quadLabels.tr,
    padL + plotW - 8,
    padT + 5,
    plotW * 0.48,
    qFont,
    qInk,
    "right",
    "top",
  );
  drawTxt(
    ctx,
    layout.quadLabels.bl,
    padL + 8,
    padT + plotH - 5,
    plotW * 0.45,
    qFont,
    qInk,
    "left",
    "bottom",
  );
  drawTxt(
    ctx,
    layout.quadLabels.br,
    padL + plotW - 8,
    padT + plotH - 5,
    plotW * 0.46,
    qFont,
    qInk,
    "right",
    "bottom",
  );

  // 5. File glyphs (respecting active language cross-filter & playhead cutoff ghosting)
  const activeLang = layout.activeLanguage;
  const cutoff = layout.timeCutoffTs;
  for (const pt of layout.pts) {
    const isAnn = Boolean(layout.showReviewLens && pt.primaryAnn);
    const col = resolveContourFileColor(pt.f, layout.colorAxis, theme, layout.idx);
    const postCut = isPostCutoffFile(pt.f, cutoff);
    if (postCut) {
      drawContourGlyph(ctx, pt.x, pt.y, pt.r, pt.shape, col, theme, {
        alpha: theme.isDark ? 0.22 : 0.2,
        outlineOnly: true,
      });
    } else {
      const langDim = Boolean(activeLang && pt.f.family !== activeLang);
      const baseAlpha = layout.denseTerrain && !isAnn ? 0.72 : 1;
      const inCycle = pt.f.scc_id !== null && !langDim;
      drawContourGlyph(ctx, pt.x, pt.y, pt.r, pt.shape, col, theme, {
        alpha: langDim ? 0.18 : baseAlpha,
        ring: inCycle,
        ringColor: inCycle
          ? hexWithAlpha(theme.statusError, theme.isDark ? 0.62 : 0.52)
          : undefined,
      });
    }
  }

  // 6. Resting Spatial Review Lens annotations (quiet pins first, then focal labels)
  if (layout.showReviewLens) {
    /** @param {ContourAnnotationItem} item */
    const drawItem = (item) => {
      if (cutoff !== null && isPostCutoffFile(item.primaryFile, cutoff)) {
        ctx.save();
        ctx.globalAlpha = 0.22;
        drawRestingAnnotation(ctx, item, theme);
        ctx.restore();
      } else {
        drawRestingAnnotation(ctx, item, theme);
      }
    };
    for (const item of layout.annItems) {
      if (!item.showLabel) {
        drawItem(item);
      }
    }
    for (const item of layout.annItems) {
      if (item.showLabel) {
        drawItem(item);
      }
    }
  }
  ctx.restore();

  // 7. Crisp axis ticks & axis labels
  const tFont = `${theme.weightMonoNormal} 9.5px ${theme.fontMono}`;
  for (const tk of layout.xTicks) {
    drawTxt(ctx, tk.label, tk.x, padT + plotH + 5, 40, tFont, theme.textMuted, "center", "top");
  }
  for (const tk of layout.yTicks) {
    drawTxt(ctx, tk.label, padL - 7, tk.y, 44, tFont, theme.textMuted, "right", "middle");
  }
  drawTxt(
    ctx,
    "Architectural Coupling  log2(1 + in + out + 0.5*tangle)  ·  Leaves to Orchestrators",
    padL + plotW * 0.5,
    layout.h - 4,
    plotW,
    `${theme.weightMedium} 9.5px ${theme.fontSans}`,
    theme.textMeta,
    "center",
    "bottom",
  );
  if (typeof ctx.rotate === "function") {
    ctx.save();
    ctx.translate(13, padT + plotH * 0.5);
    ctx.rotate(-Math.PI * 0.5);
    drawTxt(
      ctx,
      layout.yAxisLabel,
      0,
      0,
      plotH,
      `${theme.weightMedium} 9.5px ${theme.fontSans}`,
      theme.textMeta,
      "center",
      "middle",
    );
    ctx.restore();
  } else {
    drawTxt(
      ctx,
      layout.yShortLabel,
      6,
      padT - 12,
      42,
      `${theme.weightMedium} 9px ${theme.fontSans}`,
      theme.textMeta,
      "left",
      "top",
    );
  }
}

/**
 * Paint interactive hover overlay (directional dependency arcs, active constellation veil,
 * margin-to-terrain sightlines, and clamped file pills).
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {ReturnType<typeof computeContoursLayout>} layout
 * @param {{
 *   type?: "file" | "annotation",
 *   file?: ContourFile | null,
 *   annotation?: ContourAnnotation | null,
 *   hoveredAnnotationId?: string | null,
 *   noteY?: number | null,
 *   activeCyclePaths?: ReadonlyArray<string> | null,
 * } | null} hover
 * @param {VizThemePalette} theme
 */
export function paintContoursOverlay(ctx, layout, hover, theme) {
  if (!layout.pts.length || !hover) {
    return;
  }
  const { padL, padT, plotW, plotH } = layout;
  const hoverPt = hover.type === "file" && hover.file ? layout.ptByPath.get(hover.file.path) : null;
  const ptrAnnId = hover.type === "annotation" && hover.annotation ? hover.annotation.id : null;
  const extAnnId = hover.hoveredAnnotationId || null;
  const activeAnnId = ptrAnnId || (!hoverPt ? extAnnId : null);

  if (
    !activeAnnId &&
    !hoverPt &&
    Array.isArray(hover.activeCyclePaths) &&
    hover.activeCyclePaths.length
  ) {
    const memberSet = new Set(hover.activeCyclePaths);
    /** @type {ContourPoint[]} */
    const memberPts = [];
    for (const p of memberSet) {
      const pt = layout.ptByPath.get(p);
      if (pt) {
        memberPts.push(pt);
      }
    }
    if (!memberPts.length) {
      return;
    }
    const cycCol = theme.statusError;
    ctx.save();
    ctx.beginPath();
    ctx.rect(padL + 1, padT + 1, Math.max(0, plotW - 2), Math.max(0, plotH - 2));
    ctx.clip();
    drawCrispRect(ctx, padL, padT, plotW, plotH, {
      fillStyle: theme.surface,
      alpha: theme.isDark ? 0.72 : 0.74,
      lineWidth: 0,
    });
    let drawnArcs = 0;
    for (const e of layout.edges) {
      if (!memberSet.has(e.source) || !memberSet.has(e.target) || e.source === e.target) {
        continue;
      }
      const sp = layout.ptByPath.get(e.source);
      const tp = layout.ptByPath.get(e.target);
      if (!sp || !tp) {
        continue;
      }
      drawGracefulArc(ctx, sp.x, sp.y, tp.x, tp.y, {
        curvature: 0.14,
        maxOffset: 38,
        color: cycCol,
        alpha: 0.65,
        lineWidth: 1.4,
        dash: [4, 3],
        arrow: drawnArcs < 32 ? { size: 5, fill: true } : undefined,
      });
      drawnArcs += 1;
      if (drawnArcs >= 80) {
        break;
      }
    }
    for (const pt of memberPts) {
      const col = resolveContourFileColor(pt.f, layout.colorAxis, theme, layout.idx);
      drawContourGlyph(
        ctx,
        pt.x,
        pt.y,
        pt.r + 1.1,
        pt.shape,
        hoverColor(col, theme.isDark),
        theme,
        {
          highlight: true,
          ring: true,
          ringColor: cycCol,
        },
      );
    }
    ctx.restore();
    return;
  }

  if (activeAnnId) {
    const item = layout.annItems.find((a) => a.annotation.id === activeAnnId);
    if (!item) {
      return;
    }
    ctx.save();
    ctx.beginPath();
    ctx.rect(padL + 1, padT + 1, Math.max(0, plotW - 2), Math.max(0, plotH - 2));
    ctx.clip();
    drawCrispRect(ctx, padL, padT, plotW, plotH, {
      fillStyle: theme.surface,
      alpha: theme.isDark ? 0.78 : 0.8,
      lineWidth: 0,
    });
    drawActiveConstellation(ctx, item, layout, theme);
    ctx.restore();
    if (extAnnId && extAnnId === activeAnnId) {
      drawSightline(ctx, item, hover.noteY, layout, theme);
    }
    return;
  }

  if (hoverPt) {
    const fPath = hoverPt.f.path;
    const inCol = theme.statusOk;
    const outCol = theme.statusWarn;
    const cycCol = theme.statusError;
    const memberAnn = layout.showReviewLens
      ? (hoverPt.primaryAnn &&
          layout.annItems.find((a) => a.annotation.id === hoverPt.primaryAnn?.id)) ||
        layout.annItems.find((a) => a.memberSet.has(fPath)) ||
        null
      : null;

    ctx.save();
    ctx.beginPath();
    ctx.rect(padL + 1, padT + 1, Math.max(0, plotW - 2), Math.max(0, plotH - 2));
    ctx.clip();

    /** @type {{ x: number, y: number, w: number, h: number } | null} */
    let annPillBox = null;
    if (memberAnn && memberAnn.members.length >= 2) {
      drawCrispRect(ctx, padL, padT, plotW, plotH, {
        fillStyle: theme.surface,
        alpha: theme.isDark ? 0.78 : 0.8,
        lineWidth: 0,
      });
      annPillBox = drawActiveConstellation(ctx, memberAnn, layout, theme);
    } else if (memberAnn) {
      const pCol = postureColor(memberAnn.annotation.posture, theme.isDark);
      ctx.beginPath();
      ctx.arc(memberAnn.cx, memberAnn.cy, memberAnn.haloR + 3, 0, Math.PI * 2);
      ctx.fillStyle = hexWithAlpha(pCol, theme.isDark ? 0.14 : 0.1);
      ctx.fill();
      ctx.strokeStyle = hexWithAlpha(pCol, 0.85);
      ctx.lineWidth = 1.4;
      ctx.stroke();
      drawNumBadge(
        ctx,
        memberAnn.badgeX,
        memberAnn.badgeY,
        memberAnn.annIndex,
        pCol,
        theme,
        true,
        9.2,
      );
    }

    for (const e of layout.edges) {
      const isOut = e.source === fPath;
      const isIn = e.target === fPath;
      if (!isOut && !isIn) {
        continue;
      }
      const peer = layout.ptByPath.get(isOut ? e.target : e.source);
      if (!peer || peer === hoverPt) {
        continue;
      }
      const eCol = e.in_cycle ? cycCol : isOut ? outCol : inCol;
      drawGracefulArc(
        ctx,
        isOut ? hoverPt.x : peer.x,
        isOut ? hoverPt.y : peer.y,
        isOut ? peer.x : hoverPt.x,
        isOut ? peer.y : hoverPt.y,
        {
          curvature: isOut ? 0.16 : -0.16,
          maxOffset: 44,
          color: eCol,
          alpha: 0.78,
          lineWidth: e.in_cycle ? 1.8 : 1.35,
          dash: e.in_cycle ? [5, 3] : undefined,
          arrow: { size: 6, fill: true },
        },
      );
      const peerCol = resolveContourFileColor(peer.f, layout.colorAxis, theme, layout.idx);
      drawContourGlyph(
        ctx,
        peer.x,
        peer.y,
        peer.r + 0.8,
        peer.shape,
        hoverColor(peerCol, theme.isDark),
        theme,
        { highlight: true },
      );
    }

    const baseCol = resolveContourFileColor(hoverPt.f, layout.colorAxis, theme, layout.idx);
    const hCol = hoverColor(baseCol, theme.isDark);
    drawContourGlyph(ctx, hoverPt.x, hoverPt.y, hoverPt.r + 1.8, hoverPt.shape, hCol, theme, {
      highlight: true,
      ring: true,
    });

    const metricTag =
      layout.yAxis === "churn"
        ? `${fmtCompact(hoverPt.f.commits)} commits`
        : layout.yAxis === "depth"
          ? `L${hoverPt.f.layer}`
          : hoverPt.f.code_lines !== null
            ? `${fmtCompact(hoverPt.f.code_lines)} SLOC`
            : "unmeasured";
    const tag = `${hoverPt.f.name} · ${metricTag}`;
    ctx.font = `${theme.weightMedium} 10px ${theme.fontSans}`;
    const tw = Math.min(220, Math.ceil(ctx.measureText(tag).width) + 12);
    const px = clamp(hoverPt.x + hoverPt.r + 10, padL + 4, padL + plotW - tw - 4);
    let py = clamp(hoverPt.y - 18, padT + 4, padT + plotH - 20);
    if (annPillBox && rectsOverlap({ x: px, y: py, w: tw, h: 17 }, annPillBox, 3)) {
      py = clamp(hoverPt.y + hoverPt.r + 8, padT + 4, padT + plotH - 20);
    }
    drawPill(ctx, px, py, tw, 17, {
      radius: 3,
      fillStyle: theme.surfaceRaised,
      strokeStyle: hCol,
      lineWidth: 1.25,
      label: tag,
      font: `${theme.weightMedium} 10px ${theme.fontSans}`,
      textColor: theme.text,
      alpha: 0.96,
      padX: 5,
    });
    ctx.restore();
  }
}

/**
 * Deterministic 4-tier pointer hit tester:
 *   1. Cycle annotation badges & focal pills
 *   2. Other focal pills & numbered badges
 *   3. File glyphs
 *   4. Tight local cluster hulls & capsules
 *
 * @param {ReturnType<typeof computeContoursLayout> | null} layout
 * @param {number} x
 * @param {number} y
 */
export function hitTestContours(layout, x, y) {
  if (!layout || !Number.isFinite(x) || !Number.isFinite(y)) {
    return null;
  }

  /** @param {ContourAnnotationItem} it */
  const testBadgeOrLabel = (it) => {
    const onBadge = Math.hypot(x - it.badgeX, y - it.badgeY) <= 14;
    const onLabel = Boolean(it.showLabel && it.labelBox && pointInBox(x, y, it.labelBox, 2));
    if (!onBadge && !onLabel) {
      return null;
    }
    return {
      type: /** @type {const} */ ("annotation"),
      annotation: it.annotation,
      annIndex: it.annIndex,
      x: it.badgeX,
      y: it.badgeY,
      rect: { x: it.badgeX - 10, y: it.badgeY - 10, w: 20, h: 20 },
      file: it.primaryFile,
      isCycleAnnotation: it.isCycleAnnotation,
      isCycleFile: false,
      hitPart: onBadge ? "badge" : "label",
    };
  };

  if (layout.showReviewLens) {
    // Priority 1: cycle annotations
    for (let i = layout.annItems.length - 1; i >= 0; i -= 1) {
      const it = layout.annItems[i];
      if (!it.isCycleAnnotation) {
        continue;
      }
      const hit = testBadgeOrLabel(it);
      if (hit) {
        return hit;
      }
    }
    // Priority 2a: focal callout pills (painted on top)
    for (let i = layout.annItems.length - 1; i >= 0; i -= 1) {
      const it = layout.annItems[i];
      if (it.isCycleAnnotation || !it.showLabel) {
        continue;
      }
      const hit = testBadgeOrLabel(it);
      if (hit) {
        return hit;
      }
    }
    // Priority 2b: quiet numbered pins
    for (let i = layout.annItems.length - 1; i >= 0; i -= 1) {
      const it = layout.annItems[i];
      if (it.isCycleAnnotation || it.showLabel) {
        continue;
      }
      const hit = testBadgeOrLabel(it);
      if (hit) {
        return hit;
      }
    }
  }

  // Priority 3: file glyphs
  /** @type {ContourPoint | null} */
  let bestPt = null;
  let bestD = Number.POSITIVE_INFINITY;
  for (const pt of layout.pts) {
    const d = Math.hypot(x - pt.x, y - pt.y);
    if (d <= pt.r + 5 && d < bestD) {
      bestD = d;
      bestPt = pt;
    }
  }
  if (bestPt) {
    return {
      type: /** @type {const} */ ("file"),
      file: bestPt.f,
      x: bestPt.x,
      y: bestPt.y,
      rect: { x: bestPt.x - bestPt.r, y: bestPt.y - bestPt.r, w: bestPt.r * 2, h: bestPt.r * 2 },
      annotation: bestPt.primaryAnn,
      annIndex: bestPt.primaryAnnIndex,
      isCycleAnnotation: false,
      isCycleFile: bestPt.f.scc_id !== null,
      hitPart: "glyph",
    };
  }

  // Priority 4: tight local cluster hulls/capsules
  if (layout.showReviewLens) {
    /** @type {ContourAnnotationItem | null} */
    let bestCluster = null;
    let bestArea = Number.POSITIVE_INFINITY;
    for (const it of layout.annItems) {
      if (it.kind !== "local_cluster") {
        continue;
      }
      const inside =
        it.subKind === "capsule" && it.capA && it.capB
          ? distPointToSeg(x, y, it.capA.x, it.capA.y, it.capB.x, it.capB.y) <= it.capR
          : it.poly.length >= 3 && pointInPoly(x, y, it.poly);
      if (inside && it.area < bestArea) {
        bestArea = it.area;
        bestCluster = it;
      }
    }
    if (bestCluster) {
      return {
        type: /** @type {const} */ ("annotation"),
        annotation: bestCluster.annotation,
        annIndex: bestCluster.annIndex,
        x: bestCluster.badgeX,
        y: bestCluster.badgeY,
        rect: { x: bestCluster.badgeX - 10, y: bestCluster.badgeY - 10, w: 20, h: 20 },
        file: bestCluster.primaryFile,
        isCycleAnnotation: bestCluster.isCycleAnnotation,
        isCycleFile: false,
        hitPart: "cluster",
      };
    }
  }

  return null;
}
